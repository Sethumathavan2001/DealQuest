import os
from io import BytesIO

from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from accounts.phone import find_user
from core.forms import BootstrapMixin

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
PHOTO_MAX_SIDE = 1600


class DeliveryLoginForm(BootstrapMixin, AuthenticationForm):
    """Delivery partners log in with their email or phone number (their "user ID") and password."""

    username = forms.CharField(label="Email or phone number", max_length=254,
                               widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username",
                                                             "placeholder": "you@example.com or 98765 43210"}))

    error_messages = {
        "invalid_login": "Incorrect email/phone or password.",
        "inactive": "This account has been deactivated. Please contact the admin.",
        "not_partner": "This login is only for delivery partners. Customers, please use the main login.",
    }

    def clean_username(self):
        identifier = self.cleaned_data["username"].strip()
        if "@" in identifier:
            return identifier.lower()
        try:
            return find_user(identifier).email
        except ValidationError:
            return identifier  # authenticate() then fails with the generic "incorrect" message

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_delivery_partner:
            raise ValidationError(self.error_messages["not_partner"], code="not_partner")


def process_delivery_photo(upload):
    """
    Check it's a real photo, then store it as a JPEG of at most 1600px: phone photos stay small, the
    orientation is fixed, and the EXIF data (including GPS location) is dropped.
    """
    ext = os.path.splitext(upload.name)[1].lower()
    if ext not in PHOTO_EXTENSIONS:
        raise ValidationError("Upload a JPG, PNG or WEBP photo.")
    limit = settings.DELIVERY_PHOTO_MAX_MB
    if upload.size > limit * 1024 * 1024:
        raise ValidationError(f"The photo is too large (max {limit} MB).")
    try:
        upload.seek(0)
        with Image.open(upload) as probe:
            probe.verify()
        upload.seek(0)
        with Image.open(upload) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((PHOTO_MAX_SIDE, PHOTO_MAX_SIDE))
            out = BytesIO()
            img.save(out, "JPEG", quality=85, optimize=True)
    except Exception:
        raise ValidationError("That file doesn't look like a photo.") from None
    return ContentFile(out.getvalue(), name="delivery.jpg")


class DeliveryPhotoForm(BootstrapMixin, forms.Form):
    photo = forms.FileField(
        label="Delivery photo",
        help_text="Take a photo of the parcel handed over (at the door or with the customer).",
        widget=forms.ClearableFileInput(attrs={"accept": "image/*", "capture": "environment"}),
    )
    note = forms.CharField(label="Note (optional)", max_length=120, required=False,
                           widget=forms.TextInput(attrs={"placeholder": "e.g. Received by the customer's father"}))

    def clean_photo(self):
        return process_delivery_photo(self.cleaned_data["photo"])
