# syntax=docker/dockerfile:1
#
# Built and run by LiveKit Cloud Agents (`lk agent create` / `lk agent deploy`).
# LiveKit injects LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET at runtime;
# all other secrets are set via `lk agent update-secrets` (or read from the
# .env / .env.local file at create time).

ARG PYTHON_VERSION=3.11
FROM python:${PYTHON_VERSION}-slim AS base

ENV PYTHONUNBUFFERED=1
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

# Keep the HuggingFace cache inside /app so models downloaded in the build
# stage are captured by `COPY --from=build /app /app` into the production
# image (default ~/.cache lives outside /app and is lost). Same path in both
# stages so the runtime finds what the build downloaded.
ENV HF_HOME=/app/.cache/huggingface

# ---- Build stage ----
FROM base AS build

# Build deps for native Python packages (numpy, cffi, etc.).
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc g++ python3-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy lockfile-equivalent first so dependency layer is cached.
COPY requirements.txt ./

RUN python -m venv .venv
ENV PATH="/app/.venv/bin:$PATH"
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the source.
COPY . .

# Pre-download VAD weights, turn-detector model, etc. so cold starts are fast.
RUN python src/agent.py download-files

# ---- Production stage ----
FROM base

ARG UID=10001
RUN adduser --disabled-password --gecos "" --home "/app" --shell "/sbin/nologin" --uid "${UID}" appuser

WORKDIR /app
COPY --from=build --chown=appuser:appuser /app /app
ENV PATH="/app/.venv/bin:$PATH"

USER appuser

# `start` is the worker mode: connects to LiveKit Cloud and waits for jobs.
CMD ["python", "src/agent.py", "start"]
