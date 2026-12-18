from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from products.models import Category, Product

User = get_user_model()

CART = "/api/cart/"
CART_ITEMS = "/api/cart/items/"
CART_CLEAR = "/api/cart/clear/"


def cart_item_url(product_id):
    return f"{CART_ITEMS}{product_id}/"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class CartTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="sara", email="sara@example.com", password="Str0ng-Passw0rd!"
        )
        self.other_user = User.objects.create_user(
            username="ali", email="ali@example.com", password="Str0ng-Passw0rd!"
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
        self.other_product = Product.objects.create(
            name="Vanilla Cloud",
            description="Light vanilla cake",
            price=Decimal("18.00"),
            image="products/vanilla.jpg",
            category=self.category,
        )

    def auth(self, user=None):
        self.client.force_authenticate(user=user or self.user)

    def add_item(self, product=None, quantity=None):
        payload = {"product_id": str((product or self.product).id)}
        if quantity is not None:
            payload["quantity"] = quantity
        return self.client.post(CART_ITEMS, payload, format="json")

    # --- auth -------------------------------------------------------------
    def test_endpoints_require_auth(self):
        product_url = cart_item_url(self.product.id)
        self.assertEqual(self.client.get(CART).status_code, 401)
        self.assertEqual(self.add_item().status_code, 401)
        self.assertEqual(
            self.client.patch(product_url, {"quantity": 2}, format="json").status_code,
            401,
        )
        self.assertEqual(self.client.delete(product_url).status_code, 401)
        self.assertEqual(self.client.delete(CART_CLEAR).status_code, 401)

    # --- cart -------------------------------------------------------------
    def test_get_empty_cart(self):
        self.auth()
        res = self.client.get(CART)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["items"], [])
        self.assertEqual(res.data["total"], "0")

    def test_add_item_defaults_to_quantity_one(self):
        self.auth()
        res = self.add_item()
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["quantity"], 1)
        self.assertEqual(res.data["product"]["id"], str(self.product.id))
        self.assertEqual(res.data["item_total"], "24.50")

    def test_add_item_sets_quantity_and_total(self):
        self.auth()
        res = self.add_item(quantity=2)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["quantity"], 2)
        self.assertEqual(res.data["item_total"], "49.00")

        cart = self.client.get(CART).data
        self.assertEqual(len(cart["items"]), 1)
        self.assertEqual(cart["total"], "49.00")

    def test_add_same_item_accumulates_quantity(self):
        self.auth()
        self.add_item(quantity=2)
        res = self.add_item(quantity=3)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["quantity"], 5)

    def test_add_item_clamps_quantity_at_100(self):
        self.auth()
        self.add_item(quantity=60)
        res = self.add_item(quantity=60)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["quantity"], 100)

    def test_add_item_rejects_invalid_quantity(self):
        self.auth()
        for quantity in (0, -1, 101):
            res = self.add_item(quantity=quantity)
            self.assertEqual(res.status_code, 400)
            self.assertIn("quantity", res.data)

    def test_add_item_rejects_unavailable_or_unknown_product(self):
        self.auth()
        unavailable = Product.objects.create(
            name="Sold Out",
            description="Not available",
            price=Decimal("10.00"),
            image="products/sold-out.jpg",
            category=self.category,
            is_available=False,
        )
        self.assertEqual(self.add_item(product=unavailable).status_code, 404)
        res = self.client.post(
            CART_ITEMS,
            {"product_id": "00000000-0000-0000-0000-000000000000"},
            format="json",
        )
        self.assertEqual(res.status_code, 404)

    def test_cart_totals_with_multiple_items(self):
        self.auth()
        self.add_item(quantity=2)
        self.add_item(product=self.other_product, quantity=1)
        cart = self.client.get(CART).data
        self.assertEqual(len(cart["items"]), 2)
        self.assertEqual(cart["total"], "67.00")

    # --- update / remove --------------------------------------------------
    def test_update_item_quantity(self):
        self.auth()
        self.add_item(quantity=1)
        res = self.client.patch(
            cart_item_url(self.product.id), {"quantity": 4}, format="json"
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["quantity"], 4)
        self.assertEqual(res.data["item_total"], "98.00")

    def test_update_item_rejects_invalid_quantity(self):
        self.auth()
        self.add_item()
        for quantity in (0, 101):
            res = self.client.patch(
                cart_item_url(self.product.id), {"quantity": quantity}, format="json"
            )
            self.assertEqual(res.status_code, 400)
            self.assertIn("quantity", res.data)

    def test_update_item_missing_from_cart_or_catalog(self):
        self.auth()
        res = self.client.patch(
            cart_item_url(self.other_product.id), {"quantity": 2}, format="json"
        )
        self.assertEqual(res.status_code, 404)
        res = self.client.patch(
            cart_item_url("00000000-0000-0000-0000-000000000000"),
            {"quantity": 2},
            format="json",
        )
        self.assertEqual(res.status_code, 404)

    def test_update_item_rejects_unavailable_product(self):
        self.auth()
        self.add_item(quantity=1)
        self.product.is_available = False
        self.product.save(update_fields=["is_available"])

        res = self.client.patch(
            cart_item_url(self.product.id), {"quantity": 5}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("error", res.data)
        self.assertEqual(
            self.client.get(CART).data["items"][0]["quantity"], 1
        )

    def test_remove_unavailable_product_still_works(self):
        self.auth()
        self.add_item(quantity=1)
        self.product.is_available = False
        self.product.save(update_fields=["is_available"])

        res = self.client.delete(cart_item_url(self.product.id))
        self.assertEqual(res.status_code, 204)
        self.assertEqual(self.client.get(CART).data["items"], [])

    def test_remove_item(self):
        self.auth()
        self.add_item()
        res = self.client.delete(cart_item_url(self.product.id))
        self.assertEqual(res.status_code, 204)
        self.assertEqual(self.client.get(CART).data["items"], [])

    def test_remove_unknown_product(self):
        self.auth()
        res = self.client.delete(
            cart_item_url("00000000-0000-0000-0000-000000000000")
        )
        self.assertEqual(res.status_code, 404)

    def test_clear_cart(self):
        self.auth()
        self.add_item(quantity=2)
        self.add_item(product=self.other_product)
        res = self.client.delete(CART_CLEAR)
        self.assertEqual(res.status_code, 204)
        cart = self.client.get(CART).data
        self.assertEqual(cart["items"], [])
        self.assertEqual(cart["total"], "0")

    # --- ownership --------------------------------------------------------
    def test_carts_are_isolated_per_user(self):
        self.auth(self.user)
        self.add_item(quantity=2)

        self.auth(self.other_user)
        self.assertEqual(self.client.get(CART).data["items"], [])
        res = self.client.patch(
            cart_item_url(self.product.id), {"quantity": 5}, format="json"
        )
        self.assertEqual(res.status_code, 404)
        self.assertEqual(
            self.client.delete(cart_item_url(self.product.id)).status_code, 204
        )
        self.assertEqual(self.client.delete(CART_CLEAR).status_code, 204)

        self.auth(self.user)
        cart = self.client.get(CART).data
        self.assertEqual(len(cart["items"]), 1)
        self.assertEqual(cart["items"][0]["quantity"], 2)
