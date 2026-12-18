from decimal import Decimal
from io import StringIO
from pathlib import Path
import tempfile

from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from .models import Category, Product

PRODUCTS = "/api/products/"
CATEGORIES = "/api/products/categories/"


def product_url(product_id):
    return f"{PRODUCTS}{product_id}/"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class ProductTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.cakes = Category.objects.create(
            name="Cakes", slug="cakes", icon="cake"
        )
        self.cupcakes = Category.objects.create(
            name="Cupcakes", slug="cupcakes", icon="cupcake"
        )
        self.chocolate = Product.objects.create(
            name="Chocolate Dream",
            description="Rich chocolate cake",
            price=Decimal("24.50"),
            old_price=Decimal("30.00"),
            image="products/chocolate.jpg",
            category=self.cakes,
            rating=Decimal("4.70"),
            reviews_count=12,
        )
        self.vanilla = Product.objects.create(
            name="Vanilla Cloud",
            description="Light vanilla cake",
            price=Decimal("18.00"),
            image="products/vanilla.jpg",
            category=self.cupcakes,
        )
        self.unavailable = Product.objects.create(
            name="Sold Out",
            description="Gone for now",
            price=Decimal("10.00"),
            image="products/sold-out.jpg",
            category=self.cakes,
            is_available=False,
        )

    # --- list -------------------------------------------------------------
    def test_list_is_public_and_only_available_products(self):
        res = self.client.get(PRODUCTS)
        self.assertEqual(res.status_code, 200)
        names = [item["name"] for item in res.data]
        self.assertCountEqual(names, ["Chocolate Dream", "Vanilla Cloud"])
        self.assertNotIn("Sold Out", names)

    def test_list_filters_by_category_slug(self):
        res = self.client.get(PRODUCTS, {"category": "cupcakes"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual([item["name"] for item in res.data], ["Vanilla Cloud"])

    def test_list_unknown_category_is_empty(self):
        res = self.client.get(PRODUCTS, {"category": "nope"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data, [])

    def test_list_builds_absolute_image_url(self):
        res = self.client.get(PRODUCTS)
        by_name = {item["name"]: item for item in res.data}
        self.assertEqual(
            by_name["Chocolate Dream"]["image"],
            "http://testserver/media/products/chocolate.jpg",
        )

    def test_list_item_shape(self):
        res = self.client.get(PRODUCTS)
        item = next(i for i in res.data if i["name"] == "Chocolate Dream")
        self.assertEqual(
            set(item),
            {
                "id", "name", "price", "old_price", "image",
                "category", "is_available",
            },
        )
        self.assertEqual(item["price"], "24.50")
        self.assertEqual(item["old_price"], "30.00")
        self.assertEqual(
            set(item["category"]), {"id", "name", "slug", "icon"}
        )
        self.assertEqual(item["category"]["id"], self.cakes.id)
        self.assertEqual(item["category"]["name"], "Cakes")
        self.assertEqual(item["category"]["slug"], "cakes")
        self.assertEqual(item["category"]["icon"], "cake")
        self.assertTrue(item["is_available"])

    # --- detail -----------------------------------------------------------
    def test_detail_returns_detail_fields(self):
        res = self.client.get(product_url(self.chocolate.id))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["description"], "Rich chocolate cake")
        self.assertEqual(res.data["rating"], "4.70")
        self.assertEqual(res.data["reviews_count"], 12)
        self.assertEqual(res.data["name"], "Chocolate Dream")

    def test_detail_unknown_product_is_404(self):
        res = self.client.get(
            product_url("00000000-0000-0000-0000-000000000000")
        )
        self.assertEqual(res.status_code, 404)

    def test_detail_unavailable_product_still_resolves(self):
        res = self.client.get(product_url(self.unavailable.id))
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data["is_available"])

    # --- categories -------------------------------------------------------
    def test_categories_list(self):
        res = self.client.get(CATEGORIES)
        self.assertEqual(res.status_code, 200)
        by_slug = {item["slug"]: item for item in res.data}
        self.assertEqual(set(by_slug), {"cakes", "cupcakes"})
        self.assertEqual(
            set(by_slug["cakes"]), {"id", "name", "slug", "icon"}
        )
        self.assertEqual(by_slug["cakes"]["id"], self.cakes.id)
        self.assertEqual(by_slug["cakes"]["name"], "Cakes")
        self.assertEqual(by_slug["cakes"]["icon"], "cake")
        self.assertEqual(by_slug["cupcakes"]["icon"], "cupcake")

    def test_category_without_icon_returns_null(self):
        Category.objects.create(name="Breads", slug="breads")
        res = self.client.get(CATEGORIES)
        item = next(i for i in res.data if i["slug"] == "breads")
        self.assertIsNone(item["icon"])

    def test_product_without_image_has_null_image(self):
        product = Product.objects.create(
            name="No Photo",
            description="No image yet",
            price=Decimal("5.00"),
            category=self.cakes,
        )
        res = self.client.get(PRODUCTS)
        item = next(i for i in res.data if i["id"] == str(product.id))
        self.assertIsNone(item["image"])


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class SeedDemoCommandTests(APITestCase):
    def test_seed_is_idempotent_and_generates_placeholder_images(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root
        ):
            out = StringIO()
            call_command("seed_demo", stdout=out)
            self.assertIn("Demo data ready", out.getvalue())
            self.assertEqual(Category.objects.count(), 4)
            self.assertEqual(Product.objects.count(), 8)

            first_ids = set(Product.objects.values_list("id", flat=True))
            for product in Product.objects.all():
                image_path = Path(media_root) / product.image.name
                self.assertTrue(image_path.is_file(), product.name)
                with Image.open(image_path) as image:
                    self.assertEqual(image.size, (800, 600))
                    self.assertEqual(image.format, "JPEG")

            call_command("seed_demo", stdout=StringIO())
            self.assertEqual(Category.objects.count(), 4)
            self.assertEqual(Product.objects.count(), 8)
            self.assertEqual(
                set(Product.objects.values_list("id", flat=True)), first_ids
            )

    def test_seeded_catalog_is_publicly_listed(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root
        ):
            call_command("seed_demo", stdout=StringIO())
            res = self.client.get(PRODUCTS)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(len(res.data), 8)
            for item in res.data:
                self.assertTrue(item["is_available"])
                self.assertTrue(item["image"].startswith("http://testserver/media/"))
