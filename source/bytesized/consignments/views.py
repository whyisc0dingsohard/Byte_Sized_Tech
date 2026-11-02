from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from catalogue.models import Category
from ml.predictor import predict_price

from .forms import QuoteForm, SellForm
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
    if consignment.suggested_price is None: #older consignment saved before pricing existed
        consignment.suggested_price = predict_price(consignment)
        consignment.save(update_fields=["suggested_price"])

    form = QuoteForm(request.POST or None, instance=consignment)

    if request.method == "POST" and consignment.status == "quoted":
        if form.is_valid(): #updates consignment accordingly
            consignment.agreed_price = form.cleaned_data["agreed_price"]
            consignment.status = "agreed"
            consignment.save(update_fields=["agreed_price", "status"])
            return redirect("catalogue:home") #INCOMPLETE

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