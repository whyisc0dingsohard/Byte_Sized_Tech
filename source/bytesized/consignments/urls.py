from django.urls import path

from . import views


app_name = "consignments"

urlpatterns = [
    path("sell/", views.sell, name="sell"),
    path("sell/quote/<int:pk>/", views.quote, name="quote"),
    path("staff/inspect/<int:pk>/", views.inspect, name="inspect"),
]
