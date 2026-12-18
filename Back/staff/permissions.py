from rest_framework.permissions import BasePermission


class IsStaffUser(BasePermission):
    """Allow active authenticated staff accounts only."""

    message = "Staff access required."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.is_staff
        )


class IsOwner(IsStaffUser):
    """Allow active owners (superusers) who also pass the staff check."""

    message = "Owner access required."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and bool(
            request.user.is_superuser
        )
