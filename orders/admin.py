from django.contrib import admin

from .models import Order


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "product", "price_paid", "source", "coupon", "status", "delivery_partner",
                    "created_at"]
    list_filter = ["status", "source"]
    search_fields = ["user__email", "product__name", "coupon__code", "delivery_partner__email"]
    # Status changes go through the Dealquest panel, which picks a delivery partner when shipping and
    # refunds when cancelling. Editing the status here would skip both.
    readonly_fields = ["user", "product", "price_paid", "source", "coupon", "status", "delivery_partner",
                       "shipped_at", "delivered_at", "delivery_photo", "created_at", "updated_at"]
