from django.conf import settings


def site(request):
    ctx = {"CURRENCY_SYMBOL": settings.CURRENCY_SYMBOL, "nav_wallet_balance": None, "nav_cart_count": 0,
           "nav_partner": False}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and user.is_delivery_partner:
        from orders.models import Order

        # The delivery app's tab badge; partners never see the wallet or cart.
        ctx["nav_partner"] = True
        ctx["nav_to_deliver"] = Order.objects.filter(delivery_partner=user, status=Order.Status.SHIPPED).count()
        return ctx
    if user is not None and user.is_authenticated:
        from coupons.models import Coupon

        wallet = getattr(user, "wallet", None)
        ctx["nav_wallet_balance"] = wallet.balance if wallet else None
        ctx["nav_cart_count"] = Coupon.objects.filter(recipient=user, status=Coupon.Status.SENT).count()
    return ctx
