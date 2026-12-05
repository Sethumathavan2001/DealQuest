from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

# The national number only (digits after the country code); forms check the length for each country.
phone_validator = RegexValidator(regex=r"^\d{4,15}$", message="Enter the phone number using digits only.")
pincode_validator = RegexValidator(regex=r"^[A-Za-z0-9][A-Za-z0-9 -]{1,8}[A-Za-z0-9]$",
                                   message="Enter a valid PIN / postal code.")


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.ADMIN)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("Superuser must have is_staff=True and is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        ADMIN = "ADMIN", "Admin"
        # Employees who deliver orders. Only admins create these accounts (Panel → Delivery partners);
        # they log in at /delivery/login/ and only ever see the delivery pages.
        DELIVERY = "DELIVERY", "Delivery partner"

    email = models.EmailField("email address", unique=True)
    phone_country = models.CharField("phone country", max_length=2, default="IN",
                                     help_text="ISO country code, e.g. IN")
    country_code = models.CharField("country calling code", max_length=5, default="+91",
                                    help_text="International calling code, e.g. +91")
    phone = models.CharField("phone number", max_length=15, validators=[phone_validator],
                             help_text="National number without the country code")
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.CUSTOMER)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["phone"]

    class Meta:
        ordering = ["-date_joined"]
        constraints = [
            models.UniqueConstraint(fields=["country_code", "phone"], name="unique_phone_per_country_code"),
        ]

    def __str__(self):
        return self.email

    @property
    def full_phone(self):
        return f"{self.country_code} {self.phone}"

    @property
    def tel_link(self):
        return f"tel:{self.country_code}{self.phone}"

    @property
    def is_delivery_partner(self):
        return self.role == self.Role.DELIVERY

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.lower()
        from .phone import BY_ISO  # keep the calling code in step with the country
        if self.phone_country in BY_ISO:
            self.country_code = BY_ISO[self.phone_country][1]
        # Admin role always means staff access to /panel/.
        if self.role == self.Role.ADMIN:
            self.is_staff = True
        super().save(*args, **kwargs)

    @property
    def display_name(self):
        profile = getattr(self, "profile", None)
        return (profile.full_name if profile and profile.full_name else self.email)

    def get_full_name(self):
        return self.display_name

    def get_short_name(self):
        return self.display_name.split(" ")[0]


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    full_name = models.CharField(max_length=120, blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=80, blank=True)
    pincode = models.CharField("PIN / postal code", max_length=10, blank=True, validators=[pincode_validator])

    def __str__(self):
        return self.full_name or self.user.email

    @property
    def phone(self):
        """The phone number lives on User (unique per country code); exposed here for convenience."""
        return self.user.full_phone

    @property
    def is_complete(self):
        return bool(self.full_name and self.address and self.city and self.pincode)

    def shipping_address(self):
        lines = [self.full_name or self.user.email, self.address, f"{self.city} - {self.pincode}".strip(" -"),
                 f"Phone: {self.user.full_phone}"]
        return "\n".join(line for line in lines if line)
