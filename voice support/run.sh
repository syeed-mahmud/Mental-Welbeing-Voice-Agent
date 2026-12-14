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
#   ./run.sh litellm   # LiteLLM proxy on 127.0.0.1:4000 (for LLM_PROVIDER=litellm)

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

# LiteLLM proxy. Uses a local `litellm` install if present
# (pip install 'litellm[proxy]'), otherwise the pinned Docker image. Provider
# keys and LITELLM_MASTER_KEY are read from .env. Bound to localhost only.
LITELLM_PORT="${LITELLM_PORT:-4000}"
LITELLM_IMAGE="${LITELLM_IMAGE:-ghcr.io/berriai/litellm:v1.83.7-stable}"

run_litellm() {
    if [[ -x .venv/bin/litellm ]]; then
        set -a; [[ -f .env ]] && . ./.env; set +a
        .venv/bin/litellm --config litellm/config.yaml --host 127.0.0.1 --port "$LITELLM_PORT"
    else
        docker run --rm \
            -p "127.0.0.1:${LITELLM_PORT}:4000" \
            --env-file .env \
            -v "$PWD/litellm/config.yaml:/app/config.yaml:ro" \
            "$LITELLM_IMAGE" --config /app/config.yaml --port 4000
    fi
}

case "$MODE" in
    agent) run_agent ;;
    litellm) run_litellm ;;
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
        echo "Usage: $0 [agent|api|both|litellm]" >&2
        exit 2
        ;;
esac
