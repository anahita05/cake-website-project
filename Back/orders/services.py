from django.db import transaction
from django.utils import timezone
from django.contrib.auth import get_user_model

from cart.models import Cart
from .models import Order, OrderItem
from cart.services import cart_clear
from staff.services import record_audit

User = get_user_model()

ORDER_STATUS_TRANSITIONS = {
    'waiting_for_approval': ('confirmed', 'canceled'),
    'confirmed': ('preparing', 'canceled'),
    'preparing': ('out_for_delivery', 'canceled'),
    'out_for_delivery': ('delivered', 'canceled'),
    'delivered': (),
    'canceled': (),
}


class InvalidOrderTransition(ValueError):
    """Raised when a status change is not part of the order flow."""

    def __init__(self, current_status: str, new_status: str):
        self.current_status = current_status
        self.new_status = new_status
        self.allowed_next_statuses = order_allowed_next_statuses(current_status)
        super().__init__(
            f"Cannot change order status from '{current_status}' "
            f"to '{new_status}'."
        )


def order_allowed_next_statuses(status: str) -> list[str]:
    return list(ORDER_STATUS_TRANSITIONS.get(status, ()))


@transaction.atomic
def order_create_from_cart(*, 
    user: User,
    full_name: str, 
    phone_number: str, 
    city: str, 
    delivery_address: str, 
    payment_method: str,
    notes: str = None
) -> Order:
    
    cart, _ = Cart.objects.select_for_update().get_or_create(user=user)
    cart_items = cart.items.select_related('product').all()

    if not cart_items:
        raise ValueError("Cart is empty. Cannot create an order.")

    unavailable = sorted(
        item.product.name if item.product else "Unknown product"
        for item in cart_items
        if not item.product or not item.product.is_available
    )
    if unavailable:
        raise ValueError(
            "Some products are no longer available: " + ", ".join(unavailable)
        )
    
    order = Order.objects.create(
        user=user,
        full_name=full_name,
        phone_number=phone_number,
        city=city,
        delivery_address=delivery_address,
        payment_method=payment_method,
        notes=notes,
        total_price=0
    )
    
    total = 0 
    for item in cart_items:
        if not item.product:
            continue
        OrderItem.objects.create(
            order=order,
            product=item.product,
            product_name=item.product.name,
            price_at_purchase=item.product.price,
            old_price_at_purchase=item.product.old_price,
            quantity=item.quantity
        )
        total += item.product.price * item.quantity
            
    order.total_price = total
    order.save(update_fields=['total_price'])

    cart_clear(user=user)

    record_audit(
        actor=user,
        action='order.create',
        target_type='order',
        target_id=order.pk,
        changes={
            'status': order.status,
            'total_price': str(order.total_price),
            'item_count': len(cart_items),
        },
    )

    # Prefetch items so the response serializer doesn't hit N+1.
    return Order.objects.prefetch_related('items').get(pk=order.pk)


CUSTOMER_CANCELABLE_STATUSES = ('waiting_for_approval', 'confirmed')


@transaction.atomic
def order_update_status(*, order_id: int, new_status: str, actor=None) -> Order:
    valid_statuses = [choice[0] for choice in Order.STATUS_CHOICES]
    if new_status not in valid_statuses:
        raise ValueError(f"Invalid status: {new_status}")

    order = Order.objects.select_for_update().get(id=order_id)
    allowed = order_allowed_next_statuses(order.status)
    if new_status not in allowed:
        raise InvalidOrderTransition(order.status, new_status)

    previous_status = order.status
    order.status = new_status
    order.updated_at = timezone.now()
    order.save(update_fields=['status', 'updated_at'])
    record_audit(
        actor=actor,
        action='order.status_update',
        target_type='order',
        target_id=order.pk,
        changes={
            'status': {'from': previous_status, 'to': new_status},
        },
    )
    return Order.objects.prefetch_related('items').get(pk=order.pk)


@transaction.atomic
def order_cancel_by_customer(*, order_id: int, user: User) -> Order:
    order = Order.objects.select_for_update().prefetch_related('items').get(id=order_id, user=user)
    if order.status not in CUSTOMER_CANCELABLE_STATUSES:
        raise ValueError("Order can no longer be canceled.")
    previous_status = order.status
    order.status = 'canceled'
    order.updated_at = timezone.now()
    order.save(update_fields=['status', 'updated_at'])
    record_audit(
        actor=user,
        action='order.cancel',
        target_type='order',
        target_id=order.pk,
        changes={
            'status': {'from': previous_status, 'to': 'canceled'},
        },
    )
    return order