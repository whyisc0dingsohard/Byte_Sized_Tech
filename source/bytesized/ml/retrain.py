"""
Retrains the RECOMMENDATION model from the staff home page (STF-11), using the synthetic
shoppers from ml/training/rec_data.csv PLUS the real browsing logged in BrowsingEvent.

Real browsing becomes training rows the same way the synthetic data does: each time a
customer with at least MIN_EVENTS earlier events views, carts or buys a product, that
product is one "pick" (labelled 1) shown next to 7 other products from the logged
listings (labelled 0). Their profile is built only from what they did BEFORE that event,
so the model never sees the answer.

The new model is tested on shoppers it never saw: the same synthetic test shoppers as
ml/training/train_rec_model.py (same split), plus one in five real customers. The old
model is scored on exactly the same test rows, and the new model replaces it only if its
hit rate is no worse (within half a percentage point, since a few real test rounds can
move the score by that much by luck alone). Same algorithms and the same "keep the Random Forest only if
clearly better" rule as train_rec_model.py.
"""

import json
import random
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .rec_features import FEATURES, MIN_EVENTS, build_profile, pair_features
from .recommender import INFO_PATH, MODEL_PATH, load_model

DATA_PATH = Path(__file__).resolve().parent / "training" / "rec_data.csv"
SHOWN = 8              # listings in one round, as in the synthetic data
TOLERANCE = 0.005      # half a percentage point: smaller differences are just luck on a few test rounds
REAL_ID_START = 1_000_000  # real customer and round numbers start here, so they never clash with synthetic ones


def real_rows():
    """Training rows built from logged BrowsingEvent rows, in the same columns as rec_data.csv."""
    from catalogue.models import BrowsingEvent  # here, not at the top, to avoid a circular import

    events = list(
        BrowsingEvent.objects.select_related("product")
        .order_by("user_id", "created_at")
        .values("user_id", "product_id", "product__listed_at", "category", "brand", "price",
                "discount_percent", "event_type", "created_at")
    )
    # every listing anyone looked at, as it was at the time (copied onto the event)
    pool = {}
    for event in events:
        pool.setdefault((event["product_id"], event["category"], event["brand"], event["price"]), event)
    pool = list(pool.values())

    rng = random.Random(42)  # same rows every time for the same events
    rows = []
    history = {}
    round_id = REAL_ID_START
    for event in events:
        earlier = history.setdefault(event["user_id"], [])
        others = [listing for listing in pool if listing["product_id"] != event["product_id"]]
        if len(earlier) >= MIN_EVENTS and len(others) >= SHOWN - 1:
            profile = build_profile(earlier, event["created_at"])
            shown = [event] + rng.sample(others, SHOWN - 1)
            for position, listing in enumerate(shown):
                listed_at = listing["product__listed_at"]
                days = max((event["created_at"] - listed_at).days, 0) if listed_at else 0
                features = pair_features(profile, {**listing, "days_listed": days})
                rows.append({"user": REAL_ID_START + event["user_id"], "round": round_id,
                             **features, "picked": 1 if position == 0 else 0})
            round_id += 1
        earlier.append(event)
    return pd.DataFrame(rows, columns=["user", "round", *FEATURES, "picked"]), len(events)


def hit_rate(test, scores):
    """Share of test rounds where the highest-scored listing is the one the shopper picked."""
    scored = test.assign(score=scores)
    best = scored.loc[scored.groupby("round")["score"].idxmax()]
    return float(best["picked"].mean())


def retrain():
    """Train a new model; save it only if it is no worse than the current one. Returns a summary dict."""
    synthetic = pd.read_csv(DATA_PATH)
    train_idx, test_idx = next(GroupShuffleSplit(test_size=0.2, random_state=42).split(synthetic, groups=synthetic["user"]))
    real, real_events = real_rows()
    real_test = real["user"] % 5 == 0  # one in five real customers is kept for testing

    train = pd.concat([synthetic.iloc[train_idx], real[~real_test]], ignore_index=True)
    test = pd.concat([synthetic.iloc[test_idx], real[real_test]], ignore_index=True)

    candidates = {
        "Logistic Regression": Pipeline([("scale", StandardScaler()), ("logistic", LogisticRegression(max_iter=1000))]),
        "Random Forest": RandomForestClassifier(n_estimators=200, min_samples_leaf=20, random_state=42, n_jobs=-1),
    }
    scores = {}
    for name, model in candidates.items():
        model.fit(train[FEATURES], train["picked"])
        scores[name] = hit_rate(test, model.predict_proba(test[FEATURES])[:, 1])
    best_name = "Random Forest" if scores["Random Forest"] >= scores["Logistic Regression"] + 0.01 else "Logistic Regression"

    baselines = {
        "Newest first": hit_rate(test, test["freshness"]),
        "Their top category": hit_rate(test, test["category_affinity"]),
        "Equal-weight rule": hit_rate(test, test[["category_affinity", "brand_affinity", "price_fit", "discount_gap"]].sum(axis=1)),
    }
    best_baseline = max(baselines, key=baselines.get)

    old_model = load_model()
    old_score = hit_rate(test, old_model.predict_proba(test[FEATURES])[:, 1]) if old_model is not None else 0.0
    new_score = scores[best_name]
    kept = new_score >= old_score - TOLERANCE  # "no worse", allowing for noise

    if kept:
        joblib.dump(candidates[best_name], MODEL_PATH, compress=3)
        INFO_PATH.write_text(json.dumps({
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "algorithm": best_name,
            "data": "synthetic + real",
            "rows": len(train) + len(test),
            "shoppers": int(synthetic["user"].nunique() + real["user"].nunique()),
            "real_events": real_events,
            "hit_rate": round(new_score, 3),
            "baseline": best_baseline,
            "baseline_hit_rate": round(baselines[best_baseline], 3),
        }, indent=2), encoding="utf-8")

    return {"kept": kept, "algorithm": best_name, "new_hit_rate": new_score, "old_hit_rate": old_score,
            "real_events": real_events, "real_rows": len(real)}
