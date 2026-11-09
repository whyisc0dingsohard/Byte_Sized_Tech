"""
seed_demo - fills the database with demo customers and consignments at every stage.

Run after migrate:   python manage.py seed_demo
Safe to run more than once: users are matched by username and consignments by their
"demo-NNN" serial number, so anything that already exists is skipped.

Every product has real photos in media/products/<folder>/ (see catalogue/seed_data.py);
the seed copies them into each inspection. A product with no photos stops the seed.

What this demo covers (current capabilities):
  * customers who can log in, sell, agree a quote and use My Products
  * a staff login (role="staff") that opens the staff home and inspect pages
  * 9 listed products on the catalogue (one expires soon), each with real photos
  * a revised-price notice waiting for jason, plus one accepted and one declined
    through the real accept_revised_price / decline_revised_price methods
  * carts already filled for aisha and jason, including a sold product in aisha's
    cart so the "no longer available" check at checkout can be tried
  * four orders, one for each order status (paid, packed, delivering, delivered),
    made by buyers with delivery and pickup, behind the sold and paid products;
    each buyer sees theirs on the My Orders page

WHAT IS STILL MISSING (not built yet, so not demoed):
  * staff pages that move an order along (packed -> delivering -> delivered) and set
    its delivery date; the seeded order statuses are set directly
  * Payout to the seller (what the "paid" consignment status should mean)
  * User.staff_role (manager, inspector, delivery, support): staff are only
    identified by role == "staff"
  * a "receive" step: nothing in the app moves agreed -> received yet, the seed
    sets it directly
  * Consignment.apply_inspection(): the inspect view still does this inline
  * product detail page, search, filters and sort on the catalogue
  * recommendations (ml/recommender.py), BrowsingEvent, and the real price model
    (predict_price is a stub that only uses the condition answers)
  * staff pages for packing, shipping, delivery and support
  * automatic return_to_owner for listings that expire
  * PricingSetting fields from the plan: revised_price_threshold, decision_days,
    cart_hold_minutes, cart_max_items
"""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import CustomerProfile, User
from catalogue.management.commands.seed_core import CATEGORIES
from catalogue.models import Cart, Category, Order, Product
from consignments.models import Consignment, Inspection, PricingSetting

# Real product photos live in media/products/<product id>/1.webp, 2.webp ... for example
# media/products/demo-001/ (see media/products/README.txt). Every product must have some.
SEED_IMAGES_DIR = Path(settings.MEDIA_ROOT) / "products"
IMAGE_SUFFIXES = (".webp", ".jpg", ".jpeg", ".png")

# ---------------------------------------------------------------- customers
# Staff are identified by role == "staff" only (User.staff_role does not exist yet).
# Log in at /staff/login/ (the staff login page).
STAFF = [
    {"username": "staff1", "email": "staff1@example.com", "password": "qwertyuiop1!",
     "first_name": "Demo Staff"},
]

# Carts that are filled in for the demo (serials of the items in each cart).
# demo-015 is already sold, so it is "no longer available": try checking it out.
CARTS = {
    "aisha": ["demo-002", "demo-005", "demo-015"],
    "jason": ["demo-001", "demo-004"],
}

DEMO_PASSWORD = "qwertyuiop1!"   # jason and janson
FAKE_PASSWORD = "demopass123"    # the made-up customers

CUSTOMERS = [
    {
        "username": "jason", "email": "jason@example.com", "password": DEMO_PASSWORD,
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

# ------------------------------------------------------------------- photos
PHOTO_VIEWS = ["front", "back", "left", "right", "top", "bottom"]


# ------------------------------------------------------------------ command
class Command(BaseCommand):
    help = "Create demo customers and consignments at every stage. Safe to run more than once."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset", action="store_true",
            help="Delete all demo-NNN consignments, their products, orders and photos, "
                 "and any categories no longer in seed_core, then seed again.",
        )

    def reset_demo_data(self):
        """Remove the earlier demo products so the seed can be re-run with a new product list."""
        demo = Consignment.objects.filter(serial_number__startswith="demo-")
        with transaction.atomic():
            Order.objects.filter(product__consignment__in=demo).delete()
            Product.objects.filter(consignment__in=demo).delete()
            for inspection in Inspection.objects.filter(consignment__in=demo):
                for view in PHOTO_VIEWS:
                    getattr(inspection, f"photo_{view}").delete(save=False)  # removes the file too
            demo.delete()  # inspections and cart rows go with them
            Category.objects.exclude(name__in=CATEGORIES).filter(consignment__isnull=True).delete()
        self.stdout.write("reset: demo consignments, products, orders and old categories removed")

    def handle(self, *args, **options):
        if options["reset"]:
            self.reset_demo_data()
        call_command("seed_core")  # categories first

        users = self.seed_customers()
        self.seed_staff()
        commission = Decimal(str(PricingSetting.get().commission_rate))

        for index, item in enumerate(ITEMS):
            self.seed_item(index, item, users, commission)

        self.seed_carts(users)

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        for status, label in Consignment.STATUS_CHOICES:
            count = Consignment.objects.filter(serial_number__startswith="demo-", status=status).count()
            self.stdout.write(f"  {label}: {count}")

        for status, label in Order.STATUS_CHOICES:
            self.stdout.write(f"  Orders {label}: {Order.objects.filter(status=status).count()}")

        self.stdout.write("Logins (username / password):")
        for data in STAFF:
            self.stdout.write(f"  staff: {data['username']} / {data['password']}")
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
                first_name=data["first_name"], role="staff",
            )
            self.stdout.write(f"created staff: {data['username']}")

    # ---- carts ---------------------------------------------------------
    def seed_carts(self, users):
        for username, serials in CARTS.items():
            products = Product.objects.filter(consignment__serial_number__in=serials)
            cart, _ = Cart.objects.get_or_create(user=users[username])
            cart.products.add(*products)  # adding twice does nothing, so this is safe to re-run
            self.stdout.write(f"cart ready: {username} ({cart.products.count()} items)")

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
                    consignment.decline_revised_price()  # return_to_owner
            elif final_status in ("listed", "sold", "paid"):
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

        self.stdout.write(f"created consignment: {item['serial']} ({final_status})")

    def make_order(self, consignment, buyer, spec):
        """One Order row per product, like checkout_pay creates."""
        now = timezone.now()
        delivery_in = spec["delivery_in_days"]
        delivered = spec["status"] == "delivered"
        Order.objects.create(
            buyer=buyer, product=consignment.product,
            order_at=now - timedelta(days=spec["placed_days_ago"]),
            delivery_method=spec["method"],
            delivery_address=spec["address"], delivery_postal_code=spec["postal"],
            status=spec["status"],
            to_delivery_date_time=None if delivery_in is None else now + timedelta(days=delivery_in),
            completed_date_time=(now - timedelta(days=2)) if delivered else None,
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
        real_photos = self.real_photos(consignment.serial_number)
        if not real_photos:
            raise CommandError(
                f"{consignment.serial_number}: no photos in media/products/{consignment.serial_number}/. "
                f"Put them there as 1.webp, 2.webp ... (every product needs at least one photo)."
            )
        for number, view in enumerate(PHOTO_VIEWS):
            field = getattr(inspection, f"photo_{view}")
            # Photo 1 is the main picture. A product with fewer than six photos repeats from
            # the first, so the six required photo fields are always filled; the product page
            # skips the repeats.
            photo = real_photos[number % len(real_photos)]
            field.save(f"{view}{photo.suffix}", ContentFile(photo.read_bytes()), save=False)
        inspection.save()

    def real_photos(self, product_id):
        """Photos in media/products/<product id>, in order (1.webp, 2.webp ...), or [] if none."""
        folder = SEED_IMAGES_DIR / product_id
        if not folder.is_dir():
            return []
        files = [p for p in folder.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES]
        return sorted(files, key=lambda p: int(p.stem) if p.stem.isdigit() else 999)
