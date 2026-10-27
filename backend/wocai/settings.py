from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import wocai

REPO = Path(wocai.__file__).parents[2]
"""The repo folder: `backend/wocai/__init__.py` is two folders below it. The
default folders of the app are under it (copilot-local design §6), but for
the projects root (`DEFAULT_PROJECTS_ROOT`)."""

DEFAULT_PROJECTS_ROOT = Path.home() / "Wocai" / "projects"
"""The projects root when `WOCAI_PROJECTS_ROOT` is not set. It is not in the
repo: Copilot CLI reads AGENTS.md at the root of the git work tree of its
working folder, and the AGENTS.md of the repo is for the developers of
Wocai, not for a stage or a turn (ruling R34, F1)."""


@dataclass(frozen=True)
class Settings:
    projects_root: Path
    """`WOCAI_PROJECTS_ROOT`; default `<user home>/Wocai/projects`. Resolved
    one time here (ruling R34, F3): through a junction, a subst drive or a
    mapped drive, a second spelling of the same folder would make a deny
    rule of Copilot miss a path that the app gives in another spelling. So
    every path that the app makes from it has the same spelling."""
    config_root: Path
    """`WOCAI_CONFIG_ROOT`; default `<repo>/config-copilot`. Not `<repo>/config`:
    that is the folder of the main line of Wocai, whose `app.json` holds keys
    that this app refuses."""
    watch_force_polling: bool
    watch_poll_ms: int
    static_root: Path | None
    """The built frontend that the one FastAPI process serves (SPEC §9).
    `WOCAI_STATIC_ROOT`; default `<repo>/frontend/dist` when that folder
    exists. None (an empty variable, or no build): Vite serves the UI."""
    allowed_hosts: tuple[str, ...]
    """The Host names the app answers to (security I-1). A request whose
    Host is not listed is refused, so a DNS-rebound name cannot become a
    same-origin client of the API. Loopback by default; `WOCAI_ALLOWED_HOSTS`
    (a comma list) adds the name of this machine when the port is opened
    to others."""
    exports_root: Path
    """The export area (Pass 5, L2), `WOCAI_EXPORTS_ROOT`; default
    `<repo>/.tmp/exports` (git-ignored)."""
    venv_scripts: Path
    """The Scripts folder of the venv whose Python runs the scripts (design
    §8.2), `WOCAI_VENV_SCRIPTS`; default `<repo>/.venv/Scripts`."""
    copilot_command: tuple[str, ...] | None
    """The command that starts Copilot CLI, from `WOCAI_COPILOT_COMMAND` (a
    JSON array of strings). None: the runner finds `copilot` itself."""
    port: int
    """The port of 127.0.0.1 that the app listens on, `WOCAI_PORT`; default
    8700. The `wocai` command of a stage calls the app there."""

    @property
    def base_url(self) -> str:
        """The address of the app for the `wocai` command, without `/api`."""
        return f"http://127.0.0.1:{self.port}"


# "[::1]" never matches in Starlette's TrustedHostMiddleware (it splits the
# Host header on ":"); it is reached only through `origin_allowed`'s
# `strip("[]")`, so an IPv6 loopback Origin passes the Origin rule.
DEFAULT_ALLOWED_HOSTS = ("localhost", "127.0.0.1", "[::1]")


def load_settings() -> Settings:
    """The settings from the environment. Raises ValueError, with the name
    of the variable, for a value that the app cannot use."""
    return Settings(
        projects_root=_path("WOCAI_PROJECTS_ROOT", DEFAULT_PROJECTS_ROOT).resolve(),
        config_root=_path("WOCAI_CONFIG_ROOT", REPO / "config-copilot"),
        watch_force_polling=os.environ.get("WOCAI_WATCH_FORCE_POLLING", "") in ("1", "true", "yes"),
        watch_poll_ms=int(os.environ.get("WOCAI_WATCH_POLL_MS", "2000")),
        static_root=_static_root(),
        allowed_hosts=_hosts(os.environ.get("WOCAI_ALLOWED_HOSTS", "")),
        exports_root=_path("WOCAI_EXPORTS_ROOT", REPO / ".tmp" / "exports"),
        venv_scripts=_path("WOCAI_VENV_SCRIPTS", REPO / ".venv" / "Scripts"),
        copilot_command=_command(os.environ.get("WOCAI_COPILOT_COMMAND")),
        port=_port(os.environ.get("WOCAI_PORT", "")),
    )


def _path(name: str, default: Path) -> Path:
    value = os.environ.get(name, "")
    return Path(value) if value else default


def _static_root() -> Path | None:
    value = os.environ.get("WOCAI_STATIC_ROOT")
    if value is None:
        dist = REPO / "frontend" / "dist"
        return dist if dist.is_dir() else None
    return Path(value) if value else None


def _command(value: str | None) -> tuple[str, ...] | None:
    if value is None:
        return None
    try:
        parsed = json.loads(value)
    except ValueError:
        parsed = None
    if not isinstance(parsed, list) or not parsed or not all(isinstance(part, str) for part in parsed):
        raise ValueError(
            'WOCAI_COPILOT_COMMAND must be a JSON array of strings, such as ["copilot"]. '
            "Correct it or remove it, then start Wocai again."
        )
    return tuple(parsed)


def _port(value: str) -> int:
    if not value:
        return 8700
    if not value.isdigit() or not 0 < int(value) < 65536:
        raise ValueError(
            "WOCAI_PORT must be a port number from 1 to 65535. Correct it or remove it, "
            "then start Wocai again."
        )
    return int(value)


def _hosts(value: str) -> tuple[str, ...]:
    """Loopback plus the names the environment adds — each one stripped and
    lower-cased, empty entries dropped. Loopback is never removed: the
    guard trusts it in every case, and a list without it would lock the
    healthcheck out."""
    extra = (name.strip().lower() for name in value.split(",") if name.strip())
    return DEFAULT_ALLOWED_HOSTS + tuple(name for name in extra if name not in DEFAULT_ALLOWED_HOSTS)
