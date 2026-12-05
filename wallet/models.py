import os
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from .storage import PrivateStorage


class Wallet(models.Model):
    """One wallet per user. The balance is only ever changed by wallet.services."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallet")
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(balance__gte=0), name="wallet_balance_non_negative"),
        ]

    def __str__(self):
        return f"Wallet of {self.user} ({self.balance})"


class WalletTransaction(models.Model):
    """Ledger entry. `amount` is signed: credits are positive, debits negative."""

    class Type(models.TextChoices):
        ADMIN_CREDIT = "ADMIN_CREDIT", "Admin credit"
        ADMIN_DEBIT = "ADMIN_DEBIT", "Admin debit"
        PURCHASE = "PURCHASE", "Purchase"
        REFUND = "REFUND", "Refund"
        WITHDRAWAL = "WITHDRAWAL", "Withdrawal"
        TOPUP = "TOPUP", "Money added"

    wallet = models.ForeignKey(Wallet, on_delete=models.CASCADE, related_name="transactions")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    type = models.CharField(max_length=20, choices=Type.choices)
    balance_after = models.DecimalField(max_digits=12, decimal_places=2)
    reference = models.CharField(max_length=64, blank=True, db_index=True,
                                 help_text="e.g. order:12, member:5, withdrawal:3")
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="wallet_transactions_created")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # Database-level guarantee that a reference is refunded at most once per wallet.
            models.UniqueConstraint(
                fields=["wallet", "reference"],
                condition=Q(type="REFUND") & ~Q(reference=""),
                name="unique_refund_per_reference",
            ),
        ]

    def __str__(self):
        return f"{self.get_type_display()} {self.amount} ({self.wallet.user})"

    @property
    def is_credit(self):
        return self.amount > 0


class WithdrawalRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="withdrawals")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payout_details = models.TextField(help_text="Bank account / IFSC or UPI ID")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    admin_note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="withdrawals_processed")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Withdrawal #{self.pk} {self.amount} ({self.status})"

    @property
    def reference(self):
        return f"withdrawal:{self.pk}"


class PaymentMethod(models.Model):
    """Where customers send money when they add funds (the admin's GPay / UPI / bank account)."""

    class Kind(models.TextChoices):
        UPI = "UPI", "UPI / Google Pay / PhonePe"
        BANK = "BANK", "Bank transfer"

    kind = models.CharField(max_length=5, choices=Kind.choices, default=Kind.UPI)
    label = models.CharField(max_length=80, help_text="Shown to customers, e.g. Google Pay")
    details = models.TextField(help_text='One per line as "Name: Value", e.g. GPay number: 98765 43210')
    qr_code = models.ImageField(upload_to="payment_qr/", blank=True, help_text="Optional UPI QR code")
    instructions = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.label

    @property
    def detail_rows(self):
        rows = []
        for line in self.details.splitlines():
            name, sep, value = line.strip().partition(":")
            if line.strip():
                rows.append((name.strip(), value.strip()) if sep else ("", line.strip()))
        return rows


def proof_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f"topups/{instance.user_id}/{uuid.uuid4().hex}{ext}"


class TopUpRequest(models.Model):
    """A customer paid the admin outside the site and asks for the money to be added to their wallet."""

    class Status(models.TextChoices):
        AWAITING_PROOF = "AWAITING_PROOF", "Waiting for payment proof"
        IN_REVIEW = "IN_REVIEW", "Proof sent, under review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"

    OPEN = (Status.AWAITING_PROOF, Status.IN_REVIEW)

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="topups")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.AWAITING_PROOF, db_index=True)
    paid_via = models.ForeignKey(PaymentMethod, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="topups")
    proof = models.FileField(upload_to=proof_upload_path, storage=PrivateStorage(), blank=True)
    transaction_ref = models.CharField("transaction ID / UTR", max_length=64, blank=True)
    admin_note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="topups_processed")

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Top-up #{self.pk} {self.amount} ({self.status})"

    @property
    def reference(self):
        return f"topup:{self.pk}"

    @property
    def payment_note(self):
        """What the customer should write in the payment note so the admin can match it."""
        return f"DQ-TOPUP-{self.pk}"

    @property
    def is_open(self):
        return self.status in self.OPEN

    @property
    def proof_is_pdf(self):
        return self.proof.name.lower().endswith(".pdf")
