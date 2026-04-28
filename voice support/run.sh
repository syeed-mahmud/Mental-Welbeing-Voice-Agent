#!/usr/bin/env bash
# Local-dev launcher. Runs the LiveKit agent worker and the FastAPI service
# side-by-side. Stop with Ctrl-C — both processes are killed by the trap.
#
# Production: deploy each separately.
#
# Usage:
#   ./run.sh           # both processes
#   ./run.sh agent     # just the worker (good if API runs in another shell)
#   ./run.sh api       # just the API (good if worker runs elsewhere)

set -euo pipefail

cd "$(dirname "$0")"

PY=".venv/bin/python"
if [[ ! -x "$PY" ]]; then
    echo "No venv at .venv. Create one and 'pip install -r requirements.txt' first." >&2
    exit 1
fi

PORT="${API_PORT:-8000}"
MODE="${1:-both}"

run_agent() {
    cd src && "../$PY" agent.py dev
}

run_api() {
    "$PY" -m uvicorn src.api:app --reload --host 0.0.0.0 --port "$PORT"
}

case "$MODE" in
    agent) run_agent ;;
    api) run_api ;;
    both)
        # Start both, kill children on exit.
        run_agent &
        AGENT_PID=$!
        run_api &
        API_PID=$!
        trap 'kill "$AGENT_PID" "$API_PID" 2>/dev/null || true' EXIT INT TERM
        wait
        ;;
    *)
        echo "Usage: $0 [agent|api|both]" >&2
        exit 2
        ;;
esac
