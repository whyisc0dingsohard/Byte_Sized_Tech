from datetime import datetime

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LogoutView
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .forms import CloseAccountForm, CustomerProfileForm, CustomerSignUpForm
from .models import STAFF_ROLES, CustomerProfile
from consignments.models import Consignment
from catalogue.models import BrowsingEvent
from ml.recommender import model_info
from .decorators import staff_required


def customer_signup(request):
    if request.method == "POST":
        form = CustomerSignUpForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Account created. Please log in.")
            return redirect("accounts:customer_login")
    else:
        form = CustomerSignUpForm()

    return render(request, "accounts/customer_signup.html", {"form": form})


def customer_login(request):
    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            if user.role == "customer":
                login(request, user)
                messages.success(request, "Logged in successfully.")
                return redirect("catalogue:home")
            form.add_error(None, "Only customers can log in here.")
    else:
        form = AuthenticationForm()

    return render(request, "accounts/customer_login.html", {"form": form})

def staff_login(request):
    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            if user.role in STAFF_ROLES:
                login(request, user)
                messages.success(request, "Logged in successfully.")
                return redirect("accounts:staff_home")
            form.add_error(None, "Only staff can log in here")
    else:
        form = AuthenticationForm()

    return render(request, "accounts/staff_login.html", {"form": form})


class CustomerLogoutView(LogoutView):
    def post(self, request):
        was_staff = request.user.is_authenticated and request.user.is_staff_role  # check before logging out, the user is gone after
        response = super().post(request)
        messages.success(request, "Logged out successfully.")
        if was_staff:
            return redirect("accounts:staff_login")  # staff go back to the staff login, customers to the customer login
        return response


def home(request):
    return redirect("catalogue:home")


@login_required
def customer_profile(request):
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)

    if request.method == "POST":
        form = CustomerProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Profile updated successfully.")
            return redirect("accounts:customer_profile")
    else:
        form = CustomerProfileForm(instance=profile)

    return render(
        request,
        "accounts/customer_profile.html",
        {"form": form},
    )

@login_required
def close_account(request):
    if request.user.role != "customer":
        messages.error(request, "Only customers can delete their account here.")
        return redirect("accounts:home")

    open_items = request.user.open_items() #orders, products or payouts still in progress
    form = CloseAccountForm(request.POST or None, user=request.user)

    if request.method == "POST":
        if open_items:
            messages.error(request, "You cannot delete your account while something is still open.")
        elif form.is_valid():
            request.user.delete_account()
            logout(request)
            messages.success(request, "Your account and personal details have been deleted.")
            return redirect("catalogue:home")

    return render(request, "accounts/close_account.html", {"form": form, "open_items": open_items})


@staff_required
def staff_home(request):
    to_return = Consignment.objects.filter(
        status="retrieve_in_store",
    ).order_by("handover_day")
    to_receive = Consignment.objects.filter(
        status = "agreed"
    ).order_by("handover_day")
    to_inspect = Consignment.objects.filter(
        status = "received"
    ).order_by("handover_day")

    rec_model = model_info() #summary of the recommendation model, or None if not trained yet
    if rec_model:
        rec_model["trained_at"] = datetime.fromisoformat(rec_model["trained_at"])
        rec_model["new_events"] = BrowsingEvent.objects.filter(created_at__gt=rec_model["trained_at"]).count()

    return render(request,
                  "accounts/staff_home.html",
                  {"to_receive": to_receive, "to_inspect": to_inspect, "to_return": to_return,
                   "rec_model": rec_model, "events_logged": BrowsingEvent.objects.count()})