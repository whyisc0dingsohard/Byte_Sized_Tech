from .models import Review


def rating(request):
    # adds the review summary and the 3 newest reviews to every page, for "Recent reviews" in the footer (base.html)
    average_rating, rating_count = Review.average()
    latest_reviews = Review.objects.select_related("order__product__consignment").order_by("-created_at")[:3]
    return {"average_rating": average_rating, "rating_count": rating_count, "latest_reviews": latest_reviews}
