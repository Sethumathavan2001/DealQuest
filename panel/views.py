from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.core.paginator import Paginator
from django.db.models import Count, F, Max, ProtectedError, Q, Sum
from django.db.models.functions import TruncDate
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.forms import StyledPasswordResetForm
from catalog.forms import CategoryForm, ProductForm
from catalog.models import Category, Product
from core.templatetags.dq import money
from coupons import services as coupon_services
from coupons.forms import AdminAssignForm
from coupons.models import Coupon
from orders import services as order_services
from orders.models import Order
from wallet import services as wallet_services
from wallet.forms import AdminWalletAdjustForm, PaymentMethodForm
from wallet.models import PaymentMethod, TopUpRequest, Wallet, WalletTransaction, WithdrawalRequest

from .decorators import staff_required
from .forms import AdminSetPasswordForm, DeliveryPartnerForm, WithdrawalDecisionForm

User = get_user_model()
CS = Coupon.Status


def _page(request, qs, per_page=20):
    return Paginator(qs, per_page).get_page(request.GET.get("page"))


def _back(request, fallback):
    ref = request.META.get("HTTP_REFERER")
    if ref and url_has_allowed_host_and_scheme(ref, allowed_hosts={request.get_host()}):
        return redirect(ref)
    return redirect(fallback)


# --- Dashboard ---------------------------------------------------------------

@staff_required
def dashboard(request):
    coupons = dict(Coupon.objects.values_list("status").annotate(n=Count("id")))
    issued = sum(coupons.values())
    redeemed = coupons.get(CS.REDEEMED, 0)
    pending = WithdrawalRequest.objects.filter(status=WithdrawalRequest.Status.PENDING)

    today = timezone.localdate()
    start = today - timedelta(days=13)
    per_day = {row["day"]: row for row in (
        Order.objects.filter(created_at__date__gte=start).annotate(day=TruncDate("created_at"))
        .values("day").annotate(n=Count("id")))}
    days = [start + timedelta(days=i) for i in range(14)]
    orders_chart = {"labels": [d.strftime("%d %b") for d in days],
                    "orders": [per_day.get(d, {}).get("n", 0) for d in days]}
    revenue_rows = (Order.objects.exclude(status=Order.Status.CANCELLED).values("product__name")
                    .annotate(total=Sum("price_paid")).order_by("-total")[:8])
    revenue_chart = {"labels": [r["product__name"] for r in revenue_rows],
                     "revenue": [float(r["total"]) for r in revenue_rows]}
    live_orders = Order.objects.exclude(status=Order.Status.CANCELLED)
    return render(request, "panel/dashboard.html", {
        "section": "dashboard",
        "stats": {
            "users": User.objects.count(),
            "customers": User.objects.filter(role=User.Role.CUSTOMER).count(),
            "products": Product.objects.count(),
            "active_products": Product.objects.filter(is_active=True).count(),
            "orders": Order.objects.count(),
            "orders_placed": Order.objects.filter(status=Order.Status.PLACED).count(),
            "coupon_orders": live_orders.filter(source=Order.Source.COUPON).count(),
            "revenue": live_orders.aggregate(s=Sum("price_paid"))["s"] or 0,
            "issued": issued,
            "available": coupons.get(CS.AVAILABLE, 0),
            "sent": coupons.get(CS.SENT, 0),
            "redeemed": redeemed,
            "cancelled": coupons.get(CS.CANCELLED, 0),
            "redemption_rate": round(redeemed * 100 / issued, 1) if issued else None,
            "wallet_total": Wallet.objects.aggregate(s=Sum("balance"))["s"] or 0,
            "pending_withdrawals": pending.count(),
            "pending_amount": pending.aggregate(s=Sum("amount"))["s"] or 0,
            "pending_topups": TopUpRequest.objects.filter(status=TopUpRequest.Status.IN_REVIEW).count(),
        },
        "orders_chart": orders_chart,
        "revenue_chart": revenue_chart,
        "recent_orders": Order.objects.select_related("user", "product")[:6],
        "pending_list": pending.select_related("user")[:5],
    })


# --- Products ----------------------------------------------------------------

@staff_required
def product_list(request):
    qs = Product.objects.select_related("category").annotate(
        n_orders=Count("orders", filter=~Q(orders__status=Order.Status.CANCELLED)))
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(description__icontains=q))
    if request.GET.get("category"):
        qs = qs.filter(category__slug=request.GET["category"])
    if request.GET.get("count", "").isdigit():
        qs = qs.filter(ticket_count=int(request.GET["count"]))
    active = request.GET.get("active")
    if active in ("1", "0"):
        qs = qs.filter(is_active=active == "1")
    return render(request, "panel/products/list.html", {
        "section": "products", "page_obj": _page(request, qs.order_by("-created_at")),
        "categories": Category.objects.all(), "q": q, "counts": (4, 5, 6, 7, 8),
    })


@staff_required
def product_add(request):
    form = ProductForm(request.POST or None, request.FILES or None, initial={"ticket_count": 4, "is_active": True})
    if request.method == "POST" and form.is_valid():
        product = form.save(commit=False)
        product.created_by = request.user
        product.save()
        messages.success(request, f"Product “{product.name}” created: {product.ticket_count} tickets at "
                                  f"{money(product.ticket_price)}.")
        return redirect("panel:product_list")
    return render(request, "panel/products/form.html", {"section": "products", "form": form, "is_new": True})


@staff_required
def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Product “{product.name}” updated.")
        return redirect("panel:product_list")
    open_tickets = Coupon.objects.filter(status__in=[CS.AVAILABLE, CS.SENT], ticket_count=product.ticket_count,
                                         price=product.ticket_price).count()
    return render(request, "panel/products/form.html", {"section": "products", "form": form, "product": product,
                                                        "is_new": False, "open_tickets": open_tickets})


@staff_required
@require_POST
def product_toggle(request, pk):
    product = get_object_or_404(Product, pk=pk)
    product.is_active = not product.is_active
    product.save(update_fields=["is_active", "updated_at"])
    messages.success(request, f"“{product.name}” {'activated' if product.is_active else 'deactivated'}.")
    return _back(request, "panel:product_list")


@staff_required
@require_POST
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    name = product.name
    try:
        product.delete()
    except ProtectedError:
        messages.error(request, f"“{name}” has orders and cannot be deleted. Deactivate it instead.")
    else:
        messages.success(request, f"Product “{name}” deleted.")
    return redirect("panel:product_list")


# --- Categories --------------------------------------------------------------

@staff_required
def category_list(request):
    form = CategoryForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        category = form.save()
        messages.success(request, f"Category “{category.name}” added.")
        return redirect("panel:category_list")
    categories = Category.objects.annotate(product_count=Count("products"))
    return render(request, "panel/categories/list.html",
                  {"section": "categories", "form": form, "categories": categories})


@staff_required
def category_edit(request, pk):
    category = get_object_or_404(Category, pk=pk)
    form = CategoryForm(request.POST or None, instance=category)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Category “{category.name}” updated.")
        return redirect("panel:category_list")
    return render(request, "panel/categories/form.html",
                  {"section": "categories", "form": form, "category": category})


@staff_required
@require_POST
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    try:
        category.delete()
    except ProtectedError:
        messages.error(request, f"“{category.name}” still has products. Move or delete them first.")
    else:
        messages.success(request, f"Category “{category.name}” deleted.")
    return redirect("panel:category_list")


# --- Coupons (tickets) ---------------------------------------------------------

@staff_required
def coupon_list(request):
    qs = Coupon.objects.select_related("owner__profile", "recipient__profile", "source_order__product")
    status = request.GET.get("status", "")
    if status in CS.values:
        qs = qs.filter(status=status)
    if request.GET.get("count", "").isdigit():
        qs = qs.filter(ticket_count=int(request.GET["count"]))
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(owner__email__icontains=q) | Q(recipient__email__icontains=q)
                       | Q(owner__profile__full_name__icontains=q) | Q(recipient__profile__full_name__icontains=q))
    counts = dict(Coupon.objects.values_list("status").annotate(n=Count("id")))
    return render(request, "panel/coupons/list.html", {
        "section": "coupons", "page_obj": _page(request, qs.order_by("-created_at", "-id"), 25), "status": status,
        "q": q, "statuses": [(v, label, counts.get(v, 0)) for v, label in CS.choices], "counts": (4, 5, 6, 7, 8),
    })


@staff_required
def coupon_detail(request, code):
    coupon = get_object_or_404(Coupon.objects.select_related("owner__profile", "recipient__profile",
                                                             "source_order__product"), code=code)
    return render(request, "panel/coupons/detail.html", {
        "section": "coupons", "coupon": coupon, "assign_form": AdminAssignForm(),
        "redemptions": coupon.redemptions.select_related("product", "user"),
        "matching": coupon_services.matching_products(coupon)[:12],
    })


@staff_required
@require_POST
def coupon_action(request, code, action):
    coupon = get_object_or_404(Coupon, code=code)
    try:
        if action == "assign":
            form = AdminAssignForm(request.POST)
            if not form.is_valid():
                messages.error(request, "; ".join(e for errs in form.errors.values() for e in errs))
                return redirect("panel:coupon_detail", code=code)
            coupon_services.assign_coupon(coupon, form.recipient, by=request.user)
            messages.success(request, f"Ticket {code} given to {form.recipient.email}.")
        elif action == "take-back":
            coupon_services.revoke_coupon(coupon, by=request.user)
            messages.success(request, f"Ticket {code} taken back. It is unshared again.")
        elif action == "cancel":
            coupon_services.cancel_coupon(coupon, by=request.user)
            messages.success(request, f"Ticket {code} cancelled.")
        else:
            raise Http404
    except coupon_services.CouponError as exc:
        messages.error(request, str(exc))
    return redirect("panel:coupon_detail", code=code)


# --- Users & wallet management ------------------------------------------------

@staff_required
def user_list(request):
    qs = (User.objects.select_related("profile", "wallet").annotate(order_count=Count("orders", distinct=True))
          .order_by("-date_joined"))
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(email__icontains=q) | Q(phone__icontains=q) | Q(profile__full_name__icontains=q)
                       | Q(profile__city__icontains=q))
    role = request.GET.get("role", "")
    if role in User.Role.values:
        qs = qs.filter(role=role)
    else:
        qs = qs.exclude(role=User.Role.DELIVERY)  # delivery partners are listed under Delivery partners
    active = request.GET.get("active", "")
    if active in ("1", "0"):
        qs = qs.filter(is_active=active == "1")
    return render(request, "panel/users/list.html",
                  {"section": "users", "page_obj": _page(request, qs), "q": q, "roles": User.Role.choices})


@staff_required
def user_detail(request, pk):
    customer = get_object_or_404(User.objects.select_related("profile"), pk=pk)
    if customer.is_delivery_partner:
        return redirect("panel:partner_detail", pk=pk)
    wallet, _ = Wallet.objects.get_or_create(user=customer)
    return render(request, "panel/users/detail.html", {
        "section": "users",
        "customer": customer,
        "wallet": wallet,
        "transactions": wallet.transactions.select_related("created_by")[:15],
        "orders": customer.orders.select_related("product")[:10],
        "owned": customer.coupons_owned.select_related("recipient")[:12],
        "received": customer.coupons_received.select_related("owner")[:12],
        "withdrawals": customer.withdrawals.all()[:5],
        "credit_form": AdminWalletAdjustForm(prefix="credit"),
        "debit_form": AdminWalletAdjustForm(prefix="debit"),
        "password_form": AdminSetPasswordForm(user=customer),
        "can_manage_password": _can_manage_password(request.user, customer),
        # A password the admin just set is shown once, then removed from the session.
        "new_password": request.session.pop(_NEW_PASSWORD_KEY.format(customer.pk), None),
    })


@staff_required
@require_POST
def user_toggle(request, pk):
    customer = get_object_or_404(User, pk=pk)
    if customer == request.user:
        messages.error(request, "You cannot deactivate your own account.")
    else:
        customer.is_active = not customer.is_active
        customer.save(update_fields=["is_active"])
        messages.success(request, f"{customer.email} {'activated' if customer.is_active else 'deactivated'}.")
    return redirect("panel:user_detail", pk=pk)


_NEW_PASSWORD_KEY = "panel_new_password_{}"


def _can_manage_password(admin, target):
    """Any admin can manage customers' passwords; only a superuser can change another admin's."""
    return target == admin or not target.is_staff or admin.is_superuser


@staff_required
@require_POST
def user_set_password(request, pk):
    """
    Passwords are stored as one-way hashes, so nobody (admins included) can read them.
    Instead an admin sets a new one, typed or generated, and sees it once to pass it on.
    """
    customer = get_object_or_404(User, pk=pk)
    if not _can_manage_password(request.user, customer):
        messages.error(request, "Only a superuser can change another admin's password.")
        return redirect("panel:user_detail", pk=pk)
    form = AdminSetPasswordForm(request.POST, user=customer)
    if not form.is_valid():
        errors = " ".join(e for errs in form.errors.values() for e in errs)
        messages.error(request, f"Password not changed. {errors}")
        return redirect("panel:user_detail", pk=pk)
    password = form.cleaned_data["new_password"]
    customer.set_password(password)
    customer.save(update_fields=["password"])
    if customer == request.user:
        update_session_auth_hash(request, customer)  # keep the admin logged in
    request.session[_NEW_PASSWORD_KEY.format(customer.pk)] = password
    messages.success(request, f"Password changed for {customer.email}. They are logged out of other devices.")
    return redirect("panel:user_detail", pk=pk)


@staff_required
@require_POST
def user_send_reset(request, pk):
    customer = get_object_or_404(User, pk=pk)
    if not _can_manage_password(request.user, customer):
        messages.error(request, "Only a superuser can change another admin's password.")
    elif not customer.is_active:
        messages.error(request, f"{customer.email} is deactivated. Activate the account first.")
    else:
        form = StyledPasswordResetForm({"email": customer.email})
        form.is_valid()
        form.save(request=request, use_https=request.is_secure(),
                  email_template_name="accounts/emails/password_reset_email.txt",
                  subject_template_name="accounts/emails/password_reset_subject.txt")
        messages.success(request, f"A link to set a new password was emailed to {customer.email}.")
    return redirect("panel:user_detail", pk=pk)


@staff_required
@require_POST
def wallet_adjust(request, pk, direction):
    if direction not in ("credit", "debit"):
        raise Http404
    customer = get_object_or_404(User, pk=pk)
    form = AdminWalletAdjustForm(request.POST, prefix=direction)
    if not form.is_valid():
        errors = "; ".join(e for errs in form.errors.values() for e in errs)
        messages.error(request, f"Could not {'add' if direction == 'credit' else 'deduct'} money: {errors}")
        return redirect("panel:user_detail", pk=pk)
    amount, note = form.cleaned_data["amount"], form.cleaned_data["note"]
    T = WalletTransaction.Type
    try:
        if direction == "credit":
            wallet_services.credit(customer, amount, T.ADMIN_CREDIT, note=note, by=request.user)
            messages.success(request, f"Added {money(amount)} to {customer.email}.")
        else:
            wallet_services.debit(customer, amount, T.ADMIN_DEBIT, note=note, by=request.user)
            messages.success(request, f"Deducted {money(amount)} from {customer.email}.")
    except wallet_services.InsufficientBalance:
        messages.error(request, "Cannot deduct more than the user's current balance.")
    except wallet_services.WalletError as exc:
        messages.error(request, str(exc))
    return redirect("panel:user_detail", pk=pk)


@staff_required
def transaction_list(request):
    qs = WalletTransaction.objects.select_related("wallet__user", "created_by")
    f = request.GET
    if f.get("type") in WalletTransaction.Type.values:
        qs = qs.filter(type=f["type"])
    if f.get("q"):
        qs = qs.filter(Q(wallet__user__email__icontains=f["q"]) | Q(reference__icontains=f["q"])
                       | Q(note__icontains=f["q"]))
    date_from, date_to = parse_date(f.get("from") or ""), parse_date(f.get("to") or "")
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)
    totals = qs.aggregate(credits=Sum("amount", filter=Q(amount__gt=0)), debits=Sum("amount", filter=Q(amount__lt=0)))
    return render(request, "panel/transactions.html", {
        "section": "transactions", "page_obj": _page(request, qs, 25), "types": WalletTransaction.Type.choices,
        "totals": totals,
    })


# --- Withdrawals ---------------------------------------------------------------

@staff_required
def withdrawal_list(request):
    status = request.GET.get("status", "PENDING")
    qs = WithdrawalRequest.objects.select_related("user__profile", "processed_by")
    if status in WithdrawalRequest.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    return render(request, "panel/withdrawals.html", {
        "section": "withdrawals", "page_obj": _page(request, qs), "status": status,
        "statuses": WithdrawalRequest.Status.choices,
    })


@staff_required
@require_POST
def withdrawal_process(request, pk):
    req = get_object_or_404(WithdrawalRequest, pk=pk)
    form = WithdrawalDecisionForm(request.POST)
    if not form.is_valid():
        errors = "; ".join(e for errs in form.errors.values() for e in errs)
        messages.error(request, f"Withdrawal #{req.pk}: {errors}")
    else:
        note = form.cleaned_data["admin_note"]
        try:
            if form.cleaned_data["action"] == "approve":
                wallet_services.approve_withdrawal(req, by=request.user, note=note)
                messages.success(request, f"Withdrawal #{req.pk} approved ({money(req.amount)}).")
            else:
                wallet_services.reject_withdrawal(req, by=request.user, note=note)
                messages.success(request, f"Withdrawal #{req.pk} rejected. {money(req.amount)} returned to wallet.")
        except wallet_services.WalletError as exc:
            messages.error(request, str(exc))
    return redirect(reverse("panel:withdrawal_list") + "?status=PENDING")


# --- Orders ----------------------------------------------------------------------

@staff_required
def order_list(request):
    qs = Order.objects.select_related("user", "product", "coupon", "delivery_partner__profile")
    status = request.GET.get("status", "")
    if status in Order.Status.values:
        qs = qs.filter(status=status)
    source = request.GET.get("source", "")
    if source in Order.Source.values:
        qs = qs.filter(source=source)
    q = request.GET.get("q", "").strip()
    if q:
        cond = Q(user__email__icontains=q) | Q(product__name__icontains=q) | Q(coupon__code__icontains=q)
        if q.lstrip("#").isdigit():
            cond |= Q(pk=int(q.lstrip("#")))
        qs = qs.filter(cond)
    return render(request, "panel/orders/list.html", {
        "section": "orders", "page_obj": _page(request, qs), "status": status, "source": source, "q": q,
        "statuses": Order.Status.choices, "sources": Order.Source.choices, "partners": _active_partners(),
    })


def _ancestry(order, limit=50):
    """Orders from the root purchase down to this one, following the coupons used."""
    chain, current = [order], order
    while current.coupon_id and len(chain) < limit:
        current = Order.objects.select_related("user__profile", "product", "coupon").get(
            pk=current.coupon.source_order_id)
        chain.append(current)
    return list(reversed(chain))


def _descendant_count(order, limit=5000):
    total, frontier = 0, [order.pk]
    while frontier and total < limit:
        frontier = list(Order.objects.filter(coupon__source_order_id__in=frontier).values_list("pk", flat=True))
        total += len(frontier)
    return total


@staff_required
def order_detail(request, pk):
    order = get_object_or_404(Order.objects.select_related("user__profile", "product", "coupon__owner",
                                                           "delivery_partner__profile"), pk=pk)
    tickets = (order.coupons.select_related("recipient__profile")
               .prefetch_related("redemptions__product", "redemptions__user"))
    return render(request, "panel/orders/detail.html", {
        "section": "orders", "order": order, "tickets": tickets, "chain": _ancestry(order),
        "descendants": _descendant_count(order), "partners": _active_partners(),
    })


@staff_required
@require_POST
def order_status(request, pk):
    order = get_object_or_404(Order, pk=pk)
    new_status = request.POST.get("status", "")
    try:
        order = order_services.change_status(order, new_status, by=request.user,
                                             partner=_posted_partner(request))
    except order_services.OrderError as exc:
        messages.error(request, str(exc))
    else:
        msg = f"Order #{order.pk} marked {Order.Status(new_status).label.lower()}."
        if new_status == Order.Status.SHIPPED:
            msg += f" {order.delivery_partner.display_name} will deliver it and upload a photo."
        if new_status == Order.Status.DELIVERED:
            msg += " (Marked by an admin, without a delivery photo.)"
        if new_status == Order.Status.CANCELLED:
            msg += f" {money(order.price_paid)} refunded to {order.user.email}; its unused tickets were cancelled."
        messages.success(request, msg)
    return _back(request, "panel:order_list")


@staff_required
@require_POST
def order_reassign(request, pk):
    order = get_object_or_404(Order, pk=pk)
    try:
        order = order_services.reassign_partner(order, _posted_partner(request))
    except order_services.OrderError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Order #{order.pk} is now with {order.delivery_partner.display_name}.")
    return _back(request, "panel:delivery_list")


def _active_partners():
    """Active delivery partners for the "Mark as shipped" dropdown, with how many orders each is carrying."""
    return (User.objects.filter(role=User.Role.DELIVERY, is_active=True).select_related("profile")
            .annotate(on_the_way=Count("deliveries", filter=Q(deliveries__status=Order.Status.SHIPPED)))
            .order_by("profile__full_name", "email"))


def _posted_partner(request):
    pk = request.POST.get("partner", "")
    return User.objects.filter(pk=pk, role=User.Role.DELIVERY).first() if pk.isdigit() else None


# --- Delivery: every paid order, straight away (never waits for its tickets to be used) ---

DELIVERY_TABS = [
    ("to_ship", "To ship", Q(status=Order.Status.PLACED), ["created_at", "id"]),
    ("shipped", "Shipped", Q(status=Order.Status.SHIPPED), ["-shipped_at", "-id"]),
    ("delivered", "Delivered", Q(status=Order.Status.DELIVERED), ["-delivered_at", "-id"]),
]


@staff_required
def delivery_list(request):
    tabs = {key: (label, cond, ordering) for key, label, cond, ordering in DELIVERY_TABS}
    tab = request.GET.get("tab", "to_ship")
    if tab not in tabs:
        tab = "to_ship"
    counts = Order.objects.aggregate(**{key: Count("id", filter=cond) for key, (_, cond, _o) in tabs.items()})
    label, cond, ordering = tabs[tab]
    qs = (Order.objects.filter(cond).select_related("user__profile", "product", "delivery_partner__profile")
          .order_by(*ordering))
    partner_id = int(request.GET["partner"]) if request.GET.get("partner", "").isdigit() else None
    if partner_id:
        qs = qs.filter(delivery_partner_id=partner_id)
    q = request.GET.get("q", "").strip()
    if q:
        match = (Q(user__email__icontains=q) | Q(user__profile__full_name__icontains=q) | Q(user__phone__icontains=q)
                 | Q(product__name__icontains=q) | Q(delivery_partner__profile__full_name__icontains=q))
        if q.lstrip("#").isdigit():
            match |= Q(pk=int(q.lstrip("#")))
        qs = qs.filter(match)
    return render(request, "panel/delivery/list.html", {
        "section": "delivery", "page_obj": _page(request, qs), "tab": tab, "tab_label": label, "q": q,
        "tabs": [(key, tabs[key][0], counts[key]) for key in tabs], "partners": _active_partners(),
        "partner_id": partner_id,
        "all_partners": User.objects.filter(role=User.Role.DELIVERY).select_related("profile")
                                    .order_by("profile__full_name"),
    })


# --- Delivery partners: employee accounts that only admins can create -------------------

@staff_required
def partner_list(request):
    form = DeliveryPartnerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        partner, password = form.save()
        request.session[_NEW_PASSWORD_KEY.format(partner.pk)] = password
        messages.success(request, f"Delivery partner {partner.display_name} added. Share the login details below.")
        return redirect("panel:partner_detail", pk=partner.pk)
    partners = (User.objects.filter(role=User.Role.DELIVERY).select_related("profile")
                .annotate(on_the_way=Count("deliveries", filter=Q(deliveries__status=Order.Status.SHIPPED)),
                          delivered=Count("deliveries", filter=Q(deliveries__status=Order.Status.DELIVERED)),
                          last_delivered=Max("deliveries__delivered_at"))
                .order_by("-is_active", "profile__full_name", "email"))
    return render(request, "panel/partners/list.html", {"section": "partners", "partners": partners, "form": form})


@staff_required
def partner_detail(request, pk):
    partner = get_object_or_404(User.objects.select_related("profile"), pk=pk, role=User.Role.DELIVERY)
    form = DeliveryPartnerForm(request.POST or None, instance=partner)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{partner.display_name}'s details were saved.")
        return redirect("panel:partner_detail", pk=pk)
    deliveries = partner.deliveries.select_related("user__profile", "product")
    return render(request, "panel/partners/detail.html", {
        "section": "partners", "partner": partner, "form": form,
        "password_form": AdminSetPasswordForm(user=partner),
        "new_password": request.session.pop(_NEW_PASSWORD_KEY.format(partner.pk), None),
        "on_the_way": deliveries.filter(status=Order.Status.SHIPPED).order_by("shipped_at"),
        "delivered": deliveries.filter(status=Order.Status.DELIVERED).order_by("-delivered_at")[:20],
        "delivered_count": deliveries.filter(status=Order.Status.DELIVERED).count(),
        "login_url": request.build_absolute_uri(reverse("delivery:login")),
        "partners": _active_partners(),
    })


@staff_required
@require_POST
def partner_set_password(request, pk):
    partner = get_object_or_404(User, pk=pk, role=User.Role.DELIVERY)
    form = AdminSetPasswordForm(request.POST, user=partner)
    if not form.is_valid():
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
        return redirect("panel:partner_detail", pk=pk)
    password = form.cleaned_data["new_password"]
    partner.set_password(password)
    partner.save(update_fields=["password"])
    request.session[_NEW_PASSWORD_KEY.format(partner.pk)] = password
    messages.success(request, f"Password changed for {partner.display_name}. They are logged out of other devices.")
    return redirect("panel:partner_detail", pk=pk)


# --- Ticket details: how far each purchase's tickets have got (read-only report) ----

TICKET_PROGRESS = [
    ("all", "All", Q()),
    ("complete", "All tickets used", Q(n_remaining=0, n_used__gt=0)),
    ("partial", "Partly used", Q(n_remaining__gt=0, n_used__gt=0)),
    ("none", "None used yet", Q(n_remaining__gt=0, n_used=0)),
]
PURCHASE_SORTS = {
    "newest": ("Newest first", ["-created_at", "-id"]),
    "oldest": ("Oldest first", ["created_at", "id"]),
    "most_used": ("Most tickets used", ["-n_used", "-created_at", "-id"]),
    "most_remaining": ("Most tickets remaining", ["-n_remaining", "-created_at", "-id"]),
}
PRODUCT_SORTS = {
    "most_used": ("Most tickets used", lambda r: (-r["used"], r["product"].name)),
    "most_remaining": ("Most tickets remaining", lambda r: (-r["remaining"], r["product"].name)),
    "purchases": ("Most purchases", lambda r: (-r["purchases"], r["product"].name)),
    "name": ("Product name", lambda r: r["product"].name.lower()),
}
TICKET_ORDER_STATES = [("active", "Active orders"), ("cancelled", "Cancelled orders"), ("all", "All orders")]


def _with_ticket_counts(orders):
    """Annotate each order with how many of its tickets are used, sent, not shared and cancelled."""
    return (orders
            .annotate(n_total=Count("coupons"),
                      n_used=Count("coupons", filter=Q(coupons__status=CS.REDEEMED)),
                      n_sent=Count("coupons", filter=Q(coupons__status=CS.SENT)),
                      n_available=Count("coupons", filter=Q(coupons__status=CS.AVAILABLE)),
                      n_cancelled=Count("coupons", filter=Q(coupons__status=CS.CANCELLED)))
            .annotate(n_remaining=F("n_sent") + F("n_available"))
            .filter(n_total__gt=0))


@staff_required
def ticket_details(request):
    """Every purchase (or product) with its tickets: issued, used, sent, not shared and remaining."""
    view = "products" if request.GET.get("view") == "products" else "purchases"
    q = request.GET.get("q", "").strip()
    product_id = int(request.GET["product"]) if request.GET.get("product", "").isdigit() else None
    count = int(request.GET["count"]) if request.GET.get("count", "").isdigit() else None
    order_state = request.GET.get("orders", "active")
    if order_state not in dict(TICKET_ORDER_STATES):
        order_state = "active"
    progress = request.GET.get("progress", "all")
    progress_conds = {key: cond for key, _label, cond in TICKET_PROGRESS}
    if progress not in progress_conds:
        progress = "all"
    sorts = PRODUCT_SORTS if view == "products" else PURCHASE_SORTS
    sort = request.GET.get("sort", "")
    if sort not in sorts:
        sort = "most_used" if view == "products" else "newest"

    orders = Order.objects.all()
    if order_state == "active":
        orders = orders.exclude(status=Order.Status.CANCELLED)
    elif order_state == "cancelled":
        orders = orders.filter(status=Order.Status.CANCELLED)
    if product_id:
        orders = orders.filter(product_id=product_id)
    if q:
        match = (Q(user__email__icontains=q) | Q(user__profile__full_name__icontains=q) | Q(user__phone__icontains=q)
                 | Q(product__name__icontains=q))
        if q.lstrip("#").isdigit():
            match |= Q(pk=int(q.lstrip("#")))
        orders = orders.filter(match)
    orders = _with_ticket_counts(orders)
    if count:
        orders = orders.filter(n_total=count)

    progress_tabs = [(key, label, orders.filter(cond).count()) for key, label, cond in TICKET_PROGRESS]
    rows = orders.filter(progress_conds[progress])
    totals = rows.aggregate(purchases=Count("id"), issued=Sum("n_total"), used=Sum("n_used"), sent=Sum("n_sent"),
                            available=Sum("n_available"), remaining=Sum("n_remaining"))

    if view == "products":
        per_product = {}
        for o in rows.values("product_id", "n_total", "n_used", "n_sent", "n_available", "n_remaining"):
            r = per_product.setdefault(o["product_id"], {"purchases": 0, "complete": 0, "issued": 0, "used": 0,
                                                         "sent": 0, "available": 0, "remaining": 0})
            r["purchases"] += 1
            r["complete"] += o["n_remaining"] == 0 and o["n_used"] > 0
            for key, field in (("issued", "n_total"), ("used", "n_used"), ("sent", "n_sent"),
                               ("available", "n_available"), ("remaining", "n_remaining")):
                r[key] += o[field]
        products = Product.objects.select_related("category").in_bulk(per_product)
        product_rows = [{"product": products[pk], **r} for pk, r in per_product.items()]
        product_rows.sort(key=sorts[sort][1])
        page = _page(request, product_rows)
    else:
        page = _page(request, rows.select_related("user__profile", "product").order_by(*sorts[sort][1]))

    return render(request, "panel/ticket_details.html", {
        "section": "ticket_details", "view": view, "page_obj": page, "totals": totals,
        "progress": progress, "progress_tabs": progress_tabs, "q": q, "product_id": product_id, "count": count,
        "order_state": order_state, "order_states": TICKET_ORDER_STATES, "sort": sort,
        "sorts": [(key, label) for key, (label, _s) in sorts.items()], "counts": (4, 5, 6, 7, 8),
        "products": Product.objects.filter(orders__isnull=False).distinct().order_by("name").only("id", "name"),
    })


# --- Add-money requests and the admin's payment details ---------------------------

@staff_required
def topup_list(request):
    status = request.GET.get("status", TopUpRequest.Status.IN_REVIEW)
    qs = TopUpRequest.objects.select_related("user__profile", "paid_via", "processed_by")
    if status in TopUpRequest.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    q = request.GET.get("q", "").strip()
    if q:
        cond = Q(user__email__icontains=q) | Q(transaction_ref__icontains=q) | Q(user__profile__full_name__icontains=q)
        if q.upper().removeprefix("DQ-TOPUP-").lstrip("#").isdigit():
            cond |= Q(pk=int(q.upper().removeprefix("DQ-TOPUP-").lstrip("#")))
        qs = qs.filter(cond)
    counts = dict(TopUpRequest.objects.values_list("status").annotate(n=Count("id")))
    return render(request, "panel/topups/list.html", {
        "section": "topups", "page_obj": _page(request, qs), "status": status, "q": q,
        "statuses": [(v, label, counts.get(v, 0)) for v, label in TopUpRequest.Status.choices],
        "has_methods": PaymentMethod.objects.filter(is_active=True).exists(),
    })


@staff_required
def topup_detail(request, pk):
    req = get_object_or_404(TopUpRequest.objects.select_related("user__profile", "paid_via", "processed_by"), pk=pk)
    return render(request, "panel/topups/detail.html", {
        "section": "topups", "req": req, "balance": wallet_services.get_balance(req.user),
        "recent": req.user.topups.exclude(pk=req.pk)[:5],
    })


@staff_required
@require_POST
def topup_process(request, pk):
    req = get_object_or_404(TopUpRequest, pk=pk)
    form = WithdrawalDecisionForm(request.POST)
    if not form.is_valid():
        errors = " ".join(e for errs in form.errors.values() for e in errs)
        messages.error(request, f"Request #{req.pk}: {errors}")
        return redirect("panel:topup_detail", pk=pk)
    note = form.cleaned_data["admin_note"]
    try:
        if form.cleaned_data["action"] == "approve":
            wallet_services.approve_topup(req, by=request.user, note=note)
            messages.success(request, f"Request #{req.pk} approved: {money(req.amount)} added to {req.user.email}.")
        else:
            wallet_services.reject_topup(req, by=request.user, note=note)
            messages.success(request, f"Request #{req.pk} rejected. No money was added.")
    except wallet_services.WalletError as exc:
        messages.error(request, str(exc))
        return redirect("panel:topup_detail", pk=pk)
    return redirect(reverse("panel:topup_list") + "?status=IN_REVIEW")


@staff_required
def payment_method_list(request):
    form = PaymentMethodForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        method = form.save()
        messages.success(request, f"Payment details “{method.label}” added. Customers see them when adding money.")
        return redirect("panel:payment_method_list")
    return render(request, "panel/payment_methods.html", {
        "section": "payment_methods", "form": form, "methods": PaymentMethod.objects.all(),
    })


@staff_required
def payment_method_edit(request, pk):
    method = get_object_or_404(PaymentMethod, pk=pk)
    form = PaymentMethodForm(request.POST or None, request.FILES or None, instance=method)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Payment details “{method.label}” updated.")
        return redirect("panel:payment_method_list")
    return render(request, "panel/payment_method_form.html", {
        "section": "payment_methods", "form": form, "method": method,
    })


@staff_required
@require_POST
def payment_method_delete(request, pk):
    method = get_object_or_404(PaymentMethod, pk=pk)
    method.delete()
    messages.success(request, f"Payment details “{method.label}” deleted.")
    return redirect("panel:payment_method_list")
