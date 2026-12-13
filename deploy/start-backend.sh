#!/bin/sh
set -eu

: "${HUB_AUTH_USER:?Set HUB_AUTH_USER}"
: "${HUB_AUTH_PASSWORD:?Set HUB_AUTH_PASSWORD}"
: "${HUB_PUBLIC_ORIGIN:?Set HUB_PUBLIC_ORIGIN to the exact Vercel HTTPS origin}"
if [ -n "${RENDER_EXTERNAL_HOSTNAME:-}" ]; then
    public_host=${HUB_PUBLIC_ORIGIN#https://}
    export HUB_ALLOWED_HOSTS="${RENDER_EXTERNAL_HOSTNAME},${public_host%/}"
fi
: "${HUB_ALLOWED_HOSTS:?Set HUB_ALLOWED_HOSTS to the backend and Vercel hostnames}"
if [ "${HUB_FETCH_MODELS:-0}" = "1" ]; then
    python scripts/models.py
fi
exec python -m uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-8080}" --workers 1
