from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from core.testutils import jpeg_bytes, make_admin, make_customer, make_partner, make_product
from coupons import services as coupon_services
from orders import services as order_services
from orders.models import Order

User = get_user_model()
LOGIN = "/delivery/login/"
HOME = "/delivery/"


def photo_upload(name="door.jpg", **kwargs):
    return SimpleUploadedFile(name, jpeg_bytes(**kwargs), content_type="image/jpeg")


class DeliveryLoginTests(TestCase):
    def setUp(self):
        self.partner = make_partner(1)
        self.customer = make_customer(1)

    def test_login_page_is_separate_from_the_shop(self):
        resp = self.client.get(LOGIN)
        self.assertContains(resp, "Dealquest Delivery")
        self.assertContains(resp, "Email or phone number")
        self.assertNotContains(resp, "Create account")

    def test_partner_logs_in_with_email_or_phone(self):
        resp = self.client.post(LOGIN, {"username": "D1@test.com", "password": "pw-12345!"})
        self.assertRedirects(resp, HOME)
        self.client.logout()
        resp = self.client.post(LOGIN, {"username": "80000 00001", "password": "pw-12345!"})
        self.assertRedirects(resp, HOME)
        self.client.logout()
        resp = self.client.post(LOGIN, {"username": "+91 8000000001", "password": "pw-12345!"})
        self.assertRedirects(resp, HOME)

    def test_wrong_password(self):
        resp = self.client.post(LOGIN, {"username": "d1@test.com", "password": "nope"})
        self.assertContains(resp, "Incorrect email/phone or password.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_customer_cannot_use_the_delivery_login(self):
        resp = self.client.post(LOGIN, {"username": "c1@test.com", "password": "pw-12345!"})
        self.assertContains(resp, "This login is only for delivery partners.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_inactive_partner_cannot_log_in(self):
        make_partner(2, active=False)
        resp = self.client.post(LOGIN, {"username": "d2@test.com", "password": "pw-12345!"})
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_next_only_inside_the_delivery_area(self):
        resp = self.client.post(LOGIN + "?next=/delivery/delivered/", {"username": "d1@test.com", "password": "pw-12345!"})
        self.assertRedirects(resp, "/delivery/delivered/")
        self.client.logout()
        resp = self.client.post(LOGIN + "?next=/wallet/", {"username": "d1@test.com", "password": "pw-12345!"})
        self.assertRedirects(resp, HOME)

    def test_partner_using_the_main_login_lands_in_the_delivery_area(self):
        resp = self.client.post(reverse("accounts:login"), {"username": "d1@test.com", "password": "pw-12345!"})
        self.assertRedirects(resp, HOME)

    def test_logged_in_partner_skips_the_login_page(self):
        self.client.force_login(self.partner)
        self.assertRedirects(self.client.get(LOGIN), HOME)


class DeliveryAccessTests(TestCase):
    def setUp(self):
        self.partner = make_partner(1)
        self.customer = make_customer(1)

    def test_anonymous_goes_to_the_delivery_login(self):
        resp = self.client.get(HOME)
        self.assertRedirects(resp, f"{LOGIN}?next=/delivery/")

    def test_customers_and_admins_get_403(self):
        for user in (self.customer, make_admin()):
            self.client.force_login(user)
            resp = self.client.get(HOME)
            self.assertEqual(resp.status_code, 403)
            self.assertContains(resp, "This area is for Dealquest delivery partners.", status_code=403)

    def test_partner_is_kept_out_of_shop_wallet_and_panel(self):
        self.client.force_login(self.partner)
        for url in ("/", reverse("wallet:home"), reverse("orders:mine"), "/panel/", reverse("accounts:profile")):
            self.assertRedirects(self.client.get(url), HOME, msg_prefix=url)

    def test_partner_can_log_out(self):
        self.client.force_login(self.partner)
        resp = self.client.post(reverse("accounts:logout"), {"next": LOGIN})
        self.assertRedirects(resp, LOGIN)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_partner_can_change_own_password(self):
        self.client.force_login(self.partner)
        self.assertEqual(self.client.get("/delivery/password/").status_code, 200)
        resp = self.client.post("/delivery/password/", {"old_password": "pw-12345!", "new_password1": "Fresh-pass-2026",
                                                        "new_password2": "Fresh-pass-2026"})
        self.assertRedirects(resp, HOME)
        self.partner.refresh_from_db()
        self.assertTrue(self.partner.check_password("Fresh-pass-2026"))


class DeliveryFlowTests(TestCase):
    def setUp(self):
        self.product = make_product("Nova X Pro")
        self.alice, self.bob = make_customer(1), make_customer(2)
        self.ravi, self.suresh = make_partner(1), make_partner(2)
        self.mine = coupon_services.purchase(self.alice, self.product)
        self.theirs = coupon_services.purchase(self.bob, self.product)
        self.waiting = coupon_services.purchase(self.bob, self.product)  # not shipped yet
        order_services.change_status(self.mine, Order.Status.SHIPPED, partner=self.ravi)
        order_services.change_status(self.theirs, Order.Status.SHIPPED, partner=self.suresh)
        self.client.force_login(self.ravi)

    def deliver(self, order=None, **data):
        order = order or self.mine
        payload = {"photo": photo_upload(), "note": "Handed to the customer", **data}
        return self.client.post(reverse("delivery:order", args=[order.pk]), payload)

    def test_partner_sees_only_orders_allocated_to_them(self):
        resp = self.client.get(HOME)
        self.assertEqual([o.pk for o in resp.context["orders"]], [self.mine.pk])
        self.assertContains(resp, "1 Test Street")
        self.assertContains(resp, 'href="tel:+919000000001"')
        self.assertContains(resp, "Deliver &amp; upload photo")
        self.assertEqual(self.client.get(reverse("delivery:order", args=[self.theirs.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("delivery:order", args=[self.waiting.pk])).status_code, 404)

    def test_deliver_with_photo(self):
        resp = self.client.get(reverse("delivery:order", args=[self.mine.pk]))
        self.assertContains(resp, 'capture="environment"')
        resp = self.deliver()
        self.assertRedirects(resp, HOME)
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.status, Order.Status.DELIVERED)
        self.assertIsNotNone(self.mine.delivered_at)
        self.assertEqual(self.mine.delivery_note, "Handed to the customer")
        self.assertTrue(self.mine.delivery_photo.name.startswith(f"delivery_photos/{self.mine.pk}/"))
        # Stored privately, outside the public media folder.
        path = Path(self.mine.delivery_photo.path)
        self.assertTrue(path.is_relative_to(settings.PRIVATE_MEDIA_ROOT))
        self.assertFalse(path.is_relative_to(settings.MEDIA_ROOT))
        resp = self.client.get(HOME)
        self.assertEqual(list(resp.context["orders"]), [])
        self.assertEqual(resp.context["delivered_today"], 1)
        resp = self.client.get(reverse("delivery:delivered"))
        self.assertEqual([o.pk for o in resp.context["page_obj"]], [self.mine.pk])

    def test_big_photo_is_shrunk_to_a_jpeg_without_exif(self):
        buf = BytesIO()
        exif = Image.Exif()
        exif[0x010F] = "PhoneMaker"  # Make
        Image.new("RGB", (4000, 3000), (10, 120, 200)).save(buf, "PNG", exif=exif)
        upload = SimpleUploadedFile("IMG_0001.png", buf.getvalue(), content_type="image/png")
        self.assertRedirects(self.deliver(photo=upload), HOME)
        self.mine.refresh_from_db()
        with self.mine.delivery_photo.open("rb") as fh, Image.open(fh) as img:
            self.assertEqual(img.format, "JPEG")
            self.assertEqual(max(img.size), 1600)
            self.assertEqual(len(img.getexif()), 0)

    def test_photo_is_required_and_must_be_an_image(self):
        resp = self.client.post(reverse("delivery:order", args=[self.mine.pk]), {"note": "x"})
        self.assertContains(resp, "The delivery wasn")
        fake = SimpleUploadedFile("door.jpg", b"not really a jpeg", content_type="image/jpeg")
        self.assertContains(self.deliver(photo=fake), "doesn")
        pdf = SimpleUploadedFile("proof.pdf", b"%PDF-1.4", content_type="application/pdf")
        self.assertContains(self.deliver(photo=pdf), "Upload a JPG, PNG or WEBP photo.")
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.status, Order.Status.SHIPPED)

    def test_cannot_deliver_someone_elses_or_twice(self):
        self.assertEqual(self.deliver(self.theirs).status_code, 404)
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.status, Order.Status.SHIPPED)
        with self.assertRaisesMessage(order_services.OrderError, "isn't assigned to you"):
            order_services.confirm_delivery(self.theirs, self.ravi, photo_upload())
        self.deliver()
        resp = self.deliver()
        self.assertRedirects(resp, reverse("delivery:order", args=[self.mine.pk]), fetch_redirect_response=False)
        self.assertContains(self.client.get(resp.url), "already marked delivered")

    def test_cancelled_order_cannot_be_delivered(self):
        order_services.change_status(self.mine, Order.Status.CANCELLED)
        self.deliver()
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.status, Order.Status.CANCELLED)
        self.assertFalse(self.mine.delivery_photo)

    def test_reassigned_order_moves_to_the_new_partner(self):
        order_services.reassign_partner(self.mine, self.suresh)
        self.assertEqual(list(self.client.get(HOME).context["orders"]), [])
        self.assertEqual(self.deliver().status_code, 404)

    def test_customer_sees_the_proof_photo(self):
        self.deliver()
        photo_url = reverse("orders:delivery_photo", args=[self.mine.pk])
        self.client.force_login(self.alice)
        resp = self.client.get(self.mine.get_absolute_url())
        self.assertContains(resp, "Proof of delivery")
        self.assertContains(resp, f'src="{photo_url}"')
        self.assertContains(resp, "Handed to the customer")
        resp = self.client.get(photo_url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "image/jpeg")
        self.assertEqual(resp["Cache-Control"], "private, no-store")
        self.assertTrue(resp["Content-Disposition"].startswith("inline"))
        self.assertEqual(b"".join(resp.streaming_content)[:3], b"\xff\xd8\xff")

    def test_photo_permissions(self):
        self.deliver()
        photo_url = reverse("orders:delivery_photo", args=[self.mine.pk])
        for user, expected in ((self.alice, 200), (self.ravi, 200), (make_admin(), 200),
                               (self.bob, 403), (self.suresh, 403)):
            self.client.force_login(user)
            self.assertEqual(self.client.get(photo_url).status_code, expected, user.email)
        self.client.logout()
        self.assertEqual(self.client.get(photo_url).status_code, 302)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("orders:delivery_photo", args=[self.theirs.pk])).status_code, 404)


class PanelPartnerTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)
        self.url = reverse("panel:partner_list")

    def add(self, **data):
        payload = {"full_name": "Ravi Kumar", "email": "Ravi@Example.com", "phone_0": "IN", "phone_1": "98765 11111",
                   "password": "", "is_active": "on", **data}
        return self.client.post(self.url, payload)

    def test_admin_adds_a_partner_and_sees_the_password_once(self):
        resp = self.add()
        partner = User.objects.get(email="ravi@example.com")
        self.assertRedirects(resp, reverse("panel:partner_detail", args=[partner.pk]), fetch_redirect_response=False)
        self.assertEqual(partner.role, User.Role.DELIVERY)
        self.assertEqual((partner.phone, partner.profile.full_name), ("9876511111", "Ravi Kumar"))
        self.assertFalse(partner.is_staff)
        resp = self.client.get(resp.url)
        password = resp.context["new_password"]
        self.assertTrue(password and partner.check_password(password))
        self.assertContains(resp, password)
        self.assertContains(resp, "http://testserver/delivery/login/")
        self.assertIsNone(self.client.get(reverse("panel:partner_detail", args=[partner.pk])).context["new_password"])
        # ...and that password works on the delivery login.
        self.client.logout()
        self.assertRedirects(self.client.post(LOGIN, {"username": "9876511111", "password": password}), HOME)

    def test_typed_password_and_duplicates(self):
        self.add(password="Ravi-delivers-24")
        self.assertTrue(User.objects.get(email="ravi@example.com").check_password("Ravi-delivers-24"))
        make_customer(5)
        resp = self.add(email="c5@test.com", phone_1="9876522222")
        self.assertContains(resp, "Another account already uses this email.")
        resp = self.add(email="new@example.com", phone_1="9000000005")
        self.assertContains(resp, "Another account already uses this phone number.")
        resp = self.add(email="new@example.com", phone_1="9876522222", password="123")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(User.objects.filter(role=User.Role.DELIVERY).count(), 1)

    def test_list_counts_and_detail(self):
        partner = make_partner(1)
        product = make_product()
        customer = make_customer(1)
        shipped = coupon_services.purchase(customer, product)
        done = coupon_services.purchase(customer, product)
        for o in (shipped, done):
            order_services.change_status(o, Order.Status.SHIPPED, partner=partner)
        order_services.confirm_delivery(done, partner, photo_upload())
        resp = self.client.get(self.url)
        row = resp.context["partners"][0]
        self.assertEqual((row.on_the_way, row.delivered), (1, 1))
        self.assertIsNotNone(row.last_delivered)
        resp = self.client.get(reverse("panel:partner_detail", args=[partner.pk]))
        self.assertEqual([o.pk for o in resp.context["on_the_way"]], [shipped.pk])
        self.assertEqual(resp.context["delivered_count"], 1)
        self.assertContains(resp, reverse("orders:delivery_photo", args=[done.pk]))

    def test_edit_deactivate_and_reset_password(self):
        partner = make_partner(1)
        detail = reverse("panel:partner_detail", args=[partner.pk])
        resp = self.client.post(detail, {"full_name": "Partner One", "email": "d1@test.com", "phone_0": "IN",
                                         "phone_1": "8000000001"})  # is_active unticked
        self.assertRedirects(resp, detail)
        partner.refresh_from_db()
        self.assertFalse(partner.is_active)
        self.assertEqual(partner.profile.full_name, "Partner One")
        self.assertEqual(list(self.client.get(reverse("panel:delivery_list")).context["partners"]), [])
        self.client.post(reverse("panel:partner_set_password", args=[partner.pk]), {"new_password": ""})
        new = self.client.get(detail).context["new_password"]
        partner.refresh_from_db()
        self.assertTrue(new and partner.check_password(new))

    def test_partners_are_not_in_the_customer_list(self):
        partner = make_partner(1)
        customer = make_customer(1)
        resp = self.client.get(reverse("panel:user_list"))
        self.assertIn(customer, resp.context["page_obj"])
        self.assertNotIn(partner, resp.context["page_obj"])
        self.assertRedirects(self.client.get(reverse("panel:user_detail", args=[partner.pk])),
                             reverse("panel:partner_detail", args=[partner.pk]))

    def test_only_admins_manage_partners(self):
        partner = make_partner(1)
        for user in (make_customer(1), partner):
            self.client.force_login(user)
            resp = self.client.get(self.url)
            self.assertIn(resp.status_code, (302, 403))
            resp = self.client.post(self.url, {"full_name": "X", "email": "x@x.com", "phone_0": "IN",
                                               "phone_1": "9876533333", "is_active": "on"})
            self.assertIn(resp.status_code, (302, 403))
        self.assertFalse(User.objects.filter(email="x@x.com").exists())
