#!/bin/sh
set -eu
# Render mounts the disk as root. Drop privileges after preparing its owner.
: "${PARTS_DESK_DATA_DIR:=/var/data}"
: "${PORT:=8000}"
# The public demo has no sign-in and keeps nothing. Everything else needs a token.
if [ "${PARTS_DESK_PUBLIC_DEMO:-}" != 1 ]; then
    case "${PARTS_DESK_OPS_TOKEN:-}" in
        *[![:space:]]*) ;;
        *) echo "Set PARTS_DESK_OPS_TOKEN to a private operator token before exposing this service." >&2; exit 1 ;;
    esac
fi
export PARTS_DESK_DATA_DIR
mkdir -p "$PARTS_DESK_DATA_DIR"
chown -R partsdesk:partsdesk "$PARTS_DESK_DATA_DIR"
# The database client looks for certificates in the home folder, and gives up when it may not look there.
export HOME=/home/partsdesk
# Not with runuser: told to stop, it gives the server only two seconds, too few to finish reading a photo.
# Azure ends a server 30 seconds after asking it to stop. This one stops waiting for a photo a little earlier.
exec setpriv --reuid partsdesk --regid partsdesk --init-groups --no-new-privs /app/.venv/bin/uvicorn \
    --factory partsdesk.api.app:create_app --host 0.0.0.0 --port "$PORT" \
    --workers 1 --timeout-graceful-shutdown 25 --no-access-log
