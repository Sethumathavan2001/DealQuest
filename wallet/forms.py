import os
import re
from decimal import Decimal

from django import forms
from django.conf import settings
from PIL import Image

from core.forms import BootstrapMixin

from .models import PaymentMethod, WalletTransaction

DETAILS_PLACEHOLDER = "\n".join(["GPay number: 98765 43210", "UPI ID: yourname@okaxis", "Name: Your Name"])


class WithdrawalForm(BootstrapMixin, forms.Form):
    """Amount to take out of the wallet, and where the admin should send it."""

    UPI, BANK = "UPI", "BANK"
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("1.00"))
    method = forms.ChoiceField(label="Send the money to", initial=UPI, widget=forms.RadioSelect,
                               choices=[(UPI, "Google Pay / UPI"), (BANK, "Bank account")])
    upi = forms.CharField(label="GPay number or UPI ID", required=False, max_length=100,
                          widget=forms.TextInput(attrs={"placeholder": "98765 43210 or name@okaxis"}))
    account_name = forms.CharField(label="Account holder name", required=False, max_length=120)
    account_number = forms.CharField(label="Account number", required=False, max_length=20,
                                     widget=forms.TextInput(attrs={"inputmode": "numeric"}))
    ifsc = forms.CharField(label="IFSC code", required=False, max_length=11,
                           widget=forms.TextInput(attrs={"placeholder": "e.g. SBIN0001234", "style": "text-transform:uppercase"}))
    bank_name = forms.CharField(label="Bank name", required=False, max_length=80)

    def __init__(self, *args, balance=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.balance = balance
        self.payout_details = ""

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if self.balance is not None and amount > self.balance:
            raise forms.ValidationError("You cannot withdraw more than your wallet balance.")
        return amount

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("method") == self.BANK:
            name = cleaned.get("account_name", "").strip()
            number = re.sub(r"\s", "", cleaned.get("account_number", ""))
            ifsc = cleaned.get("ifsc", "").strip().upper()
            if not name:
                self.add_error("account_name", "Enter the account holder's name.")
            if not re.fullmatch(r"\d{9,18}", number):
                self.add_error("account_number", "Account numbers have 9 to 18 digits.")
            if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc):
                self.add_error("ifsc", "Enter the 11-character IFSC code, e.g. SBIN0001234.")
            bank = cleaned.get("bank_name", "").strip()
            self.payout_details = "\n".join(line for line in [
                "Bank transfer", f"Name: {name}", f"A/C: {number}", f"IFSC: {ifsc}",
                f"Bank: {bank}" if bank else ""] if line)
        elif cleaned.get("method") == self.UPI:
            upi = cleaned.get("upi", "").strip()
            digits = re.sub(r"[\s-]", "", upi).removeprefix("+91")
            if re.fullmatch(r"[6-9]\d{9}", digits):
                self.payout_details = f"Google Pay / UPI number: {digits}"
            elif re.fullmatch(r"[\w.\-]{2,256}@[A-Za-z][A-Za-z0-9]{1,63}", upi):
                self.payout_details = f"UPI ID: {upi}"
            else:
                self.add_error("upi", "Enter a 10-digit GPay number or a UPI ID like name@okaxis.")
        return cleaned


class TopUpForm(BootstrapMixin, forms.Form):
    amount = forms.DecimalField(label="Amount to add", max_digits=12, decimal_places=2,
                                min_value=Decimal("1.00"), max_value=Decimal("1000000.00"),
                                widget=forms.NumberInput(attrs={"placeholder": "e.g. 30000", "step": "1"}))


PROOF_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp"}


def validate_proof(upload):
    """A real PDF or image, at most PAYMENT_PROOF_MAX_MB."""
    ext = os.path.splitext(upload.name)[1].lower()
    if ext not in PROOF_TYPES:
        raise forms.ValidationError("Upload a PDF, JPG, PNG or WEBP file.")
    limit = settings.PAYMENT_PROOF_MAX_MB
    if upload.size > limit * 1024 * 1024:
        raise forms.ValidationError(f"The file is too large (max {limit} MB).")
    upload.seek(0)
    if ext == ".pdf":
        ok = upload.read(5) == b"%PDF-"
    else:
        try:
            with Image.open(upload) as img:
                img.verify()
                ok = (img.format or "").upper() in {"PNG", "JPEG", "WEBP", "MPO"}
        except Exception:
            ok = False
    upload.seek(0)
    if not ok:
        raise forms.ValidationError("That file doesn't look like a real screenshot or PDF.")


class ProofForm(BootstrapMixin, forms.Form):
    paid_via = forms.ModelChoiceField(label="I paid to", queryset=PaymentMethod.objects.none(),
                                      empty_label="Choose where you sent the money")
    transaction_ref = forms.CharField(label="Transaction ID / UTR", max_length=64, required=False,
                                      help_text="Optional, but it helps the admin find your payment quickly.")
    proof = forms.FileField(label="Payment screenshot or PDF", validators=[validate_proof],
                            widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.png,.jpg,.jpeg,.webp"}),
                            help_text="PDF, JPG, PNG or WEBP, up to 5 MB.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["paid_via"].queryset = PaymentMethod.objects.filter(is_active=True)


class PaymentMethodForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = PaymentMethod
        fields = ["label", "kind", "details", "qr_code", "instructions", "is_active", "sort_order"]
        widgets = {"details": forms.Textarea(attrs={"rows": 5, "placeholder": DETAILS_PLACEHOLDER})}
        labels = {"qr_code": "QR code", "is_active": "Show to customers", "sort_order": "Position"}
        help_texts = {"sort_order": "Lower numbers are listed first."}


class AdminWalletAdjustForm(BootstrapMixin, forms.Form):
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    note = forms.CharField(max_length=255, required=True,
                           widget=forms.TextInput(attrs={"placeholder": "Reason (shown to the user)"}))


class TransactionFilterForm(BootstrapMixin, forms.Form):
    type = forms.ChoiceField(choices=[("", "All types")] + list(WalletTransaction.Type.choices), required=False)
