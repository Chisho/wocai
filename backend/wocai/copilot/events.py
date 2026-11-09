"""The map from Copilot's JSON lines to Wocai's events (copilot-local design
§8.1, "The event format is in one place").

THIS IS THE ONLY MODULE THAT KNOWS THE FORMAT OF `copilot -p ...
--output-format json`. The documentation does not define it. The map below
is written from public examples and is an assumption. The probe script
(`probe-copilot.ps1`) records the real format on a work machine, and
`.docs/copilot-connection.md` tells how to change this module from the
probe report. Nothing else in Wocai reads a raw Copilot line.

Each line is one JSON object, `{"type": <name>, "data": {...}}`. The known
types:

- `assistant.message`: `data.content` is the text -> kind "message".
- `tool.execution_start`: `data.toolName`, `data.arguments` -> kind "tool"
  (text: the tool name, detail: the arguments as JSON).
- `tool.execution_complete`: `data.result.content` is the output, and
  `data.toolName` names the tool -> kind "output" (text: the output,
  detail: the tool name).

For the sandbox stops (SPEC §5, stops 4 and 5), a tool event also gives
`call_id` (`data.toolCallId`) and `shell` (a shell tool: its name is in
`SHELL_TOOLS`, a start has `data.shellToolInfo`, or a complete has
`data.shellExecution`), and a complete gives `sandbox_applied`
(`data.toolTelemetry.properties.sandboxApplied` is the text "true"). This
was measured with Copilot CLI 1.0.103 and 1.0.107 (sandbox design F20):
the shell tool was `powershell`, and a file tool's complete has no
`sandboxApplied`.
- `result`: `data.content` is the final message -> kind "final".
- `error` and `session.error`: `data.message` -> kind "error".

A line that is not JSON, JSON that is not an object, and an object of an
unknown type each give kind "raw" with the line as text. An unknown event
is never an error.

The end of the module turns an event into Wocai's own log line (run.log of
a stage, assistant.log of a turn); that format is Wocai's, not Copilot's.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel


class CopilotEvent(BaseModel):
    """One thing that Copilot did, in Wocai's words."""

    kind: Literal["message", "tool", "output", "final", "error", "raw"]
    text: str
    detail: str | None = None
    call_id: str | None = None
    """The tool call that a "tool" or an "output" event belongs to."""
    shell: bool = False
    """True for a "tool" or an "output" event of a shell tool."""
    sandbox_applied: bool = False
    """For an "output" event: Copilot says that the command ran in its
    sandbox."""


SHELL_TOOLS = frozenset({"powershell", "shell", "bash", "pwsh", "cmd"})
"""The names of Copilot's shell tools (`powershell` was measured)."""


def _call_id(data: Any) -> str | None:
    value = _field(data, "toolCallId")
    return value if isinstance(value, str) and value else None


def _is_shell(data: Any, marker: str) -> bool:
    name = _field(data, "toolName")
    return (isinstance(name, str) and name.casefold() in SHELL_TOOLS) or isinstance(_field(data, marker), dict)


def _text(value: Any) -> str:
    """A field as text: a string stays, nothing is empty, the rest is JSON."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _field(data: Any, *path: str) -> Any:
    """`data[path[0]][path[1]]...`, or None when a step is not there."""
    for name in path:
        if not isinstance(data, dict):
            return None
        data = data.get(name)
    return data


def parse_line(line: str) -> CopilotEvent:
    """The event for one line of Copilot's standard output."""
    try:
        obj = json.loads(line)
    except ValueError:
        return CopilotEvent(kind="raw", text=line)
    if not isinstance(obj, dict):
        return CopilotEvent(kind="raw", text=line)
    data = obj.get("data")
    match obj.get("type"):
        case "assistant.message":
            return CopilotEvent(kind="message", text=_text(_field(data, "content")))
        case "tool.execution_start":
            arguments = _field(data, "arguments")
            return CopilotEvent(
                kind="tool",
                text=_text(_field(data, "toolName")),
                detail=None if arguments is None else _text(arguments),
                call_id=_call_id(data),
                shell=_is_shell(data, "shellToolInfo"),
            )
        case "tool.execution_complete":
            tool = _field(data, "toolName")
            return CopilotEvent(
                kind="output",
                text=_text(_field(data, "result", "content")),
                detail=None if tool is None else _text(tool),
                call_id=_call_id(data),
                shell=_is_shell(data, "shellExecution"),
                sandbox_applied=_field(data, "toolTelemetry", "properties", "sandboxApplied") == "true",
            )
        case "result":
            return CopilotEvent(kind="final", text=_text(_field(data, "content")))
        case "error" | "session.error":
            return CopilotEvent(kind="error", text=_text(_field(data, "message")))
    return CopilotEvent(kind="raw", text=line)


# -- Wocai's log lines of an event --------------------------------------------

LOG_TEXT_CAP = 4_000
"""The characters of one event's text that its log line keeps."""

_LOG_KINDS = {
    "message": "message",
    "final": "message",
    "tool": "tool",
    "output": "output",
    "raw": "raw",
    "error": "error",
}


def _cut(text: str) -> str:
    if len(text) <= LOG_TEXT_CAP:
        return text
    return f"{text[:LOG_TEXT_CAP]} … ({len(text) - LOG_TEXT_CAP} more characters)"


def event_log(prefix: str, event: CopilotEvent) -> tuple[str, str]:
    """The kind and the detail of the log line of one Copilot event:
    `<prefix> <text>`. The prefix names who ran Copilot: the stage folder in
    run.log, the turn id in assistant.log. A tool call adds its arguments, a
    tool's output names the tool. The caller writes it as one line."""
    text = _cut(event.text)
    if event.kind == "tool" and event.detail:
        detail = f"{prefix} {text} {_cut(event.detail)}"
    elif event.kind == "output" and event.detail:
        detail = f"{prefix} {event.detail}: {text}"
    else:
        detail = f"{prefix} {text}"
    return _LOG_KINDS[event.kind], detail


def limit_text(seconds: int) -> str:
    """A time limit in words: minutes when it is whole minutes, else seconds."""
    return f"{seconds // 60} min" if seconds % 60 == 0 else f"{seconds} s"
