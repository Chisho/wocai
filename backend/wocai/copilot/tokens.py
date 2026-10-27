"""The call tokens of the `wocai` command (copilot-local design §7).

The app makes one token for each stage attempt and each Assistant turn, and
gives it to Copilot in the environment. The token names a `Grant`: the
project, the author of everything the call records, and the toolset that the
call may use. The token dies when the stage attempt or the turn ends.
"""

from __future__ import annotations

import secrets
from typing import Any, Literal

from pydantic import BaseModel, Field

from wocai.store.author import Author
from wocai.store.paths import PathError


class Grant(BaseModel):
    """What one token allows."""

    project: str
    author: Author
    """The author of every history entry that a call with this token makes."""
    kind: Literal["stage", "turn"]
    toolset: Any = Field(exclude=True)
    """The toolset of the call: it has `specs()` and `async dispatch(call)`.
    It is not data, so a dump leaves it out."""


class TokenRegistry:
    """The live tokens, in the memory of the app. A restart of the app ends
    every stage attempt and every turn, so no token needs to survive it."""

    def __init__(self) -> None:
        self._grants: dict[str, Grant] = {}

    def issue(self, grant: Grant) -> str:
        token = secrets.token_urlsafe(32)
        self._grants[token] = grant
        return token

    def live_count(self) -> int:
        """How many tokens are live: each one is a stage attempt or a turn
        that has not ended."""
        return len(self._grants)

    def revoke(self, token: str) -> None:
        """Kill a token. A token that is already dead stays dead."""
        self._grants.pop(token, None)

    def resolve(self, token: str) -> Grant:
        grant = self._grants.get(token)
        if grant is None:
            raise PathError(
                "token_expired",
                "This wocai call belongs to a stage or turn that has ended.",
            )
        return grant
