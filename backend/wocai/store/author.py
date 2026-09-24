from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Author(BaseModel):
    """Who made a change. The team-readiness seam: inert in v1, always present.

    Lives in its own module because both the `commands` package (every
    command's author) and `transcript.py` (a turn's requester) need it, and
    `commands` needs `transcript.py`'s `TurnRecord` — a cycle otherwise.
    """

    kind: Literal["user", "assistant", "agent_run", "disk_edit"] = "user"
    id: str = "local"
