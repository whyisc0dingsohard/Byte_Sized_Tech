from django.urls import path

from . import views


app_name = "accounts"

urlpatterns = [
    path("", views.home, name="home"),
    path("signup/", views.customer_signup, name="customer_signup"),
    path("login/", views.customer_login, name="customer_login"),
    path("profile/", views.customer_profile, name="customer_profile"),
    path("profile/delete/", views.delete_account, name="delete_account"),
    path("logout/", views.CustomerLogoutView.as_view(), name="logout"),
    path("staff/login/", views.staff_login, name="staff_login"),
    path("staff/", views.staff_home, name="staff_home"),
    path("staff/stats/", views.business_stats, name="business_stats"),
    path("staff/models/", views.ml_models, name="ml_models"),
    path("staff/customers/", views.customers, name="customers"),
    path("staff/customers/<int:pk>/", views.customer_detail, name="customer_detail"),
    path("staff/customers/<int:pk>/active/", views.set_customer_active, name="set_customer_active"),
    path("staff/model/retrain/", views.retrain_model, name="retrain_model"),
]
