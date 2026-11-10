from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from accounts.decorators import staff_required
from catalogue.models import Category
from ml.predictor import predict_price

from .forms import InspectionForm, QuoteForm, SellForm
from .models import Consignment

@login_required
def sell(request):
    categories = Category.objects.all()
    category_id = request.GET.get("category")
    category = (
        get_object_or_404(Category, pk=category_id)
        if category_id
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
    return render(
        request,
        "consignments/quote.html",
        {
            "consignment": consignment,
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
    consignments = (
        request.user.consignments
        .select_related("category", "inspection")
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
                consignment.decline_revised_price()
                messages.success(request, "Product marked for return to owner.")
            else:
                messages.error(request, "Invalid product action.")
        except ValidationError as error:
            messages.error(request, str(error))
        return redirect("consignments:my_product")

    return render(
        request,
        "consignments/my_product.html",
        {
            "listed_consignments": consignments.filter(status="listed"),
            "consignments": consignments.exclude(status="listed"),
        },
    )


@staff_required
def inspect(request, pk):
    consignment = get_object_or_404(
        Consignment,
        pk=pk,
        status = "received",
    )

    if request.method == "POST":
        form = InspectionForm(consignment, request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                inspection = form.save()
                if inspection.grade == "Fail":
                    consignment.status = "return_to_owner"
                    consignment.save(update_fields=["status"])
                elif inspection.revised_price < consignment.agreed_price:
                    consignment.status = "revised_price"
                    consignment.save(update_fields=["status"])
                else:
                    consignment.list_for_sale()
            messages.success(request, "Inspection saved.")
            return redirect("accounts:staff_home")
    else:
        form = InspectionForm(consignment)

    return render(request, "consignments/inspect.html", {"consignment": consignment, "form": form})

@staff_required
@require_POST
def mark_received(request, pk):
    consignment = get_object_or_404(Consignment, pk=pk, status="agreed")
    consignment.mark_received()
    messages.success(request, f"Consignment {consignment.pk} marked as received.")
    return redirect("accounts:staff_home")

@staff_required
@require_POST
def mark_returned(request, pk):
    consignment = get_object_or_404(Consignment, pk=pk, status="return_to_owner")
    consignment.mark_returned()
    messages.success(request, f"Consignment {consignment.pk} marked as returned to owner.")
    return redirect("accounts:staff_home")