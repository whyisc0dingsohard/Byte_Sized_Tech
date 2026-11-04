from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Cart, Product


def product_list(request):
    products = (
        Product.objects.filter(
            expires_at__gt=timezone.now(),
            consignment__status="listed",
        )
        .select_related("consignment", "consignment__category") #grabs their consignment & category in one query
    )
    return render(request, "catalogue/home.html", {"products": products})


@login_required
def cart(request):
    user_cart, _ = Cart.objects.get_or_create(user=request.user)
    user_cart = Cart.objects.prefetch_related("products__consignment").get(
        pk=user_cart.pk,
    )
    return render(request, "catalogue/cart.html", {"cart": user_cart})


@login_required
@require_POST
def add_to_cart(request, pk):
    product = get_object_or_404(Product, pk=pk)

    if product.consignment.status != "listed" or product.expires_at <= timezone.now():
        messages.error(request, "This product is no longer available.")
    elif product.consignment.seller == request.user:
        messages.error(request, "You cannot buy your own product.")
    else:
        cart, _ = Cart.objects.get_or_create(user=request.user)
        if cart.products.filter(pk=product.pk).exists():
            messages.info(request, "Item already added to cart.")
        else:
            cart.add_product(product)
            messages.success(request, "Added to cart.")

    # stay on the page the user came from
    back = request.META.get("HTTP_REFERER", "")
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        return redirect(back)
    return redirect("catalogue:home")
