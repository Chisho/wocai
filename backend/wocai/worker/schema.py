"""The app ↔ worker contract (Phase 8B). Pydantic only: the app imports this
module and nothing else from the worker, and the worker imports nothing that
can read /data/config."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

TRUNCATION_NOTE_START = "\n[wocai: output truncated — "
"""How the note starts that the worker adds after a stream its output cap
cut. The app splits the notes off before it redacts the stream: a key the
cap cut sits at the end of the stream's own text (Phase 8B final review)."""
ORPHAN_NOTE = "\n[wocai: a process this script started was still running and was killed]\n"
"""The note the worker adds to stderr when it killed a script's helpers."""
SYNC_TIMEOUT_S = 900.0
"""The longest time one environment sync can take (Phase 8C)."""
PINS_HEADER = "# wocai: requirements.in sha256="
"""The first line of every requirements.txt the worker compiles. The hash
after it tells which requirements.in the pins came from."""
SyncMode = Literal["sync", "update", "install"]
SYNC_LINE_FRAME_CAP = 16_384
"""The longest `{"line": ...}` frame of a sync's NDJSON answer, in
characters as sent. The worker cuts a longer uv log line to fit."""
REQUIREMENTS_CAP_BYTES = 262_144
"""The largest requirements.in or requirements.txt the worker reads."""


class ScriptLimits(BaseModel):
    """SPEC §11's script rails, resolved at every stage's start (BUG-006)."""

    timeout_s: float
    memory_cap_mb: int
    output_cap_bytes: int


class RunRequest(BaseModel):
    """One script to run. Paths are absolute, as the app resolved them; the
    worker checks them again against its own projects root."""

    model_config = ConfigDict(extra="forbid")

    project_root: str
    """The project the script belongs to. The worker takes the interpreter
    from that project's environment and refuses a script or cwd outside it."""
    script: str
    cwd: str
    args: list[str]
    limits: ScriptLimits


class ScriptResult(BaseModel):
    """What the loop is told. Every field is an observation, never a setting.
    Strict (`extra="forbid"`): the app parses an answer that crossed a
    process boundary."""

    model_config = ConfigDict(extra="forbid")

    exit_code: int | None
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool
    killed: bool
    stdout_truncated: bool
    stderr_truncated: bool
    memory_capped: bool


class EnvRequest(BaseModel):
    """One project's environment (Phase 8C). The path is absolute."""

    model_config = ConfigDict(extra="forbid")

    project_root: str


class SyncRequest(EnvRequest):
    """Build or refresh one project's environment. `sync` compiles the pins
    only when they are not current; `update` compiles them again to the
    newest allowed versions; `install` uses the pins on disk as they are."""

    mode: SyncMode


class EnvSynced(BaseModel):
    """The marker in a built venv, and the answer of /env/state: the hash of
    the requirements.txt that was installed, and the Python version."""

    requirements_sha256: str
    python: str


class EnvStateAnswer(BaseModel):
    """None when the project has no built environment."""

    synced: EnvSynced | None


class EnvSyncResult(BaseModel):
    """The last NDJSON object of /env/sync, under "result". Strict: the app
    parses an answer that crossed a process boundary."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "failed"]
    pins: str | None
    """The whole requirements.txt, header included, exactly as the app must
    write it: `txt_sha256` is its hash, and the marker holds the same hash."""
    in_sha256: str | None
    txt_sha256: str | None
    """The sha256 of `pins` as UTF-8 bytes."""
    error: str | None
