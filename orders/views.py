from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render

from .models import Order


@login_required
def my_orders(request):
    orders = Order.objects.filter(user=request.user).select_related("product")
    status = request.GET.get("status", "")
    if status in Order.Status.values:
        orders = orders.filter(status=status)
    page = Paginator(orders, 10).get_page(request.GET.get("page"))
    return render(request, "orders/my_orders.html",
                  {"page_obj": page, "status": status, "statuses": Order.Status.choices})


@login_required
def order_detail(request, pk):
    order = get_object_or_404(Order.objects.select_related("product__category", "coupon__owner__profile",
                                                           "delivery_partner__profile"),
                              pk=pk, user=request.user)
    return render(request, "orders/order_detail.html", {"order": order, "tickets": order.coupons.all()})


@login_required
def delivery_photo(request, pk):
    """The delivery photo, only for the customer, the delivery partner who took it, and admins."""
    order = get_object_or_404(Order, pk=pk)
    user = request.user
    if not (order.user_id == user.pk or order.delivery_partner_id == user.pk or user.is_staff):
        raise PermissionDenied
    if not order.delivery_photo:
        raise Http404
    try:
        handle = order.delivery_photo.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    response = FileResponse(handle, content_type="image/jpeg", filename=f"delivery-order-{order.pk}.jpg")
    response["Content-Disposition"] = response["Content-Disposition"].replace("attachment", "inline")
    response["Cache-Control"] = "private, no-store"
    return response
