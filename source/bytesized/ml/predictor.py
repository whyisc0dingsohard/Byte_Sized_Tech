"""
Price model: predicts a fair second-hand price (SGD) for a consignment.
The model is trained by ml/training/train_price_model.py.
"""

from datetime import datetime
from decimal import Decimal
from pathlib import Path

import joblib
import pandas as pd

from .features import CATEGORICAL, FEATURES, NUMERIC, TARGET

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


_info_cache = {}


def price_model_info():
    """Algorithm, training rows and test score of the price model, for the manager's ML page.
    Scored on the same 20% test rows as ml/training/train_price_model.py. Worked out once per model file."""
    from sklearn.metrics import mean_absolute_error, r2_score
    from sklearn.model_selection import train_test_split

    model_path = Path(__file__).resolve().parent / "models" / "price_model.joblib"
    changed = model_path.stat().st_mtime
    if _info_cache.get("changed") != changed:
        data = pd.read_csv(Path(__file__).resolve().parent / "training" / "price_data.csv")
        _, X_test, _, y_test = train_test_split(data[FEATURES], data[TARGET], test_size=0.2, random_state=42)
        predicted = MODEL.predict(X_test)
        forest = MODEL.steps[-1][1]
        _info_cache.update(changed=changed, info={
            "algorithm": f"Random Forest ({forest.n_estimators} trees)",
            "rows": len(data),
            "test_rows": len(X_test),
            "features": len(FEATURES),
            "mae": round(float(mean_absolute_error(y_test, predicted)), 2),
            "r2": round(float(r2_score(y_test, predicted)), 3),
            "trained_at": datetime.fromtimestamp(changed),
        })
    return _info_cache["info"]
