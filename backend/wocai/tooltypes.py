"""The three types of one tool call: what a tool offers (`ToolSpec`), what is
asked of it (`ToolCall`) and what it gives back (`ToolResult`)
(copilot-local design §7).

Both toolsets (the stage's and the Assistant's) use them, and so does the
`wocai` command's route. They are in one module so that the route needs
neither toolset.
"""

from __future__ import annotations

from pydantic import BaseModel


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict  # JSON Schema for the tool's arguments


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: str
    """Raw JSON text, as the caller sent it (the route of the `wocai`
    command).

    Not a parsed dict, deliberately. Arguments that are not JSON are the
    same kind of mistake as a bad path — recoverable: the toolset hands them
    back as a tool error, and the caller can try again.
    """


class ToolResult(BaseModel):
    content: str
    """What the `wocai` command prints. Errors are phrased as instructions,
    not verdicts."""
    is_error: bool = False
