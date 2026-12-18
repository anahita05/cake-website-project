from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from orders.models import Order
from products.models import Category, Product

User = get_user_model()

PASSWORD = "Str0ng-Passw0rd!"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class StaffPermissionMatrixTests(APITestCase):
    def setUp(self):
        cache.clear()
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
        self.category = Category.objects.create(
            name="Cakes", slug="cakes", icon="cake"
        )
        self.product = Product.objects.create(
            name="Chocolate Dream",
            description="Rich chocolate cake",
            price=Decimal("24.50"),
            old_price=Decimal("30.00"),
            image="products/chocolate.jpg",
            category=self.category,
        )
        self.order = Order.objects.create(
            user=self.customer,
            full_name="Sara Ahmadi",
            phone_number="+1 555 0100",
            city="Tehran",
            delivery_address="Valiasr St, No. 12",
            payment_method="cash",
            total_price=Decimal("24.50"),
        )
        # (url, method, owner_only)
        self.routes = [
            ("/api/staff/products/", "get", False),
            ("/api/staff/products/", "post", False),
            (f"/api/staff/products/{self.product.id}/", "get", False),
            (f"/api/staff/products/{self.product.id}/", "patch", False),
            (f"/api/staff/products/{self.product.id}/", "delete", False),
            ("/api/staff/categories/", "get", False),
            ("/api/staff/categories/", "post", False),
            (f"/api/staff/categories/{self.category.id}/", "patch", False),
            (f"/api/staff/categories/{self.category.id}/", "delete", False),
            ("/api/staff/orders/", "get", False),
            (f"/api/staff/orders/{self.order.id}/", "get", False),
            (f"/api/staff/orders/{self.order.id}/status/", "patch", False),
            ("/api/staff/members/", "get", True),
            ("/api/staff/members/", "post", True),
            (f"/api/staff/members/{self.staff.id}/", "patch", True),
            (
                f"/api/staff/members/{self.staff.id}/resend-invite/",
                "post",
                True,
            ),
            ("/api/staff/dashboard/", "get", False),
        ]

    def call(self, client, method, url):
        return getattr(client, method)(url)

    def test_anonymous_gets_401_on_every_staff_route(self):
        for url, method, _ in self.routes:
            res = self.call(APIClient(), method, url)
            self.assertEqual(res.status_code, 401, (method, url, res.data))

    def test_customer_gets_403_on_every_staff_route(self):
        client = APIClient()
        client.force_authenticate(user=self.customer)
        for url, method, _ in self.routes:
            res = self.call(client, method, url)
            self.assertEqual(res.status_code, 403, (method, url, res.data))

    def test_staff_passes_staff_routes_and_gets_403_on_owner_routes(self):
        client = APIClient()
        client.force_authenticate(user=self.staff)
        for url, method, owner_only in self.routes:
            res = self.call(client, method, url)
            if owner_only:
                self.assertEqual(res.status_code, 403, (method, url, res.data))
            else:
                self.assertNotIn(
                    res.status_code, (401, 403), (method, url, res.data)
                )

    def test_owner_passes_every_staff_route(self):
        client = APIClient()
        client.force_authenticate(user=self.owner)
        for url, method, _ in self.routes:
            res = self.call(client, method, url)
            self.assertNotIn(
                res.status_code, (401, 403), (method, url, res.data)
            )
