from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from .models import Order, OrderItem
from .services import order_allowed_next_statuses


# =============================================================================
# Input Serializers
# =============================================================================

class OrderCreateInputSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=255)
    phone_number = serializers.CharField(max_length=20)
    city = serializers.CharField(max_length=100)
    delivery_address = serializers.CharField()
    payment_method = serializers.ChoiceField(choices=['cash', 'card', 'online'])
    notes = serializers.CharField(required=False, allow_blank=True, default='')


class OrderStatusInputSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[choice[0] for choice in Order.STATUS_CHOICES]
    )


# =============================================================================
# Output Serializers
# =============================================================================

class OrderItemOutputSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = [
            'product_name', 'quantity',
            'price_at_purchase', 'old_price_at_purchase'
        ]


class OrderOutputSerializer(serializers.ModelSerializer):
    items = OrderItemOutputSerializer(many=True)

    class Meta:
        model = Order
        fields = [
            'id', 'status', 'full_name', 'phone_number',
            'city', 'delivery_address', 'payment_method',
            'notes', 'total_price', 'items',
            'created_at', 'updated_at'
        ]


class StaffOrderListSerializer(serializers.ModelSerializer):
    items_count = serializers.SerializerMethodField()

    @extend_schema_field(serializers.IntegerField())
    def get_items_count(self, obj):
        # Uses the prefetch cache from staff_order_list.
        return len(obj.items.all())

    class Meta:
        model = Order
        fields = [
            'id', 'status', 'full_name', 'phone_number', 'city',
            'payment_method', 'total_price', 'items_count',
            'created_at', 'updated_at',
        ]


class StaffOrderDetailSerializer(OrderOutputSerializer):
    customer_id = serializers.SerializerMethodField()
    customer_email = serializers.SerializerMethodField()
    allowed_next_statuses = serializers.SerializerMethodField()

    @extend_schema_field(serializers.UUIDField(allow_null=True))
    def get_customer_id(self, obj):
        return str(obj.user_id) if obj.user_id else None

    @extend_schema_field(serializers.EmailField(allow_null=True))
    def get_customer_email(self, obj):
        return obj.user.email if obj.user else None

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_allowed_next_statuses(self, obj):
        return order_allowed_next_statuses(obj.status)

    class Meta(OrderOutputSerializer.Meta):
        fields = OrderOutputSerializer.Meta.fields + [
            'customer_id',
            'customer_email',
            'allowed_next_statuses',
        ]