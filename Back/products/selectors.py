import uuid
from django.db.models import Q, QuerySet
from .models import Product

def  product_list(*, category_slug : str = None) -> QuerySet:
    products = Product.objects.filter(is_available=True).select_related('category').order_by('-created_at')

    if category_slug:
        products = products.filter(category__slug=category_slug)

    return products

def product_detail(*, product_id : uuid.UUID) -> Product:
    return Product.objects.select_related('category').get(id=product_id)


def staff_product_list(
    *,
    search: str = None,
    category_slug: str = None,
    is_available: bool = None,
) -> QuerySet:
    """Staff catalog listing: includes unavailable products, newest first."""
    products = Product.objects.select_related('category').order_by('-created_at')
    if search:
        products = products.filter(
            Q(name__icontains=search) | Q(description__icontains=search)
        )
    if category_slug:
        products = products.filter(category__slug=category_slug)
    if is_available is not None:
        products = products.filter(is_available=is_available)
    return products


def staff_product_detail(*, product_id: uuid.UUID) -> Product:
    return Product.objects.select_related('category').get(id=product_id)
