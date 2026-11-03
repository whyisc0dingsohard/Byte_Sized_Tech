from functools import wraps

from django.http import HttpResponseForbidden
from django.shortcuts import redirect


def staff_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:staff_login")
        if request.user.role != "staff":
            return HttpResponseForbidden("Staff only")
        return view(request, *args, **kwargs)
    return wrapper