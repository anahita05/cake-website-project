import logging
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.db import IntegrityError, transaction
from django.utils.text import slugify
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)

from cart.models import Cart
from staff.services import record_audit
from .emails import send_staff_invite_email, staff_invite_link

User = get_user_model()
logger = logging.getLogger(__name__)

GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


@transaction.atomic
def user_create(*, email: str, password: str, username: str) -> User:
    # The custom manager lowercases the whole address.
    user = User.objects.create_user(
        username=username,
        email=email,
        password=password,
    )
    # get_or_create guards against double-creation races on Cart.user.
    Cart.objects.get_or_create(user=user)
    return user


class InvalidGoogleCredentialError(Exception):
    pass


def revoke_all_refresh_tokens(user) -> None:
    """Blacklist every refresh token issued to this user."""
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)


def verify_google_credential(credential: str) -> dict:
    if not settings.GOOGLE_OAUTH_CLIENT_ID:
        raise ImproperlyConfigured("GOOGLE_OAUTH_CLIENT_ID is not configured.")

    try:
        claims = id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            settings.GOOGLE_OAUTH_CLIENT_ID,
            clock_skew_in_seconds=10,
        )
    except TransportError:
        # Let the view report a temporary Google verification outage (503).
        raise
    except (ValueError, GoogleAuthError) as exc:
        raise InvalidGoogleCredentialError from exc

    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise InvalidGoogleCredentialError("Wrong issuer.")
    if claims.get("email_verified") is not True:
        raise InvalidGoogleCredentialError("Email is not verified.")
    if not isinstance(claims.get("sub"), str) or not isinstance(claims.get("email"), str):
        raise InvalidGoogleCredentialError("Missing subject or email.")

    return claims


class GoogleEmailAlreadyRegistered(Exception):
    pass


class StaffGoogleLoginNotAllowed(Exception):
    pass


class StaffEmailAlreadyExists(Exception):
    pass


class StaffMemberInactive(Exception):
    pass


class CannotDeactivateSelf(Exception):
    pass


class LastActiveOwner(Exception):
    pass


def _require_owner(actor) -> None:
    if actor is None:
        return
    if (
        not getattr(actor, 'is_authenticated', False)
        or not actor.is_active
        or not actor.is_staff
        or not actor.is_superuser
    ):
        raise PermissionDenied("Owner access required.")


def _unique_staff_username(email: str) -> str:
    base = slugify(email.split('@', 1)[0])[:140].strip('-') or 'staff'
    candidate = base
    counter = 2
    while User.objects.filter(username__iexact=candidate).exists():
        suffix = f'-{counter}'
        prefix = base[:150 - len(suffix)].rstrip('-')
        candidate = f'{prefix}{suffix}'
        counter += 1
    return candidate


@transaction.atomic
def staff_invite(
    *,
    email: str,
    first_name: str = '',
    last_name: str = '',
    actor=None,
) -> tuple[User, str]:
    """Create a staff account with no usable password and invite it."""
    _require_owner(actor)
    normalized_email = (email or '').strip().lower()
    if User.objects.filter(email__iexact=normalized_email).exists():
        raise StaffEmailAlreadyExists(
            "A user with this email already exists."
        )

    user = User(
        username=_unique_staff_username(normalized_email),
        email=normalized_email,
        first_name=(first_name or '').strip(),
        last_name=(last_name or '').strip(),
        is_staff=True,
        is_active=True,
        email_verified=True,
    )
    user.set_unusable_password()
    user.full_clean()
    user.save()

    invite_link = staff_invite_link(user)
    try:
        send_staff_invite_email(user, invite_link=invite_link)
    except Exception:
        # The owner still gets the link in the response as a fallback.
        logger.exception("Could not send staff invite email user=%s", user.pk)
    record_audit(
        actor=actor,
        action='staff.invite',
        target_type='user',
        target_id=user.pk,
        changes={
            'email': user.email,
            'username': user.username,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'is_staff': True,
        },
    )
    return user, invite_link


def staff_resend_invite(*, member: User, actor=None) -> str:
    _require_owner(actor)
    if not member.is_staff:
        raise ValueError("Not a staff member.")
    if not member.is_active:
        raise StaffMemberInactive(
            "Cannot resend an invite to a deactivated member."
        )
    invite_link = staff_invite_link(member)
    try:
        send_staff_invite_email(member, invite_link=invite_link)
    except Exception:
        logger.exception("Could not resend staff invite email user=%s", member.pk)
    record_audit(
        actor=actor,
        action='staff.resend_invite',
        target_type='user',
        target_id=member.pk,
        changes={'email': member.email},
    )
    return invite_link


@transaction.atomic
def staff_set_active(*, member: User, is_active: bool, actor=None) -> User:
    """Activate or deactivate a staff account (owner only)."""
    _require_owner(actor)
    if not member.is_staff:
        raise ValueError("Not a staff member.")

    member = User.objects.select_for_update().get(pk=member.pk)
    if not is_active:
        if actor is not None and actor.pk == member.pk:
            raise CannotDeactivateSelf(
                "You cannot deactivate your own account."
            )
        if member.is_active and member.is_superuser:
            other_active_owners = User.objects.filter(
                is_superuser=True, is_active=True
            ).exclude(pk=member.pk)
            if not other_active_owners.exists():
                raise LastActiveOwner(
                    "Cannot deactivate the last active owner."
                )

    if member.is_active == is_active:
        if not is_active:
            revoke_all_refresh_tokens(member)
        return member

    previous_active = member.is_active
    member.is_active = is_active
    member.save(update_fields=['is_active'])
    if not is_active:
        revoke_all_refresh_tokens(member)
    record_audit(
        actor=actor,
        action='staff.reactivate' if is_active else 'staff.deactivate',
        target_type='user',
        target_id=member.pk,
        changes={
            'is_active': {'from': previous_active, 'to': is_active},
        },
    )
    return member


def user_get_or_create_from_google(
    *, google_id: str, email: str, username: str
) -> User:
    normalized_email = email.strip().lower()

    try:
        with transaction.atomic():
            existing = User.objects.select_for_update().filter(google_id=google_id).first()
            if existing is not None:
                if existing.is_staff:
                    raise StaffGoogleLoginNotAllowed()
                return existing

            email_user = (
                User.objects.select_for_update()
                .filter(email__iexact=normalized_email)
                .first()
            )
            if email_user is not None:
                if email_user.is_staff:
                    raise StaffGoogleLoginNotAllowed()
                if not settings.ALLOW_GOOGLE_ACCOUNT_LINKING:
                    raise GoogleEmailAlreadyRegistered()
                if email_user.google_id and email_user.google_id != google_id:
                    raise GoogleEmailAlreadyRegistered()
                # Google verified this email, so linking is safe.
                email_user.google_id = google_id
                email_user.email_verified = True
                email_user.save(update_fields=["google_id", "email_verified"])
                return email_user

            base_username = slugify(username)[:120] or "google_user"
            user = User.objects.create_user(
                username=f"{base_username}_{uuid.uuid4().hex[:12]}",
                email=normalized_email,
                password=None,
                google_id=google_id,
                email_verified=True,
            )
            Cart.objects.get_or_create(user=user)
            return user

    except IntegrityError:
        # Concurrent first login for the same google_id: the other request won.
        existing = User.objects.filter(google_id=google_id).first()
        if existing is not None:
            return existing
        raise
