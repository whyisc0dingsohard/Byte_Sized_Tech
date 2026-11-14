from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models, transaction

STAFF_ROLES = ("delivery", "inspector", "support", "manager")
class User(AbstractUser):
    email = models.EmailField(unique=True)
    role = models.CharField(
        max_length=10,
        choices=[
            ("customer", "Customer"),
            ("delivery", "Delivery"),
            ("inspector", "Inspector"),
            ("support", "Support"),
            ("manager", "Manager"),
        ],
        default="customer",
    )

    @property
    def is_staff_role(self):
        return self.role in STAFF_ROLES

    @property
    def can_deliver(self):
        return self.role in ("delivery", "manager")

    @property
    def can_inspect(self):
        return self.role in ("inspector", "manager")

    @property
    def can_support(self):
        return self.role in ("support", "manager")

    @property
    def is_manager(self):
        return self.role == "manager"

    def open_items(self):
        """What still stops this customer deleting their account: a list of (what, condition, [item names]).
        Groups with nothing in them are left out, so an empty list means they can delete."""
        from catalogue.models import Order
        from consignments.models import Consignment  # here, not at the top, to avoid a circular import

        def name(consignment):
            return f"{consignment.brand.upper()} {consignment.model_name}"

        orders, returns, claims = [], [], []
        for order in Order.objects.filter(buyer=self).select_related("product__consignment"):
            if order.status != "delivered":
                orders.append(name(order.product.consignment))
            elif hasattr(order, "return_request") and order.return_request.status != "paid":
                returns.append(name(order.product.consignment))
            elif hasattr(order, "warranty_claim") and order.warranty_claim.status != "resolved":
                claims.append(name(order.product.consignment))

        selling, payouts = [], []
        open_statuses = ["agreed", "received", "revised_price", "listed", "expired", "retrieve_in_store", "sold"]
        for consignment in Consignment.objects.filter(seller=self, status__in=open_statuses):
            if consignment.status != "sold":
                selling.append(name(consignment))
            elif consignment.payout_state != "returned": #a sale refunded under warranty owes them nothing
                payouts.append(name(consignment))

        groups = [
            ("Orders to receive", "Each must be delivered to you.", orders),
            ("Returns", "Each must be collected and refunded.", returns),
            ("Warranty claims", "Each must be resolved.", claims),
            ("Products you are selling", "Each must be sold and paid out, or returned to you.", selling),
            ("Payouts to receive", "Each must be paid out to you.", payouts),
        ]
        return [group for group in groups if group[2]]

    def delete_account(self):
        """Remove this customer's personal details. The row stays, so their orders and payouts stay as anonymous
        records (orders and consignments point at it and cannot lose it). All or nothing."""
        from catalogue.models import BrowsingEvent, Cart, Order, Review, Wishlist
        from consignments.models import Consignment

        with transaction.atomic():
            Consignment.objects.filter(seller=self, status="quoted").delete()  # drafts nobody agreed to
            Consignment.objects.filter(seller=self).update(pickup_address="", pickup_postal_code="")
            Order.objects.filter(buyer=self).update(delivery_address="", delivery_postal_code="")
            BrowsingEvent.objects.filter(user=self).delete()
            Cart.objects.filter(user=self).delete()
            Wishlist.objects.filter(user=self).delete()
            Review.objects.filter(order__buyer=self).delete()  # their ratings and comments, which could name them
            CustomerProfile.objects.filter(user=self).delete()

            # no other account can already have these: usernames cannot contain "#" and every email needs an "@".
            # The pk keeps each one unique, and the real email is freed for a new signup
            self.username = f"deleted#{self.pk}"
            self.email = f"deleted#{self.pk}"
            self.first_name = ""
            self.last_name = ""
            self.is_active = False  # blocks login
            self.set_unusable_password()
            self.save()


class CustomerProfile(models.Model):
    singapore_mobile_validator = RegexValidator(
        regex=r"^[89]\d{7}$",
        message="Enter an 8-digit Singapore mobile number starting with 8 or 9.",
    )
    postal_code_validator = RegexValidator(
        regex=r"^\d{6}$",
        message="Enter a 6-digit postal code.",
    )

    PAYOUT_METHOD_CHOICES = [
        ("paynow", "PayNow"),
        ("paylah", "PayLah"),
        ("cash", "Cash"),
    ]

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="customer_profile",
    )
    phone_number = models.CharField(
        max_length=8,
        blank=True,
        validators=[singapore_mobile_validator],
    )
    sms_reminders = models.BooleanField(default=False, blank=True)
    payout_method = models.CharField(
        max_length=6,
        choices=PAYOUT_METHOD_CHOICES,
        default="cash",
    )
    payout_number = models.CharField(
        max_length=8,
        blank=True,
        validators=[singapore_mobile_validator],
    )
    address_line = models.CharField(max_length=255, blank=True)
    postal_code = models.CharField(
        max_length=6,
        blank=True,
        validators=[postal_code_validator],
    )

    def clean(self):
        errors = {}
        if self.payout_method in ("paynow", "paylah") and not self.payout_number:
            errors["payout_number"] = (
                "A payout number is required for PayNow or PayLah."
            )
        elif self.payout_number and self.payout_method == "cash":
            errors["payout_method"] = (
                "Reminder: select PayNow or PayLah when providing a payout number."
            )

        if errors:
            raise ValidationError(errors)
    