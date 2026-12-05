"""
seed_demo - fills the database with demo customers and consignments at every stage.

Run after migrate:   python manage.py seed_demo
Safe to run more than once: users are matched by username and consignments by their
"demo-NNN" serial number, so anything that already exists is skipped.

Every product has real photos in media/products/<folder>/ (see catalogue/seed_data.py);
the seed copies them into each inspection. A product with no photos stops the seed.

What this demo covers (current capabilities):
  * customers who can log in, sell, agree a quote and use My Products
  * one staff login per role (delivery, inspector, support, manager); each sees only
    the staff pages for their job, and the manager sees all of them
  * 9 listed products on the catalogue (one expires soon), each with real photos
  * a revised-price notice waiting for jason, plus one accepted and one declined
    through the real accept_revised_price / retrieve_in_store methods
  * carts already filled for aisha and jason, including a sold product in aisha's
    cart so the "no longer available" check at checkout can be tried
  * four orders, one for each order status (paid, packed, delivering, delivered),
    made by buyers with delivery and pickup, behind the sold and paid products;
    each buyer sees theirs on the My Orders page
  * three return requests so Buy History shows each stage: aisha's pickup being arranged,
    jason's dropped off and collected, and jason's refunded. jason's Corsair frame (demo-041)
    is delivered with no return, so he can lodge one himself
  * two more delivered products for jason: demo-046 has an open warranty and no claim, so he
    can raise one, and demo-047 has a warranty claim that was rejected, with the reason
  * three 4 and 5 star ratings for the footer rating card. jason's demo-041 is left unrated
    so he can rate it himself

WHAT IS STILL MISSING (not built yet, so not demoed):
  * staff pages that move an order along (packed -> delivering -> delivered) and set
    its delivery date; the seeded order statuses are set directly
  * Payout to the seller (what the "paid" consignment status should mean)
  * a "receive" step: nothing in the app moves agreed -> received yet, the seed
    sets it directly
  * Consignment.apply_inspection(): the inspect view still does this inline
  * product detail page, search, filters and sort on the catalogue
  * retraining the recommendation model on real browsing events (the staff Retrain
    button is shown but pending)
  * staff pages for packing, shipping, delivery and support
  * what happens when a seller does not answer an expired listing within decision_days
    (and the storage fee for it)
  * PricingSetting fields from the plan: revised_price_threshold, decision_days,
    cart_hold_minutes, cart_max_items
"""

from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import CustomerProfile, User
from catalogue.forms import SLOT_STARTS
from catalogue.models import BrowsingEvent, Cart, Category, Order, Product, ReturnRequest, Review, WarrantyClaim, Wishlist
from consignments.models import Consignment, Inspection, InspectionPhoto, PricingSetting

# Real product photos live in media/products/<product id>/1.webp, 2.webp ... for example
# media/products/demo-001/ (see media/products/README.txt). Every product must have some.
SEED_IMAGES_DIR = Path(settings.MEDIA_ROOT) / "products"
IMAGE_SUFFIXES = (".webp", ".jpg", ".jpeg", ".png")

# ---------------------------------------------------------------- customers
# One staff account per role (see STAFF_ROLES in accounts/models.py).
# Log in at /staff/login/ (the staff login page).
STAFF = [
    {"username": "delivery1", "email": "delivery1@example.com", "password": "qwertyuiop1!",
     "first_name": "Demo Delivery", "role": "delivery"},
    {"username": "inspector1", "email": "inspector1@example.com", "password": "qwertyuiop1!",
     "first_name": "Demo Inspector", "role": "inspector"},
    {"username": "support1", "email": "support1@example.com", "password": "qwertyuiop1!",
     "first_name": "Demo Support", "role": "support"},
    {"username": "manager1", "email": "manager1@example.com", "password": "qwertyuiop1!",
     "first_name": "Demo Manager", "role": "manager"},
]

# Carts that are filled in for the demo (serials of the items in each cart).
# demo-015 is already sold, so it is "no longer available": try checking it out.
CARTS = {
    "aisha": ["demo-002", "demo-005", "demo-015"],
    "jason": ["demo-001", "demo-004"],
}

DEMO_PASSWORD = "qwertyuiop1!"   # janson
JASON_PASSWORD = "password"      # jason: simple on purpose, for easy demo access
FAKE_PASSWORD = "demopass123"    # the made-up customers

CUSTOMERS = [
    {
        "username": "jason", "email": "jason@example.com", "password": JASON_PASSWORD,
        "first_name": "Jason", "last_name": "",
        "profile": {
            "phone_number": "81234567", "sms_reminders": True,
            "payout_method": "paynow", "payout_number": "81234567",
            "address_line": "Block 100 Demo Avenue 1 #01-01", "postal_code": "123456",
        },
    },
    {
        "username": "janson", "email": "janson@example.com", "password": DEMO_PASSWORD,
        "first_name": "Janson", "last_name": "",
        "profile": {
            "phone_number": "82345678", "sms_reminders": True,
            "payout_method": "paylah", "payout_number": "82345678",
            "address_line": "Block 200 Demo Street 2 #02-02", "postal_code": "234567",
        },
    },
    {
        "username": "aisha", "email": "aisha.rahman@example.com", "password": FAKE_PASSWORD,
        "first_name": "Aisha", "last_name": "Rahman",
        "profile": {
            "phone_number": "91234567", "sms_reminders": False,
            "payout_method": "cash", "payout_number": "",
            "address_line": "12 Sample Road #03-14", "postal_code": "345678",
        },
    },
    {
        "username": "wei_ming", "email": "wei.ming.tan@example.com", "password": FAKE_PASSWORD,
        "first_name": "Wei Ming", "last_name": "Tan",
        "profile": {
            "phone_number": "92345678", "sms_reminders": True,
            "payout_method": "paynow", "payout_number": "92345678",
            "address_line": "45 Example Lane #10-05", "postal_code": "456789",
        },
    },
    {
        "username": "priya", "email": "priya.nair@example.com", "password": FAKE_PASSWORD,
        "first_name": "Priya", "last_name": "Nair",
        "profile": {
            "phone_number": "83456789", "sms_reminders": True,
            "payout_method": "paylah", "payout_number": "83456789",
            "address_line": "7 Placeholder Walk #07-21", "postal_code": "567890",
        },
    },
]

# ------------------------------------------------------------- consignments
# Answers use the same lowercase text the sell form saves for brand, model and serial.

from catalogue.seed_data import ITEMS  # noqa: E402  (the demo product list)

# Return requests on delivered orders, one for each way a return can look on Buy History.
# requested / scheduled (pickup day) / collected / refunded: days after delivery (None = not yet).
RETURNS = {
    # aisha, delivered 2 days ago: pickup at her address booked for 3 days from now (5 days after delivery), still arranging
    "demo-016": {"reason": "faulty", "details": "Side panel does not close properly.", "method": "pickup",
                 "requested": 1, "scheduled": 5, "collected": None, "refunded": None},
    # wei_ming bought jason's demo-049 3 days ago and returned it: collected, refund not paid yet
    "demo-049": {"reason": "changed_mind", "details": "", "method": "dropoff",
                 "requested": 1, "scheduled": None, "collected": 2, "refunded": None},
    # jason, delivered 20 days ago: dropped off at the store and refunded, so it waits for the inspector to check it again
    "demo-042": {"reason": "not_as_described", "details": "", "method": "dropoff",
                 "requested": 2, "scheduled": None, "collected": 4, "refunded": 5},
    # jason, delivered 200 days ago: picked up from his address and refunded
    "demo-043": {"reason": "changed_mind", "details": "", "method": "pickup",
                 "requested": 1, "scheduled": 3, "collected": 3, "refunded": 5},
}

# Warranty claims on delivered orders. submitted / resolved: days after delivery.
# Browsing history so the "Recommended for you" row shows for these customers.
# Each looks at listed products in these categories over the last few days, favourite brands first.
BROWSING = {
    "jason": {"categories": ["CPU Cooler", "PC Case"], "brands": ["corsair"]},  # builds PCs, likes Corsair
    "aisha": {"categories": ["Graphics Card", "Monitor"], "brands": ["msi"]},   # gamer
}

WARRANTY_CLAIMS = {
    # jason, delivered 30 days ago: a claim the seller rejected, with the reason shown to him
    "demo-047": {"fault": "hardware", "details": "The pump makes a loud grinding noise.", "submitted": 5,
                 "status": "resolved", "outcome": "rejected", "resolved": 9,
                 "response": "Our check found liquid damage from misuse, which the warranty does not cover."},
}

# Ratings on delivered orders with no return or claim. rated: days after delivery.
REVIEWS = {
    "demo-046": {"rating": 4, "rated": 2, "comment": "Light scuffs on the front, exactly as the listing said. Airflow is great."},
    "demo-045": {"rating": 5, "rated": 1, "comment": "Looks brand new and the SSD health matched the listing."},
    "demo-050": {"rating": 5, "rated": 1, "comment": "Fast, clean and well packed. Just as described."},
}

# ------------------------------------------------------------------ command
class Command(BaseCommand):
    help = "Create demo customers and consignments at every stage. Safe to run more than once."

    def handle(self, *args, **options):
        call_command("seed_core")  # categories first

        users = self.seed_customers()
        self.seed_staff()
        commission = Decimal(str(PricingSetting.get().commission_rate))

        for index, item in enumerate(ITEMS):
            self.seed_item(index, item, users, commission)

        self.seed_carts(users)
        self.seed_wishlists(users)
        self.seed_returns()
        self.seed_paid_dates()
        self.seed_warranty_claims()
        self.seed_reviews()
        self.seed_browsing(users)

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        for status, label in Consignment.STATUS_CHOICES:
            count = Consignment.objects.filter(serial_number__startswith="demo-", status=status).count()
            self.stdout.write(f"  {label}: {count}")

        for status, label in Order.STATUS_CHOICES:
            self.stdout.write(f"  Orders {label}: {Order.objects.filter(status=status).count()}")

        self.stdout.write("Logins (username / password):")
        for data in STAFF:
            self.stdout.write(f"  {data['role']}: {data['username']} / {data['password']}")
        for data in CUSTOMERS:
            self.stdout.write(f"  customer: {data['username']} / {data['password']}")

    # ---- customers -----------------------------------------------------
    def seed_customers(self):
        users = {}
        for data in CUSTOMERS:
            user = User.objects.filter(username=data["username"]).first()
            if user is None:
                user = User.objects.create_user(
                    username=data["username"], email=data["email"], password=data["password"],
                    first_name=data["first_name"], last_name=data["last_name"], role="customer",
                )
                self.stdout.write(f"created user: {user.username}")
            else:
                self.stdout.write(f"exists user: {user.username}")

            if getattr(user, "customer_profile", None) is None:
                profile = CustomerProfile(user=user, **data["profile"])
                profile.full_clean()
                profile.save()
            users[data["username"]] = user
        return users

    # ---- staff ---------------------------------------------------------
    def seed_staff(self):
        for data in STAFF:
            if User.objects.filter(username=data["username"]).exists():
                self.stdout.write(f"exists staff: {data['username']}")
                continue
            User.objects.create_user(
                username=data["username"], email=data["email"], password=data["password"],
                first_name=data["first_name"], role=data["role"],
            )
            self.stdout.write(f"created staff: {data['username']}")

    # ---- carts ---------------------------------------------------------
    def seed_carts(self, users):
        for username, serials in CARTS.items():
            products = Product.objects.filter(consignment__serial_number__in=serials)
            cart, _ = Cart.objects.get_or_create(user=users[username])
            cart.products.add(*products)  # adding twice does nothing, so this is safe to re-run
            self.stdout.write(f"cart ready: {username} ({cart.products.count()} items)")

    # ---- paid dates ----------------------------------------------------
    def seed_paid_dates(self):
        # a seller is paid once the return window has closed: give each paid consignment a paid date just after it
        # (never in the future, for orders delivered only recently)
        now = timezone.now()
        for consignment in Consignment.objects.filter(status="paid", product__orders__completed_date_time__isnull=False):
            order = consignment.product.order
            paid_at = min(order.completed_date_time + timedelta(days=order.return_days + 1), now)
            if consignment.paid_at is None or consignment.paid_at > now:
                Consignment.objects.filter(pk=consignment.pk).update(paid_at=paid_at)

    # ---- returns -------------------------------------------------------
    def seed_returns(self):
        for serial, spec in RETURNS.items():
            order = Order.objects.filter(product__consignment__serial_number=serial, status="delivered").first()
            if order is None or hasattr(order, "return_request"):  # missing order, or already seeded
                continue
            delivered = order.completed_date_time
            collected = spec["collected"]
            refunded = spec["refunded"]
            ReturnRequest.objects.create(
                order=order, reason=spec["reason"], details=spec["details"], return_method=spec["method"],
                scheduled_return_date=(
                    timezone.localtime(delivered).date() + timedelta(days=spec["scheduled"])
                    if spec["scheduled"] else None
                ),
                status="paid" if refunded else "collected" if collected else "arranging",
                requested_at=delivered + timedelta(days=spec["requested"]),
                collected_at=delivered + timedelta(days=collected) if collected else None,
                refunded_at=delivered + timedelta(days=refunded) if refunded else None,
            )
            if refunded:  # refunded, so we have the item back: on sale again, or to the inspector first
                ReturnRequest.objects.get(order=order).put_back()
            self.stdout.write(f"created return: {serial}")

    # ---- browsing (for recommendations) -------------------------------
    def seed_wishlists(self, users):
        # aisha has saved a few listed items from different categories
        wishlist, _ = Wishlist.objects.get_or_create(user=users["aisha"])
        if wishlist.products.exists():
            return
        products = (
            Product.objects.filter(consignment__status="listed")
            .exclude(consignment__seller=users["aisha"])
            .select_related("consignment__category")
            .order_by("consignment__category__name", "pk")
        )
        seen, picked = set(), []
        for product in products:
            if product.consignment.category_id not in seen:
                seen.add(product.consignment.category_id)
                picked.append(product)
        wishlist.products.add(*picked[:4])
        self.stdout.write(f"created wishlist: aisha ({len(picked[:4])} items)")

    def seed_browsing(self, users):
        now = timezone.now()
        for username, taste in BROWSING.items():
            user = users[username]
            if BrowsingEvent.objects.filter(user=user).exists():  # already seeded, or they have browsed themselves
                continue
            products = sorted(
                Product.objects.filter(
                    consignment__status="listed", consignment__category__name__in=taste["categories"],
                ).exclude(consignment__seller=user).select_related("consignment__category"),
                key=lambda product: product.consignment.brand not in taste["brands"],  # favourite brands first
            )[:8]
            for days_ago, product in enumerate(products):
                BrowsingEvent.objects.create(
                    user=user, product=product, event_type="view",
                    category=product.consignment.category.name, brand=product.consignment.brand,
                    price=product.price, discount_percent=product.discount_percent,
                    created_at=now - timedelta(days=days_ago),
                )
            self.stdout.write(f"created browsing: {username} ({len(products)} views)")

    # ---- warranty claims -----------------------------------------------
    def seed_warranty_claims(self):
        for serial, spec in WARRANTY_CLAIMS.items():
            order = Order.objects.filter(product__consignment__serial_number=serial, status="delivered").first()
            if order is None or hasattr(order, "warranty_claim"):  # missing order, or already seeded
                continue
            delivered = order.completed_date_time
            WarrantyClaim.objects.create(
                order=order, fault=spec["fault"], details=spec["details"],
                status=spec["status"], outcome=spec["outcome"], response=spec["response"],
                submitted_at=delivered + timedelta(days=spec["submitted"]),
                resolved_at=delivered + timedelta(days=spec["resolved"]),
            )
            self.stdout.write(f"created warranty claim: {serial}")

    # ---- ratings -------------------------------------------------------
    def seed_reviews(self):
        for serial, spec in REVIEWS.items():
            order = Order.objects.filter(product__consignment__serial_number=serial, status="delivered").first()
            if order is None or hasattr(order, "review"):  # missing order, or already seeded
                continue
            Review.objects.create(
                order=order, rating=spec["rating"], comment=spec["comment"],
                created_at=order.completed_date_time + timedelta(days=spec["rated"]),
            )
            self.stdout.write(f"created rating: {serial}")

    # ---- consignments --------------------------------------------------
    def seed_item(self, index, item, users, commission):
        if Consignment.objects.filter(serial_number=item["serial"]).exists():
            self.stdout.write(f"exists consignment: {item['serial']}")
            return

        category = Category.objects.get(name=item["category"])
        if set(item["specs"]) != set(category.category_spec):
            raise CommandError(
                f"{item['serial']}: specs {sorted(item['specs'])} do not match "
                f"the {category.name} category {sorted(category.category_spec)}."
            )

        pickup_address, pickup_postal = item.get("pickup", ("", ""))
        suggested = Decimal(item["suggested"])
        agreed = Decimal(item["agreed"]) if item["agreed"] else None
        final_status = item["status"]

        with transaction.atomic():
            consignment = Consignment(
                seller=users[item["seller"]], category=category,
                brand=item["brand"], model_name=item["model"], serial_number=item["serial"],
                specs_answers=item["specs"], condition_answers=item["cond"],
                handover_method=item["handover"], handover_timeslot=item["slot"],
                handover_day=timezone.localdate() + timedelta(days=index % 5),
                pickup_address=pickup_address, pickup_postal_code=pickup_postal,
                commission_rate=commission, suggested_price=suggested, agreed_price=agreed,
                status="agreed" if agreed else "quoted",
            )
            consignment.full_clean()  # the same rules the real forms enforce
            consignment.save()

            if final_status not in ("quoted", "agreed"):
                consignment.received_at = timezone.now() - timedelta(days=2)
                consignment.save(update_fields=["received_at"])

            if item.get("inspection"):
                self.make_inspection(index, consignment, item["inspection"])

            via = item.get("via")  # "accept" or "decline": the seller's answer to a revised price
            if via:
                # apply_inspection does not exist yet, so move to revised_price directly,
                # then let the real methods do the seller's answer.
                consignment.status = "revised_price"
                consignment.save(update_fields=["status"])
                if via == "accept":
                    consignment.accept_revised_price()   # agreed price becomes the revised price, then listed
                else:
                    consignment.retrieve_in_store()
            elif final_status in ("listed", "expired", "sold", "paid"):
                consignment.list_for_sale()  # creates the Product and sets status to listed
                if "expires_in_days" in item:
                    Product.objects.filter(consignment=consignment).update(
                        expires_at=timezone.now() + timedelta(days=item["expires_in_days"])
                    )

            # The other stages (received, revised_price, sold, paid ...) are set directly
            # because the methods that should drive them do not exist yet (see MISSING above).
            if consignment.status != final_status:
                consignment.status = final_status
                consignment.save(update_fields=["status"])

            if item.get("order"):
                self.make_order(consignment, users[item["order"]["buyer"]], item["order"])

            self.backdate_listing(index, item, consignment)

        self.stdout.write(f"created consignment: {item['serial']} ({final_status})")

    def backdate_listing(self, index, item, consignment):
        """Products are created with today's listed_at (auto_now_add), so move it back to look like a
        real shop: sold items were listed a few days before they were bought, other listings over
        the past couple of weeks. This gives the staff statistics real "days on sale" and "days to sell"."""
        product = Product.objects.filter(consignment=consignment).first()
        if product is None:  # never listed (quoted, agreed, received ...)
            return
        listing_days = PricingSetting.get().listing_days
        order = Order.objects.filter(product=product).first()
        if order is not None:  # listed 3 to 10 days before it was bought
            listed_at = order.order_at - timedelta(days=3 + index % 8)
            expires_at = listed_at + timedelta(days=listing_days)
        elif "expires_in_days" in item:  # keep the expiry the item asks for, and list it a full period before
            expires_at = product.expires_at
            listed_at = expires_at - timedelta(days=listing_days)
        else:  # still on sale, listed 0 to 14 days ago
            listed_at = timezone.now() - timedelta(days=index % 15)
            expires_at = listed_at + timedelta(days=listing_days)
        Product.objects.filter(pk=product.pk).update(listed_at=listed_at, expires_at=expires_at)  # update() skips auto_now_add

    def make_order(self, consignment, buyer, spec):
        """One Order row per product, like checkout_pay creates."""
        now = timezone.now()
        delivered = spec["status"] == "delivered"
        delivery_in = spec["delivery_in_days"]
        if spec["method"] == "pickup" or delivery_in is None: #pickups have no delivery date
            delivery_at = None
        else: #same hours the checkout offers; the day picks the slot so the demo shows a mix
            day = timezone.localdate() + timedelta(days=delivery_in)
            slot_start = SLOT_STARTS[delivery_in % len(SLOT_STARTS)]
            delivery_at = timezone.make_aware(datetime.combine(day, time(slot_start)))
        Order.objects.create(
            buyer=buyer, product=consignment.product,
            order_at=now - timedelta(days=spec["placed_days_ago"]),
            delivery_method=spec["method"],
            delivery_address=spec["address"], delivery_postal_code=spec["postal"],
            status=spec["status"],
            to_delivery_date_time=delivery_at,
            completed_date_time=(now - timedelta(days=spec.get("delivered_days_ago", 2))) if delivered else None,
            **Order.purchase_terms(consignment.product),
        )

    def make_inspection(self, index, consignment, spec):
        revised = Decimal(spec["revised"]) if spec.get("revised") else consignment.agreed_price
        inspection = Inspection(
            consignment=consignment,
            brand=consignment.brand, model_name=consignment.model_name,
            serial_number=consignment.serial_number,
            specs_answers=consignment.specs_answers,
            condition_answers={**consignment.condition_answers, **spec.get("cond_changes", {})},
            revised_price=revised, grade=spec["grade"], notes=spec.get("notes", ""),
        )
        photo_folder = spec.get("photos_from", consignment.serial_number) #some demo items reuse another product's photos
        real_photos = self.real_photos(photo_folder)
        if not real_photos:
            raise CommandError(
                f"{consignment.serial_number}: no photos in media/products/{consignment.serial_number}/. "
                f"Put them there as 1.webp, 2.webp ... (every product needs at least one photo)."
            )
        # Photo 1 is the main photo, the rest are the other photos. The fields point at the
        # files already in media/products (no copy), so media/consignment stays empty.
        folder = f"products/{photo_folder}"
        inspection.main_photo.name = f"{folder}/{real_photos[0].name}"
        inspection.save()
        for photo in real_photos[1:]:
            InspectionPhoto.objects.create(inspection=inspection, image=f"{folder}/{photo.name}")

    def real_photos(self, product_id):
        """Photos in media/products/<product id>, in order (1.webp, 2.webp ...), or [] if none."""
        folder = SEED_IMAGES_DIR / product_id
        if not folder.is_dir():
            return []
        files = [p for p in folder.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES]
        return sorted(files, key=lambda p: int(p.stem) if p.stem.isdigit() else 999)
