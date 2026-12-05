from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.urls import reverse


def delivery_required(view_func):
    """Anonymous visitors go to the delivery login; customers and admins get a 403."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse("delivery:login"))
        if not request.user.is_delivery_partner:
            raise PermissionDenied("This area is for Dealquest delivery partners.")
        return view_func(request, *args, **kwargs)

    return wrapper
