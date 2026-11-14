from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from accounts.decorators import manager_required, role_required
from accounts.models import CustomerProfile
from catalogue.models import Category
from ml.predictor import predict_price

from .forms import InspectionForm, PhotoUpdateForm, PricingSettingForm, ProductDetailsForm, QuoteForm, RelistForm, SellForm, readable, spec_label
from .models import Consignment, PricingSetting

@login_required
def sell(request):
    categories = Category.objects.all()
    category_id = request.GET.get("category")
    category = (
        get_object_or_404(Category, pk=category_id)
        if category_id and category_id.isdigit() #anything else in the URL just shows the category list
        else None
    )

    if category is None: #should not happen
        return render(
            request,
            "consignments/sell.html",
            {
                "categories": categories,
                "form": None,
                "error": (
                    "No categories are available yet."
                    if not categories
                    else None
                ),
            },
        )

    if request.method == "POST":
        form = SellForm(category, request.user, request.POST)
        if form.is_valid():
            consignment = form.save()
            consignment.suggested_price = predict_price(consignment) #updates suggested price
            consignment.save(update_fields=["suggested_price"])
            return redirect("consignments:quote", pk=consignment.pk)
    else:
        form = SellForm(category, request.user)

    return render(
        request,
        "consignments/sell.html",
        {"categories": categories, "form": form, "category": category},
    )


def payout_text(user):
    """How the seller is paid, from their profile, e.g. "PayNow to 81234567". Cash if they have not set one."""
    profile = CustomerProfile.objects.filter(user=user).first()
    if profile is None or profile.payout_method == "cash":
        return "Cash"
    return f"{profile.get_payout_method_display()} to {profile.payout_number}"


def readable_specs(answers):
    # spec values are shown as stored, e.g. ("VRAM (GB)", 8), ("Memory type", "GDDR6")
    return [(spec_label(name), value) for name, value in answers.items()]


def readable_answers(answers):
    # condition answers are stored as codes, e.g. ("Cosmetic condition", "Lightly used")
    return [(readable(name), readable(value)) for name, value in answers.items()]


@login_required
def quote(request, pk):
    consignment = get_object_or_404(
        Consignment,
        pk=pk,
        seller=request.user, #must be seller of this consignment to view quote
    )
    if consignment.suggested_price is None: 
        consignment.suggested_price = predict_price(consignment)
        consignment.save(update_fields=["suggested_price"])

    form = QuoteForm(request.POST or None, instance=consignment)

    if request.method == "POST" and consignment.status == "quoted":
        if form.is_valid(): #updates consignment accordingly
            consignment.agreed_price = form.cleaned_data["agreed_price"]
            consignment.status = "agreed"
            consignment.save(update_fields=["agreed_price", "status"])
            messages.success(request, "Quote accepted.")
            return redirect("consignments:my_product")

    if consignment.status == "quoted": #still deciding, so base payout on the suggested price
        payout_price = consignment.suggested_price
    else: #already agreed, so base payout on the price the seller agreed to
        payout_price = consignment.agreed_price
    setting = PricingSetting.get() #the terms shown before the seller agrees
    return render(
        request,
        "consignments/quote.html",
        {
            "consignment": consignment,
            "listing_days": setting.listing_days,
            "penalty_percent": setting.early_withdrawal_fee * 100,
            "payout_text": payout_text(request.user),
            "specs": readable_specs(consignment.specs_answers),
            "conditions": readable_answers(consignment.condition_answers),
            "form": form if consignment.status == "quoted" else None,
            "seller_payout": (
                payout_price
                * (1 - consignment.commission_rate)
                if payout_price is not None
                else None
            ),
            "commission_percentage": consignment.commission_rate * 100,
        },
    )


@login_required
def my_product(request):
    Consignment.expire_overdue_listings()
    consignments = (
        request.user.consignments
        .select_related("category", "inspection", "product")
        .prefetch_related("product__orders__return_request")
        .order_by("-id")
    )

    if request.method == "POST":
        consignment_pk = request.POST.get("consignment")
        try:
            consignment_pk = int(consignment_pk)
        except (TypeError, ValueError):
            messages.error(request, "Invalid consignment.")
            return redirect("consignments:my_product")

        consignment = consignments.filter(pk=consignment_pk).first()
        if consignment is None:
            messages.error(request, "Consignment not found.")
            return redirect("consignments:my_product")

        action = request.POST.get("action")
        try:
            if action == "agree":
                consignment.accept_revised_price()
                messages.success(request, "Revised price accepted.")
            elif action == "retrieve":
                consignment.retrieve_in_store()
                messages.success(request, "Product marked to be retrieved in store.")
            else:
                messages.error(request, "Invalid product action.")
        except ValidationError as error:
            messages.error(request, error.messages[0])
        return redirect("consignments:my_product")

    # lower number = shown nearer the top; later stages of the selling flow sit lower down
    stage_rank = {
        "revised_price": -3, "expired": -2, "retrieve_in_store": -1, #the seller must react to these, so they are shown first
        "quoted": 0, "agreed": 1, "received": 2, "listed": 3, "sold": 4,
        "paid": 5, "returned": 6,
    }
    # same rank -> newest consignment first (sorted twice: the second sort keeps the first order within a rank)
    newest_first = sorted(consignments, key=lambda c: c.created_at, reverse=True)
    sorted_consignments = sorted(newest_first, key=lambda c: stage_rank[c.status])

    # sorted list is already in status order, so groupby puts each status together
    status_groups = [
        (items[0].get_status_display(), items)
        for items in (list(group) for _, group in groupby(sorted_consignments, key=lambda c: c.status))
    ]

    return render(
        request,
        "consignments/my_product.html",
        {"status_groups": status_groups, "payout_text": payout_text(request.user)},
    )


@login_required
def relist(request, pk):
    consignment = get_object_or_404(Consignment, pk=pk, seller=request.user)
    if consignment.status != "expired":
        messages.error(request, "Only expired products can be relisted.")
        return redirect("consignments:my_product")

    form = RelistForm(consignment, request.POST or None)
    if request.method == "POST" and form.is_valid():
        consignment.relist(form.cleaned_data["new_price"])
        messages.success(request, "Product relisted for sale.")
        return redirect("consignments:my_product")

    return render(request, "consignments/relist.html", {"consignment": consignment, "form": form})


@login_required
def withdraw(request, pk):
    consignment = get_object_or_404(Consignment, pk=pk, seller=request.user)
    if consignment.status != "listed":
        messages.error(request, "Only listed products can be withdrawn early.")
        return redirect("consignments:my_product")

    if request.method == "POST": #the "Agree to withdraw and pay a penalty" button
        try:
            consignment.withdraw_early()
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, "Product withdrawn. You can retrieve it in store.")
        return redirect("consignments:my_product")

    setting = PricingSetting.get()
    return render(
        request,
        "consignments/withdraw.html",
        {
            "consignment": consignment,
            "penalty": consignment.early_withdrawal_penalty,
            "penalty_percent": setting.early_withdrawal_fee * 100,
            "listing_days": setting.listing_days,
        },
    )


@role_required("delivery")
def handovers(request):
    handovers = (
        Consignment.objects.filter(status="agreed")
        .select_related("seller")
        .order_by("handover_day", "handover_timeslot")
    )
    return render(request, "consignments/handovers.html", {"handovers": handovers})


@role_required("inspector")
def inspections(request):
    inspections = (
        Consignment.objects.filter(status="received")
        .select_related("seller", "category")
        .order_by("received_at")
    )
    return render(request, "consignments/inspections.html", {"inspections": inspections})


@role_required("delivery")
def retrievals(request):
    retrievals = (
        Consignment.objects.filter(status="retrieve_in_store")
        .select_related("seller__customer_profile")
        .order_by("pk")
    )
    return render(request, "consignments/retrievals.html", {"retrievals": retrievals})


@role_required("inspector")
def inspect(request, pk):
    consignment = get_object_or_404(
        Consignment,
        pk=pk,
        status = "received",
    )

    if request.method == "POST":
        form = InspectionForm(consignment, request.POST, request.FILES, instance=getattr(consignment, "inspection", None))
        if form.is_valid():
            with transaction.atomic():
                inspection = form.save()
                if inspection.grade == "Fail":
                    consignment.status = "retrieve_in_store"
                    consignment.save(update_fields=["status"])
                elif inspection.revised_price < consignment.agreed_price:
                    consignment.status = "revised_price"
                    consignment.save(update_fields=["status"])
                else:
                    consignment.list_for_sale()
            if consignment.status == "listed": #show the inspector the new listing, where they can edit it
                messages.success(request, "Inspection saved. The item is now listed.")
                return redirect("catalogue:product_detail", pk=consignment.product.pk)
            messages.success(request, "Inspection saved.")
            return redirect("consignments:inspections")
    else:
        form = InspectionForm(consignment, instance=getattr(consignment, "inspection", None)) #a returned item keeps its inspection

    return render(request, "consignments/inspect.html", {"consignment": consignment, "form": form})

@role_required("delivery")
@require_POST
def mark_received(request, pk):
    consignment = get_object_or_404(Consignment, pk=pk, status="agreed")
    consignment.mark_received()
    verb = "collected from the seller" if consignment.handover_method == "pick_up" else "received"
    messages.success(request, f"Consignment {consignment.pk} {verb}.")
    return redirect("consignments:handovers")

@role_required("delivery")
@require_POST
def mark_returned(request, pk):
    consignment = get_object_or_404(Consignment, pk=pk, status="retrieve_in_store")
    consignment.mark_returned()
    messages.success(request, f"Consignment {consignment.pk} marked as returned to owner.")
    return redirect("consignments:retrievals")

@role_required("support")
def reminders(request):
    to_remind = (
        Consignment.needing_reminder()
        .select_related("seller__customer_profile")
        .order_by("pk")
    )
    return render(request, "consignments/reminders.html", {"to_remind": to_remind})

@role_required("support")
@require_POST
def mark_reminded(request, pk):
    consignment = get_object_or_404(Consignment, pk=pk)
    consignment.mark_reminded()
    messages.success(request, f"Seller of consignment {consignment.pk} marked as messaged.")
    return redirect("consignments:reminders")

@role_required("inspector")
def manage_photos(request): #the listed products staff can edit
    consignments = (
        Consignment.objects
        .filter(status="listed")
        .select_related("inspection")
        .order_by("pk")
    )
    return render(request, "consignments/manage_photos.html", {"consignments": consignments})

@role_required("inspector")
def update_photos(request, pk): #edit a listed product: its details and its photos
    consignment = get_object_or_404(
        Consignment.objects.select_related("category", "inspection", "product"),
        pk=pk,
        status="listed", #sold or expired items can no longer be edited
    )
    inspection = consignment.inspection

    if request.method == "POST":
        details_form = ProductDetailsForm(consignment, request.POST)
        photos_form = PhotoUpdateForm(request.POST, request.FILES, instance=inspection)
        if details_form.is_valid() and photos_form.is_valid():
            with transaction.atomic():
                details_form.save()
                photos_form.save()
            messages.success(request, "Product updated.")
            return redirect("catalogue:product_detail", pk=consignment.product.pk)
    else:
        details_form = ProductDetailsForm(consignment)
        photos_form = PhotoUpdateForm(instance=inspection)

    return render(request, "consignments/update_photos.html",
                  {"consignment": consignment, "details_form": details_form, "photos_form": photos_form})


@manager_required
def payouts(request):
    return render(request, "consignments/payouts.html", {"consignments": Consignment.ready_for_payout()})


@manager_required
@require_POST
def mark_paid(request, pk):
    consignment = get_object_or_404(Consignment, pk=pk, status="sold")
    try:
        consignment.mark_paid()
        messages.success(request, f"Paid ${consignment.seller_payout} to {consignment.seller.username} for consignment {consignment.pk}.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("consignments:payouts")


@manager_required
def business_rules(request):
    form = PricingSettingForm(request.POST or None, instance=PricingSetting.get())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Business rules saved.")
        return redirect("consignments:business_rules")
    return render(request, "consignments/business_rules.html", {"form": form})
