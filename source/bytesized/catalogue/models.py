from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone


def validate_category_spec(value): #should never occur
    if not isinstance(value, dict):
        raise ValidationError("Category specifications must be a dictionary.")
    if not value:
        raise ValidationError("Category specifications cannot be empty.")

    for key, kind in value.items():
        if kind not in ("str", "int") and not isinstance(kind, list):
            raise ValidationError(f"'{key}' must be 'str', 'int' or a list of choices.")


class Category(models.Model):
    name = models.CharField(max_length=50, unique=True)
    category_spec = models.JSONField(
        validators=[validate_category_spec],
    )

    def __str__(self):
        return self.name


class Product(models.Model):
    consignment = models.OneToOneField(
        "consignments.Consignment",
        on_delete=models.PROTECT,
        related_name="product",
    )
    listed_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        ordering = ["-listed_at"]

    def __str__(self):
        return f"{self.consignment.brand} {self.consignment.model_name}"

    @property
    def order(self):
        # the latest order for this product, or None (the one that matters: an earlier order was returned)
        orders = list(self.orders.all()) #uses prefetched orders when the view asked for them
        return max(orders, key=lambda order: order.order_at) if orders else None

    @property
    def price(self):
        return self.consignment.agreed_price

    @property
    def discount_percent(self):
        """How far the listed price is below the estimated (suggested) price, in %."""
        estimated = self.consignment.suggested_price
        if not estimated or estimated <= self.price:
            return 0
        return round((estimated - self.price) / estimated * 100)

    @property
    def is_available(self):
        return self.consignment.status == "listed" and self.expires_at > timezone.now()

    @property
    def days_left(self):
        return max((self.expires_at - timezone.now()).days, 0)

    @property
    def days_listed(self):
        return (timezone.now() - self.listed_at).days

    @property
    def main_photo(self):
        """The inspection's main photo, or None if the item has no inspection."""
        inspection = getattr(self.consignment, "inspection", None)
        return inspection.main_photo if inspection else None

    @property
    def photos(self):
        """The main photo first, then any other photos."""
        inspection = getattr(self.consignment, "inspection", None)
        if inspection is None:
            return []
        return [inspection.main_photo] + [p.image for p in inspection.other_photos.all()]


class Cart(models.Model):
    user = models.OneToOneField(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="cart",
    )
    products = models.ManyToManyField(
        Product,
        blank=True,
        related_name="carts",
    )

    def add_product(self, product):
        self.products.add(product)

    def remove_product(self, product):
        self.products.remove(product)

    def clear(self):
        self.products.clear()


class Wishlist(models.Model):
    # works like the Cart: one per customer, holding the products they want to keep an eye on
    user = models.OneToOneField(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="wishlist",
    )
    products = models.ManyToManyField(
        Product,
        blank=True,
        related_name="wishlists",
    )

    def add_product(self, product):
        self.products.add(product)

    def remove_product(self, product):
        self.products.remove(product)


class Order(models.Model):
    DELIVERY_METHOD_CHOICES = [
        ("pickup", "Pickup"),
        ("delivery", "Delivery"),
    ]
    STATUS_CHOICES = [
        ("paid", "Paid"),
        ("packed", "Packed"),
        ("delivering", "Delivering"),
        ("delivered", "Delivered"),
    ]

    buyer = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="orders",
    )
    product = models.ForeignKey( #a product can be sold again after a return, so it can have more than one order
        Product,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    order_at = models.DateTimeField(default=timezone.now)
    delivery_method = models.CharField(
        max_length=8,
        choices=DELIVERY_METHOD_CHOICES,
    )
    delivery_address = models.TextField(blank=True)
    delivery_postal_code = models.CharField(max_length=6, blank=True)
    to_delivery_date_time = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default="paid",
    )
    completed_date_time = models.DateTimeField(null=True, blank=True) #the delivery date, set when delivered
    return_days = models.PositiveIntegerField(default=0) #the terms in force when the order was placed (see purchase_terms)
    warranty_days = models.PositiveIntegerField(default=0)
    price = models.DecimalField(max_digits=10, decimal_places=2) #what the buyer paid, kept even if the item is relisted at a new price
    commission = models.DecimalField(max_digits=10, decimal_places=2) #the store's cut of this sale
    
    def mark_packed(self):
        if self.status != "paid":
            raise ValidationError("order is not on status paid")
        self.status = "packed"
        self.save(update_fields=["status"])

    def mark_delivering(self):
        if self.status != "packed":
            raise ValidationError("order is not on status packed")
        self.status = "delivering"
        self.save(update_fields=["status"])

    def mark_delivered(self):
        if self.status != "delivering":
            raise ValidationError("order is not on status delivering")
        self.status = "delivered"
        self.completed_date_time = timezone.now()
        self.save(update_fields=["status", "completed_date_time"])

    @staticmethod
    def purchase_terms(product):
        # the return and warranty days that apply today, and the price and commission, copied onto the order
        # so later changes to the settings or a relisting at a new price do not touch it
        from consignments.models import PricingSetting

        setting = PricingSetting.get()
        return {
            "return_days": setting.return_days,
            "warranty_days": setting.warranty_days_for(product.consignment.inspection.grade),
            "price": product.consignment.agreed_price,
            "commission": product.consignment.commission_amount,
        }

    def save(self, *args, **kwargs):
        if self.price is None: #an order made without purchase_terms still keeps the price it sold at
            self.price = self.product.consignment.agreed_price
            self.commission = self.product.consignment.commission_amount
        super().save(*args, **kwargs)

    @property
    def seller_payout(self):
        return self.price - self.commission

    @property
    def returned(self):
        # the buyer sent it back, or a warranty claim ended in a refund, so the seller is not paid for this sale
        claim = getattr(self, "warranty_claim", None)
        return hasattr(self, "return_request") or (claim is not None and claim.outcome == "refund")

    @property
    def payout_state(self):
        # where the seller's money for this sale stands (see Consignment.payout_state)
        if self != self.product.order: #an earlier sale of a relisted item was always returned
            return "returned"
        if self.product.consignment.status == "paid": #the seller was paid, even if a warranty refund came later
            return "paid"
        if self.returned:
            return "returned"
        return self.product.consignment.payout_state

    @property
    def return_window_ends(self):
        if self.completed_date_time is None: #not delivered yet
            return None
        return self.completed_date_time + timedelta(days=self.return_days)

    @property
    def warranty_window_ends(self):
        if self.completed_date_time is None:
            return None
        return self.completed_date_time + timedelta(days=self.warranty_days)

    @property
    def in_return_window(self):
        ends = self.return_window_ends
        return ends is not None and timezone.now() < ends

    @property
    def in_warranty_window(self):
        ends = self.warranty_window_ends
        return ends is not None and timezone.now() < ends


class ReturnRequest(models.Model):
    REASON_CHOICES = [
        ("not_as_described", "Item not as described"),
        ("faulty", "Faulty or not working"),
        ("changed_mind", "Changed my mind"),
        ("other", "Other"),
    ]
    STATUS_CHOICES = [
        ("arranging", "Arranging collection date / delivery to store"),
        ("collected", "Collected"),
        ("paid", "Refunded"),
    ]
    METHOD_CHOICES = [
        ("pickup", "Pick up at my address"),
        ("dropoff", "I will drop it off at the store"),
    ]

    order = models.OneToOneField(
        Order,
        on_delete=models.PROTECT,
        related_name="return_request",
    )
    reason = models.CharField(max_length=20, choices=REASON_CHOICES)
    details = models.TextField(blank=True) #required when the reason is "other"
    return_method = models.CharField(max_length=7, choices=METHOD_CHOICES, default="dropoff")
    scheduled_return_date = models.DateField(null=True, blank=True) #only for pickup, the day we collect
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="arranging")
    requested_at = models.DateTimeField(default=timezone.now)
    collected_at = models.DateTimeField(null=True, blank=True) #the "returned on" date, set when collected
    refunded_at = models.DateTimeField(null=True, blank=True) #set when paid

    def mark_collected(self):
        # delivery staff picked it up from the buyer, or the buyer dropped it off at the store
        if self.status != "arranging":
            raise ValidationError("return is not waiting to be collected")
        self.status = "collected"
        self.collected_at = timezone.now()
        self.save(update_fields=["status", "collected_at"])

    def mark_refunded(self):
        # support staff paid the buyer back, only once the item is back with us
        if self.status != "collected":
            raise ValidationError("return has not been collected yet")
        # the item is back with us and the buyer is paid. All or nothing.
        with transaction.atomic():
            self.status = "paid"
            self.refunded_at = timezone.now()
            self.save(update_fields=["status", "refunded_at"])
            self.put_back()

    def put_back(self):
        # a change of mind goes straight back on sale; anything else could be a fault, so the inspector checks it first
        consignment = self.order.product.consignment
        if self.reason == "changed_mind":
            consignment.relist_after_return()
        else:
            consignment.reinspect_after_return()


class WarrantyClaim(models.Model):
    FAULT_CHOICES = [
        ("no_power", "Won't power on"),
        ("performance", "Performance or overheating issue"),
        ("hardware", "Physical or hardware fault"),
        ("other", "Other"),
    ]
    STATUS_CHOICES = [
        ("submitted", "Claim submitted"),
        ("under_review", "Under review"),
        ("resolved", "Resolved"),
    ]
    OUTCOME_CHOICES = [
        ("repair", "Repair"),
        ("replace", "Replacement"),
        ("refund", "Refund"),
        ("rejected", "Claim not accepted"),
    ]

    order = models.OneToOneField(
        Order,
        on_delete=models.PROTECT,
        related_name="warranty_claim", #one claim for each order
    )
    fault = models.CharField(max_length=12, choices=FAULT_CHOICES)
    details = models.TextField()
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="submitted")
    outcome = models.CharField(max_length=8, choices=OUTCOME_CHOICES, blank=True) #set when resolved
    response = models.TextField(blank=True) #the short description of the outcome shown to the buyer
    submitted_at = models.DateTimeField(default=timezone.now)
    resolved_at = models.DateTimeField(null=True, blank=True)

    def start_review(self):
        # support staff picked up the claim, so the buyer sees "under review"
        if self.status != "submitted":
            raise ValidationError("claim is not waiting for review")
        self.status = "under_review"
        self.save(update_fields=["status"])

    def resolve(self, outcome, response):
        # support staff decided the outcome and wrote the message the buyer sees
        if self.status != "under_review":
            raise ValidationError("claim is not under review")
        self.status = "resolved"
        self.outcome = outcome
        self.response = response
        self.resolved_at = timezone.now()
        self.save(update_fields=["status", "outcome", "response", "resolved_at"])


class Review(models.Model):
    # the buyer rates how well the item matched its description, which shows how good our inspections are
    RATING_CHOICES = [
        (5, "5 - Exactly as described"),
        (4, "4"),
        (3, "3"),
        (2, "2"),
        (1, "1 - Not as described"),
    ]

    order = models.OneToOneField(
        Order,
        on_delete=models.PROTECT,
        related_name="review", #one rating for each order
    )
    rating = models.PositiveSmallIntegerField(choices=RATING_CHOICES)
    COMMENT_MAX_LENGTH = 500
    comment = models.TextField(blank=True, max_length=COMMENT_MAX_LENGTH)  # the form refuses longer comments
    created_at = models.DateTimeField(default=timezone.now)

    @property
    def stars(self):
        # e.g. 4 -> "★★★★☆"
        return "★" * self.rating + "☆" * (5 - self.rating)

    @staticmethod
    def average():
        # (average rating to 1 decimal place, number of ratings), or (None, 0) when there are none yet
        result = Review.objects.aggregate(avg=models.Avg("rating"), count=models.Count("id"))
        if result["count"] == 0:
            return None, 0
        return round(result["avg"], 1), result["count"]


class BrowsingEvent(models.Model):
    # One row each time a customer views, carts or buys a product. The recommendation
    # model (ml/recommender.py) learns the customer's taste from these rows.
    EVENT_CHOICES = [
        ("view", "Viewed"),
        ("rec_click", "Opened from Recommended for you"),
        ("cart", "Added to cart"),
        ("purchase", "Bought"),
    ]

    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE, #deleting an account deletes its browsing history
        related_name="browsing_events",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL, #keep the event when a sold product is removed
        null=True,
        blank=True,
        related_name="+",
    )
    event_type = models.CharField(max_length=10, choices=EVENT_CHOICES)
    # copies of the product's details at the time, since a product changes and sells but the event should not
    category = models.CharField(max_length=100)
    brand = models.CharField(max_length=50)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    discount_percent = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"] #newest first

    @classmethod
    def log(cls, user, product, event_type):
        """Record what a logged-in customer did. Visitors and staff are not recorded."""
        if not user.is_authenticated or user.role != "customer":
            return
        cls.objects.create(
            user=user,
            product=product,
            event_type=event_type,
            category=product.consignment.category.name,
            brand=product.consignment.brand,
            price=product.price,
            discount_percent=product.discount_percent,
        )


class Banner(models.Model):
    # One slide of the banner at the top of the catalogue page. The manager adds, removes,
    # reorders and replaces them; the page shows them in position order.
    WIDTH, HEIGHT = 2000, 700  # the shape every banner image must have (about 20 : 7), so slides line up
    RATIO_TOLERANCE = 0.03     # 3%: a few pixels off is fine, a different shape is not

    image = models.ImageField(upload_to="banners/")
    alt_text = models.CharField(
        "Description", max_length=150,
        help_text="What the banner says, for screen readers and if the image fails to load.",
    )
    position = models.PositiveIntegerField(default=0)  # 1 = first slide

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return f"Slide {self.position}: {self.alt_text}"

    @classmethod
    def renumber(cls):
        """Number the slides 1, 2, 3 ... in their current order, with no gaps."""
        for number, banner in enumerate(cls.objects.all(), start=1):
            if banner.position != number:
                banner.position = number
                banner.save(update_fields=["position"])
