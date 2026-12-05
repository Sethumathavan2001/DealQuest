import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse

from catalog.models import Category, Product
from core.testutils import make_admin, make_customer, make_product
from coupons import services as coupon_services

User = get_user_model()

# 1x1 transparent GIF
TINY_GIF = (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,"
            b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")


class ProductModelTests(TestCase):
    def test_saving_and_discount(self):
        p = make_product(price="100000", ticket_price="30000")
        self.assertEqual(p.saving, Decimal("70000"))
        self.assertEqual(p.discount_percent, 70)
        self.assertTrue(p.in_stock)

    def test_ticket_price_cannot_exceed_original_price_in_db(self):
        with self.assertRaises(IntegrityError):
            make_product(price="1000", ticket_price="1500")

    def test_slugs_are_unique(self):
        cat = Category.objects.create(name="Home & Kitchen")
        self.assertEqual(cat.slug, "home-kitchen")
        a = make_product("Mug")
        b = make_product("Mug")
        self.assertNotEqual(a.slug, b.slug)


MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA)
class PanelProductTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.admin = make_admin()
        self.category = Category.objects.create(name="Gadgets")
        self.client.force_login(self.admin)

    def _data(self, **overrides):
        data = {"name": "Smartphone", "category": self.category.pk, "description": "Nice", "price": "100000",
                "ticket_price": "30000", "ticket_count": "4", "stock": "40", "is_active": "on"}
        data.update(overrides)
        return data

    def test_add_product_with_image_and_ticket_offer(self):
        image = SimpleUploadedFile("phone.gif", TINY_GIF, content_type="image/gif")
        resp = self.client.post(reverse("panel:product_add"), {**self._data(), "image": image}, follow=True)
        self.assertRedirects(resp, reverse("panel:product_list"))
        self.assertContains(resp, "4 tickets at ₹30,000.00")
        product = Product.objects.get(name="Smartphone")
        self.assertEqual((product.price, product.ticket_price, product.ticket_count),
                         (Decimal("100000.00"), Decimal("30000.00"), 4))
        self.assertEqual(product.created_by, self.admin)
        self.assertTrue(product.image.name.startswith("products/"))

    def test_every_ticket_count_from_4_to_8(self):
        for n in (4, 5, 6, 7, 8):
            self.client.post(reverse("panel:product_add"), self._data(name=f"P{n}", ticket_count=str(n)))
        self.assertEqual(sorted(Product.objects.values_list("ticket_count", flat=True)), [4, 5, 6, 7, 8])
        for bad in ("3", "9"):
            resp = self.client.post(reverse("panel:product_add"), self._data(name="Bad", ticket_count=bad))
            self.assertIn("ticket_count", resp.context["form"].errors)
        self.assertFalse(Product.objects.filter(name="Bad").exists())

    def test_all_ticket_fields_are_required(self):
        resp = self.client.post(reverse("panel:product_add"), self._data(price="", ticket_price="", ticket_count=""))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(set(resp.context["form"].errors), {"price", "ticket_price", "ticket_count"})
        self.assertFalse(Product.objects.exists())

    def test_ticket_price_must_not_exceed_original_price(self):
        resp = self.client.post(reverse("panel:product_add"), self._data(ticket_price="120000"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("ticket_price", resp.context["form"].errors)
        resp = self.client.post(reverse("panel:product_add"), self._data(ticket_price="0"))
        self.assertIn("ticket_price", resp.context["form"].errors)
        self.assertFalse(Product.objects.exists())

    def test_edit_product_changes_ticket_offer(self):
        self.client.post(reverse("panel:product_add"), self._data())
        product = Product.objects.get()
        url = reverse("panel:product_edit", args=[product.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.context["open_tickets"], 0)
        resp = self.client.post(url, self._data(name="Smartphone Pro", price="90000", ticket_price="25000",
                                                ticket_count="6", stock="5", is_featured="on"))
        self.assertRedirects(resp, reverse("panel:product_list"))
        product.refresh_from_db()
        self.assertEqual((product.name, product.price, product.ticket_price, product.ticket_count, product.stock),
                         ("Smartphone Pro", Decimal("90000.00"), Decimal("25000.00"), 6, 5))
        self.assertTrue(product.is_featured)

    def test_edit_page_counts_open_tickets_for_the_offer(self):
        product = make_product(stock=10)
        coupon_services.purchase(make_customer(1), product)
        resp = self.client.get(reverse("panel:product_edit", args=[product.pk]))
        self.assertEqual(resp.context["open_tickets"], 4)
        self.assertContains(resp, "Ticket offer")

    def test_toggle_and_delete(self):
        self.client.post(reverse("panel:product_add"), self._data())
        product = Product.objects.get()
        self.client.post(reverse("panel:product_toggle", args=[product.pk]))
        product.refresh_from_db()
        self.assertFalse(product.is_active)
        self.client.post(reverse("panel:product_delete", args=[product.pk]))
        self.assertFalse(Product.objects.exists())

    def test_product_with_orders_cannot_be_deleted(self):
        product = make_product()
        coupon_services.purchase(make_customer(1), product)
        resp = self.client.post(reverse("panel:product_delete", args=[product.pk]), follow=True)
        self.assertContains(resp, "has orders and cannot be deleted")
        self.assertTrue(Product.objects.filter(pk=product.pk).exists())

    def test_product_list_filters(self):
        make_product("Phone", ticket_count=4)
        make_product("Watch", price="40000", ticket_price="15000", ticket_count=5, is_active=False)
        url = reverse("panel:product_list")
        self.assertEqual(self.client.get(url, {"count": "5"}).context["page_obj"].paginator.count, 1)
        self.assertEqual(self.client.get(url, {"active": "0"}).context["page_obj"].paginator.count, 1)
        self.assertEqual(self.client.get(url, {"q": "pho"}).context["page_obj"].paginator.count, 1)

    def test_categories_add_edit_delete(self):
        self.client.post(reverse("panel:category_list"), {"name": "Books", "slug": ""})
        cat = Category.objects.get(name="Books")
        self.assertEqual(cat.slug, "books")
        self.client.post(reverse("panel:category_edit", args=[cat.pk]), {"name": "Books & Media", "slug": "books"})
        cat.refresh_from_db()
        self.assertEqual(cat.name, "Books & Media")
        resp = self.client.post(reverse("panel:category_delete", args=[self.category.pk]), follow=True)
        self.assertContains(resp, "deleted")
        make_product(category="Books & Media")
        resp = self.client.post(reverse("panel:category_delete", args=[cat.pk]), follow=True)
        self.assertContains(resp, "still has products")
        self.assertTrue(Category.objects.filter(pk=cat.pk).exists())

    def test_pages_render(self):
        product = make_product()
        for url in (reverse("panel:product_list"), reverse("panel:product_add"), reverse("panel:category_list"),
                    reverse("panel:product_edit", args=[product.pk]),
                    reverse("panel:category_edit", args=[product.category_id])):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_customer_cannot_manage_products(self):
        self.client.force_login(make_customer(1))
        self.assertEqual(self.client.get(reverse("panel:product_add")).status_code, 403)
        self.assertEqual(self.client.post(reverse("panel:product_add"), self._data()).status_code, 403)
        self.assertFalse(Product.objects.exists())


class ProductSpecsTests(TestCase):
    def test_spec_rows_parse_name_value_lines(self):
        p = make_product(specs="Display: 6.7 inch AMOLED\n\nBattery : 5000 mAh\nComes with a free case\nRatio: 16:9")
        self.assertEqual(p.spec_rows, [("Display", "6.7 inch AMOLED"), ("Battery", "5000 mAh"),
                                       ("", "Comes with a free case"), ("Ratio", "16:9")])

    def test_product_page_shows_description_and_specs(self):
        p = make_product(description="First paragraph.\n\nSecond paragraph.", specs="Display: 6.7 inch\nWarranty: 1 year")
        resp = self.client.get(p.get_absolute_url())
        self.assertContains(resp, "Product description")
        self.assertContains(resp, "Second paragraph.")
        self.assertContains(resp, "Specifications")
        self.assertContains(resp, '<th scope="row" class="fw-semibold">Warranty</th><td>1 year</td>', html=True)

    def test_no_empty_sections_without_details(self):
        resp = self.client.get(make_product().get_absolute_url())
        self.assertNotContains(resp, "Specifications")

    def test_admin_saves_specs(self):
        self.client.force_login(make_admin())
        cat = Category.objects.create(name="Phones")
        self.client.post(reverse("panel:product_add"), {
            "name": "Phone", "category": cat.pk, "description": "Nice", "specs": "RAM: 8 GB\nStorage: 128 GB",
            "price": "50000", "ticket_price": "20000", "ticket_count": "4", "stock": "5", "is_active": "on"})
        self.assertEqual(Product.objects.get(name="Phone").spec_rows, [("RAM", "8 GB"), ("Storage", "128 GB")])

    def test_demo_products_have_details(self):
        from core.demo_product_details import DETAILS
        from core.management.commands.seed_demo import PRODUCTS

        for *_, image, _desc in PRODUCTS:
            description, specs = DETAILS[image]
            self.assertGreater(len(description), 150, image)
            self.assertGreaterEqual(len(specs.splitlines()), 8, image)
