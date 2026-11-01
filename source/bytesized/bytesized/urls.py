from django.urls import include, path

urlpatterns = [
    path("", include("accounts.urls")),
    path("catalogue/", include("catalogue.urls")),
    path("", include("consignments.urls")),
]
