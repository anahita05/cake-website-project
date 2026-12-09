# CakeShop — Auth Fix & Improvement Plan

> Scope: JWT authentication and Google OAuth in `Back/accounts/`, plus the frontend
> integration points that consume them.
> Status: planning document. Nothing in this file has been implemented yet.
> Verified against: Django 6.1.3, DRF 3.18.3, simplejwt 5.5.1, google-auth 2.62.2,
> React 19, react-router 7.

---

## 0. Verified baseline

### 0.1 What already works

Live smoke test against a throwaway in-memory DB (real `db.sqlite3` untouched):

| Flow | Result |
| --- | --- |
| `POST /api/auth/register/` | `201`, user + cart created |
| `POST /api/auth/login/` (matching case) | `200`, `access_token` + `refresh_token` HttpOnly cookies |
| `GET /api/auth/me/` with cookie | `200` |
| `POST /api/auth/refresh/` | `200`, new access cookie |
| `POST /api/auth/logout/` | `200`, cookies cleared, `/me` → `401` |
| `POST /api/auth/google/` with garbage token | `401`-path exists (`503` in this sandbox because Google cert endpoint is blocked) |

`python manage.py check` → no issues.
`python manage.py showmigrations accounts` → `0001_initial`, `0002_user_google_id` applied.

### 0.2 Confirmed defects (reproduced)

| # | Defect | Evidence |
| --- | --- | --- |
| 1 | Email case handling is broken | `Test@Example.com` and `test@example.com` both registered as **two accounts**; login with `Test@Example.com` → `401` |
| 2 | CSRF is unprotected in production | Cookie auth + `SameSite=None` (`settings.py:198`) + DRF `APIView` is `csrf_exempt`; no token/Origin check |
| 3 | Logout does not revoke refresh token | No `token_blacklist` app (`settings.py:184`); token valid 7 days after logout |
| 4 | No brute-force protection | No throttle classes/rates in `REST_FRAMEWORK` |
| 5 | Password validators not applied server-side | `UserRegisterInputSerializer` only has `min_length=8` |
| 6 | Google OAuth has no UI | No Google code anywhere in `src/` |
| 7 | Refresh cookie lifetime slides forever | `set_auth_cookies` called on refresh resets `max_age` to 7 days (`views.py:260`) |
| 8 | Logout fails when access token expired | `LogoutView.permission_classes = [IsAuthenticated]` |
| 9 | Frontend auth state does not exist | `refreshSession`, `getCurrentUser`, `logout` are never imported |

### 0.3 Environment facts to respect (verified on this machine)

- `HttpResponseBase.delete_cookie(self, key, path='/', domain=None, samesite=None)`.
  **It does not accept `secure=`.** Do not pass it; it will raise `TypeError`.
- `google.oauth2.id_token.verify_oauth2_token()` fetches Google's certs on **every** call;
  there is no built-in cache in this version. Add one (see FIX-07).
- DRF `APIView.as_view()` is CSRF-exempt by design, so CSRF must be handled by us.
- Default cache is `LocMemCache` (per-process). Throttling with multiple workers needs Redis
  or a shared cache.

### 0.4 Commands

```powershell
cd Back
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test accounts
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py makemigrations
```

Reproduce the email bug manually:

```powershell
curl.exe -i -X POST http://127.0.0.1:8000/api/auth/register/ `
  -H "Content-Type: application/json" `
  -d '{"username":"Test User","email":"Test@Example.com","password":"TestPass123!"}'

curl.exe -i -X POST http://127.0.0.1:8000/api/auth/register/ `
  -H "Content-Type: application/json" `
  -d '{"username":"Second","email":"test@example.com","password":"TestPass123!"}'
```

Expect the fix to make the second call `400`.

---

## 1. Bug → Fix map

| # | Fix | Primary files | Phase |
| --- | --- | --- | --- |
| 1 | Email normalization + case-insensitive uniqueness + auth lookup | `accounts/managers.py` (new), `models.py`, `serializers.py`, `services.py`, `views.py`, migrations | P1 |
| 2 | CSRF protection for cookie auth | `accounts/middleware.py` (new), `core/settings.py` | P1 |
| 3 | Throttling | `accounts/throttles.py` (new), `core/settings.py`, views | P1 |
| 4 | Django password validators on register | `accounts/serializers.py` | P1 |
| 5 | Refresh rotation + blacklist + real logout | `core/settings.py`, `accounts/views.py` | P1 |
| 6 | Cookie handling fixes (path, sliding, expired logout) | `accounts/views.py`, `core/settings.py` | P1 |
| 7 | Google cert cache, issuer check, account linking, UX data | `accounts/services.py`, `accounts/views.py`, `models.py` | P1/P2 |
| 8 | `last_login` updates | `accounts/views.py` | P1 |
| 9 | Auth tests | `accounts/tests.py` | P1 |
| 10 | Frontend auth store + silent refresh + guards | `src/store/authStore.ts`, `src/lib/api.ts`, `src/router/AppRouter.tsx` | P2 |
| 11 | Google button (GSI) | `src/components/auth/GoogleSignInButton.tsx`, `index.html` | P2 |
| 12 | Remember-me, set-password, password reset, profile | backend + frontend | P2 |
| 13 | Production hardening | env-driven settings, security headers, Postgres, Redis | P3 |

---

## 2. Phase 1 — P0/P1 backend fixes

### FIX-01 — Email identity normalization

**Problem.** Registration normalizes only the domain (`User.objects.normalize_email` →
`Test@example.com`), login does an exact lookup, and uniqueness is case-sensitive. Result:
duplicate accounts + users unable to log in with the casing they typed.

**Root cause.** `accounts/services.py:17`, `accounts/models.py:9-14`,
`accounts/serializers.py:17-19`, `accounts/services.py:57`.

#### 1. New `Back/accounts/managers.py`

```python
from django.contrib.auth.models import UserManager as DjangoUserManager


class UserManager(DjangoUserManager):
    """Store emails lowercased and resolve them case-insensitively."""

    @classmethod
    def normalize_email(cls, email):
        # super() lowercases only the domain; we want the whole address.
        return (email or "").strip().lower()

    def get_by_natural_key(self, username):
        # ModelBackend.authenticate() uses this for USERNAME_FIELD lookups.
        field = self.model.USERNAME_FIELD
        return self.get(**{f"{field}__iexact": username})
```

#### 2. `Back/accounts/models.py`

```python
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.db.models.functions import Lower
import uuid

from .managers import UserManager


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # unique=True is replaced by the functional constraint below.
    email = models.EmailField()
    phone_number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    google_id = models.CharField(max_length=255, unique=True, null=True, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    objects = UserManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="accounts_user_email_ci_unique"),
        ]

    def __str__(self):
        return f"{self.email} | {self.phone_number}"
```

> `class Meta` here intentionally does not inherit `AbstractUser.Meta`; `abstract`
> stays `False`. Verify with `makemigrations` (expect an `AlterField` + `AddConstraint`).

#### 3. Data migration `accounts/migrations/0003_normalize_emails.py`

Order matters: normalize/repair duplicates **before** adding the CI constraint.

```python
from django.db import migrations
from django.db.models.functions import Lower


def normalize_emails(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    seen: set[str] = set()
    for user in User.objects.order_by("date_joined", "id"):
        email = (user.email or "").strip().lower()
        if email in seen:
            # Preserve the row; make it reachable and obviously legacy.
            local, _, domain = email.partition("@")
            email = f"{local}+dup-{str(user.id)[:8]}@{domain}"
        seen.add(email)
        if email != user.email:
            user.email = email
            user.save(update_fields=["email"])


def reverse_noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_user_google_id")]
    operations = [migrations.RunPython(normalize_emails, reverse_noop)]
```

Then generate the schema migration:

```powershell
.\venv\Scripts\python.exe manage.py makemigrations accounts --name email_ci_unique
```

Expected operations: `AlterField` (drop `unique=True`) + `AddConstraint`.

> Before deploying to an existing DB, run a read-only audit first:
> `User.objects.annotate(l=Lower("email")).values("l").annotate(n=Count("id")).filter(n__gt=1)`.
> Decide per duplicate: merge carts/orders, or keep both with the `+dup-*` address and
> notify the users. Do not silently delete accounts.

#### 4. `Back/accounts/serializers.py`

```python
class UserRegisterInputSerializer(serializers.Serializer):
    username = serializers.CharField(
        max_length=150,
        validators=[UniqueValidator(queryset=User.objects.all())],
    )
    email = serializers.EmailField()  # drop UniqueValidator; handle CI in validate_email
    password = serializers.CharField(write_only=True, min_length=8, style={"input_type": "password"})

    def validate_email(self, value: str) -> str:
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value
```

Login serializer: normalize defensively too (manager is already CI):

```python
class LoginInputSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate_email(self, value: str) -> str:
        return value.strip().lower()
```

#### 5. `Back/accounts/services.py`

```python
def user_create(*, email: str, password: str, username: str) -> User:
    user = User.objects.create_user(
        username=username.strip(),
        email=email.strip().lower(),
        password=password,
    )
    Cart.objects.get_or_create(user=user)
    return user
```

```python
def user_get_or_create_from_google(*, google_id, email, username):
    normalized_email = email.strip().lower()
    ...
```

#### 6. Frontend (small, do it in the same PR)

`src/pages/LoginPage.tsx` / `SignupPage.tsx`: trim email before sending
(`data.email.trim().toLowerCase()`), so the UX matches the backend.

#### 7. Tests

- register stores lowercase full email
- register with `TEST@Example.COM` after `test@example.com` → `400`
- login works with any casing
- direct `create_user(email="A@B.COM")` stores `a@b.com`
- duplicate legacy rows handled by migration (test with `MigratorTestCase` or manual)

**Acceptance:** the repro in §0.4 returns `400`; login works with any casing; no duplicate
emails can exist.

---

### FIX-02 — CSRF protection for cookie auth

**Problem.** In production the tokens are cross-site cookies (`SameSite=None; Secure`),
DRF endpoints are CSRF-exempt, and nothing validates `Origin`. A third-party page can submit
form-encoded `POST`s with the victim's cookies (logout, cart mutations, order creation,
login-CSRF).

**Choose a deployment model first:**

- **A. Same site** (e.g. `app.example.com` + `api.example.com`): set
  `AUTH_COOKIE_SAMESITE=Lax` and rely on the browser, *plus* the Origin check below as
  defense-in-depth. Cheapest and safest.
- **B. Different sites** (`app.vercel.app` + `api.example.com`): keep
  `SameSite=None; Secure`; the Origin check below is **mandatory**.

#### 1. New `Back/accounts/middleware.py`

```python
from urllib.parse import urlsplit

from django.conf import settings
from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class ApiOriginCheckMiddleware(MiddlewareMixin):
    """Origin/Referer check for cookie-authenticated unsafe API requests.

    Complements SameSite cookies. Allows non-browser clients that send no
    Origin/Sec-Fetch-Site, but rejects browser requests from untrusted origins.
    """

    def process_request(self, request):
        if request.method not in UNSAFE_METHODS or not request.path.startswith("/api/"):
            return None

        allowed = set(getattr(settings, "CORS_ALLOWED_ORIGINS", [])) | set(
            getattr(settings, "CSRF_TRUSTED_ORIGINS", [])
        )

        origin = request.headers.get("Origin")
        if origin:
            # "null" (sandboxed iframe / file://) is never allowed.
            if origin not in allowed:
                return JsonResponse({"error": "Request origin not allowed."}, status=403)
            return None

        # Modern browsers send Sec-Fetch-Site even for form posts with no Origin.
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return JsonResponse({"error": "Cross-site request blocked."}, status=403)

        # Legacy fallback: form posts with neither header are cross-site HTML forms.
        if request.content_type == "application/x-www-form-urlencoded":
            return JsonResponse({"error": "Missing Origin header."}, status=403)

        return None
```

> `MiddlewareMixin` is fine for a simple request check. If you prefer plain callable
> middleware, use `__init__(get_response)` / `__call__` instead.

#### 2. `Back/core/settings.py`

```python
def env_list(name: str, default: str = "") -> list[str]:
    return [v.strip().rstrip("/") for v in os.environ.get(name, default).split(",") if v.strip()]


CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
CORS_ALLOW_CREDENTIALS = True

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "accounts.middleware.ApiOriginCheckMiddleware",   # after CORS, before views
    "django.contrib.sessions.middleware.SessionMiddleware",
    ...
]
```

Also make the cookie policy env-driven:

```python
AUTH_COOKIE_SAMESITE = os.environ.get("COOKIE_SAMESITE", "Lax" if DEBUG else "None")
AUTH_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "False" if DEBUG else "True").lower() == "true"
```

#### 3. Tests

- `POST /api/auth/logout/` with `HTTP_ORIGIN: https://evil.example` → `403`
- same request with an allowed origin → `200`
- `curl`-style request (no Origin, JSON body) → allowed
- form-encoded request without Origin → `403`
- `GET` with evil Origin → still allowed (safe method)

**Acceptance:** cross-origin unsafe requests from untrusted origins get `403`; legitimate
frontend and API clients still work.

**Optional stronger variant:** issue a `csrftoken` cookie and require `X-CSRFToken` on unsafe
requests (double-submit). Only needed if you keep `SameSite=None` and want browser-enforced
protection without relying on `Origin` heuristics.

---

### FIX-03 — Throttling (brute-force protection)

**Problem.** No `DEFAULT_THROTTLE_*`, so `/login/` and `/google/` can be hammered.

#### 1. New `Back/accounts/throttles.py`

```python
from rest_framework.throttling import AnonRateThrottle


class LoginRateThrottle(AnonRateThrottle):
    scope = "login"


class GoogleLoginRateThrottle(AnonRateThrottle):
    scope = "google"


class PasswordResetRateThrottle(AnonRateThrottle):
    scope = "password_reset"


class RegisterRateThrottle(AnonRateThrottle):
    scope = "register"
```

#### 2. `Back/core/settings.py`

```python
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("accounts.authentication.CustomJWTAuthentication",),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/hour",
        "user": "1000/hour",
        "login": "5/min",
        "register": "10/hour",
        "google": "10/min",
        "password_reset": "3/hour",
    },
}

REDIS_URL = os.environ.get("REDIS_URL", "").strip()
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
        }
    }
```

#### 3. Views

```python
from .throttles import LoginRateThrottle, GoogleLoginRateThrottle

class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]
    ...

class GoogleLoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [GoogleLoginRateThrottle]
    ...
```

> `throttle_classes` on the view **replaces** the defaults, which is intended for these
> anonymous endpoints. On authenticated endpoints the defaults still apply.
> `LocMemCache` is per-process; in production with >1 worker use Redis, otherwise the
> rate limit is per worker.
>
> IP-only throttling can be bypassed by distributed bots. If account takeover is a serious
> concern, add a second throttle keyed on `normalized_email` (custom `SimpleRateThrottle`
> with `get_cache_key` returning `f"login:{email}"`), and/or a short per-account lockout
> after N consecutive failures.

#### 4. Tests

- 6th login attempt within a minute → `429`
- counter is per IP (`REMOTE_ADDR`)
- clear cache in `setUp` (`cache.clear()`) so tests are deterministic

**Acceptance:** `429` after the configured rate; normal use unaffected.

---

### FIX-04 — Enforce Django password validators

**Problem.** API accepts `12345678`; frontend and backend rules disagree.

#### `Back/accounts/serializers.py`

```python
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

User = get_user_model()


class UserRegisterInputSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate_email(self, value: str) -> str:
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate(self, attrs):
        candidate = User(
            username=attrs.get("username", "").strip(),
            email=attrs.get("email", ""),
        )
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs
```

Notes:

- `AUTH_PASSWORD_VALIDATORS` already has similarity, min length, common, numeric.
- The frontend additionally requires an uppercase letter and a digit
  (`useAuthValidation.ts`). Django does not enforce those by default. Either add a small
  custom validator to match, or drop those regexes from the UI. Pick one and document it.
- Keep `min_length=8` in the serializer for a friendlier message; `validate_password` is
  the authority.

**Tests:** `12345678` → `400`; password equal to username/email → `400`; strong password → `201`.

---

### FIX-05 — Refresh rotation, blacklist, and real logout

**Problem.** Logout only clears cookies; the refresh token stays valid for 7 days. No
rotation means a leaked refresh token is usable for its full lifetime.

#### 1. `Back/core/settings.py`

```python
INSTALLED_APPS = [
    ...
    "rest_framework_simplejwt.token_blacklist",
]

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,   # applies to simplejwt's own serializers
    "AUTH_COOKIE": "access_token",
    "AUTH_COOKIE_REFRESH": "refresh_token",
    "AUTH_COOKIE_SECURE": AUTH_COOKIE_SECURE,
    "AUTH_COOKIE_HTTP_ONLY": True,
    "AUTH_COOKIE_SAMESITE": AUTH_COOKIE_SAMESITE,
    "AUTH_COOKIE_PATH": "/",
    "AUTH_COOKIE_REFRESH_PATH": "/api/auth/",   # refresh/logout only
}
```

Then:

```powershell
.\venv\Scripts\python.exe manage.py migrate   # token_blacklist app tables
```

> Tokens issued before this change are **not** blacklisted and remain valid until they
> expire. Either accept the 7-day window or force a re-login by rotating `SECRET_KEY`/
> `SIGNING_KEY` at deploy time.

#### 2. `Back/accounts/views.py` — cookie helpers

```python
def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str | None = None,
    *,
    refresh_max_age: int | None = None,
) -> Response:
    jwt_cfg = settings.SIMPLE_JWT
    common = dict(
        httponly=jwt_cfg["AUTH_COOKIE_HTTP_ONLY"],
        secure=jwt_cfg["AUTH_COOKIE_SECURE"],
        samesite=jwt_cfg["AUTH_COOKIE_SAMESITE"],
    )
    response.set_cookie(
        key=jwt_cfg["AUTH_COOKIE"],
        value=access_token,
        path=jwt_cfg.get("AUTH_COOKIE_PATH", "/"),
        max_age=int(jwt_cfg["ACCESS_TOKEN_LIFETIME"].total_seconds()),
        **common,
    )
    if refresh_token is not None:
        response.set_cookie(
            key=jwt_cfg["AUTH_COOKIE_REFRESH"],
            value=refresh_token,
            path=jwt_cfg.get("AUTH_COOKIE_REFRESH_PATH", "/api/auth/"),
            max_age=refresh_max_age,   # None -> session cookie (remember-me = false)
            **common,
        )
    return response


def clear_auth_cookies(response: Response) -> Response:
    jwt_cfg = settings.SIMPLE_JWT
    for key, path in (
        (jwt_cfg["AUTH_COOKIE"], jwt_cfg.get("AUTH_COOKIE_PATH", "/")),
        (jwt_cfg["AUTH_COOKIE_REFRESH"], jwt_cfg.get("AUTH_COOKIE_REFRESH_PATH", "/api/auth/")),
    ):
        # Django 6.1 delete_cookie() has no `secure` parameter; do not pass it.
        response.delete_cookie(key, path=path, samesite=jwt_cfg["AUTH_COOKIE_SAMESITE"])
    return response
```

#### 3. `LogoutView` — `AllowAny`, best-effort blacklist

```python
class LogoutView(APIView):
    permission_classes = [AllowAny]
    serializer_class = MessageOutputSerializer

    def post(self, request: Request) -> Response:
        token = request.COOKIES.get(settings.SIMPLE_JWT["AUTH_COOKIE_REFRESH"])
        if token:
            try:
                RefreshToken(token).blacklist()
            except TokenError:
                pass  # already expired/invalid: cookies still get cleared
        response = Response({"message": "Logged out successfully"})
        return clear_auth_cookies(response)
```

This also fixes the "expired access token → logout returns 401 and cookies remain" bug.
The Origin check from FIX-02 protects this endpoint from CSRF.

#### 4. `RefreshView` — use simplejwt's serializer (handles rotation + blacklist)

```python
import logging

from django.contrib.auth import get_user_model
from rest_framework_simplejwt.exceptions import AuthenticationFailed, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import AccessToken

logger = logging.getLogger(__name__)


class RefreshView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    def post(self, request: Request) -> Response:
        token = request.COOKIES.get(settings.SIMPLE_JWT["AUTH_COOKIE_REFRESH"])
        if not token:
            return Response({"error": "Refresh token cookie is missing."}, status=401)

        try:
            serializer = TokenRefreshSerializer(data={"refresh": token})
            serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            return Response({"error": "Invalid or expired refresh token."}, status=401)
        except AuthenticationFailed as exc:
            return Response({"error": str(exc.detail)}, status=401)
        except Exception:
            # Programming/DB errors must not masquerade as auth failures.
            logger.exception("Refresh failed unexpectedly")
            return Response({"error": "Could not refresh session."}, status=500)

        data = serializer.validated_data
        claim = settings.SIMPLE_JWT.get("USER_ID_CLAIM", "user_id")
        # data["access"] is an ACCESS token; use AccessToken, not RefreshToken.
        user_id = AccessToken(data["access"]).payload.get(claim)
        user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
        if user is None:
            return Response({"error": "Account is no longer active."}, status=401)

        response = Response(UserOutputSerializer(user).data)
        return set_auth_cookies(
            response,
            data["access"],
            data.get("refresh"),
            refresh_max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        )
```

> Simpler alternative: decode `data["access"]` with `AccessToken(...)`, as shown, rather than
> re-instantiating `RefreshToken`. `TokenRefreshSerializer` already checked
> `USER_AUTHENTICATION_RULE` (inactive users raise `AuthenticationFailed`).

**Session policy decision (must be explicit):**

- With rotation every refresh issues a fresh 7-day token → **sliding** sessions (active users
  never log out). Common, but document it.
- If you want an **absolute** 7-day cap, carry a `session_started` claim through rotation.
  Subclass the serializer (the claim is lost otherwise because rotation mints a new token):

```python
import time

from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken


class SessionRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        started = int(RefreshToken(attrs["refresh"]).get("session_started", 0))
        max_age = int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds())
        if started and time.time() - started > max_age:
            raise TokenError("Session expired. Please sign in again.")

        data = super().validate(attrs)   # rotates + blacklists when configured

        if "refresh" in data:
            rotated = RefreshToken(data["refresh"])
            rotated["session_started"] = started
            data["refresh"] = str(rotated)
        return data
```

Then set `refresh["session_started"] = int(time.time())` at login and use
`SessionRefreshSerializer` in `RefreshView`.

- Remember-me (FIX-12) decides `refresh_max_age`: `None` (session cookie) vs 7 days.

**Tests:**

- refresh rotates the cookie and the old refresh token is blacklisted (`RefreshToken(old)` → `TokenError`)
- logout blacklists the refresh token; reusing it after logout → `401`
- logout with no/expired access token still returns `200` and clears cookies
- invalid/expired refresh → `401` with the `error` key

---

### FIX-06 — Cookie hygiene checklist

- [ ] Refresh cookie path narrowed to `/api/auth/` (FIX-05).
- [ ] `delete_cookie` paths match `set_cookie` paths (FIX-05).
- [ ] Decide sliding vs absolute refresh lifetime (FIX-05).
- [ ] `COOKIE_SAMESITE` / `COOKIE_SECURE` from env (FIX-02).
- [ ] Access token lifetime reduced from 30 → 15 min (recommended with rotation).
- [ ] Add `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_SSL_REDIRECT`,
      `SECURE_HSTS_SECONDS` in production settings (Phase 3).
- [ ] If the frontend and API share a registrable domain, prefer `Lax` and drop `None`.

---

### FIX-07 — Google OAuth hardening

**Problem.** `verify_oauth2_token` performs a network fetch to Google on every login; no
account linking; Google users cannot set a password; no display name/avatar; issuer is only
checked by google-auth's helper (fine, but make it explicit if you replace the helper).

#### 1. `Back/accounts/services.py` — cached verification

```python
import threading
import time
import uuid

import requests
from google.auth import jwt as google_jwt
from google.auth.exceptions import TransportError

GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
GOOGLE_CERTS_TTL = 3600
GOOGLE_HTTP_TIMEOUT = 5

_certs_lock = threading.Lock()
_certs_cache: dict = {"data": None, "expires_at": 0.0}


def _google_certs() -> dict:
    now = time.monotonic()
    with _certs_lock:
        if _certs_cache["data"] is None or now >= _certs_cache["expires_at"]:
            try:
                resp = requests.get(GOOGLE_CERTS_URL, timeout=GOOGLE_HTTP_TIMEOUT)
                resp.raise_for_status()
            except requests.RequestException as exc:
                raise TransportError("Could not fetch Google certificates") from exc
            _certs_cache["data"] = resp.json()
            _certs_cache["expires_at"] = now + GOOGLE_CERTS_TTL
        return _certs_cache["data"]


def verify_google_credential(credential: str) -> dict:
    if not settings.GOOGLE_OAUTH_CLIENT_ID:
        raise ImproperlyConfigured("GOOGLE_OAUTH_CLIENT_ID is not configured.")

    try:
        claims = google_jwt.decode(
            credential,
            certs=_google_certs(),
            audience=settings.GOOGLE_OAUTH_CLIENT_ID,
            clock_skew_in_seconds=10,
        )
    except ValueError as exc:
        # google.auth.exceptions.MalformedError subclasses ValueError,
        # so malformed/invalid tokens are covered here. TransportError is
        # NOT a ValueError and must keep propagating to the view's 503 branch.
        raise InvalidGoogleCredentialError from exc

    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise InvalidGoogleCredentialError("Wrong issuer")
    if claims.get("email_verified") is not True:
        raise InvalidGoogleCredentialError("Email not verified")
    if not isinstance(claims.get("sub"), str) or not isinstance(claims.get("email"), str):
        raise InvalidGoogleCredentialError("Missing subject/email")
    return claims
```

> Keep `except ValueError` — `MalformedError` subclasses `ValueError`, while
> `TransportError` does not, so transport failures still reach the view's `503` branch.
> Do not catch bare `Exception`: a real outage must not be reported as `401`.

> Alternative: keep `id_token.verify_oauth2_token` and wrap it with a Django-cache-backed
> cert fetch by passing a custom transport, or use `google-auth`'s newer `PyJWKClient` if you
> upgrade. The explicit cache above avoids private APIs.

#### 2. Account linking

```python
class GoogleEmailAlreadyRegistered(Exception):
    pass


def user_get_or_create_from_google(*, google_id: str, email: str, username: str) -> User:
    normalized_email = email.strip().lower()

    try:
        with transaction.atomic():
            existing = User.objects.select_for_update().filter(google_id=google_id).first()
            if existing:
                return existing

            email_user = (
                User.objects.select_for_update()
                .filter(email__iexact=normalized_email)
                .first()
            )
            if email_user:
                if not settings.ALLOW_GOOGLE_ACCOUNT_LINKING:
                    raise GoogleEmailAlreadyRegistered()
                if email_user.google_id and email_user.google_id != google_id:
                    raise GoogleEmailAlreadyRegistered()
                email_user.google_id = google_id
                email_user.save(update_fields=["google_id"])
                return email_user

            base_username = slugify(username)[:120] or "google_user"
            user = User.objects.create_user(
                username=f"{base_username}_{uuid.uuid4().hex[:12]}",
                email=normalized_email,
                password=None,          # set_unusable_password()
                google_id=google_id,
            )
            Cart.objects.get_or_create(user=user)
            return user

    except IntegrityError:
        # Concurrent first-login for the same google_id: the other request won.
        existing = User.objects.filter(google_id=google_id).first()
        if existing is not None:
            return existing
        raise
```

Settings:

```python
ALLOW_GOOGLE_ACCOUNT_LINKING = os.environ.get("ALLOW_GOOGLE_ACCOUNT_LINKING", "True").lower() == "true"
```

> Linking is safe **because** `verify_google_credential` requires `email_verified is True`.
> Never link on an unverified email. Also handle the `IntegrityError` race by re-querying
> `google_id` (already present in the current code) and keep it.

#### 3. Store useful Google profile data (optional but recommended)

Add fields via migration:

```python
class User(AbstractUser):
    ...
    # first_name / last_name are inherited from AbstractUser; add only avatar_url.
    avatar_url = models.URLField(blank=True)  # new
```

Populate `first_name` / `last_name` / `avatar_url` from `given_name`, `family_name`, `picture`.
Expose `avatar_url` in `UserOutputSerializer`. Keep the synthetic `username` as an internal
handle; the UI should display `first_name + last_name || username`.

#### 4. Error mapping in `GoogleLoginView`

```python
try:
    claims = verify_google_credential(credential)
except InvalidGoogleCredentialError:
    return Response({"error": "Invalid Google credential"}, status=401)
except TransportError:
    return Response({"error": "Google verification is temporarily unavailable"}, status=503)
```

Keep `ImproperlyConfigured` out of the 401 path: if `GOOGLE_OAUTH_CLIENT_ID` is missing, that
is a server misconfiguration (`500`), and it should be caught by a health check rather than
reported as an auth failure.

#### 5. Tests (mock the network)

```python
@patch("accounts.views.verify_google_credential")
def test_google_new_user(self, verify):
    verify.return_value = {
        "sub": "google-123",
        "email": "GUser@Example.com",
        "email_verified": True,
        "name": "G User",
    }
    res = self.client.post("/api/auth/google/", {"credential": "x"}, format="json")
    self.assertEqual(res.status_code, 200)
    self.assertTrue(User.objects.filter(email="guser@example.com", google_id="google-123").exists())
```

Additional tests: invalid credential → `401`; existing password account → linked (no 409);
inactive user behavior; `TransportError` → `503`.

---

### FIX-08 — `last_login`

`UPDATE_LAST_LOGIN=True` only affects simplejwt's built-in serializers, which these views do
not use. Add it explicitly in both login paths:

```python
from django.contrib.auth.models import update_last_login

...
update_last_login(None, user)   # after authenticate() / Google login
```

Do this **before** issuing tokens. Tests: `last_login` is not null after login.

---

### FIX-09 — Auth test suite

Replace the empty `Back/accounts/tests.py`. Skeleton:

```python
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from .services import InvalidGoogleCredentialError

User = get_user_model()

REGISTER = "/api/auth/register/"
LOGIN = "/api/auth/login/"
REFRESH = "/api/auth/refresh/"
LOGOUT = "/api/auth/logout/"
ME = "/api/auth/me/"
GOOGLE = "/api/auth/google/"

PASSWORD = "Str0ng-Passw0rd!"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CORS_ALLOWED_ORIGINS=["http://localhost:5173"],
    CSRF_TRUSTED_ORIGINS=["http://localhost:5173"],
)
class AuthFlowTests(APITestCase):
    def setUp(self):
        cache.clear()

    def register(self, email="user@example.com", username="User", password=PASSWORD):
        return self.client.post(
            REGISTER,
            {"username": username, "email": email, "password": password},
            format="json",
        )

    # --- identity ---------------------------------------------------------
    def test_register_normalizes_email(self):
        res = self.register(email="  User@Example.COM ")
        self.assertEqual(res.status_code, 201)
        self.assertTrue(User.objects.filter(email="user@example.com").exists())

    def test_register_rejects_case_variant_email(self):
        self.register(email="User@Example.com")
        res = self.register(email="user@example.com", username="Other")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(User.objects.count(), 1)

    def test_login_is_case_insensitive(self):
        self.register(email="User@Example.com")
        res = self.client.post(LOGIN, {"email": "USER@example.COM", "password": PASSWORD}, format="json")
        self.assertEqual(res.status_code, 200)

    # --- password policy --------------------------------------------------
    def test_register_rejects_common_password(self):
        res = self.register(password="12345678")
        self.assertEqual(res.status_code, 400)
        self.assertIn("password", res.data)

    # --- session ----------------------------------------------------------
    def test_login_sets_httponly_cookies(self):
        self.register()
        res = self.client.post(LOGIN, {"email": "user@example.com", "password": PASSWORD}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.cookies["access_token"]["httponly"])
        self.assertTrue(res.cookies["refresh_token"]["httponly"])

    def test_me_requires_auth(self):
        self.assertEqual(self.client.get(ME).status_code, 401)

    def test_login_then_me(self):
        self.register()
        self.client.post(LOGIN, {"email": "user@example.com", "password": PASSWORD}, format="json")
        self.assertEqual(self.client.get(ME).status_code, 200)

    # --- refresh / logout -------------------------------------------------
    def test_refresh_rotates_and_blacklists_old_token(self):
        self.register()
        self.client.post(LOGIN, {"email": "user@example.com", "password": PASSWORD}, format="json")
        old_refresh = self.client.cookies["refresh_token"].value
        res = self.client.post(REFRESH)
        self.assertEqual(res.status_code, 200)
        self.assertNotEqual(self.client.cookies["refresh_token"].value, old_refresh)

        # replaying the old token must fail
        self.client.cookies["refresh_token"] = old_refresh
        self.assertEqual(self.client.post(REFRESH).status_code, 401)

    def test_logout_blacklists_refresh_and_clears_cookies(self):
        self.register()
        self.client.post(LOGIN, {"email": "user@example.com", "password": PASSWORD}, format="json")
        refresh_value = self.client.cookies["refresh_token"].value
        res = self.client.post(LOGOUT)
        self.assertEqual(res.status_code, 200)
        # Deletion is expressed as max-age=0, not by removing the jar entry.
        self.assertIn("refresh_token", res.cookies)
        self.assertEqual(res.cookies["refresh_token"]["max-age"], 0)

        self.client.cookies["refresh_token"] = refresh_value
        self.assertEqual(self.client.post(REFRESH).status_code, 401)

    def test_logout_works_without_access_token(self):
        self.client.cookies["refresh_token"] = "garbage"
        self.assertEqual(self.client.post(LOGOUT).status_code, 200)

    # --- CSRF origin gate --------------------------------------------------
    def test_untrusted_origin_is_rejected(self):
        res = self.client.post(LOGOUT, HTTP_ORIGIN="https://evil.example")
        self.assertEqual(res.status_code, 403)

    def test_trusted_origin_is_allowed(self):
        res = self.client.post(LOGOUT, HTTP_ORIGIN="http://localhost:5173")
        self.assertEqual(res.status_code, 200)

    # --- Google -----------------------------------------------------------
    @patch("accounts.views.verify_google_credential")
    def test_google_invalid_credential(self, verify):
        verify.side_effect = InvalidGoogleCredentialError()
        res = self.client.post(GOOGLE, {"credential": "bad"}, format="json")
        self.assertEqual(res.status_code, 401)

    @patch("accounts.views.verify_google_credential")
    def test_google_new_user(self, verify):
        verify.return_value = {
            "sub": "g-1", "email": "GUser@Example.com",
            "email_verified": True, "name": "G User",
        }
        res = self.client.post(GOOGLE, {"credential": "x"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(User.objects.filter(email="guser@example.com", google_id="g-1").exists())

    @patch("accounts.views.verify_google_credential")
    def test_google_links_existing_verified_email(self, verify):
        self.register(email="user@example.com")
        verify.return_value = {
            "sub": "g-1", "email": "user@example.com",
            "email_verified": True, "name": "User",
        }
        res = self.client.post(GOOGLE, {"credential": "x"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(User.objects.get(email="user@example.com").google_id, "g-1")
```

Also add a small test for the email data migration if you keep legacy duplicates (Django's
`MigratorExecutor`/`django-test-migrations` package is the easy route).

**Acceptance:** `python manage.py test accounts` is green; the suite covers every item in §0.2.

---

## 3. Phase 2 — auth features and frontend integration

### FIX-10 — Frontend auth state, silent refresh, route guards

**Problem.** Services exist but are unused; a reload after 30 minutes looks logged out;
protected pages are reachable while anonymous.

#### 1. New `src/store/authStore.ts` (zustand, matching `cartStore` style)

```ts
import { create } from "zustand";
import { login, logout, refreshSession } from "../service/auth.service";
import type { User } from "../types/auth";

type Status = "loading" | "authenticated" | "anonymous";

interface AuthStore {
  user: User | null;
  status: Status;
  error: string | null;
  bootstrap: () => Promise<void>;
  signIn: (email: string, password: string, remember: boolean) => Promise<void>;
  signOut: () => Promise<void>;
  setUser: (user: User) => void;
}

export const useAuthStore = create<AuthStore>((set) => ({
  user: null,
  status: "loading",
  error: null,

  bootstrap: async () => {
    try {
      // Access cookie is likely expired on a fresh load; refresh first.
      const user = await refreshSession();
      set({ user, status: "authenticated", error: null });
    } catch {
      set({ user: null, status: "anonymous", error: null });
    }
  },

  signIn: async (email, password, remember) => {
    const user = await login({ email, password, remember });
    set({ user, status: "authenticated", error: null });
  },

  signOut: async () => {
    try {
      await logout();
    } finally {
      set({ user: null, status: "anonymous", error: null });
    }
  },

  setUser: (user) => set({ user, status: "authenticated" }),
}));
```

> `refreshSession()` returns the user, so bootstrap is one request. If refresh fails
> (expired/revoked), the user is anonymous. `GET /me/` remains useful after a login and for
> profile refreshes.

#### 2. `src/lib/api.ts` — single-flight silent refresh on 401

```ts
let refreshInFlight: Promise<boolean> | null = null;

const AUTH_PATHS = ["/api/auth/login/", "/api/auth/register/", "/api/auth/refresh/", "/api/auth/logout/"];

function isAuthPath(path: string): boolean {
  return AUTH_PATHS.some((p) => path.startsWith(p));
}

async function refreshOnce(): Promise<boolean> {
  refreshInFlight ??= fetch(`${API_BASE_URL}/api/auth/refresh/`, {
    method: "POST",
    credentials: "include",
  })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => {
      refreshInFlight = null;
    });
  return refreshInFlight;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res = await rawFetch(path, init);

  if (res.status === 401 && !isAuthPath(path)) {
    if (await refreshOnce()) {
      res = await rawFetch(path, init);   // retry exactly once
    } else {
      window.dispatchEvent(new CustomEvent("auth:expired"));
    }
  }

  return handleResponse<T>(res);   // extracted from the current body
}
```

Refactor the existing body into `rawFetch` (adds `credentials: "include"` and JSON
`Content-Type`) and `handleResponse` (current parsing + `ApiError`). Guard against retrying
an aborted request.

#### 3. Bootstrap + guards

`src/layouts/RootLayout.tsx`:

```tsx
useEffect(() => {
  void useAuthStore.getState().bootstrap();
}, []);
```

`src/components/auth/ProtectedRoute.tsx`:

```tsx
export default function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const status = useAuthStore((s) => s.status);
  const location = useLocation();
  if (status === "loading") return <FullPageSpinner />;
  if (status === "anonymous") {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}
```

Router: wrap `cart` and `orders` (and future account pages). After login, redirect to
`location.state?.from ?? "/"`.

#### 4. Navbar

Replace the hard-coded `Login / Signup` link with:

- anonymous → link to `/login` (keep current look)
- authenticated → dropdown with `username` / "My Orders" / "Sign out"

#### 5. Types

`src/types/auth.ts`: add `remember?: boolean` to `LoginInput`; add `avatar_url?: string | null`
if FIX-07 adds it.

---

### FIX-11 — Google sign-in button (GSI)

#### 1. `index.html`

```html
<script src="https://accounts.google.com/gsi/client" async defer></script>
```

#### 2. `src/service/auth.service.ts`

```ts
export function googleLogin(credential: string, signal?: AbortSignal): Promise<User> {
  return apiFetch<User>("/api/auth/google/", {
    method: "POST",
    body: JSON.stringify({ credential }),
    signal,
  });
}
```

#### 3. `src/components/auth/GoogleSignInButton.tsx`

```tsx
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { googleLogin } from "../../service/auth.service";
import { useAuthStore } from "../../store/authStore";

const CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID as string;

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (opts: { client_id: string; callback: (r: { credential: string }) => void }) => void;
          renderButton: (el: HTMLElement, opts: Record<string, unknown>) => void;
        };
      };
    };
  }
}

export default function GoogleSignInButton() {
  const ref = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const setUser = useAuthStore((s) => s.setUser);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    // The GSI script is `async defer`; it may not be ready when this mounts.
    const setup = () => {
      if (cancelled) return;
      const google = window.google;
      if (!google || !ref.current) {
        timer = window.setTimeout(setup, 100);
        return;
      }

      google.accounts.id.initialize({
        client_id: CLIENT_ID,
        callback: async ({ credential }) => {
          try {
            const user = await googleLogin(credential);
            setUser(user);
            navigate("/");
          } catch (err) {
            // surface a toast/inline error; do not swallow silently
            console.error(err);
          }
        },
      });
      google.accounts.id.renderButton(ref.current, {
        theme: "outline",
        size: "large",
        width: 320,
        text: "continue_with",
      });
    };

    setup();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [navigate, setUser]);

  return <div ref={ref} className="flex justify-center" />;
}
```

Add `VITE_GOOGLE_CLIENT_ID` to the frontend env (Vite exposes only `VITE_*`). Do **not**
hard-code the client ID; it is public but config should be per-environment.

> GSI requires the page origin to be registered under "Authorized JavaScript origins" in the
> Google Cloud console. Add `http://localhost:5173` and your production origin.

#### 4. UI placement

Login and signup pages already render an "or" divider — put the Google button under it.
Disable/space it while `isLoading`.

---

### FIX-12 — Remember-me, set-password, password reset, profile

#### 1. Remember me

Backend `LoginInputSerializer`:

```python
remember = serializers.BooleanField(default=False)
```

`LoginView`:

```python
max_age = (
    int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds())
    if data.get("remember")
    else None   # browser-session cookie
)
response = set_auth_cookies(response, access, refresh, refresh_max_age=max_age)
```

Frontend: `useAuthStore.signIn(email, password, remember)` already passes it; do not ignore
the checkbox any more. Note the token itself still has a 7-day `exp`; a session cookie simply
dies when the browser closes.

> **Rotation interaction:** refresh issues a new cookie, so it can silently convert a
> session cookie into a 7-day persistent one. Persist the choice in the refresh token claim
> at login (`refresh["remember"] = bool(remember)`) and reuse it in `RefreshView`:
> `refresh_max_age = 7d if claim else None`. Do the same (or default to persistent) for
> Google login.

#### 2. Set password (for Google-created accounts)

`POST /api/auth/set-password/` — `IsAuthenticated`.

```python
class SetPasswordInputSerializer(serializers.Serializer):
    new_password = serializers.CharField(write_only=True)
    current_password = serializers.CharField(write_only=True, required=False, allow_blank=True)

    def validate(self, attrs):
        user = self.context["request"].user
        if user.has_usable_password():
            if not user.check_password(attrs.get("current_password") or ""):
                raise serializers.ValidationError({"current_password": "Incorrect password."})
        try:
            validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": list(exc.messages)})
        return attrs


class SetPasswordView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [LoginRateThrottle]

    def post(self, request):
        serializer = SetPasswordInputSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save(update_fields=["password"])
        # Optional: blacklist outstanding refresh tokens so old sessions re-authenticate.
        return Response({"message": "Password updated."})
```

After a password change, clear cookies and force re-login (or re-issue tokens). Simplest:
clear the auth cookies in the response.

#### 3. Forgot / reset password

`settings.py`:

```python
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173").rstrip("/")
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "no-reply@cakeshop.local")
```

Views (two endpoints, no user enumeration):

```python
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        email = (request.data.get("email") or "").strip().lower()
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = f"{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}"
            send_mail(
                "Reset your Cake Shop password",
                f"Open this link to choose a new password:\n\n{reset_url}",
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
            )
        return Response({"message": "If that email exists, a reset link has been sent."})


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        uid = request.data.get("uid", "")
        token = request.data.get("token", "")
        password = request.data.get("password", "")
        try:
            user = User.objects.get(pk=urlsafe_base64_decode(uid).decode())
        except (User.DoesNotExist, ValueError, TypeError, UnicodeDecodeError):
            return Response({"error": "Invalid reset link."}, status=400)
        if not default_token_generator.check_token(user, token):
            return Response({"error": "Invalid or expired reset link."}, status=400)
        try:
            validate_password(password, user=user)
        except DjangoValidationError as exc:
            return Response({"password": list(exc.messages)}, status=400)
        user.set_password(password)
        user.save(update_fields=["password"])
        # Optional: blacklist outstanding tokens for this user.
        return Response({"message": "Password updated. Please sign in."})
```

URLs: `password-reset/` and `password-reset/confirm/` under `/api/auth/`.
Frontend: `/forgot-password` (request) and `/reset-password` (confirm) pages; the router
already falls through to `ComingSoon` for these, so add real routes.

> `django-allauth` and `dj-rest-auth` are in `requirements.txt` but unused. Either reuse them
> for verification/reset/social (larger refactor) or remove them to shrink the dependency
> surface. Pick one; don't leave them half-adopted.

#### 4. Email verification (recommended before launch)

- Add `email_verified` boolean (default `False` for password signups, `True` for Google
  because Google verified it).
- Send a token link on register using the same `default_token_generator` pattern.
- Either block login until verified, or allow login but restrict ordering. Blocking is simpler
  and less confusing.
- Add `POST /api/auth/verify-email/` and a `/verify-email` frontend route.
- Do not allow password reset to a different address.

#### 5. Profile

`PATCH /api/auth/me/` with a serializer for `phone_number`, `first_name`, `last_name`,
`avatar_url` (read-only fields: `id`, `email`, `google_id`). Validate `phone_number` format and
uniqueness. Add `GET /api/auth/me/` unchanged.

---

## 4. Phase 3 — production readiness

### 4.1 Settings via environment

Move to `core/settings/base.py`, `dev.py`, `prod.py` (or keep one file with env switches).
Minimum set:

```dotenv
SECRET_KEY=<generated>
DEBUG=False
ALLOWED_HOSTS=api.example.com
POSTGRES_DB=cakeshop
POSTGRES_USER=cakeshop
POSTGRES_PASSWORD=<generated>
POSTGRES_HOST=db
POSTGRES_PORT=5432
REDIS_URL=redis://...
GOOGLE_OAUTH_CLIENT_ID=...
ALLOW_GOOGLE_ACCOUNT_LINKING=True
CORS_ALLOWED_ORIGINS=https://app.example.com
CSRF_TRUSTED_ORIGINS=https://app.example.com
COOKIE_SECURE=True
COOKIE_SAMESITE=None
FRONTEND_URL=https://app.example.com
DEFAULT_FROM_EMAIL=no-reply@example.com
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=...
EMAIL_PORT=587
EMAIL_HOST_USER=...
EMAIL_HOST_PASSWORD=...
EMAIL_USE_TLS=True
```

### 4.2 Security settings skeleton

```python
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
```

Also:

- `SECRET_KEY`: remove the insecure default; fail fast if missing when `DEBUG=False`.
- Serve the API over HTTPS only; `SameSite=None` requires `Secure`.
- `DEBUG=False` + custom `handler404`/`handler500` returning JSON for `/api/`.
- Log auth events (login success/failure, Google failure, refresh replay, logout) with user id
  and IP; never log tokens or passwords.

### 4.3 Postgres

```python
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["POSTGRES_DB"],
        "USER": os.environ["POSTGRES_USER"],
        "PASSWORD": os.environ["POSTGRES_PASSWORD"],
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
}
```

SQLite is fine for dev, but not for concurrent auth writes and migrations in production.

### 4.4 Throttling cache

Set Redis (see FIX-03) so limits hold across gunicorn workers. Add a health check for Redis.

### 4.5 Dependencies / deployment

- Pin `requirements.txt` (already pinned) and add `gunicorn`/`uvicorn`, `whitenoise`,
  `psycopg[binary]`, `django-redis` (or use built-in Redis cache).
- Remove unused `django-allauth` / `dj-rest-auth` **or** commit to using them (see FIX-12).
- Run `manage.py check --deploy` in CI; it flags missing security settings.
- Keep SQLite out of the repo; `db.sqlite3` should be gitignored.
- Add a `/health/` endpoint (DB + cache) and wire it to the platform.
- Add CI: `check`, `test`, `migrate --check`, `makemigrations --check`, frontend `tsc -b`,
  `eslint`, `vite build`.

### 4.6 Docs

- Update `Back/.env.example` with every variable in §4.1.
- Update `SPECTACULAR_SETTINGS`: document both cookie and Bearer auth. Currently only
  `cookieAuth` is registered; add a second scheme or note that the header works.
- Document the session policy (sliding vs absolute) and the Google authorized origins.

---

## 5. Suggested PR sequence

| PR | Contents | Depends on | Definition of done |
| --- | --- | --- | --- |
| 1 | FIX-01 email normalization + migrations + tests | — | repro in §0.4 returns `400`; tests green |
| 2 | FIX-02 origin middleware + env origins | 1 | evil origin → `403`; frontend works |
| 3 | FIX-03 throttles + FIX-04 password validators | 2 | `429` after 5 logins; weak password → `400` |
| 4 | FIX-05/06 rotation, blacklist, logout, cookie paths | 3 | replay-after-logout → `401`; rotation test green |
| 5 | FIX-07/08 Google cache, linking, last_login | 4 | Google tests green; no per-request cert fetch |
| 6 | FIX-09 complete test suite | 1–5 | `manage.py test` green |
| 7 | FIX-10 auth store, silent refresh, guards | 6 | reload keeps session; `/orders` guarded |
| 8 | FIX-11 Google button | 7 | login via Google works end-to-end |
| 9 | FIX-12 remember-me, set-password, reset, profile | 8 | reset email arrives; Google user can set password |
| 10 | Phase 3 production hardening | 9 | `check --deploy` clean; staging smoke test |

Each PR: `python manage.py check`, `python manage.py test accounts`, `python manage.py
makemigrations --check`, frontend `pnpm lint` and `pnpm build`.

---

## 6. Test matrix

| Area | Cases |
| --- | --- |
| Register | lowercase normalization, CI duplicate, weak/common/similar password, duplicate username, race (IntegrityError → `400`) |
| Login | correct/wrong password, any email casing, inactive user, throttled, `last_login` set, cookies `HttpOnly`/`Secure`/`SameSite` |
| Refresh | valid, expired, replayed-after-rotation, missing cookie, inactive user, rotation sets new cookie |
| Logout | with valid tokens, with expired access, with garbage refresh, cookies cleared, refresh rejected afterwards |
| Me | anonymous → `401`, authenticated → `200`, expired access → `401`, silent-refresh path on frontend |
| Google | invalid credential → `401`, transport error → `503`, new user, existing password user linked, existing other-google-id → `409`, unverified email rejected, inactive user |
| CSRF | evil origin → `403`, allowed origin → `200`, no-origin JSON → allowed, no-origin form → `403`, safe methods unaffected |
| Frontend | bootstrap with/without refresh cookie, silent refresh retry once, no retry on auth endpoints, protected redirect keeps `from`, sign out clears state |

---

## 7. Env vars to add to `Back/.env.example`

```dotenv
SECRET_KEY=change-me
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1,testserver
GOOGLE_OAUTH_CLIENT_ID=your-google-client-id
ALLOW_GOOGLE_ACCOUNT_LINKING=True

CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
CSRF_TRUSTED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
COOKIE_SECURE=False
COOKIE_SAMESITE=Lax

REDIS_URL=
FRONTEND_URL=http://localhost:5173
DEFAULT_FROM_EMAIL=no-reply@cakeshop.local
# EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
```

Frontend `.env`:

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_GOOGLE_CLIENT_ID=your-google-client-id
```

> The Google client ID must be the **same** value on both sides (audience check).

---

## 8. Definition of done

- [ ] No duplicate emails possible; login is case-insensitive.
- [ ] Cross-site unsafe requests from untrusted origins are rejected.
- [ ] Login/register/google/password-reset are rate limited.
- [ ] Server enforces the documented password policy.
- [ ] Refresh tokens rotate and are blacklisted on rotation and logout.
- [ ] Logout always clears cookies, even with an expired access token.
- [ ] Refresh cookie is scoped to `/api/auth/`; session policy documented.
- [ ] Google login works from the UI; existing password accounts link safely; Google users can set a password.
- [ ] App restores the session on reload and silently refreshes once on `401`.
- [ ] `/cart` and `/orders` are guarded.
- [ ] `python manage.py test accounts` covers the matrix in §6.
- [ ] `manage.py check --deploy` is clean in production config.
- [ ] Env vars documented; no secrets or insecure defaults in settings.
