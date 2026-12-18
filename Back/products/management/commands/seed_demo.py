import uuid
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.db import transaction
from PIL import Image, ImageDraw, ImageFont

from products.models import Category, Product

CATEGORIES = [
    {"slug": "cakes", "name": "Cakes", "icon": "cake"},
    {"slug": "cupcakes", "name": "Cupcakes", "icon": "cupcake"},
    {"slug": "cookies", "name": "Cookies", "icon": "cookie"},
    {"slug": "pies", "name": "Pies", "icon": "pie"},
]

PRODUCTS = [
    {
        "slug": "chocolate-dream",
        "name": "Chocolate Dream",
        "category": "cakes",
        "description": "Layers of dark chocolate sponge with silky ganache.",
        "price": "24.50",
        "old_price": "30.00",
        "rating": "4.80",
        "reviews_count": 42,
        "background": (74, 44, 34),
        "accent": (245, 211, 181),
    },
    {
        "slug": "vanilla-cloud",
        "name": "Vanilla Cloud",
        "category": "cakes",
        "description": "Light vanilla sponge with whipped cream frosting.",
        "price": "18.00",
        "old_price": None,
        "rating": "4.60",
        "reviews_count": 27,
        "background": (240, 228, 205),
        "accent": (255, 250, 240),
    },
    {
        "slug": "strawberry-cupcake",
        "name": "Strawberry Cupcake",
        "category": "cupcakes",
        "description": "Soft cupcake topped with fresh strawberry cream.",
        "price": "4.50",
        "old_price": "5.50",
        "rating": "4.70",
        "reviews_count": 31,
        "background": (248, 209, 216),
        "accent": (214, 75, 101),
    },
    {
        "slug": "lemon-cupcake",
        "name": "Lemon Cupcake",
        "category": "cupcakes",
        "description": "Zesty lemon cupcake with a bright citrus glaze.",
        "price": "4.25",
        "old_price": None,
        "rating": "4.50",
        "reviews_count": 18,
        "background": (250, 238, 186),
        "accent": (248, 209, 60),
    },
    {
        "slug": "double-chocolate-cookie",
        "name": "Double Chocolate Cookie",
        "category": "cookies",
        "description": "Chewy cocoa cookie loaded with chocolate chunks.",
        "price": "2.75",
        "old_price": "3.25",
        "rating": "4.90",
        "reviews_count": 56,
        "background": (92, 62, 48),
        "accent": (214, 169, 126),
    },
    {
        "slug": "oatmeal-raisin-cookie",
        "name": "Oatmeal Raisin Cookie",
        "category": "cookies",
        "description": "Warm oats, cinnamon and plump raisins in every bite.",
        "price": "2.50",
        "old_price": None,
        "rating": "4.40",
        "reviews_count": 22,
        "background": (216, 183, 139),
        "accent": (120, 74, 46),
    },
    {
        "slug": "apple-pie",
        "name": "Apple Pie",
        "category": "pies",
        "description": "Flaky pastry filled with cinnamon-spiced apples.",
        "price": "19.00",
        "old_price": "22.00",
        "rating": "4.70",
        "reviews_count": 35,
        "background": (205, 155, 96),
        "accent": (255, 238, 204),
    },
    {
        "slug": "berry-cheesecake",
        "name": "Berry Cheesecake",
        "category": "pies",
        "description": "Creamy cheesecake with a vibrant mixed berry swirl.",
        "price": "26.00",
        "old_price": None,
        "rating": "4.85",
        "reviews_count": 48,
        "background": (226, 205, 226),
        "accent": (142, 54, 110),
    },
]

DEMO_PRODUCT_NAMESPACE = uuid.UUID("6c1f64c8-0b56-4f2e-9b3a-9f0e2a7c5d41")


def demo_product_id(slug: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_PRODUCT_NAMESPACE, slug)


def render_placeholder(name: str, background, accent) -> bytes:
    width, height = 800, 600
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)

    draw.ellipse((440, -140, 900, 320), fill=accent)
    draw.ellipse((-120, 380, 300, 780), fill=accent)
    draw.rounded_rectangle((170, 310, 630, 450), radius=26, fill=accent)

    try:
        title_font = ImageFont.load_default(size=44)
    except TypeError:
        title_font = ImageFont.load_default()

    title = name.upper()
    bbox = draw.textbbox((0, 0), title, font=title_font)
    text_width = bbox[2] - bbox[0]
    x = max(30, (width - text_width) // 2)
    draw.text((x, 170), title, fill=background, font=title_font)

    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=88)
    return buffer.getvalue()


class Command(BaseCommand):
    help = "Create demo categories and products with generated placeholder images."

    @transaction.atomic
    def handle(self, *args, **options):
        categories = {}
        categories_created = 0
        for data in CATEGORIES:
            category, created = Category.objects.update_or_create(
                slug=data["slug"],
                defaults={"name": data["name"], "icon": data["icon"]},
            )
            categories[category.slug] = category
            categories_created += int(created)

        products_created = 0
        products_updated = 0
        for data in PRODUCTS:
            image_name = f"products/{data['slug']}.jpg"
            if not default_storage.exists(image_name):
                default_storage.save(
                    image_name,
                    ContentFile(
                        render_placeholder(
                            data["name"], data["background"], data["accent"]
                        )
                    ),
                )

            product, created = Product.objects.update_or_create(
                id=demo_product_id(data["slug"]),
                defaults={
                    "name": data["name"],
                    "description": data["description"],
                    "price": data["price"],
                    "old_price": data["old_price"],
                    "image": image_name,
                    "category": categories[data["category"]],
                    "is_available": True,
                    "rating": data["rating"],
                    "reviews_count": data["reviews_count"],
                },
            )
            if created:
                products_created += 1
            else:
                products_updated += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo data ready: {len(CATEGORIES)} categories "
                f"({categories_created} created) and {len(PRODUCTS)} products "
                f"({products_created} created, {products_updated} updated)."
            )
        )
