from django.contrib.auth import get_user_model
from django.db.models import Q, QuerySet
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