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

## Notes

- The frontend is served by nginx, which proxies `/api`, `/admin`, `/static`
  and `/health` to Django. API calls are same-origin, so auth cookies work
  without CORS issues.
- Product images are stored in the `media_data` volume and served at `/media/`.
- Static files are collected on container start and served by WhiteNoise.
- The frontend image builds the SPA with Vite. The source currently has type
  errors that block `tsc -b`; run `pnpm build` after fixing them to re-enable
  full type-checking in Docker.
