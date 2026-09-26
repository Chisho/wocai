"""The app ↔ worker contract (Phase 8B). Pydantic only: the app imports this
module and nothing else from the worker, and the worker imports nothing that
can read /data/config."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

TRUNCATION_NOTE_START = "\n[wocai: output truncated — "
"""How the note starts that the worker adds after a stream its output cap
cut. The app splits the notes off before it redacts the stream: a key the
cap cut sits at the end of the stream's own text (Phase 8B final review)."""
ORPHAN_NOTE = "\n[wocai: a process this script started was still running and was killed]\n"
"""The note the worker adds to stderr when it killed a script's helpers."""


class ScriptLimits(BaseModel):
    """SPEC §11's script rails, resolved at every stage's start (BUG-006)."""

    timeout_s: float
    memory_cap_mb: int
    output_cap_bytes: int


class RunRequest(BaseModel):
    """One script to run. Paths are absolute, as the app resolved them; the
    worker checks them again against its own projects root."""

    model_config = ConfigDict(extra="forbid")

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
