from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

User = get_user_model()

REGISTER_DATA = {
    "full_name": "Asha Rao",
    "email": "Asha@Example.com",
    "phone_0": "IN",
    "phone_1": "9876543210",
    "password1": "Str0ng-pass!",
    "password2": "Str0ng-pass!",
    "address": "12 MG Road",
    "city": "Bengaluru",
    "pincode": "560001",
}


class UserModelTests(TestCase):
    def test_create_user_normalises_email_and_creates_profile_and_wallet(self):
        user = User.objects.create_user(email="Test@Example.COM", password="x-pass-123", phone="9000000001")
        self.assertEqual(user.email, "test@example.com")
        self.assertTrue(hasattr(user, "profile"))
        self.assertTrue(hasattr(user, "wallet"))
        self.assertEqual(user.role, User.Role.CUSTOMER)
        self.assertFalse(user.is_staff)

    def test_admin_role_implies_staff(self):
        user = User.objects.create_user(email="a@x.com", password="x", phone="9000000002", role=User.Role.ADMIN)
        self.assertTrue(user.is_staff)

    def test_superuser(self):
        user = User.objects.create_superuser(email="root@x.com", password="x", phone="9000000003")
        self.assertTrue(user.is_superuser and user.is_staff)
        self.assertEqual(user.role, User.Role.ADMIN)


class RegisterLoginTests(TestCase):
    def test_register_creates_user_and_logs_in(self):
        resp = self.client.post(reverse("accounts:register"), REGISTER_DATA)
        self.assertEqual(resp.status_code, 302)
        user = User.objects.get(email="asha@example.com")
        self.assertEqual(user.profile.full_name, "Asha Rao")
        self.assertEqual(user.profile.pincode, "560001")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_register_redirects_to_safe_next(self):
        resp = self.client.post(reverse("accounts:register") + "?next=/g/abc/", {**REGISTER_DATA, "next": "/g/abc/"})
        self.assertRedirects(resp, "/g/abc/", fetch_redirect_response=False)

    def test_register_rejects_external_next(self):
        resp = self.client.post(reverse("accounts:register"), {**REGISTER_DATA, "next": "https://evil.com/"})
        self.assertNotIn("evil.com", resp["Location"])

    def test_register_validation(self):
        User.objects.create_user(email="asha@example.com", password="x", phone="9876543210")
        data = {**REGISTER_DATA, "password2": "different"}
        resp = self.client.post(reverse("accounts:register"), data)
        self.assertEqual(resp.status_code, 200)
        form = resp.context["form"]
        self.assertIn("email", form.errors)
        self.assertIn("phone", form.errors)
        self.assertIn("password2", form.errors)

    def test_login_with_email(self):
        User.objects.create_user(email="b@x.com", password="Str0ng-pass!", phone="9000000004")
        resp = self.client.post(reverse("accounts:login"), {"username": "B@x.com", "password": "Str0ng-pass!"})
        self.assertEqual(resp.status_code, 302)

    def test_logout(self):
        User.objects.create_user(email="b@x.com", password="Str0ng-pass!", phone="9000000004")
        self.client.login(email="b@x.com", password="Str0ng-pass!")
        resp = self.client.post(reverse("accounts:logout"))
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)


class ProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="c@x.com", password="Str0ng-pass!", phone="9000000005")
        self.client.login(email="c@x.com", password="Str0ng-pass!")

    def test_edit_profile(self):
        resp = self.client.post(reverse("accounts:profile"), {
            "full_name": "C Person", "phone_0": "IN", "phone_1": "9000000006", "address": "Addr", "city": "Chennai",
            "pincode": "600001"})
        self.assertRedirects(resp, reverse("accounts:profile"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, "9000000006")
        self.assertEqual(self.user.profile.city, "Chennai")

    def test_change_password(self):
        resp = self.client.post(reverse("accounts:password_change"), {
            "old_password": "Str0ng-pass!", "new_password1": "N3w-pass-word!", "new_password2": "N3w-pass-word!"})
        self.assertEqual(resp.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("N3w-pass-word!"))

    def test_password_reset_sends_email(self):
        self.client.logout()
        resp = self.client.post(reverse("accounts:password_reset"), {"email": "c@x.com"})
        self.assertRedirects(resp, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

    def test_password_reset_works_for_account_created_by_a_friend(self):
        # Accounts created while sharing a ticket have no password yet; they must still get a reset email.
        User.objects.create_user(email="friend@x.com", password=None, phone="9000000077")
        resp = self.client.post(reverse("accounts:password_reset"), {"email": "FRIEND@x.com"})
        self.assertRedirects(resp, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["friend@x.com"])


class CountryCodePhoneTests(TestCase):
    def _register(self, email, country, number):
        self.client.logout()  # registering logs you in; start each one logged out
        data = {**REGISTER_DATA, "email": email, "phone_0": country, "phone_1": number}
        return self.client.post(reverse("accounts:register"), data)

    def test_every_country_is_offered_with_india_first(self):
        from accounts.phone import COUNTRY_CHOICES

        self.assertGreater(len(COUNTRY_CHOICES), 240)
        self.assertEqual(COUNTRY_CHOICES[0], ("IN", "India (+91)"))
        self.assertIn(("US", "United States (+1)"), COUNTRY_CHOICES)
        resp = self.client.get(reverse("accounts:register"))
        self.assertContains(resp, "United Arab Emirates (+971)")

    def test_register_stores_country_and_calling_code(self):
        resp = self._register("sam@example.com", "US", "(415) 555-0132")
        self.assertEqual(resp.status_code, 302)
        user = User.objects.get(email="sam@example.com")
        self.assertEqual((user.phone_country, user.country_code, user.phone), ("US", "+1", "4155550132"))
        self.assertEqual(user.full_phone, "+1 4155550132")
        self.assertIn("Phone: +1 4155550132", user.profile.shipping_address())

    def test_number_typed_with_its_country_code_or_trunk_zero(self):
        self._register("a@example.com", "IN", "+91 98765 43210")
        self.assertEqual(User.objects.get(email="a@example.com").phone, "9876543210")
        self._register("b@example.com", "GB", "07911 123456")
        self.assertEqual(User.objects.get(email="b@example.com").phone, "7911123456")

    def test_length_is_checked_per_country(self):
        resp = self._register("short@example.com", "IN", "98765")
        self.assertContains(resp, "Mobile numbers in India have 10 digits after +91")
        resp = self._register("wrong@example.com", "IN", "+44 7911 123456")
        self.assertContains(resp, "doesn&#x27;t start with +91")
        self.assertFalse(User.objects.filter(email__in=["short@example.com", "wrong@example.com"]).exists())

    def test_same_number_allowed_in_another_country_but_not_twice_in_one(self):
        self._register("in@example.com", "IN", "9876543210")
        resp = self._register("pk@example.com", "PK", "9876543210")  # same digits, different country
        self.assertEqual(resp.status_code, 302)
        resp = self._register("dup@example.com", "IN", "98765 43210")
        self.assertContains(resp, "This phone number is already registered")

    def test_profile_can_change_country(self):
        user = User.objects.create_user(email="p@x.com", password="Str0ng-pass!", phone="9000000011")
        self.client.force_login(user)
        resp = self.client.get(reverse("accounts:profile"))
        self.assertContains(resp, 'value="9000000011"')
        self.client.post(reverse("accounts:profile"), {"full_name": "P", "phone_0": "SG", "phone_1": "8123 4567",
                                                       "address": "1 Road", "city": "Singapore", "pincode": "018956"})
        user.refresh_from_db()
        self.assertEqual((user.country_code, user.phone), ("+65", "81234567"))

    def test_find_user_by_phone(self):
        from django.core.exceptions import ValidationError

        from accounts.phone import find_user

        india = User.objects.create_user(email="i@x.com", password="x", phone="9000000021")
        uae = User.objects.create_user(email="u@x.com", password="x", phone="501234567", phone_country="AE")
        self.assertEqual(find_user("+91 90000 00021"), india)
        self.assertEqual(find_user("0091 9000000021"), india)
        self.assertEqual(find_user("9000000021"), india)
        self.assertEqual(find_user("+971 50 123 4567"), uae)
        self.assertEqual(find_user("I@X.COM"), india)
        User.objects.create_user(email="o@x.com", password="x", phone="9000000021", phone_country="NP")
        with self.assertRaisesMessage(ValidationError, "Add the country code"):
            find_user("9000000021")
        with self.assertRaises(ValidationError):
            find_user("+44 9000000021")


class PasswordEyeTests(TestCase):
    def test_login_and_register_pages_load_the_eye_toggle(self):
        for name in ("accounts:login", "accounts:register"):
            resp = self.client.get(reverse(name))
            self.assertContains(resp, "js/password-toggle.js")
            self.assertContains(resp, 'type="password"')
