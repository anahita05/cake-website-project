from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Count, Q, QuerySet, Sum
from django.utils import timezone
from .models import Order

User = get_user_model()


def order_list(*, user: User) -> QuerySet:
    return (
        Order.objects.filter(user=user)
        .prefetch_related('items')
        .order_by('-created_at')
    )

def order_detail(*, order_id: int, user: User) -> Order:
    return Order.objects.prefetch_related('items').get(id=order_id, user=user)


def staff_order_list(
    *,
    status: str = None,
    search: str = None,
    date_from=None,
    date_to=None,
) -> QuerySet:
    """All customers' orders for the staff panel, newest first."""
    orders = (
        Order.objects.select_related('user')
        .prefetch_related('items')
        .order_by('-created_at', '-id')
    )
    if status:
        orders = orders.filter(status=status)
    if search:
        search = search.strip()
        if search:
            query = (
                Q(full_name__icontains=search)
                | Q(phone_number__icontains=search)
            )
            if search.isdigit():
                query |= Q(id=int(search))
            orders = orders.filter(query)
    if date_from is not None:
        orders = orders.filter(created_at__date__gte=date_from)
    if date_to is not None:
        orders = orders.filter(created_at__date__lte=date_to)
    return orders


def staff_order_detail(*, order_id: int) -> Order:
    return (
        Order.objects.select_related('user')
        .prefetch_related('items')
        .get(id=order_id)
    )


def order_dashboard_stats(*, today=None) -> dict:
    """Orders by status, today's order count and non-canceled revenue."""
    today = today or timezone.localdate()
    status_rows = (
        Order.objects.values('status')
        .annotate(count=Count('id'))
    )
    orders_by_status = {
        choice[0]: 0 for choice in Order.STATUS_CHOICES
    }
    for row in status_rows:
        orders_by_status[row['status']] = row['count']

    today_orders = Order.objects.filter(created_at__date=today).count()
    revenue = (
        Order.objects.exclude(status='canceled')
        .aggregate(total=Sum('total_price'))['total']
        or Decimal('0.00')
    )
    return {
        'orders_by_status': orders_by_status,
        'today_orders': today_orders,
        'revenue': revenue,
    }