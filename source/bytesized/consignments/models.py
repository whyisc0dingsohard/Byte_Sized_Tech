from django.core.exceptions import ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.utils import timezone
from django.db import models


class PricingSetting(models.Model): #a one row table that stores the pricing settings for the consignments
    commission_rate = models.DecimalField(
        max_digits=4,
        decimal_places=3,
        default=0.15,
        validators=[MinValueValidator(0), MaxValueValidator(1)],
    )
    listing_days = models.PositiveIntegerField(default=45)
    early_withdrawal_fee = models.DecimalField(
        max_digits=4,
        decimal_places=3,
        default=0.15,
        validators=[MinValueValidator(0), MaxValueValidator(1)],
    )
    storage_fee_per_week = models.PositiveIntegerField(default=5)
    return_days = models.PositiveIntegerField(default=7)

    def save(self, *args, **kwargs):
        self.pk = 1   # only one row can ever exist
        super().save(*args, **kwargs)

    @classmethod
    def get(cls):
        setting, _ = cls.objects.get_or_create(pk=1)   # creates it with the defaults if missing
        return setting


class Consignment(models.Model):
    CONDITION_QUESTIONS = {
        "powers_on": ["yes", "no"],
        "cosmetic_condition": ["new", "lightly_used", "used", "malfunction"],
        "repairs": ["none", "once", "multiple"],
        "warranty_left": [
            "none",
            "under_3_months",
            "3_to_6_months",
            "over_6_months",
        ],
    }
    HANDOVER_METHOD_CHOICES = [
        ("drop_off", "Drop off"),
        ("pick_up", "Pick up"),
    ]
    HANDOVER_TIMESLOT_CHOICES = [
        ("08:00-10:00", "8:00 AM - 10:00 AM"),
        ("10:00-12:00", "10:00 AM - 12:00 PM"),
        ("12:00-14:00", "12:00 PM - 2:00 PM"),
        ("14:00-16:00", "2:00 PM - 4:00 PM"),
        ("16:00-18:00", "4:00 PM - 6:00 PM"),
    ]
    STATUS_CHOICES = [
        ("quoted", "Quoted"),
        ("agreed", "Agreed"),
        ("received", "Received"),
        ("revised_price", "Revised price"),
        ("listed", "Listed"),
        ("sold", "Sold"),
        ("paid", "Paid"),
        ("return_to_owner", "Return to owner"),
        ("returned", "Returned"),
    ]

    seller = models.ForeignKey("accounts.User", on_delete=models.PROTECT)
    category = models.ForeignKey("catalogue.Category", on_delete=models.PROTECT)

    brand = models.CharField(max_length=50) #first fill
    model_name = models.CharField(max_length=100)
    serial_number = models.CharField(max_length=100, blank=True)
    specs_answers = models.JSONField(default=dict)
    condition_answers = models.JSONField(default=dict)
    handover_method = models.CharField(
        max_length=8,
        choices=HANDOVER_METHOD_CHOICES,
    )
    handover_timeslot = models.CharField(
        max_length=11,
        choices=HANDOVER_TIMESLOT_CHOICES,
    )
    handover_day = models.DateField(default=timezone.localdate)
    pickup_address = models.TextField(blank=True)
    pickup_postal_code = models.CharField(
        max_length=6,
        blank=True,
        validators=[RegexValidator(r"^\d{6}$", "Enter a 6-digit postal code.")],
    )
    commission_rate = models.DecimalField( #from price setting
            max_digits=4, decimal_places=3,
        )

    suggested_price = models.DecimalField( ##second fill
        max_digits=10, decimal_places=2, blank=True, null=True
    )
    agreed_price = models.DecimalField( #once agreed by seller
        max_digits=10, decimal_places=2, blank=True, null=True
    )

    status = models.CharField( #autofill
        max_length=20,
        choices=STATUS_CHOICES,
        default="quoted",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    received_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        condition_answers = self.condition_answers
        errors = {}

        if not isinstance(condition_answers, dict): #checks if condition_answers is a dictionary
            errors["condition_answers"] = "Condition answers must be an object."
        else:
            for question, options in self.CONDITION_QUESTIONS.items():
                if condition_answers.get(question) not in options:
                    errors["condition_answers"] = (
                        f"Choose a valid answer for '{question}'."
                    )
                    break

        if self.handover_method == "pick_up": #if pickup, must have address
            if not self.pickup_address.strip():
                errors["pickup_address"] = "Enter a pickup address."
            if not self.pickup_postal_code:
                errors["pickup_postal_code"] = "Enter a 6-digit postal code."

        today = timezone.localdate() #handover cannot be in the past
        if self._state.adding and self.handover_day and self.handover_day < today:
            errors["handover_day"] = "Handover day cannot be in the past."

        if self.status == "agreed":  #verify price is set and within range 
            if self.suggested_price is None or self.agreed_price is None:
                errors["agreed_price"] = "Set a price before agreeing."
            elif self.agreed_price <= 0 or self.agreed_price > self.suggested_price:
                errors["agreed_price"] = (
                    "Price must be above 0 and not more than the suggested price."
                )

        if errors:
            raise ValidationError(errors)
