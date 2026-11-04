"""
seed_demo - fills the database with demo customers and consignments at every stage.

Run after migrate:   python manage.py seed_demo
Safe to run more than once: users are matched by username and consignments by their
"demo-NNN" serial number, so anything that already exists is skipped.

Photos are placeholder images generated here with Pillow and saved into media/
(media/ is not committed to git, so every fresh clone regenerates them).

What this demo covers (current capabilities):
  * customers who can log in, sell, agree a quote and use My Products
  * a staff login (role="staff") that opens the staff home and inspect pages
  * 9 listed products on the catalogue (one expires soon), with six photos each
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
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from accounts.models import CustomerProfile, User
from catalogue.models import Cart, Category, Order, Product
from consignments.models import Consignment, Inspection, PricingSetting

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

GOOD = {"powers_on": "yes", "cosmetic_condition": "lightly_used",
        "repairs": "none", "warranty_left": "over_6_months"}
FAIR = {"powers_on": "yes", "cosmetic_condition": "used",
        "repairs": "once", "warranty_left": "under_3_months"}
WORN = {"powers_on": "yes", "cosmetic_condition": "used",
        "repairs": "multiple", "warranty_left": "none"}

ITEMS = [
    # ---- listed: these show on the catalogue (the main demo set) ----
    {"serial": "demo-001", "seller": "aisha", "category": "CPU",
     "brand": "intel", "model": "core i5-12400f",
     "specs": {"model": "Core i5-12400F", "socket": "LGA1700", "cores": 6,
               "threads": 12, "base_clock_mhz": 2500},
     "cond": GOOD, "handover": "drop_off", "slot": "10:00-12:00", "status": "listed",
     "suggested": "190.00", "agreed": "175.00",
     "inspection": {"grade": "A", "notes": "Tested stable under load. Pins clean."}},
    {"serial": "demo-002", "seller": "jason", "category": "CPU",
     "brand": "amd", "model": "ryzen 5 5600x",
     "specs": {"model": "Ryzen 5 5600X", "socket": "AM4", "cores": 6,
               "threads": 12, "base_clock_mhz": 3700},
     "cond": GOOD, "handover": "pick_up", "slot": "14:00-16:00", "status": "listed",
     "pickup": ("Block 100 Demo Avenue 1 #01-01", "123456"),
     "suggested": "175.00", "agreed": "160.00",
     "inspection": {"grade": "B", "notes": "Minor marks on the heat spreader."}},
    {"serial": "demo-003", "seller": "janson", "category": "GPU",
     "brand": "asus", "model": "dual rtx 3060 12gb",
     "specs": {"chipset_maker": "Nvidia", "model": "GeForce RTX 3060", "vram_gb": 12,
               "memory_type": "GDDR6", "tdp_w": 170},
     "cond": GOOD, "handover": "drop_off", "slot": "12:00-14:00", "status": "listed",
     "suggested": "400.00", "agreed": "380.00",
     "inspection": {"grade": "A", "notes": "No artefacts after a 30 minute stress test."}},
    {"serial": "demo-004", "seller": "wei_ming", "category": "GPU",
     "brand": "msi", "model": "radeon rx 6600 xt gaming x",
     "specs": {"chipset_maker": "AMD", "model": "Radeon RX 6600 XT", "vram_gb": 8,
               "memory_type": "GDDR6", "tdp_w": 160},
     "cond": FAIR, "handover": "pick_up", "slot": "16:00-18:00", "status": "listed",
     "pickup": ("45 Example Lane #10-05", "456789"),
     "suggested": "300.00", "agreed": "290.00",
     "inspection": {"grade": "B", "notes": "Light dust inside the fan shroud, cleaned."}},
    {"serial": "demo-005", "seller": "jason", "category": "RAM",
     "brand": "corsair", "model": "vengeance lpx 16gb",
     "specs": {"capacity_gb": 16, "modules": 2, "generation": "DDR4",
               "speed_mts": 3200, "form_factor": "DIMM"},
     "cond": GOOD, "handover": "drop_off", "slot": "08:00-10:00", "status": "listed",
     "suggested": "50.00", "agreed": "45.00",
     "inspection": {"grade": "A", "notes": "Both modules pass a full memory test."}},
    {"serial": "demo-006", "seller": "priya", "category": "RAM",
     "brand": "kingston", "model": "fury impact 16gb",
     "specs": {"capacity_gb": 16, "modules": 1, "generation": "DDR5",
               "speed_mts": 5600, "form_factor": "SODIMM"},
     "cond": GOOD, "handover": "drop_off", "slot": "10:00-12:00", "status": "listed",
     "suggested": "75.00", "agreed": "70.00", "expires_in_days": 3,
     "inspection": {"grade": "A", "notes": "Listing ends soon (demo of an expiring item)."}},
    {"serial": "demo-007", "seller": "janson", "category": "Storage",
     "brand": "samsung", "model": "970 evo plus 1tb",
     "specs": {"capacity_gb": 1000, "drive_type": "SSD", "interface": "NVMe",
               "form_factor": "M.2 2280", "power_on_hours": 4200},
     "cond": GOOD, "handover": "drop_off", "slot": "14:00-16:00", "status": "listed",
     "suggested": "90.00", "agreed": "85.00",
     "inspection": {"grade": "A", "notes": "SMART health 96 percent."}},
    {"serial": "demo-008", "seller": "aisha", "category": "Storage",
     "brand": "seagate", "model": "barracuda 2tb",
     "specs": {"capacity_gb": 2000, "drive_type": "HDD", "interface": "SATA",
               "form_factor": "3.5-inch", "power_on_hours": 12000},
     "cond": WORN, "handover": "pick_up", "slot": "08:00-10:00", "status": "listed",
     "pickup": ("12 Sample Road #03-14", "345678"),
     "suggested": "45.00", "agreed": "40.00",
     "inspection": {"grade": "C", "notes": "High hours, no bad sectors found."}},

    # ---- one of each other stage ----
    # quoted: seller has a price but has not agreed yet
    {"serial": "demo-009", "seller": "jason", "category": "RAM",
     "brand": "crucial", "model": "ballistix 8gb",
     "specs": {"capacity_gb": 8, "modules": 1, "generation": "DDR4",
               "speed_mts": 2666, "form_factor": "DIMM"},
     "cond": GOOD, "handover": "drop_off", "slot": "10:00-12:00", "status": "quoted",
     "suggested": "30.00", "agreed": None},
    # agreed: waiting for staff to receive the item
    {"serial": "demo-010", "seller": "janson", "category": "Storage",
     "brand": "wd", "model": "blue sn570 500gb",
     "specs": {"capacity_gb": 500, "drive_type": "SSD", "interface": "NVMe",
               "form_factor": "M.2 2280", "power_on_hours": 1500},
     "cond": GOOD, "handover": "drop_off", "slot": "12:00-14:00", "status": "agreed",
     "suggested": "40.00", "agreed": "35.00"},
    # received: staff have the item, no inspection yet
    {"serial": "demo-011", "seller": "wei_ming", "category": "GPU",
     "brand": "gigabyte", "model": "gtx 1660 super oc 6g",
     "specs": {"chipset_maker": "Nvidia", "model": "GeForce GTX 1660 Super", "vram_gb": 6,
               "memory_type": "GDDR6", "tdp_w": 125},
     "cond": FAIR, "handover": "drop_off", "slot": "16:00-18:00", "status": "received",
     "suggested": "160.00", "agreed": "150.00"},
    # revised_price: inspected at a lower price, the seller has a notice to answer (jason)
    {"serial": "demo-012", "seller": "jason", "category": "CPU",
     "brand": "intel", "model": "core i7-10700k",
     "specs": {"model": "Core i7-10700K", "socket": "LGA1200", "cores": 8,
               "threads": 16, "base_clock_mhz": 3800},
     "cond": GOOD, "handover": "drop_off", "slot": "08:00-10:00", "status": "revised_price",
     "suggested": "230.00", "agreed": "220.00",
     "inspection": {"grade": "B", "revised": "180.00",
                    "cond_changes": {"cosmetic_condition": "used"},
                    "notes": "Wear on the heat spreader is heavier than described."}},
    # return_to_owner: the seller declined the revised price
    {"serial": "demo-013", "seller": "janson", "category": "GPU",
     "brand": "zotac", "model": "gtx 1070 mini",
     "specs": {"chipset_maker": "Nvidia", "model": "GeForce GTX 1070", "vram_gb": 8,
               "memory_type": "GDDR5", "tdp_w": 150},
     "cond": FAIR, "handover": "drop_off", "slot": "14:00-16:00", "status": "return_to_owner",
     "via": "decline",
     "suggested": "160.00", "agreed": "150.00",
     "inspection": {"grade": "C", "revised": "100.00",
                    "cond_changes": {"repairs": "multiple"},
                    "notes": "Fan replaced previously, runs hot."}},
    # returned: the item has been handed back to the seller
    {"serial": "demo-014", "seller": "aisha", "category": "RAM",
     "brand": "g.skill", "model": "ripjaws 8gb",
     "specs": {"capacity_gb": 8, "modules": 1, "generation": "DDR3",
               "speed_mts": 1600, "form_factor": "DIMM"},
     "cond": FAIR, "handover": "drop_off", "slot": "10:00-12:00", "status": "returned",
     "suggested": "20.00", "agreed": "15.00",
     "inspection": {"grade": "C", "revised": "8.00",
                    "notes": "Fails part of the memory test."}},
    # sold / paid: there is no Order model yet, so these two have no order behind them
    {"serial": "demo-015", "seller": "wei_ming", "category": "CPU",
     "brand": "amd", "model": "ryzen 7 5800x",
     "specs": {"model": "Ryzen 7 5800X", "socket": "AM4", "cores": 8,
               "threads": 16, "base_clock_mhz": 3800},
     "cond": GOOD, "handover": "drop_off", "slot": "12:00-14:00", "status": "sold",
     "suggested": "260.00", "agreed": "250.00",
     "inspection": {"grade": "A", "notes": "Excellent condition."},
     "order": {"buyer": "jason", "method": "delivery", "status": "packed",
               "address": "Block 100 Demo Avenue 1 #01-01", "postal": "123456",
               "placed_days_ago": 2, "delivery_in_days": 1}},
    {"serial": "demo-016", "seller": "priya", "category": "Storage",
     "brand": "crucial", "model": "mx500 1tb",
     "specs": {"capacity_gb": 1000, "drive_type": "SSD", "interface": "SATA",
               "form_factor": "2.5-inch", "power_on_hours": 6000},
     "cond": GOOD, "handover": "drop_off", "slot": "16:00-18:00", "status": "paid",
     "suggested": "70.00", "agreed": "65.00",
     "inspection": {"grade": "A", "notes": "SMART health 98 percent."},
     # the buyer collected it, so the order is delivered and the seller has been paid out
     "order": {"buyer": "aisha", "method": "pickup", "status": "delivered",
               "address": "", "postal": "", "placed_days_ago": 6, "delivery_in_days": -4}},

    # accepted revised price: inspected lower, the seller accepted, so it is listed at the
    # revised price (agreed 120.00 becomes 95.00)
    {"serial": "demo-017", "seller": "wei_ming", "category": "CPU",
     "brand": "intel", "model": "core i3-12100f",
     "specs": {"model": "Core i3-12100F", "socket": "LGA1700", "cores": 4,
               "threads": 8, "base_clock_mhz": 3300},
     "cond": FAIR, "handover": "drop_off", "slot": "10:00-12:00", "status": "listed",
     "via": "accept",
     "suggested": "125.00", "agreed": "120.00",
     "inspection": {"grade": "B", "revised": "95.00",
                    "cond_changes": {"cosmetic_condition": "used"},
                    "notes": "Scratches on the heat spreader, revised price accepted."}},

    # two more sold products so every order status is shown: a just-paid order and one
    # that is out for delivery
    {"serial": "demo-018", "seller": "priya", "category": "GPU",
     "brand": "sapphire", "model": "pulse rx 580 8gb",
     "specs": {"chipset_maker": "AMD", "model": "Radeon RX 580", "vram_gb": 8,
               "memory_type": "GDDR5", "tdp_w": 185},
     "cond": FAIR, "handover": "drop_off", "slot": "14:00-16:00", "status": "sold",
     "suggested": "110.00", "agreed": "100.00",
     "inspection": {"grade": "B", "notes": "Runs warm under load, fans work."},
     "order": {"buyer": "wei_ming", "method": "delivery", "status": "paid",
               "address": "45 Example Lane #10-05", "postal": "456789",
               "placed_days_ago": 0, "delivery_in_days": None}},
    {"serial": "demo-019", "seller": "aisha", "category": "RAM",
     "brand": "teamgroup", "model": "t-force vulcan 32gb",
     "specs": {"capacity_gb": 32, "modules": 2, "generation": "DDR4",
               "speed_mts": 3600, "form_factor": "DIMM"},
     "cond": GOOD, "handover": "pick_up", "slot": "10:00-12:00", "status": "sold",
     "pickup": ("12 Sample Road #03-14", "345678"),
     "suggested": "95.00", "agreed": "90.00",
     "inspection": {"grade": "A", "notes": "Both modules pass a full memory test."},
     "order": {"buyer": "priya", "method": "delivery", "status": "delivering",
               "address": "7 Placeholder Walk #07-21", "postal": "567890",
               "placed_days_ago": 3, "delivery_in_days": 0}},
]

# ------------------------------------------------------------------- photos
PHOTO_VIEWS = ["front", "back", "left", "right", "top", "bottom"]
COLOURS = [(70, 110, 160), (160, 90, 90), (80, 140, 110), (140, 110, 170),
           (170, 130, 70), (90, 130, 150), (130, 100, 100), (100, 120, 90)]


def make_photo(view, caption, colour):
    """Return JPEG bytes for a simple labelled placeholder image."""
    image = Image.new("RGB", (800, 600), colour)
    draw = ImageDraw.Draw(image)
    lighter = tuple(min(255, c + 45) for c in colour)
    draw.rectangle((60, 60, 740, 540), fill=lighter, outline=(255, 255, 255), width=4)

    big = ImageFont.load_default(size=72)
    small = ImageFont.load_default(size=30)
    for text, font, y in ((view.upper(), big, 230), (caption, small, 340)):
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        draw.text(((800 - (right - left)) / 2, y), text, font=font, fill=(255, 255, 255))

    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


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
        colour = COLOURS[index % len(COLOURS)]
        caption = f"{consignment.brand} {consignment.model_name}"
        for view in PHOTO_VIEWS:
            field = getattr(inspection, f"photo_{view}")
            field.save(f"{view}.jpg", ContentFile(make_photo(view, caption, colour)), save=False)
        inspection.save()
