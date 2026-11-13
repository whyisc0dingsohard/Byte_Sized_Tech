from django.urls import path

from . import views


app_name = "consignments"

urlpatterns = [
    path("my_product/", views.my_product, name="my_product"),
    path("my_product/sell/", views.sell, name="sell"),
    path("my_product/sell/quote/<int:pk>/", views.quote, name="quote"),
    path("my_product/relist/<int:pk>/", views.relist, name="relist"),
    path("my_product/withdraw/<int:pk>/", views.withdraw, name="withdraw"),
    path("staff/handovers/", views.handovers, name="handovers"),
    path("staff/inspections/", views.inspections, name="inspections"),
    path("staff/retrievals/", views.retrievals, name="retrievals"),
    path("staff/inspect/<int:pk>/", views.inspect, name="inspect"),
    path("staff/receive/<int:pk>/", views.mark_received, name="mark_received"),
    path("staff/return/<int:pk>/", views.mark_returned, name="mark_returned"),
    path("staff/reminders/", views.reminders, name="reminders"),
    path("staff/reminders/<int:pk>/done/", views.mark_reminded, name="mark_reminded"),
    path("staff/photos/", views.manage_photos, name="manage_photos"),
    path("staff/photos/<int:pk>/", views.update_photos, name="update_photos"),
    path("staff/payouts/", views.payouts, name="payouts"),
    path("staff/payouts/<int:pk>/paid/", views.mark_paid, name="mark_paid"),
    path("staff/settings/", views.business_rules, name="business_rules"),
]
