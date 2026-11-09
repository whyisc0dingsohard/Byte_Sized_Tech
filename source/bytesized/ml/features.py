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
    "integrated_graphics",  # Processors
    "chipset_maker",        # Graphics Cards
    "memory_type",          # Graphics Cards (GDDR6 ...) and Motherboards (DDR5 ...)
    "generation",           # RAM
    "form_factor",          # RAM, Internal Storage and Motherboards
    "drive_type",           # Internal Storage
    "interface",            # Internal Storage
    "case_type",            # PC Cases
    "motherboard_support",  # PC Cases
    "side_panel",           # PC Cases
    "cooler_type",          # CPU Coolers
    "lighting",             # CPU Coolers and PC Case Fans
    "resolution",           # Monitors
    "panel_type",           # Monitors
    "powers_on",            # condition answers
    "cosmetic_condition",
    "repairs",
    "warranty_left",
]

# Number values. A spec that doesn't apply to a category is 0.
NUMERIC = [
    "cores",                # Processors
    "threads",              # Processors
    "vram_gb",              # Graphics Cards
    "capacity_gb",          # RAM and Internal Storage
    "modules",              # RAM
    "speed_mhz",            # RAM
    "size_mm",              # CPU Coolers and PC Case Fans
    "quantity",             # PC Case Fans
    "screen_size_inch",     # Monitors
    "refresh_rate_hz",      # Monitors
]

FEATURES = CATEGORICAL + NUMERIC
TARGET = "price"
