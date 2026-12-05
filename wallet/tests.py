from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from wallet import services
from wallet.models import Wallet, WalletTransaction, WithdrawalRequest

User = get_user_model()
T = WalletTransaction.Type


def make_user(email="u@test.com", phone="9000000001", balance=None, **extra):
    user = User.objects.create_user(email=email, password="pass12345!", phone=phone, **extra)
    if balance:
        services.credit(user, balance, T.ADMIN_CREDIT, note="seed")
    return user


class WalletCreationTests(TestCase):
    def test_wallet_auto_created_with_zero_balance(self):
        user = make_user()
        self.assertTrue(Wallet.objects.filter(user=user).exists())
        self.assertEqual(user.wallet.balance, Decimal("0.00"))


class CreditDebitTests(TestCase):
    def setUp(self):
        self.admin = make_user("admin@test.com", "9000000099", is_staff=True)
        self.user = make_user()

    def test_credit_increases_balance_and_logs_transaction(self):
        tx = services.credit(self.user, "100.50", T.ADMIN_CREDIT, note="top up", by=self.admin)
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("100.50"))
        self.assertEqual(tx.amount, Decimal("100.50"))
        self.assertEqual(tx.balance_after, Decimal("100.50"))
        self.assertEqual(tx.created_by, self.admin)
        self.assertEqual(tx.type, T.ADMIN_CREDIT)

    def test_debit_decreases_balance(self):
        services.credit(self.user, 100)
        tx = services.debit(self.user, "40.25", T.PURCHASE, reference="order:1")
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("59.75"))
        self.assertEqual(tx.amount, Decimal("-40.25"))
        self.assertEqual(tx.balance_after, Decimal("59.75"))

    def test_insufficient_balance_raises_and_changes_nothing(self):
        services.credit(self.user, 10)
        with self.assertRaises(services.InsufficientBalance) as ctx:
            services.debit(self.user, 10.01, T.PURCHASE)
        self.assertIn("ask admin to add funds", str(ctx.exception))
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("10.00"))
        self.assertEqual(self.user.wallet.transactions.count(), 1)

    def test_debit_exact_balance_reaches_zero(self):
        services.credit(self.user, 25)
        services.debit(self.user, 25, T.ADMIN_DEBIT)
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("0.00"))

    def test_amount_must_be_positive(self):
        for bad in (0, -5, "abc", "NaN"):
            with self.assertRaises(services.InvalidAmount):
                services.credit(self.user, bad)

    def test_amount_rounded_to_two_places(self):
        tx = services.credit(self.user, "10.005")
        self.assertEqual(tx.amount, Decimal("10.01"))

    def test_wrong_type_direction_rejected(self):
        with self.assertRaises(services.WalletError):
            services.credit(self.user, 10, T.PURCHASE)
        with self.assertRaises(services.WalletError):
            services.debit(self.user, 10, T.REFUND)

    def test_every_change_creates_transaction_and_ledger_matches(self):
        services.credit(self.user, 100)
        services.debit(self.user, 30, T.PURCHASE)
        services.refund(self.user, 30, reference="order:9")
        wallet = Wallet.objects.get(user=self.user)
        total = sum(t.amount for t in wallet.transactions.all())
        self.assertEqual(total, wallet.balance)
        self.assertEqual(wallet.transactions.count(), 3)


class RefundTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_refund_is_idempotent(self):
        first = services.refund(self.user, 50, reference="order:7", note="cancel")
        second = services.refund(self.user, 50, reference="order:7", note="cancel again")
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("50.00"))
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(WalletTransaction.objects.filter(type=T.REFUND).count(), 1)

    def test_different_references_both_refund(self):
        services.refund(self.user, 50, reference="order:7")
        services.refund(self.user, 50, reference="order:8")
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("100.00"))

    def test_refund_requires_reference(self):
        with self.assertRaises(services.WalletError):
            services.refund(self.user, 10, reference="")


class WithdrawalTests(TestCase):
    def setUp(self):
        self.admin = make_user("admin@test.com", "9000000099", is_staff=True)
        self.user = make_user(balance=500)

    def test_request_holds_amount(self):
        req = services.request_withdrawal(self.user, 200, "UPI: user@upi")
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("300.00"))
        self.assertEqual(req.status, WithdrawalRequest.Status.PENDING)
        tx = self.user.wallet.transactions.get(type=T.WITHDRAWAL)
        self.assertEqual(tx.amount, Decimal("-200.00"))
        self.assertEqual(tx.reference, f"withdrawal:{req.pk}")

    def test_request_more_than_balance_fails(self):
        with self.assertRaises(services.InsufficientBalance):
            services.request_withdrawal(self.user, 501, "UPI: user@upi")
        self.assertFalse(WithdrawalRequest.objects.exists())

    def test_reject_returns_money(self):
        req = services.request_withdrawal(self.user, 200, "UPI: user@upi")
        services.reject_withdrawal(req, by=self.admin, note="Invalid UPI")
        self.user.wallet.refresh_from_db()
        req.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("500.00"))
        self.assertEqual(req.status, WithdrawalRequest.Status.REJECTED)
        self.assertEqual(req.processed_by, self.admin)
        self.assertTrue(self.user.wallet.transactions.filter(type=T.REFUND,
                                                             reference=f"withdrawal:{req.pk}").exists())

    def test_approve_keeps_money_deducted(self):
        req = services.request_withdrawal(self.user, 200, "UPI: user@upi")
        services.approve_withdrawal(req, by=self.admin, note="Paid")
        self.user.wallet.refresh_from_db()
        req.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("300.00"))
        self.assertEqual(req.status, WithdrawalRequest.Status.APPROVED)

    def test_cannot_process_twice(self):
        req = services.request_withdrawal(self.user, 200, "UPI: user@upi")
        services.reject_withdrawal(req, by=self.admin)
        with self.assertRaises(services.WalletError):
            services.reject_withdrawal(req, by=self.admin)
        with self.assertRaises(services.WalletError):
            services.approve_withdrawal(req, by=self.admin)
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("500.00"))


class WalletPageTests(TestCase):
    def setUp(self):
        self.user = make_user(balance=300)

    def test_wallet_page_requires_login(self):
        resp = self.client.get(reverse("wallet:home"))
        self.assertEqual(resp.status_code, 302)

    def test_wallet_page_and_withdraw_flow(self):
        self.client.login(email="u@test.com", password="pass12345!")
        resp = self.client.get(reverse("wallet:home"))
        self.assertContains(resp, "300.00")
        resp = self.client.post(reverse("wallet:withdraw"), {"amount": "100", "method": "UPI", "upi": "user@okaxis"})
        self.assertRedirects(resp, reverse("wallet:home"))
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("200.00"))


def png_bytes():
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (20, 30), (10, 120, 60)).save(buf, "PNG")
    return buf.getvalue()


def upload(name="pay.png", content=None, content_type="image/png"):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(name, png_bytes() if content is None else content, content_type=content_type)


class TopUpTests(TestCase):
    def setUp(self):
        from wallet.models import PaymentMethod

        self.admin = make_user("admin@test.com", "9000000099", is_staff=True)
        self.user = make_user()
        self.gpay = PaymentMethod.objects.create(label="Google Pay", details="GPay number: 90000 00000\nName: Shop")
        self.client.force_login(self.user)

    def _start(self, amount="5000"):
        resp = self.client.post(reverse("wallet:add_money"), {"amount": amount})
        from wallet.models import TopUpRequest

        req = TopUpRequest.objects.latest("id")
        self.assertRedirects(resp, reverse("wallet:topup", args=[req.pk]))
        return req

    def _send_proof(self, req, file=None, ref="412345678901"):
        return self.client.post(reverse("wallet:topup", args=[req.pk]),
                                {"paid_via": self.gpay.pk, "transaction_ref": ref, "proof": file or upload()},
                                follow=True)

    def test_full_flow_request_pay_upload_approve(self):
        req = self._start()
        resp = self.client.get(reverse("wallet:topup", args=[req.pk]))
        self.assertContains(resp, "GPay number")
        self.assertContains(resp, "90000 00000")
        self.assertContains(resp, f"DQ-TOPUP-{req.pk}")
        resp = self._send_proof(req)
        self.assertContains(resp, "payment proof for request")
        req.refresh_from_db()
        self.assertEqual(req.status, "IN_REVIEW")
        self.assertEqual(req.paid_via, self.gpay)
        self.assertTrue(req.proof.name.startswith(f"topups/{self.user.pk}/"))
        self.assertEqual(self.user.wallet.balance, Decimal("0.00"))  # nothing added until the admin approves

        self.client.force_login(self.admin)
        resp = self.client.get(reverse("panel:topup_list"))
        self.assertEqual(list(resp.context["page_obj"]), [req])
        self.assertContains(self.client.get(reverse("panel:topup_detail", args=[req.pk])), "Approve &amp; add money")
        self.client.post(reverse("panel:topup_process", args=[req.pk]), {"action": "approve", "admin_note": "Got it"})
        req.refresh_from_db()
        self.assertEqual((req.status, req.processed_by), ("APPROVED", self.admin))
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("5000.00"))
        tx = self.user.wallet.transactions.get(type=T.TOPUP)
        self.assertEqual((tx.amount, tx.reference, tx.created_by), (Decimal("5000.00"), f"topup:{req.pk}", self.admin))
        # Approving twice never adds the money twice.
        resp = self.client.post(reverse("panel:topup_process", args=[req.pk]), {"action": "approve"}, follow=True)
        self.assertContains(resp, "can&#x27;t be approved")
        self.user.wallet.refresh_from_db()
        self.assertEqual(self.user.wallet.balance, Decimal("5000.00"))

    def test_reject_needs_a_reason_and_adds_nothing(self):
        req = self._start()
        self._send_proof(req)
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("panel:topup_process", args=[req.pk]), {"action": "reject", "admin_note": ""},
                                follow=True)
        self.assertContains(resp, "Please give a reason when rejecting")
        self.client.post(reverse("panel:topup_process", args=[req.pk]), {"action": "reject", "admin_note": "Not received"})
        req.refresh_from_db()
        self.assertEqual((req.status, req.admin_note), ("REJECTED", "Not received"))
        self.assertEqual(services.get_balance(self.user), Decimal("0.00"))
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("wallet:topup", args=[req.pk])), "Not received")

    def test_proof_must_be_a_real_pdf_or_image_and_small(self):
        req = self._start()
        for bad in (upload("pay.png", b"not an image"), upload("pay.pdf", b"hello", "application/pdf"),
                    upload("pay.exe", b"MZ...", "application/octet-stream"),
                    upload("pay.html", b"<script>alert(1)</script>", "text/html")):
            resp = self._send_proof(req, bad)
            self.assertContains(resp, "Please fix the highlighted fields")
        with self.settings(PAYMENT_PROOF_MAX_MB=0):
            self.assertContains(self._send_proof(req), "too large")
        req.refresh_from_db()
        self.assertEqual(req.status, "AWAITING_PROOF")
        resp = self._send_proof(req, upload("receipt.pdf", b"%PDF-1.4 demo", "application/pdf"))
        req.refresh_from_db()
        self.assertEqual(req.status, "IN_REVIEW")
        self.assertTrue(req.proof_is_pdf)

    def test_proof_is_private(self):
        req = self._start()
        self._send_proof(req)
        url = reverse("wallet:topup_proof", args=[req.pk])
        resp = self.client.get(url)
        self.assertEqual((resp.status_code, resp["Content-Type"]), (200, "image/png"))
        self.assertIn("inline", resp["Content-Disposition"])
        self.assertEqual(b"".join(resp.streaming_content), png_bytes())
        self.client.force_login(make_user("other@test.com", "9000000002"))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get(reverse("wallet:topup", args=[req.pk])).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertFalse(req.proof.url if req.proof.storage.base_url else False)  # never under /media/

    def test_replacing_proof_removes_the_old_file(self):
        req = self._start()
        with self.captureOnCommitCallbacks(execute=True):
            self._send_proof(req)
        req.refresh_from_db()
        first = req.proof.name
        with self.captureOnCommitCallbacks(execute=True):
            self._send_proof(req, upload("second.png"), ref="999")
        req.refresh_from_db()
        self.assertNotEqual(req.proof.name, first)
        self.assertFalse(req.proof.storage.exists(first))
        self.assertEqual(req.transaction_ref, "999")

    def test_cancel_and_limits(self):
        req = self._start()
        self.client.post(reverse("wallet:topup_cancel", args=[req.pk]))
        req.refresh_from_db()
        self.assertEqual(req.status, "CANCELLED")
        resp = self._send_proof(req)
        self.assertContains(resp, "can&#x27;t be updated")
        for _ in range(3):
            self._start("100")
        resp = self.client.post(reverse("wallet:add_money"), {"amount": "100"}, follow=True)
        self.assertContains(resp, "several open requests")
        resp = self.client.post(reverse("wallet:add_money"), {"amount": "0"})
        self.assertContains(resp, "Please enter a valid amount")

    def test_no_payment_details_means_no_add_money(self):
        self.gpay.is_active = False
        self.gpay.save()
        self.assertContains(self.client.get(reverse("wallet:home")), "Adding money isn't open yet")
        resp = self.client.post(reverse("wallet:add_money"), {"amount": "100"}, follow=True)
        self.assertContains(resp, "hasn&#x27;t added payment details")

    def test_customers_cannot_review_requests(self):
        req = self._start()
        for url in (reverse("panel:topup_list"), reverse("panel:topup_detail", args=[req.pk]),
                    reverse("panel:payment_method_list")):
            self.assertEqual(self.client.get(url).status_code, 403)
        resp = self.client.post(reverse("panel:topup_process", args=[req.pk]), {"action": "approve"})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(services.get_balance(self.user), Decimal("0.00"))


class PaymentDetailsPanelTests(TestCase):
    def setUp(self):
        self.admin = make_user("admin@test.com", "9000000099", is_staff=True)
        self.client.force_login(self.admin)

    def test_add_edit_delete(self):
        from wallet.models import PaymentMethod

        url = reverse("panel:payment_method_list")
        self.client.post(url, {"label": "PhonePe", "kind": "UPI", "details": "Number: 90000 11111",
                               "is_active": "on", "sort_order": "0"})
        method = PaymentMethod.objects.get()
        self.assertEqual(method.detail_rows, [("Number", "90000 11111")])
        self.assertContains(self.client.get(url), "90000 11111")
        self.client.post(reverse("panel:payment_method_edit", args=[method.pk]),
                         {"label": "PhonePe", "kind": "UPI", "details": "UPI ID: shop@ybl", "sort_order": "1"})
        method.refresh_from_db()
        self.assertFalse(method.is_active)
        self.assertEqual(method.details, "UPI ID: shop@ybl")
        self.client.post(reverse("panel:payment_method_delete", args=[method.pk]))
        self.assertFalse(PaymentMethod.objects.exists())


class WithdrawalFormTests(TestCase):
    def setUp(self):
        self.user = make_user(balance=1000)
        self.client.force_login(self.user)

    def _withdraw(self, **data):
        return self.client.post(reverse("wallet:withdraw"), {"amount": "100", **data})

    def test_gpay_number_or_upi_id(self):
        self._withdraw(method="UPI", upi="+91 98765 43210")
        self._withdraw(method="UPI", upi="asha.rao@okicici")
        details = list(WithdrawalRequest.objects.order_by("id").values_list("payout_details", flat=True))
        self.assertEqual(details, ["Google Pay / UPI number: 9876543210", "UPI ID: asha.rao@okicici"])
        resp = self._withdraw(method="UPI", upi="hello")
        self.assertContains(resp, "Enter a 10-digit GPay number or a UPI ID")

    def test_bank_account(self):
        resp = self._withdraw(method="BANK", account_name="Asha Rao", account_number="1234 5678 9012",
                              ifsc="sbin0001234", bank_name="SBI")
        self.assertRedirects(resp, reverse("wallet:home"))
        w = WithdrawalRequest.objects.get()
        self.assertEqual(w.payout_details, "Bank transfer\nName: Asha Rao\nA/C: 123456789012\nIFSC: SBIN0001234\nBank: SBI")
        self.assertEqual(services.get_balance(self.user), Decimal("900.00"))
        resp = self._withdraw(method="BANK", account_name="", account_number="12", ifsc="BAD")
        for msg in ("account holder", "9 to 18 digits", "11-character IFSC"):
            self.assertContains(resp, msg)
