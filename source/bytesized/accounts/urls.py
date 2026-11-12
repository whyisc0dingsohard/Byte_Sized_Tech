from django.urls import path

from . import views


app_name = "accounts"

urlpatterns = [
    path("", views.home, name="home"),
    path("signup/", views.customer_signup, name="customer_signup"),
    path("login/", views.customer_login, name="customer_login"),
    path("profile/", views.customer_profile, name="customer_profile"),
    path("profile/close/", views.close_account, name="close_account"),
    path("logout/", views.CustomerLogoutView.as_view(), name="logout"),
    path("staff/login/", views.staff_login, name="staff_login"),
    path("staff/", views.staff_home, name="staff_home"),
]
