from functools import wraps

from django.http import HttpResponseForbidden
from django.shortcuts import redirect

from .models import STAFF_ROLES


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("accounts:staff_login")
            if request.user.role != "manager" and request.user.role not in roles:
                return HttpResponseForbidden("Your role can't open this page")
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


staff_required = role_required(*STAFF_ROLES)
manager_required = role_required()