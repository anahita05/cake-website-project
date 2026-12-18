from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from orders.models import Order
from orders.serializers import OrderOutputSerializer, OrderStatusInputSerializer
from orders.services import order_update_status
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
from .permissions import IsStaffUser
from .serializers import (
    StaffCategoryInputSerializer,
    StaffProductInputSerializer,
    StaffProductOutputSerializer,
)
from .throttles import StaffWriteRateThrottle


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


class StaffOrderStatusUpdateView(APIView):
    permission_classes = [IsStaffUser]
    throttle_classes = [StaffWriteRateThrottle]

    @extend_schema(
        summary="Update order status (staff)",
        description="Staff can update an order's status.",
        tags=["Staff - Orders"],
        request=OrderStatusInputSerializer,
        responses={200: OrderOutputSerializer},
    )
    def patch(self, request, order_id):
        serializer = OrderStatusInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            order = order_update_status(
                order_id=order_id,
                new_status=serializer.validated_data['status'],
            )
        except Order.DoesNotExist:
            return Response(
                {'error': 'Order not found'},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValueError as exc:
            return Response(
                {'error': str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(OrderOutputSerializer(order).data)
