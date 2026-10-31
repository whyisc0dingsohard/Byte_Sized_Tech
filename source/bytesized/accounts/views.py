from django.shortcuts import redirect, render

from .forms import CustomerSignUpForm


def customer_signup(request):
    if request.method == "POST":
        form = CustomerSignUpForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("accounts:customer_signup")
    else:
        form = CustomerSignUpForm()

    return render(request, "accounts/customer_signup.html", {"form": form})
