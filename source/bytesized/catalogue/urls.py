from django.urls import path

from . import views


app_name = "catalogue"

urlpatterns = [
    path("", views.product_list, name="home"),
    path("cart/", views.cart, name="cart"),
    path("cart/add/<int:pk>/", views.add_to_cart, name="add_to_cart"),
]
