import logging

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse

logger = logging.getLogger(__name__)


def health(request):
    """Liveness/readiness probe: database and cache must both answer."""
    checks = {"database": "ok", "cache": "ok"}
    healthy = True

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        logger.exception("Health check: database failed")
        checks["database"] = "error"
        healthy = False

    try:
        cache.set("health-check", "ok", 5)
        if cache.get("health-check") != "ok":
            raise RuntimeError("cache read did not match the write")
    except Exception:
        logger.exception("Health check: cache failed")
        checks["cache"] = "error"
        healthy = False

    return JsonResponse(
        {"status": "ok" if healthy else "error", **checks},
        status=200 if healthy else 503,
    )


def json_404(request, exception=None):
    return JsonResponse({"error": "Not found."}, status=404)


def json_500(request):
    return JsonResponse({"error": "Server error."}, status=500)
