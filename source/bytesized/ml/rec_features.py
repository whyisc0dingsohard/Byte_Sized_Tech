"""
The inputs the RECOMMENDATION model expects. The training scripts and ml/recommender.py
both use these functions, so the app always sends the model the same numbers it was
trained on.

1. build_profile: a customer's recent browsing (their BrowsingEvent rows) becomes a
   profile: which categories and brands they look at, and the price and discount they
   usually go for.
2. pair_features: one listed product is compared with that profile, giving the five
   numbers in FEATURES. The model turns them into the chance the customer engages
   with the product.
"""

import math

EVENT_WEIGHT = {"view": 1.0, "rec_click": 1.0, "cart": 3.0, "purchase": 5.0}  # stronger actions count more
HALF_LIFE_DAYS = 14  # an event 14 days old counts half as much as one from today
MIN_EVENTS = 3       # with fewer events than this there is not enough to recommend from

FEATURES = ["category_affinity", "brand_affinity", "price_fit", "discount_gap", "freshness"]


def build_profile(events, now):
    """events: dicts with category, brand, price, discount_percent, event_type and created_at."""
    categories = {}
    brands = {}
    total = log_price = discount = 0.0
    for event in events:
        age_days = (now - event["created_at"]).total_seconds() / 86400
        weight = EVENT_WEIGHT[event["event_type"]] * 0.5 ** (age_days / HALF_LIFE_DAYS)
        categories[event["category"]] = categories.get(event["category"], 0) + weight
        brands[event["brand"]] = brands.get(event["brand"], 0) + weight
        log_price += weight * math.log(float(event["price"]) + 1)
        discount += weight * event["discount_percent"]
        total += weight
    return {
        "categories": {name: value / total for name, value in categories.items()},  # shares that add up to 1
        "brands": {name: value / total for name, value in brands.items()},
        "log_price": log_price / total,  # the usual price, on a log scale so $50 vs $60 counts like $500 vs $600
        "discount": discount / total,    # the usual discount %
    }


def pair_features(profile, listing):
    """listing: a dict with category, brand, price, discount_percent and days_listed."""
    price_gap = abs(math.log(float(listing["price"]) + 1) - profile["log_price"])
    return {
        "category_affinity": profile["categories"].get(listing["category"], 0.0),
        "brand_affinity": profile["brands"].get(listing["brand"], 0.0),
        "price_fit": math.exp(-price_gap),  # 1 = their usual price, towards 0 as it moves away
        "discount_gap": (listing["discount_percent"] - profile["discount"]) / 100,  # above 0 = bigger discount than usual
        "freshness": math.exp(-listing["days_listed"] / 30),  # 1 = listed today
    }


def reason(features, listing):
    """A short line under a recommended product saying why it was picked."""
    if features["brand_affinity"] >= 0.25:
        return f"{listing['brand'].upper()}, a brand you like"
    if features["discount_gap"] >= 0.05:
        return "Bigger discount than you usually get"
    if features["category_affinity"] >= 0.3:
        return f"More {listing['category']}"
    if features["price_fit"] >= 0.8:
        return "In your usual price range"
    return "Picked for you"
