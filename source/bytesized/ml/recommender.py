"""
Recommendation model: picks the listed products for a customer's "Recommended for you"
row on the catalogue home page. The model is trained by ml/training/train_rec_model.py.
"""

import json
import logging
from pathlib import Path

import joblib
import pandas as pd
from django.utils import timezone

from .rec_features import FEATURES, MIN_EVENTS, build_profile, pair_features, reason

MODEL_PATH = Path(__file__).resolve().parent / "models" / "rec_model.joblib"
INFO_PATH = MODEL_PATH.with_suffix(".json")
logger = logging.getLogger(__name__)

_loaded = {"changed": None, "model": None}


def load_model():
    """The saved model, or None. Loaded again only when the file changes, so a retrain is used without a restart."""
    if not MODEL_PATH.exists():
        return None
    changed = MODEL_PATH.stat().st_mtime
    if _loaded["changed"] != changed:
        # joblib can run code hidden in a file, so only ever load the file our own training script saved
        _loaded["model"] = joblib.load(MODEL_PATH)
        _loaded["changed"] = changed
    return _loaded["model"]


def model_info():
    """The summary saved with the model (when trained, algorithm, test score), or None."""
    try:
        return json.loads(INFO_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def recommend_for(user, products, limit=12):
    """Up to `limit` (product, reason) pairs from `products`, best first.
    Empty for visitors, staff, customers with too little browsing, or if anything goes wrong."""
    from catalogue.models import BrowsingEvent, Cart  # here, not at the top, to avoid a circular import

    if not user.is_authenticated or user.role != "customer":
        return []
    events = list(
        BrowsingEvent.objects.filter(user=user)  # newest first
        .values("category", "brand", "price", "discount_percent", "event_type", "created_at")[:50]
    )
    if len(events) < MIN_EVENTS:
        return []

    try:
        model = load_model()
        if model is None:
            return []
        in_cart = set(Cart.objects.filter(user=user).values_list("products", flat=True))
        candidates = [
            product for product in products
            if product.consignment.seller_id != user.pk and product.pk not in in_cart  # not their own, not already in cart
        ]
        if not candidates:
            return []

        profile = build_profile(events, timezone.now())
        listings = [
            {
                "category": product.consignment.category.name,
                "brand": product.consignment.brand,
                "price": product.price,
                "discount_percent": product.discount_percent,
                "days_listed": product.days_listed,
            }
            for product in candidates
        ]
        rows = [pair_features(profile, listing) for listing in listings]
        chances = model.predict_proba(pd.DataFrame(rows, columns=FEATURES))[:, 1]  # chance of picking each one

        ranked = sorted(zip(chances, candidates, rows, listings), key=lambda item: item[0], reverse=True)[:limit]
        return [(product, reason(row, listing)) for _, product, row, listing in ranked]
    except Exception:  # the home page must still load if the model breaks
        logger.exception("Recommendations failed")
        return []
