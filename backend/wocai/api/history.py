from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import current_author, get_assistant, get_environments, get_runs, get_store
from wocai.assistant.service import AssistantService
from wocai.runtime.environment import EnvironmentManager
from wocai.runtime.runs import RunManager
from wocai.store.author import Author
from wocai.store.history import EntryView, HistoryEntry, entry_view, undone_ids
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore, ProjectView

router = APIRouter()

HISTORY_LIMIT = 200


class RevertRequest(BaseModel):
    expect: str | None = None
    force: bool = False


class RevertResponse(BaseModel):
    project: ProjectView
    entry: EntryView
    """The Revert entry as `entry_view` renders it — the one shape the client reads."""


def _entry_view(entry: HistoryEntry, undone: set[str]) -> EntryView:
    return EntryView.model_validate(entry_view(entry, undone))


def _maybe_entry_view(entry: HistoryEntry | None, undone: set[str]) -> EntryView | None:
    return _entry_view(entry, undone) if entry is not None else None


def _revert_response(store: ProjectStore, project_id: str, entry: HistoryEntry, view: ProjectView) -> RevertResponse:
    return RevertResponse(project=view, entry=_entry_view(entry, undone_ids(store.history(project_id).entries)))


class TurnRangeView(BaseModel):
    undoable: bool
    count: int
    later: int
    undone: bool
    """The turn has reversible entries of its own and every one is reverted.
    False for a turn that only started a run — it has no entries to undo."""


def _turn_undone(store: ProjectStore, project_id: str, turn_id: str) -> bool:
    index = store.history(project_id)
    mine = [
        e
        for e in index.entries
        if e.author.kind == "assistant" and e.author.id == turn_id and not e.undo_of and e.reversible
    ]
    undone = undone_ids(index.entries)
    return bool(mine) and all(e.id in undone for e in mine)


@router.get("/projects/{project_id}/history/turns/{turn_id}")
async def turn_range(project_id: str, turn_id: str, store: ProjectStore = Depends(get_store)) -> TurnRangeView:
    """What "Undo this turn" would revert, from the server's own range
    (BUG-021): the panel's 200-entry window is not the log."""
    undone = _turn_undone(store, project_id, turn_id)
    try:
        entries = store.turn_range(project_id, turn_id)
    except PathError as exc:
        if exc.code == "nothing_to_undo":
            return TurnRangeView(undoable=False, count=0, later=0, undone=undone)
        raise
    mine = sum(1 for e in entries if e.author.kind == "assistant" and e.author.id == turn_id)
    return TurnRangeView(undoable=True, count=len(entries), later=len(entries) - mine, undone=undone)


class HistoryCursorView(BaseModel):
    undo: EntryView | None = None
    redo: EntryView | None = None


class HistoryPage(BaseModel):
    entries: list[EntryView]
    cursor: HistoryCursorView


@router.get("/projects/{project_id}/history")
async def list_history(project_id: str, store: ProjectStore = Depends(get_store)) -> HistoryPage:
    index = store.history(project_id)
    undone = undone_ids(index.entries)
    entries = index.entries[-HISTORY_LIMIT:]
    cursor = index.cursor()
    return HistoryPage(
        entries=[_entry_view(e, undone) for e in reversed(entries)],
        cursor=HistoryCursorView(
            undo=_maybe_entry_view(cursor.undo, undone),
            redo=_maybe_entry_view(cursor.redo, undone),
        ),
    )


def _agents_touched(entries: list[HistoryEntry]) -> set[str]:
    paths = [op.path for e in entries for op in e.files]
    paths += [
        (op.after or op.before or {}).get("path", "") for e in entries for op in e.canvas
    ]
    parts = (path.split("/") for path in paths)
    return {p[1] for p in parts if p[0] == "agents" and len(p) > 1 and p[1]}


def _guard(
    project_id: str,
    entries: list[HistoryEntry],
    runs: RunManager,
    assistant: AssistantService,
    environments: EnvironmentManager,
) -> None:
    """A revert must not race a run, a turn or a sync that is writing.

    A sync writes requirements.txt and its log with the author of whoever
    started it, and it can continue after the turn that started it was
    stopped. An undo before its end would revert requirements.in, and the
    late pins and log would then split the turn into two undo steps."""
    if assistant.live_turn(project_id) is not None:
        raise PathError(
            "turn_in_progress",
            "The Assistant is still working — wait for it or cancel it before undoing.",
        )
    if environments.live_mode(project_id) is not None:
        raise PathError("environment_busy", "A sync is running in this project. Undo when it has ended.")
    for agent in sorted(_agents_touched(entries)):
        runs.assert_no_live_run(project_id, agent)


@router.post("/projects/{project_id}/history/undo")
async def undo(
    project_id: str,
    body: RevertRequest,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    assistant: AssistantService = Depends(get_assistant),
    environments: EnvironmentManager = Depends(get_environments),
    author: Author = Depends(current_author),
) -> RevertResponse:
    cursor = store.history_status(project_id)
    _guard(project_id, [cursor.undo] if cursor.undo else [], runs, assistant, environments)
    entry, view = await store.undo(project_id, author, expect=body.expect, force=body.force)
    return _revert_response(store, project_id, entry, view)


@router.post("/projects/{project_id}/history/redo")
async def redo(
    project_id: str,
    body: RevertRequest,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    assistant: AssistantService = Depends(get_assistant),
    environments: EnvironmentManager = Depends(get_environments),
    author: Author = Depends(current_author),
) -> RevertResponse:
    cursor = store.history_status(project_id)
    _guard(project_id, [cursor.redo] if cursor.redo else [], runs, assistant, environments)
    entry, view = await store.redo(project_id, author, expect=body.expect, force=body.force)
    return _revert_response(store, project_id, entry, view)


class UndoTurnRequest(BaseModel):
    turn_id: str
    force: bool = False


@router.post("/projects/{project_id}/history/undo-turn")
async def undo_turn(
    project_id: str,
    body: UndoTurnRequest,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    assistant: AssistantService = Depends(get_assistant),
    environments: EnvironmentManager = Depends(get_environments),
    author: Author = Depends(current_author),
) -> RevertResponse:
    # The whole range the revert takes, not the turn's own entries alone: a
    # later entry on another agent is reverted too, and that agent may be running.
    _guard(project_id, store.turn_range(project_id, body.turn_id), runs, assistant, environments)
    entry, view = await store.undo_turn(project_id, author, turn_id=body.turn_id, force=body.force)
    return _revert_response(store, project_id, entry, view)
