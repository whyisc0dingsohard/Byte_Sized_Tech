"""
ml/predictor.py - the ONLY file the rest of the app calls for price prediction.

STUB: for now the price comes from the seller's condition answers alone, using
simple multipliers. When the real ML model exists, replace the body of
predict_price() (keep the signature) and nothing else in the app has to change.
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
    """Return the predicted price (SGD, Decimal) for a consignment.

    Reads consignment.condition_answers, a dict like
    {"powers_on": "yes", "cosmetic_condition": "used", "repairs": "none", "warranty_left": "none"}.
    An answer that is missing or unknown leaves the price unchanged for that question.
    """
    answers = consignment.condition_answers or {}
    price = BASE_PRICE
    for question, multipliers in CONDITION_MULTIPLIERS.items():
        price *= multipliers.get(answers.get(question), Decimal("1.00"))
    return price.quantize(Decimal("0.01"))
