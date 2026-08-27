#!/usr/bin/env bash
set -euo pipefail

echo "[entrypoint] waiting for postgres..."
python - <<'PY'
import os, time, socket, urllib.parse
url = os.environ.get("DATABASE_URL", "postgresql+psycopg2://tdc:tdc@postgres:5432/tdc")
parsed = urllib.parse.urlparse(url.replace("postgresql+psycopg2", "postgresql"))
host, port = parsed.hostname or "postgres", parsed.port or 5432
for attempt in range(60):
    try:
        with socket.create_connection((host, port), timeout=2):
            print(f"[entrypoint] postgres reachable at {host}:{port}")
            break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit(f"[entrypoint] postgres never came up at {host}:{port}")
PY

echo "[entrypoint] running migrations..."
alembic upgrade head

if [ "${SEED_ON_STARTUP:-true}" = "true" ]; then
  echo "[entrypoint] seeding demo data..."
  python -m app.seed
else
  echo "[entrypoint] demo seeding disabled"
fi

echo "[entrypoint] starting api on :8000"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers
