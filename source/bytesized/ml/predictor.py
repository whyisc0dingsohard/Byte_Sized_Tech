"""
Price model: predicts a fair second-hand price (SGD) for a consignment.
The model is trained by ml/training/train_price_model.py.
"""

from decimal import Decimal
from pathlib import Path

import joblib
import pandas as pd

from .features import CATEGORICAL, FEATURES, NUMERIC

MODEL = joblib.load(Path(__file__).resolve().parent / "models" / "price_model.joblib")


def predict_price(consignment):
    """Return the predicted price (SGD, Decimal) for a consignment."""
    row = {}
    for name in CATEGORICAL:
        row[name] = "none"
    for name in NUMERIC:
        row[name] = 0

    row["category"] = consignment.category.name
    row["brand"] = consignment.brand

    for name, value in consignment.specs_answers.items():
        if name in row:
            row[name] = value
    for name, value in consignment.condition_answers.items():
        if name in row:
            row[name] = value

    table = pd.DataFrame([row], columns=FEATURES)
    price = MODEL.predict(table)[0]
    return Decimal(str(price)).quantize(Decimal("0.01"))