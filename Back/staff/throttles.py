from rest_framework.permissions import SAFE_METHODS
from rest_framework.throttling import UserRateThrottle


class StaffWriteRateThrottle(UserRateThrottle):
    """Rate-limit writes under /api/staff/ without limiting reads."""

    scope = "staff_write"

    def allow_request(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return super().allow_request(request, view)
