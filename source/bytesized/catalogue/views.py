from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F, prefetch_related_objects
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import CheckoutForm
from .models import Cart, Order, Product


def product_list(request):
    products = (
        Product.objects.filter(
            expires_at__gt=timezone.now(),
            consignment__status="listed",
        )
        .select_related("consignment", "consignment__category", "consignment__inspection") #grabs their consignment & category in one query
        .order_by("consignment__category__name", "-listed_at") #grouped by category, newest first
    )
    # Rows on the page: newly listed, greatest discounts, then one row per category
    newest = list(products.order_by("-listed_at")[:25])
    discounted = sorted(
        (product for product in products if product.discount_percent),
        key=lambda product: product.discount_percent,
        reverse=True, #biggest discount % (listed price vs suggested price) first
    )[:25]
    sections = [("Newly listed", newest), ("Greatest discounts", discounted)]
    for category, group in groupby(products, key=lambda product: product.consignment.category):
        sections.append((category.name, list(group)))
    return render(request, "catalogue/home.html", {"products": products, "sections": sections})


def product_detail(request, pk):
    product = get_object_or_404(
        Product.objects.select_related("consignment", "consignment__category"),
        pk=pk,
    )
    consignment = product.consignment
    specs = [
        (name.replace("_", " ").capitalize(), value)
        for name, value in consignment.specs_answers.items()
    ]
    available = consignment.status == "listed" and product.expires_at > timezone.now()

    # Back link goes to the page the user came from; falls back to the catalogue
    back_url = request.META.get("HTTP_REFERER", "")
    if (
        not url_has_allowed_host_and_scheme(back_url, allowed_hosts={request.get_host()})
        or back_url.split("?")[0].endswith(request.path)  # came from this same page
    ):
        back_url = reverse("catalogue:home")

    return render(
        request,
        "catalogue/product_detail.html",
        {
            "product": product,
            "consignment": consignment,
            "photos": product.photos,
            "specs": specs,
            "available": available,
            "back_url": back_url,
        },
    )


@login_required
def cart(request):
    user_cart, _ = Cart.objects.get_or_create(user=request.user)
    prefetch_related_objects([user_cart], "products__consignment__inspection") #inspection holds the photo
    total = sum(product.price for product in user_cart.products.all())
    return render(
        request,
        "catalogue/cart.html",
        {"cart": user_cart, "total": total},
    )


@login_required
def orders(request):
    user_orders = (
        Order.objects.filter(buyer=request.user)
        .select_related("product__consignment__inspection") #for the main photo
        .order_by(F("to_delivery_date_time").asc(nulls_last=True)) #soonest delivery first, no date last
    )

    def group_key(order): #pickups ignore the date, so they all share one group
        if order.delivery_method == "pickup":
            return (True, None)
        return (False, order.to_delivery_date_time)

    # One group per delivery date and time, pickups last: (is_pickup, date and time, [orders])
    delivery_groups = [
        (is_pickup, when, list(group))
        for (is_pickup, when), group in groupby(sorted(user_orders, key=lambda o: group_key(o)[0]), key=group_key)
    ]
    return render(request, "catalogue/order.html", {"delivery_groups": delivery_groups})


@login_required
@require_POST
def add_to_cart(request, pk):
    product = get_object_or_404(Product, pk=pk)

    if product.consignment.status != "listed" or product.expires_at <= timezone.now():
        messages.error(request, "This product is no longer available.")
    elif product.consignment.seller == request.user:
        messages.error(request, "You cannot buy your own product.")
    else:
        user_cart, _ = Cart.objects.get_or_create(user=request.user)
        if user_cart.products.filter(pk=product.pk).exists():
            messages.info(request, "Item is already in your cart.")
        else:
            user_cart.add_product(product)
            messages.success(request, "Item added to your cart.")
        if request.POST.get("buy_now"): #the "Buy now" button: go straight to checkout with only this item
            request.session["checkout_product_ids"] = [product.pk]
            return redirect("catalogue:checkout_pay")

    # stay on the page the user came from
    back = request.META.get("HTTP_REFERER", "")
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        return redirect(back)
    return redirect("catalogue:home")


@login_required
@require_POST
def remove_from_cart(request, pk):
    user_cart, _ = Cart.objects.get_or_create(user=request.user)
    product = user_cart.products.filter(pk=pk).first()
    if product is None:
        messages.info(request, "Item was already removed from your cart.")
        return redirect("catalogue:cart")

    user_cart.remove_product(product)
    messages.success(request, "Item removed from your cart.")
    return redirect("catalogue:cart")


@login_required
@require_POST
def checkout(request):
    selected_ids = request.POST.getlist("products")
    if not selected_ids:
        messages.error(request, "No items selected.")
        return redirect("catalogue:cart")

    user_cart, _ = Cart.objects.get_or_create(user=request.user)
    selected_products = user_cart.products.filter(pk__in=selected_ids).select_related(
        "consignment",
    )
    if selected_products.count() != len(set(selected_ids)):
        messages.error(request, "Invalid selection.")
        return redirect("catalogue:cart")

    for product in selected_products:
        if product.consignment.status != "listed":
            messages.error(request, f"{product} has been sold to another buyer.")
            return redirect("catalogue:cart")
        if product.expires_at <= timezone.now():
            messages.error(request, f"{product} is no longer available.")
            return redirect("catalogue:cart")

    request.session["checkout_product_ids"] = list(
        selected_products.values_list("pk", flat=True),
    )
    return redirect("catalogue:checkout_pay")


@login_required
def checkout_pay(request):
    from accounts.models import CustomerProfile

    selected_ids = request.session.get("checkout_product_ids", []) #for when user goes directly into the URL with no products selected
    if not selected_ids:
        messages.error(request, "No items selected.")
        return redirect("catalogue:cart")

    user_cart, _ = Cart.objects.get_or_create(user=request.user)
    products = list(
        user_cart.products.filter(pk__in=selected_ids)
        .select_related("consignment")
    )
    if len(products) != len(set(selected_ids)):
        messages.error(request, "Invalid selection.")
        return redirect("catalogue:cart")

    profile = CustomerProfile.objects.filter(user=request.user).first() #auto fills for user
    initial = {
        "delivery_address": profile.address_line if profile else "",
        "delivery_postal_code": profile.postal_code if profile else "",
    }
    form = CheckoutForm(request.POST or None, initial=initial)

    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic(): #ensures all is done or nothing is done at all
                locked_products = list(
                    Product.objects.select_for_update()
                    .filter(pk__in=selected_ids)
                    .select_related("consignment")
                )
                for product in locked_products:
                    if product.consignment.status != "listed":
                        raise ValueError(f"{product} has been sold to another buyer.")
                    if product.expires_at <= timezone.now():
                        raise ValueError(f"{product} is no longer available.")
                    Order.objects.create(
                        buyer=request.user,
                        product=product,
                        delivery_method=form.cleaned_data["delivery_method"],
                        delivery_address=form.cleaned_data["delivery_address"],
                        delivery_postal_code=form.cleaned_data[
                            "delivery_postal_code"
                        ],
                        to_delivery_date_time=form.cleaned_data["delivery_date_time"],
                    )
                    product.consignment.product_paid() #updates status of product
                user_cart.products.remove(*locked_products)
                del request.session["checkout_product_ids"]
        except ValueError as error:
            request.session.pop("checkout_product_ids", None)
            messages.error(request, f"Payment failed. {error}")
            return redirect("catalogue:cart")
        else:
            messages.success(request, "Payment successful.")
            return redirect("catalogue:orders")

    total = sum(product.price for product in products)
    return render(
        request,
        "catalogue/checkout.html",
        {
            "form": form,
            "products": products,
            "total": total,
            "customer_address": initial["delivery_address"],
            "customer_postal_code": initial["delivery_postal_code"],
        },
    )
