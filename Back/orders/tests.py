from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from cart.models import Cart, CartItem
from products.models import Category, Product
from .models import Order, OrderItem

User = get_user_model()

ORDERS = "/api/orders/"
ORDER_CREATE = "/api/orders/create/"


def order_url(order_id):
    return f"{ORDERS}{order_id}/"


PAYLOAD = {
    "full_name": "Sara Ahmadi",
    "phone_number": "+1 555 0100",
    "city": "Tehran",
    "delivery_address": "Valiasr St, No. 12, Unit 3",
    "payment_method": "cash",
    "notes": "Please call on arrival",
}


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class OrderTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="sara", email="sara@example.com", password="Str0ng-Passw0rd!"
        )
        self.other_user = User.objects.create_user(
            username="ali", email="ali@example.com", password="Str0ng-Passw0rd!"
        )
        self.staff_user = User.objects.create_user(
            username="admin",
            email="admin@example.com",
            password="Str0ng-Passw0rd!",
            is_staff=True,
        )
        self.category = Category.objects.create(name="Cakes", slug="cakes")
        self.product = Product.objects.create(
            name="Chocolate Dream",
            description="Rich chocolate cake",
            price=Decimal("24.50"),
            old_price=Decimal("30.00"),
            image="products/chocolate.jpg",
            category=self.category,
        )
        self.second_product = Product.objects.create(
            name="Vanilla Cloud",
            description="Light vanilla cake",
            price=Decimal("18.00"),
            image="products/vanilla.jpg",
            category=self.category,
        )

    def auth(self, user=None):
        self.client.force_authenticate(user=user or self.user)

    def add_to_cart(self, product=None, quantity=2, user=None):
        user = user or self.user
        cart, _ = Cart.objects.get_or_create(user=user)
        return CartItem.objects.create(
            cart=cart, product=product or self.product, quantity=quantity
        )

    def create_order(self, payload=None):
        return self.client.post(ORDER_CREATE, payload or PAYLOAD, format="json")

    # --- auth -------------------------------------------------------------
    def test_endpoints_require_auth(self):
        self.assertEqual(self.client.get(ORDERS).status_code, 401)
        self.assertEqual(self.create_order().status_code, 401)
        self.assertEqual(self.client.get(order_url(1)).status_code, 401)

    # --- create -----------------------------------------------------------
    def test_create_order_snapshots_cart_and_clears_it(self):
        self.auth()
        self.add_to_cart(quantity=2)
        self.add_to_cart(product=self.second_product, quantity=1)

        res = self.create_order()
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["status"], "waiting_for_approval")
        self.assertEqual(res.data["total_price"], "67.00")
        self.assertEqual(res.data["payment_method"], "cash")
        self.assertEqual(len(res.data["items"]), 2)

        items = {item["product_name"]: item for item in res.data["items"]}
        self.assertEqual(items["Chocolate Dream"]["quantity"], 2)
        self.assertEqual(items["Chocolate Dream"]["price_at_purchase"], "24.50")
        self.assertEqual(items["Chocolate Dream"]["old_price_at_purchase"], "30.00")
        self.assertEqual(items["Vanilla Cloud"]["price_at_purchase"], "18.00")

        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(OrderItem.objects.count(), 2)
        self.assertEqual(CartItem.objects.count(), 0)

    def test_order_items_keep_snapshot_after_product_changes(self):
        self.auth()
        self.add_to_cart(quantity=2)
        order_id = self.create_order().data["id"]

        self.product.name = "Renamed Cake"
        self.product.price = Decimal("99.00")
        self.product.save()

        res = self.client.get(order_url(order_id))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["items"][0]["product_name"], "Chocolate Dream")
        self.assertEqual(res.data["items"][0]["price_at_purchase"], "24.50")
        self.assertEqual(res.data["total_price"], "49.00")

    def test_create_order_with_empty_cart_is_400(self):
        self.auth()
        res = self.create_order()
        self.assertEqual(res.status_code, 400)
        self.assertIn("error", res.data)
        self.assertEqual(Order.objects.count(), 0)

    def test_create_order_rejects_unavailable_product(self):
        self.auth()
        self.add_to_cart(quantity=2)
        self.add_to_cart(product=self.second_product, quantity=1)
        self.second_product.is_available = False
        self.second_product.save(update_fields=["is_available"])

        res = self.create_order()
        self.assertEqual(res.status_code, 400)
        self.assertIn("Vanilla Cloud", res.data["error"])
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(OrderItem.objects.count(), 0)
        self.assertEqual(CartItem.objects.count(), 2)

    def test_create_order_validates_required_fields(self):
        self.auth()
        self.add_to_cart()
        res = self.create_order({"city": "Tehran"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("full_name", res.data)
        self.assertIn("phone_number", res.data)
        self.assertIn("payment_method", res.data)
        self.assertEqual(Order.objects.count(), 0)

    def test_create_order_rejects_invalid_payment_method(self):
        self.auth()
        self.add_to_cart()
        res = self.create_order({**PAYLOAD, "payment_method": "bitcoin"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("payment_method", res.data)

    def test_notes_is_optional(self):
        self.auth()
        self.add_to_cart()
        payload = {k: v for k, v in PAYLOAD.items() if k != "notes"}
        res = self.create_order(payload)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["notes"], "")

    # --- list -------------------------------------------------------------
    def test_list_returns_only_own_orders_newest_first(self):
        self.add_to_cart()
        self.auth()
        first_id = self.create_order().data["id"]
        self.add_to_cart()
        second_id = self.create_order().data["id"]

        self.auth(self.other_user)
        self.add_to_cart(user=self.other_user)
        self.create_order()

        self.auth(self.user)
        res = self.client.get(ORDERS)
        self.assertEqual(res.status_code, 200)
        self.assertEqual([o["id"] for o in res.data], [second_id, first_id])

    # --- detail -----------------------------------------------------------
    def test_detail_returns_own_order(self):
        self.add_to_cart()
        self.auth()
        order_id = self.create_order().data["id"]

        res = self.client.get(order_url(order_id))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["id"], order_id)
        self.assertEqual(res.data["city"], "Tehran")

    def test_detail_hides_other_users_order(self):
        self.add_to_cart()
        self.auth()
        order_id = self.create_order().data["id"]

        self.auth(self.other_user)
        res = self.client.get(order_url(order_id))
        self.assertEqual(res.status_code, 404)

    def test_detail_unknown_order_is_404(self):
        self.auth()
        self.assertEqual(self.client.get(order_url(999999)).status_code, 404)

    # --- customer cancel --------------------------------------------------
    def make_order(self):
        self.add_to_cart()
        self.auth()
        res = self.create_order()
        self.assertEqual(res.status_code, 201)
        return res.data["id"]

    def cancel_url(self, order_id):
        return f"{order_url(order_id)}cancel/"

    def status_url(self, order_id):
        return f"{order_url(order_id)}status/"

    def test_customer_can_cancel_waiting_order(self):
        order_id = self.make_order()
        res = self.client.post(self.cancel_url(order_id))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], "canceled")
        self.assertEqual(Order.objects.get(pk=order_id).status, "canceled")

    def test_customer_can_cancel_confirmed_order(self):
        order_id = self.make_order()
        Order.objects.filter(pk=order_id).update(status="confirmed")

        res = self.client.post(self.cancel_url(order_id))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], "canceled")

    def test_customer_cannot_cancel_after_preparation_started(self):
        order_id = self.make_order()
        for status_value in (
            "preparing", "out_for_delivery", "delivered", "canceled"
        ):
            Order.objects.filter(pk=order_id).update(status=status_value)
            res = self.client.post(self.cancel_url(order_id))
            self.assertEqual(res.status_code, 400)
            self.assertIn("error", res.data)
            self.assertEqual(Order.objects.get(pk=order_id).status, status_value)

    def test_cancel_other_users_order_is_404(self):
        order_id = self.make_order()
        self.auth(self.other_user)
        res = self.client.post(self.cancel_url(order_id))
        self.assertEqual(res.status_code, 404)
        self.assertEqual(Order.objects.get(pk=order_id).status, "waiting_for_approval")

    def test_cancel_unknown_order_is_404(self):
        self.auth()
        self.assertEqual(
            self.client.post(self.cancel_url(999999)).status_code, 404
        )

    def test_cancel_requires_auth(self):
        self.assertEqual(
            self.client.post(self.cancel_url(1)).status_code, 401
        )

    # --- staff status -----------------------------------------------------
    def test_staff_can_advance_order_through_allowed_statuses(self):
        order_id = self.make_order()
        self.auth(self.staff_user)
        for status_value in (
            "confirmed", "preparing", "out_for_delivery", "delivered"
        ):
            res = self.client.patch(
                self.status_url(order_id),
                {"status": status_value},
                format="json",
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.data["status"], status_value)
            self.assertEqual(Order.objects.get(pk=order_id).status, status_value)

    def test_staff_status_update_rejects_forbidden_transition(self):
        order_id = self.make_order()
        Order.objects.filter(pk=order_id).update(status="delivered")
        self.auth(self.staff_user)
        res = self.client.patch(
            self.status_url(order_id),
            {"status": "canceled"},
            format="json",
        )
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.data["allowed_next_statuses"], [])
        self.assertEqual(Order.objects.get(pk=order_id).status, "delivered")

    def test_staff_status_update_rejects_invalid_status(self):
        order_id = self.make_order()
        self.auth(self.staff_user)
        res = self.client.patch(
            self.status_url(order_id), {"status": "shipped"}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("status", res.data)
        self.assertEqual(Order.objects.get(pk=order_id).status, "waiting_for_approval")

    def test_non_staff_cannot_update_status(self):
        order_id = self.make_order()
        res = self.client.patch(
            self.status_url(order_id), {"status": "confirmed"}, format="json"
        )
        self.assertEqual(res.status_code, 403)
        self.assertEqual(Order.objects.get(pk=order_id).status, "waiting_for_approval")

    def test_status_update_requires_auth(self):
        self.assertEqual(
            self.client.patch(
                self.status_url(1), {"status": "confirmed"}, format="json"
            ).status_code,
            401,
        )

    def test_staff_status_update_unknown_order_is_404(self):
        self.auth(self.staff_user)
        res = self.client.patch(
            self.status_url(999999), {"status": "confirmed"}, format="json"
        )
        self.assertEqual(res.status_code, 404)
