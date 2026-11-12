"""
The exact inputs the price model expects. The training script and
ml/predictor.py both import these lists, so the app always sends the model
the same columns it was trained on.

Spec names match the category_spec in catalogue/management/commands/seed_core.py.
Condition names match Consignment.CONDITION_QUESTIONS.
Free-text specs (socket, chipset, colour) are left out: they have too many
possible values to learn from.
"""

# Text values. A spec that doesn't apply to a category (e.g. vram_gb for RAM) is "none".
CATEGORICAL = [
    "category",             # the nine categories in seed_core.py
    "brand",                # lowercase, as SellForm saves it
    "integrated_graphics",  # Processor
    "chipset_maker",        # Graphics Card
    "memory_type",          # Graphics Card (GDDR6 ...) and Motherboard (DDR5 ...)
    "generation",           # RAM
    "form_factor",          # RAM, Internal Storage and Motherboard
    "drive_type",           # Internal Storage
    "interface",            # Internal Storage
    "case_type",            # PC Case
    "motherboard_support",  # PC Case
    "side_panel",           # PC Case
    "cooler_type",          # CPU Cooler
    "lighting",             # CPU Cooler and PC Case Fan
    "resolution",           # Monitor
    "panel_type",           # Monitor
    "powers_on",            # condition answers
    "cosmetic_condition",
    "repairs",
    "warranty_left",
]

# Number values. A spec that doesn't apply to a category is 0.
NUMERIC = [
    "cores",                # Processor
    "threads",              # Processor
    "vram_gb",              # Graphics Card
    "capacity_gb",          # RAM and Internal Storage
    "modules",              # RAM
    "speed_mhz",            # RAM
    "size_mm",              # CPU Cooler and PC Case Fan
    "quantity",             # PC Case Fan
    "screen_size_inch",     # Monitor
    "refresh_rate_hz",      # Monitor
]

FEATURES = CATEGORICAL + NUMERIC
TARGET = "price"
