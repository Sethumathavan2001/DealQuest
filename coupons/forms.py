from django import forms
from django.contrib.auth import get_user_model, password_validation

from accounts.phone import PhoneNumberField, find_user, phone_taken
from core.forms import BootstrapMixin

User = get_user_model()


class ShareTicketForm(BootstrapMixin, forms.Form):
    """Who gets one ticket: an existing user, a new user created by the sender, or the sender."""

    MODE_EXISTING, MODE_NEW, MODE_SELF = "existing", "new", "self"
    mode = forms.ChoiceField(
        choices=[(MODE_EXISTING, "Existing user"), (MODE_NEW, "New user"), (MODE_SELF, "Keep for myself")],
        initial=MODE_EXISTING, widget=forms.RadioSelect,
    )
    identifier = forms.CharField(label="Their email or phone", required=False, max_length=254,
                                 widget=forms.TextInput(attrs={"placeholder": "friend@example.com or +91 98xxxxxxxx"}))
    full_name = forms.CharField(label="Full name", required=False, max_length=120)
    email = forms.EmailField(required=False)
    phone = PhoneNumberField(required=False)
    password = forms.CharField(
        label="Password for them", required=False, strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="They log in with their email and this password. Tell it to them yourself; they can change it later.",
    )

    def __init__(self, *args, sender=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.sender = sender
        self.recipient = None  # an existing User, resolved in clean()

    def clean(self):
        cleaned = super().clean()
        mode = cleaned.get("mode")
        if mode == self.MODE_SELF:
            self.recipient = self.sender
        elif mode == self.MODE_EXISTING:
            try:
                self.recipient = find_user(cleaned.get("identifier"))
            except forms.ValidationError as exc:
                if (cleaned.get("identifier") or "").strip() and "No Dealquest account" in exc.messages[0]:
                    exc = forms.ValidationError(exc.messages[0] + " Choose “New user” to create one for them.")
                self.add_error("identifier", exc)
        elif mode == self.MODE_NEW:
            self._clean_new_user(cleaned)
        return cleaned

    def _clean_new_user(self, cleaned):
        name = (cleaned.get("full_name") or "").strip()
        email = (cleaned.get("email") or "").strip().lower()
        phone = cleaned.get("phone")
        password = cleaned.get("password") or ""
        if not name:
            self.add_error("full_name", "Enter their full name.")
        if not email:
            if "email" not in self.errors:
                self.add_error("email", "Enter their email address.")
        elif User.objects.filter(email__iexact=email).exists():
            self.add_error("email", "This email already has an account. Choose “Existing user” instead.")
        if phone is None:
            if "phone" not in self.errors:
                self.add_error("phone", "Enter their phone number.")
        elif phone_taken(phone.country, phone.national):
            self.add_error("phone", "This phone number already has an account. Choose “Existing user” instead.")
        if not password:
            self.add_error("password", "Set a password for their account.")
        else:
            temp_user = User(email=email, phone=phone.national if phone else "")
            try:
                password_validation.validate_password(password, temp_user)
            except forms.ValidationError as exc:
                self.add_error("password", exc)
        cleaned.update(full_name=name, email=email)

    def create_new_user(self):
        """For mode 'new': create the account with the password the sender chose."""
        data = self.cleaned_data
        user = User.objects.create_user(email=data["email"], password=data["password"],
                                        phone=data["phone"].national, phone_country=data["phone"].country)
        user.profile.full_name = data["full_name"]
        user.profile.save(update_fields=["full_name"])
        return user


class AdminAssignForm(BootstrapMixin, forms.Form):
    identifier = forms.CharField(label="Give to (email or phone)", max_length=254,
                                 widget=forms.TextInput(attrs={"placeholder": "email or +91 98xxxxxxxx"}))

    def clean_identifier(self):
        self.recipient = find_user(self.cleaned_data["identifier"])
        return self.cleaned_data["identifier"].strip()
