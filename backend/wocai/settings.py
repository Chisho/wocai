from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    projects_root: Path
    config_root: Path
    watch_force_polling: bool
    watch_poll_ms: int
    static_root: Path | None
    """The built frontend the production image serves from the one FastAPI
    process (SPEC §9, §10). None in dev and in tests: Vite serves the UI."""
    allowed_hosts: tuple[str, ...]
    """The Host names the app answers to (security I-1). A request whose
    Host is not listed is refused, so a DNS-rebound name cannot become a
    same-origin client of the API. Loopback by default; `WOCAI_ALLOWED_HOSTS`
    (a comma list) adds the name of this machine when the port is opened
    to others."""
    container_name: str | None
    """The name of the Docker container the app runs in (Phase 8A), from
    `WOCAI_CONTAINER_NAME`. The frontend builds "Open in VS Code" links into
    that container with it. None outside Docker: the buttons are disabled."""
    worker_socket: Path
    """The script worker's Unix socket (Phase 8B), `WOCAI_WORKER_SOCKET`."""
    exports_root: Path
    """The export area (Pass 5, L2), `WOCAI_EXPORTS_ROOT`: a folder in the
    app container only, never a shared volume."""


# "[::1]" never matches in Starlette's TrustedHostMiddleware (it splits the
# Host header on ":"); it is reached only through `origin_allowed`'s
# `strip("[]")`, so an IPv6 loopback Origin passes the Origin rule.
DEFAULT_ALLOWED_HOSTS = ("localhost", "127.0.0.1", "[::1]")


def load_settings() -> Settings:
    static = os.environ.get("WOCAI_STATIC_ROOT", "")
    return Settings(
        projects_root=Path(os.environ.get("WOCAI_PROJECTS_ROOT", "/data/projects")),
        config_root=Path(os.environ.get("WOCAI_CONFIG_ROOT", "/data/config")),
        # A Windows bind mount may deliver no inotify events for host-side
        # edits (CR-004 delta 11); polling is the opt-in fallback.
        watch_force_polling=os.environ.get("WOCAI_WATCH_FORCE_POLLING", "") in ("1", "true", "yes"),
        watch_poll_ms=int(os.environ.get("WOCAI_WATCH_POLL_MS", "2000")),
        static_root=Path(static) if static else None,
        allowed_hosts=_hosts(os.environ.get("WOCAI_ALLOWED_HOSTS", "")),
        container_name=os.environ.get("WOCAI_CONTAINER_NAME", "").strip() or None,
        worker_socket=Path(os.environ.get("WOCAI_WORKER_SOCKET", "/run/wocai/worker.sock")),
        exports_root=Path(os.environ.get("WOCAI_EXPORTS_ROOT", "/tmp/wocai-exports")),
    )


def _hosts(value: str) -> tuple[str, ...]:
    """Loopback plus the names the environment adds — each one stripped and
    lower-cased, empty entries dropped. Loopback is never removed: the
    guard trusts it in every case, and a list without it would lock the
    healthcheck out."""
    extra = (name.strip().lower() for name in value.split(",") if name.strip())
    return DEFAULT_ALLOWED_HOSTS + tuple(name for name in extra if name not in DEFAULT_ALLOWED_HOSTS)
