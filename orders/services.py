from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from catalog.models import Product
from coupons.services import on_order_cancelled
from wallet import services as wallet

from .models import Order

User = get_user_model()


class OrderError(Exception):
    """Business-rule violation; str(exc) is safe to show to users."""


def _check_partner(partner):
    if partner is None:
        raise OrderError("Choose a delivery partner before marking the order shipped.")
    if partner.role != User.Role.DELIVERY or not partner.is_active:
        raise OrderError(f"{partner.email} isn't an active delivery partner.")


@transaction.atomic
def change_status(order, new_status, by=None, partner=None):
    """
    Move an order along PLACED → SHIPPED → DELIVERED, or cancel it.
    Shipping needs the delivery partner who will take it to the customer.
    Marking it delivered here is the admin's override; normally the partner does it with a photo
    (see confirm_delivery).
    Cancelling refunds the price paid to the wallet, returns the unit to stock,
    cancels the order's unused tickets and gives back the coupon it was bought with.
    """
    order = Order.objects.select_for_update().get(pk=order.pk)
    if new_status not in order.allowed_next_statuses():
        label = Order.Status(new_status).label if new_status in Order.Status.values else new_status
        raise OrderError(f"Cannot change order #{order.pk} from {order.get_status_display()} to {label}.")
    fields = ["status", "updated_at"]
    if new_status == Order.Status.SHIPPED:
        _check_partner(partner)
        order.delivery_partner = partner
        order.shipped_at = timezone.now()
        fields += ["delivery_partner", "shipped_at"]
    elif new_status == Order.Status.DELIVERED:
        order.delivered_at = timezone.now()
        fields.append("delivered_at")
    order.status = new_status
    order.save(update_fields=fields)
    if new_status == Order.Status.CANCELLED:
        wallet.refund(order.user, order.price_paid, reference=order.reference,
                      note=f"Order #{order.pk} cancelled", by=by)
        Product.objects.filter(pk=order.product_id).update(stock=F("stock") + 1)
        on_order_cancelled(order)
    return order


@transaction.atomic
def reassign_partner(order, partner):
    """Give a shipped order to another delivery partner (e.g. the first one is unavailable)."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status != Order.Status.SHIPPED:
        raise OrderError(f"Only orders that are out for delivery can be reassigned (order #{order.pk} is "
                         f"{order.get_status_display().lower()}).")
    _check_partner(partner)
    order.delivery_partner = partner
    order.save(update_fields=["delivery_partner", "updated_at"])
    return order


@transaction.atomic
def confirm_delivery(order, partner, photo, note=""):
    """
    The delivery partner handed the parcel over: store the photo they took and mark the order delivered.
    Only the partner the order is assigned to can do this, and only while it's out for delivery.
    """
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.delivery_partner_id != partner.pk:
        raise OrderError(f"Order #{order.pk} isn't assigned to you.")
    if order.status == Order.Status.DELIVERED:
        raise OrderError(f"Order #{order.pk} is already marked delivered.")
    if order.status != Order.Status.SHIPPED:
        raise OrderError(f"Order #{order.pk} is {order.get_status_display().lower()}, so it can't be delivered.")
    if not photo:
        raise OrderError("Take a photo of the delivery first.")
    order.delivery_photo = photo  # saved to private storage along with the row
    order.delivery_note = (note or "").strip()[:120]
    order.status = Order.Status.DELIVERED
    order.delivered_at = timezone.now()
    order.save(update_fields=["delivery_photo", "delivery_note", "status", "delivered_at", "updated_at"])
    return order
