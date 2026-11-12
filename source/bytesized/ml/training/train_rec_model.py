"""
Trains the RECOMMENDATION model (classification) and saves it to
ml/models/rec_model.joblib, with a short summary in ml/models/rec_model.json that the
staff home page shows.

Run from source/bytesized (the folder with manage.py), after generating the data:
    python ml/training/train_rec_model.py

The model predicts the chance a customer picks a listing (1) or not (0) from the five
features in ml/rec_features.py. The app shows each customer the listings with the
highest chance.

Two algorithms are tried:
  * Logistic Regression: a weighted sum of the features, easy to explain.
  * Random Forest: many decision trees that vote, like the price model.
The Random Forest is kept only if it is clearly better (see below).

Test score ("hit rate"): in each round of 8 listings a shopper saw, does the model rank
the one they actually picked first? Random guessing gets 12.5%. The model must also beat
simple rules that use no learning.

The test shoppers are kept out of training completely (split by shopper, not by row),
otherwise the same shopper's rounds would appear on both sides and inflate the score.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.rec_features import FEATURES  # noqa: E402

HERE = Path(__file__).resolve().parent
df = pd.read_csv(HERE / "rec_data.csv")

train_rows, test_rows = next(GroupShuffleSplit(test_size=0.2, random_state=42).split(df, groups=df["user"]))
train, test = df.iloc[train_rows], df.iloc[test_rows]


def hit_rate(scores):
    """Share of test rounds where the highest-scored listing is the one the shopper picked."""
    scored = test.assign(score=scores)
    best = scored.loc[scored.groupby("round")["score"].idxmax()]
    return best["picked"].mean()


candidates = {
    "Logistic Regression": Pipeline([
        ("scale", StandardScaler()),
        ("logistic", LogisticRegression(max_iter=1000)),
    ]),
    "Random Forest": RandomForestClassifier(n_estimators=200, min_samples_leaf=20, random_state=42, n_jobs=-1),
}
results = {}
for name, model in candidates.items():
    model.fit(train[FEATURES], train["picked"])
    results[name] = hit_rate(model.predict_proba(test[FEATURES])[:, 1])

baselines = {
    "Newest first": hit_rate(test["freshness"]),
    "Their top category": hit_rate(test["category_affinity"]),
    "Equal-weight rule": hit_rate(test[["category_affinity", "brand_affinity", "price_fit", "discount_gap"]].sum(axis=1)),
}

print(f"Tested on {test['round'].nunique()} rounds from shoppers the model never saw (random guess = 12.5%):")
for name, score in {**results, **baselines}.items():
    print(f"  {name:20} {score:.1%}")

# Keep the Random Forest only if it is clearly better (by 1 point or more): otherwise the
# Logistic Regression is as good, far smaller, and its weights can be read and explained.
best_name = "Random Forest" if results["Random Forest"] >= results["Logistic Regression"] + 0.01 else "Logistic Regression"
best_baseline = max(baselines, key=baselines.get)
model = candidates[best_name]

if best_name == "Logistic Regression":  # its weights show what matters most (features are scaled, so they compare)
    print("Weights:", ", ".join(f"{f} {w:+.2f}" for f, w in zip(FEATURES, model.named_steps["logistic"].coef_[0])))

out = HERE.parent / "models" / "rec_model.joblib"
out.parent.mkdir(exist_ok=True)
joblib.dump(model, out, compress=3)
out.with_suffix(".json").write_text(json.dumps({
    "trained_at": datetime.now(timezone.utc).isoformat(),
    "algorithm": best_name,
    "data": "synthetic",
    "rows": len(df),
    "shoppers": int(df["user"].nunique()),
    "hit_rate": round(results[best_name], 3),
    "baseline": best_baseline,
    "baseline_hit_rate": round(baselines[best_baseline], 3),
}, indent=2), encoding="utf-8")
print(f"Kept {best_name}. Saved model to {out}")
