from django.contrib.auth import login
from django.contrib.auth.forms import AuthenticationForm
from django.shortcuts import redirect, render

from .forms import CustomerSignUpForm


def customer_signup(request):
    if request.method == "POST":
        form = CustomerSignUpForm(request.POST)
        if form.is_valid():
            form.save()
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
                return redirect("accounts:customer_login") 
            form.add_error(None, "Only customers can log in here.")
    else:
        form = AuthenticationForm()

    return render(request, "accounts/customer_login.html", {"form": form})
