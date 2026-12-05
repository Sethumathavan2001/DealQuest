"""Emails sent when tickets are shared. Locally they print to the runserver console."""
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from core.templatetags.dq import money0


def notify_ticket_received(request, coupon, new_account=False):
    recipient, sender = coupon.recipient, coupon.owner
    if recipient == sender:
        return
    sender_name = sender.profile.full_name or sender.email
    lines = [
        f"Hello {recipient.profile.full_name or ''},".replace(" ,", ","),
        "",
        f"{sender_name} sent you a Dealquest ticket coupon: {coupon.code}",
        f"Use it to buy any {coupon.ticket_count}-ticket product for {money0(coupon.price)}.",
        "",
    ]
    if new_account:
        uid = urlsafe_base64_encode(force_bytes(recipient.pk))
        token = default_token_generator.make_token(recipient)
        link = request.build_absolute_uri(reverse("accounts:password_reset_confirm", args=[uid, token]))
        lines += [f"{sender_name} created a Dealquest account for you ({recipient.email}).",
                  f"Log in with your email and the password {sender_name} set for you,",
                  "or choose your own password here:", link, ""]
    lines += ["Your ticket is waiting in your Cart:", request.build_absolute_uri(reverse("coupons:cart")), "",
              "Dealquest"]
    send_mail(f"{sender_name} sent you a Dealquest ticket", "\n".join(lines), settings.DEFAULT_FROM_EMAIL,
              [recipient.email], fail_silently=True)
