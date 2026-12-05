from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.testutils import balance, make_admin, make_customer, make_partner, make_product
from coupons import services as coupon_services
from coupons.models import Coupon
from orders import services as order_services
from orders.models import Order
from wallet import services as wallet_services
from wallet.models import WalletTransaction, WithdrawalRequest

User = get_user_model()
S = Coupon.Status

PANEL_URLS = [
    "panel:dashboard", "panel:product_list", "panel:product_add", "panel:category_list", "panel:coupon_list",
    "panel:order_list", "panel:user_list", "panel:transaction_list", "panel:withdrawal_list",
]


class PanelAccessTests(TestCase):
    def setUp(self):
        self.customer = make_customer(1)
        self.admin = make_admin()

    def test_anonymous_redirected_to_login(self):
        for name in PANEL_URLS:
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 302, name)
            self.assertIn(reverse("accounts:login"), resp["Location"])

    def test_customer_forbidden(self):
        self.client.force_login(self.customer)
        for name in PANEL_URLS:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_customer_cannot_post_admin_actions(self):
        order = coupon_services.purchase(self.customer, make_product())
        self.client.force_login(self.customer)
        resp = self.client.post(reverse("panel:wallet_adjust", args=[self.customer.pk, "credit"]),
                                {"credit-amount": "1000", "credit-note": "free money"})
        self.assertEqual(resp.status_code, 403)
        code = order.coupons.first().code
        self.assertEqual(self.client.post(reverse("panel:coupon_action", args=[code, "cancel"])).status_code, 403)
        self.assertEqual(self.client.post(reverse("panel:order_status", args=[order.pk]),
                                          {"status": "CANCELLED"}).status_code, 403)
        self.assertEqual(balance(self.customer), Decimal("70000.00"))

    def test_admin_can_open_every_page(self):
        product = make_product()
        order = coupon_services.purchase(self.customer, product)
        wallet_services.request_withdrawal(self.customer, 10, "UPI: c1@upi")
        self.client.force_login(self.admin)
        for name in PANEL_URLS:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        for url in (reverse("panel:user_detail", args=[self.customer.pk]),
                    reverse("panel:order_detail", args=[order.pk]),
                    reverse("panel:coupon_detail", args=[order.coupons.first().code]),
                    reverse("panel:product_edit", args=[product.pk])):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_inactive_staff_forbidden(self):
        self.admin.is_active = False
        self.admin.save()
        self.client.force_login(self.admin)
        self.assertNotEqual(self.client.get(reverse("panel:dashboard")).status_code, 200)


class PanelTicketTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.alice, self.bob, self.carol = make_customer(1), make_customer(2), make_customer(3)
        self.product = make_product()
        self.root = coupon_services.purchase(self.alice, self.product)
        self.coupons = list(self.root.coupons.all())
        self.client.force_login(self.admin)

    def _action(self, coupon, action, **data):
        return self.client.post(reverse("panel:coupon_action", args=[coupon.code, action]), data, follow=True)

    def test_list_filters(self):
        coupon_services.send_coupon(self.coupons[0], self.alice, self.bob)
        url = reverse("panel:coupon_list")
        resp = self.client.get(url)
        self.assertEqual(resp.context["page_obj"].paginator.count, 4)
        self.assertIn(("SENT", S.SENT.label, 1), resp.context["statuses"])
        self.assertEqual(self.client.get(url, {"status": "SENT"}).context["page_obj"].paginator.count, 1)
        self.assertEqual(self.client.get(url, {"q": "c2@"}).context["page_obj"].paginator.count, 1)
        self.assertEqual(self.client.get(url, {"q": self.coupons[1].code}).context["page_obj"].paginator.count, 1)
        self.assertEqual(self.client.get(url, {"count": "5"}).context["page_obj"].paginator.count, 0)

    def test_assign_take_back_and_cancel(self):
        resp = self._action(self.coupons[0], "assign", identifier=self.bob.phone)
        self.assertContains(resp, "given to c2@test.com")
        c = Coupon.objects.get(pk=self.coupons[0].pk)
        self.assertEqual((c.status, c.recipient), (S.SENT, self.bob))
        resp = self._action(c, "assign", identifier="c3@test.com")  # move it to someone else
        self.assertEqual(Coupon.objects.get(pk=c.pk).recipient, self.carol)
        resp = self._action(c, "take-back")
        self.assertContains(resp, "taken back")
        self.assertEqual(Coupon.objects.get(pk=c.pk).status, S.AVAILABLE)
        resp = self._action(c, "cancel")
        self.assertContains(resp, "cancelled")
        self.assertEqual(Coupon.objects.get(pk=c.pk).status, S.CANCELLED)
        resp = self._action(c, "assign", identifier="c2@test.com")
        self.assertContains(resp, "Only unused tickets can be reassigned")

    def test_assign_unknown_user_and_bad_action(self):
        resp = self._action(self.coupons[0], "assign", identifier="ghost@test.com")
        self.assertContains(resp, "No Dealquest account uses that email")
        resp = self.client.post(reverse("panel:coupon_action", args=[self.coupons[0].code, "explode"]))
        self.assertEqual(resp.status_code, 404)

    def test_coupon_detail_shows_matching_products_and_redemption(self):
        make_product("Laptop", price="95000")
        make_product("Watch", price="40000", ticket_price="15000", ticket_count=5)
        coupon = coupon_services.send_coupon(self.coupons[0], self.alice, self.bob)
        order = coupon_services.purchase(self.bob, self.product, coupon=coupon)
        resp = self.client.get(reverse("panel:coupon_detail", args=[coupon.code]))
        self.assertEqual({p.name for p in resp.context["matching"]}, {"Smartphone", "Laptop"})
        self.assertEqual(list(resp.context["redemptions"]), [order])

    def test_order_detail_shows_ticket_chain(self):
        c1 = coupon_services.send_coupon(self.coupons[0], self.alice, self.bob)
        bob_order = coupon_services.purchase(self.bob, self.product, coupon=c1)
        c2 = coupon_services.send_coupon(bob_order.coupons.first(), self.bob, self.carol)
        carol_order = coupon_services.purchase(self.carol, self.product, coupon=c2)
        resp = self.client.get(reverse("panel:order_detail", args=[carol_order.pk]))
        self.assertEqual(resp.context["chain"], [self.root, bob_order, carol_order])
        self.assertEqual(resp.context["descendants"], 0)
        resp = self.client.get(reverse("panel:order_detail", args=[self.root.pk]))
        self.assertEqual(resp.context["chain"], [self.root])
        self.assertEqual(resp.context["descendants"], 2)
        self.assertEqual(len(resp.context["tickets"]), 4)
        self.assertContains(resp, c1.code)

    def test_cancel_order_from_panel(self):
        c1 = coupon_services.send_coupon(self.coupons[0], self.alice, self.bob)
        bob_order = coupon_services.purchase(self.bob, self.product, coupon=c1)
        resp = self.client.post(reverse("panel:order_status", args=[bob_order.pk]), {"status": "CANCELLED"},
                                follow=True)
        self.assertContains(resp, "unused tickets were cancelled")
        self.assertEqual(balance(self.bob), Decimal("100000.00"))
        self.assertEqual(Coupon.objects.get(pk=c1.pk).status, S.SENT)  # back in Bob's cart
        refund = WalletTransaction.objects.get(type="REFUND", reference=f"order:{bob_order.pk}")
        self.assertEqual(refund.created_by, self.admin)

    def test_user_detail_lists_owned_and_received_tickets(self):
        coupon_services.send_coupon(self.coupons[0], self.alice, self.bob)
        resp = self.client.get(reverse("panel:user_detail", args=[self.bob.pk]))
        self.assertEqual(len(resp.context["received"]), 1)
        resp = self.client.get(reverse("panel:user_detail", args=[self.alice.pk]))
        self.assertEqual(len(resp.context["owned"]), 4)

    def test_dashboard_ticket_stats(self):
        c1 = coupon_services.send_coupon(self.coupons[0], self.alice, self.bob)
        coupon_services.send_coupon(self.coupons[1], self.alice, self.carol)
        coupon_services.purchase(self.bob, self.product, coupon=c1)
        resp = self.client.get(reverse("panel:dashboard"))
        stats = resp.context["stats"]
        self.assertEqual((stats["issued"], stats["available"], stats["sent"], stats["redeemed"]), (8, 6, 1, 1))
        self.assertEqual(stats["redemption_rate"], 12.5)
        self.assertEqual(stats["orders"], 2)
        self.assertEqual(stats["coupon_orders"], 1)
        self.assertEqual(stats["revenue"], Decimal("60000.00"))
        self.assertEqual(sum(resp.context["orders_chart"]["orders"]), 2)
        self.assertEqual(resp.context["revenue_chart"]["labels"], ["Smartphone"])


class PanelActionTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.customer = make_customer(1, balance=Decimal("500"))
        self.client.force_login(self.admin)

    def test_admin_add_and_deduct_money(self):
        url = reverse("panel:wallet_adjust", args=[self.customer.pk, "credit"])
        self.client.post(url, {"credit-amount": "250.50", "credit-note": "Promo top-up"})
        self.assertEqual(balance(self.customer), Decimal("750.50"))
        tx = WalletTransaction.objects.filter(type="ADMIN_CREDIT").latest("id")
        self.assertEqual(tx.created_by, self.admin)
        self.assertEqual(tx.note, "Promo top-up")

        url = reverse("panel:wallet_adjust", args=[self.customer.pk, "debit"])
        self.client.post(url, {"debit-amount": "50.50", "debit-note": "Correction"})
        self.assertEqual(balance(self.customer), Decimal("700.00"))
        self.assertEqual(WalletTransaction.objects.filter(type="ADMIN_DEBIT").latest("id").created_by, self.admin)

    def test_admin_cannot_deduct_more_than_balance(self):
        url = reverse("panel:wallet_adjust", args=[self.customer.pk, "debit"])
        resp = self.client.post(url, {"debit-amount": "501", "debit-note": "too much"}, follow=True)
        self.assertContains(resp, "Cannot deduct more")
        self.assertEqual(balance(self.customer), Decimal("500.00"))

    def test_wallet_adjust_validation(self):
        url = reverse("panel:wallet_adjust", args=[self.customer.pk, "credit"])
        self.client.post(url, {"credit-amount": "-5", "credit-note": "x"})
        self.client.post(url, {"credit-amount": "5", "credit-note": ""})
        self.assertEqual(balance(self.customer), Decimal("500.00"))
        resp = self.client.post(reverse("panel:wallet_adjust", args=[self.customer.pk, "steal"]), {})
        self.assertEqual(resp.status_code, 404)

    def test_toggle_user(self):
        self.client.post(reverse("panel:user_toggle", args=[self.customer.pk]))
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_active)
        self.client.post(reverse("panel:user_toggle", args=[self.admin.pk]))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_user_search(self):
        resp = self.client.get(reverse("panel:user_list"), {"q": "c1@"})
        self.assertEqual(resp.context["page_obj"].paginator.count, 1)

    def test_approve_and_reject_withdrawals(self):
        w1 = wallet_services.request_withdrawal(self.customer, 100, "UPI: a@upi")
        w2 = wallet_services.request_withdrawal(self.customer, 200, "UPI: a@upi")
        self.assertEqual(balance(self.customer), Decimal("200.00"))
        self.client.post(reverse("panel:withdrawal_process", args=[w1.pk]), {"action": "approve", "admin_note": "Paid"})
        # Rejecting without a note is refused.
        self.client.post(reverse("panel:withdrawal_process", args=[w2.pk]), {"action": "reject", "admin_note": ""})
        w2.refresh_from_db()
        self.assertEqual(w2.status, WithdrawalRequest.Status.PENDING)
        self.client.post(reverse("panel:withdrawal_process", args=[w2.pk]), {"action": "reject", "admin_note": "Bad UPI"})
        w1.refresh_from_db()
        w2.refresh_from_db()
        self.assertEqual(w1.status, "APPROVED")
        self.assertEqual(w2.status, "REJECTED")
        self.assertEqual(w2.processed_by, self.admin)
        self.assertEqual(balance(self.customer), Decimal("400.00"))
        resp = self.client.get(reverse("panel:withdrawal_list"), {"status": "REJECTED"})
        self.assertEqual(resp.context["page_obj"].paginator.count, 1)

    def test_order_status_flow(self):
        rich = make_customer(2)
        order = coupon_services.purchase(rich, make_product())
        url = reverse("panel:order_status", args=[order.pk])
        self.client.post(url, {"status": "SHIPPED", "partner": make_partner().pk})
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.SHIPPED)
        resp = self.client.post(url, {"status": "PLACED"}, follow=True)  # not allowed backwards
        self.assertContains(resp, "Cannot change order")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.SHIPPED)

    def test_order_filters(self):
        rich = make_customer(2)
        product = make_product("Speaker")
        root = coupon_services.purchase(rich, product)
        c = coupon_services.send_coupon(root.coupons.first(), rich, rich)
        coupon_services.purchase(rich, product, coupon=c)
        url = reverse("panel:order_list")
        self.assertEqual(self.client.get(url, {"source": "COUPON"}).context["page_obj"].paginator.count, 1)
        resp = self.client.get(url, {"source": "DIRECT", "status": "PLACED", "q": "speaker"})
        self.assertEqual(resp.context["page_obj"].paginator.count, 1)
        self.assertEqual(self.client.get(url, {"q": c.code}).context["page_obj"].paginator.count, 1)
        self.assertEqual(self.client.get(url, {"q": f"#{root.pk}"}).context["page_obj"].paginator.count, 1)

    def test_transactions_filters(self):
        resp = self.client.get(reverse("panel:transaction_list"), {"type": "ADMIN_CREDIT", "q": "c1@",
                                                                   "from": timezone.localdate().isoformat()})
        self.assertEqual(resp.context["page_obj"].paginator.count, 1)
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        resp = self.client.get(reverse("panel:transaction_list"), {"from": tomorrow})
        self.assertEqual(resp.context["page_obj"].paginator.count, 0)


class PanelPasswordTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.customer = make_customer(1)
        self.client.force_login(self.admin)
        self.url = reverse("panel:user_set_password", args=[self.customer.pk])
        self.detail = reverse("panel:user_detail", args=[self.customer.pk])

    def test_password_is_never_shown_only_its_status(self):
        resp = self.client.get(self.detail)
        self.assertContains(resp, "nobody can read them")
        self.assertNotContains(resp, self.customer.password)  # not even the hash
        resp = self.client.get(reverse("panel:user_list"))
        self.assertContains(resp, "Set</span>")

    def test_set_typed_password_shown_once(self):
        resp = self.client.post(self.url, {"new_password": "Mango-Tree-42"}, follow=True)
        self.assertContains(resp, "Password changed for c1@test.com")
        self.assertContains(resp, "Mango-Tree-42")
        self.assertNotContains(self.client.get(self.detail), "Mango-Tree-42")  # gone after the first view
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.check_password("Mango-Tree-42"))

    def test_blank_generates_a_password(self):
        resp = self.client.post(self.url, {"new_password": ""}, follow=True)
        password = resp.context["new_password"]
        self.assertEqual(len(password), 10)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.check_password(password))
        self.assertTrue(self.client.login(email="c1@test.com", password=password))

    def test_weak_password_rejected(self):
        resp = self.client.post(self.url, {"new_password": "12345"}, follow=True)
        self.assertContains(resp, "Password not changed")
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.check_password("pw-12345!"))

    def test_only_superuser_can_change_another_admins_password(self):
        other = make_admin("admin2@x.com", "9999999998")
        url = reverse("panel:user_set_password", args=[other.pk])
        resp = self.client.post(url, {"new_password": "Mango-Tree-42"}, follow=True)
        self.assertContains(resp, "Only a superuser")
        other.refresh_from_db()
        self.assertFalse(other.check_password("Mango-Tree-42"))
        boss = User.objects.create_superuser(email="boss@x.com", password="pw-12345!", phone="9999999997")
        self.client.force_login(boss)
        self.client.post(url, {"new_password": "Mango-Tree-42"})
        other.refresh_from_db()
        self.assertTrue(other.check_password("Mango-Tree-42"))

    def test_admin_changing_own_password_stays_logged_in(self):
        self.client.post(reverse("panel:user_set_password", args=[self.admin.pk]), {"new_password": "Mango-Tree-42"})
        self.assertEqual(self.client.get(reverse("panel:dashboard")).status_code, 200)

    def test_account_created_by_a_friend_and_reset_email(self):
        friend = User.objects.create_user(email="friend@x.com", password=None, phone="9000000077")
        resp = self.client.get(reverse("panel:user_detail", args=[friend.pk]))
        self.assertContains(resp, "Not set yet")
        resp = self.client.post(reverse("panel:user_send_reset", args=[friend.pk]), follow=True)
        self.assertContains(resp, "emailed to friend@x.com")
        self.assertEqual(mail.outbox[0].to, ["friend@x.com"])
        self.assertIn("/accounts/reset/", mail.outbox[0].body)

    def test_customers_cannot_change_passwords(self):
        self.client.force_login(self.customer)
        other = make_customer(2)
        resp = self.client.post(reverse("panel:user_set_password", args=[other.pk]), {"new_password": "Mango-Tree-42"})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.client.post(reverse("panel:user_send_reset", args=[other.pk])).status_code, 403)


class PanelDeliveryTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.product = make_product("Nova X Pro")
        self.buyers = [make_customer(n) for n in (1, 2, 3)]
        self.orders = [coupon_services.purchase(u, self.product) for u in self.buyers]
        self.ravi = make_partner(1)
        self.ravi.profile.full_name = "Ravi Kumar"
        self.ravi.profile.save()
        self.suresh = make_partner(2)
        self.url = reverse("panel:delivery_list")
        self.client.force_login(self.admin)

    def test_every_paid_order_is_in_to_ship_oldest_first(self):
        # None of these orders has had a ticket used; they are all ready to ship anyway.
        resp = self.client.get(self.url)
        self.assertEqual([o.pk for o in resp.context["page_obj"]], [o.pk for o in self.orders])
        counts = {key: n for key, _label, n in resp.context["tabs"]}
        self.assertEqual(counts, {"to_ship": 3, "shipped": 0, "delivered": 0})
        self.assertContains(resp, "Mark as shipped")
        self.assertContains(resp, "1 Test Street")
        self.assertNotContains(resp, "Get product")

    def test_cancelled_orders_are_not_listed(self):
        order_services.change_status(self.orders[2], Order.Status.CANCELLED)
        resp = self.client.get(self.url)
        self.assertEqual([o.pk for o in resp.context["page_obj"]], [self.orders[0].pk, self.orders[1].pk])

    def test_sidebar_and_dashboard_show_how_many_to_ship(self):
        resp = self.client.get(reverse("panel:dashboard"))
        self.assertContains(resp, 'Delivery<span class="badge rounded-pill text-bg-warning ms-auto">3</span>')
        self.assertContains(resp, "3 to ship")

    def test_to_ship_lists_active_partners_to_choose_from(self):
        make_partner(3, active=False)
        resp = self.client.get(self.url)
        self.assertContains(resp, "Choose delivery partner")
        # Sorted by name, and not the inactive one.
        self.assertEqual([p.pk for p in resp.context["partners"]], [self.suresh.pk, self.ravi.pk])
        self.assertContains(resp, f'<option value="{self.ravi.pk}">Ravi Kumar · 0 on the way</option>', html=True)

    def test_shipping_needs_a_delivery_partner(self):
        order = self.orders[0]
        status_url = reverse("panel:order_status", args=[order.pk])
        resp = self.client.post(status_url, {"status": "SHIPPED"}, follow=True)
        self.assertContains(resp, "Choose a delivery partner before marking the order shipped.")
        resp = self.client.post(status_url, {"status": "SHIPPED", "partner": self.buyers[1].pk}, follow=True)
        self.assertContains(resp, "Choose a delivery partner")  # a customer isn't a delivery partner
        self.ravi.is_active = False
        self.ravi.save()
        resp = self.client.post(status_url, {"status": "SHIPPED", "partner": self.ravi.pk}, follow=True)
        self.assertContains(resp, "isn&#x27;t an active delivery partner")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PLACED)
        self.assertIsNone(order.delivery_partner)

    def test_ship_with_partner_reassign_then_admin_marks_delivered(self):
        order = self.orders[0]
        status_url = reverse("panel:order_status", args=[order.pk])
        resp = self.client.post(status_url, {"status": "SHIPPED", "partner": self.ravi.pk},
                                HTTP_REFERER="http://testserver" + self.url, follow=True)
        self.assertRedirects(resp, "http://testserver" + self.url)
        self.assertContains(resp, "marked shipped. Ravi Kumar will deliver it and upload a photo.")
        order.refresh_from_db()
        self.assertEqual((order.status, order.delivery_partner), (Order.Status.SHIPPED, self.ravi))
        self.assertIsNotNone(order.shipped_at)

        resp = self.client.get(self.url, {"tab": "shipped"})
        self.assertEqual([o.pk for o in resp.context["page_obj"]], [order.pk])
        self.assertContains(resp, "Give to another partner")
        self.assertContains(resp, "Mark delivered without a photo")
        resp = self.client.get(self.url, {"tab": "shipped", "partner": self.suresh.pk})
        self.assertEqual(resp.context["page_obj"].paginator.count, 0)

        resp = self.client.post(reverse("panel:order_reassign", args=[order.pk]), {"partner": self.suresh.pk}, follow=True)
        self.assertContains(resp, f"Order #{order.pk} is now with Partner 2.")
        order.refresh_from_db()
        self.assertEqual(order.delivery_partner, self.suresh)

        resp = self.client.post(status_url, {"status": "DELIVERED"}, follow=True)
        self.assertContains(resp, "Marked by an admin, without a delivery photo.")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DELIVERED)
        self.assertIsNotNone(order.delivered_at)
        self.assertFalse(order.delivery_photo)
        self.assertEqual(self.client.get(self.url).context["page_obj"].paginator.count, 2)
        resp = self.client.post(reverse("panel:order_reassign", args=[order.pk]), {"partner": self.ravi.pk}, follow=True)
        self.assertContains(resp, "out for delivery")  # can't reassign once delivered
        order.refresh_from_db()
        self.assertEqual(order.delivery_partner, self.suresh)

    def test_no_partners_yet_shows_how_to_add_one(self):
        User.objects.filter(role=User.Role.DELIVERY).delete()
        resp = self.client.get(self.url)
        self.assertNotContains(resp, 'name="partner"')
        self.assertContains(resp, "No active delivery partners.")
        self.assertContains(resp, reverse("panel:partner_list"))

    def test_orders_list_also_ships_with_a_partner(self):
        resp = self.client.get(reverse("panel:order_list"))
        self.assertContains(resp, "Choose delivery partner", count=3)
        self.assertNotContains(resp, '<option value="SHIPPED">')
        self.client.post(reverse("panel:order_status", args=[self.orders[1].pk]),
                         {"status": "SHIPPED", "partner": self.ravi.pk})
        resp = self.client.get(reverse("panel:order_list"), {"status": "SHIPPED"})
        self.assertContains(resp, "Ravi Kumar")
        self.assertContains(resp, "Give to another partner")
        self.assertContains(resp, "Cancel order")

    def test_search(self):
        resp = self.client.get(self.url, {"q": "c2@"})
        self.assertEqual([o.pk for o in resp.context["page_obj"]], [self.orders[1].pk])
        resp = self.client.get(self.url, {"q": f"#{self.orders[0].pk}"})
        self.assertEqual([o.pk for o in resp.context["page_obj"]], [self.orders[0].pk])

    def test_order_page_shows_delivery_card(self):
        resp = self.client.get(reverse("panel:order_detail", args=[self.orders[0].pk]))
        self.assertContains(resp, "To ship")
        self.assertContains(resp, "Mark as shipped")
        self.assertNotContains(resp, "Get product")

    def test_customers_cannot_open_delivery(self):
        self.client.force_login(self.buyers[0])
        self.assertEqual(self.client.get(self.url).status_code, 403)


class PanelTicketDetailsTests(TestCase):
    """The read-only Ticket details report: tickets issued / used / sent / not shared / remaining."""

    def setUp(self):
        self.admin = make_admin()
        self.phone = make_product("Nova X Pro")  # 4 tickets at ₹30,000
        self.watch = make_product("Smart Watch", price="20000", ticket_price="5000", ticket_count=5)
        u = {n: make_customer(n) for n in range(1, 9)}
        # c1 buys; all 4 of c1's tickets are used by c2..c5.
        self.c1_order = coupon_services.purchase(u[1], self.phone)
        self.friend_orders = []
        for ticket, friend in zip(self.c1_order.coupons.all(), (u[2], u[3], u[4], u[5])):
            sent = coupon_services.send_coupon(ticket, u[1], friend)
            self.friend_orders.append(coupon_services.purchase(friend, self.phone, coupon=sent))
        # c2: one ticket used (by c6), one sent (to c7), two not shared.
        self.c2_order = self.friend_orders[0]
        c2_tickets = list(self.c2_order.coupons.all())
        coupon_services.purchase(u[6], self.phone, coupon=coupon_services.send_coupon(c2_tickets[0], u[2], u[6]))
        coupon_services.send_coupon(c2_tickets[1], u[2], u[7])
        # c8 buys the watch directly: 5 tickets, none used.
        self.watch_order = coupon_services.purchase(u[8], self.watch)
        self.url = reverse("panel:ticket_details")
        self.client.force_login(self.admin)

    def _pks(self, resp):
        return {o.pk for o in resp.context["page_obj"]}

    def test_lists_every_purchase_with_its_ticket_counts(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.context["page_obj"].paginator.count, 7)
        rows = {o.pk: o for o in resp.context["page_obj"]}
        c2 = rows[self.c2_order.pk]
        self.assertEqual((c2.n_total, c2.n_used, c2.n_sent, c2.n_available, c2.n_remaining), (4, 1, 1, 2, 3))
        c1 = rows[self.c1_order.pk]
        self.assertEqual((c1.n_used, c1.n_remaining), (4, 0))
        self.assertContains(resp, "All tickets used")
        self.assertContains(resp, "c2@test.com")
        tabs = {key: n for key, _label, n in resp.context["progress_tabs"]}
        self.assertEqual(tabs, {"all": 7, "complete": 1, "partial": 1, "none": 5})

    def test_progress_filters(self):
        resp = self.client.get(self.url, {"progress": "complete"})
        self.assertEqual(self._pks(resp), {self.c1_order.pk})
        self.assertEqual((resp.context["totals"]["issued"], resp.context["totals"]["used"],
                          resp.context["totals"]["remaining"]), (4, 4, 0))
        self.assertEqual(self._pks(self.client.get(self.url, {"progress": "partial"})), {self.c2_order.pk})
        none = self._pks(self.client.get(self.url, {"progress": "none"}))
        self.assertEqual(len(none), 5)
        self.assertNotIn(self.c1_order.pk, none)

    def test_product_count_search_and_sort_filters(self):
        self.assertEqual(self._pks(self.client.get(self.url, {"count": "5"})), {self.watch_order.pk})
        self.assertEqual(self._pks(self.client.get(self.url, {"product": self.watch.pk})), {self.watch_order.pk})
        self.assertEqual(self._pks(self.client.get(self.url, {"q": "c2@"})), {self.c2_order.pk})
        self.assertEqual(self._pks(self.client.get(self.url, {"q": f"#{self.c1_order.pk}"})), {self.c1_order.pk})
        resp = self.client.get(self.url, {"sort": "most_used"})
        self.assertEqual(resp.context["page_obj"][0].pk, self.c1_order.pk)
        resp = self.client.get(self.url, {"sort": "most_remaining"})
        self.assertEqual(resp.context["page_obj"][0].pk, self.watch_order.pk)

    def test_cancelled_orders_are_separate(self):
        order_services.change_status(self.watch_order, Order.Status.CANCELLED)
        self.assertNotIn(self.watch_order.pk, self._pks(self.client.get(self.url)))
        resp = self.client.get(self.url, {"orders": "cancelled"})
        self.assertEqual(self._pks(resp), {self.watch_order.pk})
        row = resp.context["page_obj"][0]
        self.assertEqual((row.n_cancelled, row.n_remaining), (5, 0))
        self.assertEqual(resp.context["page_obj"].paginator.count, 1)
        self.assertEqual(self.client.get(self.url, {"orders": "all"}).context["page_obj"].paginator.count, 7)

    def test_by_product_view_adds_up_purchases(self):
        resp = self.client.get(self.url, {"view": "products"})
        rows = {r["product"].pk: r for r in resp.context["page_obj"]}
        phone = rows[self.phone.pk]
        self.assertEqual((phone["purchases"], phone["issued"], phone["used"], phone["sent"], phone["available"],
                          phone["remaining"], phone["complete"]), (6, 24, 5, 1, 18, 19, 1))
        watch = rows[self.watch.pk]
        self.assertEqual((watch["purchases"], watch["issued"], watch["used"], watch["remaining"]), (1, 5, 0, 5))
        self.assertEqual(resp.context["page_obj"][0]["product"], self.phone)  # most tickets used first
        resp = self.client.get(self.url, {"view": "products", "progress": "complete"})
        self.assertEqual([r["product"] for r in resp.context["page_obj"]], [self.phone])
        resp = self.client.get(self.url, {"view": "products", "sort": "name"})
        self.assertEqual([r["product"].name for r in resp.context["page_obj"]], ["Nova X Pro", "Smart Watch"])

    def test_sidebar_link_and_staff_only(self):
        resp = self.client.get(reverse("panel:dashboard"))
        self.assertContains(resp, f'href="{self.url}"')
        self.assertContains(resp, "Ticket details")
        self.client.force_login(make_customer(9))
        self.assertEqual(self.client.get(self.url).status_code, 403)
