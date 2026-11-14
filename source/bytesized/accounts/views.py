from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LogoutView
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CustomerProfileForm, CustomerSignUpForm, DeleteAccountForm
from .models import STAFF_ROLES, CustomerProfile, User
from consignments.models import Consignment
from catalogue.models import BrowsingEvent, Order, ReturnRequest, Review, WarrantyClaim
from ml.predictor import price_model_info
from ml.recommender import model_info
from ml.retrain import retrain
from .decorators import manager_required, role_required, staff_required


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
        was_staff = request.user.is_authenticated and request.user.is_staff_role
        response = super().post(request)
        messages.success(request, "Logged out successfully.")
        if was_staff:
            return redirect("accounts:staff_login")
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

@login_required
def delete_account(request):
    if request.user.role != "customer":
        messages.error(request, "Only customers can delete their account here.")
        return redirect("accounts:home")

    open_items = request.user.open_items() #orders, products or payouts still in progress
    form = DeleteAccountForm(request.POST or None, user=request.user)

    if request.method == "POST":
        if open_items:
            messages.error(request, "You cannot delete your account while something is still open.")
        elif form.is_valid():
            request.user.delete_account()
            logout(request)
            messages.success(request, "Your account and personal details have been deleted.")
            return redirect("catalogue:home")

    return render(request, "accounts/delete_account.html", {"form": form, "open_items": open_items})


@staff_required
def staff_home(request):
    counts = { #waiting work for the tiles; each tile opens the page for that job
        "handovers": Consignment.objects.filter(status="agreed").count(),
        "pickups": Consignment.objects.filter(status="agreed", handover_method="pick_up").count(),
        "items_to_inspect": Consignment.objects.filter(status="received").count(),
        "retrievals": Consignment.objects.filter(status="retrieve_in_store").count(),
        "orders_to_pack": Order.objects.filter(status="paid").count(),
        "orders_to_deliver": Order.objects.filter(status__in=["packed", "delivering"]).count(),
        "sellers_to_message": Consignment.needing_reminder().count(),
        "returns_to_collect": ReturnRequest.objects.filter(status="arranging").count(),
        "refunds_to_pay": ReturnRequest.objects.filter(status="collected").count(),
        "claims_to_review": WarrantyClaim.objects.exclude(status="resolved").count(),
        "listed_products": Consignment.objects.filter(status="listed").count(),
        "payouts_due": len(Consignment.ready_for_payout()),
    }
    return render(request, "accounts/staff_home.html", {"counts": counts})


@manager_required
def ml_models(request):
    rec_model = model_info() #summary of the recommendation model, or None if not trained yet
    if rec_model:
        rec_model["trained_at"] = datetime.fromisoformat(rec_model["trained_at"])
        rec_model["new_events"] = BrowsingEvent.objects.filter(created_at__gt=rec_model["trained_at"]).count()
    return render(request, "accounts/ml_models.html", {
        "rec_model": rec_model,
        "events_logged": BrowsingEvent.objects.count(),
        "price_model": price_model_info(),
        "quotes_made": Consignment.objects.filter(suggested_price__isnull=False).count(),
    })


def _average(numbers):
    return round(sum(numbers) / len(numbers), 1) if numbers else None 


def _month_start(day, months_back=0):
    """The first day of the month that is months_back months before day's month."""
    months = day.year * 12 + (day.month - 1) - months_back  # count in months, so going back or forward crosses years
    year, month = divmod(months, 12)
    return day.replace(year=year, month=month + 1, day=1)


def _change(now, before):
    """'+25%' style change from last month, or None when last month was 0."""
    if not before:
        return None
    return round((now - before) * 100 / before)


@manager_required
def business_stats(request): #the manager dashboard
    today = timezone.localdate()
    this_month, last_month = _month_start(today), _month_start(today, 1)

    # -- sales: an order counts as a sale unless the buyer was refunded (a return, or a warranty refund)
    orders = list(Order.objects.select_related("product__consignment__category", "return_request", "warranty_claim"))
    def refunded(order):
        claim = getattr(order, "warranty_claim", None)
        return_request = getattr(order, "return_request", None)
        return (return_request is not None and return_request.status == "paid") or (claim is not None and claim.outcome == "refund")
    sales = [order for order in orders if not refunded(order)]
    def sold_on(order):
        return timezone.localtime(order.order_at).date()
    def month_of(orders_list, start, end=None):
        return [o for o in orders_list if sold_on(o) >= start and (end is None or sold_on(o) < end)]
    sales_this_month = month_of(sales, this_month)
    sales_last_month = month_of(sales, last_month, this_month)
    def revenue(orders_list):
        return sum((o.product.consignment.agreed_price for o in orders_list), Decimal("0"))
    def commission(orders_list):
        return sum((o.product.consignment.commission_amount for o in orders_list), Decimal("0"))

    returns = ReturnRequest.objects.all()
    claims = WarrantyClaim.objects.all()
    def in_month(rows, field, start, end=None):
        rows = rows.filter(**{f"{field}__date__gte": start})
        return (rows.filter(**{f"{field}__date__lt": end}) if end else rows).count()

    kpis = [ # (label, this month, last month, money?)
        ("Items sold", len(sales_this_month), len(sales_last_month), False),
        ("Sales value", revenue(sales_this_month), revenue(sales_last_month), True),
        ("Commission earned", commission(sales_this_month), commission(sales_last_month), True),
        ("Returns requested", in_month(returns, "requested_at", this_month), in_month(returns, "requested_at", last_month, this_month), False),
        ("Warranty claims", in_month(claims, "submitted_at", this_month), in_month(claims, "submitted_at", last_month, this_month), False),
    ]
    kpis = [{"label": label, "now": now, "before": before, "money": money, "change": _change(now, before)}
            for label, now, before, money in kpis]

    # -- chart data (lists of labels and numbers, turned into JSON in the template)
    days = [today - timedelta(days=n) for n in range(29, -1, -1)] #the last 30 days, oldest first
    daily = {day: Decimal("0") for day in days}
    for order in sales:
        if sold_on(order) in daily:
            daily[sold_on(order)] += order.product.consignment.agreed_price
    months = [_month_start(today, n) for n in range(5, -1, -1)] #the last 6 months, oldest first
    monthly_commission = [float(commission(month_of(sales, start, _month_start(start, -1)))) for start in months]
    by_category = {}
    for order in sales:
        name = order.product.consignment.category.name
        by_category[name] = by_category.get(name, Decimal("0")) + order.product.consignment.agreed_price
    by_category = sorted(by_category.items(), key=lambda item: item[1], reverse=True)
    claim_counts = {"Open": claims.exclude(status="resolved").count()}
    for value, label in WarrantyClaim.OUTCOME_CHOICES:
        claim_counts[label] = claims.filter(status="resolved", outcome=value).count()
    charts = {
        "daily": {"labels": [day.strftime("%d %b") for day in days], "values": [float(v) for v in daily.values()]},
        "monthly": {"labels": [start.strftime("%b %Y") for start in months], "values": monthly_commission},
        "category": {"labels": [name for name, _ in by_category], "values": [float(v) for _, v in by_category]},
        "stages": {"labels": [label for _, label in Consignment.STATUS_CHOICES],
                   "values": [Consignment.objects.filter(status=value).count() for value, _ in Consignment.STATUS_CHOICES]},
        "claims": {"labels": list(claim_counts), "values": list(claim_counts.values())},
    }

    # -- totals, stock and recommendations (the figures from the old statistics page)
    listed = list(Consignment.objects.filter(status="listed").select_related("product"))
    rec_clicks = BrowsingEvent.objects.filter(event_type="rec_click")
    clicked = set(rec_clicks.values_list("user_id", "product_id"))
    bought_after_click = BrowsingEvent.objects.filter(event_type="purchase").values_list("user_id", "product_id")
    views = BrowsingEvent.objects.filter(event_type="view").count()
    stats = {
        "sales_count": len(sales),
        "refunded_count": len(orders) - len(sales),
        "revenue": revenue(sales),
        "commission": commission(sales),
        "paid_to_sellers": sum((c.seller_payout for c in Consignment.objects.filter(status="paid")), Decimal("0")),
        "payouts_due": len(Consignment.ready_for_payout()),
        "listed_count": len(listed),
        "stock_value": sum((c.agreed_price for c in listed), Decimal("0")),
        "avg_days_in_stock": _average([c.product.days_listed for c in listed]),
        "avg_days_to_sell": _average([
            (order.order_at - order.product.listed_at).days for order in sales if order.order_at >= order.product.listed_at
        ]),
        "rec_clicks": rec_clicks.count(),
        "rec_click_share": round(rec_clicks.count() * 100 / (views + rec_clicks.count())) if views + rec_clicks.count() else None,
        "bought_after_rec": sum(1 for pair in bought_after_click if pair in clicked),
    }
    stats["average_rating"], stats["rating_count"] = Review.average()
    return render(request, "accounts/business_stats.html",
                  {"kpis": kpis, "charts": charts, "stats": stats, "month_name": this_month.strftime("%B %Y")})


@manager_required
@require_POST
def retrain_model(request):
    try:
        result = retrain()
    except Exception as error:  # a failed retrain must not break staff home; the old model stays
        messages.error(request, f"Retraining failed, the current model is kept ({error}).")
        return redirect("accounts:ml_models")
    scores = f"new {result['new_hit_rate']:.1%} vs current {result['old_hit_rate']:.1%}"
    if result["kept"]:
        messages.success(request, f"Model retrained with {result['real_events']} logged events ({scores}). The new model is now in use.")
    else:
        messages.info(request, f"New model scored worse ({scores}), so the current model is kept.")
    return redirect("accounts:ml_models")


@role_required("support")
def customers(request):
    # search customers by username, name, email or phone number
    query = request.GET.get("query", "").strip()
    found = User.objects.filter(role="customer").select_related("customer_profile")
    if query:
        found = found.filter(
            Q(username__icontains=query) | Q(email__icontains=query) | Q(first_name__icontains=query)
            | Q(last_name__icontains=query) | Q(customer_profile__phone_number__icontains=query)
        )
    found = found.annotate(
        order_count=Count("orders", distinct=True), consignment_count=Count("consignments", distinct=True),
    ).order_by("username")
    return render(request, "accounts/customers.html", {"customers": found, "query": query})


@role_required("support")
def customer_detail(request, pk):
    customer = get_object_or_404(User.objects.select_related("customer_profile"), pk=pk, role="customer")
    orders = (
        Order.objects.filter(buyer=customer)
        .select_related("product__consignment", "return_request", "warranty_claim")
        .order_by("-order_at")
    )
    consignments = Consignment.objects.filter(seller=customer).select_related("category").order_by("-created_at")
    return render(request, "accounts/customer_detail.html", {
        "customer": customer,
        "profile": getattr(customer, "customer_profile", None),
        "orders": orders,
        "consignments": consignments,
    })


@manager_required
@require_POST
def set_customer_active(request, pk):
    # the manager can stop a customer logging in (for example after abuse) and allow it again
    customer = get_object_or_404(User, pk=pk, role="customer")
    customer.is_active = request.POST.get("active") == "1"
    customer.save(update_fields=["is_active"])
    messages.success(request, f"{customer.username} can {'now' if customer.is_active else 'no longer'} log in.")
    return redirect("accounts:customer_detail", pk=customer.pk)
