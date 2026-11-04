from django.core.exceptions import ValidationError
from django.db import models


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
