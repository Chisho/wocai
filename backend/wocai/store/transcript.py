"""The Assistant's conversation on disk (CR-003 delta 1).

Shapes only — no I/O. The `commands` package writes these files and
`store.py` reads them, the same split `runstate.py` has with run.json.

The files under `projects/<p>/assistant/`, a store-owned folder:

  transcript.md     the human copy: one `## Turn <n>` section per finished turn
  transcript.jsonl  the machine copy: one TurnRecord per line, what the
                    human copy cannot be parsed back into
  assistant.log     the trail of Copilot's events, in run.log's format
  turns/<id>.md     the prompt file of each turn: what Copilot was told
                    (copilot-local design §8.3); `turns/<id>-session.md` is
                    Copilot's own record of the turn (`--share`)

The same precedent as run-report.md / run.json (SPEC §3, CR-002 delta A).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from wocai.store.author import Author

ASSISTANT_DIR = "assistant"
TRANSCRIPT_MD = "transcript.md"
TRANSCRIPT_JSONL = "transcript.jsonl"
ASSISTANT_LOG = "assistant.log"
TURNS_DIR = "turns"

STEP_TEXT_CAP = 200
"""Characters of reply or tool text kept per step in a live TurnView.

A turn view is broadcast whole on every Copilot event; a turn of a hundred
uncapped tool outputs would put megabytes on the wire. The full text is in
assistant.log and, for replies, in the transcript."""

_STAMP = "%Y-%m-%dT%H:%M:%SZ"
"""The form of `created_at` and `finished_at`."""

TurnStatus = Literal["running", "finished", "failed", "cancelled", "interrupted"]


class Change(BaseModel):
    """One mutation a turn made, as the changelog and Phase 4 see it."""

    command: str
    summary: str
    paths: list[str] = Field(default_factory=list)
    node_id: str | None = None


class Step(BaseModel):
    """One Copilot event as the panel renders it. Live only, never persisted."""

    kind: Literal["reply", "tool_call", "tool_result", "error"]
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
    """The Copilot model of the turn (`Defaults.assistant_model`), set when
    the turn starts; None: Copilot's own default."""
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
    the 200-character `STEP_TEXT_CAP` a live `Step` carries). During the
    turn they are in the live view only (and each one in assistant.log at
    once). A turn writes two transcript lines, one at its start and one at
    its end, and only the end line holds the messages: a turn that fails or
    is cancelled keeps whatever it managed to say, and a turn interrupted by
    a restart has its messages in assistant.log only. A record with no such
    field loads with the default `[]`, same as any other pydantic default."""
    changes: list[Change] = Field(default_factory=list)
    changelog: str = ""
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


def turn_section(record: TurnRecord, number: int) -> str:
    """One `## Turn <n>` section of transcript.md, in the run report's register.

    Rendered from `record.messages` when there is anything in it, so the
    human copy keeps every reply a turn gave — including one that never
    reached `finished` — rather than the single `reply_text` a plain finish
    leaves behind. `reply_text` is the fallback for a turn that gave no
    message. The last line gives how long the turn took."""
    replies = [text.strip() for text in record.messages if text.strip()]
    if replies:
        reply = "\n\n".join(replies)
        if record.status != "finished":
            reply += f"\n\n(turn {record.status}: {record.reason or 'no reason recorded'})"
    elif record.reply_text is not None:
        reply = record.reply_text.strip()
    else:
        reply = f"(no reply — {record.status}: {record.reason or 'no reason recorded'})"
    changes = record.changelog.strip() or "none"
    attachments = (
        f" (attached: {', '.join(record.attachments)})" if record.attachments else ""
    )
    return (
        f"## Turn {number} — {record.created_at}\n\n"
        f"**You:** {record.user_text.strip()}{attachments}\n\n"
        f"**Assistant:** {reply}\n\n"
        f"**Changes:** {changes}\n\n"
        f"{_took(record)}\n"
    )


def _took(record: TurnRecord) -> str:
    """How long the turn took, in words, from its two timestamps."""
    if record.finished_at is None:
        return "The turn did not end."
    try:
        start = datetime.strptime(record.created_at, _STAMP)
        end = datetime.strptime(record.finished_at, _STAMP)
    except ValueError:
        return f"The turn ended at {record.finished_at}."
    seconds = max(0, int((end - start).total_seconds()))
    minutes, rest = divmod(seconds, 60)
    return f"Took {minutes} min {rest} s." if minutes else f"Took {rest} s."
