from __future__ import annotations

import re
from pathlib import PurePosixPath

from wocai.store.canvas import Position
from wocai.store.paths import PathError

_STAGE_RE = re.compile(r"^(\d+)-(.+)$")

WORKFLOW_DIR = "workflow"
"""The folder under `agents/<a>/` that holds the stage folders. A folder,
never a canvas node (SPEC §3)."""

ENV_DIR = "environment"
"""The project's Python environment as files (Phase 8C): what the user asks
for, the pins Sync compiles from it, and the logs of each sync. The venv
itself is never in the project."""
ENV_IN = f"{ENV_DIR}/requirements.in"
ENV_TXT = f"{ENV_DIR}/requirements.txt"
ENV_LOGS = f"{ENV_DIR}/logs"
DEFAULT_REQUIREMENTS = "numpy\npandas\nopenpyxl\npillow\npypdf\n"
"""The requirements.in of a new project."""


def is_env_log(relpath: str) -> bool:
    """True for a path under environment/logs/: a record of a sync."""
    parts = PurePosixPath(relpath).parts
    return len(parts) > 2 and parts[:2] == (ENV_DIR, "logs")


CHILD_X = 520
"""Right of the agent: clears the agent node, whose stage and Output rows
render inside it, with a gap. BUG-011: a node created underneath another
cannot be selected."""
CHILD_Y = 40
CHILD_STACK = 90


def child_position(agent: Position, index: int) -> Position:
    """Where a node the Assistant creates for an agent goes."""
    return Position(x=agent.x + CHILD_X, y=agent.y + CHILD_Y + CHILD_STACK * index)


def workflow_relpath(agent: str) -> str:
    """The agent's workflow folder, project-relative."""
    return f"agents/{agent}/{WORKFLOW_DIR}"


def parse_stage_folder(name: str) -> tuple[int, str]:
    match = _STAGE_RE.match(name)
    if match is None:
        raise PathError("invalid_name", f"{name!r} is not a numbered stage folder")
    return int(match.group(1)), match.group(2)


def stage_folder(number: int, slug: str) -> str:
    return f"{number:02d}-{slug}"


def next_stage_number(existing: list[int]) -> int:
    return max(existing) + 10 if existing else 10


def insert_stage_number(existing: list[int], after: int | None) -> int | None:
    """Number for a stage inserted after `after` (None inserts at the front).

    Returns None when the neighbours are adjacent and the workflow must be
    renumbered to open a gap.
    """
    ordered = sorted(existing)
    if after is None:
        if not ordered:
            return 10
        low, high = 0, ordered[0]
    else:
        if after not in ordered:
            raise PathError("not_found", f"No stage numbered {after}")
        index = ordered.index(after)
        if index + 1 == len(ordered):
            return after + 10
        low, high = after, ordered[index + 1]
    midpoint = (low + high) // 2
    return midpoint if low < midpoint < high else None


def renumber(slugs: list[str]) -> list[str]:
    """Restore gaps of ten across a whole workflow, preserving the given order."""
    return [stage_folder((i + 1) * 10, slug) for i, slug in enumerate(slugs)]
