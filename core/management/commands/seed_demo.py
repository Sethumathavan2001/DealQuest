"""
Load demo data: admin, 10 customers with wallet balances, categories, 13 ticket products
(with the illustrations in core/seed_images), a ticket chain several levels deep,
orders in every status and withdrawal requests.

    python manage.py seed_demo           # only if the database has no demo admin yet
    python manage.py seed_demo --reset   # wipe the database first
"""
import random
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files import File
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from catalog.models import Category, Product
from core.demo_product_details import DETAILS
from coupons import services as coupons
from coupons.models import Coupon
from orders import services as orders
from orders.models import Order
from wallet import services as wallet
from wallet.models import PaymentMethod, WalletTransaction

User = get_user_model()
T = WalletTransaction.Type
IMAGES = Path(__file__).resolve().parents[2] / "seed_images"

ADMIN_EMAIL, ADMIN_PASSWORD = "admin@dealquest.test", "admin123"
CUSTOMER_PASSWORD = "customer123"
DELIVERY_PASSWORD = "delivery123"
DELIVERY_PARTNERS = [("Ravi Kumar", "9876500101"), ("Suresh Babu", "9876500102")]

CUSTOMERS = [
    ("Aarav Sharma", "Mumbai", "400001"), ("Diya Patel", "Ahmedabad", "380001"),
    ("Vihaan Reddy", "Hyderabad", "500001"), ("Ananya Iyer", "Chennai", "600001"),
    ("Kabir Singh", "Delhi", "110001"), ("Isha Nair", "Kochi", "682001"),
    ("Arjun Mehta", "Pune", "411001"), ("Meera Joshi", "Jaipur", "302001"),
    ("Rohan Das", "Kolkata", "700001"), ("Saanvi Gupta", "Bengaluru", "560001"),
]

# name, category, original price, ticket price, ticket count, stock, featured, image key, description
PRODUCTS = [
    ("Nova X Pro Smartphone", "Mobiles & Laptops", 100000, 30000, 4, 40, True, "smartphone",
     "6.7\" 120Hz OLED, 256 GB storage, triple 50 MP camera and all-day battery."),
    ("AeroBook 14 Laptop", "Mobiles & Laptops", 95000, 30000, 4, 30, True, "laptop",
     "14\" 2.8K display, 16 GB RAM, 1 TB SSD and an aluminium body that weighs just 1.2 kg."),
    ("Vision 55\" 4K Smart TV", "TV & Audio", 90000, 30000, 4, 25, True, "tv",
     "55-inch 4K HDR panel, Dolby Audio and every streaming app built in."),
    ("Pulse ANC Headphones", "TV & Audio", 45000, 15000, 5, 60, True, "headphones",
     "Adaptive noise cancelling, 40-hour battery and plush memory-foam cushions."),
    ("Orbit Smartwatch", "Wearables & Cameras", 40000, 15000, 5, 50, False, "smartwatch",
     "AMOLED display, heart-rate, SpO2, GPS and 7-day battery."),
    ("SnapShot M50 Mirrorless Camera", "Wearables & Cameras", 50000, 15000, 5, 20, False, "camera",
     "24 MP sensor, 4K video and a 15–45 mm kit lens."),
    ("FreshCare 8kg Washing Machine", "Home Appliances", 32000, 10000, 6, 35, True, "washing-machine",
     "Front-load inverter motor, 14 wash programs and steam hygiene."),
    ("ChillMax 340L Refrigerator", "Home Appliances", 35000, 10000, 6, 30, False, "refrigerator",
     "Frost-free double door with convertible freezer and digital inverter."),
    ("Urban Glide E-Scooter", "Mobility", 70000, 20000, 7, 15, True, "e-scooter",
     "Foldable electric scooter, 35 km range and front + rear braking."),
    ("Lounge 3-Seater Sofa", "Home & Furniture", 60000, 20000, 7, 12, False, "sofa",
     "Solid wood frame, high-density foam and stain-resistant fabric."),
    ("Comfort Recliner Chair", "Home & Furniture", 18000, 5000, 8, 40, False, "recliner",
     "Push-back recliner with footrest and soft-touch upholstery."),
    ("TrailRider 21-Speed Bicycle", "Mobility", 16000, 5000, 8, 45, False, "bicycle",
     "Alloy frame, 21-speed gears and dual disc brakes."),
    ("PlayBox Pro Wireless Controller", "TV & Audio", 20000, 5000, 8, 80, False, "game-controller",
     "Low-latency wireless controller with haptics and 30-hour battery."),
]


def demo_proof_image(request, amount):
    """A small fake 'payment successful' screenshot, so the review screen has something to show."""
    img = Image.new("RGB", (360, 640), (246, 248, 252))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 360, 120], fill=(26, 115, 232))
    d.ellipse([150, 150, 210, 210], fill=(30, 170, 90))
    d.line([(165, 182), (177, 194), (197, 168)], fill="white", width=6)
    lines = [("Payment successful", 240), (f"Rs {amount:,}", 285), ("to Dealquest Demo", 330),
             (f"Note: {request.payment_note}", 380), ("UPI transaction ID", 440), ("4123 4567 8901", 470),
             ("DEMO SCREENSHOT", 560)]
    for text, y in lines:
        d.text((180, y), text, fill=(40, 40, 60), anchor="mm")
    buf = BytesIO()
    img.save(buf, "PNG")
    return ContentFile(buf.getvalue(), name="payment.png")


def demo_delivery_photo(order):
    """A drawn 'parcel at the door' picture, standing in for the photo a delivery partner takes."""
    img = Image.new("RGB", (800, 600), (214, 226, 232))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 430, 800, 600], fill=(170, 150, 130))           # floor
    d.rectangle([470, 60, 700, 430], fill=(120, 82, 54))            # door
    d.ellipse([660, 240, 676, 256], fill=(230, 200, 90))            # door knob
    d.rectangle([230, 290, 430, 440], fill=(196, 150, 96))          # parcel
    d.rectangle([320, 290, 340, 440], fill=(160, 118, 70))          # tape
    d.rectangle([250, 320, 330, 350], fill=(245, 245, 240))         # label
    d.text((290, 335), f"#{order.pk}", fill=(40, 40, 40), anchor="mm")
    d.text((400, 520), "DEMO DELIVERY PHOTO", fill=(60, 50, 40), anchor="mm")
    buf = BytesIO()
    img.save(buf, "JPEG", quality=80)
    return ContentFile(buf.getvalue(), name="delivery.jpg")


class Command(BaseCommand):
    help = "Load demo data (admin, customers, ticket products, a ticket chain, orders, withdrawals)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete ALL existing data first.")
        parser.add_argument("--no-images", action="store_true", help="Skip product images.")

    def handle(self, *args, **opts):
        if opts["reset"]:
            self.stdout.write("Flushing database…")
            call_command("flush", interactive=False, verbosity=0)
        elif User.objects.filter(email=ADMIN_EMAIL).exists():
            self.stdout.write(self.style.WARNING(
                "Demo data already exists. Run `python manage.py seed_demo --reset` to start over."))
            return
        random.seed(7)
        with transaction.atomic():
            self._seed(images=not opts["no_images"])
        self.stdout.write(self.style.SUCCESS("\nDemo data loaded."))
        self.stdout.write(f"  Admin:     {ADMIN_EMAIL} / {ADMIN_PASSWORD}   ->  /panel/")
        self.stdout.write(f"  Customers: customer1@dealquest.test … customer10@dealquest.test / {CUSTOMER_PASSWORD}")
        self.stdout.write(f"  Delivery:  delivery1@dealquest.test, delivery2@dealquest.test / {DELIVERY_PASSWORD}"
                          "   ->  /delivery/login/")

    def _seed(self, images):
        admin = User.objects.create_superuser(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, phone="9000000000")
        admin.profile.full_name = "Dealquest Admin"
        admin.profile.save()

        c = []
        for i, (name, city, pin) in enumerate(CUSTOMERS, start=1):
            user = User.objects.create_user(email=f"customer{i}@dealquest.test", password=CUSTOMER_PASSWORD,
                                            phone=f"98765{i:05d}")
            p = user.profile
            p.full_name, p.city, p.pincode = name, city, pin
            p.address = f"{random.randint(1, 250)}, {random.choice(['MG Road', 'Park Street', 'Lake View', 'Ring Road'])}"
            p.save()
            wallet.credit(user, random.choice([150000, 200000, 250000]), T.ADMIN_CREDIT,
                          note="Welcome credit (demo)", by=admin)
            c.append(user)
        self.stdout.write(f"  - admin + {len(c)} customers with wallet balances")

        partners = []
        for i, (name, phone) in enumerate(DELIVERY_PARTNERS, start=1):
            partner = User.objects.create_user(email=f"delivery{i}@dealquest.test", password=DELIVERY_PASSWORD,
                                               phone=phone, role=User.Role.DELIVERY)
            partner.profile.full_name = name
            partner.profile.save()
            partners.append(partner)
        self.stdout.write(f"  - {len(partners)} delivery partners")

        cats, products = {}, {}
        for name, cat, price, ticket, count, stock, featured, image, desc in PRODUCTS:
            category = cats.get(cat) or cats.setdefault(cat, Category.objects.create(name=cat))
            long_desc, specs = DETAILS.get(image, (desc, ""))
            product = Product(name=name, category=category, price=Decimal(price), ticket_price=Decimal(ticket),
                              ticket_count=count, stock=stock, is_featured=featured, description=long_desc,
                              specs=specs, created_by=admin)
            if images and (IMAGES / f"{image}.png").exists():
                with open(IMAGES / f"{image}.png", "rb") as fh:
                    product.image.save(f"{image}.png", File(fh), save=False)
            product.save()
            products[image] = product
        self.stdout.write(f"  - {len(cats)} categories, {len(products)} ticket products")

        P = products

        def give(order, *recipients):
            """Send the next unshared tickets of `order` to each recipient."""
            free = list(order.coupons.filter(status=Coupon.Status.AVAILABLE))
            return [coupons.send_coupon(free[i], order.user, r) for i, r in enumerate(recipients)]

        # Chain 1 (4 tickets at ₹30,000): Aarav buys directly and shares all 4 tickets.
        root = coupons.purchase(c[0], P["smartphone"])
        t = give(root, c[1], c[2], c[3], c[4])
        o_diya = coupons.purchase(c[1], P["laptop"], coupon=t[0])       # Diya uses hers on a laptop
        o_vihaan = coupons.purchase(c[2], P["tv"], coupon=t[1])        # Vihaan picks the TV
        t2 = give(o_diya, c[5], c[6])                                   # Diya shares 2 of her 4
        o_isha = coupons.purchase(c[5], P["smartphone"], coupon=t2[0])  # level 3
        give(o_isha, c[7], c[0])
        give(o_vihaan, c[2])                                            # Vihaan keeps one for himself
        # Ananya (t[2]) and Kabir (t[3]) still have tickets waiting in their carts.

        # Chain 2 (5 tickets at ₹15,000)
        o_saanvi = coupons.purchase(c[9], P["headphones"])
        t3 = give(o_saanvi, c[8], c[3], c[6])
        o_rohan = coupons.purchase(c[8], P["smartwatch"], coupon=t3[0])
        coupons.purchase(c[3], P["camera"], coupon=t3[1])
        give(o_rohan, c[9])

        # Direct purchases in other ticket tiers
        o_wm = coupons.purchase(c[4], P["washing-machine"])
        give(o_wm, c[1], c[8])
        coupons.purchase(c[6], P["e-scooter"])
        o_bike = coupons.purchase(c[7], P["bicycle"])
        t4 = give(o_bike, c[0], c[2])
        coupons.purchase(c[0], P["game-controller"], coupon=t4[0])
        coupons.purchase(c[9], P["recliner"])

        # Spread orders over the last two weeks and move some through delivery:
        # 4 delivered by a partner (with a delivery photo), 4 out for delivery, the rest waiting in Delivery → To ship.
        now = timezone.now()
        all_orders = list(Order.objects.order_by("id"))
        notes = ["Handed to the customer", "Received by family member", "Left with the security guard",
                 "Handed to the customer"]
        for i, order in enumerate(all_orders):
            created = now - timedelta(days=13 - i * 13 // len(all_orders), hours=random.randint(0, 10))
            Order.objects.filter(pk=order.pk).update(created_at=created)
            if i >= 8:
                continue
            partner = partners[i % len(partners)]
            orders.change_status(order, Order.Status.SHIPPED, by=admin, partner=partner)
            stamps = {"shipped_at": min(created + timedelta(days=1), now)}
            if i < 4:
                orders.confirm_delivery(order, partner, demo_delivery_photo(order), note=notes[i])
                stamps["delivered_at"] = min(created + timedelta(days=2), now)
            Order.objects.filter(pk=order.pk).update(**stamps)
        # One cancellation: the refund goes back to the wallet and the coupon returns to the buyer's cart.
        orders.change_status(Order.objects.get(user=c[0], product=P["game-controller"]), Order.Status.CANCELLED,
                             by=admin)
        n_coupons = Coupon.objects.count()
        self.stdout.write(f"  - {len(all_orders)} orders (1 cancelled) and {n_coupons} tickets in a 3-level chain")

        w1 = wallet.request_withdrawal(c[9], 1500, "UPI ID: saanvi@okbank")
        wallet.request_withdrawal(c[8], 2000, "\n".join(["Bank transfer", "Name: Rohan Das", "A/C: 123456789012",
                                                          "IFSC: SBIN0001234", "Bank: State Bank of India"]))
        wallet.approve_withdrawal(w1, by=admin, note="Paid via UPI (demo)")
        w3 = wallet.request_withdrawal(c[1], 500, "UPI ID: diya@wrong")
        wallet.reject_withdrawal(w3, by=admin, note="UPI ID not found")
        self.stdout.write("  - withdrawals: 1 pending, 1 approved, 1 rejected")

        # The admin's payment details, and add-money requests in each state.
        gpay = PaymentMethod.objects.create(
            label="Google Pay (demo)", kind=PaymentMethod.Kind.UPI, sort_order=1,
            details="\n".join(["GPay / PhonePe number: 90000 00000", "UPI ID: dealquest-demo@okaxis",
                               "Name: Dealquest Demo"]),
            instructions="Demo details. Replace them with your real ones in Payment details.")
        PaymentMethod.objects.create(
            label="Bank transfer (demo)", kind=PaymentMethod.Kind.BANK, sort_order=2,
            details="\n".join(["Account name: Dealquest Demo", "Account number: 000011112222",
                               "IFSC: DEMO0000001", "Bank: Demo Bank"]))
        approved = wallet.create_topup(c[2], 25000)
        wallet.submit_topup_proof(approved, c[2], demo_proof_image(approved, 25000), "412345678901", gpay)
        wallet.approve_topup(approved, by=admin, note="Received in GPay")
        review = wallet.create_topup(c[3], 30000)
        wallet.submit_topup_proof(review, c[3], demo_proof_image(review, 30000), "498765432109", gpay)
        wallet.create_topup(c[4], 10000)  # still waiting for the customer to pay and upload proof
        self.stdout.write("  - payment details + add-money requests: 1 approved, 1 to review, 1 waiting for proof")
