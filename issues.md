# Project Issues

Last checked: 2026-12-22 against `main` at `15c71b5`.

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
`front/.env.example` documenting it, and the Docker build does not receive it
(see backend/infra issue #65). Also, the button currently exists only on the
login page, not on signup.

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

## Open backend / infrastructure issues

These are also tracked in GitHub Issues:

- **#63 — Lock cart/order rows during order creation and customer cancellation**
  `Back/orders/services.py`: `order_create_from_cart` reads the cart without
  locking the cart row, so concurrent checkouts can create duplicate orders.
  `order_cancel_by_customer` loads the order without `select_for_update()`,
  so a customer cancel can race a staff status update. `order_update_status`
  already locks the order row.
- **#64 — Docker signup is blocked by email-verification defaults**
  `docker-compose.yml` does not override `REQUIRE_EMAIL_VERIFICATION` (default
  `True`) and defaults `EMAIL_BACKEND` to console, so verification links only
  appear in container logs and new Docker users cannot sign in.
- **#65 — Pass `VITE_GOOGLE_CLIENT_ID` to the frontend Docker build**
  `front/Dockerfile` accepts `ARG VITE_GOOGLE_CLIENT_ID`, but
  `docker-compose.yml` only passes `VITE_API_BASE_URL`, so the Docker frontend
  always renders the disabled Google button.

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

Last result: backend `199 tests` passing, checks and migrations clean; frontend
lint clean, `4/4` tests passing, build succeeds (only bundle-size and CSS
`@import` order warnings).
