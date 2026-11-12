from functools import wraps

from django.http import HttpResponseForbidden
from django.shortcuts import redirect


def staff_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:staff_login")
        if request.user.role not in ("staff", "manager"):
            return HttpResponseForbidden("Staff only")
        return view(request, *args, **kwargs)
    return wrapper

def manager_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:staff_login")
        if request.user.role != "manager":
            return HttpResponseForbidden("Managers only")
        return view(request, *args, **kwargs)
    return wrapper