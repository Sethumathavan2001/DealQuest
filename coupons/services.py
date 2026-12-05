"""
Ticket-coupon rules. Views call these functions; they never change coupons or orders directly.

purchase       Buy a product at its ticket price (directly, or with a coupon someone sent you).
               The order is complete straight away, and the buyer receives `ticket_count` new coupons.
send_coupon    Share one of your unshared coupons with a person (or yourself).
revoke_coupon  Take back a coupon that was sent but not used yet.
assign_coupon  Admin: give a coupon to someone else.
cancel_coupon  Admin: cancel an unused coupon.
on_order_cancelled
               Called when an order is cancelled: its unused coupons are cancelled, and the
               coupon it was bought with goes back to the buyer's cart.

Nobody earns money when someone else uses a coupon. Wallet money only moves between
the buyer and the store (purchase and refund).
"""
from django.db import transaction
from django.utils import timezone

from catalog.models import Product
from core.templatetags.dq import money0
from orders.models import Order
from wallet import services as wallet
from wallet.models import WalletTransaction

from .models import Coupon

S = Coupon.Status


class CouponError(Exception):
    """Business-rule violation; str(exc) is safe to show to users."""


class ProfileIncomplete(CouponError):
    def __init__(self):
        super().__init__("Please add your full name, address, city and pincode before buying, "
                         "so we know where to ship your order.")


def matching_products(coupon):
    """Products a coupon can be used for: same ticket count and same ticket price."""
    return Product.objects.filter(is_active=True, ticket_count=coupon.ticket_count, ticket_price=coupon.price)


def coupon_fits(coupon, product):
    return product.ticket_count == coupon.ticket_count and product.ticket_price == coupon.price


def _issue_coupons(order):
    product = order.product
    Coupon.objects.bulk_create([
        Coupon(source_order=order, owner=order.user, ticket_count=product.ticket_count, price=product.ticket_price)
        for _ in range(product.ticket_count)
    ])


@transaction.atomic
def purchase(user, product, coupon=None):
    """Pay the ticket price from the wallet, place the order, and issue new coupons to the buyer."""
    if not user.profile.is_complete:
        raise ProfileIncomplete()
    product = Product.objects.select_for_update().get(pk=product.pk)
    if not product.is_active:
        raise CouponError("This product is not available right now.")
    if product.stock < 1:
        raise CouponError("Sorry, this product is out of stock.")
    if coupon is not None:
        coupon = Coupon.objects.select_for_update().get(pk=coupon.pk)
        if coupon.recipient_id != user.pk or coupon.status != S.SENT:
            raise CouponError("This ticket coupon is not available to you.")
        if not coupon_fits(coupon, product):
            raise CouponError(f"Coupon {coupon.code} works only for {coupon.ticket_count}-ticket products "
                              f"priced {money0(coupon.price)}.")
    order = Order.objects.create(
        user=user, product=product, price_paid=product.ticket_price,
        source=Order.Source.COUPON if coupon else Order.Source.DIRECT, coupon=coupon,
        shipping_address=user.profile.shipping_address(),
    )
    # Raises InsufficientBalance, which rolls back the order and leaves the coupon unused.
    wallet.debit(user, product.ticket_price, WalletTransaction.Type.PURCHASE,
                 note=f"Order #{order.pk}: {product.name}" + (f" (coupon {coupon.code})" if coupon else ""),
                 by=user, reference=order.reference)
    product.stock -= 1
    product.save(update_fields=["stock"])
    if coupon is not None:
        coupon.status = S.REDEEMED
        coupon.redeemed_at = timezone.now()
        coupon.save(update_fields=["status", "redeemed_at"])
    _issue_coupons(order)
    return order


def _lock(coupon):
    return Coupon.objects.select_for_update().select_related("source_order").get(pk=coupon.pk)


def _assign(coupon, recipient):
    if not recipient.is_active:
        raise CouponError(f"{recipient.email} is deactivated and cannot receive tickets.")
    duplicate = (Coupon.objects.filter(source_order_id=coupon.source_order_id, recipient=recipient)
                 .exclude(status=S.CANCELLED).exclude(pk=coupon.pk))
    if duplicate.exists():
        raise CouponError(f"{recipient.profile.full_name or recipient.email} already has a ticket from this purchase.")
    coupon.recipient = recipient
    coupon.status = S.SENT
    coupon.sent_at = timezone.now()
    coupon.save(update_fields=["recipient", "status", "sent_at"])
    return coupon


@transaction.atomic
def send_coupon(coupon, sender, recipient):
    coupon = _lock(coupon)
    if coupon.owner_id != sender.pk:
        raise CouponError("You can only share your own tickets.")
    if coupon.status != S.AVAILABLE:
        raise CouponError(f"Ticket {coupon.code} has already been {coupon.get_status_display().lower()}.")
    return _assign(coupon, recipient)


@transaction.atomic
def revoke_coupon(coupon, by):
    """Take back a sent coupon that hasn't been used yet. Allowed for the owner or an admin."""
    coupon = _lock(coupon)
    if coupon.owner_id != by.pk and not by.is_staff:
        raise CouponError("You can only take back your own tickets.")
    if coupon.status != S.SENT:
        raise CouponError("Only a sent ticket that hasn't been used yet can be taken back.")
    coupon.recipient = None
    coupon.status = S.AVAILABLE
    coupon.sent_at = None
    coupon.save(update_fields=["recipient", "status", "sent_at"])
    return coupon


@transaction.atomic
def assign_coupon(coupon, recipient, by):
    """Admin: give an unused coupon to a (different) person."""
    coupon = _lock(coupon)
    if not by.is_staff:
        raise CouponError("Only admins can reassign tickets.")
    if coupon.status not in (S.AVAILABLE, S.SENT):
        raise CouponError("Only unused tickets can be reassigned.")
    return _assign(coupon, recipient)


@transaction.atomic
def cancel_coupon(coupon, by):
    coupon = _lock(coupon)
    if not by.is_staff:
        raise CouponError("Only admins can cancel tickets.")
    if coupon.status not in (S.AVAILABLE, S.SENT):
        raise CouponError("Only unused tickets can be cancelled.")
    coupon.status = S.CANCELLED
    coupon.save(update_fields=["status"])
    return coupon


def on_order_cancelled(order):
    """Must be called inside the transaction that cancels `order`."""
    Coupon.objects.filter(source_order=order, status__in=[S.AVAILABLE, S.SENT]).update(status=S.CANCELLED)
    if order.coupon_id:
        used = Coupon.objects.select_for_update().select_related("source_order").get(pk=order.coupon_id)
        if used.status == S.REDEEMED:
            if used.source_order.status == Order.Status.CANCELLED:
                used.status = S.CANCELLED
            else:  # give the ticket back so the buyer can use it again
                used.status = S.SENT
                used.redeemed_at = None
            used.save(update_fields=["status", "redeemed_at"])
