import logging

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

logger = logging.getLogger(__name__)


def _link(user, path: str) -> str:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f"{settings.FRONTEND_URL}{path}?uid={uid}&token={token}"


def send_verification_email(user) -> None:
    """Email a one-hour link that confirms the account's address."""
    url = _link(user, "/verify-email")
    send_mail(
        "Verify your Cake Shop email",
        (
            "Confirm your email address to finish creating your account:\n\n"
            f"{url}\n\n"
            "The link expires in one hour. If you did not create this account, "
            "you can ignore this email."
        ),
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )


def send_password_reset_email(user) -> None:
    """Email a one-hour link that lets the account choose a new password."""
    url = _link(user, "/reset-password")
    send_mail(
        "Reset your Cake Shop password",
        (
            "Open this link to choose a new password:\n\n"
            f"{url}\n\n"
            "If you did not ask for this, you can ignore this email."
        ),
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )
