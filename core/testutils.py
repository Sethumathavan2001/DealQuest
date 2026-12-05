"""Small factories shared by the test modules."""
from decimal import Decimal

from django.contrib.auth import get_user_model

from catalog.models import Category, Product
from wallet import services as wallet
from wallet.models import WalletTransaction

User = get_user_model()


def make_customer(n, balance=Decimal("100000"), complete_profile=True):
    """customer `n` (c<n>@test.com) with a wallet balance and, by default, a shipping address."""
    user = User.objects.create_user(email=f"c{n}@test.com", password="pw-12345!", phone=f"90000{n:05d}")
    p = user.profile
    p.full_name = f"Customer {n}"
    if complete_profile:
        p.address, p.city, p.pincode = f"{n} Test Street", "Chennai", "600001"
    p.save()
    if balance:
        wallet.credit(user, balance, WalletTransaction.Type.ADMIN_CREDIT, note="test seed")
    return user


def make_admin(email="admin@x.com", phone="9999999999"):
    return User.objects.create_user(email=email, password="pw-12345!", phone=phone, role=User.Role.ADMIN)


def make_partner(n=1, active=True):
    """delivery partner `n` (d<n>@test.com, phone 80000<n>), password "pw-12345!"."""
    user = User.objects.create_user(email=f"d{n}@test.com", password="pw-12345!", phone=f"80000{n:05d}",
                                    role=User.Role.DELIVERY, is_active=active)
    user.profile.full_name = f"Partner {n}"
    user.profile.save()
    return user


def jpeg_bytes(size=(64, 48), color=(200, 120, 40), fmt="JPEG"):
    """A small valid image file's bytes."""
    from io import BytesIO

    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, fmt)
    return buf.getvalue()


def make_product(name="Smartphone", price="100000", ticket_price="30000", ticket_count=4, stock=50,
                 category="Gadgets", **extra):
    cat, _ = Category.objects.get_or_create(name=category)
    return Product.objects.create(name=name, category=cat, price=Decimal(price), ticket_price=Decimal(ticket_price),
                                  ticket_count=ticket_count, stock=stock, **extra)


def balance(user):
    user.wallet.refresh_from_db()
    return user.wallet.balance
