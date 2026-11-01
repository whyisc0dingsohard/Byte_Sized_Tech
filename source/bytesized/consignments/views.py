from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from catalogue.models import Category

from .forms import SellForm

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
            form.save()
            return redirect("catalogue:home")
    else:
        form = SellForm(category, request.user)

    return render(
        request,
        "consignments/sell.html",
        {"categories": categories, "form": form, "category": category},
    )