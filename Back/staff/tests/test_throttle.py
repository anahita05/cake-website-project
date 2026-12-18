from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from staff.throttles import StaffWriteRateThrottle

User = get_user_model()

CATEGORIES = "/api/staff/categories/"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class StaffWriteThrottleTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password="Str0ng-Passw0rd!",
            is_staff=True,
            email_verified=True,
        )
        self.client.force_authenticate(user=self.staff)

    def test_only_writes_are_rate_limited(self):
        with patch.object(
            StaffWriteRateThrottle, "get_rate", return_value="2/hour"
        ):
            for index in range(2):
                res = self.client.post(
                    CATEGORIES,
                    {"name": f"Category {index}"},
                    format="json",
                )
                self.assertEqual(res.status_code, 201, res.data)

            res = self.client.post(
                CATEGORIES, {"name": "Category blocked"}, format="json"
            )
            self.assertEqual(res.status_code, 429)

            # Reads are safe methods and bypass the write throttle.
            self.assertEqual(self.client.get(CATEGORIES).status_code, 200)
            self.assertEqual(self.client.get(CATEGORIES).status_code, 200)
