import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse

from wallet.storage import PrivateStorage


def delivery_photo_path(order, filename):
    # Random name in the private folder: photos of people's doors are never publicly served.
    return f"delivery_photos/{order.pk}/{uuid.uuid4().hex}.jpg"


class Order(models.Model):
    class Status(models.TextChoices):
        PLACED = "PLACED", "Placed"
        SHIPPED = "SHIPPED", "Shipped"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    class Source(models.TextChoices):
        DIRECT = "DIRECT", "Direct purchase"
        COUPON = "COUPON", "Ticket coupon"

    # Allowed status changes. Cancelling refunds the price paid to the wallet.
    TRANSITIONS = {
        Status.PLACED: [Status.SHIPPED, Status.CANCELLED],
        Status.SHIPPED: [Status.DELIVERED, Status.CANCELLED],
        Status.DELIVERED: [],
        Status.CANCELLED: [],
    }

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="orders")
    price_paid = models.DecimalField(max_digits=12, decimal_places=2)
    source = models.CharField(max_length=6, choices=Source.choices, default=Source.DIRECT)
    coupon = models.ForeignKey("coupons.Coupon", on_delete=models.PROTECT, null=True, blank=True,
                               related_name="redemptions", help_text="The ticket coupon used for this purchase.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PLACED, db_index=True)
    shipping_address = models.TextField(help_text="Snapshot of the address at the time of ordering.")
    # Delivery. Every paid order goes straight to the admin's Delivery queue; it never waits for its tickets to be used.
    # The admin picks a delivery partner when marking it shipped; the partner uploads a photo when handing it over.
    delivery_partner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                         related_name="deliveries", limit_choices_to={"role": "DELIVERY"})
    shipped_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    delivery_photo = models.FileField("delivery photo", upload_to=delivery_photo_path, storage=PrivateStorage(),
                                      blank=True, help_text="Proof of delivery, taken by the delivery partner.")
    delivery_note = models.CharField(max_length=120, blank=True, help_text="e.g. who received it")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Order #{self.pk} · {self.product} · {self.user}"

    def get_absolute_url(self):
        return reverse("orders:detail", args=[self.pk])

    @property
    def reference(self):
        return f"order:{self.pk}"

    @property
    def address_for_maps(self):
        """The shipping address without the name and phone lines, for a maps search."""
        lines = [line.strip() for line in self.shipping_address.splitlines()[1:]]
        return ", ".join(line for line in lines if line and not line.startswith("Phone:"))

    @property
    def parent_order(self):
        """The order whose tickets this purchase used (one level up the ticket tree)."""
        return self.coupon.source_order if self.coupon_id else None

    def delivery_steps(self):
        """(label, done, when) for the customer's progress bar: Placed → Shipped → Delivered."""
        return [
            ("Placed", True, self.created_at),
            ("Shipped", self.status in (self.Status.SHIPPED, self.Status.DELIVERED), self.shipped_at),
            ("Delivered", self.status == self.Status.DELIVERED, self.delivered_at),
        ]

    def allowed_next_statuses(self):
        return list(self.TRANSITIONS.get(self.status, []))

    def get_allowed_next_choices(self):
        return [(s, self.Status(s).label) for s in self.allowed_next_statuses()]
