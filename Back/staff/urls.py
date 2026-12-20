from django.urls import path

from . import views

app_name = 'staff'

urlpatterns = [
    path(
        'products/',
        views.StaffProductListCreateView.as_view(),
        name='product-list',
    ),
    path(
        'products/<uuid:product_id>/',
        views.StaffProductDetailView.as_view(),
        name='product-detail',
    ),
    path(
        'categories/',
        views.StaffCategoryListCreateView.as_view(),
        name='category-list',
    ),
    path(
        'categories/<int:category_id>/',
        views.StaffCategoryDetailView.as_view(),
        name='category-detail',
    ),
    path(
        'orders/',
        views.StaffOrderListView.as_view(),
        name='order-list',
    ),
    path(
        'orders/<int:order_id>/',
        views.StaffOrderDetailView.as_view(),
        name='order-detail',
    ),
    path(
        'orders/<int:order_id>/status/',
        views.StaffOrderStatusUpdateView.as_view(),
        name='order-status',
    ),
    path(
        'members/',
        views.StaffMemberListCreateView.as_view(),
        name='member-list',
    ),
    path(
        'members/<uuid:member_id>/',
        views.StaffMemberDetailView.as_view(),
        name='member-detail',
    ),
    path(
        'members/<uuid:member_id>/resend-invite/',
        views.StaffMemberResendInviteView.as_view(),
        name='member-resend-invite',
    ),
    path(
        'dashboard/',
        views.StaffDashboardView.as_view(),
        name='dashboard',
    ),
]
