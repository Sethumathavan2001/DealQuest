"""
Phone numbers are stored as a country (ISO code, e.g. "IN"), its calling code ("+91") and the national
number ("9876543210"). The same national number may exist in two countries, so uniqueness is per
calling code + number.
"""
import re

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from .country_data import COUNTRIES

DEFAULT_COUNTRY = "IN"
BY_ISO = {iso: (name, code, lo, hi) for iso, name, code, lo, hi in COUNTRIES}
# India first (most users), then every other country alphabetically.
COUNTRY_CHOICES = [(iso, f"{name} ({code})") for iso, name, code, _, _ in
                   sorted(COUNTRIES, key=lambda c: (c[0] != DEFAULT_COUNTRY, c[1]))]
_CALLING_CODES = {code.lstrip("+") for _, _, code, _, _ in COUNTRIES}


def calling_code(iso):
    return BY_ISO[iso][1]


def normalize_national(iso, raw):
    """Digits of the national number for country `iso`; raises ValidationError if it isn't valid there."""
    if iso not in BY_ISO:
        raise ValidationError("Choose a country code.")
    name, code, lo, hi = BY_ISO[iso]
    text = re.sub(r"[\s\-().]", "", raw or "")
    if text.startswith("+"):  # they typed the country code into the number box as well
        if not text[1:].startswith(code[1:]):
            raise ValidationError(f"This number doesn't start with {code}. Choose its country in the list.")
        text = text[len(code):]
    elif text.startswith("00" + code[1:]):
        text = text[2 + len(code) - 1:]
    if not text.isdigit():
        raise ValidationError("Use digits only.")
    if text.startswith("0") and lo <= len(text) - 1 <= hi:  # national trunk prefix, e.g. 07911 123456 in the UK
        text = text[1:]
    if not lo <= len(text) <= hi:
        digits = f"{lo}" if lo == hi else f"{lo}–{hi}"
        raise ValidationError(f"Mobile numbers in {name} have {digits} digits after {code}.")
    return text


def phone_taken(iso, national, exclude_user=None):
    qs = get_user_model().objects.filter(country_code=calling_code(iso), phone=national)
    if exclude_user is not None:
        qs = qs.exclude(pk=exclude_user.pk)
    return qs.exists()


def find_user(identifier):
    """
    The user with this email or phone number. A phone number may include its country code
    ("+91 98765 43210"); without one it must match exactly one account.
    Raises ValidationError with a message for the person typing it.
    """
    User = get_user_model()
    ident = (identifier or "").strip()
    if not ident:
        raise ValidationError("Enter an email address or phone number.")
    if "@" in ident:
        user = User.objects.filter(email__iexact=ident).first()
        if user is None:
            raise ValidationError("No Dealquest account uses that email.")
        return user
    digits = re.sub(r"[\s\-().]", "", ident)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if digits.startswith("+"):
        digits = digits[1:]
        for n in (1, 2, 3):
            code, rest = digits[:n], digits[n:]
            if code in _CALLING_CODES and rest:
                user = User.objects.filter(country_code=f"+{code}", phone__in=[rest, rest.lstrip("0")]).first()
                if user:
                    return user
        raise ValidationError("No Dealquest account uses that phone number.")
    if not digits.isdigit():
        raise ValidationError("Enter a valid email address or phone number.")
    matches = list(User.objects.filter(phone__in={digits, digits.lstrip("0")})[:2])
    if not matches:
        raise ValidationError("No Dealquest account uses that phone number.")
    if len(matches) > 1:
        raise ValidationError("More than one account uses this number. Add the country code, e.g. +91 98765 43210.")
    return matches[0]


class PhoneWidget(forms.MultiWidget):
    """Country-code dropdown and number box side by side (Bootstrap input group)."""

    template_name = "accounts/widgets/phone.html"

    def __init__(self, attrs=None):
        super().__init__([forms.Select(choices=COUNTRY_CHOICES),
                          forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel-national",
                                                 "placeholder": "Mobile number"})], attrs)

    def decompress(self, value):
        if isinstance(value, PhoneNumber):
            return [value.country, value.national]
        if isinstance(value, (list, tuple)):
            return list(value)
        return [DEFAULT_COUNTRY, value or ""]

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        invalid = "is-invalid" in (attrs or {}).get("class", "") or "is-invalid" in self.attrs.get("class", "")
        for sub, css in zip(context["widget"]["subwidgets"], ("form-select phone-country", "form-control")):
            sub["attrs"]["class"] = css + (" is-invalid" if invalid else "")
        return context


class PhoneNumber:
    __slots__ = ("country", "national")

    def __init__(self, country, national):
        self.country, self.national = country, national

    @property
    def calling_code(self):
        return calling_code(self.country)

    def __str__(self):
        return f"{self.calling_code} {self.national}"

    def __eq__(self, other):
        return isinstance(other, PhoneNumber) and (self.country, self.national) == (other.country, other.national)


class PhoneNumberField(forms.MultiValueField):
    """Cleans to a PhoneNumber (or None when left blank and not required)."""

    widget = PhoneWidget

    def __init__(self, **kwargs):
        kwargs.setdefault("label", "Phone")
        super().__init__(fields=(forms.ChoiceField(choices=COUNTRY_CHOICES), forms.CharField(required=False)),
                         require_all_fields=False, **kwargs)
        self.fields[0].required = True

    def clean(self, value):
        country, number = (list(value) + ["", ""])[:2] if isinstance(value, (list, tuple)) else (DEFAULT_COUNTRY, "")
        if not (number or "").strip():
            if self.required:
                raise ValidationError("Enter a phone number.", code="required")
            return None
        return super().clean([country or DEFAULT_COUNTRY, number])

    def compress(self, data_list):
        country, number = data_list
        return PhoneNumber(country, normalize_national(country, number))
