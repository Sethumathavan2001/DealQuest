from django.conf import settings
from django.shortcuts import redirect

# Pages outside /delivery/ that a logged-in delivery partner may still open.
ALLOWED_FOR_PARTNERS = {("accounts", "logout"), ("orders", "delivery_photo")}


class DeliveryPartnerAreaMiddleware:
    """
    Delivery partners have their own UI and process: once logged in, every page outside /delivery/
    (the shop, wallet, tickets, panel...) sends them back to their delivery list.
    Customers and admins are kept out of /delivery/ by the delivery_required decorator.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated and user.is_delivery_partner):
            return None
        match = request.resolver_match
        if match and (match.namespace == "delivery" or (match.namespace, match.url_name) in ALLOWED_FOR_PARTNERS):
            return None
        if request.path.startswith((settings.STATIC_URL, settings.MEDIA_URL)):
            return None
        return redirect("delivery:home")
