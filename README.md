<div align="center">

<img src="front/src/assets/HomeIcon/chocolate-cake.jpg" width="96" alt="CakeShop" />

# 🎂 CakeShop

**A modern full-stack bakery storefront.**

Browse cakes, manage a cart, and track orders — powered by Django and React.

<br />

![Django](https://img.shields.io/badge/Django-6.1-092E20?style=for-the-badge&logo=django&logoColor=white)
![DRF](https://img.shields.io/badge/DRF-3.18-A30000?style=for-the-badge)
![React](https://img.shields.io/badge/React-19-61DAFB?style=for-the-badge&logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-4-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?style=for-the-badge&logo=docker&logoColor=white)

<br />

<p align="center">
  <img src="front/src/assets/HomeIcon/chocolate-cake.jpg" width="120" alt="Chocolate cake" />
  <img src="front/src/assets/HomeIcon/Strawberry-cake.jpg" width="120" alt="Strawberry cake" />
  <img src="front/src/assets/HomeIcon/fruit-cake.jpg" width="120" alt="Fruit cake" />
  <img src="front/src/assets/HomeIcon/macaron.jpg" width="120" alt="Macarons" />
</p>

</div>

---

## ✨ Features

- 🛍️ **Product catalog** — categories, product detail pages, ratings and pricing.
- 🛒 **Shopping cart** — quantity controls with persisted state.
- 📦 **Orders** — order history with status tracking.
- 🔐 **Authentication** — email/password, Google OAuth, and email verification.
- 🍪 **Secure sessions** — JWTs stored in HttpOnly cookies with rotation and revocation.
- 🛠️ **Admin panel** — manage products, categories, carts and orders.
- 🐳 **Dockerized** — one command for the full stack.
- ✅ **Tested backend** — auth, products, cart and orders, plus CI on SQLite and PostgreSQL.

## 🧱 Tech Stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Django 6.1 · Django REST Framework · SimpleJWT · drf-spectacular · Gunicorn · WhiteNoise |
| **Frontend** | React 19 · TypeScript · Vite · Tailwind CSS 4 · React Router 7 · Zustand · React Hook Form + Zod |
| **Database** | PostgreSQL 17 in Docker · SQLite for local dev |
| **Infra** | Docker Compose · Nginx · GitHub Actions |

## 🏗️ Architecture

```mermaid
flowchart LR
    U[Browser] --> N[Nginx :8080]
    N --> R[React SPA]
    N -->|/api · /admin · /static| D[Django + DRF :8000]
    D --> P[(PostgreSQL)]
    D --> M[(Media volume)]
```

The frontend talks to the API through the **same origin**, so HttpOnly auth cookies work without cross-site issues.

## 🚀 Quick Start (Docker)

```bash
# optional: customise ports, database and secrets
cp docker.env.example .env        # Windows: copy docker.env.example .env

docker compose up --build
```

Create the first admin account:

```bash
docker compose exec backend python manage.py createsuperuser
```

| Service | URL |
| --- | --- |
| 🍰 Storefront | <http://localhost:8080> |
| 📖 API docs | <http://localhost:8000/api/docs/> |
| 🛠️ Admin | <http://localhost:8080/admin/> |

Load demo categories and products:

```bash
docker compose exec backend python manage.py seed_demo
```

The command is idempotent and generates placeholder product images locally.
You can also add catalog items manually in the admin panel.

Stop the stack with `docker compose down`, or wipe the database and uploads with `docker compose down -v`.

See [DOCKER.md](DOCKER.md) for details.

## 💻 Local Development

### Backend

```bash
# Run from the repository root
python -m venv venv
venv\Scripts\activate           # macOS/Linux: source venv/bin/activate

cd Back
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

### Frontend

```bash
cd front
pnpm install
pnpm dev
```

> **Tip:** open the frontend and API on the same host (`localhost` everywhere or `127.0.0.1` everywhere). Mixing them makes the browser treat auth cookies as cross-site.

## 🔌 API Overview

Base URL: `http://localhost:8000`

| Area | Endpoints |
| --- | --- |
| **Auth** | `register/` · `login/` · `refresh/` · `logout/` · `me/` · `google/` · `set-password/` · `password-reset/` · `verify-email/` |
| **Products** | `GET products/` · `GET products/categories/` · `GET products/<uuid>/` |
| **Cart** | `GET cart/` · `POST cart/items/` · `PATCH/DELETE cart/items/<uuid>/` · `DELETE cart/clear/` |
| **Orders** | `GET orders/` · `POST orders/create/` · `GET orders/<id>/` · `POST orders/<id>/cancel/` · `PATCH orders/<id>/status/` (staff) |

Full schema and interactive docs at `/api/schema/` and `/api/docs/`.

## 🔐 Auth at a Glance

| Token | Lifetime | Stored in |
| --- | --- | --- |
| `access_token` | 15 minutes | HttpOnly cookie (all paths) |
| `refresh_token` | 7 days | HttpOnly cookie (`/api/auth/` only) |

- Refresh tokens rotate on every refresh; old tokens are blacklisted.
- `remember=true` keeps the session across browser restarts.
- Changing a password revokes every refresh token for that user.
- The API accepts either the cookie or `Authorization: Bearer <token>`.

## 🗂️ Project Structure

```text
CakeShop/
├── Back/                  Django REST API
│   ├── accounts/          custom user, auth, Google OAuth, emails
│   ├── products/          categories and products
│   ├── cart/              cart and cart items
│   ├── orders/            orders and order items
│   └── core/              settings, URLs, health check
├── front/                 React single-page app
│   ├── src/pages/         home, product, cart, orders, auth
│   ├── src/components/    UI building blocks
│   ├── src/service/       typed API clients
│   └── src/store/         Zustand cart store
├── docker-compose.yml
├── docker.env.example
└── DOCKER.md
```

## 🧪 Tests

```bash
cd Back
python manage.py test
```

CI runs the backend test suite on both SQLite and PostgreSQL 17 on every push and pull request via [.github/workflows/backend.yml](.github/workflows/backend.yml).

## 🗺️ Roadmap

- [ ] Connect the cart UI to the backend cart API
- [ ] Wire checkout to the orders API
- [ ] Add Google sign-in to the frontend
- [ ] Add frontend tests
- [x] Add demo seed data

---

<div align="center">

Made with ❤️ — and a lot of cake.

</div>
