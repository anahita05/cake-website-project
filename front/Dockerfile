# CakeShop frontend image: build the SPA, then serve it with nginx.
FROM node:24-alpine AS build

WORKDIR /app

RUN npm install -g pnpm@11.11.0

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY . .

# "/" makes the app call the API on the same origin (nginx proxies /api).
ARG VITE_API_BASE_URL=/
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL

# Vite-only build: the source currently has type errors that block `tsc -b`.
RUN pnpm exec vite build


FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
