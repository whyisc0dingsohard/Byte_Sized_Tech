"""
Trains the PRICE model (regression) and saves it to ml/models/price_model.joblib.

Run from source/bytesized (the folder with manage.py), after generating the data:
    python ml/training/train_price_model.py

Algorithm: Random Forest Regressor inside a scikit-learn Pipeline. The pipeline
one-hot encodes the text columns itself, so the app passes plain values such as
{"category": "Graphics Cards", "brand": "msi", ...}. Values it never saw in training
(e.g. a new brand) are ignored instead of causing an error.
"""

import sys
from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.features import CATEGORICAL, FEATURES, NUMERIC, TARGET  # noqa: E402

HERE = Path(__file__).resolve().parent
df = pd.read_csv(HERE / "price_data.csv")

X = df[FEATURES]
y = df[TARGET]
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

model = Pipeline([
    ("prepare", ColumnTransformer([
        ("text", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ("numbers", "passthrough", NUMERIC),
    ])),
    ("forest", RandomForestRegressor(n_estimators=100, min_samples_leaf=5, random_state=42, n_jobs=-1)),
])
model.fit(X_train, y_train)

predicted = model.predict(X_test)
print(f"Tested on {len(X_test)} rows the model never saw:")
print(f"  Mean absolute error: ${mean_absolute_error(y_test, predicted):.2f}")
print(f"  R squared: {r2_score(y_test, predicted):.3f}  (1.0 is perfect)")

out = HERE.parent / "models" / "price_model.joblib"
out.parent.mkdir(exist_ok=True)
joblib.dump(model, out, compress=3)  # compressed: about 3 MB instead of 50 MB
print(f"Saved model to {out}")
