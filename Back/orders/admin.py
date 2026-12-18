from django.contrib import admin
from django.utils import timezone
from .models import Order, OrderItem

class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product_name',)

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('user', 'status', 'total_price', 'created_at', 'updated_at')
    list_filter = ('status',)
    list_editable = ('status',)
    search_fields = ('user__username', 'user__email')
    inlines = [OrderItemInline]
    actions = [
        'mark_confirmed',
        'mark_preparing',
        'mark_out_for_delivery',
        'mark_delivered',
        'mark_canceled',
    ]

    def _set_status(self, request, queryset, status_value):
        label = dict(Order.STATUS_CHOICES)[status_value]
        updated = queryset.update(status=status_value, updated_at=timezone.now())
        self.message_user(request, f"{updated} order(s) marked as {label}.")

    @admin.action(description="Mark selected orders as confirmed")
    def mark_confirmed(self, request, queryset):
        self._set_status(request, queryset, 'confirmed')

    @admin.action(description="Mark selected orders as preparing")
    def mark_preparing(self, request, queryset):
        self._set_status(request, queryset, 'preparing')

    @admin.action(description="Mark selected orders as out for delivery")
    def mark_out_for_delivery(self, request, queryset):
        self._set_status(request, queryset, 'out_for_delivery')

    @admin.action(description="Mark selected orders as delivered")
    def mark_delivered(self, request, queryset):
        self._set_status(request, queryset, 'delivered')

    @admin.action(description="Cancel selected orders")
    def mark_canceled(self, request, queryset):
        self._set_status(request, queryset, 'canceled')

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        for instance in instances:
            if isinstance(instance, OrderItem) and instance.product:
                instance.product_name = instance.product.name
            instance.save()
        formset.save_m2m()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        order = form.instance
        order.total_price = sum(
            item.price_at_purchase * item.quantity
            for item in order.items.all()
        )
        order.save(update_fields=['total_price'])

@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ('order', 'product_name', 'quantity', 'price_at_purchase')
    list_filter = ('product',)
    search_fields = ('order__user__username', 'product_name')