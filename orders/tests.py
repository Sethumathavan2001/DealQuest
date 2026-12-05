from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from core.testutils import balance, make_customer, make_partner, make_product
from coupons import services as coupon_services
from coupons.models import Coupon
from orders import services
from orders.models import Order


class StatusTests(TestCase):
    def setUp(self):
        self.product = make_product(stock=5)
        self.user = make_customer(1, balance=Decimal("30000"))
        self.order = coupon_services.purchase(self.user, self.product)
        self.partner = make_partner()

    def test_happy_path(self):
        services.change_status(self.order, Order.Status.SHIPPED, partner=self.partner)
        services.change_status(self.order, Order.Status.DELIVERED)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DELIVERED)
        self.assertEqual(self.order.allowed_next_statuses(), [])

    def test_invalid_transitions(self):
        with self.assertRaises(services.OrderError):
            services.change_status(self.order, Order.Status.DELIVERED)  # must ship first
        with self.assertRaises(services.OrderError):
            services.change_status(self.order, "NONSENSE")
        with self.assertRaisesMessage(services.OrderError, "Choose a delivery partner"):
            services.change_status(self.order, Order.Status.SHIPPED)
        with self.assertRaisesMessage(services.OrderError, "isn't an active delivery partner"):
            services.change_status(self.order, Order.Status.SHIPPED, partner=self.user)
        services.change_status(self.order, Order.Status.SHIPPED, partner=self.partner)
        services.change_status(self.order, Order.Status.DELIVERED)
        with self.assertRaises(services.OrderError):
            services.change_status(self.order, Order.Status.CANCELLED)

    def test_cancel_refunds_once_restores_stock_and_cancels_tickets(self):
        self.assertEqual(balance(self.user), Decimal("0.00"))
        services.change_status(self.order, Order.Status.CANCELLED)
        self.assertEqual(balance(self.user), Decimal("30000.00"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        self.assertEqual(set(self.order.coupons.values_list("status", flat=True)), {Coupon.Status.CANCELLED})
        refund = self.user.wallet.transactions.get(type="REFUND")
        self.assertEqual(refund.reference, f"order:{self.order.pk}")
        with self.assertRaises(services.OrderError):
            services.change_status(self.order, Order.Status.CANCELLED)
        self.assertEqual(balance(self.user), Decimal("30000.00"))

    def test_shipped_order_can_still_be_cancelled(self):
        services.change_status(self.order, Order.Status.SHIPPED, partner=self.partner)
        services.change_status(self.order, Order.Status.CANCELLED)
        self.assertEqual(balance(self.user), Decimal("30000.00"))


class OrderPageTests(TestCase):
    def setUp(self):
        self.product = make_product()
        self.alice = make_customer(1)
        self.bob = make_customer(2)
        self.root = coupon_services.purchase(self.alice, self.product)
        ticket = coupon_services.send_coupon(self.root.coupons.first(), self.alice, self.bob)
        self.bob_order = coupon_services.purchase(self.bob, self.product, coupon=ticket)

    def test_my_orders_and_detail(self):
        self.client.force_login(self.bob)
        resp = self.client.get(reverse("orders:mine"))
        self.assertEqual(list(resp.context["page_obj"]), [self.bob_order])
        resp = self.client.get(self.bob_order.get_absolute_url())
        self.assertContains(resp, self.bob_order.coupon.code)
        self.assertEqual(len(resp.context["tickets"]), 4)

    def test_cannot_view_someone_elses_order(self):
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(self.root.get_absolute_url()).status_code, 404)


class DeliveryTests(TestCase):
    """No Get product button: every paid order goes straight to the admin, whatever happens to its tickets."""

    def setUp(self):
        self.product = make_product(name="Nova X Pro")
        self.alice = make_customer(1)
        self.order = coupon_services.purchase(self.alice, self.product)
        self.client.force_login(self.alice)

    def test_no_get_product_button_or_page(self):
        resp = self.client.get(reverse("coupons:share", args=[self.order.pk]))
        self.assertNotContains(resp, "Get product")
        self.assertNotContains(self.client.get(self.order.get_absolute_url()), "Get product")
        self.assertEqual(self.client.get(f"/orders/{self.order.pk}/get-product/").status_code, 404)

    def test_paid_order_is_ready_to_ship_with_no_tickets_used(self):
        self.assertFalse(self.order.coupons.exclude(status=Coupon.Status.AVAILABLE).exists())
        self.assertIn(self.order, Order.objects.filter(status=Order.Status.PLACED))
        steps = [(label, done) for label, done, _ in self.order.delivery_steps()]
        self.assertEqual(steps, [("Placed", True), ("Shipped", False), ("Delivered", False)])

    def test_customer_sees_partner_while_out_for_delivery(self):
        partner = make_partner()
        services.change_status(self.order, Order.Status.SHIPPED, partner=partner)
        self.order.refresh_from_db()
        self.assertEqual(self.order.delivery_partner, partner)
        self.assertIsNotNone(self.order.shipped_at)
        resp = self.client.get(self.order.get_absolute_url())
        self.assertContains(resp, "Out for delivery with")
        self.assertContains(resp, "Partner 1")
        self.assertContains(resp, 'href="tel:+918000000001"')
        services.change_status(self.order, Order.Status.DELIVERED)  # admin override: no photo
        self.order.refresh_from_db()
        self.assertIsNotNone(self.order.delivered_at)
        self.assertEqual([done for _, done, _ in self.order.delivery_steps()], [True, True, True])
        resp = self.client.get(self.order.get_absolute_url())
        self.assertContains(resp, "Proof of delivery")
        self.assertContains(resp, "No delivery photo for this order.")
