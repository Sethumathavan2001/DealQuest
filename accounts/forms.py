from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
)

from core.forms import BootstrapMixin

from .models import Profile, User, pincode_validator
from .phone import PhoneNumber, PhoneNumberField, phone_taken


class RegisterForm(BootstrapMixin, forms.Form):
    full_name = forms.CharField(max_length=120, label="Full name")
    email = forms.EmailField()
    phone = PhoneNumberField(help_text="Choose your country code, then type your mobile number.")
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput, strip=False)
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput, strip=False)
    address = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))
    city = forms.CharField(max_length=80)
    pincode = forms.CharField(label="PIN / postal code", max_length=10, validators=[pincode_validator])

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        if phone_taken(phone.country, phone.national):
            raise forms.ValidationError("This phone number is already registered.")
        return phone

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords do not match.")
        if p1:
            phone = cleaned.get("phone")
            temp_user = User(email=cleaned.get("email", ""), phone=phone.national if phone else "")
            try:
                password_validation.validate_password(p1, temp_user)
            except forms.ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

    def save(self):
        data = self.cleaned_data
        user = User.objects.create_user(email=data["email"], password=data["password1"],
                                        phone=data["phone"].national, phone_country=data["phone"].country)
        profile = user.profile
        profile.full_name = data["full_name"]
        profile.address = data["address"]
        profile.city = data["city"]
        profile.pincode = data["pincode"]
        profile.save()
        return user


class EmailLoginForm(BootstrapMixin, AuthenticationForm):
    username = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autofocus": True}))

    error_messages = {
        "invalid_login": "Incorrect email or password.",
        "inactive": "This account has been deactivated. Please contact support.",
    }

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()


class ProfileForm(BootstrapMixin, forms.ModelForm):
    phone = PhoneNumberField()

    class Meta:
        model = Profile
        fields = ["full_name", "phone", "address", "city", "pincode"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = self.instance.user
        self.fields["phone"].initial = PhoneNumber(user.phone_country, user.phone)
        for name in ("full_name", "address", "city", "pincode"):
            self.fields[name].required = True

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        if phone_taken(phone.country, phone.national, exclude_user=self.instance.user):
            raise forms.ValidationError("This phone number is already registered.")
        return phone

    def save(self, commit=True):
        profile = super().save(commit=commit)
        user = profile.user
        user.phone_country, user.phone = self.cleaned_data["phone"].country, self.cleaned_data["phone"].national
        if commit:
            user.save(update_fields=["phone_country", "country_code", "phone"])
        return profile


class StyledPasswordChangeForm(BootstrapMixin, PasswordChangeForm):
    pass


class StyledPasswordResetForm(BootstrapMixin, PasswordResetForm):
    def get_users(self, email):
        # Django skips users without a usable password; accounts created by a friend who shared
        # a ticket have none yet, and must still be able to set one from "Forgot password".
        return User.objects.filter(email__iexact=email, is_active=True)


class StyledSetPasswordForm(BootstrapMixin, SetPasswordForm):
    pass
