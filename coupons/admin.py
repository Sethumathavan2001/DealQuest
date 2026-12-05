from django.contrib import admin

from .models import Coupon


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ["code", "owner", "recipient", "ticket_count", "price", "status", "source_order", "sent_at",
                    "redeemed_at"]
    list_filter = ["status", "ticket_count"]
    search_fields = ["code", "owner__email", "recipient__email"]
    readonly_fields = ["code", "source_order", "owner", "ticket_count", "price", "created_at", "sent_at",
                       "redeemed_at"]
    raw_id_fields = ["recipient"]
