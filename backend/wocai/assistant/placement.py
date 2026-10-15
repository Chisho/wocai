"""Where a node the Assistant adds without a position goes.

The model never computes pixels: add_node takes an optional position and
this fills it in. A script of an agent lands at `layout.child_position`,
clear of the agent node and the stage and Output rows inside it (BUG-011:
a node created underneath another cannot be selected), plus a stack offset
so two scripts of one agent do not land on each other. An Input goes in a
column left of the other nodes, one step under the Input above it.
"""

from __future__ import annotations

from wocai.store.canvas import Position
from wocai.store.layout import child_position
from wocai.store.store import ProjectView

AGENT_GAP = 360
"""Right of the rightmost top-level node, clear of it."""

INPUT_GAP = 360
"""Left of the leftmost node that is not an Input, clear of it."""

INPUT_STEP = 110
"""The vertical step between two Inputs of the column."""


def next_position(view: ProjectView, kind: str, agent: str | None = None) -> Position:
    if kind == "agent":
        placed = [n for n in view.canvas.nodes if n.position is not None and n.parent is None]
        if not placed:
            return Position(x=0, y=0)
        rightmost = max(placed, key=lambda n: n.position.x)  # type: ignore[union-attr]
        return Position(x=rightmost.position.x + AGENT_GAP, y=rightmost.position.y)  # type: ignore[union-attr]

    if kind == "input":
        placed = [n for n in view.canvas.nodes if n.position is not None and n.parent is None]
        inputs = [n for n in placed if n.type == "input"]
        if inputs:
            lowest = max(inputs, key=lambda n: n.position.y)  # type: ignore[union-attr]
            column = min(n.position.x for n in inputs)  # type: ignore[union-attr]
            return Position(x=column, y=lowest.position.y + INPUT_STEP)  # type: ignore[union-attr]
        if not placed:
            return Position(x=0, y=0)
        leftmost = min(placed, key=lambda n: n.position.x)  # type: ignore[union-attr]
        return Position(x=leftmost.position.x - INPUT_GAP, y=leftmost.position.y)  # type: ignore[union-attr]

    anchor = next(
        (n for n in view.canvas.nodes if n.type == "agent" and n.path == f"agents/{agent}"),
        None,
    )
    if anchor is None or anchor.position is None:
        return Position(x=0, y=0)
    prefix = f"agents/{agent}/"
    siblings = sum(
        1
        for n in view.canvas.nodes
        if n.type == "script" and n.path.startswith(prefix) and n.position is not None
    )
    return child_position(anchor.position, siblings)
