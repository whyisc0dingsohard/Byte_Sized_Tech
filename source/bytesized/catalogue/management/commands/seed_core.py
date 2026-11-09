from django.core.management.base import BaseCommand

from catalogue.models import Category

# Only specs the general public knows. Brand, model and serial number are asked
# separately by the sell form, so they are not repeated here.
# "str" = free text, "int" = whole number, a list = fixed choices.
CATEGORIES = {
    "Processors": {
        "socket": "str",
        "cores": "int",
        "threads": "int",
        "integrated_graphics": ["Yes", "No"],
    },
    "Graphics Cards": {
        "chipset_maker": ["Nvidia", "AMD", "Intel"],
        "vram_gb": "int",
        "memory_type": ["GDDR5", "GDDR6", "GDDR6X", "GDDR7"],
    },
    "RAM": {
        "capacity_gb": "int",
        "modules": "int",
        "generation": ["DDR3", "DDR4", "DDR5"],
        "speed_mhz": "int",
        "form_factor": ["Desktop (DIMM)", "Laptop (SO-DIMM)"],
    },
    "Internal Storage": {
        "capacity_gb": "int",
        "drive_type": ["SSD", "HDD"],
        "interface": ["NVMe", "SATA"],
        "form_factor": ["M.2 2280", "2.5-inch", "3.5-inch"],
    },
    "PC Cases": {
        "case_type": ["Mini tower", "Mid tower", "Full tower"],
        "motherboard_support": ["Mini-ITX", "Micro-ATX", "ATX", "E-ATX"],
        "side_panel": ["Tempered glass", "Mesh", "Solid"],
        "colour": "str",
    },
    "CPU Coolers": {
        "cooler_type": ["Air", "AIO liquid"],
        "size_mm": "int",  # radiator length for AIO, fan size for air
        "lighting": ["None", "RGB", "ARGB"],
    },
    "Motherboards": {
        "socket": "str",
        "chipset": "str",
        "form_factor": ["Mini-ITX", "Micro-ATX", "ATX", "E-ATX"],
        "memory_type": ["DDR4", "DDR5"],
    },
    "PC Case Fans": {
        "size_mm": "int",
        "quantity": "int",
        "lighting": ["None", "RGB", "ARGB"],
    },
    "Monitors": {
        "screen_size_inch": "int",
        "resolution": ["1920x1080 (Full HD)", "2560x1440 (QHD)", "3440x1440 (Ultrawide QHD)", "3840x2160 (4K)", "5120x1440 (Super Ultrawide)"],
        "refresh_rate_hz": "int",
        "panel_type": ["IPS", "VA", "TN", "OLED"],
    },
}


class Command(BaseCommand):
    help = "Create or update the default categories. Safe to run more than once."

    def handle(self, *args, **options):
        for name, spec in CATEGORIES.items():
            category, created = Category.objects.update_or_create(
                name=name,
                defaults={"category_spec": spec},
            )
            status = "created" if created else "updated"
            self.stdout.write(f"{status}: {category.name}")
