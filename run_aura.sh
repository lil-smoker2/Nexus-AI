#!/usr/bin/env bash
#
# Aura (Nexus AI) — one-click "app" launcher.
#
#   * Starts the FastAPI backend in the background automatically (detached, so it
#     keeps running even after you close this window/terminal).
#   * Waits until /health responds, then opens aura.html in your default browser.
#   * Idempotent: if the backend is already healthy, it just opens the frontend.
#
# Usage:
#   ./run_aura.sh        # start backend (if needed) + open frontend
#   ./run_aura.sh --stop # stop the background backend
#

set -u

PROJECT_DIR="/home/david/Documents/AI"
VENV="$PROJECT_DIR/.venv"
FRONTEND="$PROJECT_DIR/aura.html"
HOST="127.0.0.1"
PORT="8001"
BASE="http://$HOST:$PORT"
PIDFILE="$PROJECT_DIR/.aura_backend.pid"
LOGFILE="$PROJECT_DIR/.aura_backend.log"
CICARD_PIDFILE="$PROJECT_DIR/.cicard.pid"
CICARD_LOGFILE="$PROJECT_DIR/.cicard.log"
CICARD_BASE="http://127.0.0.1:8099"

cd "$PROJECT_DIR"
# Make `backend` (and `automation.py`) importable no matter how this is launched.
export PYTHONPATH="$PROJECT_DIR${PYTHONPATH:+:$PYTHONPATH}"

stop_backend() {
    if [ -f "$PIDFILE" ]; then
        local pid
        pid="$(cat "$PIDFILE" 2>/dev/null)"
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null || true
            # Give it a moment, then force-kill if still alive.
            sleep 1
            kill -9 "$pid" 2>/dev/null || true
        fi
        rm -f "$PIDFILE"
        echo "Aura backend stopped."
    else
        echo "Aura backend was not running (no pidfile)."
    fi
}

stop_cicard() {
    if [ -f "$CICARD_PIDFILE" ]; then
        local pid
        pid="$(cat "$CICARD_PIDFILE" 2>/dev/null)"
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null || true
            sleep 1
            kill -9 "$pid" 2>/dev/null || true
        fi
        rm -f "$CICARD_PIDFILE"
        echo "Cicard server stopped."
    fi
}

start_cicard() {
    if curl -sf "$CICARD_BASE/health" >/dev/null 2>&1; then
        return 0
    fi
    nohup "$VENV/bin/python" "$PROJECT_DIR/cicard-tool/src/cicard_server.py" \
        > "$CICARD_LOGFILE" 2>&1 &
    echo $! > "$CICARD_PIDFILE"
    disown 2>/dev/null || true
}

# ---------- --stop ----------
if [ "${1:-}" = "--stop" ]; then
    stop_backend
    stop_cicard
    exit 0
fi

# ---------- already running? just open frontend ----------
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    if curl -sf "$BASE/health" >/dev/null 2>&1; then
        start_cicard
        xdg-open "file://$FRONTEND"
        exit 0
    fi
    # Stale pidfile; fall through and restart.
    rm -f "$PIDFILE"
fi

# ---------- start backend in the background ----------
nohup "$VENV/bin/uvicorn" backend.main:app --host "$HOST" --port "$PORT" \
    > "$LOGFILE" 2>&1 &
echo $! > "$PIDFILE"
disown 2>/dev/null || true
start_cicard

# ---------- wait for /health (up to ~45s) ----------
for i in $(seq 1 90); do
    if curl -sf "$BASE/health" >/dev/null 2>&1; then
        xdg-open "file://$FRONTEND"
        echo "Aura is running: $BASE  (frontend opened)"
        exit 0
    fi
    sleep 0.5
done

echo "Backend did not become healthy. Check $LOGFILE" >&2
exit 1
