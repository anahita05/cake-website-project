# Project Issues

Last checked: 2026-12-23 on `backend-dev`.

The previous version of this file listed frontend build, lint and integration
problems. Those were resolved in `15c71b5`; the remaining issues are below.

---

## Resolved in `15c71b5` (frontend)

- **Signup page crash / TypeScript errors** — `SignupPage.tsx` now destructures
  `register` correctly and uses `useWatch` for the password strength meter.
- **Docker build skipped TypeScript** — `front/Dockerfile` runs `pnpm build`
  (`tsc -b && vite build`).
- **Lint errors** — `SearchOverlay`, `useApiProducts`, `DeliveryDetails` and
  `SignupPage` were fixed; `pnpm lint` now passes with no errors.
- **Cart was local-only** — authenticated carts now use `/api/cart/`; guest
  carts stay in `localStorage` and are transferred after login.
- **Checkout did not create an order** — `DeliveryDetails.tsx` now calls
  `cartStore.checkout()` -> `POST /api/orders/create/`, then navigates to
  `/orders`.
- **Orders page had no cancel action** — `OrdersPage.tsx` offers cancel for
  `waiting_for_approval` and `confirmed` orders via
  `POST /api/orders/<id>/cancel/`.
- **Google sign-in missing from UI** — `GoogleSignInButton` was added to
  `LoginPage` (configuration caveats under open issues below).
- **No frontend tests or CI** — `front/tests/frontend.test.mjs` (4 tests) and
  `.github/workflows/frontend.yml` (lint, test, build) were added.
- Extra additions in the same commit: auth bootstrap, `RequireAuth` guards for
  `/orders`, `/profile` and `/set-password`, automatic access-token refresh in
  `api.ts`, plus profile, forgot-password, reset-password and set-password pages.

---

## Open frontend issues

### 1. No `/verify-email` page or resend-verification UI

**Where:** `front/src/router/AppRouter.tsx`, `front/src/service/auth.service.ts`,
`front/src/pages/LoginPage.tsx`

Backend registration sends `FRONTEND_URL/verify-email?uid=...&token=...`, but
the frontend has no `/verify-email` route (the link falls through to
`ComingSoon`), no API call to `POST /api/auth/verify-email/`, and no way to
call `POST /api/auth/resend-verification/`. Since
`REQUIRE_EMAIL_VERIFICATION` defaults to `True`, new signups cannot be verified
or signed in from the UI.

**Fix:** add `/verify-email` route and page that posts `uid`/`token` to
`/api/auth/verify-email/`, plus a resend button on the login error for
`code: "email_not_verified"`.

### 2. Signup marks the user as signed in even though no cookies are set

**Where:** `front/src/pages/SignupPage.tsx:62-65`

`POST /api/auth/register/` returns the created user but does not set auth
cookies. `SignupPage` calls `setUser(user)` and navigates to `/`, so the navbar
shows the user as logged in, `RequireAuth` lets them into protected pages, and
API requests fail with `401` until a refresh logs them out.

**Fix:** after successful registration, show a "check your email" message
instead of setting auth state (when verification is required), or transition
to the login state only after an auth endpoint returns cookies.

### 3. Google sign-in needs `VITE_GOOGLE_CLIENT_ID` configured

**Where:** `front/src/components/login-register/GoogleSignInButton.tsx`,
`front/` (no `.env.example`)

Without `VITE_GOOGLE_CLIENT_ID` the button renders disabled. Local dev has no
`front/.env.example` documenting it (the Docker build now passes the variable
through from `.env`; see resolved issue #65). Also, the button currently exists
only on the login page, not on signup.

### 4. Login ignores the post-login redirect target

**Where:** `front/src/pages/LoginPage.tsx`

`RequireAuth` redirects to `/login` with `state={{ from: location }}`, but
`LoginPage` always navigates to `/` after login. Restore the intended route
when `location.state?.from` is present.

### 5. Failed token refresh does not clear auth state

**Where:** `front/src/lib/api.ts`, `front/src/store/authStore.ts`

When a request gets `401` and `POST /api/auth/refresh/` also fails, the retry
logic returns the error but leaves the user in `authStore`. The UI can keep
showing a signed-in user while every request fails.

**Fix:** clear the auth store (and optionally redirect to `/login`) when a
refresh attempt fails.

---

## Resolved backend / infrastructure issues

- **#63 — Lock cart/order rows during order creation and customer cancellation**
  Fixed in `e6bf1f4` (`Back/orders/services.py`): `order_create_from_cart`
  locks the cart row with `select_for_update().get_or_create()`, and
  `order_cancel_by_customer` locks the order row with `select_for_update()`.
  Full backend suite (199 tests) passes.
- **#64 — Docker signup blocked by email-verification defaults** — fixed by
  defaulting `REQUIRE_EMAIL_VERIFICATION=False` in `docker-compose.yml` (the
  default console email backend only logs links) and documenting the override
  in `docker.env.example` and `DOCKER.md`.
- **#65 — Pass `VITE_GOOGLE_CLIENT_ID` to the frontend Docker build** — fixed
  by adding `VITE_GOOGLE_CLIENT_ID` as a frontend build arg in
  `docker-compose.yml` and documenting the variable (and rebuild requirement)
  in `docker.env.example` and `DOCKER.md`.
- **#67 — Google login always returned "Invalid Google credential"** — fixed
  by verifying ID tokens with `google.oauth2.id_token.verify_oauth2_token`
  (which handles Google's certificate response format) instead of passing the
  JWK Set endpoint response to `google.auth.jwt.decode`, which expects a
  `{kid: PEM}` mapping. `TransportError` still propagates to the view's 503
  response, and other `ValueError`/`GoogleAuthError` failures map to 401.
  Added regression tests for Google verifier errors and transport failures.
  Full backend suite (202 tests) passes.

---

## How to check the current state

From `Back/`:

```bash
..\venv\Scripts\python.exe manage.py check
..\venv\Scripts\python.exe manage.py makemigrations --check --dry-run
..\venv\Scripts\python.exe manage.py test
```

From `front/`:

```bash
pnpm lint
pnpm test
pnpm build
```

Last result: backend `202 tests` passing, checks and migrations clean; frontend
lint clean, `4/4` tests passing, build succeeds (only bundle-size and CSS
`@import` order warnings).
