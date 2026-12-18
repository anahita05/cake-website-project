from decimal import Decimal

from PIL import Image, UnidentifiedImageError
from rest_framework import serializers
from rest_framework.fields import empty

from products.models import Category
from products.serializers import ProductDetailSerializer

MAX_IMAGE_SIZE = 5 * 1024 * 1024
ALLOWED_IMAGE_FORMATS = {'JPEG', 'PNG', 'WEBP'}


class OptionalBooleanField(serializers.BooleanField):
    """Treat an omitted HTML form checkbox as omitted rather than False."""

    def get_value(self, dictionary):
        if self.field_name not in dictionary:
            return empty
        return super().get_value(dictionary)


# =============================================================================
# Products
# =============================================================================

class StaffProductOutputSerializer(ProductDetailSerializer):
    class Meta(ProductDetailSerializer.Meta):
        fields = ProductDetailSerializer.Meta.fields + [
            'created_at',
            'updated_at',
        ]


class StaffProductInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    description = serializers.CharField()
    price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
    )
    old_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True,
    )
    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all()
    )
    image = serializers.ImageField()
    is_available = OptionalBooleanField(required=False)

    def to_internal_value(self, data):
        if hasattr(data, 'get') and data.get('old_price') == '':
            data = data.copy()
            data['old_price'] = None
        return super().to_internal_value(data)

    def validate(self, attrs):
        price = attrs.get(
            'price',
            getattr(self.instance, 'price', None)
            if self.instance is not None
            else None,
        )
        if 'old_price' in attrs:
            old_price = attrs['old_price']
        elif self.instance is not None:
            old_price = self.instance.old_price
        else:
            old_price = None
        if old_price is not None and price is not None and old_price <= price:
            raise serializers.ValidationError(
                {
                    'old_price': (
                        'Old price must be greater than the current price.'
                    )
                }
            )
        return attrs

    def validate_image(self, image):
        if image.size > MAX_IMAGE_SIZE:
            raise serializers.ValidationError(
                'Image must be 5 MB or smaller.'
            )
        try:
            image.seek(0)
            with Image.open(image) as uploaded:
                image_format = uploaded.format
                uploaded.verify()
        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            Image.DecompressionBombError,
        ):
            raise serializers.ValidationError('Upload a valid image file.')
        finally:
            image.seek(0)
        if image_format not in ALLOWED_IMAGE_FORMATS:
            raise serializers.ValidationError(
                'Only JPEG, PNG and WEBP images are allowed.'
            )
        return image


# =============================================================================
# Categories
# =============================================================================

class StaffCategoryInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    icon = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        allow_null=True,
    )

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Category name cannot be blank.')
        qs = Category.objects.filter(name__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                'A category with this name already exists.'
            )
        return value
