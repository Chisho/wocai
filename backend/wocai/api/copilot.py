"""The two routes of the `wocai` command (copilot-local design §7).

`GET /api/copilot/tools` lists the tools of a token. `POST /api/copilot/call`
runs one of them. Neither route has an author from the request: the token
names the stage attempt or the turn, and that is the author of what the call
records. These routes are for the command, not for the UI, so they are not in
the OpenAPI document.
"""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field

from wocai.api.deps import get_tokens
from wocai.copilot.tokens import Grant, TokenRegistry
from wocai.store.paths import PathError
from wocai.tooltypes import ToolCall

router = APIRouter(prefix="/copilot", include_in_schema=False)

TOKEN_HEADER = "X-Wocai-Token"  # Keep equal to TOKEN_HEADER in wocai/cli.py: the command must not import FastAPI.


class ToolView(BaseModel):
    name: str
    description: str
    parameters: dict


class CallBody(BaseModel):
    name: str
    arguments: dict = Field(default_factory=dict)


class CallView(BaseModel):
    ok: bool
    content: str


def grant_for_request(
    tokens: TokenRegistry = Depends(get_tokens),
    token: Annotated[str | None, Header(alias=TOKEN_HEADER)] = None,
) -> Grant:
    """The grant of the token in the header. No token, or a dead one: 401."""
    if not token:
        raise PathError(
            "token_missing",
            f"This call has no {TOKEN_HEADER} header. Run wocai only in a session that Wocai started.",
        )
    return tokens.resolve(token)


@router.get("/tools")
async def list_tools(grant: Grant = Depends(grant_for_request)) -> list[ToolView]:
    return [
        ToolView(name=spec.name, description=spec.description, parameters=spec.parameters)
        for spec in grant.toolset.specs()
    ]


@router.post("/call")
async def call_tool(body: CallBody, grant: Grant = Depends(grant_for_request)) -> CallView:
    result = await grant.toolset.dispatch(
        ToolCall(id="cli", name=body.name, arguments=json.dumps(body.arguments))
    )
    return CallView(ok=not result.is_error, content=result.content)
