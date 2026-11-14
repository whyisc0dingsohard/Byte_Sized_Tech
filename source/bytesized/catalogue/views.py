import re
from decimal import Decimal, InvalidOperation
from itertools import groupby
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import F, Q, prefetch_related_objects
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.core.exceptions import ValidationError
from accounts.decorators import manager_required, role_required
from .forms import BannerForm, CheckoutForm, ClaimOutcomeForm, ReturnRequestForm, ReviewForm, WarrantyClaimForm
from consignments.forms import spec_label
from consignments.models import Consignment, PricingSetting

from ml.recommender import recommend_for, similar_to

from .models import Banner, BrowsingEvent, Cart, Category, Order, Product, ReturnRequest, Review, Wishlist, WarrantyClaim


GRADES = ("A", "B", "C")
# sort choice in the URL -> (database ordering, label shown in the dropdown)
SORT_OPTIONS = {
    "newest": ("-listed_at", "Newest first"),
    "price_low": ("consignment__agreed_price", "Price: low to high"),
    "price_high": ("-consignment__agreed_price", "Price: high to low"),
}


def listed_products():
    # products that can be bought right now
    return Product.objects.filter(  
        expires_at__gt=timezone.now(),
        consignment__status="listed",
    ).select_related("consignment", "consignment__category", "consignment__inspection") #grabs their consignment & category in one query


def search_matches(query):
    # every word typed must appear in the brand, model or category name
    products = listed_products()
    for word in query.split():
        products = products.filter(
            Q(consignment__brand__icontains=word)
            | Q(consignment__model_name__icontains=word)
            | Q(consignment__category__name__icontains=word)
        )
    return products


def parse_price(text):
    # "12.5" -> Decimal, anything else (blank, letters, nan) -> None
    try:
        price = Decimal(text)
    except InvalidOperation:
        return None
    return price if price.is_finite() else None


def search(request):
    Consignment.expire_overdue_listings()
    query = request.GET.get("query", "").strip()
    grade = request.GET.get("grade", "")
    min_price = request.GET.get("min_price", "")
    max_price = request.GET.get("max_price", "")
    sort = request.GET.get("sort", "newest")
    category = request.GET.get("category", "")

    products = search_matches(query) #no words typed = every listed product
    if category.isdigit():
        products = products.filter(consignment__category_id=int(category)) #together with the words typed
    if grade in GRADES:
        products = products.filter(consignment__inspection__grade=grade)
    if parse_price(min_price) is not None:
        products = products.filter(consignment__agreed_price__gte=parse_price(min_price))
    if parse_price(max_price) is not None:
        products = products.filter(consignment__agreed_price__lte=parse_price(max_price))
    products = products.order_by(SORT_OPTIONS.get(sort, SORT_OPTIONS["newest"])[0])

    return render(
        request,
        "catalogue/search.html",
        {
            "query": query,
            "products": products,
            "grades": GRADES,
            "grade": grade,
            "menu_categories": Category.objects.order_by("name"), #the left menu and the Category dropdown
            "category": category,
            "min_price": min_price,
            "max_price": max_price,
            "sort": sort,
            "sort_options": [(key, label) for key, (_, label) in SORT_OPTIONS.items()],
        },
    )


def search_suggestions(request):
    # feeds the dropdown under the header search bar: the 3 newest matches
    query = request.GET.get("query", "").strip()
    products = search_matches(query)[:3] if query else []
    return JsonResponse({
        "results": [
            {
                "title": f"{product.consignment.brand.upper()} {product.consignment.model_name}",
                "price": f"{product.price:.2f}",
                "url": reverse("catalogue:product_detail", args=[product.pk]),
                "image": product.main_photo.url if product.main_photo else "",
            }
            for product in products
        ],
        "all_url": f"{reverse('catalogue:search')}?{urlencode({'query': query})}",
    })


def product_list(request):
    Consignment.expire_overdue_listings()
    products = listed_products().order_by("consignment__category__name", "-listed_at") #grouped by category, newest first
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
    recommended = recommend_for(request.user, products) #(product, reason) pairs picked by the ML model, empty if none
    return render(
        request,
        "catalogue/home.html",
        {"products": products, "sections": sections, "recommended": recommended, "menu_categories": Category.objects.order_by("name"), "banners": Banner.objects.all()},
    )


def help_page(request):
    # open to everyone, no login. Every number comes from the pricing settings, so the page stays correct if they change
    setting = PricingSetting.get()
    return render(
        request,
        "catalogue/help.html",
        {
            "commission_percent": setting.commission_rate * 100,
            "penalty_percent": setting.early_withdrawal_fee * 100,
            "listing_days": setting.listing_days,
            "return_days": setting.return_days,
            "grades": [
                ("A", setting.warranty_days_a, "Excellent condition. Looks and works like new, with at most very light signs of use."),
                ("B", setting.warranty_days_b, "Good condition. Works fully, with minor cosmetic wear such as small scratches or scuffs."),
                ("C", setting.warranty_days_c, "Fair condition. Works, with clear cosmetic wear or signs of age. Priced lower to match."),
            ],
        },
    )


def product_detail(request, pk):
    Consignment.expire_overdue_listings()
    product = get_object_or_404(
        Product.objects.select_related("consignment", "consignment__category"),
        pk=pk,
    )
    consignment = product.consignment
    # ?src=rec is on links in the "Recommended for you" row
    BrowsingEvent.log(request.user, product, "rec_click" if request.GET.get("src") == "rec" else "view")
    specs = [(spec_label(name), value) for name, value in consignment.specs_answers.items()] #e.g. ("VRAM (GB)", 8)
    available = product.is_available
    setting = PricingSetting.get()

    # Back link goes to the page the user came from; falls back to the catalogue
    back_url = request.META.get("HTTP_REFERER", "")
    if (
        not url_has_allowed_host_and_scheme(back_url, allowed_hosts={request.get_host()})
        or back_url.split("?")[0].endswith(request.path)  # came from this same page
    ):
        back_url = reverse("catalogue:home")
    if "/staff/inspect/" in back_url: #came from an inspection that is finished
        back_url = reverse("consignments:inspections")
    elif re.search(r"/staff/photos/\d+/", back_url): #came from the edit page after saving
        back_url = reverse("consignments:manage_photos")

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
            "return_days": setting.return_days, #the terms in force today, shown on the Warranty tab
            "warranty_days": setting.warranty_days_for(consignment.inspection.grade),
            "in_wishlist": request.user.is_authenticated and Wishlist.objects.filter(user=request.user, products=product).exists(),
            "similar": similar_to(product, listed_products(), request.user), #picked by the ML model, empty if none
        },
    )


@login_required
def cart(request):
    Consignment.expire_overdue_listings()
    user_cart, _ = Cart.objects.get_or_create(user=request.user)
    prefetch_related_objects([user_cart], "products__consignment__inspection") #inspection holds the photo
    total = sum(product.price for product in user_cart.products.all())
    return render(
        request,
        "catalogue/cart.html",
        {"cart": user_cart, "total": total},
    )


@login_required
def wishlist(request):
    Consignment.expire_overdue_listings()
    user_wishlist, _ = Wishlist.objects.get_or_create(user=request.user)
    products = list(user_wishlist.products.select_related("consignment__category", "consignment__inspection"))
    categories = sorted({product.consignment.category for product in products}, key=lambda category: category.name) #only categories with a saved item
    category = request.GET.get("category", "")
    if category.isdigit():
        products = [product for product in products if product.consignment.category_id == int(category)]
    return render(
        request,
        "catalogue/wishlist.html",
        {"products": products, "categories": categories, "category": category},
    )


@login_required
@require_POST
def add_to_wishlist(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if product.consignment.seller == request.user:
        messages.error(request, "You cannot save your own product.")
    else:
        user_wishlist, _ = Wishlist.objects.get_or_create(user=request.user)
        if user_wishlist.products.filter(pk=product.pk).exists():
            messages.info(request, "Item is already in your wishlist.")
        else:
            user_wishlist.add_product(product)
            messages.success(request, "Item added to your wishlist.")
    return redirect_back(request)


@login_required
@require_POST
def remove_from_wishlist(request, pk):
    user_wishlist = Wishlist.objects.filter(user=request.user).first()
    product = user_wishlist.products.filter(pk=pk).first() if user_wishlist else None
    if product is None:
        messages.info(request, "Item was already removed from your wishlist.")
    else:
        user_wishlist.remove_product(product)
        messages.success(request, "Item removed from your wishlist.")
    return redirect_back(request)


def redirect_back(request):
    # stay on the page the user came from (the product page or the wishlist page)
    back = request.META.get("HTTP_REFERER", "")
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        return redirect(back)
    return redirect("catalogue:wishlist")


def delivered_purchases(user):
    return ( 
        Order.objects.filter(buyer=user, status="delivered")
        .select_related("product__consignment__inspection", "return_request", "warranty_claim", "review")
        .order_by("-completed_date_time")
    )


def completed_sales(user):
    # sold or paid items, plus items relisted after a buyer returned them (so the returned sale still shows)
    consignments = (
        Consignment.objects.filter(seller=user)
        .filter(
            Q(status__in=("sold", "paid"))
            | Q(status="listed", product__orders__return_request__status="paid")
        )
        .select_related("inspection", "product")
        .prefetch_related("product__orders__return_request")
        .distinct()
    )
    return sorted(consignments, key=lambda consignment: consignment.product.order.order_at, reverse=True) #latest sale first


@login_required
def buy_history(request):
    return render(request, "catalogue/buy_history.html", {"bought": delivered_purchases(request.user)})


@login_required
def return_request(request, pk):
    order = get_object_or_404(Order, pk=pk, buyer=request.user)
    if not order.in_return_window:
        messages.error(request, "The return window for this order has closed.")
        return redirect("catalogue:history")
    if hasattr(order, "return_request"):
        messages.info(request, "You have already requested a return for this order.")
        return redirect("catalogue:history")
    if hasattr(order, "warranty_claim"):
        messages.error(request, "A return cannot be requested on an order with a warranty claim.")
        return redirect("catalogue:history")

    form = ReturnRequestForm(request.POST or None, order=order)
    if request.method == "POST" and form.is_valid():
        form.instance.order = order
        form.save()
        messages.success(request, "Return requested. We will arrange the collection with you.")
        return redirect("catalogue:history")
    return render(request, "catalogue/return_request.html", {"order": order, "form": form})


@login_required
def warranty_claim(request, pk):
    order = get_object_or_404(Order, pk=pk, buyer=request.user, status="delivered")
    if hasattr(order, "return_request"):
        messages.error(request, "A warranty claim cannot be made on an order with a return.")
        return redirect("catalogue:history")
    if hasattr(order, "warranty_claim"):
        messages.info(request, "You have already made a warranty claim for this order.")
        return redirect("catalogue:history")
    if not order.in_warranty_window:
        messages.error(request, "The warranty for this order has ended.")
        return redirect("catalogue:history")

    form = WarrantyClaimForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.instance.order = order
        form.save()
        messages.success(request, "Warranty claim submitted. We will review it and reply here.")
        return redirect("catalogue:history")
    return render(request, "catalogue/warranty_claim.html", {"order": order, "form": form})


@login_required
def rate_order(request, pk):
    order = get_object_or_404(Order, pk=pk, buyer=request.user, status="delivered")
    if hasattr(order, "review"):
        messages.info(request, "You have already rated this purchase.")
        return redirect("catalogue:history")

    form = ReviewForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.instance.order = order
        try:
            with transaction.atomic():  # if two submits arrive together, only the first is saved
                form.save()
        except IntegrityError:  # the database already has a review for this order
            messages.info(request, "You have already rated this purchase.")
            return redirect("catalogue:history")
        messages.success(request, "Thank you for rating your purchase.")
        return redirect("catalogue:history")
    return render(request, "catalogue/rate_order.html", {"order": order, "form": form})


@login_required
def sell_history(request):
    return render(request, "catalogue/sell_history.html", {"sold": completed_sales(request.user)})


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
            BrowsingEvent.log(request.user, product, "cart")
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
    Consignment.expire_overdue_listings()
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
    Consignment.expire_overdue_listings()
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
                        **Order.purchase_terms(product), #return days and warranty
                    )
                    product.consignment.product_paid() #updates status of product
                    BrowsingEvent.log(request.user, product, "purchase")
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

@role_required("inspector", "delivery")
def staff_orders(request):
    orders = (
        Order.objects.exclude(status="delivered")
        .select_related("product", "buyer")
        .order_by(F("to_delivery_date_time").asc(nulls_last=True), "order_at")  # soonest delivery first, pickups last
    )
    return render(request, "catalogue/staff_orders.html", {"orders": orders})


@role_required("inspector", "delivery")
@require_POST
def update_order(request, pk):
    order = get_object_or_404(Order, pk=pk)
    action = request.POST.get("action")
    action_roles = {"pack": "inspector", "deliver": "delivery", "complete": "delivery"}  # who may press each button
    if request.user.role != "manager" and request.user.role != action_roles.get(action):
        messages.error(request, "Your role can't do that step.")
        return redirect("catalogue:staff_orders")
    try:
        if action == "pack":
            order.mark_packed()
        elif action == "deliver":
            order.mark_delivering()
        elif action == "complete":
            order.mark_delivered()
        else:
            messages.error(request, "Invalid order action.")
            return redirect("catalogue:staff_orders")
        messages.success(request, f"Order {order.pk} is now {order.get_status_display().lower()}.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("catalogue:staff_orders")


@role_required("delivery", "support")
def staff_returns(request):
    returns = (
        ReturnRequest.objects.exclude(status="paid") #refunded returns are finished
        .select_related("order__product", "order__buyer")
        .order_by(F("scheduled_return_date").asc(nulls_last=True), "requested_at") #soonest pickup first, drop-offs last
    )
    return render(request, "catalogue/staff_returns.html", {"returns": returns})


@role_required("delivery", "support")
@require_POST
def update_return(request, pk):
    return_request = get_object_or_404(ReturnRequest, pk=pk)
    action = request.POST.get("action")
    action_roles = {"collect": "delivery", "refund": "support"} # who may press each button
    if request.user.role != "manager" and request.user.role != action_roles.get(action):
        messages.error(request, "Your role can't do that step.")
        return redirect("catalogue:staff_returns")
    try:
        if action == "collect":
            return_request.mark_collected()
            messages.success(request, f"Return for order {return_request.order.pk} marked collected.")
        elif action == "refund":
            return_request.mark_refunded()
            messages.success(request, f"Return for order {return_request.order.pk} marked refunded.")
        else:
            messages.error(request, "Invalid return action.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("catalogue:staff_returns")


@role_required("support")
def staff_claims(request):
    claims = (
        WarrantyClaim.objects.exclude(status="resolved")
        .select_related("order__product__consignment__inspection", "order__buyer")
        .order_by("submitted_at") #oldest claim first
    )
    return render(request, "catalogue/staff_claims.html", {"claims": claims})


@role_required("support")
@require_POST
def start_claim_review(request, pk):
    claim = get_object_or_404(WarrantyClaim, pk=pk)
    try:
        claim.start_review()
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("catalogue:staff_claims")
    return redirect("catalogue:review_claim", pk=claim.pk)


@role_required("support")
def review_claim(request, pk):
    claim = get_object_or_404(
        WarrantyClaim.objects.select_related("order__product__consignment__inspection", "order__buyer"),
        pk=pk,
        status="under_review", #only claims that have been started
    )
    form = ClaimOutcomeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        claim.resolve(form.cleaned_data["outcome"], form.cleaned_data["response"])
        messages.success(request, f"Claim for order {claim.order.pk} resolved: {claim.get_outcome_display()}.")
        return redirect("catalogue:staff_claims")
    inspection = claim.order.product.consignment.inspection
    return render(request, "catalogue/review_claim.html", {"claim": claim, "inspection": inspection, "form": form})


@manager_required
def staff_banners(request):
    add_form = BannerForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and add_form.is_valid():  # the "Add a slide" form at the bottom
        banner = add_form.save(commit=False)
        banner.position = Banner.objects.count() + 1  # new slides go last
        banner.save()
        messages.success(request, "Slide added at the end.")
        return redirect("catalogue:staff_banners")
    edit_forms = [(banner, BannerForm(instance=banner, prefix=f"banner{banner.pk}")) for banner in Banner.objects.all()]
    return render(request, "catalogue/staff_banners.html", {"edit_forms": edit_forms, "add_form": add_form})


@manager_required
@require_POST
def update_banner(request, pk):
    banner = get_object_or_404(Banner, pk=pk)
    form = BannerForm(request.POST, request.FILES, instance=banner, prefix=f"banner{banner.pk}")
    if form.is_valid():
        form.save()
        messages.success(request, f"Slide {banner.position} updated.")
    else:
        for errors in form.errors.values():  # show why, e.g. the wrong shape
            messages.error(request, f"Slide {banner.position} not changed: {errors[0]}")
    return redirect("catalogue:staff_banners")


@manager_required
@require_POST
def move_banner(request, pk, direction):
    banners = list(Banner.objects.all())
    index = next((i for i, banner in enumerate(banners) if banner.pk == pk), None)
    if index is None:  # the slide was already removed
        return redirect("catalogue:staff_banners")
    other = index - 1 if direction == "up" else index + 1
    if 0 <= other < len(banners):  # swap with the slide before or after it
        banners[index], banners[other] = banners[other], banners[index]
        for number, banner in enumerate(banners, start=1):
            if banner.position != number:
                banner.position = number
                banner.save(update_fields=["position"])
    return redirect("catalogue:staff_banners")


@manager_required
@require_POST
def delete_banner(request, pk):
    banner = get_object_or_404(Banner, pk=pk)
    banner.delete()  # the image file stays in media/banners, in case it is wanted again
    Banner.renumber()
    messages.success(request, "Slide removed.")
    return redirect("catalogue:staff_banners")
