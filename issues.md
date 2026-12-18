# Frontend Issues

Current problems in `front/` found by running TypeScript (`tsc -b`) and ESLint.
Issues are ordered from most urgent to follow-up work.

## Quick summary

| # | Issue | Type | Where |
| - | ----- | ---- | ----- |
| 1 | Signup page crashes and fails the build | Blocking bug | `front/src/pages/SignupPage.tsx` |
| 2 | Docker build skips TypeScript checks | Build config | `front/Dockerfile` |
| 3 | Lint errors in SearchOverlay, useApiProducts, DeliveryDetails and SignupPage | Code quality | multiple files |
| 4 | Cart is stored locally and not synced with the backend | Feature gap | `front/src/store/cartStore.ts` |
| 5 | Checkout does not create a real order | Feature gap | `front/src/components/shopping-box/DeliveryDetails.tsx` |
| 6 | Orders page has no cancel-order button | Feature gap | `front/src/pages/OrdersPage.tsx` |
| 7 | Google sign-in is missing from the UI | Feature gap | login/auth pages |
| 8 | No frontend tests or frontend CI | Missing coverage | `front/package.json`, `.github/workflows/` |

---

## Blocking issues

### 1. Signup page is broken

**Where:** `front/src/pages/SignupPage.tsx`

**What happens**

- `pnpm build` fails with TypeScript errors.
- Opening `/signup` throws `ReferenceError: register is not defined` in the
  browser, so the page cannot render.

**Cause**

`useForm` returns a helper called `register`, but the code renames it when
destructuring:

```tsx
register: registerForm,
```

The form fields below still call `register(...)` five times. Because `register`
was renamed, TypeScript cannot find it and the browser cannot find it at
runtime either.

**Fix**

Destructure the helper as `register` directly:

```tsx
const {
  register,
  handleSubmit,
  watch,
  formState: { errors },
} = useForm<SignupSchema>({ ... });
```

---

### 2. Docker build skips TypeScript checking

**Where:** `front/Dockerfile`

**What happens**

The normal package build runs `tsc -b && vite build`, but the Docker build runs
only `pnpm exec vite build`.

**Cause**

The Dockerfile was changed to bypass `tsc` because of the SignupPage errors.
Vite does not typecheck, so broken TypeScript can still be built into the
Docker image (and `/signup` can still crash at runtime).

**Fix**

Once the TypeScript errors are fixed, change the Docker build line back to:

```dockerfile
RUN pnpm build
```

---

## Lint errors and warnings

Current `pnpm lint` result: **4 errors, 2 warnings**.

### 3. `setState` called synchronously inside an effect

**Files:**

- `front/src/components/layout/SearchOverlay.tsx:20`
- `front/src/hooks/useApiProducts.ts:57`

**Cause**

- `SearchOverlay.tsx` calls `setVisible(true)` immediately inside a
  `useEffect` when the overlay opens.
- `useApiProductDetail` calls `setIsLoading(false)` and `setProduct(null)`
  immediately inside a `useEffect` when `productId` is missing.

React's lint rules flag synchronous `setState` calls inside effects because
they cause an extra render cycle right after the effect runs.

**Fix**

- For `SearchOverlay`, remove the `visible` state and render based on `isOpen`;
  keep only the focus timer inside the effect.
- For `useApiProductDetail`, return the empty state when `productId` is missing
  instead of setting state in the effect.

### 4. Unsafe `any` type in DeliveryDetails

**Where:** `front/src/components/shopping-box/DeliveryDetails.tsx:56`

**Cause**

The `Field` component types its `registration` prop as `any`:

```tsx
registration: any;
```

**Fix**

Use the proper React Hook Form type:

```tsx
import { type UseFormRegisterReturn } from "react-hook-form";

registration: UseFormRegisterReturn;
```

### 5. Unused `registerForm` variable in SignupPage

**Where:** `front/src/pages/SignupPage.tsx:44`

**Cause**

This is the same renaming mistake as issue 1: `registerForm` is never used
because all the form fields call `register`.

**Fix**

Fixing issue 1 fixes this automatically.

### 6. Warnings from `watch()` in React Hook Form

**Files:**

- `front/src/pages/SignupPage.tsx:59`
- `front/src/components/shopping-box/DeliveryDetails.tsx:115`

**Cause**

Both components call `watch()` from `useForm()`. The React Compiler lint rule
says this API cannot be safely memoized and skips optimizing the component.

**Fix**

Use `useWatch` with `control` instead:

```tsx
const passwordValue = useWatch({ control, name: "password" }) ?? "";
const payment = useWatch({ control, name: "payment" });
```

---

## Unfinished frontend features

These are not compile errors, but the UI does not use backend features that
already exist.

### 7. Cart is local-only

**Files:** `front/src/store/cartStore.ts`, `CartPage.tsx`, `ProductCard.tsx`, `Navbar.tsx`, `OrderSummary.tsx`

**Cause**

The cart is stored in Zustand and persisted in browser `localStorage`. The file
`front/src/service/cart.service.ts` exists but is not used anywhere.

**Impact**

- Cart data is tied to one browser, not the logged-in user.
- Backend cart endpoints are ignored.
- Cart contents do not sync across devices or sessions.

### 8. Checkout does not create an order

**Where:** `front/src/components/shopping-box/DeliveryDetails.tsx:117-125`

**Cause**

The submit handler only logs the form data and shows an `alert(...)`. It never
calls `createOrder()` from `front/src/service/order.service.ts`.

**Impact**

Placing an order shows a fake "success" message, does not save anything in the
backend, does not clear the cart, and the order does not appear on the Orders
page.

### 9. Orders page has no cancel action

**Where:** `front/src/pages/OrdersPage.tsx`

**Cause**

The page only reads orders through `useOrders()` / `GET /api/orders/`. The
backend now supports `POST /api/orders/<id>/cancel/`, but no button or service
call exists in the frontend.

**Impact**

Customers cannot cancel an order from the website even when it is still in a
cancellable status.

### 10. Google sign-in is missing

**Where:** login/auth UI and `front/src/service/auth.service.ts`

**Cause**

The backend has `POST /api/auth/google/`, but the frontend has no Google
button, no Google Identity script, and no `VITE_GOOGLE_CLIENT_ID` usage.

**Impact**

Users can only sign in with email and password from the UI, even though the
backend supports Google login.

### 11. No frontend tests or frontend CI

**Where:** `front/package.json`, `.github/workflows/`

**Cause**

- `front/package.json` has no test script and there are no frontend test files.
- The only GitHub Actions workflow is the backend workflow (`backend.yml`).

**Impact**

TypeScript and lint errors like issue 1 are not caught automatically, and
frontend changes are not tested in CI.

---

## How to check these issues yourself

From `front/`:

```bash
pnpm install --frozen-lockfile
pnpm exec tsc -b --pretty false   # currently fails on SignupPage
pnpm lint                         # currently reports 4 errors, 2 warnings
pnpm build                        # currently fails because tsc -b fails
```
