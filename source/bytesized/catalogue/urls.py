from django.urls import path

from . import views


app_name = "catalogue"

urlpatterns = [
    path("", views.product_list, name="home"),
    path("product/<int:pk>/", views.product_detail, name="product_detail"),
    path("help/", views.help_page, name="help"),
    path("search/", views.search, name="search"),
    path("search/suggest/", views.search_suggestions, name="search_suggestions"),
    path("cart/", views.cart, name="cart"),
    path("orders/", views.orders, name="orders"),
    path("history/", views.buy_history, name="history"),
    path("history/<int:pk>/return/", views.return_request, name="return_request"),
    path("history/<int:pk>/warranty/", views.warranty_claim, name="warranty_claim"),
    path("history/sell/", views.sell_history, name="sell_history"),
    path("cart/add/<int:pk>/", views.add_to_cart, name="add_to_cart"),
    path("cart/remove/<int:pk>/", views.remove_from_cart, name="remove_from_cart"),
    path("wishlist/", views.wishlist, name="wishlist"),
    path("wishlist/add/<int:pk>/", views.add_to_wishlist, name="add_to_wishlist"),
    path("wishlist/remove/<int:pk>/", views.remove_from_wishlist, name="remove_from_wishlist"),
    path("cart/checkout/", views.checkout, name="checkout"),
    path("cart/checkout/pay/", views.checkout_pay, name="checkout_pay"),
    path("staff/orders/", views.staff_orders, name="staff_orders"),
    path("staff/orders/<int:pk>/update/", views.update_order, name="update_order"),
]
