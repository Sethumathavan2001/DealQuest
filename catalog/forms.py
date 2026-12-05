from django import forms

from core.forms import BootstrapMixin

from .models import Category, Product


class CategoryForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "slug"]
        help_texts = {"slug": "Leave blank to generate from the name."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False


SPECS_PLACEHOLDER = "\n".join(["Display: 6.7 inch AMOLED, 120Hz", "Battery: 5000 mAh", "Warranty: 1 year"])


class ProductForm(BootstrapMixin, forms.ModelForm):
    """Admin form: product details plus its single ticket offer (count, ticket price, original price)."""

    class Meta:
        model = Product
        fields = ["name", "category", "description", "specs", "image", "price", "ticket_price", "ticket_count", "stock",
                  "is_active", "is_featured"]
        labels = {"price": "Original price", "ticket_price": "Ticket price (buyer pays)",
                  "ticket_count": "Ticket count"}
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            "specs": forms.Textarea(attrs={"rows": 8, "placeholder": SPECS_PLACEHOLDER}),
            "price": forms.NumberInput(attrs={"step": "0.01", "placeholder": "e.g. 100000"}),
            "ticket_price": forms.NumberInput(attrs={"step": "0.01", "placeholder": "e.g. 30000"}),
        }

    DETAIL_FIELDS = ["name", "category", "description", "specs", "image", "stock", "is_active", "is_featured"]
    TICKET_FIELDS = ["price", "ticket_price", "ticket_count"]

    @property
    def detail_fields(self):
        return [self[n] for n in self.DETAIL_FIELDS]

    @property
    def ticket_fields(self):
        return [self[n] for n in self.TICKET_FIELDS]

    def clean(self):
        cleaned = super().clean()
        price, ticket_price = cleaned.get("price"), cleaned.get("ticket_price")
        if price is not None and ticket_price is not None and ticket_price > price:
            self.add_error("ticket_price", "The ticket price cannot be higher than the original price.")
        return cleaned
