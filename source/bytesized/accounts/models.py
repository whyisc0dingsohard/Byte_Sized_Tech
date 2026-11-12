from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models

STAFF_ROLES = ("delivery", "inspector", "support", "manager")
class User(AbstractUser):
    email = models.EmailField(unique=True)
    role = models.CharField(
        max_length=10,                       # "inspector" is 9 letters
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
        return self.role in STAFF_ROLES  # any staff job, used to switch the sidebar to staff links

    # what this staff member may do; the manager may do everything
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
    