from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LogoutView
from django.shortcuts import redirect, render

from .forms import CustomerSignUpForm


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


class CustomerLogoutView(LogoutView):
    def post(self, request):
        response = super().post(request)
        messages.success(request, "Logged out successfully.")
        return response


def home(request):
    return render(request, "accounts/home.html")
