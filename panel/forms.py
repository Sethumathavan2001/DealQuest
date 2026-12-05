import secrets

from django import forms
from django.contrib.auth import password_validation

from accounts.models import User
from accounts.phone import PhoneNumber, PhoneNumberField, phone_taken
from core.forms import BootstrapMixin


class WithdrawalDecisionForm(BootstrapMixin, forms.Form):
    action = forms.ChoiceField(choices=[("approve", "Approve"), ("reject", "Reject")])
    admin_note = forms.CharField(max_length=255, required=False)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("action") == "reject" and not cleaned.get("admin_note"):
            self.add_error("admin_note", "Please give a reason when rejecting.")
        return cleaned


PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"


def generate_password(length=10):
    """A random password without look-alike characters (no 0/O, 1/l/I)."""
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(length))


class AdminSetPasswordForm(BootstrapMixin, forms.Form):
    """Admin sets a user's password. Passwords are stored hashed, so this is the only way to know one."""

    new_password = forms.CharField(
        label="New password", required=False, max_length=128, strip=False,
        widget=forms.TextInput(attrs={"autocomplete": "off", "placeholder": "Leave blank to generate one"}),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_new_password(self):
        password = self.cleaned_data["new_password"]
        if not password:
            return generate_password()
        password_validation.validate_password(password, self.user)
        return password


class DeliveryPartnerForm(BootstrapMixin, forms.Form):
    """
    Admin adds or edits a delivery partner (employee) account. Partners log in at /delivery/login/
    with this email or phone number. Only admins can create these accounts; there is no sign-up.
    """

    full_name = forms.CharField(max_length=120)
    email = forms.EmailField(label="Login email", help_text="They can log in with this email or their phone number.")
    phone = PhoneNumberField(help_text="Customers see this number while their order is out for delivery.")
    password = forms.CharField(
        required=False, max_length=128, strip=False, label="Password",
        widget=forms.TextInput(attrs={"autocomplete": "off", "placeholder": "Leave blank to generate one"}),
    )
    is_active = forms.BooleanField(label="Active (can log in and get new deliveries)", required=False, initial=True)

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        if instance is not None:
            kwargs.setdefault("initial", {
                "full_name": instance.profile.full_name, "email": instance.email, "is_active": instance.is_active,
                "phone": PhoneNumber(instance.phone_country, instance.phone),
            })
        super().__init__(*args, **kwargs)
        if instance is not None:
            del self.fields["password"]  # changed with the separate "Set new password" form

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        taken = User.objects.filter(email__iexact=email)
        if self.instance is not None:
            taken = taken.exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        if phone and phone_taken(phone.country, phone.national, exclude_user=self.instance):
            raise forms.ValidationError("Another account already uses this phone number.")
        return phone

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not password:
            return generate_password()
        password_validation.validate_password(password)
        return password

    def save(self):
        """Returns (partner, password); password is None when editing."""
        data = self.cleaned_data
        password = None
        if self.instance is None:
            password = data["password"]
            partner = User.objects.create_user(email=data["email"], password=password, phone=data["phone"].national,
                                               phone_country=data["phone"].country, role=User.Role.DELIVERY,
                                               is_active=data["is_active"])
        else:
            partner = self.instance
            partner.email, partner.is_active = data["email"], data["is_active"]
            partner.phone, partner.phone_country = data["phone"].national, data["phone"].country
            partner.save()
        partner.profile.full_name = data["full_name"]
        partner.profile.save(update_fields=["full_name"])
        return partner, password
