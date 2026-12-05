from django.contrib import admin

from .models import PaymentMethod, TopUpRequest, Wallet, WalletTransaction, WithdrawalRequest


class ReadOnlyLedgerMixin:
    """Balances may only change through wallet.services, so these are read-only here."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Wallet)
class WalletAdmin(ReadOnlyLedgerMixin, admin.ModelAdmin):
    list_display = ["user", "balance", "updated_at"]
    search_fields = ["user__email"]


@admin.register(WalletTransaction)
class WalletTransactionAdmin(ReadOnlyLedgerMixin, admin.ModelAdmin):
    list_display = ["created_at", "wallet", "type", "amount", "balance_after", "reference", "created_by"]
    list_filter = ["type"]
    search_fields = ["wallet__user__email", "reference", "note"]


@admin.register(WithdrawalRequest)
class WithdrawalRequestAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "amount", "status", "created_at", "processed_at", "processed_by"]
    list_filter = ["status"]
    search_fields = ["user__email"]
    readonly_fields = ["user", "amount", "payout_details", "status", "created_at", "processed_at",
                       "processed_by"]

    def has_add_permission(self, request):
        return False


@admin.register(PaymentMethod)
class PaymentMethodAdmin(admin.ModelAdmin):
    list_display = ["label", "kind", "is_active", "sort_order"]
    list_editable = ["is_active", "sort_order"]


@admin.register(TopUpRequest)
class TopUpRequestAdmin(admin.ModelAdmin):
    """Approve or reject in the /panel/ (that is what credits the wallet); read-only here."""

    list_display = ["id", "user", "amount", "status", "paid_via", "transaction_ref", "created_at", "processed_by"]
    list_filter = ["status"]
    search_fields = ["user__email", "transaction_ref"]
    readonly_fields = ["user", "amount", "status", "paid_via", "proof", "transaction_ref", "admin_note", "created_at",
                       "submitted_at", "processed_at", "processed_by"]

    def has_add_permission(self, request):
        return False
