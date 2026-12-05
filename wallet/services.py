"""
The wallet service is the ONLY place that changes wallet balances.

Every change locks the wallet row (select_for_update) inside transaction.atomic and
writes a WalletTransaction recording the signed amount and the resulting balance.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from .models import PaymentMethod, TopUpRequest, Wallet, WalletTransaction, WithdrawalRequest

TWOPLACES = Decimal("0.01")
T = WalletTransaction.Type
CREDIT_TYPES = {T.ADMIN_CREDIT, T.REFUND, T.TOPUP}
DEBIT_TYPES = {T.ADMIN_DEBIT, T.PURCHASE, T.WITHDRAWAL}


class WalletError(Exception):
    """Base class for wallet errors; str(exc) is safe to show to users."""


class InvalidAmount(WalletError, ValueError):
    pass


class InsufficientBalance(WalletError):
    def __init__(self, message="Insufficient balance, ask admin to add funds."):
        super().__init__(message)


def to_amount(value):
    """Convert to a positive Decimal with exactly 2 decimal places."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise InvalidAmount("Enter a valid amount.")
    if not amount.is_finite():
        raise InvalidAmount("Enter a valid amount.")
    amount = amount.quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    if amount <= 0:
        raise InvalidAmount("Amount must be greater than zero.")
    return amount


def _locked_wallet(user):
    Wallet.objects.get_or_create(user=user)
    return Wallet.objects.select_for_update().get(user=user)


def _apply(wallet, signed_amount, tx_type, note, by, reference):
    new_balance = wallet.balance + signed_amount
    if new_balance < 0:
        raise InsufficientBalance()
    wallet.balance = new_balance
    wallet.save(update_fields=["balance", "updated_at"])
    return WalletTransaction.objects.create(
        wallet=wallet,
        amount=signed_amount,
        type=tx_type,
        balance_after=new_balance,
        reference=reference or "",
        note=(note or "")[:255],
        created_by=by,
    )


@transaction.atomic
def credit(user, amount, type=T.ADMIN_CREDIT, note="", by=None, reference=""):
    if type not in CREDIT_TYPES:
        raise WalletError(f"{type} is not a credit transaction type.")
    amount = to_amount(amount)
    wallet = _locked_wallet(user)
    return _apply(wallet, amount, type, note, by, reference)


@transaction.atomic
def debit(user, amount, type=T.ADMIN_DEBIT, note="", by=None, reference=""):
    """Debit the wallet. Raises InsufficientBalance if the balance is too low."""
    if type not in DEBIT_TYPES:
        raise WalletError(f"{type} is not a debit transaction type.")
    amount = to_amount(amount)
    wallet = _locked_wallet(user)
    if wallet.balance < amount:
        raise InsufficientBalance()
    return _apply(wallet, -amount, type, note, by, reference)


@transaction.atomic
def refund(user, amount, reference, note="", by=None):
    """
    Credit a REFUND for `reference`. Idempotent: if this wallet already has a refund
    for the same reference, nothing changes and the existing transaction is returned.
    """
    if not reference:
        raise WalletError("A refund needs a reference.")
    amount = to_amount(amount)
    wallet = _locked_wallet(user)
    existing = wallet.transactions.filter(type=T.REFUND, reference=reference).first()
    if existing:
        return existing
    return _apply(wallet, amount, T.REFUND, note, by, reference)


def get_balance(user):
    wallet, _ = Wallet.objects.get_or_create(user=user)
    return wallet.balance


# --- Withdrawals -----------------------------------------------------------

@transaction.atomic
def request_withdrawal(user, amount, payout_details):
    """Create a request and hold the money immediately (WITHDRAWAL debit)."""
    amount = to_amount(amount)
    if not (payout_details or "").strip():
        raise WalletError("Bank or UPI details are required.")
    wallet = _locked_wallet(user)
    if wallet.balance < amount:
        raise InsufficientBalance("Insufficient balance for this withdrawal.")
    req = WithdrawalRequest.objects.create(user=user, amount=amount, payout_details=payout_details.strip())
    debit(user, amount, T.WITHDRAWAL, note=f"Withdrawal #{req.pk} (held)", by=user, reference=req.reference)
    return req


def _lock_pending(withdrawal):
    req = WithdrawalRequest.objects.select_for_update().get(pk=withdrawal.pk)
    if req.status != WithdrawalRequest.Status.PENDING:
        raise WalletError(f"Withdrawal #{req.pk} has already been {req.get_status_display().lower()}.")
    return req


@transaction.atomic
def approve_withdrawal(withdrawal, by, note=""):
    """The held money has been paid out offline; just mark it approved."""
    req = _lock_pending(withdrawal)
    req.status = WithdrawalRequest.Status.APPROVED
    req.admin_note = (note or "")[:255]
    req.processed_at = timezone.now()
    req.processed_by = by
    req.save()
    return req


@transaction.atomic
def reject_withdrawal(withdrawal, by, note=""):
    """Reject and return the held money with a REFUND transaction."""
    req = _lock_pending(withdrawal)
    req.status = WithdrawalRequest.Status.REJECTED
    req.admin_note = (note or "")[:255]
    req.processed_at = timezone.now()
    req.processed_by = by
    req.save()
    refund(req.user, req.amount, reference=req.reference,
           note=f"Withdrawal #{req.pk} rejected" + (f": {note}" if note else ""), by=by)
    return req


# --- Adding money (customer pays the admin outside the site, then uploads proof) -------------

TS = TopUpRequest.Status
TOPUP_MAX = Decimal("1000000.00")
MAX_OPEN_TOPUPS = 3


def create_topup(user, amount):
    amount = to_amount(amount)
    if amount > TOPUP_MAX:
        raise WalletError("You can add at most ₹10,00,000 in one request.")
    if not PaymentMethod.objects.filter(is_active=True).exists():
        raise WalletError("Adding money isn't available yet: the admin hasn't added payment details.")
    if TopUpRequest.objects.filter(user=user, status__in=TopUpRequest.OPEN).count() >= MAX_OPEN_TOPUPS:
        raise WalletError("You already have several open requests. Finish or cancel one first.")
    return TopUpRequest.objects.create(user=user, amount=amount)


def _lock_topup(topup, allowed, action):
    req = TopUpRequest.objects.select_for_update().get(pk=topup.pk)
    if req.status not in allowed:
        raise WalletError(f"Request #{req.pk} is {req.get_status_display().lower()} and can't be {action}.")
    return req


@transaction.atomic
def submit_topup_proof(topup, user, proof, transaction_ref="", paid_via=None):
    """Attach (or replace) the payment screenshot / PDF; the request goes to the admin for review."""
    req = _lock_topup(topup, TopUpRequest.OPEN, "updated")
    if req.user_id != user.pk:
        raise WalletError("This request belongs to someone else.")
    old = req.proof.name if req.proof else None
    req.proof = proof
    req.transaction_ref = (transaction_ref or "").strip()[:64]
    req.paid_via = paid_via
    req.status = TS.IN_REVIEW
    req.submitted_at = timezone.now()
    req.save()
    if old and old != req.proof.name:
        transaction.on_commit(lambda: req.proof.storage.delete(old))
    return req


@transaction.atomic
def cancel_topup(topup, user):
    req = _lock_topup(topup, TopUpRequest.OPEN, "cancelled")
    if req.user_id != user.pk:
        raise WalletError("This request belongs to someone else.")
    req.status = TS.CANCELLED
    req.save(update_fields=["status"])
    return req


@transaction.atomic
def approve_topup(topup, by, note=""):
    """The admin found the payment: add the amount to the customer's wallet (once)."""
    req = _lock_topup(topup, TopUpRequest.OPEN, "approved")
    req.status = TS.APPROVED
    req.admin_note = (note or "")[:255]
    req.processed_at = timezone.now()
    req.processed_by = by
    req.save()
    paid = f" via {req.paid_via.label}" if req.paid_via else ""
    ref = f", ref {req.transaction_ref}" if req.transaction_ref else ""
    credit(req.user, req.amount, T.TOPUP, note=f"Money added (request #{req.pk}{paid}{ref})", by=by,
           reference=req.reference)
    return req


@transaction.atomic
def reject_topup(topup, by, note):
    if not (note or "").strip():
        raise WalletError("Please give a reason when rejecting, so the customer knows what to fix.")
    req = _lock_topup(topup, TopUpRequest.OPEN, "rejected")
    req.status = TS.REJECTED
    req.admin_note = note.strip()[:255]
    req.processed_at = timezone.now()
    req.processed_by = by
    req.save()
    return req
