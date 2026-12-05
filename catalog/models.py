from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils.text import slugify

TICKET_COUNT_CHOICES = [(n, f"{n} tickets") for n in (4, 5, 6, 7, 8)]


def unique_slug(instance, value, max_length=200):
    base = slugify(value)[: max_length - 8] or "item"
    slug, n = base, 2
    model = type(instance)
    while model.objects.filter(slug=slug).exclude(pk=instance.pk).exists():
        slug = f"{base}-{n}"
        n += 1
    return slug


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name, 120)
        super().save(*args, **kwargs)


class Product(models.Model):
    """
    A product is sold through exactly one ticket offer:
    pay `ticket_price` (instead of the original `price`) and receive `ticket_count`
    ticket coupons to share. Ticket holders buy products with the same count and ticket price.
    """

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    description = models.TextField(blank=True)
    specs = models.TextField("specifications", blank=True,
                             help_text='One per line as "Name: Value", e.g. Display: 6.7" AMOLED, 120Hz')
    image = models.ImageField(upload_to="products/", blank=True)
    price = models.DecimalField("original price", max_digits=12, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))],
                                help_text="Original / MRP price, shown crossed out.")
    ticket_price = models.DecimalField(max_digits=12, decimal_places=2,
                                       validators=[MinValueValidator(Decimal("0.01"))],
                                       help_text="What every buyer pays with this ticket offer.")
    ticket_count = models.PositiveSmallIntegerField(choices=TICKET_COUNT_CHOICES, default=4,
                                                    validators=[MinValueValidator(4), MaxValueValidator(8)],
                                                    help_text="How many ticket coupons the buyer receives to share.")
    stock = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    is_featured = models.BooleanField(default=False, help_text="Highlight on the home page.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="products_created")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["ticket_count", "ticket_price"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(ticket_price__lte=models.F("price")),
                                   name="ticket_price_not_above_price"),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name, 220)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("catalog:detail", args=[self.slug])

    @property
    def spec_rows(self):
        """specs text as (name, value) pairs; a line without a colon becomes a row with no name."""
        rows = []
        for line in self.specs.splitlines():
            line = line.strip()
            if not line:
                continue
            name, sep, value = line.partition(":")
            rows.append((name.strip(), value.strip()) if sep else ("", line))
        return rows

    @property
    def in_stock(self):
        return self.stock > 0

    @property
    def saving(self):
        return self.price - self.ticket_price

    @property
    def discount_percent(self):
        if not self.price:
            return 0
        return int(round((self.price - self.ticket_price) * 100 / self.price))
