# CakeShop with Docker

Runs the full stack:

| Service  | URL                          |
| -------- | ---------------------------- |
| Frontend | http://localhost:8080        |
| API docs | http://localhost:8000/api/docs/ |
| Admin    | http://localhost:8080/admin/ |

## Start

```bash
docker compose up --build
```

Create an admin user (first run only):

```bash
docker compose exec backend python manage.py createsuperuser
```

Load demo categories and products:

```bash
docker compose exec backend python manage.py seed_demo
```

The command is safe to rerun and generates placeholder images in the media
volume. You can still add or edit categories and products at
http://localhost:8080/admin/.

## Stop

```bash
docker compose down          # keep data
docker compose down -v       # delete database and uploaded media
```

## Configuration

Copy the example file and edit it:

```bash
copy docker.env.example .env
```

The default settings are tuned for local HTTP (cookies are not `Secure`,
SSL redirect is off). For a real deployment, set `DEBUG=False`, a strong
`SECRET_KEY`, HTTPS origins, and `COOKIE_SECURE=True` / `COOKIE_SAMESITE=None`.

- **Email verification:** `REQUIRE_EMAIL_VERIFICATION` defaults to `False` in
  Docker because the default console email backend only prints messages to the
  backend container logs (`docker compose logs backend`). Set it to `True` and
  configure a real email backend before expecting verification or password-reset
  links to arrive.
- **Google sign-in:** set both `GOOGLE_OAUTH_CLIENT_ID` (backend token check)
  and `VITE_GOOGLE_CLIENT_ID` (frontend button) to the same Google OAuth web
  client ID. `VITE_GOOGLE_CLIENT_ID` is embedded at build time, so rebuild the
  frontend after changing it: `docker compose up -d --build frontend`.

## Notes

- The frontend is served by nginx, which proxies `/api`, `/admin`, `/static`
  and `/health` to Django. API calls are same-origin, so auth cookies work
  without CORS issues.
- Product images are stored in the `media_data` volume and served at `/media/`.
- Static files are collected on container start and served by WhiteNoise.
- The frontend Docker build runs `pnpm build` (`tsc -b && vite build`), so
  TypeScript errors fail the image build.
