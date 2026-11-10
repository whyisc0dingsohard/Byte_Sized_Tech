from django.core.exceptions import ValidationError
from django.db import models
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
    def price(self):
        return self.consignment.agreed_price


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
    product = models.OneToOneField(
        Product,
        on_delete=models.PROTECT,
        related_name="order",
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
    completed_date_time = models.DateTimeField(null=True, blank=True)

    def mark_packed(self):
        if self.status != "paid":
            raise ValidationError("order is not on status paid")
        self.status = "packed"
        self.save(update_fields=["status"])

    def mark_delivering(self, delivery_date_time):
        if self.status != "packed":
            raise ValidationError("order is not on status packed")
        self.status = "delivering"
        self.to_delivery_date_time = delivery_date_time
        self.save(update_fields=["status", "to_delivery_date_time"])

    def mark_delivered(self):
        if self.status != "delivering":
            raise ValidationError("order is not on status delivering")
        self.status = "delivered"
        self.completed_date_time = timezone.now()
        self.save(update_fields=["status", "completed_date_time"])                    # E: which two fields changed?
