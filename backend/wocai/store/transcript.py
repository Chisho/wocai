"""The Assistant's conversation on disk (CR-003 delta 1).

Shapes only — no I/O. The `commands` package writes these files and
`store.py` reads them, the same split `runstate.py` has with run.json.

Three files under `projects/<p>/assistant/`, a store-owned folder:

  transcript.md     the human copy: one `## Turn <n>` section per finished turn
  transcript.jsonl  the machine copy: one TurnRecord per line, what the
                    human copy cannot be parsed back into
  assistant.log     the loop trail, in run.log's format

The same precedent as run-report.md / run.json (SPEC §3, CR-002 delta A).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from wocai.models.types import Usage
from wocai.store.author import Author
from wocai.runtime.compaction import CompactionRecord, compaction_failure_words

ASSISTANT_DIR = "assistant"
TRANSCRIPT_MD = "transcript.md"
TRANSCRIPT_JSONL = "transcript.jsonl"
ASSISTANT_LOG = "assistant.log"

STEP_TEXT_CAP = 200
"""Characters of reply or tool text kept per step in a live TurnView.

A turn view is broadcast whole on every loop event; forty iterations of
uncapped tool results would put megabytes on the wire per turn. The full
text is in assistant.log and, for replies, in the transcript."""

TurnStatus = Literal["running", "finished", "failed", "cancelled", "interrupted"]


class Change(BaseModel):
    """One mutation a turn made, as the changelog and Phase 4 see it."""

    command: str
    summary: str
    paths: list[str] = Field(default_factory=list)
    node_id: str | None = None


class Step(BaseModel):
    """One loop event as the panel renders it. Live only, never persisted."""

    kind: Literal["reply", "tool_call", "tool_result", "end", "compact"]
    iteration: int
    text: str
    tool: str | None = None
    is_error: bool = False


class TurnRecord(BaseModel):
    turn_id: str
    project: str
    status: TurnStatus = "running"
    created_at: str
    finished_at: str | None = None
    requested_by: Author
    """The person who typed the message — the inert auth seam. The turn's
    own writes are authored `Author(kind="assistant", id=turn_id)`."""
    model: str | None = None
    """The label of the model entry the turn ran on, set when the turn
    starts (Phase 9). The model picker and the turn footer show it."""
    user_text: str
    attachments: list[str] = Field(default_factory=list)
    """Project-relative paths named alongside `user_text` (D11, SPEC §6 "It
    takes attachments"): validated inside the project and existing when the
    turn started, named to the model in the turn's context and kept here so
    a later turn's prior context can name them too. A record from before
    this field existed loads with the default `[]`."""
    reply_text: str | None = None
    messages: list[str] = Field(default_factory=list)
    """Every reply the turn has given so far, in order, full length (never
    the 200-character `STEP_TEXT_CAP` a live `Step` carries). Persisted as
    each reply happens — not only when the turn ends — so a turn that fails,
    is cancelled, or is interrupted by a restart still keeps whatever it
    managed to say (D10). A record from before this field existed loads with
    the default `[]`, same as any other pydantic default."""
    changes: list[Change] = Field(default_factory=list)
    changelog: str = ""
    usage: Usage = Field(default_factory=Usage)
    usage_known: bool = True
    cache_reported: bool = False
    """True once any call of the turn reported cached tokens (Phase 8D)."""
    context_tokens: int | None = None
    """The prompt tokens of the last main model call of the turn that
    reported usage (Phase 9, R6): the size of the last request. The context
    meter shows it as a share of the model's `context_window`. A summary
    call (Pass 7) never sets it. None while no main call of the turn has
    reported usage."""
    compactions: list[CompactionRecord] = Field(default_factory=list)
    """Every compaction of the turn, in order (Pass 7). Numbers and codes
    only; the summary text is in assistant.log."""
    iterations: int = 0
    reason: str | None = None


class TurnView(TurnRecord):
    """A turn as the panel sees it: the record plus the live steps."""

    steps: list[Step] = Field(default_factory=list)


def parse_turn_line(line: bytes) -> TurnRecord | None:
    """One transcript.jsonl line, or None for a blank or broken one — a line
    that does not parse, or is not UTF-8, is skipped, not repaired: the file
    is the record, and one bad line must not hide the others. Callers split
    the file's bytes on LF alone, the one separator the writer appends:
    `str.splitlines` would also break a record at a U+2028 or a U+0085 that
    its JSON text holds unescaped."""
    text = _decoded(line)
    if not text.strip():
        return None
    try:
        return TurnRecord.model_validate_json(text)
    except ValidationError:
        return None


def _decoded(line: bytes) -> str:
    """A line's text, or "" for one that is not UTF-8 — it does not parse,
    like any other broken line."""
    try:
        return line.decode("utf-8")
    except UnicodeDecodeError:
        return ""


def assistant_dir() -> str:
    return ASSISTANT_DIR


def turn_section(record: TurnRecord, number: int) -> str:
    """One `## Turn <n>` section of transcript.md, in the run report's register.

    Rendered from `record.messages` when there is anything in it, so the
    human copy keeps every reply a turn gave — including one that never
    reached `finished` — rather than the single `reply_text` a plain finish
    leaves behind. `reply_text` is still the fallback for an older record
    that has no `messages` recorded. When the turn had compactions (Pass 7),
    one line after the iterations line names them
    (`compaction_summary_line`)."""
    replies = [text.strip() for text in record.messages if text.strip()]
    if replies:
        reply = "\n\n".join(replies)
        if record.status != "finished":
            reply += f"\n\n(turn {record.status}: {record.reason or 'no reason recorded'})"
    elif record.reply_text is not None:
        reply = record.reply_text.strip()
    else:
        reply = f"(no reply — {record.status}: {record.reason or 'no reason recorded'})"
    spend = (
        record.usage.figures(record.cache_reported)
        if record.usage_known
        else "spend unknown (this provider does not report token usage)"
    )
    compacted = compaction_summary_line(record.compactions)
    compactions = f"\n{compacted}\n" if compacted is not None else ""
    changes = record.changelog.strip() or "none"
    attachments = (
        f" (attached: {', '.join(record.attachments)})" if record.attachments else ""
    )
    return (
        f"## Turn {number} — {record.created_at}\n\n"
        f"**You:** {record.user_text.strip()}{attachments}\n\n"
        f"**Assistant:** {reply}\n\n"
        f"**Changes:** {changes}\n\n"
        f"{record.iterations} iterations; {spend}\n"
        f"{compactions}"
    )


def _times(count: int) -> str:
    return f"{count} time" if count == 1 else f"{count} times"


def compaction_summary_line(records: list[CompactionRecord]) -> str | None:
    """The transcript.md line of a turn's compactions (Pass 7), or None when
    the turn had none. The done ones give their count and the messages that
    they replaced. The failed ones give their count and each failure in
    words, in order."""
    done = [r for r in records if r.outcome == "done"]
    failed = [r for r in records if r.outcome == "failed"]
    words = "; ".join(compaction_failure_words(r.failure or "") for r in failed)
    if done:
        line = (
            f"Context compacted: {_times(len(done))} "
            f"({sum(r.messages for r in done)} messages)"
        )
        if failed:
            line += f"; failed {_times(len(failed))}: {words}"
        return line + "."
    if failed:
        return f"Context compaction failed {_times(len(failed))}: {words}."
    return None
