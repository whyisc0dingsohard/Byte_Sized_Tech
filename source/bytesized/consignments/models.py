from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.utils import timezone
from django.db import models, transaction


def inspection_main_photo_path(instance, filename):
    return f"consignment/{instance.consignment.pk}_main_{filename}"


def inspection_other_photo_path(instance, filename):
    return f"consignment/{instance.inspection.consignment.pk}_{filename}"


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
    warranty_days_a = models.PositiveIntegerField(default=180) #warranty length by inspection grade (6 months, 3 months, 30 days)
    warranty_days_b = models.PositiveIntegerField(default=90)
    warranty_days_c = models.PositiveIntegerField(default=30)
    decision_days = models.PositiveIntegerField(default=30) #days a seller has to decide on an expired listing

    def save(self, *args, **kwargs):
        self.pk = 1   # only one row can ever exist
        super().save(*args, **kwargs)

    @classmethod
    def get(cls):
        setting, _ = cls.objects.get_or_create(pk=1)   # creates it with the defaults if missing
        return setting

    def warranty_days_for(self, grade):
        return {"A": self.warranty_days_a, "B": self.warranty_days_b, "C": self.warranty_days_c}[grade]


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
        ("expired", "Expired"),
        ("sold", "Sold"),
        ("paid", "Paid"),
        ("retrieve_in_store", "Retrieve in store"),
        ("returned", "Returned"),
    ]

    seller = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="consignments",
    )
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
    withdrawal_penalty = models.DecimalField( #set when the seller withdraws a listed item early
        max_digits=10, decimal_places=2, blank=True, null=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    received_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True) #when the manager paid the seller
    reminded_status = models.CharField(max_length=20, blank=True)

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

    def list_for_sale(self):
        from catalogue.models import Product       # imported here to avoid a circular import
        with transaction.atomic(): #changes all or nothing (either all changes are applied, or none are)
            now = timezone.now()
            expires_at = now + timedelta(days=PricingSetting.get().listing_days)
            product, created = Product.objects.get_or_create(consignment=self, defaults={"expires_at": expires_at})
            if not created: #a returned item passed its check again, so its listing starts again
                product.listed_at = now
                product.expires_at = expires_at
                product.save(update_fields=["listed_at", "expires_at"])
            self.status = "listed"
            self.save(update_fields=["status"])

    def accept_revised_price(self):
        if self.status != "revised_price":
            raise ValidationError("item is not on status revised_price")

        with transaction.atomic(): #changes all or nothing 
            self.agreed_price = self.inspection.revised_price
            self.save(update_fields=["agreed_price"])
            self.list_for_sale()

    def retrieve_in_store(self):
        # the seller chooses to take the item back, from a revised price or an expired listing
        if self.status not in ("revised_price", "expired"):
            raise ValidationError("item is not on status revised_price or expired")

        with transaction.atomic(): #changes all or nothing
            self.status = "retrieve_in_store"
            self.save(update_fields=["status"])

    last_expiry_check = None #when this server last ran the check below

    @classmethod
    def expire_overdue_listings(cls):
        # every listed item whose listing time is up becomes expired (called by the views on each visit)
        now = timezone.now()
        if cls.last_expiry_check and (now - cls.last_expiry_check).total_seconds() < 60:
            return #checked less than a minute ago, so skip the database
        cls.last_expiry_check = now

        cls.objects.filter(
            status="listed",
            product__expires_at__lte=timezone.now(),
        ).update(status="expired")

    @property
    def decision_days_left(self):
        # days left for the seller to decide, counted from the moment the listing expired
        deadline = self.product.expires_at + timedelta(days=PricingSetting.get().decision_days)
        return max((deadline - timezone.now()).days, 0)

    def relist(self, new_price):
        if self.status != "expired":
            raise ValidationError("item is not on status expired")
        if new_price <= 0 or new_price >= self.agreed_price:
            raise ValidationError("New price must be above 0 and lower than the current price.")

        with transaction.atomic(): #changes all or nothing
            now = timezone.now()
            self.agreed_price = new_price
            self.status = "listed"
            self.save(update_fields=["agreed_price", "status"])
            self.product.listed_at = now #the days listed count starts again
            self.product.expires_at = now + timedelta(days=PricingSetting.get().listing_days)
            self.product.save(update_fields=["listed_at", "expires_at"])

    @property
    def commission_amount(self):
        return (self.agreed_price * self.commission_rate).quantize(Decimal("0.01"))

    @property
    def seller_payout(self):
        return self.agreed_price - self.commission_amount

    MAIN_STEPS = ["Agreed", "Received", "Listed", "Sold", "Paid"]
    RETURN_STEPS = ["Agreed", "Received", "Retrieve in store", "Returned"] #the seller took the item back

    @property
    def timeline(self):
        # the steps for the strip on My Products, each {"name", "state_class"}. The last step reached is the current one.
        reached = {
            "agreed": 1, "received": 2, "revised_price": 2, "listed": 3, "expired": 3,
            "sold": 4, "paid": 5, "retrieve_in_store": 3, "returned": 4,
        }.get(self.status)
        if reached is None: #quoted: nothing agreed yet
            return []
        steps = self.RETURN_STEPS if self.status in ("retrieve_in_store", "returned") else self.MAIN_STEPS
        return [
            {"name": name, "state_class": "is-done is-current" if number == reached else "is-done" if number < reached else ""}
            for number, name in enumerate(steps, 1)
        ]

    @property
    def next_step(self):
        # one line on My Products saying what happens next
        if self.status == "sold":
            state = self.payout_state
            if state == "returned":
                return "The buyer returned this item or was refunded, so no payout is due for this sale."
            if state == "ready":
                return "Sold. Your payout is ready and will be paid soon."
            end = self.product.order.return_window_ends
            if end:
                return f"Sold. You are paid after the buyer's return window, which ends {timezone.localtime(end):%d %b %Y}."
            return "Sold. You are paid after the item is delivered and the buyer's return window ends."
        if self.status == "paid":
            if self.paid_at:
                return f"Paid on {timezone.localtime(self.paid_at):%d %b %Y}."
            return "Paid."
        if self.status == "listed":
            days = self.product.days_left
            return f"On sale, with {days} day{'s' if days != 1 else ''} left."
        return {
            "quoted": "Agree to the quote to continue.",
            "agreed": f"Hand your item over on {self.handover_day:%d %b %Y}.",
            "received": "We have your item and are inspecting it.",
            "revised_price": "Inspection changed your price. Accept the new price, or retrieve your item.",
            "expired": "Your listing expired. Relist it at a lower price, or retrieve your item.",
            "retrieve_in_store": "Collect your item in store.",
            "returned": "Your item has been given back to you.",
        }[self.status]

    @property
    def early_withdrawal_penalty(self):
        # the cost of withdrawing early: the early withdrawal fee rate applied to the agreed price
        fee_rate = Decimal(str(PricingSetting.get().early_withdrawal_fee))
        return (self.agreed_price * fee_rate).quantize(Decimal("0.01"))

    def withdraw_early(self):
        # the seller takes a listed item off sale before it sells and accepts the penalty
        withdrawn = Consignment.objects.filter( #only if it is still on sale, so a buyer who pays first wins
            pk=self.pk,
            status="listed",
            product__expires_at__gt=timezone.now(),
        ).update(status="retrieve_in_store", withdrawal_penalty=self.early_withdrawal_penalty)
        if not withdrawn:
            raise ValidationError("item is not on sale any more")

    def product_paid(self):
        self.status = "sold"
        self.save(update_fields=["status"])

    def relist_after_return(self):
        # the buyer returned this item and we have it back, so the same listing goes on sale again for a full
        # listing period, at the same price. Only a sold item is relisted (a paid one was settled before the return).
        if self.status != "sold":
            return
        with transaction.atomic(): #changes all or nothing
            now = timezone.now()
            self.status = "listed"
            self.save(update_fields=["status"])
            self.product.listed_at = now #the days listed count starts again
            self.product.expires_at = now + timedelta(days=PricingSetting.get().listing_days)
            self.product.save(update_fields=["listed_at", "expires_at"])

    def reinspect_after_return(self):
        # the buyer returned this item as faulty, not as described or for another reason, so it goes back
        # to the inspector before it can go on sale again
        if self.status != "sold":
            return
        self.status = "received"
        self.received_at = timezone.now()
        self.save(update_fields=["status", "received_at"])

    @property
    def returned_for_check(self):
        # the buyer's return request, while a returned item waits for the inspector, else None
        if self.status != "received" or not hasattr(self, "product"):
            return None
        order = self.product.order
        return getattr(order, "return_request", None) if order else None

    @property
    def relisted_after_return(self):
        # true while this listing is a relisting of an item a buyer returned
        return self.status == "listed" and any(
            getattr(order, "return_request", None) is not None and order.return_request.status == "paid"
            for order in self.product.orders.all()
        )

    def mark_received(self):
        if self.status != "agreed":
            raise ValidationError("item is not on status agreed")
        self.status = "received"
        self.received_at = timezone.now()
        self.save(update_fields=["status", "received_at"])

    @property
    def payout_state(self):
        # where the seller's money stands: "waiting" (return window still open), "ready",
        # "paid", "returned" (the buyer returned it or got a warranty refund), or None if not sold
        if self.status == "paid":
            return "paid"
        if self.relisted_after_return: #the earlier sale was refunded, so nothing is owed for it
            return "returned"
        if self.status != "sold":
            return None
        order = getattr(getattr(self, "product", None), "order", None)
        if order is None or order.status != "delivered" or order.in_return_window:
            return "waiting"
        claim = getattr(order, "warranty_claim", None)
        if hasattr(order, "return_request") or (claim and claim.outcome == "refund"):
            return "returned"
        return "ready"

    @classmethod
    def ready_for_payout(cls):
        # sold items whose return window has closed and that were not returned or refunded
        sold = (
            cls.objects.filter(status="sold")
            .select_related("seller__customer_profile", "product")
            .prefetch_related("product__orders__return_request", "product__orders__warranty_claim") #a product can have several orders
            .order_by("pk")
        )
        return [consignment for consignment in sold if consignment.payout_state == "ready"]

    def mark_paid(self):
        if self.payout_state != "ready":
            raise ValidationError("item is not ready for payout")
        self.status = "paid"
        self.paid_at = timezone.now()
        self.save(update_fields=["status", "paid_at"])

    def mark_returned(self):
        if self.status != "retrieve_in_store":
            raise ValidationError("item is not on status retrieve_in_store")
        self.status = "returned"
        self.save(update_fields=["status"])

    def mark_reminded(self):
        self.reminded_status = self.status
        self.save(update_fields=["reminded_status"])

    @classmethod
    def needing_reminder(cls):
        # items whose seller still needs a message about their current status (used by the reminders page and staff home)
        return (
            cls.objects
            .filter(status__in=["expired", "retrieve_in_store", "revised_price"])
            .exclude(reminded_status=models.F("status"))
        )


class Inspection(models.Model):
    GRADE_CHOICES = [
        ("A", "A"),
        ("B", "B"),
        ("C", "C"),
        ("Fail", "Fail"),
    ]

    consignment = models.OneToOneField(
        Consignment,
        on_delete=models.CASCADE,
        related_name="inspection",
    )
    brand = models.CharField(max_length=50)
    model_name = models.CharField(max_length=100)
    serial_number = models.CharField(max_length=100) 
    specs_answers = models.JSONField(default=dict)
    condition_answers = models.JSONField(default=dict)
    revised_price = models.DecimalField(max_digits=10, decimal_places=2) #by calculated given grade
    grade = models.CharField(max_length=4, choices=GRADE_CHOICES)
    notes = models.TextField(blank=True)
    inspected_at = models.DateTimeField(auto_now_add=True)
    main_photo = models.ImageField(upload_to=inspection_main_photo_path)


class InspectionPhoto(models.Model): #optional extra photos, as many as the inspector uploads
    inspection = models.ForeignKey(
        Inspection,
        on_delete=models.CASCADE,
        related_name="other_photos",
    )
    image = models.ImageField(upload_to=inspection_other_photo_path)
