from django.db import transaction
from django.utils.text import slugify

from .models import Category, Product

_UNSET = object()
CATEGORY_SLUG_MAX_LENGTH = Category._meta.get_field('slug').max_length


class CategoryInUseError(Exception):
    pass


def _unique_category_slug(name: str, *, exclude_pk=None) -> str:
    base = (
        slugify((name or '').strip())[:CATEGORY_SLUG_MAX_LENGTH].strip('-')
        or 'category'
    )
    candidate = base
    counter = 2
    qs = Category.objects.all()
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    while qs.filter(slug=candidate).exists():
        suffix = f'-{counter}'
        prefix = base[: CATEGORY_SLUG_MAX_LENGTH - len(suffix)].rstrip('-')
        candidate = f'{prefix}{suffix}'
        counter += 1
    return candidate


@transaction.atomic
def category_create(*, name: str, icon=None, actor=None) -> Category:
    name = (name or '').strip()
    category = Category(
        name=name,
        slug=_unique_category_slug(name),
        icon=icon,
    )
    category.full_clean()
    category.save()
    return category


@transaction.atomic
def category_update(
    *,
    category: Category,
    name=_UNSET,
    icon=_UNSET,
    actor=None,
) -> Category:
    if name is not _UNSET:
        name = (name or '').strip()
        if name != category.name:
            category.name = name
            category.slug = _unique_category_slug(
                name, exclude_pk=category.pk
            )
        else:
            category.name = name
    if icon is not _UNSET:
        category.icon = icon
    category.full_clean()
    category.save()
    return category


@transaction.atomic
def category_delete(*, category: Category, actor=None) -> None:
    if Product.objects.filter(category=category).exists():
        raise CategoryInUseError(
            'Cannot delete a category that still has products.'
        )
    category.delete()


@transaction.atomic
def product_create(
    *,
    name: str,
    description: str,
    price,
    category: Category,
    image,
    old_price=None,
    is_available: bool = True,
    actor=None,
) -> Product:
    product = Product(
        name=(name or '').strip(),
        description=description,
        price=price,
        old_price=old_price,
        category=category,
        image=image,
        is_available=is_available,
    )
    product.full_clean()
    product.save()
    return product


@transaction.atomic
def product_update(
    *,
    product: Product,
    name=_UNSET,
    description=_UNSET,
    price=_UNSET,
    old_price=_UNSET,
    category=_UNSET,
    image=_UNSET,
    is_available=_UNSET,
    actor=None,
) -> Product:
    if name is not _UNSET:
        product.name = (name or '').strip()
    if description is not _UNSET:
        product.description = description
    if price is not _UNSET:
        product.price = price
    if old_price is not _UNSET:
        product.old_price = old_price
    if category is not _UNSET:
        product.category = category
    if image is not _UNSET:
        product.image = image
    if is_available is not _UNSET:
        product.is_available = is_available
    product.full_clean()
    product.save()
    return product
