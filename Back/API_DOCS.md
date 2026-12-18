# CakeShop API

Everything the frontend needs to talk to the Django backend.

- **Dev base URL:** `http://127.0.0.1:8000`
- **Interactive docs:** `http://127.0.0.1:8000/api/docs/` (Swagger UI)
- **OpenAPI schema:** `http://127.0.0.1:8000/api/schema/`
- **Content type:** `application/json` for every request body.

> **Important for local dev:** open the frontend on the *same host* as the API
> (`127.0.0.1` everywhere, or `localhost` everywhere). The auth cookies are
> `SameSite=Lax` in development, so `localhost:5173` → `127.0.0.1:8000` counts
> as cross-site and the browser drops them.

---

## 1. How auth works

Tokens live in **HttpOnly cookies**, never in JavaScript. The browser sends
them automatically, so every `fetch` must include credentials:

```ts
fetch(url, { credentials: "include" })
```

### Cookies

| Cookie          | Lifetime                             | Sent to          |
| --------------- | ------------------------------------ | ---------------- |
| `access_token`  | 15 minutes                           | all paths (`/`)  |
| `refresh_token` | 7 days, or until browser closes      | `/api/auth/` only |

- `refresh_token` is **rotated** on every `/api/auth/refresh/` call: the old
  one is blacklisted and a new one is set in the same response.
- The 7-day window is **sliding**: every rotation starts a fresh 7 days. An
  active user stays signed in indefinitely; an inactive one is signed out 7
  days after their last refresh.
- Only send the refresh token to auth endpoints. It is not available to JS, so
  you cannot send it yourself — just call `/api/auth/refresh/` with no body.

### The `remember` choice

`POST /api/auth/login/` accepts `remember`:

| `remember`        | Result                                      |
| ----------------- | ------------------------------------------- |
| `true`            | 7-day persistent cookie (survives restart)  |
| `false`/omitted   | browser-session cookie (dies on close)      |

The choice is stored inside the refresh token, so rotation keeps it. If you
omit `remember`, users are logged out when they close the browser.

### Logout and session revocation

- `POST /api/auth/logout/` blacklists the refresh token and clears both cookies.
  It works even if the access token has already expired.
- Changing a password (`set-password`) or completing a reset blacklists **all**
  refresh tokens for that user — every device is signed out. Redirect to
  `/login` afterwards.

### Session check on page load

Call `POST /api/auth/refresh/` once at startup:

- `200` → user is signed in; use the returned user object.
- `401` → no valid session; treat as anonymous. Do **not** redirect on this
  call (the login page would bounce).

An empty `access_token` cookie is treated as anonymous (`401`), so a logged-out
visitor can still open `/login/` and `/register/` without errors.

---

## 2. User object

Every auth endpoint that returns a user returns this shape:

```json
{
  "id": "3f1c2a9e-7b4d-4c1a-9f2e-8d5b6c7a8e9f",
  "username": "Sara",
  "email": "sara@example.com",
  "phone_number": "+1 555 0100",
  "first_name": "Sara",
  "last_name": "Ahmadi",
  "email_verified": true,
  "is_staff": false,
  "is_owner": false
}
```

- `id` is a UUID **string**, not a number.
- `phone_number` is `null` when unset.
- `email_verified` is `false` until the user clicks the link in the
  verification email. When the backend requires verification, password logins
  are rejected until then (see `login/`). Google sign-ins are already verified.
- Emails are always stored lowercase; `User@Example.com` and
  `user@example.com` are the same account.
- `email` and `username` cannot be changed through the API.
- `is_staff` is `true` for staff-panel accounts. `is_owner` is `true` for
  owners (superusers), who are also staff. Only owners can use the owner-only
  staff/member endpoints (see [Staff panel](#8-staff-panel)).

---

## 3. Errors

Two shapes are used.

**Validation errors** (bad input) come as a field map:

```json
{
  "email": ["A user with this email already exists."],
  "password": ["This password is too short."]
}
```

**Action errors** (auth, not found, conflicts) come as:

```json
{ "error": "Invalid credentials" }
```

| Status | Meaning                                                  |
| ------ | -------------------------------------------------------- |
| `400`  | Validation failed. Show the field messages.              |
| `401`  | Not signed in, or invalid/expired token. Refresh, retry. |
| `403`  | Origin not allowed, or permission denied.                |
| `404`  | Item not found (product, cart item, order).              |
| `409`  | Conflict (email already registered, data conflict).      |
| `429`  | Rate limited. Show "Too many attempts, try again later." |
| `503`  | Google verification temporarily unavailable.             |

---

## 4. Auth endpoints

Base: `/api/auth/`

| Method | Path                     | Auth | Body                                       |
| ------ | ------------------------ | ---- | ------------------------------------------ |
| POST   | `register/`              | no   | `{username, email, password}`              |
| POST   | `login/`                 | no   | `{email, password, remember?}`             |
| POST   | `google/`                | no   | `{credential}`                             |
| POST   | `refresh/`               | no   | none (uses cookie)                         |
| POST   | `logout/`                | no   | none                                       |
| GET    | `me/`                    | yes  | none                                       |
| PATCH  | `me/`                    | yes  | `{phone_number?, first_name?, last_name?}` |
| POST   | `set-password/`          | yes  | `{new_password, current_password?}`        |
| POST   | `password-reset/`        | no   | `{email}`                                  |
| POST   | `password-reset/confirm/`| no   | `{uid, token, password}`                   |
| POST   | `verify-email/`          | no   | `{uid, token}`                             |
| POST   | `resend-verification/`   | no   | `{email}`                                  |

### POST `register/`

```json
{ "username": "Sara", "email": "sara@example.com", "password": "Str0ng-Passw0rd!" }
```

- `201` → user object. Does **not** set cookies; call `login/` next.
- `400` → duplicate email/username, weak password, or invalid email.
- Sends a verification email. The account starts with `email_verified: false`.

Password rules are Django's defaults: at least 8 characters, not all digits,
not too common, not too similar to the username/email.

### POST `login/`

```json
{ "email": "sara@example.com", "password": "Str0ng-Passw0rd!", "remember": true }
```

- `200` → user object + `access_token` / `refresh_token` cookies.
- `401` → `{"error": "Invalid credentials"}`.
- `403` → `{"error": "Please verify your email address before signing in.", "code": "email_not_verified"}`.
  Show a "check your inbox" screen and offer `resend-verification/`.
- `429` → more than 5 attempts per minute from one IP.
- Staff sign-ins return `is_staff: true` (and `is_owner: true` for owners) and
  do **not** create a cart.

### POST `google/`

```json
{ "credential": "<Google ID token from Google Identity Services>" }
```

- `200` → user object + cookies (always the persistent 7-day cookie).
- `401` → invalid Google credential.
- `403` → `{"error": "Staff accounts must sign in with email and password."}`.
  Staff-panel accounts cannot use Google sign-in.
- `409` → the email is already tied to a **different** Google account, or the
  backend has `ALLOW_GOOGLE_ACCOUNT_LINKING=false`. With the default
  (linking on), an existing password account with the same verified email is
  simply linked and signed in, so this is rare.
- `503` → Google's verification service is down; try again shortly.

The frontend needs `VITE_GOOGLE_CLIENT_ID` with the same value as the backend's
`GOOGLE_OAUTH_CLIENT_ID`. In the Google Cloud Console, add the frontend origin
(e.g. `http://localhost:5173`) to the OAuth client's **Authorized JavaScript
origins**; the ID token's audience is checked against that client ID.

### POST `refresh/`

No body. Reads the `refresh_token` cookie.

- `200` → user object + new `access_token` and `refresh_token` cookies.
- `401` → missing, expired, blacklisted, or already-used token. Treat as
  signed out.

If many requests fail at once, call this only once and retry them after it
resolves.

### POST `logout/`

No body. Blacklists the refresh token and clears both cookies.

- `200` → `{"message": "Logged out successfully"}`.

### GET / PATCH `me/`

`GET` returns the user object. `PATCH` updates the profile:

```json
{ "first_name": "Sara", "last_name": "Ahmadi", "phone_number": "+1 555 0100" }
```

- Only these three fields are writable. Unknown fields are ignored.
- `phone_number` must be 6–20 characters of digits, spaces, `+`, `-`, `.`,
  `(`, `)`. Send `""` or `null` to clear it.
- `400` → `{"phone_number": ["This phone number is already in use."]}`.

### POST `set-password/`

Sets the first password for Google-created accounts, or changes an existing
one.

```json
{ "current_password": "Str0ng-Passw0rd!", "new_password": "Ev3n-Str0nger!" }
```

- `current_password` is required **only if the account already has a
  password**. If the user signed up with Google, send just `new_password`.
- `400` → `current_password` wrong, or `new_password` fails the password rules.
- `200` → `{"message": "Password updated. Please sign in again."}` and both
  cookies are cleared. All other sessions are dead too — send the user to
  `/login`.

### POST `password-reset/`

```json
{ "email": "sara@example.com" }
```

- Always returns `200` with
  `{"message": "If that email exists, a reset link has been sent."}` — whether
  or not the address exists. Do not try to detect a difference.
- In development the backend prints the email to its terminal (console email
  backend). The link expires after **1 hour**.

### POST `password-reset/confirm/`

The link in the email points at:

```
http://localhost:5173/reset-password?uid=<uid>&token=<token>
```

Read `uid` and `token` from the query string and send:

```json
{ "uid": "...", "token": "...", "password": "Fr3sh-Passw0rd!" }
```

- `200` → `{"message": "Password updated. Please sign in."}`. All sessions are
  revoked and cookies cleared.
- `400` → `{"error": "Invalid reset link."}` or
  `{"error": "Invalid or expired reset link."}`.
- A link works **once**. Reusing it returns `400`.

### POST `verify-email/`

The verification email points at:

```
http://localhost:5173/verify-email?uid=<uid>&token=<token>
```

Read `uid` and `token` from the query string and send:

```json
{ "uid": "...", "token": "..." }
```

- `200` → `{"message": "Email verified. You can now sign in."}`. Safe to call
  twice; an already-verified account also returns `200`.
- `400` → `{"error": "Invalid verification link."}` or
  `{"error": "Invalid or expired verification link."}`.

### POST `resend-verification/`

```json
{ "email": "sara@example.com" }
```

- Always returns `200` with
  `{"message": "If that email exists and is unverified, a verification link has been sent."}`.
- Only sends mail for active accounts that are not verified yet.

---

## 5. Products

Public — no auth, no cookies needed.

| Method | Path                       | Notes                          |
| ------ | -------------------------- | ------------------------------ |
| GET    | `/api/products/`           | all available products         |
| GET    | `/api/products/?category=<slug>` | filter by category slug  |
| GET    | `/api/products/categories/`| `[{id, name, slug, icon}]`     |
| GET    | `/api/products/<uuid>/`    | one product, with description  |

Product (list item):

```json
{
  "id": "b1f5e7c2-6a4d-4d1e-9c3a-2f8e7d6c5b4a",
  "name": "Chocolate Dream",
  "price": "24.50",
  "old_price": "30.00",
  "image": "http://127.0.0.1:8000/media/products/chocolate.jpg",
  "category": { "id": 1, "name": "Chocolate", "slug": "chocolate", "icon": "cake" },
  "is_available": true
}
```

`icon` is nullable.

Product (detail) adds:

```json
{ "description": "...", "rating": "4.7", "reviews_count": 12 }
```

- Prices are **strings** (DRF decimals) — parse them before doing math.
- `image` is an absolute URL, or `null`.
- `old_price` can be `null`.

---

## 6. Cart

Auth required. `401` means signed out.

| Method | Path                             | Body                          | Success |
| ------ | -------------------------------- | ----------------------------- | ------- |
| GET    | `/api/cart/`                     | none                          | `200` cart |
| POST   | `/api/cart/items/`               | `{product_id, quantity}`      | `201` item |
| PATCH  | `/api/cart/items/<product_id>/`  | `{quantity}`                  | `200` item |
| DELETE | `/api/cart/items/<product_id>/`  | none                          | `204` |
| DELETE | `/api/cart/clear/`               | none                          | `204` |

`quantity` is 1–100 and defaults to `1` when adding.

If a product becomes unavailable after it was added, `PATCH` returns `400`
with `{"error": "Product is not available."}`. `DELETE` still removes the
item from the cart.

Cart:

```json
{
  "id": "8d2c...",
  "items": [
    {
      "id": "5a1b...",
      "product": { "...": "product object" },
      "quantity": 2,
      "item_total": "49.00"
    }
  ],
  "total": "49.00"
}
```

`item_total` and `total` are strings.

---

## 7. Orders

Auth required.

| Method | Path                           | Body                                                                 | Success |
| ------ | ------------------------------ | -------------------------------------------------------------------- | ------- |
| GET    | `/api/orders/`                 | none                                                                 | `200` list (newest first) |
| POST   | `/api/orders/create/`          | `{full_name, phone_number, city, delivery_address, payment_method, notes?}` | `201` order |
| GET    | `/api/orders/<id>/`            | none                                                                 | `200` order |
| POST   | `/api/orders/<id>/cancel/`     | none                                                                 | `200` canceled order |
| PATCH  | `/api/orders/<id>/status/`     | `{status}`                                                           | `200` order (staff only) |

- `payment_method`: `"cash"`, `"card"`, or `"online"`.
- `notes` is optional, may be blank.
- Creating an order uses the **current cart** and clears it.
- `400` → cart is empty: `{"error": "..."}`.
- `400` → a cart product is no longer available:
  `{"error": "Some products are no longer available: ..."}`. No order is
  created and the cart is left unchanged.
- `POST .../cancel/`: customers can cancel their own orders while status is
  `waiting_for_approval` or `confirmed`. Any later status (or an already
  canceled order) returns `400`. Another user's order returns `404`.
- `PATCH .../status/`: staff only (`403` for other signed-in users). The same
  transition rules as `PATCH /api/staff/orders/<id>/status/` apply; a forbidden
  transition returns `409` with `error` and `allowed_next_statuses`. An invalid
  status returns `400` with a `status` field error. Unknown order returns
  `404`.

Order:

```json
{
  "id": 12,
  "status": "waiting_for_approval",
  "full_name": "Sara Ahmadi",
  "phone_number": "+1 555 0100",
  "city": "Tehran",
  "delivery_address": "Valiasr St, No. 12, Unit 3",
  "payment_method": "cash",
  "notes": "",
  "total_price": "49.00",
  "items": [
    {
      "product_name": "Chocolate Dream",
      "quantity": 2,
      "price_at_purchase": "24.50",
      "old_price_at_purchase": "30.00"
    }
  ],
  "created_at": "2026-11-26T10:15:00Z",
  "updated_at": "2026-11-26T10:15:00Z"
}
```

- Order `id` is an **integer**.
- Status values: `waiting_for_approval`, `confirmed`, `preparing`,
  `out_for_delivery`, `delivered`, `canceled`.
- Order item names/prices are snapshots, so they survive product changes.

---

## 8. Staff panel

Base: `/api/staff/`

| Who | Access |
| --- | ------ |
| Anonymous | `401` on every route |
| Signed-in customer (`is_staff: false`) | `403` on every route |
| Staff (`is_staff: true`) | All routes except the owner-only member routes below |
| Owner (`is_staff: true, is_owner: true`) | All routes, including member routes |

- Staff accounts sign in through the normal `POST /api/auth/login/` endpoint.
  They are created by owner invite, have a generated username, and cannot use
  Google sign-in.
- Owner-only routes are `GET/POST /api/staff/members/`,
  `PATCH /api/staff/members/<uuid>/` and
  `POST /api/staff/members/<uuid>/resend-invite/`; staff get `403` on them.
- Paginated lists accept `page` and `page_size` (default `20`, max `100`) and
  return `{ count, next, previous, results }`. Paginated lists are products,
  orders and members; categories are a plain list.
- Non-safe methods (`POST`, `PATCH`, `DELETE`) under `/api/staff/` are rate
  limited per user (`staff_write`, 120/hour). Reads are not throttled.

| Method | Path | Who | Notes |
| ------ | ---- | --- | ----- |
| GET | `products/` | staff | includes unavailable; `search`, `category=<slug>`, `is_available=true\|false`, pagination |
| POST | `products/` | staff | multipart product create |
| GET | `products/<uuid>/` | staff | includes description, timestamps and availability |
| PATCH | `products/<uuid>/` | staff | multipart or JSON; image optional |
| GET | `categories/` | staff | plain list, sorted by name |
| POST | `categories/` | staff | `{name, icon?}`; unique name, generated unique slug |
| PATCH | `categories/<id>/` | staff | partial update; renaming regenerates the slug |
| DELETE | `categories/<id>/` | staff | `204`; `409` if products still use it |
| GET | `orders/` | staff | all customers; `status`, `search`, `date_from`, `date_to`, pagination |
| GET | `orders/<id>/` | staff | full order + items + customer info + `allowed_next_statuses` |
| PATCH | `orders/<id>/status/` | staff | `{status}`; only allowed transitions |
| GET | `members/` | owner | paginated list of all staff accounts |
| POST | `members/` | owner | invite staff: `{email, first_name?, last_name?}` → member + `invite_link` once |
| PATCH | `members/<uuid>/` | owner | `{is_active: bool}` activate/deactivate |
| POST | `members/<uuid>/resend-invite/` | owner | new invite link; no body |
| GET | `dashboard/` | staff | order counts by status, today's orders, revenue |

### Products and categories

- Product create fields: `name` (max 100), `description`, `price` (> 0, up to
  2 decimals), optional `old_price` (must be greater than `price`; send `""` or
  `null` to clear it), `category` (category **id**), `image` (JPEG, PNG or WEBP;
  max 5 MB; verified as a real image by Pillow), optional `is_available`
  (default `true`).
- Product `PATCH` is partial. A missing image keeps the existing one; a new
  image replaces it. There is **no delete product route** — archive a product
  with `is_available: false`.
- Product list `search` matches name/description. `category` is a category
  **slug**. `is_available` accepts `true`/`false` (also `1`/`0`); anything else
  returns `400` with an `is_available` field error.
- Category `name` is trimmed and unique case-insensitively. `icon` is optional
  and nullable.
- Category errors: validation `400`; unknown id `404`; delete with products
  `409` with `{"error": "..."}`.

### Orders

- `orders/` filters: `status` (one status value), `search` (customer name,
  phone, or numeric order id), `date_from` / `date_to` (`YYYY-MM-DD`,
  inclusive, on the order's creation date). Bad filters return `400`.
- List items include `id`, `status`, `full_name`, `phone_number`, `city`,
  `payment_method`, `total_price`, `items_count`, `created_at`, `updated_at`.
- Detail adds `delivery_address`, `notes`, `items` (same shape as the customer
  order), `customer_id`, `customer_email` and `allowed_next_statuses`.
- `PATCH orders/<id>/status/` body: `{ "status": "confirmed" }`. Allowed moves:

  | Current status | Allowed next statuses |
  | -------------- | --------------------- |
  | `waiting_for_approval` | `confirmed`, `canceled` |
  | `confirmed` | `preparing`, `canceled` |
  | `preparing` | `out_for_delivery`, `canceled` |
  | `out_for_delivery` | `delivered`, `canceled` |
  | `delivered` | none |
  | `canceled` | none |

- A forbidden transition returns `409`:
  `{"error": "...", "allowed_next_statuses": [...]}`. An invalid status value
  returns `400`; an unknown order returns `404`.

### Staff members (owner only)

Member object:

```json
{
  "id": "3f1c2a9e-7b4d-4c1a-9f2e-8d5b6c7a8e9f",
  "username": "newstaff",
  "email": "new.staff@example.com",
  "first_name": "New",
  "last_name": "Staff",
  "is_active": true,
  "is_staff": true,
  "is_owner": false,
  "email_verified": true,
  "date_joined": "2026-12-18T20:25:00Z"
}
```

- `GET members/` lists staff accounts (including owners), newest first.
- `POST members/` body `{ "email": "...", "first_name": "...", "last_name": "..." }`
  returns `201` with the member object plus `invite_link`. The account is
  created with `is_staff: true`, `email_verified: true` and **no usable
  password**. `first_name` and `last_name` are optional. A duplicate email (or
  any existing user email) returns `400` with an `email` field error. The invite
  email contains the same one-hour link; the link is also returned once in the
  response as a delivery fallback.
- The invite link points to
  `<FRONTEND_URL>/reset-password?uid=<uid>&token=<token>`. Submit `uid`,
  `token` and `password` to `POST /api/auth/password-reset/confirm/` exactly
  like a normal password reset.
- `PATCH members/<uuid>/` body `{ "is_active": false }` deactivates the
  account. All refresh tokens are revoked, the still-valid access token and
  refreshes are rejected, and login is blocked. `{ "is_active": true }`
  reactivates it. Owners cannot deactivate themselves or the last active owner
  (`400` with `error`). Unknown users or non-staff accounts return `404`.
- `POST members/<uuid>/resend-invite/` sends a fresh one-hour link and returns
  `200` with `{"message": "Invite resent.", "invite_link": "..."}`. Resending
  to a deactivated member returns `400`; unknown/non-staff accounts return
  `404`.

### Dashboard

`GET /api/staff/dashboard/` returns:

```json
{
  "orders_by_status": {
    "waiting_for_approval": 3,
    "confirmed": 2,
    "preparing": 1,
    "out_for_delivery": 0,
    "delivered": 10,
    "canceled": 1
  },
  "today_orders": 4,
  "revenue": "1240.50"
}
```

- `orders_by_status` always contains all six status keys.
- `today_orders` counts orders created on the server's local date.
- `revenue` is the sum of `total_price` excluding `canceled` orders, as a
  decimal string.

Staff-panel writes are recorded in an append-only audit log (`actor`, `action`,
`target_type`, `target_id`, `changes`, `created_at`), readable in Django admin
at `/admin/`.

---

## 9. Rate limits

Per IP unless the endpoint requires login.

| Scope            | Limit     | Applies to                          |
| ---------------- | --------- | ----------------------------------- |
| browsing (`anon`) | 1000/hour | public product/category endpoints   |
| signed-in (`user`) | 1000/hour | authenticated requests             |
| `login`          | 5/min     | `POST /api/auth/login/`             |
| `register`       | 10/hour   | `POST /api/auth/register/`          |
| `google`         | 10/min    | `POST /api/auth/google/`            |
| `refresh`        | 30/min    | `POST /api/auth/refresh/`           |
| `password_reset` | 3/hour    | both password-reset endpoints       |
| `verification`   | 10/hour   | both email-verification endpoints   |
| `sensitive`      | 10/hour   | `POST /api/auth/set-password/`      |
| `staff_write`    | 120/hour  | writes under `/api/staff/` (per user; reads exempt) |

When the limit is hit the API returns `429`.

---

## 10. Security checks you may run into

- **Unsafe requests from unknown origins get `403`.** Send the app from an
  origin listed in `CORS_ALLOWED_ORIGINS` (dev defaults: `localhost:5173`,
  `127.0.0.1:5173`, `localhost:3000`, `127.0.0.1:3000`).
- No CSRF token is required: auth uses JWT cookies, not Django sessions.
- Admin: `/admin/` (session-based, not for the frontend app).

---

## 11. Environment variables that affect the API

| Variable                       | Default                          | Purpose                                |
| ------------------------------ | -------------------------------- | -------------------------------------- |
| `FRONTEND_URL`                 | `http://localhost:5173`          | Base for password-reset links          |
| `EMAIL_BACKEND`                | console backend                  | Console prints emails in dev           |
| `DEFAULT_FROM_EMAIL`           | `no-reply@cakeshop.local`        | Sender address                         |
| `PASSWORD_RESET_TIMEOUT`       | `3600`                           | Reset link lifetime (seconds)          |
| `REQUIRE_EMAIL_VERIFICATION`   | `true`                           | Block password logins until verified   |
| `GOOGLE_OAUTH_CLIENT_ID`       | —                                | Must match the frontend's client ID    |
| `CORS_ALLOWED_ORIGINS`         | `localhost`/`127.0.0.1` on 5173 & 3000 | Allowed browser origins          |
| `CSRF_TRUSTED_ORIGINS`         | same as CORS by default          | Allowed origins for writes             |
| `REDIS_URL`                    | empty (local memory cache)       | Shared cache for throttling in prod    |
| `COOKIE_SECURE`                | `false` in dev, `true` in prod   | HTTPS-only cookies                     |
| `COOKIE_SAMESITE`              | `Lax` in dev, `None` in prod     | Cross-site cookie policy               |

---

## 12. Quick reference

```
POST   /api/auth/register/              {username, email, password}
POST   /api/auth/login/                 {email, password, remember?}
POST   /api/auth/google/                {credential}
POST   /api/auth/refresh/
POST   /api/auth/logout/
GET    /api/auth/me/
PATCH  /api/auth/me/                    {phone_number?, first_name?, last_name?}
POST   /api/auth/set-password/          {new_password, current_password?}
POST   /api/auth/password-reset/        {email}
POST   /api/auth/password-reset/confirm/{uid, token, password}
POST   /api/auth/verify-email/          {uid, token}
POST   /api/auth/resend-verification/   {email}

GET    /api/products/
GET    /api/products/?category=<slug>
GET    /api/products/categories/
GET    /api/products/<uuid>/

GET    /api/cart/
POST   /api/cart/items/                  {product_id, quantity}
PATCH  /api/cart/items/<product_id>/     {quantity}
DELETE /api/cart/items/<product_id>/
DELETE /api/cart/clear/

GET    /api/orders/
POST   /api/orders/create/               {full_name, phone_number, city, delivery_address, payment_method, notes?}
GET    /api/orders/<id>/
POST   /api/orders/<id>/cancel/
PATCH  /api/orders/<id>/status/          {status}  (staff only; same transition rules)

GET    /api/staff/products/              ?search=&category=<slug>&is_available=
POST   /api/staff/products/              multipart
GET    /api/staff/products/<uuid>/
PATCH  /api/staff/products/<uuid>/       multipart or JSON
GET    /api/staff/categories/
POST   /api/staff/categories/            {name, icon?}
PATCH  /api/staff/categories/<id>/
DELETE /api/staff/categories/<id>/
GET    /api/staff/orders/                ?status=&search=&date_from=&date_to=
GET    /api/staff/orders/<id>/
PATCH  /api/staff/orders/<id>/status/    {status}
GET    /api/staff/members/               (owner)
POST   /api/staff/members/               {email, first_name?, last_name?}  (owner)
PATCH  /api/staff/members/<uuid>/        {is_active}  (owner)
POST   /api/staff/members/<uuid>/resend-invite/  (owner)
GET    /api/staff/dashboard/
```
