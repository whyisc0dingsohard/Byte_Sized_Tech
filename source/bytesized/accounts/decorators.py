from functools import wraps

from django.shortcuts import redirect, render

from .models import STAFF_ROLES


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("accounts:staff_login")
            if request.user.role != "manager" and request.user.role not in roles:
                return render(request, "403.html", status=403)
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


staff_required = role_required(*STAFF_ROLES)
manager_required = role_required()