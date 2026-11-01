from django.urls import path

from . import views


app_name = "consignments"

urlpatterns = [
    path("sell/", views.sell, name="sell"),
]
