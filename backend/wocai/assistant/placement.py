"""Where a node the Assistant adds without a position goes.

The model never computes pixels: add_node takes an optional position and
this fills it in. A script of an agent lands at `layout.child_position`,
clear of the agent node and the stage and Output rows inside it (BUG-011:
a node created underneath another cannot be selected), plus a stack offset
so two scripts of one agent do not land on each other.
"""

from __future__ import annotations

from wocai.store.canvas import Position
from wocai.store.layout import child_position
from wocai.store.store import ProjectView

AGENT_GAP = 360
"""Right of the rightmost top-level node, clear of it."""


def next_position(view: ProjectView, kind: str, agent: str | None = None) -> Position:
    if kind == "agent":
        placed = [n for n in view.canvas.nodes if n.position is not None and n.parent is None]
        if not placed:
            return Position(x=0, y=0)
        rightmost = max(placed, key=lambda n: n.position.x)  # type: ignore[union-attr]
        return Position(x=rightmost.position.x + AGENT_GAP, y=rightmost.position.y)  # type: ignore[union-attr]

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
