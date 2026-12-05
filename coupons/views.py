from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from orders.models import Order

from . import services
from .forms import ShareTicketForm
from .models import Coupon
from .notifications import notify_ticket_received

S = Coupon.Status


@login_required
def my_tickets(request):
    """Every purchase of mine with the tickets it gave me to share."""
    orders = (Order.objects.filter(user=request.user)
              .select_related("product")
              .annotate(n_total=Count("coupons"),
                        n_available=Count("coupons", filter=Q(coupons__status=S.AVAILABLE)),
                        n_sent=Count("coupons", filter=Q(coupons__status=S.SENT)),
                        n_used=Count("coupons", filter=Q(coupons__status=S.REDEEMED)))
              .filter(n_total__gt=0).order_by("-created_at"))
    page = Paginator(orders, 10).get_page(request.GET.get("page"))
    totals = Coupon.objects.filter(owner=request.user).aggregate(
        available=Count("id", filter=Q(status=S.AVAILABLE)), sent=Count("id", filter=Q(status=S.SENT)),
        used=Count("id", filter=Q(status=S.REDEEMED)))
    return render(request, "coupons/my_tickets.html", {"page_obj": page, "totals": totals})


def _share_context(request, order, forms=None):
    forms = forms or {}
    coupons = list(order.coupons.select_related("recipient__profile").prefetch_related("redemptions__product"))
    slots = []
    for c in coupons:
        form = None
        if c.status == S.AVAILABLE:
            form = forms.get(c.code) or ShareTicketForm(prefix=c.code, sender=request.user)
        slots.append({"coupon": c, "form": form})
    return {"order": order, "slots": slots,
            "n_available": sum(1 for c in coupons if c.status == S.AVAILABLE)}


@login_required
def share(request, order_id):
    order = get_object_or_404(Order.objects.select_related("product"), pk=order_id, user=request.user)
    return render(request, "coupons/share.html", _share_context(request, order))


@login_required
@require_POST
def send(request, code):
    coupon = get_object_or_404(Coupon.objects.select_related("source_order"), code=code, owner=request.user)
    order = coupon.source_order
    form = ShareTicketForm(request.POST, prefix=coupon.code, sender=request.user)
    if not form.is_valid():
        messages.error(request, f"Ticket {coupon.code} was not sent. Please check the highlighted fields.")
        return render(request, "coupons/share.html", _share_context(request, order, {coupon.code: form}))
    new_account = form.cleaned_data["mode"] == ShareTicketForm.MODE_NEW
    try:
        with transaction.atomic():
            recipient = form.create_new_user() if new_account else form.recipient
            coupon = services.send_coupon(coupon, request.user, recipient)
    except services.CouponError as exc:
        messages.error(request, str(exc))
        return redirect("coupons:share", order_id=order.pk)
    notify_ticket_received(request, coupon, new_account=new_account)
    if recipient == request.user:
        messages.success(request, f"Ticket {coupon.code} is in your own Cart.")
    else:
        who = recipient.profile.full_name or recipient.email
        extra = (" We created their account with the password you set. Let them know it." if new_account else "")
        messages.success(request, f"Ticket {coupon.code} sent to {who}.{extra}")
    return redirect(reverse("coupons:share", args=[order.pk]) + f"#t-{coupon.code}")


@login_required
@require_POST
def revoke(request, code):
    coupon = get_object_or_404(Coupon, code=code, owner=request.user)
    try:
        services.revoke_coupon(coupon, by=request.user)
    except services.CouponError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Ticket {coupon.code} taken back. You can share it with someone else.")
    return redirect(reverse("coupons:share", args=[coupon.source_order_id]) + f"#t-{coupon.code}")


@login_required
def cart(request):
    """Tickets other people sent me, waiting to be used."""
    waiting = (Coupon.objects.filter(recipient=request.user, status=S.SENT)
               .select_related("owner__profile", "source_order__product").order_by("-sent_at"))
    cards = [{"coupon": c, "n_products": services.matching_products(c).count()} for c in waiting]
    used = (Coupon.objects.filter(recipient=request.user, status=S.REDEEMED)
            .select_related("owner__profile").prefetch_related("redemptions__product").order_by("-redeemed_at")[:10])
    return render(request, "coupons/cart.html", {"cards": cards, "used": used})
