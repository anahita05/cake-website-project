from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError
from django.utils.dateparse import parse_date
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.services import (
    CannotDeactivateSelf,
    LastActiveOwner,
    StaffEmailAlreadyExists,
    StaffMemberInactive,
    staff_invite,
    staff_resend_invite,
    staff_set_active,
)
from orders.models import Order
from orders.selectors import (
    order_dashboard_stats,
    staff_order_detail,
    staff_order_list,
)
from orders.serializers import (
    OrderStatusInputSerializer,
    StaffOrderDetailSerializer,
    StaffOrderListSerializer,
)
from orders.services import InvalidOrderTransition, order_update_status
from products.models import Category, Product
from products.selectors import staff_product_detail, staff_product_list
from products.serializers import CategoryOutputSerializer
from products.services import (
    CategoryInUseError,
    category_create,
    category_delete,
    category_update,
    product_create,
    product_update,
)

from .pagination import StaffPagination
from .permissions import IsOwner, IsStaffUser
from .serializers import (
    StaffCategoryInputSerializer,
    StaffDashboardOutputSerializer,
    StaffInviteInputSerializer,
    StaffInviteLinkOutputSerializer,
    StaffInviteOutputSerializer,
    StaffMemberOutputSerializer,
    StaffMemberUpdateInputSerializer,
    StaffProductInputSerializer,
    StaffProductOutputSerializer,
)
from .throttles import StaffWriteRateThrottle

User = get_user_model()


def _django_validation_response(exc: DjangoValidationError) -> Response:
    if hasattr(exc, 'message_dict'):
        return Response(exc.message_dict, status=status.HTTP_400_BAD_REQUEST)
    return Response(
        {'error': exc.messages},
        status=status.HTTP_400_BAD_REQUEST,
    )


def _parse_is_available(value):
    if value is None:
        return None
    lowered = value.strip().lower()
    if lowered in ('true', '1'):
        return True
    if lowered in ('false', '0'):
        return False
    raise ValueError("Use 'true' or 'false'.")


def _get_staff_member(member_id):
    return User.objects.filter(pk=member_id, is_staff=True).first()


class StaffProductListCreateView(APIView):
    permission_classes = [IsStaffUser]
    throttle_classes = [StaffWriteRateThrottle]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        summary="List products (staff)",
        description=(
            "Staff catalog listing including unavailable products. "
            "Supports ?search=, ?category=<slug>, ?is_available= and pagination."
        ),
        tags=["Staff - Products"],
        responses={200: StaffProductOutputSerializer(many=True)},
    )
    def get(self, request):
        try:
            is_available = _parse_is_available(
                request.query_params.get('is_available')
            )
        except ValueError as exc:
            return Response(
                {'is_available': [str(exc)]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        products = staff_product_list(
            search=request.query_params.get('search') or None,
            category_slug=request.query_params.get('category') or None,
            is_available=is_available,
        )
        paginator = StaffPagination()
        page = paginator.paginate_queryset(products, request, view=self)
        serializer = StaffProductOutputSerializer(
            page,
            many=True,
            context={'request': request},
        )
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(
        summary="Create product (staff)",
        description="Create a product with multipart image upload.",
        tags=["Staff - Products"],
        request={'multipart/form-data': StaffProductInputSerializer},
        responses={201: StaffProductOutputSerializer},
    )
    def post(self, request):
        serializer = StaffProductInputSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        try:
            product = product_create(
                actor=request.user,
                **serializer.validated_data,
            )
        except DjangoValidationError as exc:
            return _django_validation_response(exc)
        return Response(
            StaffProductOutputSerializer(
                product, context={'request': request}
            ).data,
            status=status.HTTP_201_CREATED,
        )


class StaffProductDetailView(APIView):
    permission_classes = [IsStaffUser]
    throttle_classes = [StaffWriteRateThrottle]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        summary="Get product detail (staff)",
        tags=["Staff - Products"],
        responses={200: StaffProductOutputSerializer},
    )
    def get(self, request, product_id):
        try:
            product = staff_product_detail(product_id=product_id)
        except Product.DoesNotExist:
            return Response(
                {'error': 'Product not found'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            StaffProductOutputSerializer(
                product, context={'request': request}
            ).data
        )

    @extend_schema(
        summary="Update product (staff)",
        description=(
            "Partially update a product. The image is optional; send "
            "multipart form data when uploading a new image."
        ),
        tags=["Staff - Products"],
        request={'multipart/form-data': StaffProductInputSerializer},
        responses={200: StaffProductOutputSerializer},
    )
    def patch(self, request, product_id):
        try:
            product = staff_product_detail(product_id=product_id)
        except Product.DoesNotExist:
            return Response(
                {'error': 'Product not found'},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = StaffProductInputSerializer(
            instance=product,
            data=request.data,
            partial=True,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        try:
            product = product_update(
                actor=request.user,
                product=product,
                **serializer.validated_data,
            )
        except DjangoValidationError as exc:
            return _django_validation_response(exc)
        return Response(
            StaffProductOutputSerializer(
                product, context={'request': request}
            ).data
        )


class StaffCategoryListCreateView(APIView):
    permission_classes = [IsStaffUser]
    throttle_classes = [StaffWriteRateThrottle]

    @extend_schema(
        summary="List categories (staff)",
        tags=["Staff - Products"],
        responses={200: CategoryOutputSerializer(many=True)},
    )
    def get(self, request):
        categories = Category.objects.all().order_by('name')
        return Response(CategoryOutputSerializer(categories, many=True).data)

    @extend_schema(
        summary="Create category (staff)",
        tags=["Staff - Products"],
        request=StaffCategoryInputSerializer,
        responses={201: CategoryOutputSerializer},
    )
    def post(self, request):
        serializer = StaffCategoryInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            category = category_create(
                actor=request.user,
                name=data['name'],
                icon=data.get('icon'),
            )
        except (IntegrityError, DjangoValidationError) as exc:
            if isinstance(exc, DjangoValidationError):
                return _django_validation_response(exc)
            return Response(
                {'name': ['A category with this name already exists.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            CategoryOutputSerializer(category).data,
            status=status.HTTP_201_CREATED,
        )


class StaffCategoryDetailView(APIView):
    permission_classes = [IsStaffUser]
    throttle_classes = [StaffWriteRateThrottle]

    @extend_schema(
        summary="Update category (staff)",
        tags=["Staff - Products"],
        request=StaffCategoryInputSerializer,
        responses={200: CategoryOutputSerializer},
    )
    def patch(self, request, category_id):
        try:
            category = Category.objects.get(pk=category_id)
        except Category.DoesNotExist:
            return Response(
                {'error': 'Category not found'},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = StaffCategoryInputSerializer(
            instance=category,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        try:
            category = category_update(
                actor=request.user,
                category=category,
                **serializer.validated_data,
            )
        except (IntegrityError, DjangoValidationError) as exc:
            if isinstance(exc, DjangoValidationError):
                return _django_validation_response(exc)
            return Response(
                {'name': ['A category with this name already exists.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(CategoryOutputSerializer(category).data)

    @extend_schema(
        summary="Delete category (staff)",
        description=(
            "Delete an empty category. Returns 409 when products still use it."
        ),
        tags=["Staff - Products"],
        responses={204: None, 409: None},
    )
    def delete(self, request, category_id):
        try:
            category = Category.objects.get(pk=category_id)
        except Category.DoesNotExist:
            return Response(
                {'error': 'Category not found'},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            category_delete(actor=request.user, category=category)
        except CategoryInUseError as exc:
            return Response(
                {'error': str(exc)},
                status=status.HTTP_409_CONFLICT,
            )
        except ProtectedError:
            return Response(
                {'error': 'Cannot delete a category that still has products.'},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class StaffOrderListView(APIView):
    permission_classes = [IsStaffUser]
    throttle_classes = [StaffWriteRateThrottle]

    @extend_schema(
        summary="List all orders (staff)",
        description=(
            "All customers' orders, newest first. Supports ?status=, "
            "?search= (id, name, phone), ?date_from=, ?date_to= "
            "(YYYY-MM-DD) and pagination."
        ),
        tags=["Staff - Orders"],
        responses={200: StaffOrderListSerializer(many=True)},
    )
    def get(self, request):
        status_filter = request.query_params.get('status') or None
        valid_statuses = [choice[0] for choice in Order.STATUS_CHOICES]
        if status_filter and status_filter not in valid_statuses:
            return Response(
                {'status': ['Invalid status.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        date_from = None
        date_to = None
        raw_date_from = request.query_params.get('date_from')
        raw_date_to = request.query_params.get('date_to')
        if raw_date_from:
            date_from = parse_date(raw_date_from)
            if date_from is None:
                return Response(
                    {'date_from': ['Use YYYY-MM-DD.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        if raw_date_to:
            date_to = parse_date(raw_date_to)
            if date_to is None:
                return Response(
                    {'date_to': ['Use YYYY-MM-DD.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        if date_from is not None and date_to is not None and date_from > date_to:
            return Response(
                {'date_to': ['Must be on or after date_from.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        orders = staff_order_list(
            status=status_filter,
            search=request.query_params.get('search') or None,
            date_from=date_from,
            date_to=date_to,
        )
        paginator = StaffPagination()
        page = paginator.paginate_queryset(orders, request, view=self)
        serializer = StaffOrderListSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class StaffOrderDetailView(APIView):
    permission_classes = [IsStaffUser]
    throttle_classes = [StaffWriteRateThrottle]

    @extend_schema(
        summary="Get order detail (staff)",
        description="Includes items, customer info and allowed_next_statuses.",
        tags=["Staff - Orders"],
        responses={200: StaffOrderDetailSerializer},
    )
    def get(self, request, order_id):
        try:
            order = staff_order_detail(order_id=order_id)
        except Order.DoesNotExist:
            return Response(
                {'error': 'Order not found'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(StaffOrderDetailSerializer(order).data)


class StaffOrderStatusUpdateView(APIView):
    permission_classes = [IsStaffUser]
    throttle_classes = [StaffWriteRateThrottle]

    @extend_schema(
        summary="Update order status (staff)",
        description=(
            "Move an order to an allowed next status. Invalid transitions "
            "return 409 with the allowed_next_statuses."
        ),
        tags=["Staff - Orders"],
        request=OrderStatusInputSerializer,
        responses={200: StaffOrderDetailSerializer, 409: None},
    )
    def patch(self, request, order_id):
        serializer = OrderStatusInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            order = order_update_status(
                order_id=order_id,
                new_status=serializer.validated_data['status'],
                actor=request.user,
            )
        except Order.DoesNotExist:
            return Response(
                {'error': 'Order not found'},
                status=status.HTTP_404_NOT_FOUND,
            )
        except InvalidOrderTransition as exc:
            return Response(
                {
                    'error': str(exc),
                    'allowed_next_statuses': exc.allowed_next_statuses,
                },
                status=status.HTTP_409_CONFLICT,
            )
        except ValueError as exc:
            return Response(
                {'error': str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(StaffOrderDetailSerializer(order).data)


class StaffDashboardView(APIView):
    permission_classes = [IsStaffUser]
    throttle_classes = [StaffWriteRateThrottle]

    @extend_schema(
        summary="Dashboard stats (staff)",
        description=(
            "Order counts by status, today's order count and total revenue "
            "excluding canceled orders."
        ),
        tags=["Staff - Dashboard"],
        responses={200: StaffDashboardOutputSerializer},
    )
    def get(self, request):
        stats = order_dashboard_stats()
        return Response(StaffDashboardOutputSerializer(stats).data)


class StaffMemberListCreateView(APIView):
    permission_classes = [IsOwner]
    throttle_classes = [StaffWriteRateThrottle]

    @extend_schema(
        summary="List staff members (owner)",
        tags=["Staff - Members"],
        responses={200: StaffMemberOutputSerializer(many=True)},
    )
    def get(self, request):
        members = (
            User.objects.filter(is_staff=True)
            .order_by('-date_joined', 'email')
        )
        paginator = StaffPagination()
        page = paginator.paginate_queryset(members, request, view=self)
        serializer = StaffMemberOutputSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(
        summary="Invite a staff member (owner)",
        description=(
            "Creates a staff account with no usable password and emails a "
            "one-hour link to set it. The invite link is also returned once "
            "in the response as a delivery fallback."
        ),
        tags=["Staff - Members"],
        request=StaffInviteInputSerializer,
        responses={201: StaffInviteOutputSerializer},
    )
    def post(self, request):
        serializer = StaffInviteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            member, invite_link = staff_invite(
                actor=request.user,
                **serializer.validated_data,
            )
        except StaffEmailAlreadyExists as exc:
            return Response(
                {'email': [str(exc)]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except IntegrityError:
            return Response(
                {'email': ['A user with this email already exists.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = dict(StaffMemberOutputSerializer(member).data)
        data['invite_link'] = invite_link
        return Response(data, status=status.HTTP_201_CREATED)


class StaffMemberDetailView(APIView):
    permission_classes = [IsOwner]
    throttle_classes = [StaffWriteRateThrottle]

    @extend_schema(
        summary="Activate or deactivate a staff member (owner)",
        description=(
            "PATCH {is_active: bool}. Deactivating revokes all refresh tokens "
            "and blocks sign-in. Owners cannot deactivate themselves or the "
            "last active owner."
        ),
        tags=["Staff - Members"],
        request=StaffMemberUpdateInputSerializer,
        responses={200: StaffMemberOutputSerializer},
    )
    def patch(self, request, member_id):
        member = _get_staff_member(member_id)
        if member is None:
            return Response(
                {'error': 'Staff member not found'},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = StaffMemberUpdateInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            member = staff_set_active(
                member=member,
                is_active=serializer.validated_data['is_active'],
                actor=request.user,
            )
        except CannotDeactivateSelf as exc:
            return Response(
                {'error': str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except LastActiveOwner as exc:
            return Response(
                {'error': str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(StaffMemberOutputSerializer(member).data)


class StaffMemberResendInviteView(APIView):
    permission_classes = [IsOwner]
    throttle_classes = [StaffWriteRateThrottle]

    @extend_schema(
        summary="Resend a staff invite (owner)",
        description="Sends a fresh one-hour set-password link.",
        tags=["Staff - Members"],
        request=None,
        responses={200: StaffInviteLinkOutputSerializer},
    )
    def post(self, request, member_id):
        member = _get_staff_member(member_id)
        if member is None:
            return Response(
                {'error': 'Staff member not found'},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            invite_link = staff_resend_invite(
                member=member,
                actor=request.user,
            )
        except StaffMemberInactive as exc:
            return Response(
                {'error': str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                'message': 'Invite resent.',
                'invite_link': invite_link,
            },
            status=status.HTTP_200_OK,
        )
