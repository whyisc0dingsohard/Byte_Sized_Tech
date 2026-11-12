from datetime import datetime
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LogoutView
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .forms import CustomerProfileForm, CustomerSignUpForm
from .models import STAFF_ROLES, CustomerProfile
from consignments.models import Consignment
from catalogue.models import BrowsingEvent, Order, ReturnRequest, WarrantyClaim
from ml.recommender import model_info
from ml.retrain import retrain
from .decorators import manager_required, staff_required


def customer_signup(request):
    if request.method == "POST":
        form = CustomerSignUpForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Account created. Please log in.")
            return redirect("accounts:customer_login")
    else:
        form = CustomerSignUpForm()

    return render(request, "accounts/customer_signup.html", {"form": form})


def customer_login(request):
    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            if user.role == "customer":
                login(request, user)
                messages.success(request, "Logged in successfully.")
                return redirect("catalogue:home")
            form.add_error(None, "Only customers can log in here.")
    else:
        form = AuthenticationForm()

    return render(request, "accounts/customer_login.html", {"form": form})

def staff_login(request):
    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            if user.role in STAFF_ROLES:
                login(request, user)
                messages.success(request, "Logged in successfully.")
                return redirect("accounts:staff_home")
            form.add_error(None, "Only staff can log in here")
    else:
        form = AuthenticationForm()

    return render(request, "accounts/staff_login.html", {"form": form})


class CustomerLogoutView(LogoutView):
    def post(self, request):
        was_staff = request.user.is_authenticated and request.user.is_staff_role  # check before logging out, the user is gone after
        response = super().post(request)
        messages.success(request, "Logged out successfully.")
        if was_staff:
            return redirect("accounts:staff_login")  # staff go back to the staff login, customers to the customer login
        return response


def home(request):
    return redirect("catalogue:home")


@login_required
def customer_profile(request):
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)

    if request.method == "POST":
        form = CustomerProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Profile updated successfully.")
            return redirect("accounts:customer_profile")
    else:
        form = CustomerProfileForm(instance=profile)

    return render(
        request,
        "accounts/customer_profile.html",
        {"form": form},
    )

@staff_required
def staff_home(request):
    to_return = Consignment.objects.filter(
        status="retrieve_in_store",
    ).order_by("handover_day")
    to_receive = Consignment.objects.filter(
        status = "agreed"
    ).order_by("handover_day")
    to_inspect = Consignment.objects.filter(
        status = "received"
    ).order_by("handover_day")

    counts = { #waiting work for the tiles at the top of staff home
        "orders_to_pack": Order.objects.filter(status="paid").count(),
        "orders_to_deliver": Order.objects.filter(status__in=["packed", "delivering"]).count(),
        "sellers_to_message": Consignment.needing_reminder().count(),
        "returns_to_collect": ReturnRequest.objects.filter(status="arranging").count(),
        "refunds_to_pay": ReturnRequest.objects.filter(status="collected").count(),
        "claims_to_review": WarrantyClaim.objects.exclude(status="resolved").count(),
        "listed_products": Consignment.objects.filter(status="listed").count(),
        "payouts_due": len(Consignment.ready_for_payout()),
    }

    rec_model = model_info() #summary of the recommendation model, or None if not trained yet
    if rec_model:
        rec_model["trained_at"] = datetime.fromisoformat(rec_model["trained_at"])
        rec_model["new_events"] = BrowsingEvent.objects.filter(created_at__gt=rec_model["trained_at"]).count()

    return render(request,
                  "accounts/staff_home.html",
                  {"to_receive": to_receive, "to_inspect": to_inspect, "to_return": to_return, "counts": counts,
                   "rec_model": rec_model, "events_logged": BrowsingEvent.objects.count()})


def _average(numbers):
    return round(sum(numbers) / len(numbers), 1) if numbers else None #None shows as "-" when there is nothing to average


@manager_required
def business_stats(request):
    # -- sales: an order counts as a sale unless the buyer was refunded (a return, or a warranty refund)
    orders = list(Order.objects.select_related("product__consignment", "return_request", "warranty_claim"))
    def refunded(order):
        claim = getattr(order, "warranty_claim", None)
        return_request = getattr(order, "return_request", None)
        return (return_request is not None and return_request.status == "paid") or (claim is not None and claim.outcome == "refund")
    sales = [order for order in orders if not refunded(order)]
    sold_consignments = [order.product.consignment for order in sales]

    # -- stock: items on sale right now
    listed = list(Consignment.objects.filter(status="listed").select_related("product"))

    # -- recommendations: which bought items were opened from "Recommended for you" first
    rec_clicks = BrowsingEvent.objects.filter(event_type="rec_click")
    clicked = set(rec_clicks.values_list("user_id", "product_id"))
    bought_after_click = BrowsingEvent.objects.filter(event_type="purchase").values_list("user_id", "product_id")
    views = BrowsingEvent.objects.filter(event_type="view").count()

    stats = {
        "sales_count": len(sales),
        "refunded_count": len(orders) - len(sales),
        "revenue": sum((c.agreed_price for c in sold_consignments), Decimal("0")),
        "commission": sum((c.commission_amount for c in sold_consignments), Decimal("0")),
        "paid_to_sellers": sum((c.seller_payout for c in Consignment.objects.filter(status="paid")), Decimal("0")),
        "payouts_due": len(Consignment.ready_for_payout()),
        "listed_count": len(listed),
        "stock_value": sum((c.agreed_price for c in listed), Decimal("0")),
        "avg_days_in_stock": _average([c.product.days_listed for c in listed]),
        "avg_days_to_sell": _average([ #skips orders dated before their listing (only happens in seeded demo data)
            (order.order_at - order.product.listed_at).days for order in sales if order.order_at >= order.product.listed_at
        ]),
        "rec_clicks": rec_clicks.count(),
        "views": views,
        "rec_click_share": round(rec_clicks.count() * 100 / (views + rec_clicks.count())) if views + rec_clicks.count() else None,
        "bought_after_rec": sum(1 for pair in bought_after_click if pair in clicked),
    }
    # how many consignments are at each stage, in the order of the flow
    pipeline = [
        (label, Consignment.objects.filter(status=value).count())
        for value, label in Consignment.STATUS_CHOICES
    ]
    return render(request, "accounts/business_stats.html", {"stats": stats, "pipeline": pipeline})


@manager_required
@require_POST
def retrain_model(request):
    try:
        result = retrain()
    except Exception as error:  # a failed retrain must not break staff home; the old model stays
        messages.error(request, f"Retraining failed, the current model is kept ({error}).")
        return redirect("accounts:staff_home")
    scores = f"new {result['new_hit_rate']:.1%} vs current {result['old_hit_rate']:.1%}"
    if result["kept"]:
        messages.success(request, f"Model retrained with {result['real_events']} logged events ({scores}). The new model is now in use.")
    else:
        messages.info(request, f"New model scored worse ({scores}), so the current model is kept.")
    return redirect("accounts:staff_home")
