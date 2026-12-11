#!/bin/sh
# Apply migrations, collect static files, then start the server.
set -e

attempt=1
until python manage.py migrate --noinput; do
  if [ "$attempt" -ge 30 ]; then
    echo "Database is not ready after 30 attempts." >&2
    exit 1
  fi
  echo "Database not ready yet (attempt $attempt). Retrying in 2s..."
  attempt=$((attempt + 1))
  sleep 2
done

python manage.py collectstatic --noinput

exec "$@"
