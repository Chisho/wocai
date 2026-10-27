"""The three types of one tool call: what a tool offers (`ToolSpec`), what is
asked of it (`ToolCall`) and what it gives back (`ToolResult`), with the
`ScriptStreams` that a script result carries (copilot-local design §7).

Both toolsets (the stage's and the Assistant's) use them, and so does the
`wocai` command's route. They are in one module so that the route needs
neither the model adapters nor the tool loop.
"""

from __future__ import annotations

from typing import Callable, Literal

from pydantic import BaseModel, Field

from wocai.runtime.scripts import LEFT_OVER_NOTE, TRUNCATION_NOTE_START, ScriptResult


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict  # JSON Schema for the tool's arguments


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: str
    """Raw JSON text, exactly as the provider sent it.

    Not a parsed dict, deliberately. A model that emits `{not json` has made
    the same kind of mistake as calling a tool with a bad path — recoverable,
    and the loop must be able to hand it back as a tool error. Parsing here
    would raise inside the adapter and end the run as infrastructure failure.
    """


class ScriptStreams(BaseModel):
    """The two streams of one script that ran, whole, for run.log (Phase 9,
    R4). The model does not get these: it gets the excerpt in
    `ToolResult.content`. Each stream ends with the notes of the executor, as
    `redact_stream` keeps them."""

    stdout: str
    stderr: str
    stdout_truncated: bool
    """True when the output cap cut stdout."""
    stderr_truncated: bool
    """True when the output cap cut stderr."""

    @classmethod
    def from_result(cls, result: ScriptResult) -> ScriptStreams:
        return cls(
            stdout=result.stdout,
            stderr=result.stderr,
            stdout_truncated=result.stdout_truncated,
            stderr_truncated=result.stderr_truncated,
        )

    def redacted(self, redact: Callable[[str], str]) -> ScriptStreams:
        """Each stream redacted whole, before any cut (`redact_stream`).
        Redacting a redacted stream again changes nothing."""
        return self.model_copy(
            update={
                "stdout": redact_stream(self.stdout, self.stdout_truncated, redact),
                "stderr": redact_stream(self.stderr, self.stderr_truncated, redact),
            }
        )


class ToolResult(BaseModel):
    content: str
    """What the model sees. Errors are phrased as instructions, not verdicts."""
    is_error: bool = False
    terminal: Literal["finish", "fail"] | None = None
    outputs: list[str] = Field(default_factory=list)
    report: str | None = None
    streams: ScriptStreams | None = None
    """For run.log only, never for the model (Phase 9, R4): the redacted
    streams of the script that this call ran. None for every other tool,
    and for a run_script call that ran no script (a refusal)."""


def redact_stream(text: str, truncated: bool, redact: Callable[[str], str]) -> str:
    """One stream of a script, whole and redacted. The executor's notes are
    split off first, so the stream's own text ends where the executor's
    output cap cut it — the place a cut key is — and the redactor sees that
    end. For a tool result and for a script run's stdout.txt and stderr.txt."""
    body, notes = text, ""
    if body.endswith(LEFT_OVER_NOTE):
        body, notes = body[: -len(LEFT_OVER_NOTE)], LEFT_OVER_NOTE
    if truncated:
        start = body.rfind(TRUNCATION_NOTE_START)
        if start != -1:
            body, notes = body[:start], body[start:] + notes
    return redact(body) + notes
