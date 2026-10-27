"""The masking view (Phase 8D): the request sent to the model, built from the
unchanged message list.

The loop keeps its full `messages` list. Before each model call it gives the
list to `build_request_view`, which returns the list to send: the same
messages, with some old tool results replaced by a short stub. When the
estimated request size goes above the trigger, every eligible old result is
cleared in one step, and a cleared result stays cleared, with the same text,
for the rest of the attempt or turn. Clearing in batches, and never changing
a stored stub, keeps the provider's prompt cache valid between clearings.

This module is pure: no I/O, no clock, no randomness, no global state. The
same inputs give the same outputs. It does not read the config store; the
caller converts its settings to `MaskingSettings`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, Field

from wocai.models.types import Message
from wocai.tooltypes import ToolSpec

StubKind = Literal["refetch", "rerun_agent", "saved_output"]
"""What the stub tells the model to do to get the content again."""

FLAT_TRIGGER_TOKENS = 100_000
"""The trigger when the model entry sets no `context_window` (R6). No ratio
applies to it."""


class MaskingSettings(BaseModel):
    """The masking rails. The same four fields as the config store's
    `Masking`; the caller builds this with `MaskingSettings(**m.model_dump())`."""

    enabled: bool
    trigger_ratio: float
    keep_recent: int
    min_clear_tokens: int


class MaskState(BaseModel):
    """The clearings of one stage attempt or one Assistant turn.

    `cleared` maps a message index to its stub text. It only grows, and the
    text of an entry never changes after it is stored."""

    cleared: dict[int, str] = Field(default_factory=dict)


class Clearing(BaseModel):
    """One clearing step: how many results it cleared, and the estimate of
    the tokens it removed (chars ÷ 4 of the originals minus the stubs)."""

    count: int
    estimated_tokens: int


def trigger_tokens(settings: MaskingSettings, context_window: int | None) -> int:
    """The request size, in tokens, above which masking clears (R6):
    `trigger_ratio × context_window`, rounded to the nearest token, when the
    model entry sets a window; else the flat `FLAT_TRIGGER_TOKENS`."""
    if context_window is None:
        return FLAT_TRIGGER_TOKENS
    return round(settings.trigger_ratio * context_window)


def describe(count: int, estimated_tokens: int) -> str:
    """The words for one clearing, as run.log, assistant.log and the run
    report give them: "cleared 1 tool result, about T tokens", or "results"
    for any other count."""
    noun = "tool result" if count == 1 else "tool results"
    return f"cleared {count} {noun}, about {estimated_tokens} tokens"


def message_chars(messages: list[Message], send_reasoning: bool) -> int:
    """The characters of messages, for the chars ÷ 4 estimate.

    For each message: the length of its content, plus the length of the name
    and of the argument text of each of its tool calls, plus the length of
    its reasoning when the request sends it (CR-014). Roles, ids and the
    wire format are not counted. This is the only count of characters in
    this module."""
    total = 0
    for message in messages:
        total += len(message.content or "")
        if send_reasoning:
            total += len(message.reasoning or "")
        for call in message.tool_calls:
            total += len(call.name) + len(call.arguments)
    return total


def _sent(view: list[Message], head: int, cut: int | None) -> list[Message]:
    """The messages a request sends when a compaction cut is set: the head,
    then the messages from the cut. The summary message is not in `view`; the
    caller counts it with `summary_chars`. Without a cut: the whole view."""
    if cut is None:
        return view
    return view[:head] + view[cut:]


def estimate(
    view: list[Message],
    tools: list[ToolSpec],
    *,
    last_prompt_tokens: int,
    sent_upto: int,
    send_reasoning: bool = False,
    head: int = 0,
    cut: int | None = None,
    summary_chars: int = 0,
) -> int:
    """The estimated size, in tokens, of the request that sends `view` (R5).

    `sent_upto` is the number of stored messages in the previous request (0
    on the first call). `last_prompt_tokens` is the `prompt_tokens` the
    provider reported for that call (0 when it reported none).

    With a reported count: that count plus chars ÷ 4 of the messages added
    since. Without one: chars ÷ 4 of the whole view and of the JSON of the
    tool specs. With a compaction `cut` and no reported count, the request
    is the head, the summary (`summary_chars` characters) and the messages
    from the cut (Pass 7, §4.3); the reported count already covers the
    composed request and is not changed by a cut.

    `send_reasoning`: the request carries each reply's reasoning, so its
    characters count (CR-014). Masking never clears or edits a reply's
    reasoning: only old tool results, so the cached prefix stays stable."""
    if last_prompt_tokens > 0:
        return last_prompt_tokens + message_chars(view[sent_upto:], send_reasoning) // 4
    tools_chars = len(json.dumps([tool.model_dump() for tool in tools]))
    chars = message_chars(_sent(view, head, cut), send_reasoning)
    if cut is not None:
        chars += summary_chars
    return (chars + tools_chars) // 4


SAVED_PATH_FIELDS = ("stdout_path", "stderr_path")
"""The fields of a saved-output result that name a saved file, in the order
the stub gives them (D23)."""


def saved_paths(content: str | None) -> list[str]:
    """The saved file paths in a saved-output result (D23): the values of
    `SAVED_PATH_FIELDS`, in that order, that are non-empty strings. An empty
    list when the content is not a JSON object or holds none of them."""
    try:
        data = json.loads(content or "")
    except ValueError:
        return []
    if not isinstance(data, dict):
        return []
    return [
        value
        for value in (data.get(field) for field in SAVED_PATH_FIELDS)
        if isinstance(value, str) and value
    ]


def stub(kind: StubKind, tool: str, length: int, paths: list[str] | None = None) -> str:
    """The text that replaces a cleared tool result. `length` is the length
    of the content the stub replaces: the redacted text the loop stored (R8).
    `paths` are the saved files of a "saved_output" result (`saved_paths`);
    the other kinds do not use them."""
    head = f"[Old tool result cleared: {length} chars."
    if kind == "refetch":
        return f"{head} Call {tool} again with the same arguments if you need it.]"
    if kind == "rerun_agent":
        return (
            f"{head} Running the script again repeats what it does. "
            "To keep output, have the script write it to a file.]"
        )
    return f"{head} The full output is in {', '.join(paths or [])}; read it with read_file.]"


def call_name(messages: list[Message], index: int) -> str | None:
    """The name of the tool whose result is `messages[index]`.

    Walks back over the tool results before it to the assistant message
    that starts the batch. The name is that message's call with the same id.
    None when there is no such message or no such call."""
    call_id = messages[index].tool_call_id
    position = index - 1
    while position >= 0 and messages[position].role == "tool":
        position -= 1
    if position < 0 or messages[position].role != "assistant":
        return None
    for call in messages[position].tool_calls:
        if call.id == call_id:
            return call.name
    return None


def _apply(messages: list[Message], cleared: Mapping[int, str]) -> list[Message]:
    """`messages` with each cleared index replaced by a copy that holds its
    stub. Only the content changes; the role, the id and the position stay."""
    return [
        message.model_copy(update={"content": cleared[index]}) if index in cleared else message
        for index, message in enumerate(messages)
    ]


def build_request_view(
    messages: list[Message],
    state: MaskState,
    settings: MaskingSettings,
    *,
    head: int,
    tools: list[ToolSpec],
    last_prompt_tokens: int,
    sent_upto: int,
    trigger: int,
    clearable: Mapping[str, StubKind],
    send_reasoning: bool = False,
    cut: int | None = None,
    summary_chars: int = 0,
) -> tuple[list[Message], MaskState, Clearing | None]:
    """The view to send, the new state, and the clearing made now (or None).

    `messages` and `state` are not changed. The caller keeps `settings` the
    same for the life of one `state`. `head` is the number of seeded
    messages (R7): they are never cleared. `clearable` maps a tool name to
    its stub kind (R4); a tool not in it is never cleared.

    A tool result is eligible when all of these are true: its index is at or
    after `head`; the model has received it at least once (its index is
    before `sent_upto`, D22); it is not cleared; its call is found and the
    call's tool is in `clearable`; it is not one of the last `keep_recent`
    tool results of the list; for a "saved_output" tool, its content names
    at least one saved file (D23); its content is longer than its stub. When the estimate of the
    current view is above `trigger` and the saving of all eligible results
    is at least `min_clear_tokens`, all of them are cleared in this step.
    `send_reasoning` only changes the estimate (it counts the reasoning of
    the replies); no reasoning is ever cleared.

    `cut` is the stored index where a compaction's tail starts (Pass 7). An
    index below `max(head, cut)` is never eligible: the summary replaces
    those messages in the request. Without a reported prompt count, the
    estimate is then of the composed request: the head, `summary_chars`
    characters of summary, and the messages from the cut. With `cut=None`
    there is no summary: every index from `head` can be eligible, and the
    estimate is of the stored messages only."""
    if not settings.enabled:
        return list(messages), state, None

    view = _apply(messages, state.cleared)
    size = estimate(
        view,
        tools,
        last_prompt_tokens=last_prompt_tokens,
        sent_upto=sent_upto,
        send_reasoning=send_reasoning,
        head=head,
        cut=cut,
        summary_chars=summary_chars,
    )
    if size <= trigger:
        return view, state, None

    tool_indices = [index for index, message in enumerate(messages) if message.role == "tool"]
    kept = set(tool_indices[-settings.keep_recent :]) if settings.keep_recent > 0 else set()
    new: dict[int, str] = {}
    saving = 0
    first = max(head, cut or 0)
    for index in tool_indices:
        if index < first or index >= sent_upto or index in state.cleared or index in kept:
            continue
        name = call_name(messages, index)
        if name is None or name not in clearable:
            continue
        content = messages[index].content
        kind = clearable[name]
        paths = saved_paths(content) if kind == "saved_output" else []
        if kind == "saved_output" and not paths:
            continue
        length = len(content or "")
        text = stub(kind, name, length, paths)
        if length <= len(text):
            continue
        new[index] = text
        saving += (length - len(text)) // 4

    if not new or saving < settings.min_clear_tokens:
        return view, state, None

    cleared = {**state.cleared, **new}
    return (
        _apply(messages, cleared),
        MaskState(cleared=cleared),
        Clearing(count=len(new), estimated_tokens=saving),
    )
