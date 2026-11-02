"""
STUB: for now the price comes from the seller's condition answers alone, using
simple multipliers. When the real ML model exists, replace the body of
predict_price().
"""

from decimal import Decimal

BASE_PRICE = Decimal("1000.00")

# One multiplier per condition answer. Keys match Consignment.CONDITION_QUESTIONS.
CONDITION_MULTIPLIERS = {
    "powers_on": {"yes": Decimal("1.00"), "no": Decimal("0.30")},
    "cosmetic_condition": {
        "new": Decimal("1.00"),
        "lightly_used": Decimal("0.90"),
        "used": Decimal("0.75"),
        "malfunction": Decimal("0.40"),
    },
    "repairs": {
        "none": Decimal("1.00"),
        "once": Decimal("0.90"),
        "multiple": Decimal("0.75"),
    },
    "warranty_left": {
        "none": Decimal("1.00"),
        "under_3_months": Decimal("1.03"),
        "3_to_6_months": Decimal("1.06"),
        "over_6_months": Decimal("1.10"),
    },
}


def predict_price(consignment):
    """Return the predicted price (SGD, Decimal) for a consignment."""
    if not consignment: #should not happen
        raise ValueError("consignment is required")
    
    answers = consignment.condition_answers
    price = BASE_PRICE
    for question, multipliers in CONDITION_MULTIPLIERS.items():
        price *= multipliers.get(answers.get(question), Decimal("1.00"))
    return price.quantize(Decimal("0.01")) #returns a Decimal rounded to 2 decimal places
