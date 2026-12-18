from django.db import transaction
from django.utils.text import slugify

from staff.services import record_audit

from .models import Category, Product

_UNSET = object()
CATEGORY_SLUG_MAX_LENGTH = Category._meta.get_field('slug').max_length


class CategoryInUseError(Exception):
    pass


def _category_snapshot(category: Category) -> dict:
    return {
        'name': category.name,
        'slug': category.slug,
        'icon': category.icon,
    }


def _product_snapshot(product: Product) -> dict:
    return {
        'name': product.name,
        'description': product.description,
        'price': str(product.price) if product.price is not None else None,
        'old_price': (
            str(product.old_price)
            if product.old_price is not None
            else None
        ),
        'category': product.category_id,
        'image': product.image.name if product.image else None,
        'is_available': product.is_available,
    }


def _changed_fields(before: dict, after: dict) -> dict:
    return {
        field: {'from': before[field], 'to': after[field]}
        for field in before
        if before[field] != after[field]
    }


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
    record_audit(
        actor=actor,
        action='category.create',
        target_type='category',
        target_id=category.pk,
        changes=_category_snapshot(category),
    )
    return category


@transaction.atomic
def category_update(
    *,
    category: Category,
    name=_UNSET,
    icon=_UNSET,
    actor=None,
) -> Category:
    before = _category_snapshot(category)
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
    changes = _changed_fields(before, _category_snapshot(category))
    if changes:
        record_audit(
            actor=actor,
            action='category.update',
            target_type='category',
            target_id=category.pk,
            changes=changes,
        )
    return category


@transaction.atomic
def category_delete(*, category: Category, actor=None) -> None:
    if Product.objects.filter(category=category).exists():
        raise CategoryInUseError(
            'Cannot delete a category that still has products.'
        )
    snapshot = _category_snapshot(category)
    category_id = category.pk
    category.delete()
    record_audit(
        actor=actor,
        action='category.delete',
        target_type='category',
        target_id=category_id,
        changes=snapshot,
    )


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
    record_audit(
        actor=actor,
        action='product.create',
        target_type='product',
        target_id=product.pk,
        changes=_product_snapshot(product),
    )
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
    before = _product_snapshot(product)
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
    changes = _changed_fields(before, _product_snapshot(product))
    if changes:
        record_audit(
            actor=actor,
            action='product.update',
            target_type='product',
            target_id=product.pk,
            changes=changes,
        )
    return product
