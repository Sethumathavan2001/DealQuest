from decimal import Decimal, InvalidOperation

from django import template
from django.conf import settings

register = template.Library()

STATUS_COLORS = {
    # coupons
    "AVAILABLE": "primary",
    "SENT": "warning",
    "REDEEMED": "success",
    "CANCELLED": "secondary",
    # orders
    "PLACED": "primary",
    "SHIPPED": "info",
    "DELIVERED": "success",
    # withdrawals
    "PENDING": "warning",
    "APPROVED": "success",
    "REJECTED": "danger",
    # add-money requests
    "AWAITING_PROOF": "primary",
    "IN_REVIEW": "warning",
    "TOPUP": "success",
    # transactions
    "ADMIN_CREDIT": "success",
    "ADMIN_DEBIT": "danger",
    "PURCHASE": "primary",
    "REFUND": "info",
    "WITHDRAWAL": "warning",
}


def indian_grouping(digits):
    """'10000000' -> '1,00,00,000' (Indian lakh/crore grouping)."""
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail])


def format_money(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    sign = "-" if amount < 0 else ""
    whole, _, cents = f"{abs(amount):.2f}".partition(".")
    return f"{sign}{settings.CURRENCY_SYMBOL}{indian_grouping(whole)}.{cents}"


@register.filter
def money(value):
    """Format a number as currency with Indian grouping: 100000 -> ₹1,00,000.00."""
    if value is None or value == "":
        return ""
    return format_money(value)


@register.filter
def money0(value):
    """Like money, but without paise when the amount is whole: ₹1,00,000."""
    if value is None or value == "":
        return ""
    text = format_money(value)
    return text[:-3] if text.endswith(".00") else text


@register.filter
def status_color(status):
    return STATUS_COLORS.get(str(status), "secondary")


@register.simple_tag(takes_context=True)
def url_replace(context, **kwargs):
    """Return the current query string with some parameters replaced (for pagination)."""
    query = context["request"].GET.copy()
    for key, value in kwargs.items():
        if value in (None, ""):
            query.pop(key, None)
        else:
            query[key] = value
    return query.urlencode()


@register.simple_tag
def pending_counts():
    """Requests waiting for an admin, for the panel sidebar badges."""
    from orders.models import Order
    from wallet.models import TopUpRequest, WithdrawalRequest

    return {
        "deliveries": Order.objects.filter(status=Order.Status.PLACED).count(),
        "topups": TopUpRequest.objects.filter(status=TopUpRequest.Status.IN_REVIEW).count(),
        "withdrawals": WithdrawalRequest.objects.filter(status=WithdrawalRequest.Status.PENDING).count(),
    }
