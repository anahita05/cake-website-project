from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.services import LastActiveOwner, staff_set_active
from cart.models import Cart

User = get_user_model()

MEMBERS = "/api/staff/members/"
LOGIN = "/api/auth/login/"
ME = "/api/auth/me/"
PASSWORD_RESET_CONFIRM = "/api/auth/password-reset/confirm/"

PASSWORD = "Str0ng-Passw0rd!"
NEW_PASSWORD = "Even-Str0nger-Passw0rd!"
FRONTEND_URL = "http://localhost:5173"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    REQUIRE_EMAIL_VERIFICATION=True,
    FRONTEND_URL=FRONTEND_URL,
)
class StaffMemberApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        mail.outbox.clear()
        self.owner = User.objects.create_superuser(
            username="owner",
            email="owner@example.com",
            password=PASSWORD,
        )
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password=PASSWORD,
            is_staff=True,
            email_verified=True,
        )
        self.customer = User.objects.create_user(
            username="customer",
            email="customer@example.com",
            password=PASSWORD,
        )
        self.client.force_authenticate(user=self.owner)

    def invite(self, email="new.staff@example.com", first_name="New", last_name="Staff"):
        return self.client.post(
            MEMBERS,
            {
                "email": email,
                "first_name": first_name,
                "last_name": last_name,
            },
            format="json",
        )

    def link_parts(self, invite_link):
        parsed = urlparse(invite_link)
        query = parse_qs(parsed.query)
        return parsed.path, query["uid"][0], query["token"][0]

    def test_owner_can_invite_staff_without_usable_password(self):
        res = self.invite(
            email="New.Staff@Example.com",
            first_name="  New ",
            last_name=" Staff  ",
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["email"], "new.staff@example.com")
        self.assertTrue(res.data["is_staff"])
        self.assertFalse(res.data["is_owner"])
        self.assertTrue(res.data["is_active"])
        self.assertTrue(res.data["email_verified"])
        self.assertTrue(res.data["username"])
        invite_link = res.data["invite_link"]
        path, uid, token = self.link_parts(invite_link)
        self.assertEqual(path, "/reset-password")
        self.assertTrue(uid)
        self.assertTrue(token)

        member = User.objects.get(email="new.staff@example.com")
        self.assertEqual(member.first_name, "New")
        self.assertEqual(member.last_name, "Staff")
        self.assertFalse(member.has_usable_password())
        self.assertTrue(member.is_staff)
        self.assertTrue(member.email_verified)
        self.assertFalse(Cart.objects.filter(user=member).exists())

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["new.staff@example.com"])
        self.assertIn(invite_link, email.body)

        # The invite link sets the password through the existing reset flow.
        reset_client = APIClient()
        res = reset_client.post(
            PASSWORD_RESET_CONFIRM,
            {"uid": uid, "token": token, "password": NEW_PASSWORD},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        member.refresh_from_db()
        self.assertTrue(member.check_password(NEW_PASSWORD))
        self.assertTrue(member.is_staff)
        self.assertFalse(Cart.objects.filter(user=member).exists())

        res = reset_client.post(
            LOGIN,
            {"email": "new.staff@example.com", "password": NEW_PASSWORD},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data["is_staff"])
        self.assertFalse(res.data["is_owner"])
        self.assertFalse(Cart.objects.filter(user=member).exists())

    def test_invite_link_expires(self):
        res = self.invite()
        _, uid, token = self.link_parts(res.data["invite_link"])
        with override_settings(PASSWORD_RESET_TIMEOUT=-1):
            res = APIClient().post(
                PASSWORD_RESET_CONFIRM,
                {"uid": uid, "token": token, "password": NEW_PASSWORD},
                format="json",
            )
        self.assertEqual(res.status_code, 400)
        member = User.objects.get(email="new.staff@example.com")
        self.assertFalse(member.has_usable_password())

    def test_invite_validates_email_and_names(self):
        for payload, field in (
            ({"email": "not-an-email"}, "email"),
            ({"email": "customer@example.com"}, "email"),
            ({"email": "STAFF@example.com"}, "email"),
            ({"email": "new@example.com", "first_name": "x" * 151}, "first_name"),
            ({"email": "new@example.com", "last_name": "x" * 151}, "last_name"),
        ):
            res = self.client.post(MEMBERS, payload, format="json")
            self.assertEqual(res.status_code, 400, payload)
            self.assertIn(field, res.data)
        self.assertEqual(mail.outbox, [])
        self.assertEqual(
            User.objects.filter(email__in=[
                "customer@example.com", "staff@example.com",
                "new@example.com",
            ]).count(),
            2,
        )

    def test_invite_generates_unique_username_on_collision(self):
        # self.staff already owns username "staff".
        res = self.invite(email="staff@other.example")
        self.assertEqual(res.status_code, 201, res.data)
        member = User.objects.get(email="staff@other.example")
        self.assertEqual(member.username, "staff-2")

    def test_resend_invite_sends_another_link_and_works(self):
        res = self.invite()
        member_id = res.data["id"]
        self.assertEqual(len(mail.outbox), 1)

        res = self.client.post(f"{MEMBERS}{member_id}/resend-invite/")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["message"], "Invite resent.")
        self.assertIn("/reset-password?", res.data["invite_link"])
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[1].to, ["new.staff@example.com"])

        _, uid, token = self.link_parts(res.data["invite_link"])
        res = APIClient().post(
            PASSWORD_RESET_CONFIRM,
            {"uid": uid, "token": token, "password": NEW_PASSWORD},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)

    def test_resend_invite_unknown_or_customer_is_404(self):
        unknown = "00000000-0000-0000-0000-000000000000"
        self.assertEqual(
            self.client.post(f"{MEMBERS}{unknown}/resend-invite/").status_code,
            404,
        )
        res = self.client.post(
            f"{MEMBERS}{self.customer.id}/resend-invite/"
        )
        self.assertEqual(res.status_code, 404)

    def test_resend_invite_rejected_for_deactivated_member(self):
        res = self.invite()
        member_id = res.data["id"]
        res = self.client.patch(
            f"{MEMBERS}{member_id}/", {"is_active": False}, format="json"
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(res.data["is_active"])

        res = self.client.post(f"{MEMBERS}{member_id}/resend-invite/")
        self.assertEqual(res.status_code, 400)
        self.assertIn("error", res.data)

    def test_list_members_is_owner_only_and_paginated(self):
        res = self.client.get(MEMBERS)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            set(res.data), {"count", "next", "previous", "results"}
        )
        emails = {item["email"] for item in res.data["results"]}
        self.assertEqual(emails, {"owner@example.com", "staff@example.com"})
        owner_item = next(
            item for item in res.data["results"]
            if item["email"] == "owner@example.com"
        )
        self.assertTrue(owner_item["is_owner"])
        self.assertNotIn("customer@example.com", emails)

        res = self.client.get(MEMBERS, {"page_size": 1})
        self.assertEqual(res.data["count"], 2)
        self.assertEqual(len(res.data["results"]), 1)
        self.assertIsNotNone(res.data["next"])

    def test_deactivate_revokes_tokens_and_blocks_login_then_reactivate(self):
        refresh = RefreshToken.for_user(self.staff)
        access = str(refresh.access_token)
        refresh_str = str(refresh)
        self.assertTrue(OutstandingToken.objects.filter(user=self.staff).exists())

        # Token is valid before deactivation.
        token_client = APIClient()
        token_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        self.assertEqual(token_client.get(ME).status_code, 200)

        res = self.client.patch(
            f"{MEMBERS}{self.staff.id}/", {"is_active": False}, format="json"
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(res.data["is_active"])
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

        # Still-valid access token is rejected once the user is inactive.
        self.assertEqual(token_client.get(ME).status_code, 401)

        # All refresh tokens are blacklisted and cannot be refreshed.
        self.assertTrue(
            BlacklistedToken.objects.filter(token__user=self.staff).exists()
        )
        self.assertEqual(
            BlacklistedToken.objects.filter(token__user=self.staff).count(),
            OutstandingToken.objects.filter(user=self.staff).count(),
        )
        refresh_client = APIClient()
        refresh_client.cookies["refresh_token"] = refresh_str
        self.assertEqual(refresh_client.post("/api/auth/refresh/").status_code, 401)

        res = APIClient().post(
            LOGIN,
            {"email": "staff@example.com", "password": PASSWORD},
            format="json",
        )
        self.assertEqual(res.status_code, 401)

        # Reactivating restores normal sign-in.
        res = self.client.patch(
            f"{MEMBERS}{self.staff.id}/", {"is_active": True}, format="json"
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data["is_active"])
        res = APIClient().post(
            LOGIN,
            {"email": "staff@example.com", "password": PASSWORD},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)

    def test_owner_cannot_deactivate_themselves(self):
        res = self.client.patch(
            f"{MEMBERS}{self.owner.id}/", {"is_active": False}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("error", res.data)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_active)

    def test_last_active_owner_guard(self):
        # Without an external actor the service still refuses to leave zero
        # active owners.
        with self.assertRaises(LastActiveOwner):
            staff_set_active(member=self.owner, is_active=False)

    def test_staff_service_guards_against_non_owner_actor(self):
        with self.assertRaises(PermissionDenied):
            staff_set_active(
                member=self.owner,
                is_active=False,
                actor=self.staff,
            )

    def test_deactivate_unknown_member_is_404(self):
        unknown = "00000000-0000-0000-0000-000000000000"
        res = self.client.patch(
            f"{MEMBERS}{unknown}/", {"is_active": False}, format="json"
        )
        self.assertEqual(res.status_code, 404)
        res = self.client.patch(
            f"{MEMBERS}{self.customer.id}/", {"is_active": False}, format="json"
        )
        self.assertEqual(res.status_code, 404)

    def test_update_member_requires_boolean_is_active(self):
        res = self.client.patch(
            f"{MEMBERS}{self.staff.id}/", {}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("is_active", res.data)
