from django.utils import timezone
from django.shortcuts import render

from .models import Product


def product_list(request):
    products = (
        Product.objects.filter(
            expires_at__gt=timezone.now(),
            consignment__status="listed",
        )
        .select_related("consignment", "consignment__category") #grabs their consignment & category in one query
    )
    return render(request, "catalogue/home.html", {"products": products})
