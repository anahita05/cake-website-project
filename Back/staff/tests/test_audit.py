from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from cart.models import Cart, CartItem
from orders.models import Order
from orders.services import order_create_from_cart
from products.models import Category, Product
from staff.models import AuditLog

from .test_products import image_upload

User = get_user_model()

PRODUCTS = "/api/staff/products/"
CATEGORIES = "/api/staff/categories/"
ORDERS = "/api/staff/orders/"
MEMBERS = "/api/staff/members/"

PASSWORD = "Str0ng-Passw0rd!"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    REQUIRE_EMAIL_VERIFICATION=True,
)
class AuditLogTests(APITestCase):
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
        self.client.force_authenticate(user=self.staff)

    def latest_audit(self):
        return AuditLog.objects.first()

    def test_category_and_product_writes_are_audited(self):
        res = self.client.post(
            CATEGORIES, {"name": "Pies", "icon": "pie"}, format="json"
        )
        self.assertEqual(res.status_code, 201, res.data)
        category_id = res.data["id"]
        audit = self.latest_audit()
        self.assertEqual(audit.actor, self.staff)
        self.assertEqual(audit.action, "category.create")
        self.assertEqual(audit.target_type, "category")
        self.assertEqual(audit.target_id, str(category_id))
        self.assertEqual(
            audit.changes,
            {"name": "Pies", "slug": "pies", "icon": "pie"},
        )

        res = self.client.patch(
            f"{CATEGORIES}{category_id}/",
            {"name": "Sweet Pies", "icon": "cake"},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        audit = self.latest_audit()
        self.assertEqual(audit.action, "category.update")
        self.assertEqual(
            audit.changes,
            {
                "name": {"from": "Pies", "to": "Sweet Pies"},
                "slug": {"from": "pies", "to": "sweet-pies"},
                "icon": {"from": "pie", "to": "cake"},
            },
        )

        res = self.client.post(
            PRODUCTS,
            {
                "name": "Apple Pie",
                "description": "Warm apple pie",
                "price": "18.00",
                "category": str(category_id),
                "image": image_upload(),
            },
            format="multipart",
        )
        self.assertEqual(res.status_code, 201, res.data)
        product_id = res.data["id"]
        audit = self.latest_audit()
        self.assertEqual(audit.actor, self.staff)
        self.assertEqual(audit.action, "product.create")
        self.assertEqual(audit.target_type, "product")
        self.assertEqual(audit.target_id, str(product_id))
        self.assertEqual(audit.changes["name"], "Apple Pie")
        self.assertEqual(audit.changes["price"], "18.00")
        self.assertEqual(audit.changes["category"], category_id)
        self.assertTrue(audit.changes["image"].startswith("products/"))
        self.assertTrue(audit.changes["is_available"])

        res = self.client.patch(
            f"{PRODUCTS}{product_id}/",
            {"name": "Spiced Apple Pie", "is_available": False},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        audit = self.latest_audit()
        self.assertEqual(audit.action, "product.update")
        self.assertEqual(
            audit.changes,
            {
                "name": {"from": "Apple Pie", "to": "Spiced Apple Pie"},
                "is_available": {"from": True, "to": False},
            },
        )

        res = self.client.delete(f"{CATEGORIES}{category_id}/")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.latest_audit().action, "product.update")

        empty = Category.objects.create(name="Empty", slug="empty")
        res = self.client.delete(f"{CATEGORIES}{empty.id}/")
        self.assertEqual(res.status_code, 204)
        audit = self.latest_audit()
        self.assertEqual(audit.action, "category.delete")
        self.assertEqual(audit.target_type, "category")
        self.assertEqual(audit.target_id, str(empty.id))
        self.assertEqual(audit.changes["name"], "Empty")

    def test_order_create_status_and_cancel_are_audited(self):
        cart = Cart.objects.create(user=self.customer)
        product = Product.objects.create(
            name="Cake",
            description="Cake",
            price=Decimal("12.00"),
            image="products/cake.jpg",
            category=self.category,
        )
        CartItem.objects.create(cart=cart, product=product, quantity=2)
        order = order_create_from_cart(
            user=self.customer,
            full_name="Sara Ahmadi",
            phone_number="+1 555 0100",
            city="Tehran",
            delivery_address="Valiasr St, No. 12",
            payment_method="cash",
        )
        audit = self.latest_audit()
        self.assertEqual(audit.actor, self.customer)
        self.assertEqual(audit.action, "order.create")
        self.assertEqual(audit.target_type, "order")
        self.assertEqual(audit.target_id, str(order.pk))
        self.assertEqual(audit.changes["total_price"], "24.00")
        self.assertEqual(audit.changes["item_count"], 1)

        res = self.client.patch(
            f"{ORDERS}{order.pk}/status/",
            {"status": "confirmed"},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        audit = self.latest_audit()
        self.assertEqual(audit.actor, self.staff)
        self.assertEqual(audit.action, "order.status_update")
        self.assertEqual(audit.target_id, str(order.pk))
        self.assertEqual(
            audit.changes,
            {"status": {"from": "waiting_for_approval", "to": "confirmed"}},
        )

        cancel_client = self.client_class()
        cancel_client.force_authenticate(user=self.customer)
        res = cancel_client.post(f"/api/orders/{order.pk}/cancel/")
        self.assertEqual(res.status_code, 200, res.data)
        audit = self.latest_audit()
        self.assertEqual(audit.actor, self.customer)
        self.assertEqual(audit.action, "order.cancel")
        self.assertEqual(
            audit.changes,
            {"status": {"from": "confirmed", "to": "canceled"}},
        )

    def test_staff_invite_activation_and_resend_are_audited(self):
        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            MEMBERS,
            {
                "email": "new.staff@example.com",
                "first_name": "New",
                "last_name": "Staff",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.data)
        member_id = res.data["id"]
        audit = self.latest_audit()
        self.assertEqual(audit.actor, self.owner)
        self.assertEqual(audit.action, "staff.invite")
        self.assertEqual(audit.target_type, "user")
        self.assertEqual(audit.target_id, str(member_id))
        self.assertEqual(audit.changes["email"], "new.staff@example.com")
        self.assertTrue(audit.changes["is_staff"])

        res = self.client.post(f"{MEMBERS}{member_id}/resend-invite/")
        self.assertEqual(res.status_code, 200, res.data)
        audit = self.latest_audit()
        self.assertEqual(audit.action, "staff.resend_invite")
        self.assertEqual(audit.target_id, str(member_id))

        res = self.client.patch(
            f"{MEMBERS}{member_id}/", {"is_active": False}, format="json"
        )
        self.assertEqual(res.status_code, 200, res.data)
        audit = self.latest_audit()
        self.assertEqual(audit.action, "staff.deactivate")
        self.assertEqual(
            audit.changes,
            {"is_active": {"from": True, "to": False}},
        )

        res = self.client.patch(
            f"{MEMBERS}{member_id}/", {"is_active": True}, format="json"
        )
        self.assertEqual(res.status_code, 200, res.data)
        audit = self.latest_audit()
        self.assertEqual(audit.action, "staff.reactivate")
        self.assertEqual(
            audit.changes,
            {"is_active": {"from": False, "to": True}},
        )

    def test_service_without_actor_records_null_actor(self):
        from products.services import category_create

        category_create(name="No Actor")
        audit = self.latest_audit()
        self.assertEqual(audit.action, "category.create")
        self.assertIsNone(audit.actor)
