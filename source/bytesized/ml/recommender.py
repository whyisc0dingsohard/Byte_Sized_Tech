"""
Recommendation model: picks the listed products for a customer's "Recommended for you"
row on the catalogue home page (recommend_for), and the "Similar products" row on a
product page (similar_to). The model is trained by ml/training/train_rec_model.py.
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
        profile = build_profile(events, timezone.now())
        ranked = rank(model, profile, candidates, limit)
        return [(product, reason(row, listing)) for product, row, listing in ranked]
    except Exception:  # the home page must still load if the model breaks
        logger.exception("Recommendations failed")
        return []


def similar_to(product, products, user, limit=8):
    """Up to `limit` products from `products` that are like `product`, best first.
    Uses the same model: it scores what a shopper whose only interest is this product would pick,
    so the same brand and a similar price and discount score highest. Products in the same
    category are always shown first.
    Works for visitors too. Empty if anything goes wrong."""
    try:
        model = load_model()
        if model is None:
            return []
        now = timezone.now()
        profile = build_profile([{**listing_of(product), "event_type": "view", "created_at": now}], now)
        candidates = [
            other for other in products
            if other.pk != product.pk and other.consignment.seller_id != user.pk  # not itself, not the viewer's own
        ]
        ranked = [other for other, _, _ in rank(model, profile, candidates, len(candidates))]
        # the same kind of part always comes first (in the model's order), then the best of the rest
        same_category = [other for other in ranked if other.consignment.category_id == product.consignment.category_id]
        return (same_category + [other for other in ranked if other not in same_category])[:limit]
    except Exception:  # the product page must still load if the model breaks
        logger.exception("Similar products failed")
        return []


def listing_of(product):
    """The product details the features need."""
    return {
        "category": product.consignment.category.name,
        "brand": product.consignment.brand,
        "price": product.price,
        "discount_percent": product.discount_percent,
        "days_listed": product.days_listed,
    }


def rank(model, profile, candidates, limit):
    """The `limit` candidates the model gives the highest chance of being picked, as (product, features, listing)."""
    if not candidates:
        return []
    listings = [listing_of(product) for product in candidates]
    rows = [pair_features(profile, listing) for listing in listings]
    chances = model.predict_proba(pd.DataFrame(rows, columns=FEATURES))[:, 1]  # chance of picking each one
    ranked = sorted(zip(chances, candidates, rows, listings), key=lambda item: item[0], reverse=True)[:limit]
    return [(product, row, listing) for _, product, row, listing in ranked]
