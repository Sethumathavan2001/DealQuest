from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.db.models import Sum
from django.test import TestCase, override_settings
from django.urls import reverse

from catalog.models import Product
from core.templatetags.dq import format_money, indian_grouping
from core.testutils import balance, make_customer, make_product
from coupons.models import Coupon
from orders.models import Order
from wallet.models import Wallet


class MoneyFormatTests(TestCase):
    def test_indian_grouping(self):
        self.assertEqual(indian_grouping("100000"), "1,00,000")
        self.assertEqual(indian_grouping("12345678"), "1,23,45,678")
        self.assertEqual(indian_grouping("999"), "999")
        self.assertEqual(format_money(Decimal("30000")), "₹30,000.00")


class HomeTicketListTests(TestCase):
    def setUp(self):
        self.phone = make_product("Smartphone", price="100000", ticket_price="30000", ticket_count=4,
                                  is_featured=True)
        self.laptop = make_product("Laptop", price="95000", ticket_price="30000", ticket_count=4, category="Computers")
        self.watch = make_product("Watch", price="40000", ticket_price="15000", ticket_count=5)
        self.sofa = make_product("Sofa", price="60000", ticket_price="20000", ticket_count=7)
        self.hidden = make_product("Hidden", is_active=False)

    def test_home_lists_every_active_ticket_offer(self):
        resp = self.client.get(reverse("core:home"))
        self.assertEqual(resp.status_code, 200)
        names = [p.name for p in resp.context["page_obj"]]
        self.assertEqual(set(names), {"Smartphone", "Laptop", "Watch", "Sofa"})
        self.assertEqual(names[0], "Smartphone")  # featured first
        self.assertContains(resp, "₹30,000")
        self.assertContains(resp, "₹1,00,000")  # original price, crossed out
        self.assertContains(resp, "4 tickets")
        self.assertEqual(dict(resp.context["counts"]), {4: 2, 5: 1, 6: 0, 7: 1, 8: 0})

    def test_filter_by_ticket_count(self):
        resp = self.client.get(reverse("core:home"), {"count": "4"})
        self.assertEqual({p.name for p in resp.context["page_obj"]}, {"Smartphone", "Laptop"})
        resp = self.client.get(reverse("core:home"), {"count": "8"})
        self.assertEqual(resp.context["page_obj"].paginator.count, 0)

    def test_search_category_and_sort(self):
        resp = self.client.get(reverse("core:home"), {"q": "lap"})
        self.assertEqual([p.name for p in resp.context["page_obj"]], ["Laptop"])
        resp = self.client.get(reverse("core:home"), {"category": "computers"})
        self.assertEqual([p.name for p in resp.context["page_obj"]], ["Laptop"])
        resp = self.client.get(reverse("core:home"), {"category": "nope"})
        self.assertEqual(resp.context["page_obj"].paginator.count, 4)
        resp = self.client.get(reverse("core:home"), {"sort": "price_asc"})
        prices = [p.ticket_price for p in resp.context["page_obj"]]
        self.assertEqual(prices, sorted(prices))
        resp = self.client.get(reverse("core:home"), {"sort": "saving"})
        self.assertEqual(resp.context["page_obj"][0].name, "Smartphone")  # saves ₹70,000
        resp = self.client.get(reverse("core:home"), {"sort": "bogus"})
        self.assertEqual(resp.context["sort"], "featured")

    def test_paginates(self):
        for i in range(10):
            make_product(f"Extra {i}")
        resp = self.client.get(reverse("core:home"))
        self.assertEqual(len(resp.context["page_obj"]), 12)
        resp = self.client.get(reverse("core:home"), {"page": 2})
        self.assertEqual(len(resp.context["page_obj"]), 2)

    def test_inactive_product_page_is_404(self):
        self.assertEqual(self.client.get(self.hidden.get_absolute_url()).status_code, 404)

    def test_product_page_shows_offer_and_related(self):
        resp = self.client.get(self.phone.get_absolute_url())
        self.assertContains(resp, "₹30,000")
        self.assertContains(resp, "Log in to buy")
        self.assertEqual(list(resp.context["related"]), [self.laptop])

    def test_coupon_link_for_anonymous_user_is_dropped(self):
        resp = self.client.get(reverse("core:home"), {"coupon": "DQ-AAAA-BBBB"})
        self.assertRedirects(resp, reverse("core:home"))


class BuyViewTests(TestCase):
    def setUp(self):
        self.product = make_product(stock=3)
        self.alice = make_customer(1)

    def test_buy_redirects_to_share_page(self):
        self.client.force_login(self.alice)
        resp = self.client.post(reverse("catalog:buy", args=[self.product.slug]), follow=True)
        order = Order.objects.get()
        self.assertRedirects(resp, reverse("coupons:share", args=[order.pk]))
        self.assertContains(resp, "You received 4 tickets")
        self.assertEqual(balance(self.alice), Decimal("70000.00"))
        self.assertEqual(Coupon.objects.filter(owner=self.alice).count(), 4)

    def test_insufficient_balance_message(self):
        poor = make_customer(3, balance=Decimal("5"))
        self.client.force_login(poor)
        resp = self.client.get(self.product.get_absolute_url())
        self.assertFalse(resp.context["can_afford"])
        self.assertContains(resp, "Insufficient balance, ask admin to add funds")
        resp = self.client.post(reverse("catalog:buy", args=[self.product.slug]), follow=True)
        self.assertContains(resp, "Insufficient balance, ask admin to add funds")
        self.assertFalse(Order.objects.exists())

    def test_incomplete_profile_redirects_to_profile_then_back(self):
        newbie = make_customer(4, complete_profile=False)
        self.client.force_login(newbie)
        resp = self.client.post(reverse("catalog:buy", args=[self.product.slug]))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp["Location"].startswith(reverse("accounts:profile") + "?next="))
        self.assertFalse(Order.objects.exists())
        resp = self.client.post(reverse("accounts:profile"), {
            "full_name": "New Person", "phone_0": "IN", "phone_1": newbie.phone, "address": "1 Lane", "city": "Delhi", "pincode": "110001",
            "next": self.product.get_absolute_url()})
        self.assertRedirects(resp, self.product.get_absolute_url())

    def test_buy_requires_login_and_post(self):
        resp = self.client.post(reverse("catalog:buy", args=[self.product.slug]))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), resp["Location"])
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(reverse("catalog:buy", args=[self.product.slug])).status_code, 405)

    def test_out_of_stock(self):
        Product.objects.filter(pk=self.product.pk).update(stock=0)
        self.client.force_login(self.alice)
        resp = self.client.post(reverse("catalog:buy", args=[self.product.slug]), follow=True)
        self.assertContains(resp, "out of stock")

    @override_settings(DEBUG=False)
    def test_custom_404(self):
        resp = self.client.get("/products/does-not-exist/")
        self.assertEqual(resp.status_code, 404)
        self.assertContains(resp, "We couldn't find that page", status_code=404)


class SeedDemoTests(TestCase):
    def test_seed_demo_builds_a_ticket_chain(self):
        call_command("seed_demo", "--no-images", stdout=StringIO())
        self.assertEqual(Product.objects.count(), 13)
        self.assertEqual(set(Product.objects.values_list("ticket_count", flat=True)), {4, 5, 6, 7, 8})
        self.assertEqual(set(Coupon.objects.values_list("status", flat=True)),
                         {"AVAILABLE", "SENT", "REDEEMED", "CANCELLED"})
        self.assertEqual(set(Order.objects.values_list("status", flat=True)),
                         {"PLACED", "SHIPPED", "DELIVERED", "CANCELLED"})
        # A level-3 order exists: bought with a ticket from an order that was itself bought with a ticket.
        self.assertTrue(Order.objects.filter(coupon__source_order__coupon__isnull=False).exists())
        self.assertTrue(self.client.login(email="admin@dealquest.test", password="admin123"))
        self.assertTrue(self.client.login(email="customer1@dealquest.test", password="customer123"))
        for w in Wallet.objects.all():
            self.assertEqual(w.balance, w.transactions.aggregate(s=Sum("amount"))["s"] or 0)
        out = StringIO()
        call_command("seed_demo", stdout=out)  # second run is a no-op
        self.assertIn("already exists", out.getvalue())
