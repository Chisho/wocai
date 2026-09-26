# syntax=docker/dockerfile:1

# ---- stage 1: build the frontend ------------------------------------------
FROM node:22-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- shared base -----------------------------------------------------------
FROM python:3.12-slim AS base
RUN useradd --create-home --uid 1000 wocai
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app/backend

# ---- dev: source bind-mounted, uvicorn --reload (docker-compose.dev.yml) --
FROM base AS dev
# Install against package metadata only, so the later bind mount of ./backend
# overlays real source at the same path without needing a reinstall.
COPY backend/pyproject.toml backend/requirements.lock ./
# `worker` is uv (Phase 8C): the installer that builds each project's own
# environment. The curated packages (pandas, openpyxl, Pillow, pypdf) left
# the image; they are a project's default `requirements.in` now. The lock
# pins and hashes uv, every runtime dependency and the build backend, as the
# runtime stage installs them (BUG-024, security L-3; its header says how to
# refresh it). Only the `dev` extra resolves afresh; `pip check` fails the
# build on a conflict.
RUN mkdir -p wocai && touch wocai/__init__.py \
    && pip install --no-cache-dir --require-hashes -r requirements.lock \
    && pip install --no-cache-dir --no-build-isolation -e ".[dev,worker]" \
    && pip check
# /run/wocai: the worker's socket volume takes this owner (Phase 8B).
# /data/envs: the worker's project environments volume (Phase 8C).
RUN mkdir -p /data/projects /data/config /data/envs /run/wocai && chown -R wocai:wocai /data /app /run/wocai
USER wocai
# --timeout-graceful-shutdown: this uvicorn drains every open connection's
# task before it sends the app its own shutdown event, so a websocket task
# parked on an empty queue blocks that drain forever (BUG-007) — the fix in
# wocai/hub.py never runs in time to wake it. The bound below is uvicorn's
# own backstop: past it, uvicorn cancels the stuck task itself, so the app's
# shutdown event still fires and hub.close() still runs, just a few seconds
# later than intended. Set here because a reload swaps the worker the same
# way; the runtime stage carries the same value.
CMD ["uvicorn", "wocai.main:app", "--host", "0.0.0.0", "--port", "8700", "--reload", "--timeout-graceful-shutdown", "3"]

# ---- runtime: the one production image (SPEC §10) --------------------------
FROM base AS runtime
# The package and its metadata only. Never backend/tests/: the fakes there
# (mock_openai.py, fake_llm.py) must not ship, and pytest is not a runtime
# dependency. A non-editable install: the source is site-packages content
# and the only bind mounts are /data/*.
# Dependencies first, from the lock (BUG-024, security L-3): every build
# installs the same files, each checked against its hash. The package adds
# none (`--no-deps`) and builds with the locked setuptools
# (`--no-build-isolation`), so nothing unpinned is fetched at all.
COPY backend/requirements.lock ./requirements.lock
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY backend/pyproject.toml ./pyproject.toml
COPY backend/wocai/ ./wocai/
# pip's own build step leaves a `build/` copy of the source tree and a
# `wocai.egg-info/` metadata folder behind in the working directory; both go
# too, so /app/backend ends up holding nothing once the install is done.
RUN pip install --no-cache-dir --no-deps --no-build-isolation . \
    && pip check \
    && rm -rf ./wocai ./pyproject.toml ./requirements.lock ./build ./wocai.egg-info
COPY --from=frontend-build /app/frontend/dist /app/static
ENV WOCAI_STATIC_ROOT=/app/static
# /data only: /app/static stays root-owned, so the served UI is not
# writable by the uid that runs agent scripts (security M-6).
# /run/wocai: the worker's socket volume takes this owner (Phase 8B).
# /data/envs: the worker's project environments volume (Phase 8C).
RUN mkdir -p /data/projects /data/config /data/envs /run/wocai && chown -R wocai:wocai /data /run/wocai
USER wocai
EXPOSE 8700
# python:3.12-slim has no curl; the interpreter is already here.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8700/api/health', timeout=2)"
# See the dev stage's comment on --timeout-graceful-shutdown: it is what
# keeps `docker compose down` with a socket attached under Docker's own
# 10 s kill grace period, on this uvicorn version.
CMD ["uvicorn", "wocai.main:app", "--host", "0.0.0.0", "--port", "8700", "--timeout-graceful-shutdown", "3"]
