from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from coupons import services as coupon_services
from coupons.models import Coupon
from wallet.services import WalletError, get_balance

from .models import Category, Product

SORTS = {
    "featured": ("-is_featured", "Featured"),
    "newest": ("-created_at", "Newest"),
    "price_asc": ("ticket_price", "Ticket price: low to high"),
    "price_desc": ("-ticket_price", "Ticket price: high to low"),
    "saving": ("-saving_amount", "Biggest saving"),
}


def active_coupon(request):
    """The coupon in ?coupon=CODE (or POST coupon), if it was sent to this user and is unused."""
    code = (request.POST.get("coupon") or request.GET.get("coupon") or "").strip()
    if not code or not request.user.is_authenticated:
        return None
    return (Coupon.objects.filter(code=code, recipient=request.user, status=Coupon.Status.SENT)
            .select_related("owner__profile").first())


def ticket_list(request):
    """The home page: every active product's ticket offer, with search and filters."""
    coupon = active_coupon(request)
    if "coupon" in request.GET and coupon is None:
        if request.GET["coupon"].strip():
            messages.warning(request, "That ticket coupon isn't available (it may already be used). "
                                      "Check your Cart for your tickets.")
        # Drop the bad code so filters and pagination links don't carry it along.
        params = request.GET.copy()
        params.pop("coupon")
        return redirect(f"{request.path}?{params.urlencode()}" if params else request.path)
    qs = Product.objects.filter(is_active=True).select_related("category")
    if coupon:
        qs = qs.filter(ticket_count=coupon.ticket_count, ticket_price=coupon.price)
    count = request.GET.get("count", "")
    if count.isdigit() and not coupon:
        qs = qs.filter(ticket_count=int(count))
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(description__icontains=q) | Q(category__name__icontains=q))
    current_category = None
    if request.GET.get("category"):
        current_category = Category.objects.filter(slug=request.GET["category"]).first()
        if current_category:
            qs = qs.filter(category=current_category)
    sort = request.GET.get("sort", "featured")
    if sort not in SORTS:
        sort = "featured"
    if sort == "saving":
        qs = qs.annotate(saving_amount=F("price") - F("ticket_price"))
    qs = qs.order_by(SORTS[sort][0], "-created_at")
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    counts = dict(Product.objects.filter(is_active=True).values_list("ticket_count").annotate(n=Count("id")))
    return render(request, "core/home.html", {
        "page_obj": page,
        "coupon": coupon,
        "q": q,
        "count": count if not coupon else str(coupon.ticket_count),
        "counts": [(n, counts.get(n, 0)) for n in (4, 5, 6, 7, 8)],
        "categories": Category.objects.annotate(n=Count("products", filter=Q(products__is_active=True))),
        "current_category": current_category,
        "sort": sort,
        "sorts": [(k, v[1]) for k, v in SORTS.items()],
        "filtered": bool(q or current_category or (count and not coupon)),
    })


def product_detail(request, slug):
    product = get_object_or_404(Product.objects.select_related("category"), slug=slug, is_active=True)
    coupon = active_coupon(request)
    if coupon and not coupon_services.coupon_fits(coupon, product):
        coupon = None
    related = (Product.objects.filter(is_active=True, ticket_count=product.ticket_count)
               .exclude(pk=product.pk).select_related("category")[:4])
    balance = get_balance(request.user) if request.user.is_authenticated else None
    return render(request, "catalog/product_detail.html", {
        "product": product, "coupon": coupon, "balance": balance, "related": related,
        "can_afford": balance is not None and balance >= product.ticket_price,
    })


@login_required
@require_POST
def buy(request, slug):
    product = get_object_or_404(Product, slug=slug)
    coupon = None
    if request.POST.get("coupon"):
        coupon = active_coupon(request)
        if coupon is None:
            messages.error(request, "That ticket coupon isn't available to you any more.")
            return redirect(product)
    try:
        order = coupon_services.purchase(request.user, product, coupon=coupon)
    except coupon_services.ProfileIncomplete as exc:
        messages.warning(request, str(exc))
        back = product.get_absolute_url() + (f"?coupon={coupon.code}" if coupon else "")
        return redirect(reverse("accounts:profile") + f"?next={back}")
    except (coupon_services.CouponError, WalletError) as exc:
        messages.error(request, str(exc))
        return redirect(product.get_absolute_url() + (f"?coupon={coupon.code}" if coupon else ""))
    messages.success(request, f"Order #{order.pk} placed for {product.name}! You received "
                              f"{product.ticket_count} tickets. Share them below.")
    return redirect("coupons:share", order_id=order.pk)
