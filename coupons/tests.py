from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from core.testutils import balance, make_admin, make_customer, make_partner, make_product
from coupons import services
from coupons.models import Coupon
from orders import services as order_services
from orders.models import Order
from wallet.services import InsufficientBalance

User = get_user_model()
S = Coupon.Status


class PurchaseTests(TestCase):
    def setUp(self):
        self.phone = make_product("Smartphone", price="100000", ticket_price="30000", ticket_count=4, stock=10)
        self.laptop = make_product("Laptop", price="95000", ticket_price="30000", ticket_count=4)
        self.watch = make_product("Watch", price="40000", ticket_price="15000", ticket_count=5)
        self.alice = make_customer(1)
        self.bob = make_customer(2)

    def test_direct_purchase_pays_ticket_price_and_issues_coupons(self):
        order = services.purchase(self.alice, self.phone)
        self.assertEqual(order.source, Order.Source.DIRECT)
        self.assertIsNone(order.coupon)
        self.assertEqual(order.price_paid, Decimal("30000.00"))
        self.assertEqual(order.status, Order.Status.PLACED)
        self.assertIn("Customer 1", order.shipping_address)
        self.assertEqual(balance(self.alice), Decimal("70000.00"))
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.stock, 9)
        coupons = order.coupons.all()
        self.assertEqual(len(coupons), 4)
        for c in coupons:
            self.assertEqual((c.owner, c.ticket_count, c.price, c.status, c.recipient),
                             (self.alice, 4, Decimal("30000.00"), S.AVAILABLE, None))
            self.assertRegex(c.code, r"^DQ-[A-Z2-9]{4}-[A-Z2-9]{4}$")
        self.assertEqual(len({c.code for c in coupons}), 4)
        tx = self.alice.wallet.transactions.get(type="PURCHASE")
        self.assertEqual(tx.reference, f"order:{order.pk}")
        self.assertEqual(tx.amount, Decimal("-30000.00"))

    def test_ticket_count_decides_how_many_coupons(self):
        order = services.purchase(self.alice, self.watch)
        self.assertEqual(order.coupons.count(), 5)
        self.assertTrue(all(c.ticket_count == 5 and c.price == Decimal("15000") for c in order.coupons.all()))

    def test_buy_with_received_coupon(self):
        first = services.purchase(self.alice, self.phone)
        coupon = services.send_coupon(first.coupons.first(), self.alice, self.bob)
        order = services.purchase(self.bob, self.laptop, coupon=coupon)  # any product with the same tickets
        self.assertEqual(order.source, Order.Source.COUPON)
        self.assertEqual(order.coupon, coupon)
        self.assertEqual(order.price_paid, Decimal("30000.00"))
        self.assertEqual(balance(self.bob), Decimal("70000.00"))
        self.assertEqual(balance(self.alice), Decimal("70000.00"))  # the sharer earns nothing
        coupon.refresh_from_db()
        self.assertEqual(coupon.status, S.REDEEMED)
        self.assertIsNotNone(coupon.redeemed_at)
        self.assertEqual(coupon.current_order, order)
        # Bob now has 4 tickets of his own to share: the chain continues.
        self.assertEqual(Coupon.objects.filter(owner=self.bob, status=S.AVAILABLE).count(), 4)

    def test_coupon_only_fits_same_count_and_price(self):
        first = services.purchase(self.alice, self.phone)
        coupon = services.send_coupon(first.coupons.first(), self.alice, self.bob)
        with self.assertRaisesMessage(services.CouponError, "works only for 4-ticket products"):
            services.purchase(self.bob, self.watch, coupon=coupon)
        same_count_other_price = make_product("Tablet", price="60000", ticket_price="25000", ticket_count=4)
        with self.assertRaises(services.CouponError):
            services.purchase(self.bob, same_count_other_price, coupon=coupon)
        self.assertEqual(list(services.matching_products(coupon).order_by("name")), [self.laptop, self.phone])
        coupon.refresh_from_db()
        self.assertEqual(coupon.status, S.SENT)
        self.assertEqual(balance(self.bob), Decimal("100000.00"))

    def test_coupon_must_be_sent_to_the_buyer_and_unused(self):
        first = services.purchase(self.alice, self.phone)
        coupon = first.coupons.first()
        with self.assertRaises(services.CouponError):  # not sent to anybody yet
            services.purchase(self.bob, self.phone, coupon=coupon)
        services.send_coupon(coupon, self.alice, self.bob)
        carol = make_customer(3)
        with self.assertRaises(services.CouponError):  # sent to Bob, not Carol
            services.purchase(carol, self.phone, coupon=coupon)
        services.purchase(self.bob, self.phone, coupon=coupon)
        with self.assertRaises(services.CouponError):  # already used
            services.purchase(self.bob, self.phone, coupon=coupon)

    def test_insufficient_balance_rolls_everything_back(self):
        first = services.purchase(self.alice, self.phone)
        poor = make_customer(3, balance=Decimal("29999.99"))
        coupon = services.send_coupon(first.coupons.first(), self.alice, poor)
        with self.assertRaises(InsufficientBalance):
            services.purchase(poor, self.phone, coupon=coupon)
        self.assertFalse(Order.objects.filter(user=poor).exists())
        self.assertFalse(Coupon.objects.filter(owner=poor).exists())
        coupon.refresh_from_db()
        self.assertEqual(coupon.status, S.SENT)
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.stock, 9)

    def test_profile_must_be_complete(self):
        newbie = make_customer(4, complete_profile=False)
        with self.assertRaises(services.ProfileIncomplete):
            services.purchase(newbie, self.phone)

    def test_inactive_or_out_of_stock(self):
        self.phone.is_active = False
        self.phone.save()
        with self.assertRaisesMessage(services.CouponError, "not available"):
            services.purchase(self.alice, self.phone)
        empty = make_product("Empty", stock=0)
        with self.assertRaisesMessage(services.CouponError, "out of stock"):
            services.purchase(self.alice, empty)


class SharingTests(TestCase):
    def setUp(self):
        self.product = make_product()
        self.alice = make_customer(1)
        self.bob = make_customer(2)
        self.order = services.purchase(self.alice, self.product)
        self.coupons = list(self.order.coupons.all())

    def test_send_and_take_back(self):
        c = services.send_coupon(self.coupons[0], self.alice, self.bob)
        self.assertEqual((c.status, c.recipient), (S.SENT, self.bob))
        self.assertIsNotNone(c.sent_at)
        with self.assertRaisesMessage(services.CouponError, "already been sent"):
            services.send_coupon(c, self.alice, make_customer(3))
        c = services.revoke_coupon(c, by=self.alice)
        self.assertEqual((c.status, c.recipient, c.sent_at), (S.AVAILABLE, None, None))
        with self.assertRaises(services.CouponError):  # nothing to take back now
            services.revoke_coupon(c, by=self.alice)

    def test_only_owner_can_share_or_take_back(self):
        with self.assertRaises(services.CouponError):
            services.send_coupon(self.coupons[0], self.bob, self.bob)
        c = services.send_coupon(self.coupons[0], self.alice, self.bob)
        with self.assertRaises(services.CouponError):
            services.revoke_coupon(c, by=self.bob)

    def test_one_ticket_per_person_per_purchase(self):
        services.send_coupon(self.coupons[0], self.alice, self.bob)
        with self.assertRaisesMessage(services.CouponError, "already has a ticket from this purchase"):
            services.send_coupon(self.coupons[1], self.alice, self.bob)
        # A cancelled ticket frees the slot.
        services.cancel_coupon(self.coupons[0], by=make_admin())
        services.send_coupon(self.coupons[1], self.alice, self.bob)

    def test_keep_a_ticket_for_yourself(self):
        c = services.send_coupon(self.coupons[0], self.alice, self.alice)
        order = services.purchase(self.alice, self.product, coupon=c)
        self.assertEqual(order.source, Order.Source.COUPON)
        self.assertEqual(balance(self.alice), Decimal("40000.00"))

    def test_cannot_send_to_deactivated_user(self):
        self.bob.is_active = False
        self.bob.save()
        with self.assertRaisesMessage(services.CouponError, "deactivated"):
            services.send_coupon(self.coupons[0], self.alice, self.bob)

    def test_admin_assign_and_cancel(self):
        admin = make_admin()
        carol = make_customer(3)
        services.send_coupon(self.coupons[0], self.alice, self.bob)
        c = services.assign_coupon(self.coupons[0], carol, by=admin)  # move a sent ticket to someone else
        self.assertEqual((c.status, c.recipient), (S.SENT, carol))
        c = services.cancel_coupon(c, by=admin)
        self.assertEqual(c.status, S.CANCELLED)
        with self.assertRaises(services.CouponError):
            services.assign_coupon(c, self.bob, by=admin)
        with self.assertRaises(services.CouponError):  # customers cannot use admin actions
            services.cancel_coupon(self.coupons[1], by=self.alice)
        with self.assertRaises(services.CouponError):
            services.assign_coupon(self.coupons[1], self.bob, by=self.alice)

    def test_admin_can_take_back(self):
        services.send_coupon(self.coupons[0], self.alice, self.bob)
        c = services.revoke_coupon(self.coupons[0], by=make_admin())
        self.assertEqual(c.status, S.AVAILABLE)


class CancellationTests(TestCase):
    def setUp(self):
        self.product = make_product(stock=10)
        self.alice, self.bob, self.carol = make_customer(1), make_customer(2), make_customer(3)
        self.root = services.purchase(self.alice, self.product)
        self.ticket = services.send_coupon(self.root.coupons.first(), self.alice, self.bob)
        self.bob_order = services.purchase(self.bob, self.product, coupon=self.ticket)
        services.send_coupon(self.bob_order.coupons.first(), self.bob, self.carol)

    def test_cancel_refunds_cancels_unused_tickets_and_returns_used_ticket(self):
        order_services.change_status(self.bob_order, Order.Status.CANCELLED)
        self.assertEqual(balance(self.bob), Decimal("100000.00"))
        self.assertEqual(set(self.bob_order.coupons.values_list("status", flat=True)), {S.CANCELLED})
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.status, self.ticket.recipient, self.ticket.redeemed_at), (S.SENT, self.bob, None))
        # Bob can use the returned ticket again.
        again = services.purchase(self.bob, self.product, coupon=self.ticket)
        self.assertEqual(again.coupon, self.ticket)

    def test_cancelling_root_then_child_cancels_the_used_ticket(self):
        order_services.change_status(self.root, Order.Status.CANCELLED)
        # Bob's order stays; its ticket is already used so it is left alone.
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, S.REDEEMED)
        self.assertEqual(set(self.root.coupons.exclude(pk=self.ticket.pk).values_list("status", flat=True)),
                         {S.CANCELLED})
        order_services.change_status(self.bob_order, Order.Status.CANCELLED)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, S.CANCELLED)  # its purchase was cancelled, so it doesn't come back

    def test_delivered_orders_keep_tickets(self):
        order_services.change_status(self.root, Order.Status.SHIPPED, partner=make_partner())
        order_services.change_status(self.root, Order.Status.DELIVERED)
        self.assertEqual(self.root.coupons.filter(status=S.CANCELLED).count(), 0)


class CustomerTicketPageTests(TestCase):
    def setUp(self):
        self.product = make_product()
        self.other = make_product("Laptop", price="95000")
        self.watch = make_product("Watch", price="40000", ticket_price="15000", ticket_count=5)
        self.alice = make_customer(1)
        self.bob = make_customer(2)
        self.order = services.purchase(self.alice, self.product)
        self.coupons = list(self.order.coupons.all())
        self.client.force_login(self.alice)

    def _send(self, coupon, **data):
        payload = {f"{coupon.code}-{k}": v for k, v in data.items()}
        return self.client.post(reverse("coupons:send", args=[coupon.code]), payload, follow=True)

    def test_share_page_lists_all_tickets(self):
        resp = self.client.get(reverse("coupons:share", args=[self.order.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["n_available"], 4)
        for c in self.coupons:
            self.assertContains(resp, c.code)

    def test_share_page_only_for_own_orders(self):
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("coupons:share", args=[self.order.pk])).status_code, 404)
        resp = self.client.post(reverse("coupons:send", args=[self.coupons[0].code]),
                                {f"{self.coupons[0].code}-mode": "self"})
        self.assertEqual(resp.status_code, 404)

    def test_send_to_existing_user_by_email_or_phone(self):
        resp = self._send(self.coupons[0], mode="existing", identifier="C2@TEST.COM")
        self.assertContains(resp, "sent to Customer 2")
        self._send(self.coupons[1], mode="existing", identifier=make_customer(3).phone)
        self.assertEqual(Coupon.objects.filter(status=S.SENT).count(), 2)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(self.coupons[0].code, mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ["c2@test.com"])

    def test_send_to_unknown_user_shows_error(self):
        resp = self._send(self.coupons[0], mode="existing", identifier="ghost@test.com")
        self.assertContains(resp, "No Dealquest account uses that email")
        self.assertEqual(Coupon.objects.get(pk=self.coupons[0].pk).status, S.AVAILABLE)

    def test_send_to_new_user_creates_account_with_password(self):
        resp = self._send(self.coupons[0], mode="new", full_name="Divya K", email="Divya@Example.com",
                          phone_0="AE", phone_1="+971 50 123 4567", password="Mango-Tree-42")
        self.assertContains(resp, "We created their account with the password you set")
        divya = User.objects.get(email="divya@example.com")
        self.assertEqual((divya.phone_country, divya.country_code, divya.phone), ("AE", "+971", "501234567"))
        self.assertEqual(divya.profile.full_name, "Divya K")
        self.assertTrue(divya.check_password("Mango-Tree-42"))
        self.assertEqual(Coupon.objects.get(pk=self.coupons[0].pk).recipient, divya)
        body = mail.outbox[0].body
        self.assertIn("/accounts/reset/", body)
        self.assertIn("password Customer 1 set for you", body)
        link = next(line for line in body.splitlines() if "/accounts/reset/" in line)
        path = link.split("testserver", 1)[1]
        resp = self.client.get(path, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context["validlink"])  # they can also choose their own password
        self.assertTrue(self.client.login(email="divya@example.com", password="Mango-Tree-42"))

    def test_new_user_validation(self):
        resp = self._send(self.coupons[0], mode="new", full_name="", email="c2@test.com", phone_0="IN",
                          phone_1="123", password="")
        self.assertContains(resp, "was not sent")
        self.assertContains(resp, "Mobile numbers in India have 10 digits")
        self.assertContains(resp, "Set a password for their account")
        self.assertContains(resp, "This email already has an account")
        self.assertContains(resp, "Enter their full name")
        slot = next(s for s in resp.context["slots"] if s["coupon"] == self.coupons[0])
        self.assertIn("phone", slot["form"].errors)
        self.assertEqual(User.objects.count(), 2)

    def test_keep_for_myself_and_take_back(self):
        resp = self._send(self.coupons[0], mode="self")
        self.assertContains(resp, "is in your own Cart")
        self.assertEqual(len(mail.outbox), 0)
        resp = self.client.post(reverse("coupons:revoke", args=[self.coupons[0].code]), follow=True)
        self.assertContains(resp, "taken back")
        self.assertEqual(Coupon.objects.get(pk=self.coupons[0].pk).status, S.AVAILABLE)

    def test_duplicate_recipient_message(self):
        self._send(self.coupons[0], mode="existing", identifier="c2@test.com")
        resp = self._send(self.coupons[1], mode="existing", identifier="c2@test.com")
        self.assertContains(resp, "already has a ticket from this purchase")

    def test_my_tickets_page(self):
        services.send_coupon(self.coupons[0], self.alice, self.bob)
        resp = self.client.get(reverse("coupons:mine"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["totals"], {"available": 3, "sent": 1, "used": 0})
        row = resp.context["page_obj"][0]
        self.assertEqual((row.n_total, row.n_available, row.n_sent), (4, 3, 1))

    def test_cart_shows_received_tickets_and_links_to_matching_products(self):
        coupon = services.send_coupon(self.coupons[0], self.alice, self.bob)
        self.client.force_login(self.bob)
        resp = self.client.get(reverse("coupons:cart"))
        self.assertContains(resp, coupon.code)
        self.assertEqual(resp.context["cards"][0]["n_products"], 2)
        self.assertContains(resp, coupon.get_absolute_url())
        # Clicking the coupon lists only the products it can buy (same ticket count and price).
        resp = self.client.get(coupon.get_absolute_url())
        names = {p.name for p in resp.context["page_obj"]}
        self.assertEqual(names, {"Smartphone", "Laptop"})
        self.assertEqual(resp.context["coupon"], coupon)
        # Cart badge in the navbar
        self.assertEqual(resp.context["nav_cart_count"], 1)

    def test_buy_with_coupon_through_the_site(self):
        coupon = services.send_coupon(self.coupons[0], self.alice, self.bob)
        self.client.force_login(self.bob)
        resp = self.client.get(self.other.get_absolute_url() + f"?coupon={coupon.code}")
        self.assertEqual(resp.context["coupon"], coupon)
        resp = self.client.post(reverse("catalog:buy", args=[self.other.slug]), {"coupon": coupon.code})
        order = Order.objects.get(user=self.bob)
        self.assertRedirects(resp, reverse("coupons:share", args=[order.pk]))
        self.assertEqual((order.source, order.coupon, order.product), (Order.Source.COUPON, coupon, self.other))
        resp = self.client.get(reverse("coupons:cart"))
        self.assertEqual(resp.context["cards"], [])
        self.assertEqual(len(resp.context["used"]), 1)

    def test_coupon_not_applied_to_a_product_it_does_not_fit(self):
        coupon = services.send_coupon(self.coupons[0], self.alice, self.bob)
        self.client.force_login(self.bob)
        resp = self.client.get(self.watch.get_absolute_url() + f"?coupon={coupon.code}")
        self.assertIsNone(resp.context["coupon"])
        resp = self.client.post(reverse("catalog:buy", args=[self.watch.slug]), {"coupon": coupon.code}, follow=True)
        self.assertContains(resp, "works only for 4-ticket products")
        self.assertFalse(Order.objects.filter(user=self.bob).exists())

    def test_someone_elses_coupon_is_ignored(self):
        coupon = services.send_coupon(self.coupons[0], self.alice, self.bob)
        carol = make_customer(3)
        self.client.force_login(carol)
        resp = self.client.get(f"/?coupon={coupon.code}&sort=newest", follow=True)
        self.assertEqual(resp.redirect_chain, [("/?sort=newest", 302)])  # the bad code is dropped
        self.assertIsNone(resp.context["coupon"])
        self.assertContains(resp, "it may already be used")
        resp = self.client.post(reverse("catalog:buy", args=[self.product.slug]), {"coupon": coupon.code}, follow=True)
        self.assertContains(resp, "available to you any more")
        self.assertFalse(Order.objects.filter(user=carol).exists())

    def test_pages_need_login(self):
        self.client.logout()
        for url in (reverse("coupons:mine"), reverse("coupons:cart"), reverse("coupons:share", args=[self.order.pk])):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302)
            self.assertIn(reverse("accounts:login"), resp["Location"])


class ChainTests(TestCase):
    def test_tree_goes_several_levels_deep(self):
        product = make_product(stock=100)
        users = [make_customer(i) for i in range(1, 8)]
        root = services.purchase(users[0], product)
        level1 = []
        for coupon, user in zip(root.coupons.all(), users[1:5]):
            services.send_coupon(coupon, users[0], user)
            level1.append(services.purchase(user, product, coupon=Coupon.objects.get(pk=coupon.pk)))
        c = services.send_coupon(level1[0].coupons.first(), users[1], users[5])
        level2 = services.purchase(users[5], product, coupon=c)
        c = services.send_coupon(level2.coupons.first(), users[5], users[6])
        level3 = services.purchase(users[6], product, coupon=c)
        self.assertEqual(level3.coupon.source_order.coupon.source_order.coupon.source_order, root)
        self.assertEqual(Order.objects.count(), 7)
        self.assertEqual(Coupon.objects.count(), 28)
        self.assertEqual(Coupon.objects.filter(status=S.REDEEMED).count(), 6)
        # Everyone paid the same ticket price and nobody received money from someone else's purchase.
        for user in users:
            self.assertEqual(balance(user), Decimal("70000.00"))
