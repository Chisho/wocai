from __future__ import annotations

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from wocai.api.deps import get_hub
from wocai.api.guard import origin_allowed
from wocai.hub import CLOSE_SENTINEL, EventHub
from wocai.store.paths import PathError, validate_project_id

router = APIRouter()

# RFC 6455 policy violation: the connection was well-formed but asked for
# something it may not have.
_POLICY_VIOLATION = 1008
# RFC 6455 "going away": the server is shutting down (BUG-007).
_GOING_AWAY = 1001


@router.websocket("/ws")
async def canvas_socket(
    websocket: WebSocket, project: str, hub: EventHub = Depends(get_hub)
) -> None:
    """Subscribe to one project's event stream.

    `project` is validated before anything is accepted or subscribed. The hub
    keys `_subscribers` on this string in a defaultdict, so an unvalidated one
    ("../../etc", "", "a/b") silently mints a subscription bucket for a project
    that cannot exist — the same fail-closed-at-the-boundary rule every HTTP
    route already follows, applied to the one route that was skipping it.
    """
    try:
        validate_project_id(project)
    except PathError:
        await websocket.close(code=_POLICY_VIOLATION)
        return
    # Security I-1: a browser applies no same-origin rule to a WebSocket, so
    # any page could otherwise read the live canvas, chat and history frames.
    if not origin_allowed(websocket.headers.get("origin"), websocket.app.state.settings.allowed_hosts):
        await websocket.close(code=_POLICY_VIOLATION)
        return
    await websocket.accept()
    queue = hub.subscribe(project)
    try:
        while True:
            event = await queue.get()
            if event is CLOSE_SENTINEL:
                await websocket.close(code=_GOING_AWAY)
                return
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(project, queue)
