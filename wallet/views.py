import mimetypes
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from . import services
from .forms import PROOF_TYPES, ProofForm, TopUpForm, TransactionFilterForm, WithdrawalForm
from .models import PaymentMethod, TopUpRequest, Wallet


def _wallet_context(request, withdraw_form=None, topup_form=None):
    wallet, _ = Wallet.objects.get_or_create(user=request.user)
    filter_form = TransactionFilterForm(request.GET or None)
    txs = wallet.transactions.select_related("created_by")
    if filter_form.is_valid() and filter_form.cleaned_data["type"]:
        txs = txs.filter(type=filter_form.cleaned_data["type"])
    page = Paginator(txs, 15).get_page(request.GET.get("page"))
    return {
        "wallet": wallet,
        "page_obj": page,
        "filter_form": filter_form,
        "topup_form": topup_form or TopUpForm(),
        "topups": request.user.topups.select_related("paid_via")[:10],
        "can_add_money": PaymentMethod.objects.filter(is_active=True).exists(),
        "withdraw_form": withdraw_form or WithdrawalForm(balance=wallet.balance),
        "withdrawals": request.user.withdrawals.all()[:20],
    }


@login_required
def wallet_home(request):
    return render(request, "wallet/wallet.html", _wallet_context(request))


@login_required
@require_POST
def add_money(request):
    form = TopUpForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please enter a valid amount to add.")
        return render(request, "wallet/wallet.html", _wallet_context(request, topup_form=form))
    try:
        req = services.create_topup(request.user, form.cleaned_data["amount"])
    except services.WalletError as exc:
        messages.error(request, str(exc))
        return redirect("wallet:home")
    return redirect("wallet:topup", pk=req.pk)


@login_required
def topup_detail(request, pk):
    """Step 2: pay the admin with GPay / UPI / bank, then upload the screenshot or PDF here."""
    req = get_object_or_404(TopUpRequest.objects.select_related("paid_via", "processed_by"), pk=pk,
                            user=request.user)
    form = ProofForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if form.is_valid():
            try:
                services.submit_topup_proof(req, request.user, form.cleaned_data["proof"],
                                            form.cleaned_data["transaction_ref"], form.cleaned_data["paid_via"])
            except services.WalletError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, f"Thanks! Your payment proof for request #{req.pk} was sent. "
                                          "The money is added to your wallet once the admin confirms it.")
            return redirect("wallet:topup", pk=req.pk)
        messages.error(request, "Please fix the highlighted fields.")
    return render(request, "wallet/topup.html", {
        "req": req, "form": form, "methods": PaymentMethod.objects.filter(is_active=True),
    })


@login_required
@require_POST
def topup_cancel(request, pk):
    req = get_object_or_404(TopUpRequest, pk=pk, user=request.user)
    try:
        services.cancel_topup(req, request.user)
    except services.WalletError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Request #{req.pk} cancelled.")
    return redirect("wallet:home")


@login_required
@xframe_options_sameorigin
def topup_proof(request, pk):
    """Send the uploaded proof, only to its owner or an admin (proofs are never publicly served)."""
    req = get_object_or_404(TopUpRequest, pk=pk)
    if req.user_id != request.user.pk and not request.user.is_staff:
        raise PermissionDenied
    if not req.proof:
        raise Http404
    ext = os.path.splitext(req.proof.name)[1].lower()
    content_type = PROOF_TYPES.get(ext) or mimetypes.guess_type(req.proof.name)[0] or "application/octet-stream"
    try:
        handle = req.proof.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    response = FileResponse(handle, content_type=content_type, filename=f"payment-proof-{req.pk}{ext}")
    response["Content-Disposition"] = response["Content-Disposition"].replace("attachment", "inline")
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_POST
def withdraw(request):
    form = WithdrawalForm(request.POST, balance=services.get_balance(request.user))
    if form.is_valid():
        try:
            req = services.request_withdrawal(request.user, form.cleaned_data["amount"], form.payout_details)
        except services.WalletError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Withdrawal request #{req.pk} submitted. The amount is on hold; the admin "
                                      "sends it to your account and then approves the request.")
            return redirect("wallet:home")
    else:
        messages.error(request, "Please correct the errors in the withdrawal form.")
    return render(request, "wallet/wallet.html", _wallet_context(request, withdraw_form=form))
