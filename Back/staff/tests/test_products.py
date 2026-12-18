from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from products.models import Category, Product

User = get_user_model()

PRODUCTS = "/api/staff/products/"
CATEGORIES = "/api/staff/categories/"


def image_upload(name="cake.jpg", image_format="JPEG", size=None):
    buffer = BytesIO()
    Image.new("RGB", (64, 64), (200, 100, 50)).save(buffer, format=image_format)
    data = buffer.getvalue()
    if size is not None and size > len(data):
        data = data + b"\0" * (size - len(data))
    content_type = {
        "JPEG": "image/jpeg",
        "PNG": "image/png",
        "WEBP": "image/webp",
        "GIF": "image/gif",
    }.get(image_format, "application/octet-stream")
    return SimpleUploadedFile(name, data, content_type=content_type)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class StaffProductApiTests(APITestCase):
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
        self.cakes = Category.objects.create(
            name="Cakes", slug="cakes", icon="cake"
        )
        self.cupcakes = Category.objects.create(
            name="Cupcakes", slug="cupcakes", icon="cupcake"
        )
        self.available = Product.objects.create(
            name="Chocolate Dream",
            description="Rich chocolate cake",
            price=Decimal("24.50"),
            old_price=Decimal("30.00"),
            image="products/chocolate.jpg",
            category=self.cakes,
        )
        self.hidden = Product.objects.create(
            name="Sold Out Cake",
            description="Hidden from storefront",
            price=Decimal("10.00"),
            image="products/sold-out.jpg",
            category=self.cupcakes,
            is_available=False,
        )

    def product_payload(self, **overrides):
        payload = {
            "name": "Vanilla Cloud",
            "description": "Light vanilla cake",
            "price": "18.00",
            "category": str(self.cupcakes.pk),
            "image": image_upload(),
        }
        payload.update(overrides)
        return payload

    def test_endpoints_enforce_staff_permission(self):
        urls = [
            (PRODUCTS, "get"),
            (PRODUCTS, "post"),
            (f"{PRODUCTS}{self.available.id}/", "get"),
            (f"{PRODUCTS}{self.available.id}/", "patch"),
            (CATEGORIES, "get"),
            (CATEGORIES, "post"),
            (f"{CATEGORIES}{self.cakes.id}/", "patch"),
            (f"{CATEGORIES}{self.cakes.id}/", "delete"),
        ]
        for url, method in urls:
            self.assertEqual(
                getattr(self.client, method)(url).status_code,
                401,
                (url, method),
            )
            self.client.force_authenticate(user=self.customer)
            self.assertEqual(
                getattr(self.client, method)(url).status_code,
                403,
                (url, method),
            )
            self.client.force_authenticate(user=None)

    def test_list_includes_unavailable_and_has_pagination_shape(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.get(PRODUCTS)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            set(res.data), {"count", "next", "previous", "results"}
        )
        self.assertEqual(res.data["count"], 2)
        names = {item["name"] for item in res.data["results"]}
        self.assertEqual(names, {"Chocolate Dream", "Sold Out Cake"})

    def test_list_filters_search_category_and_availability(self):
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(
            [p["name"] for p in self.client.get(PRODUCTS, {"search": "choc"}).data["results"]],
            ["Chocolate Dream"],
        )
        self.assertEqual(
            [p["name"] for p in self.client.get(PRODUCTS, {"category": "cupcakes"}).data["results"]],
            ["Sold Out Cake"],
        )
        self.assertEqual(
            [p["name"] for p in self.client.get(PRODUCTS, {"is_available": "false"}).data["results"]],
            ["Sold Out Cake"],
        )
        self.assertEqual(
            [p["name"] for p in self.client.get(PRODUCTS, {"is_available": "true"}).data["results"]],
            ["Chocolate Dream"],
        )

    def test_list_rejects_invalid_availability_filter(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.get(PRODUCTS, {"is_available": "maybe"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("is_available", res.data)

    def test_list_page_size(self):
        for index in range(3):
            Product.objects.create(
                name=f"Extra {index}",
                description="Extra",
                price=Decimal("5.00"),
                image="products/x.jpg",
                category=self.cakes,
            )
        self.client.force_authenticate(user=self.staff)
        res = self.client.get(PRODUCTS, {"page_size": 2})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["count"], 5)
        self.assertEqual(len(res.data["results"]), 2)
        self.assertIsNotNone(res.data["next"])

    def test_detail_reports_unavailable_product(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.get(f"{PRODUCTS}{self.hidden.id}/")
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data["is_available"])
        self.assertEqual(res.data["description"], "Hidden from storefront")

    def test_detail_unknown_product_is_404(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.get(
            f"{PRODUCTS}00000000-0000-0000-0000-000000000000/"
        )
        self.assertEqual(res.status_code, 404)

    def test_staff_can_create_product(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.post(
            PRODUCTS, self.product_payload(), format="multipart"
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["name"], "Vanilla Cloud")
        self.assertEqual(res.data["price"], "18.00")
        self.assertTrue(res.data["is_available"])
        self.assertTrue(
            res.data["image"].startswith("http://testserver/media/products/")
        )
        self.assertTrue(Product.objects.filter(name="Vanilla Cloud").exists())

    def test_create_product_allows_old_price_and_unavailable(self):
        self.client.force_authenticate(user=self.staff)
        payload = self.product_payload(
            old_price="22.00",
            is_available="false",
            description="  Light vanilla cake  ",
        )
        res = self.client.post(PRODUCTS, payload, format="multipart")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["old_price"], "22.00")
        self.assertFalse(res.data["is_available"])
        self.assertEqual(res.data["description"], "Light vanilla cake")

    def test_create_product_validates_fields(self):
        self.client.force_authenticate(user=self.staff)
        cases = [
            ({"name": "   "}, "name"),
            ({"name": "x" * 101}, "name"),
            ({"price": "0"}, "price"),
            ({"price": "-1.00"}, "price"),
            ({"price": "1.234"}, "price"),
            ({"old_price": "18.00"}, "old_price"),
            ({"old_price": "10.00"}, "old_price"),
            ({"category": "999999"}, "category"),
        ]
        for overrides, field in cases:
            payload = self.product_payload(**overrides)
            res = self.client.post(PRODUCTS, payload, format="multipart")
            self.assertEqual(res.status_code, 400, (overrides, res.data))
            self.assertIn(field, res.data, (overrides, res.data))
        self.assertFalse(Product.objects.filter(name="Vanilla Cloud").exists())

    def test_create_product_requires_image(self):
        self.client.force_authenticate(user=self.staff)
        payload = self.product_payload()
        payload.pop("image")
        res = self.client.post(PRODUCTS, payload, format="multipart")
        self.assertEqual(res.status_code, 400)
        self.assertIn("image", res.data)

    def test_create_product_rejects_fake_extension(self):
        self.client.force_authenticate(user=self.staff)
        payload = self.product_payload(
            image=SimpleUploadedFile(
                "fake.jpg", b"not really an image", content_type="image/jpeg"
            )
        )
        res = self.client.post(PRODUCTS, payload, format="multipart")
        self.assertEqual(res.status_code, 400)
        self.assertIn("image", res.data)

    def test_create_product_rejects_gif_format(self):
        self.client.force_authenticate(user=self.staff)
        payload = self.product_payload(
            image=image_upload(name="cake.gif", image_format="GIF")
        )
        res = self.client.post(PRODUCTS, payload, format="multipart")
        self.assertEqual(res.status_code, 400)
        self.assertIn("image", res.data)

    def test_create_product_rejects_oversized_image(self):
        self.client.force_authenticate(user=self.staff)
        payload = self.product_payload(
            image=image_upload(size=5 * 1024 * 1024 + 1)
        )
        res = self.client.post(PRODUCTS, payload, format="multipart")
        self.assertEqual(res.status_code, 400)
        self.assertIn("image", res.data)

    def test_create_product_accepts_png_and_webp(self):
        self.client.force_authenticate(user=self.staff)
        for fmt, ext in (("PNG", "png"), ("WEBP", "webp")):
            res = self.client.post(
                PRODUCTS,
                self.product_payload(
                    name=f"{fmt} Cake",
                    image=image_upload(name=f"cake.{ext}", image_format=fmt),
                ),
                format="multipart",
            )
            self.assertEqual(res.status_code, 201, (fmt, res.data))

    def test_patch_product_updates_fields_without_new_image(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.patch(
            f"{PRODUCTS}{self.available.id}/",
            {
                "name": "Renamed Cake",
                "price": "20.00",
                "old_price": "25.00",
                "is_available": "false",
            },
            format="multipart",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["name"], "Renamed Cake")
        self.assertEqual(res.data["price"], "20.00")
        self.assertFalse(res.data["is_available"])
        self.assertEqual(
            res.data["image"],
            "http://testserver/media/products/chocolate.jpg",
        )

    def test_patch_product_rejects_old_price_not_greater_than_existing_price(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.patch(
            f"{PRODUCTS}{self.available.id}/",
            {"old_price": "20.00"},
            format="multipart",
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("old_price", res.data)

    def test_patch_product_rejects_price_not_less_than_existing_old_price(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.patch(
            f"{PRODUCTS}{self.available.id}/",
            {"price": "35.00"},
            format="multipart",
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("old_price", res.data)

    def test_patch_product_can_clear_old_price(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.patch(
            f"{PRODUCTS}{self.available.id}/",
            {"old_price": ""},
            format="multipart",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIsNone(res.data["old_price"])

    def test_patch_product_can_clear_old_price_with_json_null(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.patch(
            f"{PRODUCTS}{self.available.id}/",
            {"old_price": None},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIsNone(res.data["old_price"])

    def test_patch_product_can_replace_image(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.patch(
            f"{PRODUCTS}{self.available.id}/",
            {"image": image_upload(name="new.png", image_format="PNG")},
            format="multipart",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data["image"].endswith(".png"))

    def test_product_delete_is_not_allowed(self):
        self.client.force_authenticate(user=self.staff)
        res = self.client.delete(f"{PRODUCTS}{self.available.id}/")
        self.assertEqual(res.status_code, 405)
        self.assertTrue(Product.objects.filter(pk=self.available.pk).exists())


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class StaffCategoryApiTests(APITestCase):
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

    def test_list_categories(self):
        Category.objects.create(name="Cakes", slug="cakes", icon="cake")
        res = self.client.get(CATEGORIES)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["slug"], "cakes")

    def test_create_category_generates_unique_slug(self):
        res = self.client.post(CATEGORIES, {"name": "Cakes"}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["slug"], "cakes")

        res = self.client.post(CATEGORIES, {"name": "Cakes!"}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["slug"], "cakes-2")

    def test_create_category_trims_and_truncates_slug(self):
        res = self.client.post(
            CATEGORIES,
            {"name": "  Very Special Cakes  ", "icon": "cake"},
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["name"], "Very Special Cakes")
        self.assertEqual(res.data["slug"], "very-special-cakes")
        self.assertEqual(res.data["icon"], "cake")

        long_name = "A" * 100
        res = self.client.post(CATEGORIES, {"name": long_name}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertLessEqual(len(res.data["slug"]), 50)

    def test_create_category_rejects_blank_or_duplicate_name(self):
        Category.objects.create(name="Cakes", slug="cakes")
        for payload in (
            {"name": "   "},
            {"name": ""},
            {"name": "cakes"},
            {"name": "Cakes"},
        ):
            res = self.client.post(CATEGORIES, payload, format="json")
            self.assertEqual(res.status_code, 400, payload)

    def test_update_category_name_regenerates_unique_slug_and_icon(self):
        Category.objects.create(name="Cakes", slug="cakes")
        breads = Category.objects.create(name="Breads", slug="breads")
        res = self.client.patch(
            f"{CATEGORIES}{breads.id}/",
            {"name": "Cakes!"},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["slug"], "cakes-2")

        res = self.client.patch(
            f"{CATEGORIES}{breads.id}/",
            {"icon": "bread"},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["icon"], "bread")
        self.assertEqual(res.data["slug"], "cakes-2")

    def test_update_category_rejects_duplicate_name(self):
        Category.objects.create(name="Cakes", slug="cakes")
        breads = Category.objects.create(name="Breads", slug="breads")
        res = self.client.patch(
            f"{CATEGORIES}{breads.id}/",
            {"name": "cakes"},
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("name", res.data)

    def test_delete_empty_category(self):
        category = Category.objects.create(name="Empty", slug="empty")
        res = self.client.delete(f"{CATEGORIES}{category.id}/")
        self.assertEqual(res.status_code, 204)
        self.assertFalse(Category.objects.filter(pk=category.id).exists())

    def test_delete_category_with_products_returns_409(self):
        category = Category.objects.create(name="Cakes", slug="cakes")
        Product.objects.create(
            name="Cake",
            description="Cake",
            price=Decimal("10.00"),
            image="products/cake.jpg",
            category=category,
        )
        res = self.client.delete(f"{CATEGORIES}{category.id}/")
        self.assertEqual(res.status_code, 409)
        self.assertIn("products", res.data["error"])
        self.assertTrue(Category.objects.filter(pk=category.id).exists())

    def test_category_not_found(self):
        self.assertEqual(
            self.client.patch(f"{CATEGORIES}999999/", {"name": "X"}, format="json").status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(f"{CATEGORIES}999999/").status_code,
            404,
        )
