"""
The exact inputs the price model expects. The training script and
ml/predictor.py both import these lists, so the app always sends the model
the same columns it was trained on.

Spec names match the category_spec in catalogue/management/commands/seed_core.py.
Condition names match Consignment.CONDITION_QUESTIONS.
Free-text specs (CPU/GPU "model", CPU "socket") are left out: they have too many
possible values to learn from.
"""

# Text values. A spec that doesn't apply to a category (e.g. vram_gb for RAM) is "none".
CATEGORICAL = [
    "category",            # CPU, GPU, RAM, Storage
    "brand",               # lowercase, as SellForm saves it
    "chipset_maker",       # GPU
    "memory_type",         # GPU
    "generation",          # RAM
    "form_factor",         # RAM and Storage
    "drive_type",          # Storage
    "interface",           # Storage
    "powers_on",           # condition answers
    "cosmetic_condition",
    "repairs",
    "warranty_left",
]

# Number values. A spec that doesn't apply to a category is 0.
NUMERIC = [
    "cores",               # CPU
    "threads",             # CPU
    "base_clock_mhz",      # CPU
    "vram_gb",             # GPU
    "tdp_w",               # GPU
    "capacity_gb",         # RAM and Storage
    "modules",             # RAM
    "speed_mts",           # RAM
    "power_on_hours",      # Storage
]

FEATURES = CATEGORICAL + NUMERIC
TARGET = "price"
