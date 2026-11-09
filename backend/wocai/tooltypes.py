"""The three types of one tool call: what a tool offers (`ToolSpec`), what is
asked of it (`ToolCall`) and what it gives back (`ToolResult`)
(copilot-local design §7).

Both toolsets (the stage's and the Assistant's) use them, and so does the
exchange of the `wocai` command (`wocai.copilot.exchange`). They are in one
module so that the exchange needs neither toolset.
"""

from __future__ import annotations

from pydantic import BaseModel


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict  # JSON Schema for the tool's arguments


class ToolCall(BaseModel):
    name: str
    arguments: dict
    """The arguments as a JSON object: the exchange of the `wocai` command
    parsed and checked the request already, so a toolset gets a dict."""


class ToolResult(BaseModel):
    content: str
    """What the `wocai` command prints. Errors are phrased as instructions,
    not verdicts."""
    is_error: bool = False
