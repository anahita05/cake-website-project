from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from orders.models import Order

User = get_user_model()


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class StaffRoleApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.customer = User.objects.create_user(
            username="customer",
            email="customer@example.com",
            password="Str0ng-Passw0rd!",
        )
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password="Str0ng-Passw0rd!",
            is_staff=True,
            email_verified=True,
        )
        self.owner = User.objects.create_superuser(
            username="owner",
            email="owner@example.com",
            password="Str0ng-Passw0rd!",
        )
        self.order = Order.objects.create(
            user=self.customer,
            full_name="Sara Ahmadi",
            phone_number="+1 555 0100",
            city="Tehran",
            delivery_address="Valiasr St, No. 12",
            payment_method="cash",
        )
        self.staff_status_url = f"/api/staff/orders/{self.order.id}/status/"
        self.legacy_status_url = f"/api/orders/{self.order.id}/status/"

    def test_staff_status_endpoint_rejects_anonymous(self):
        res = self.client.patch(
            self.staff_status_url, {"status": "confirmed"}, format="json"
        )
        self.assertEqual(res.status_code, 401)

    def test_staff_status_endpoint_rejects_customer(self):
        self.client.force_authenticate(user=self.customer)
        res = self.client.patch(
            self.staff_status_url, {"status": "confirmed"}, format="json"
        )
        self.assertEqual(res.status_code, 403)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "waiting_for_approval")

    def test_staff_status_endpoint_allows_staff_and_owner(self):
        for user in (self.staff, self.owner):
            self.client.force_authenticate(user=user)
            res = self.client.patch(
                self.staff_status_url, {"status": "confirmed"}, format="json"
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.data["status"], "confirmed")
            Order.objects.filter(pk=self.order.pk).update(
                status="waiting_for_approval"
            )

    def test_legacy_staff_status_endpoint_still_works(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.patch(
            self.legacy_status_url, {"status": "confirmed"}, format="json"
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], "confirmed")

    def test_staff_status_endpoint_rejects_invalid_status(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.patch(
            self.staff_status_url, {"status": "shipped"}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("status", res.data)

    def test_staff_status_endpoint_unknown_order_is_404(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.patch(
            "/api/staff/orders/999999/status/",
            {"status": "confirmed"},
            format="json",
        )
        self.assertEqual(res.status_code, 404)
