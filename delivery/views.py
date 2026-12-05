from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.forms import StyledPasswordChangeForm
from orders import services as order_services
from orders.models import Order

from .decorators import delivery_required
from .forms import DeliveryLoginForm, DeliveryPhotoForm

S = Order.Status


class DeliveryLoginView(auth_views.LoginView):
    """Separate login page for delivery partners. Customers and admins are turned away here."""

    template_name = "delivery/login.html"
    authentication_form = DeliveryLoginForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_delivery_partner:
            return redirect("delivery:home")
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self):
        nxt = self.get_redirect_url()
        if nxt and nxt.startswith("/delivery/") and url_has_allowed_host_and_scheme(
                nxt, allowed_hosts={self.request.get_host()}, require_https=self.request.is_secure()):
            return nxt
        return reverse("delivery:home")

    def form_valid(self, form):
        messages.success(self.request, f"Welcome, {form.get_user().get_short_name()}!")
        return super().form_valid(form)


def _my_orders(request):
    return (Order.objects.filter(delivery_partner=request.user)
            .select_related("user__profile", "product__category"))


@delivery_required
def home(request):
    """Orders allocated to me that are out for delivery, oldest first."""
    to_deliver = _my_orders(request).filter(status=S.SHIPPED).order_by("shipped_at", "id")
    delivered = _my_orders(request).filter(status=S.DELIVERED)
    return render(request, "delivery/home.html", {
        "orders": to_deliver, "tab": "home",
        "delivered_today": delivered.filter(delivered_at__date=timezone.localdate()).count(),
        "delivered_total": delivered.count(),
    })


@delivery_required
def order(request, pk):
    """One allocated order: where it goes, and the form to upload the delivery photo."""
    order = get_object_or_404(_my_orders(request), pk=pk)
    form = DeliveryPhotoForm()
    if request.method == "POST":
        form = DeliveryPhotoForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                order_services.confirm_delivery(order, request.user, form.cleaned_data["photo"],
                                                form.cleaned_data["note"])
            except order_services.OrderError as exc:
                messages.error(request, str(exc))
                return redirect("delivery:order", pk=order.pk)
            messages.success(request, f"Order #{order.pk} delivered. The photo is saved and the customer can see it.")
            return redirect("delivery:home")
        messages.error(request, "The delivery wasn't saved. Please check the photo.")
    return render(request, "delivery/order.html", {"order": order, "form": form,
                                                   "tab": "home" if order.status == S.SHIPPED else "delivered"})


@delivery_required
def delivered(request):
    """My finished deliveries, newest first, with their photos."""
    orders = _my_orders(request).filter(status=S.DELIVERED).order_by("-delivered_at", "-id")
    page = Paginator(orders, 20).get_page(request.GET.get("page"))
    return render(request, "delivery/delivered.html", {"page_obj": page, "tab": "delivered",
                                                       "today": timezone.localdate().isoformat()})


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "delivery/password_change.html"
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy("delivery:home")

    def dispatch(self, request, *args, **kwargs):
        return delivery_required(super().dispatch)(request, *args, **kwargs)

    def form_valid(self, form):
        messages.success(self.request, "Your password has been changed.")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), "tab": "account"}
