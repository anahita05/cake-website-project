from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from orders.models import Order

User = get_user_model()

DASHBOARD = "/api/staff/dashboard/"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class StaffDashboardApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password="Str0ng-Passw0rd!",
            is_staff=True,
            email_verified=True,
        )
        self.customer = User.objects.create_user(
            username="customer",
            email="customer@example.com",
            password="Str0ng-Passw0rd!",
        )
        self.client.force_authenticate(user=self.staff)

    def make_order(self, *, status="waiting_for_approval", total="10.00", when=None):
        order = Order.objects.create(
            user=self.customer,
            full_name="Sara Ahmadi",
            phone_number="+1 555 0100",
            city="Tehran",
            delivery_address="Valiasr St, No. 12",
            payment_method="cash",
            status=status,
            total_price=total,
        )
        if when is not None:
            Order.objects.filter(pk=order.pk).update(created_at=when)
        return order

    def test_empty_dashboard(self):
        res = self.client.get(DASHBOARD)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(
            res.data["orders_by_status"],
            {
                "waiting_for_approval": 0,
                "confirmed": 0,
                "preparing": 0,
                "out_for_delivery": 0,
                "delivered": 0,
                "canceled": 0,
            },
        )
        self.assertEqual(res.data["today_orders"], 0)
        self.assertEqual(res.data["revenue"], "0.00")

    def test_dashboard_counts_orders_today_and_revenue_excluding_canceled(self):
        self.make_order(status="waiting_for_approval", total="10.00")
        self.make_order(status="confirmed", total="20.00")
        self.make_order(status="canceled", total="100.00")
        self.make_order(
            status="delivered",
            total="5.00",
            when=timezone.now() - timedelta(days=2),
        )

        res = self.client.get(DASHBOARD)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(
            res.data["orders_by_status"],
            {
                "waiting_for_approval": 1,
                "confirmed": 1,
                "preparing": 0,
                "out_for_delivery": 0,
                "delivered": 1,
                "canceled": 1,
            },
        )
        self.assertEqual(res.data["today_orders"], 3)
        self.assertEqual(res.data["revenue"], "35.00")
