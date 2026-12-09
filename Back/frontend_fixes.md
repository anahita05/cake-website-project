# Frontend fixes

The backend auth code was rewritten in two phases. Nothing in `src/` was
touched, so the frontend still needs the changes below before the new login
flow feels right.

**Full endpoint reference: [`Back/API_DOCS.md`](API_DOCS.md)** — send this to the
frontend team together with this file.

Each section is written so you can paste it straight into a GitHub issue.

## What to tell the team, short version

1. **Fix the build first** — `SignupPage.tsx` uses `register` but the form
   helper is named `registerForm` (Issue 1).
2. **Add automatic token refresh** in `src/lib/api.ts`; otherwise everyone is
   logged out after 15 minutes (Issue 2).
3. **Send emails trimmed + lowercase** (Issue 3).
4. **Add the auth store, protected routes, and a Sign out button** (Issue 4).
5. **Add the Google button** (Issue 5).
6. **Send `remember` from the checkbox** (Issue 6).
7. **Use one host for frontend and API in dev** (Issue 7).
8. **Add `/forgot-password` and `/reset-password` pages** (Issue 8).
9. **Add a set-password page** for Google users (Issue 9).
10. **Add a profile page** using `PATCH /api/auth/me/` (Issue 10).
11. **Add `/verify-email` and resend-verification UI** (Issue 11).

| # | Priority | What to fix |
|---|----------|-------------|
| 1 | P0 | Signup page does not build |
| 2 | P0 | Users get logged out after 15 minutes |
| 3 | P1 | Send emails trimmed and lowercase |
| 4 | P1 | No login state, no protected pages, no sign out |
| 5 | P1 | Google sign-in button is missing |
| 6 | P1 | "Remember me" does nothing |
| 7 | P2 | Login breaks when you open the app on `localhost` |
| 8 | P1 | "Forgot password" link goes nowhere |
| 9 | P1 | Google users need a "set password" page |
| 10 | P2 | No profile editing page |
| 11 | P1 | New accounts cannot log in until the email is verified |

**Priority:** P0 = app is broken, P1 = login does not fully work, P2 = polish
or waiting on backend work.

## What the backend does now

```
POST /api/auth/register/  {username, email, password}  -> 201 user (unverified)
POST /api/auth/login/     {email, password, remember}  -> 200 user + cookies
POST /api/auth/refresh/   (no body, uses cookie)       -> 200 user + new cookies
POST /api/auth/logout/    (no body)                    -> 200, cookies cleared
GET  /api/auth/me/                                     -> 200 user, or 401
PATCH /api/auth/me/       {phone_number, first_name, last_name} -> 200 user
POST /api/auth/google/    {credential}                 -> 200 user + cookies
POST /api/auth/set-password/  {current_password, new_password}  -> 200
POST /api/auth/password-reset/  {email}                -> 200 (always same answer)
POST /api/auth/password-reset/confirm/  {uid, token, password}  -> 200
POST /api/auth/verify-email/  {uid, token}             -> 200
POST /api/auth/resend-verification/  {email}           -> 200 (always same answer)
```

Things that changed:

- Access cookie lasts **15 minutes** (it was 30).
- Refresh cookie lasts 7 days and **changes every time it is used**.
- Logging out now really kills the session on the server.
- Emails are stored lowercase and login ignores case.
- Login allows 5 tries per minute per IP, then returns `429`.
- Requests from an unknown origin get `403`.
- Login accepts `remember`: `true` keeps the session for 7 days, `false` (or
  omitted) makes it end when the browser closes.
- Users now also get `first_name` and `last_name` back from the API.
- Changing or resetting a password signs the user out of every device.
- New password accounts must verify their email before logging in. The user
  object now has `email_verified`; Google accounts start verified.

Full request/response details, error codes, and rate limits are in
[`API_DOCS.md`](API_DOCS.md).

---

## 1. P0 — Signup page does not build

**Labels:** `bug`, `frontend`, `build`

**What's wrong**

`SignupPage.tsx` renames `register` to `registerForm` when it reads the form
helper, but the JSX still calls `register(...)`. So the build fails.

```
src/pages/SignupPage.tsx:44    register: registerForm,
src/pages/SignupPage.tsx:108   {...register("fullName")}
src/pages/SignupPage.tsx:119   {...register("email")}
src/pages/SignupPage.tsx:131   {...register("password")}
src/pages/SignupPage.tsx:144   {...register("confirmPassword")}
src/pages/SignupPage.tsx:153   {...register("agreeToTerms")}
```

**How to check**

```
npx tsc -b
# error TS6133: 'registerForm' is declared but its value is never read.
# error TS2304: Cannot find name 'register'.
```

**Fix**

Change the name back to `register`. Nothing clashes: the API call is imported
as `registerApi`.

```tsx
// src/pages/SignupPage.tsx:43
const {
  register,
  handleSubmit,
  watch,
  formState: { errors },
} = useForm<SignupSchema>({
```

**Done when**

- `npx tsc -b` passes.
- The signup form still works.

---

## 2. P0 — Users get logged out after 15 minutes

**Labels:** `bug`, `frontend`, `auth`

**What's wrong**

`src/lib/api.ts` just throws on any error. It never tries to refresh the
session. So when the 15 minute access token expires, every page breaks with
"please sign in", even though the refresh cookie is still good for 7 days.

The helpers `refreshSession()` and `getCurrentUser()` already exist in
`src/service/auth.service.ts` but nothing uses them.

**How to check**

1. Log in.
2. Wait 15 minutes (or set `ACCESS_TOKEN_LIFETIME` to 10 seconds for a test).
3. Open `/orders` — you get a 401 even though a refresh would have worked.

**Fix**

Split `api.ts` into two small parts, then retry once after a refresh. Only one
refresh runs even if many requests fail at the same time.

```ts
// src/lib/api.ts
let refreshInFlight: Promise<boolean> | null = null;

const AUTH_PATHS = [
  "/api/auth/login/",
  "/api/auth/register/",
  "/api/auth/refresh/",
  "/api/auth/logout/",
];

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

export async function apiFetch<T>(path: string, init: RequestInit = {}) {
  let res = await rawFetch(path, init);

  if (res.status === 401 && !AUTH_PATHS.some((p) => path.startsWith(p))) {
    if (await refreshOnce()) {
      res = await rawFetch(path, init); // try once more
    } else {
      window.dispatchEvent(new CustomEvent("auth:expired"));
    }
  }

  return handleResponse<T>(res);
}
```

- `rawFetch` is the `fetch` call you already have.
- `handleResponse` is the existing body parsing plus `ApiError`.
- Skip the retry if the request was aborted.

**Done when**

- An expired access token refreshes quietly and the page loads.
- 10 requests failing together trigger only 1 refresh call.
- If refresh also fails, the user is sent to `/login` (no endless loop).

---

## 3. P1 — Send emails trimmed and lowercase

**Labels:** `frontend`, `auth`

**What's wrong**

The backend now trims and lowercases emails. The frontend still sends whatever
the user typed, so `  Test@Example.COM ` looks different from what gets stored.

```
src/pages/LoginPage.tsx:51    await login({ email: data.email, ... });
src/pages/SignupPage.tsx:67   email: data.email,
```

**Fix**

```tsx
// LoginPage.tsx
await login({ email: data.email.trim().toLowerCase(), password: data.password });

// SignupPage.tsx
email: data.email.trim().toLowerCase(),
```

**Done when**

- `  Test@Example.COM ` logs in and signs up fine.
- No spaces are ever sent to the API.

---

## 4. P1 — No login state, no protected pages, no sign out

**Labels:** `frontend`, `auth`

**What's wrong**

The app never remembers who is logged in:

- `Navbar.tsx` always shows "Login / Signup" and there is no way to sign out,
  even though `logout()` exists.
- `/cart` and `/orders` open for everyone.
- Reloading the page forgets the user, even though the cookies are still valid.

**Fix**

**a. Add a small auth store** (`src/store/authStore.ts`), like `cartStore.ts`:

```ts
type Status = "loading" | "authenticated" | "anonymous";

interface AuthStore {
  user: User | null;
  status: Status;
  bootstrap: () => Promise<void>;   // call refreshSession() once on load
  login: (input: LoginInput) => Promise<void>;
  register: (input: RegisterInput) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (user: User | null) => void;
}
```

**b. Load it once** in `RootLayout.tsx`:

```tsx
useEffect(() => {
  void useAuthStore.getState().bootstrap();
}, []);
```

**c. Guard private pages** with a `ProtectedRoute`:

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

Wrap `cart` and `orders` with it. After login, go back to
`location.state?.from ?? "/"`.

**d. Navbar:** logged out shows the current link; logged in shows the username,
"My Orders" and "Sign out".

**Done when**

- Reloading the page keeps you logged in.
- Opening `/orders` while logged out sends you to `/login`, and signing in
  brings you back.
- "Sign out" clears the cookies and the store.

---

## 5. P1 — Google sign-in button is missing

**Labels:** `frontend`, `auth`

**What's wrong**

`POST /api/auth/google/` works but nothing in the UI calls it. The login page
even draws an "or" divider with nothing under it:

```
src/pages/LoginPage.tsx:143-147
```

**Fix**

1. Add `VITE_GOOGLE_CLIENT_ID` to `.env` (same value as the backend's
   `GOOGLE_OAUTH_CLIENT_ID`).
2. Load Google's script in `index.html`:

```html
<script src="https://accounts.google.com/gsi/client" async defer></script>
```

3. Add the API call:

```ts
export function googleLogin(credential: string): Promise<User> {
  return apiFetch<User>("/api/auth/google/", {
    method: "POST",
    body: JSON.stringify({ credential }),
  });
}
```

4. Add a `GoogleSignInButton` component under the "or" divider. On success,
   save the user in the auth store and go to the home page.

Show these messages:

| Status | Message |
|--------|---------|
| 401 | Invalid Google credential. |
| 409 | This email already has an account. Please sign in with your password. |
| 503 | Google sign-in is unavailable right now. Try again soon. |

A `409` is rare: with the default backend settings, a Google email that already
has a password account is linked and signed in automatically.

**Done when**

- A new Google user is created and logged in.
- A Google user whose email already has a password account gets logged into
  that same account.

---

## 6. P1 — "Remember me" does nothing

**Labels:** `frontend`, `auth`

**What's wrong**

The checkbox exists but its value is never sent. The backend now accepts it,
but because it is missing the API treats every login as "don't remember", so
the session ends when the browser closes.

```
src/pages/LoginPage.tsx:51
await login({ email: data.email, password: data.password });
```

**Fix**

1. Add `remember?: boolean` to `LoginInput` in `src/types/auth.ts`.
2. Send it:

```tsx
await login({
  email: data.email.trim().toLowerCase(),
  password: data.password,
  remember: data.rememberMe,
});
```

**Done when**

- Unchecked: closing the browser ends the session.
- Checked: the session survives a browser restart for up to 7 days.
- Refreshing the page does not change the choice.

---

## 7. P2 — Login breaks when you open the app on `localhost`

**Labels:** `documentation`, `frontend`, `devx`

**What's wrong**

The API address defaults to `http://127.0.0.1:8000`. In development the cookie
is `SameSite=Lax`, and browsers do not send those cookies between `localhost`
and `127.0.0.1` because they count as different sites.

So if you open `http://localhost:5173`, login returns 200 but every request
after that is anonymous.

**How to check**

1. Backend on `127.0.0.1:8000`.
2. Open `http://localhost:5173`.
3. Log in — it works. Then `GET /api/auth/me/` returns 401.

**Fix**

Pick one. The main README now has a matching note, so just make the app follow
it.

**Option A — same host everywhere (quickest)**

Open `http://127.0.0.1:5173` instead of `localhost:5173`.
Or set `VITE_API_BASE_URL=http://localhost:8000` and use `localhost:5173`.

**Option B — add a Vite proxy (cleaner)**

```ts
// vite.config.ts
server: {
  proxy: {
    "/api": { target: "http://127.0.0.1:8000", changeOrigin: false },
  },
},
```

With a proxy the API looks same-origin, so no CORS and no cookie problem.

**Done when**

- The frontend `.env` uses the same host as the API (or the proxy is added).
- Logging in and reloading keeps you logged in.

---

## 8. P1 — "Forgot password" link goes nowhere

**Labels:** `frontend`, `auth`

**What's wrong**

The link points to `/forgot-password`, which is not a route, so it falls
through to the "ComingSoon" page. The backend endpoints exist now, so only the
pages are missing.

```
src/pages/LoginPage.tsx:114-119
```

**Fix**

1. Add `/forgot-password`: an email form that calls
   `POST /api/auth/password-reset/`. Always show
   "If that email exists, a reset link has been sent."
2. Add `/reset-password`: reads `?uid=...&token=...` from the URL, asks for the
   new password twice, and calls
   `POST /api/auth/password-reset/confirm/` with `{uid, token, password}`.
3. Add these two calls next to the others in `src/service/auth.service.ts`.

```ts
export function requestPasswordReset(email: string) {
  return apiFetch<{ message: string }>("/api/auth/password-reset/", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export function confirmPasswordReset(uid: string, token: string, password: string) {
  return apiFetch<{ message: string }>("/api/auth/password-reset/confirm/", {
    method: "POST",
    body: JSON.stringify({ uid, token, password }),
  });
}
```

The email link looks like
`http://localhost:5173/reset-password?uid=...&token=...`, so the route must be
`/reset-password`.

**Testing it in dev**

The backend prints the reset email to the terminal (console email backend), so
you do not need a mail server. Start the backend, submit the form, and copy the
link from the `runserver` output.

Only **3 reset requests per hour per IP** are allowed — if testing gives `429`,
wait or clear the throttle cache.

**Done when**

- The link opens a real page.
- A link from the email sets a new password and the user can log in with it.
- A used or expired link shows "Invalid or expired reset link."
- Unknown emails show the same generic message (no account leak).

---

## 9. P1 — Google users need a "set password" page

**Labels:** `frontend`, `auth`

**What's wrong**

Accounts created with Google have no password. The backend now has
`POST /api/auth/set-password/`, but there is no page for it, so those users can
only ever sign in with Google.

**Fix**

Add a `/account/password` page (behind the login guard):

- If the user was created with Google, ask only for a new password.
- If the user already has a password, also ask for the current one.
- Call `POST /api/auth/set-password/` with
  `{current_password?, new_password}`.
- On success, the backend clears the cookies and replies
  "Password updated. Please sign in again." — send the user to `/login`.

```ts
export function setPassword(input: { current_password?: string; new_password: string }) {
  return apiFetch<{ message: string }>("/api/auth/set-password/", {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

Show field errors from `current_password` and `new_password`.

**Done when**

- A Google user can add a password and then log in with email + password.
- A user with a password must enter the current one.
- After a successful change the user is signed out and must log in again.

---

## 10. P2 — No profile editing page

**Labels:** `frontend`, `auth`

**What's wrong**

`PATCH /api/auth/me/` now accepts `phone_number`, `first_name` and
`last_name`, but nothing in the UI uses it.

**Fix**

1. Add `first_name` and `last_name` to the `User` type in
   `src/types/auth.ts` (the API already returns them).
2. Add a `/account` page with a small form for those three fields and save it
   with `PATCH /api/auth/me/`.

Email and username cannot be changed here, so show them read-only.

Show these errors:
- `phone_number` — "Enter a valid phone number." or "This phone number is
  already in use."
- Empty phone number clears it, which is allowed.

**Done when**

- Saving the form updates the Navbar name and survives a reload.

---

## 11. P1 — New accounts cannot log in until the email is verified

**What happens now**

- `POST /api/auth/register/` creates the account with `email_verified: false`
  and emails a link to `/verify-email?uid=...&token=...`.
- `POST /api/auth/login/` returns `403` for unverified accounts:

  ```json
  {
    "error": "Please verify your email address before signing in.",
    "code": "email_not_verified"
  }
  ```

- Google sign-ins are verified automatically, so this only affects password
  sign-ups.

**What the frontend needs**

1. **Signup success screen.** Do not log the user in after signup. Show "Check
   your inbox to confirm your email" and a "Resend email" button.
2. **Login error handling.** If the response has `code: "email_not_verified"`,
   show a verification-required screen with the email address and a resend
   button instead of "invalid credentials".
3. **Add `/verify-email`.** Read `uid` and `token` from the query string and
   call:

   ```ts
   export async function verifyEmail(uid: string, token: string) {
     const res = await fetch(`${API_URL}/api/auth/verify-email/`, {
       method: "POST",
       headers: { "Content-Type": "application/json" },
       body: JSON.stringify({ uid, token }),
     });
     return res;
   }
   ```

   - `200` → "Email verified" and a link to `/login`.
   - `400` → "This link is invalid or has expired" plus a resend button.
4. **Resend form.** `POST /api/auth/resend-verification/` with `{email}`. It
   always returns `200`, so show the same generic message every time.
5. **Profile / account page.** `email_verified` is now part of the user object.
   Show a small "Email not verified" banner with a resend button when it is
   `false`.

**Dev tip:** the backend prints verification emails to its terminal (console
email backend), so copy the link from there while testing.

**Done when**

- Signing up does not sign the user in and shows the "check your inbox" screen.
- Opening the emailed link verifies the account and login succeeds.
- An unverified login shows the resend option, not "invalid credentials".

---

## Extra notes for the frontend

1. Access token lasts 15 minutes. Refresh when you get a 401.
2. Never store the refresh token in JS. It lives in a cookie and changes every
   time it is used.
3. `429` means too many tries. Show "Too many attempts, try again in a minute"
   instead of a generic error.
4. If you serve the app from a new host or port, add it to the backend's
   `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS`.
5. `User@Example.com` and `user@example.com` are the same account.
6. A password change or reset logs the user out everywhere, so redirect to
   `/login` afterwards.
7. Password-reset links expire after 1 hour.
8. Email-verification links also expire after 1 hour.
9. If the backend prints `{"code": "email_not_verified"}` on login, the user
   must open the verification email (or press resend) before signing in.
