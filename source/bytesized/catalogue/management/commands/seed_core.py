from django.core.management.base import BaseCommand

from catalogue.models import Category

CATEGORIES = {
    "CPU": {
        "model": "str",
        "socket": "str",
        "cores": "int",
        "threads": "int",
        "base_clock_mhz": "int",
    },
    "GPU": {
        "chipset_maker": ["Nvidia", "AMD", "Intel"],
        "model": "str",
        "vram_gb": "int",
        "memory_type": ["GDDR5", "GDDR6", "GDDR6X"],
        "tdp_w": "int",
    },
    "RAM": {
        "capacity_gb": "int",
        "modules": "int",
        "generation": ["DDR3", "DDR4", "DDR5"],
        "speed_mts": "int",
        "form_factor": ["DIMM", "SODIMM"],
    },
    "Storage": {
        "capacity_gb": "int",
        "drive_type": ["SSD", "HDD"],
        "interface": ["NVMe", "SATA"],
        "form_factor": ["M.2 2280", "2.5-inch", "3.5-inch"],
        "power_on_hours": "int",
    },
}


class Command(BaseCommand):
    help = "Create the default categories. Safe to run more than once."

    def handle(self, *args, **options):
        for name, spec in CATEGORIES.items():
            
            category, created = Category.objects.get_or_create(
                name=name,
                defaults={"category_spec": spec},
            )
            status = "created" if created else "exists"
            self.stdout.write(f"{status}: {category.name}")
