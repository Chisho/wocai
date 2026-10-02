from __future__ import annotations

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from wocai.api.deps import current_author, get_hub
from wocai.api.guard import origin_allowed
from wocai.hub import CLOSE_SENTINEL, EventHub, user_topic
from wocai.store.author import Author
from wocai.store.paths import PathError, validate_project_id

router = APIRouter()

# RFC 6455 policy violation: the connection was well-formed but asked for
# something it may not have.
_POLICY_VIOLATION = 1008
# RFC 6455 "going away": the server is shutting down (BUG-007).
_GOING_AWAY = 1001


@router.websocket("/ws")
async def event_socket(
    websocket: WebSocket,
    project: str | None = None,
    hub: EventHub = Depends(get_hub),
    author: Author = Depends(current_author),
) -> None:
    """Subscribe to one project's events, or — with no `project` — to the
    user's own topic (R14: `project.status` for the picker and the
    switcher).

    `project` is validated before anything is accepted or subscribed. The hub
    keys `_subscribers` on this string in a defaultdict, so an unvalidated one
    ("../../etc", "", "a/b") silently mints a subscription bucket for a project
    that cannot exist — the same fail-closed-at-the-boundary rule every HTTP
    route already follows. The user topic comes from `current_author()` only;
    a client cannot name it, because `user:` is no project id.
    """
    if project is not None:
        try:
            validate_project_id(project)
        except PathError:
            await websocket.close(code=_POLICY_VIOLATION)
            return
        topic = project
    else:
        topic = user_topic(author.id)
    # Security I-1: a browser applies no same-origin rule to a WebSocket, so
    # any page could otherwise read the live canvas, chat and history frames.
    if not origin_allowed(websocket.headers.get("origin"), websocket.app.state.settings.allowed_hosts):
        await websocket.close(code=_POLICY_VIOLATION)
        return
    # Subscribed before the accept: an event sent while the accept completes
    # is in the queue, not lost.
    queue = hub.subscribe(topic)
    try:
        await websocket.accept()
        while True:
            event = await queue.get()
            if event is CLOSE_SENTINEL:
                await websocket.close(code=_GOING_AWAY)
                return
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(topic, queue)
