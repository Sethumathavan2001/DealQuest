import secrets
import string

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse

_ALPHABET = string.ascii_uppercase.replace("O", "").replace("I", "") + "23456789"


def generate_code():
    part = lambda: "".join(secrets.choice(_ALPHABET) for _ in range(4))  # noqa: E731
    return f"DQ-{part()}-{part()}"


class Coupon(models.Model):
    """
    A ticket coupon. Every purchase issues `ticket_count` coupons to the buyer, who shares them
    with other people (or keeps one). A holder uses a coupon to buy any product with the same
    ticket count and ticket price. That purchase issues fresh coupons to the new buyer, and so on.

    The coupon is only an invitation to buy. Nobody is paid anything when a coupon is used.
    """

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Not shared yet"
        SENT = "SENT", "Sent (waiting to be used)"
        REDEEMED = "REDEEMED", "Used"
        CANCELLED = "CANCELLED", "Cancelled"

    code = models.CharField(max_length=16, unique=True, default=generate_code, editable=False)
    source_order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, related_name="coupons",
                                     help_text="The purchase that issued this coupon.")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="coupons_owned",
                              help_text="The buyer who can share this coupon.")
    ticket_count = models.PositiveSmallIntegerField()
    price = models.DecimalField(max_digits=12, decimal_places=2, help_text="Ticket price this coupon is valid for.")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                  related_name="coupons_received")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.AVAILABLE, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    redeemed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["source_order_id", "id"]
        constraints = [
            # Within one purchase, each person receives at most one ticket.
            models.UniqueConstraint(fields=["source_order", "recipient"],
                                    condition=Q(recipient__isnull=False) & ~Q(status="CANCELLED"),
                                    name="one_ticket_per_recipient_per_purchase"),
        ]

    def __str__(self):
        return f"{self.code} ({self.ticket_count} tickets · {self.price})"

    def get_absolute_url(self):
        return reverse("core:home") + f"?coupon={self.code}"

    @property
    def is_shareable(self):
        return self.status == self.Status.AVAILABLE

    @property
    def current_order(self):
        """The order this coupon was used for (if any, and not cancelled)."""
        return self.redemptions.exclude(status="CANCELLED").order_by("-id").first()
