from django.urls import path

from . import views


app_name = "catalogue"

urlpatterns = [
    path("", views.product_list, name="home"),
]
