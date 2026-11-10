from django.urls import path

from . import views


app_name = "catalogue"

urlpatterns = [
    path("", views.product_list, name="home"),
    path("cart/", views.cart, name="cart"),
    path("orders/", views.orders, name="orders"),
    path("cart/add/<int:pk>/", views.add_to_cart, name="add_to_cart"),
    path("cart/remove/<int:pk>/", views.remove_from_cart, name="remove_from_cart"),
    path("cart/checkout/", views.checkout, name="checkout"),
    path("cart/checkout/pay/", views.checkout_pay, name="checkout_pay"),
    path("staff/orders/", views.staff_orders, name="staff_orders"),
    path("staff/orders/<int:pk>/update/", views.update_order, name="update_order"),
]
