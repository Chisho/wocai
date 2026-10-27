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
- `result`: `data.content` is the final message -> kind "final".
- `error` and `session.error`: `data.message` -> kind "error".

A line that is not JSON, JSON that is not an object, and an object of an
unknown type each give kind "raw" with the line as text. An unknown event
is never an error.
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
            )
        case "tool.execution_complete":
            tool = _field(data, "toolName")
            return CopilotEvent(
                kind="output",
                text=_text(_field(data, "result", "content")),
                detail=None if tool is None else _text(tool),
            )
        case "result":
            return CopilotEvent(kind="final", text=_text(_field(data, "content")))
        case "error" | "session.error":
            return CopilotEvent(kind="error", text=_text(_field(data, "message")))
    return CopilotEvent(kind="raw", text=line)
