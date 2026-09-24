from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from wocai.api.deps import current_author, get_assistant
from wocai.assistant.service import AssistantService
from wocai.store.author import Author
from wocai.store.transcript import TurnView

router = APIRouter()


class TurnRequest(BaseModel):
    text: str
    attachments: list[str] = Field(default_factory=list)
    """Project-relative paths (D11); each must already exist inside the
    project — an upload goes through POST /files first and becomes an Input."""


class TurnPage(BaseModel):
    turns: list[TurnView]
    has_more: bool


@router.get("/projects/{project_id}/assistant/turns")
async def list_turns(
    project_id: str,
    before: str | None = None,
    limit: int = Query(50, ge=1, le=50),
    assistant: AssistantService = Depends(get_assistant),
) -> TurnPage:
    """The newest `limit` turns (default and max 50), oldest first, older
    than `before` when given — plus `has_more`, so the panel knows whether
    to offer an older page (D10 Paging A8). With no `before`, this is also
    the resync read: a client whose socket dropped replaces its turn list
    with this, the way it replaces runs."""
    turns, has_more = assistant.list_turns_page(project_id, before=before, limit=limit)
    return TurnPage(turns=turns, has_more=has_more)


@router.post("/projects/{project_id}/assistant/turns")
async def start_turn(
    project_id: str,
    body: TurnRequest,
    assistant: AssistantService = Depends(get_assistant),
    author: Author = Depends(current_author),
) -> TurnView:
    return await assistant.start(project_id, body.text, author, attachments=body.attachments)


@router.post("/projects/{project_id}/assistant/turns/{turn_id}/cancel")
async def cancel_turn(
    project_id: str,
    turn_id: str,
    assistant: AssistantService = Depends(get_assistant),
    author: Author = Depends(current_author),
) -> TurnView:
    return await assistant.cancel(project_id, turn_id, author)
