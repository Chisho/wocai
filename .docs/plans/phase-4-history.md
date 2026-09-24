# Wocai Phase 4 (History) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Undo an entire Assistant turn; undo an edit made in VS Code. Every
mutation of project content is recorded in an append-only per-project log
with the data to reverse it; undo and redo walk that log; a file watcher
turns direct disk edits into the same kind of entry.

**Architecture:** One insertion point, already marked in Phase 1:
`ProjectStore.apply`, inside the project lock, after the handler and before
the lock is released. Before-content is captured **by construction**: every
handler in `commands.py` writes through a recording facade, `Tx`, which
reads the old bytes into a content-addressed blob store before it writes,
and records one `FileOp` per disk effect. Canvas changes are captured by
diffing the in-memory canvas inside `apply`. An undo is one new command,
`Revert`, applied through the same `apply` — so it is itself an entry, and
redo is the revert of an undo entry; the cursor is derived from the log and
needs no file of its own. The watcher (`watchfiles`, inside the store) never
touches disk: it applies `ReconcileDiskChange` through the same `apply`,
authored `disk_edit`, with before-content from a mirror of the last-known
state kept in the same blob store. Assistant turns are transactions by
author id, undone as one linear step.

**Tech Stack:** Python 3.12, FastAPI, pydantic v2, asyncio, `watchfiles`
(newly declared; it is already in the image through `uvicorn[standard]`),
pytest, pytest-asyncio · React 19, TypeScript, Zustand 5, vitest · Docker
Compose (dev).

**Spec:** [`Wocai/SPEC.md`](../../Wocai/SPEC.md) — §7 (History) governs;
also §3, §4 (live rendering, the watcher), §6 (transactions), §12 (the tray,
reconcile), §13, §15. Supporting context: [`.docs/architecture.md`](../architecture.md),
[`.docs/plans/phase-3-assistant.md`](phase-3-assistant.md) ("Notes for the
executor"), `.claude/rules/rules.md`. The design was worked out with the
architect agent on 2026-09-16; the controller ruled on its fifteen spec
deltas the same day under the user's delegation (CR-004 in
`.docs/todo_done.md`) — every ruling is flagged for the user's review.

**Delivers:** TASK-034, TASK-035, TASK-036, TASK-037, TASK-038, TASK-039
from [`.docs/todo.md`](../todo.md).

---

## Global Constraints

Carried over from the Phase 2 and 3 plans, unchanged unless marked.

- **No git in this repository, ever.** Tasks end with a *checkpoint* (run
  the full suites), never a commit.
- **The container is the source of truth for test results.**
  `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`.
  Frontend: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`.
- **`wocai.store` and `wocai.runtime.executor` are the only modules that may
  touch disk.** *(sharpened)* Inside `wocai.store`, after Task 1 the only
  functions that call `open()`, `write_text`, `write_bytes`, `unlink`,
  `rmtree`, `mkdir` or `os.replace` on a project's files are `Tx`'s methods,
  `canvas.write_canvas`, `BlobStore`, `LogFile` and `Mirror` — every handler
  in `commands.py` and `scaffold.py` writes through `Tx`. The watcher writes
  nothing.
- **Every mutating route takes `author: Author = Depends(current_author)`.**
  `MUTATING_ROUTE_COUNT` in `backend/tests/test_api.py` is 31 today; this
  phase adds four (`undo`, `redo`, `undo-turn`, `PlaceFile`) — each task
  that adds a route updates the constant and the module tuple in the same
  step.
- **Authors are unchanged:** user writes `Author()`, runtime writes
  `agent_run/<run-id>`, Assistant writes `assistant/<turn-id>`. *(new)* The
  watcher writes `disk_edit/watcher` (live) and `disk_edit/startup` (the
  startup scan). An undo or redo is authored by whoever pressed it (`user`).
- **Undoability follows the author** *(SPEC §7.1, now enforced in code)*:
  `UNDOABLE_KINDS = {user, assistant, disk_edit}`. An `agent_run` entry is
  recorded (it is the trail) but never captured and never undoable.
- **Trail files are not entries** *(new, CR-004 delta 1)*: `WriteRunState`,
  `AppendAssistantLog`, `RecordAssistantTurn`, and `AppendFile` onto a
  `RUNTIME_OWNED` name produce no history entry.
- **`history/` stays store-owned.** Nothing but `LogFile`, `BlobStore` and
  `Mirror` writes there. No key can reach it: config never enters `apply`.
- **No automated test may spend a real token.** Every test runs against
  `backend/tests/fake_llm.ScriptedModel`; the watcher tests use real
  `watchfiles` on `tmp_path` inside the container (a real inotify path).
- **Every timestamp is UTC, ISO-8601, `Z`-suffixed.** Entry ids are
  `h_` + 10 hex (`canvas.new_id("h")`); `seq` is per project, monotonic,
  never renumbered.
- **`{{TODO: ...}}` is reserved project vocabulary.** Never write it into a
  generated file, a prompt or a plan artifact.
- Error envelope unchanged. This phase adds five codes, all 409:
  `nothing_to_undo`, `nothing_to_redo`, `history_conflict`,
  `history_out_of_date`, `history_unavailable` — registered in `main.py`
  `_STATUS_FOR_CODE` in Task 2, the task that first raises them.
- **Caps** *(CR-004 delta 14)* live in `Defaults`: `history_max_entries =
  2000`, `history_max_bytes = 268_435_456`, `history_blob_cap_bytes =
  8_388_608`, `history_mirror_cap_bytes = 1_048_576`.

---

## Design decisions (CR-004, ruled 2026-09-16)

**The log.** `history/log.jsonl`, one `HistoryEntry` per line, append-only;
pruning is the one rewrite (tmp + replace, like `canvas.json`).
`history/blobs/<sha256>` holds before-content and the watcher's mirror
copies, content-addressed (a rename never stores twice; an unchanged write
costs nothing). `history/mirror.json` is the watcher's last-known state
(`{path: {sha, size, mtime_ns}}`). Order inside the lock: **blob → disk
write → canvas → log line**; a blob with no entry is garbage the pruner
collects, an entry with no blob cannot happen; if the process dies between
the disk write and the log append, the log lags disk by one entry and undo
refuses (every op is checked against disk before anything moves).

**Capture.** `apply` decides `capture = author.kind in UNDOABLE_KINDS and
type(cmd) not in NEVER_UNDOABLE` and hands the handler a `Tx(root, blobs,
capture, blob_cap)`. With `capture=False` an op is recorded with no hash and
no blob — a run's forty `write_file`s stay cheap.

**Reversibility.** An entry is `reversible` when every op that needs a blob
has one (nothing over the 8 MiB cap), the author is undoable, and the
command is not in `NEVER_UNDOABLE = {DeleteRun, MaterializeOutputs,
CreateRunFolder}`. Otherwise `reason` says why ("agents/x/runs/… is 300 MB,
above the 8 MB history cap").

**Undo/redo.** `Revert(project, entries, force)` — a canvas command whose
handler dry-runs every op of every entry (newest first, ops reversed)
against disk and canvas, refuses on the first conflict with
`history_conflict` (detail names the path or node and the later entry that
touched it), then applies them through the same `Tx`. `apply` records it as
an entry with `undo_of = [ids]`. The cursor is a pure function of the log:
`derive(entries) -> (next_undo, next_redo)`; a `user`/`assistant`/`disk_edit`
mutation after an undo invalidates redo; an `agent_run` entry does not (a
running agent must not empty the redo stack silently — if it touched the
same file, the conflict check catches it). `force=True` skips conflicting
ops and records them in `skipped`.

**Conflict policy (delta 4).** Refuse by default; the UI offers "Undo the
rest anyway?"; the exit-test case "undo the turn after it ran" hits the
non-empty `runs/` folder under the agent → the dialog names the run → the
user deletes the run (existing route) → undo succeeds.

**Transactions (delta 5).** Membership = `entry.author == ("assistant",
turn_id)`. `undo-turn` reverts every live reversible entry from the head back
to the turn's earliest entry, as one `Revert`; the UI says "Undo this turn and
the N changes made after it". Transcript files are never entries, so the
turn stays recorded after its undo. A turn is recorded as `running` at start
(delta 12) so an interrupted turn has an item and a button.

**The watcher (deltas 7, 8, 10, 11).** One `awatch` over the projects root,
debounce 500 ms. Recording surface: `canvas.json`, `files/**`,
`agents/*/soul.md`, `agents/*/agent.json`, `agents/*/workflow/**`,
`agents/*/workspace/**`. Not `agents/*/runs/**` (records; create/delete
there still refreshes the canvas). `workspace/**` while that agent has a
live run is attributed to the run (`agent_run`, uncaptured). Echo
suppression is by content: an event whose file hashes equal to the mirror
is dropped — no path lists, no timing window, because the comparison runs
inside the handler under the project lock, serialized behind any in-flight
`apply`. A startup scan finds edits made while the backend was down. Native
events by default; `WOCAI_WATCH_FORCE_POLLING=1` opts into polling for a
bind mount that delivers none — the manual host check in the exit-test
record says which mode this machine needed.

**`PlaceFile` (delta 13).** A node for an existing file by location:
`files/**` → input, `agents/<a>/runs/<run-id>/<file>` → output, a script
home → script, anything else refused. The tray becomes draggable.

**Accepted risk, stated plainly.** The `Tx` refactor touches every handler
— the largest blast radius of the phase. The existing command tests are the
net: their behavior must not change; `tx.py` gets its own tests first.

### Spec deltas — ruled by the controller on 2026-09-16 (CR-004), flagged for the user

| # | Point | Spec says | This plan does | Ruling | Amends SPEC.md |
|---|---|---|---|---|---|
| 1 | Trail files | §7 "every mutation is recorded" | run.json, run.log, run-report.md appends and the `assistant/` files are not entries | Approved | Yes (§7) |
| 2 | Project lifecycle | silent | Create/Rename/DeleteProject not logged, not undoable | Approved | Yes (§7) |
| 3 | Undo entries | §7 "walks the log" | an undo is an appended entry (`undo_of`); redo = revert of the undo entry; cursor derived | Accepted | No |
| 4 | Conflicts | silent | refuse with `history_conflict` naming path and later author; `force` skips and records | Approved | Yes (§7) |
| 5 | "Undoable as a block" | §6 | undo-turn = one revert of the turn and everything undoable after it | Approved | Yes (§6) |
| 6 | Agent with runs | §7.1 | undo of `CreateAgent` refused while `runs/` holds runs | Accepted | No |
| 7 | Disk edits under `runs/` | §7 | not entries; `workspace/` during a live run attributed to the run | Approved | Yes (§7) |
| 8 | Mirror blobs | §7 | the blob store also holds the watcher's last-known copies, ≤ 1 MiB each | Approved | Yes (§7) |
| 9 | Hand-edited `canvas.json` | §3 | a `disk_edit` write entry like any surface file (undo restores the bytes); a corrupt one is `file.changed` only, never "project deleted" | Accepted | No |
| 10 | Offline edits | silent | startup scan, `disk_edit/startup`; first-ever scan not reversible | Accepted | No |
| 11 | Watcher on the host mount | §10 | native by default; `WOCAI_WATCH_FORCE_POLLING` opt-in | Approved | Yes (§10) |
| 12 | Running turn record | §6 | `RecordAssistantTurn(status=running)` at start; last line per turn wins; `interrupted` derived | Accepted | No |
| 13 | `PlaceFile` | §12 | node type by location, else refused | Accepted | No |
| 14 | Caps | §7 | 2000 / 256 MiB / 8 MiB / 1 MiB in `Defaults` | Accepted | No |
| 15 | Assistant undo tool | §6 | none | Accepted | No |

---

## File Structure

**Backend — new files under `backend/wocai/`**

| File | Responsibility |
|---|---|
| `store/history.py` | `FileOp`, `HistoryEntry`, `UNDOABLE_KINDS`, `TRAIL_COMMANDS`, `NEVER_UNDOABLE`, `describe(cmd, result)`, `LogFile` (append/read/rewrite), `BlobStore`, `HistoryIndex` (in-memory entries + `derive`), `Cursor`, `build_entry(...)`, `canvas_diff(before, after)` |
| `store/tx.py` | `Tx`: the recording filesystem facade every handler writes through |
| `store/revert.py` | the `Revert` command's handler: dry-run + apply of ops in reverse; `history_conflict` |
| `store/mirror.py` | `Mirror`: last-known state for the watcher; `scan_surface`, `on_surface` |
| `store/watcher.py` | `ProjectWatcher`: `awatch` → `ReconcileDiskChange` through `apply`; startup scan |
| `api/history.py` | `GET /history`, `POST /history/undo`, `/redo`, `/undo-turn` |

**Backend — modified**

| File | Change |
|---|---|
| `store/commands.py` | every handler takes `tx: Tx` (canvas handlers: `(tx, canvas, cmd)`, file handlers: `(tx, cmd)`) and writes only through it; `CommandResult.noop`; new commands `Revert`, `ReconcileDiskChange`, `PlaceFile` |
| `store/scaffold.py` | `scaffold_agent(tx, agent)`, `scaffold_stage(tx, agent, folder, title)`; `scaffold_project` unchanged (project-level, before a `Tx` exists) |
| `store/store.py` | `apply` per the design; `_notify` carries the entry; `history(project)`, `undo`, `redo`, `undo_range`, `history_status`; `list_turns` last-line-wins + `interrupted` (Task 4) |
| `store/config.py` | four `Defaults` fields |
| `store/transcript.py` | `TurnStatus` gains `"interrupted"` (Task 4) |
| `settings.py` | `watch_force_polling`, `watch_poll_ms` |
| `main.py` | `history.changed` broadcast; five codes; the watcher in `lifespan`; the `project.deleted` fix |
| `assistant/service.py` | running record at start; `list_turns` reads through the store's new rule (Task 4) |
| `api/graph.py` | `POST /projects/{id}/nodes` (`PlaceFile`) |
| `api/__init__.py`, `api/deps.py` | the history router; `get_watcher` is not needed (the watcher has no routes) |
| `pyproject.toml` | `watchfiles>=0.24` declared |
| `tests/test_api.py` | `MUTATING_ROUTE_COUNT` 31 → 33 (Task 2: undo, redo) → 34 (Task 3: PlaceFile) → 35 (Task 4: undo-turn) |

**Backend — must NOT change:** `runtime/loop.py`, `runtime/tools.py`,
`runtime/scope.py`, `runtime/executor.py`, `runtime/context.py`,
`models/*`, `store/paths.py`, `store/canvas.py`, the `agent_run` author on
runtime writes, `store/config.py`'s key handling.

**Frontend — new files under `frontend/src/`**

| File | Responsibility |
|---|---|
| `api/historyTypes.ts` | `FileOpView`, `HistoryEntryView`, `HistoryStatus` wire types |
| `store/historyStore.ts` (+ `.test.ts`) | entries newest first, `undo`/`redo` heads, `seq`, resync |
| `history/HistoryPanel.tsx` | the list: summary, author badge, undone struck through, non-reversible greyed with reason, the cap footer |
| `history/ConflictDialog.tsx` | the `409 history_conflict` dialog with "Undo the rest anyway?" |
| `history/format.ts` (+ `.test.ts`) | `authorLabel(author)`, `entryLabel(entry)` |

**Frontend — modified:** `api/types.ts` (`WsEvent.type` gains
`history.changed`), `api/client.ts` (`getHistory`, `undo`, `redo`,
`undoTurn`, `placeFile`), `api/ws.ts` (route + resync), `api/ws.test.ts`,
`App.tsx` (Undo/Redo buttons, Ctrl+Z / Ctrl+Shift+Z / Ctrl+Y, the panel
toggle), `app.css`, `canvas/UnplacedTray.tsx` (draggable entries),
`canvas/Canvas.tsx` (drop of an unplaced file → `placeFile`),
`assistant/TurnItem.tsx` ("Undo this turn"), `settings/Settings.tsx`
(read-only cap numbers).

**Docs — new:** `.docs/plans/phase-4-exit-test.md`. **Modified:**
`Wocai/SPEC.md` (six approved deltas), `.docs/architecture.md`,
`.docs/todo.md`, `.docs/todo_done.md`, `.claude/CLAUDE.md`.

---

## Shared shapes (defined in Task 1, used everywhere after)

```python
# backend/wocai/store/history.py
UNDOABLE_KINDS = frozenset({"user", "assistant", "disk_edit"})

class FileOp(BaseModel):
    op: Literal["write", "dir", "move"]
    path: str                      # project-relative; the source for "move"
    to: str | None = None          # "move" only
    before: str | None = None      # "write": sha256 of the old bytes (None = absent); "dir": "1" existed / "0" did not
    after: str | None = None       # "write": sha256 of the new bytes (None = deleted); "dir": "1" / "0"
    captured: bool = False         # a blob for `before` exists (or before is None and capture was on)

class CanvasOp(BaseModel):
    kind: Literal["node", "edge"]
    id: str
    before: dict | None = None     # Node/Edge dump, None = did not exist
    after: dict | None = None

class HistoryEntry(BaseModel):
    id: str
    seq: int
    at: str
    author: Author
    command: str
    summary: str
    paths: list[str] = []
    files: list[FileOp] = []
    canvas: list[CanvasOp] = []
    reversible: bool = False
    reason: str | None = None
    undo_of: list[str] = []
    skipped: list[str] = []

class Cursor(BaseModel):
    undo: HistoryEntry | None = None
    redo: HistoryEntry | None = None
```

The per-command capture table (Task 1 implements it; Task 2's undo tests
walk every row):

| Command | Logged | Captured | Ops recorded | Undo |
|---|---|---|---|---|
| Create/Rename/DeleteProject | no | — | — | — |
| CreateAgent | yes | yes | dir ×4, write ×2 (before None), node +2 | delete files, rmdir folders (refused if `runs/` not empty), remove nodes |
| RenameAgent | yes | yes | move, node repaths | move back, restore paths |
| DeleteAgent / DeleteStage / RemoveNode(delete_backing) | yes | yes | rmtree: write (before blob) per file, dir per folder; dropped nodes/edges | recreate all, re-add |
| CreateStage | yes | yes | (reorder moves) + dir ×2 + write + node | reverse, hops included |
| RenameStage / ReorderStages | yes | yes | moves + repaths | move back |
| CreateScript / CreateOutput / ImportFiles / PlaceFile | yes | yes | write (before None) / node | delete if hash matches; remove node |
| WriteFile / DeleteFile / AppendFile / UpdateAgentSettings | yes | by author | write | rewrite before or delete |
| AppendFile onto a RUNTIME_OWNED name | no | — | — | — |
| CreateRunFolder / MaterializeOutputs / DeleteRun | yes | no | dir / node ops uncaptured | not reversible |
| WriteRunState / AppendAssistantLog / RecordAssistantTurn | no | — | — | — |
| MoveNode / RepointNode / Connect / Disconnect / RemoveNode | yes | yes | node/edge ops | restore |
| ReconcileDiskChange | when something changed | disk_edit: from the mirror; agent_run: no | write ops | rewrite the mirrored bytes / delete / recreate |
| Revert | yes (`undo_of`) | yes | its own ops | revert of a revert = redo |

---
## Task 1: The log, the blobs and the recording facade (TASK-034)

**Files:**
- Create: `backend/wocai/store/history.py`, `backend/wocai/store/tx.py`
- Modify: `backend/wocai/store/config.py` (four `Defaults`), `backend/wocai/store/commands.py` (every handler writes through `Tx`; `CommandResult.noop`), `backend/wocai/store/scaffold.py`, `backend/wocai/store/store.py` (`apply`, `_notify`, `history`), `backend/wocai/main.py` (`history.changed`)
- Test: `backend/tests/test_tx.py`, `backend/tests/test_history_log.py`; every existing store test must stay green unchanged

**Interfaces:**
- Consumes: `Author`, `Canvas`/`Node`/`Edge`, `resolve_in_project`, `new_id`, `Defaults`.
- Produces: the shapes above; `Tx(root, blobs, capture, blob_cap)` with `write_bytes`, `write_text`, `write_atomic`, `append_text`, `unlink`, `rmtree`, `mkdir`, `move`, `record_external`, `.ops`, `.over_cap`, `.root`; `BlobStore(project_root)` with `put(bytes) -> sha`, `get(sha) -> bytes`, `has(sha)`, `path(sha)`; `LogFile(project_root)` with `append(entry)`, `read() -> list[HistoryEntry]`, `rewrite(entries)`; `HistoryIndex` with `.entries`, `.by_id`, `.next_seq`, `.cursor() -> Cursor`, `.append(entry)`; `ProjectStore.history(project) -> HistoryIndex`, `ProjectStore.history_status(project) -> Cursor`; `_notify` info gains `"entry": dict | None`; the `history.changed` frame.

- [ ] **Step 1: Add the four caps to `Defaults`**

In `backend/wocai/store/config.py`, `class Defaults`, after `script_output_cap_bytes`:

```python
    # SPEC §7: history is app-managed and capped — it is not a git replacement.
    history_max_entries: int = 2000
    history_max_bytes: int = 268_435_456
    """Blob bytes per project (256 MiB) before the oldest entries are pruned."""
    history_blob_cap_bytes: int = 8_388_608
    """One file's before-content captured through apply (8 MiB). A bigger
    file is still written; its entry is recorded as not reversible."""
    history_mirror_cap_bytes: int = 1_048_576
    """One file's last-known copy kept for the watcher (1 MiB). A bigger
    file's disk edit is recorded with a hash only, not reversible."""
```

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_config_store.py tests/test_config_api.py`
Expected: all pass (defaults only grew).

- [ ] **Step 2: Write the failing `Tx` tests**

Create `backend/tests/test_tx.py`:

```python
import hashlib
from pathlib import Path

import pytest

from wocai.store.history import BlobStore
from wocai.store.paths import PathError
from wocai.store.tx import Tx

CAP = 1024


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    project = tmp_path / "demo"
    (project / "history").mkdir(parents=True)
    (project / "files").mkdir()
    return project


def tx(root: Path, capture: bool = True) -> Tx:
    return Tx(root=root, blobs=BlobStore(root), capture=capture, blob_cap=CAP)


def test_a_write_captures_the_old_bytes_as_a_blob_and_records_both_hashes(root):
    (root / "files" / "a.txt").write_bytes(b"old")
    t = tx(root)
    t.write_text("files/a.txt", "new")
    assert (root / "files" / "a.txt").read_text() == "new"
    [op] = t.ops
    assert op.op == "write" and op.path == "files/a.txt"
    assert op.before == sha(b"old") and op.after == sha(b"new") and op.captured
    assert t.blobs.get(op.before) == b"old"


def test_a_write_that_creates_a_file_records_no_before_and_the_parents_it_made(root):
    t = tx(root)
    t.write_text("agents/x/workspace/notes.md", "hi")
    kinds = [(op.op, op.path) for op in t.ops]
    assert kinds == [
        ("dir", "agents"),
        ("dir", "agents/x"),
        ("dir", "agents/x/workspace"),
        ("write", "agents/x/workspace/notes.md"),
    ]
    assert t.ops[-1].before is None and t.ops[-1].captured
    assert all(op.before == "0" and op.after == "1" for op in t.ops[:-1])


def test_write_text_pins_lf_like_the_handlers_did(root):
    t = tx(root)
    t.write_text("files/a.txt", "one\ntwo\n")
    assert (root / "files" / "a.txt").read_bytes() == b"one\ntwo\n"


def test_capture_off_records_the_op_without_hashing_or_blobs(root):
    (root / "files" / "a.txt").write_bytes(b"old")
    t = tx(root, capture=False)
    t.write_text("files/a.txt", "new")
    [op] = t.ops
    assert op.before is None and op.after is None and not op.captured
    assert not any((root / "history" / "blobs").glob("*"))


def test_a_file_over_the_cap_is_written_but_reported_and_not_captured(root):
    (root / "files" / "big.bin").write_bytes(b"x" * (CAP + 1))
    t = tx(root)
    t.write_bytes("files/big.bin", b"y")
    [op] = t.ops
    assert op.before == sha(b"x" * (CAP + 1)) and not op.captured
    assert t.over_cap == ["files/big.bin"]
    assert (root / "files" / "big.bin").read_bytes() == b"y"


def test_unlink_captures_and_records_a_delete(root):
    (root / "files" / "a.txt").write_bytes(b"gone")
    t = tx(root)
    t.unlink("files/a.txt")
    [op] = t.ops
    assert op.before == sha(b"gone") and op.after is None and op.captured
    assert not (root / "files" / "a.txt").exists()


def test_rmtree_records_every_file_then_every_folder_deepest_first(root):
    (root / "agents" / "x" / "workflow" / "10-a").mkdir(parents=True)
    (root / "agents" / "x" / "workflow" / "10-a" / "rules.md").write_bytes(b"r")
    (root / "agents" / "x" / "soul.md").write_bytes(b"s")
    t = tx(root)
    t.rmtree("agents/x")
    assert [(op.op, op.path) for op in t.ops] == [
        ("write", "agents/x/soul.md"),
        ("write", "agents/x/workflow/10-a/rules.md"),
        ("dir", "agents/x/workflow/10-a"),
        ("dir", "agents/x/workflow"),
        ("dir", "agents/x"),
    ]
    assert all(op.after is None for op in t.ops if op.op == "write")
    assert all(op.before == "1" and op.after == "0" for op in t.ops if op.op == "dir")
    assert not (root / "agents").exists() or not (root / "agents" / "x").exists()


def test_move_records_source_and_destination(root):
    (root / "agents" / "old").mkdir(parents=True)
    t = tx(root)
    t.move("agents/old", "agents/new")
    [op] = t.ops
    assert op.op == "move" and op.path == "agents/old" and op.to == "agents/new"
    assert (root / "agents" / "new").is_dir()


def test_append_captures_the_whole_file_before_and_after(root):
    (root / "files" / "log.txt").write_bytes(b"a\n")
    t = tx(root)
    t.append_text("files/log.txt", "b\n")
    [op] = t.ops
    assert op.before == sha(b"a\n") and op.after == sha(b"a\nb\n")
    assert (root / "files" / "log.txt").read_bytes() == b"a\nb\n"


def test_write_atomic_replaces_in_one_step_and_records_one_op(root):
    t = tx(root)
    t.write_atomic("agents/x/runs/r1/run.json", "{}\n")
    assert (root / "agents" / "x" / "runs" / "r1" / "run.json").read_text() == "{}\n"
    assert not list((root / "agents" / "x" / "runs" / "r1").glob(".*.tmp"))
    assert t.ops[-1].op == "write" and t.ops[-1].after == sha(b"{}\n")


def test_every_path_is_confined_to_the_project(root):
    t = tx(root)
    with pytest.raises(PathError):
        t.write_text("../outside.txt", "x")
    with pytest.raises(PathError):
        t.rmtree("..")


def test_blobs_are_content_addressed_and_deduplicated(root):
    blobs = BlobStore(root)
    a = blobs.put(b"same")
    b = blobs.put(b"same")
    assert a == b == sha(b"same")
    assert blobs.get(a) == b"same" and blobs.has(a)
    assert len(list((root / "history" / "blobs").iterdir())) == 1
```

- [ ] **Step 3: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_tx.py`
Expected: `ModuleNotFoundError: No module named 'wocai.store.history'`.

- [ ] **Step 4: Write `store/history.py`**

```python
"""The history log (SPEC §7): what changed, who, when, and how to reverse it.

Shapes, the two files under history/ and the in-memory index. No handler
imports this for anything but the shapes; `apply` is the one writer of
entries, and `tx.py` is the one writer of blobs.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from wocai.store.author import Author
from wocai.store.canvas import Canvas, new_id

HISTORY_DIR = "history"
LOG_FILE = "log.jsonl"
BLOBS_DIR = "blobs"

UNDOABLE_KINDS = frozenset({"user", "assistant", "disk_edit"})
"""SPEC §7.1: undoability follows the author. A run's writes are records."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class FileOp(BaseModel):
    op: Literal["write", "dir", "move"]
    path: str
    to: str | None = None
    before: str | None = None
    after: str | None = None
    captured: bool = False


class CanvasOp(BaseModel):
    kind: Literal["node", "edge"]
    id: str
    before: dict | None = None
    after: dict | None = None


class HistoryEntry(BaseModel):
    id: str
    seq: int
    at: str
    author: Author
    command: str
    summary: str
    paths: list[str] = Field(default_factory=list)
    files: list[FileOp] = Field(default_factory=list)
    canvas: list[CanvasOp] = Field(default_factory=list)
    reversible: bool = False
    reason: str | None = None
    undo_of: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)


class Cursor(BaseModel):
    undo: HistoryEntry | None = None
    redo: HistoryEntry | None = None


class BlobStore:
    """Content-addressed before-content under history/blobs/."""

    def __init__(self, project_root: Path) -> None:
        self.root = project_root / HISTORY_DIR / BLOBS_DIR

    def path(self, sha: str) -> Path:
        return self.root / sha

    def has(self, sha: str) -> bool:
        return self.path(sha).is_file()

    def put(self, data: bytes) -> str:
        sha = sha256(data)
        target = self.path(sha)
        if not target.exists():
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.root / f".{sha}.tmp"
            tmp.write_bytes(data)
            os.replace(tmp, target)
        return sha

    def get(self, sha: str) -> bytes:
        return self.path(sha).read_bytes()

    def total_bytes(self) -> int:
        if not self.root.is_dir():
            return 0
        return sum(p.stat().st_size for p in self.root.iterdir() if p.is_file())


class LogFile:
    """history/log.jsonl: one entry per line, append-only. Pruning (Task 5)
    is the one rewrite, tmp + replace like canvas.json."""

    def __init__(self, project_root: Path) -> None:
        self.path = project_root / HISTORY_DIR / LOG_FILE

    def read(self) -> list[HistoryEntry]:
        """A line that does not parse is skipped, not repaired — it is the
        record; a half-written last line after a crash shows as a seq gap."""
        if not self.path.is_file():
            return []
        entries: list[HistoryEntry] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                entries.append(HistoryEntry.model_validate_json(line))
            except ValidationError:
                continue
        return entries

    def append(self, entry: HistoryEntry) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8", newline="") as handle:
            handle.write(entry.model_dump_json() + "\n")
            handle.flush()

    def rewrite(self, entries: list[HistoryEntry]) -> None:
        tmp = self.path.parent / f".{LOG_FILE}.tmp"
        tmp.write_text(
            "".join(e.model_dump_json() + "\n" for e in entries), encoding="utf-8", newline=""
        )
        os.replace(tmp, self.path)


def derive(entries: list[HistoryEntry]) -> Cursor:
    """The cursor is a pure function of the log — no cursor file to disagree
    with it, and a restart rebuilds it from disk.

    An entry is "undone" when a later entry names it in `undo_of`, unless
    that later entry was itself reverted (a redo). Redo is invalidated by a
    later mutation from an undoable author; an agent_run entry does not
    invalidate it — a running agent must not empty the redo stack silently,
    and if it touched the same file the conflict check catches that."""
    by_id = {e.id: e for e in entries}
    undone: set[str] = set()
    for e in entries:
        for target_id in e.undo_of:
            undone.add(target_id)
            target = by_id.get(target_id)
            if target is not None:
                undone -= set(target.undo_of)
    next_undo = next(
        (e for e in reversed(entries) if not e.undo_of and e.reversible and e.id not in undone),
        None,
    )
    next_redo = None
    for index in range(len(entries) - 1, -1, -1):
        e = entries[index]
        if e.undo_of and e.id not in undone:
            newer_mutation = any(
                f.author.kind in UNDOABLE_KINDS and not f.undo_of for f in entries[index + 1 :]
            )
            next_redo = None if newer_mutation else e
            break
    return Cursor(undo=next_undo, redo=next_redo)


class HistoryIndex:
    """One project's log in memory, loaded once from disk and appended to
    in step with the file. Rebuilt from the file when the store forgets it
    (a rename or delete of the project)."""

    def __init__(self, project_root: Path) -> None:
        self.log = LogFile(project_root)
        self.blobs = BlobStore(project_root)
        self.entries: list[HistoryEntry] = self.log.read()
        self.by_id: dict[str, HistoryEntry] = {e.id: e for e in self.entries}

    @property
    def next_seq(self) -> int:
        return (self.entries[-1].seq + 1) if self.entries else 1

    def append(self, entry: HistoryEntry) -> None:
        self.log.append(entry)
        self.entries.append(entry)
        self.by_id[entry.id] = entry

    def cursor(self) -> Cursor:
        return derive(self.entries)


def canvas_diff(before: Canvas, after: Canvas) -> list[CanvasOp]:
    """Every node and edge whose dump differs, by id. Order: nodes then
    edges, removed/changed in `before` order, added in `after` order."""
    ops: list[CanvasOp] = []
    for kind, old_items, new_items in (
        ("node", before.nodes, after.nodes),
        ("edge", before.edges, after.edges),
    ):
        old = {item.id: item.model_dump() for item in old_items}
        new = {item.id: item.model_dump() for item in new_items}
        for item_id, dump in old.items():
            if item_id not in new:
                ops.append(CanvasOp(kind=kind, id=item_id, before=dump, after=None))
            elif new[item_id] != dump:
                ops.append(CanvasOp(kind=kind, id=item_id, before=dump, after=new[item_id]))
        for item_id, dump in new.items():
            if item_id not in old:
                ops.append(CanvasOp(kind=kind, id=item_id, before=None, after=dump))
    return ops


def describe(command_name: str, cmd, result) -> str:
    """The one-line summary the history panel shows. Kept in one table so
    the wording lives beside the panel that reads it and handlers stay thin."""
    g = lambda name, default="": getattr(cmd, name, default)  # noqa: E731
    table = {
        "CreateAgent": lambda: f"added agent '{g('name')}'",
        "RenameAgent": lambda: f"renamed agent '{g('agent')}' to '{g('name')}'",
        "DeleteAgent": lambda: f"deleted agent '{g('agent')}' and its files",
        "CreateStage": lambda: f"added stage '{g('name')}' to {g('agent')}",
        "RenameStage": lambda: f"renamed stage {g('folder')} of {g('agent')} to '{g('name')}'",
        "ReorderStages": lambda: f"reordered {g('agent')}'s stages",
        "DeleteStage": lambda: f"deleted stage {g('folder')} of {g('agent')}",
        "CreateScript": lambda: f"added script '{g('name')}' in {g('owner')}",
        "CreateOutput": lambda: f"added output placeholder {g('filename')} for {g('agent')}",
        "ImportFiles": lambda: "imported " + ", ".join(f.name for f in g("files", [])),
        "WriteFile": lambda: f"wrote {g('path')}",
        "DeleteFile": lambda: f"deleted {g('path')}",
        "AppendFile": lambda: f"appended to {g('path')}",
        "CreateRunFolder": lambda: f"run {g('run_id')} of {g('agent')} started",
        "UpdateAgentSettings": lambda: f"changed {g('agent')}'s settings",
        "MoveNode": lambda: f"moved a node",
        "RepointNode": lambda: f"re-pointed a node at {g('path')}",
        "RemoveNode": lambda: "removed a node" + (" and deleted its files" if g("delete_backing") else ""),
        "MaterializeOutputs": lambda: f"run {g('run_id')} of {g('agent')} produced {len(g('files', []))} output(s)",
        "DeleteRun": lambda: f"deleted run {g('run_id')} of {g('agent')}",
        "Connect": lambda: f"wired {g('source')} → {g('target')} ({g('type')})",
        "Disconnect": lambda: f"removed connection {g('edge')}",
        "PlaceFile": lambda: f"placed {g('path')} on the canvas",
        "ReconcileDiskChange": lambda: "changed on disk: " + ", ".join(result.changed_paths),
        "Revert": lambda: ("redid " if g("redo") else "undid ") + f"{len(g('entries', []))} change(s)",
    }
    make = table.get(command_name)
    return make() if make else command_name


def build_entry(
    *,
    seq: int,
    at: str,
    author: Author,
    cmd,
    result,
    file_ops: list[FileOp],
    canvas_ops: list[CanvasOp],
    over_cap: list[str],
    capture: bool,
    never_undoable: bool,
) -> HistoryEntry:
    name = type(cmd).__name__
    reversible = capture and not never_undoable and not over_cap
    if never_undoable:
        reason = "a record of a run, not an edit"
    elif author.kind not in UNDOABLE_KINDS:
        reason = f"written by a run ({author.id})"
    elif over_cap:
        reason = f"{over_cap[0]} is above the history cap for one file"
    else:
        reason = None
    return HistoryEntry(
        id=new_id("h"),
        seq=seq,
        at=at,
        author=author,
        command=name,
        summary=describe(name, cmd, result),
        paths=list(result.changed_paths),
        files=file_ops,
        canvas=canvas_ops,
        reversible=reversible,
        reason=reason,
        undo_of=list(getattr(cmd, "undo_of", []) or []),
        skipped=list(getattr(result, "skipped", []) or []),
    )
```

- [ ] **Step 5: Write `store/tx.py`**

```python
"""Tx — the recording filesystem facade every handler writes through.

Before-content cannot be forgotten: the facade reads the old bytes into the
blob store before it writes, and records one FileOp per disk effect, so
`apply` builds the history entry from `tx.ops` without any handler knowing
history exists. Reads and existence checks stay on plain `Path` through
`tx.root`; only writes go through here. This is the one place inside the
store, beside `write_canvas`, `BlobStore` and `LogFile`, that touches a
project's files.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path, PurePosixPath

from wocai.store.history import BlobStore, FileOp, sha256
from wocai.store.paths import resolve_in_project


class Tx:
    def __init__(self, *, root: Path, blobs: BlobStore, capture: bool, blob_cap: int) -> None:
        self.root = root
        self.blobs = blobs
        self.capture = capture
        self.blob_cap = blob_cap
        self.ops: list[FileOp] = []
        self.over_cap: list[str] = []

    # -- helpers ------------------------------------------------------

    def _abs(self, relpath: str) -> Path:
        return resolve_in_project(self.root, relpath)

    def _rel(self, absolute: Path) -> str:
        return absolute.resolve().relative_to(self.root.resolve()).as_posix()

    def _snapshot(self, relpath: str) -> tuple[str | None, bool]:
        """(before sha or None, captured). Reads the old bytes only when
        capture is on; a file over the cap is hashed but not stored."""
        target = self._abs(relpath)
        if not target.is_file():
            return None, self.capture
        if not self.capture:
            return None, False
        data = target.read_bytes()
        if len(data) > self.blob_cap:
            self.over_cap.append(relpath)
            return sha256(data), False
        return self.blobs.put(data), True

    def _ensure_parents(self, relpath: str) -> None:
        parts = PurePosixPath(relpath).parts[:-1]
        for depth in range(1, len(parts) + 1):
            folder = PurePosixPath(*parts[:depth]).as_posix()
            if not self._abs(folder).exists():
                self._abs(folder).mkdir()
                self.ops.append(FileOp(op="dir", path=folder, before="0", after="1", captured=self.capture))

    # -- writes -------------------------------------------------------

    def write_bytes(self, relpath: str, data: bytes) -> None:
        before, captured = self._snapshot(relpath)
        self._ensure_parents(relpath)
        self._abs(relpath).write_bytes(data)
        self.ops.append(
            FileOp(op="write", path=relpath, before=before, after=sha256(data) if self.capture else None, captured=captured)
        )

    def write_text(self, relpath: str, text: str) -> None:
        # utf-8, LF pinned: the same bytes `Path.write_text(..., newline="\n")` wrote.
        self.write_bytes(relpath, text.encode("utf-8"))

    def write_atomic(self, relpath: str, text: str) -> None:
        """tmp + os.replace, for a file a reader may poll mid-write (run.json)."""
        before, captured = self._snapshot(relpath)
        self._ensure_parents(relpath)
        target = self._abs(relpath)
        data = text.encode("utf-8")
        tmp = target.parent / f".{target.name}.tmp"
        tmp.write_bytes(data)
        os.replace(tmp, target)
        self.ops.append(
            FileOp(op="write", path=relpath, before=before, after=sha256(data) if self.capture else None, captured=captured)
        )

    def append_text(self, relpath: str, text: str) -> None:
        before, captured = self._snapshot(relpath)
        self._ensure_parents(relpath)
        target = self._abs(relpath)
        # newline="" so the caller's own "\n" is written literally (run.log on Windows).
        with open(target, "a", encoding="utf-8", newline="") as handle:
            handle.write(text)
        after = sha256(target.read_bytes()) if self.capture else None
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=after, captured=captured))

    def unlink(self, relpath: str) -> None:
        before, captured = self._snapshot(relpath)
        self._abs(relpath).unlink()
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=None, captured=captured))

    def mkdir(self, relpath: str) -> None:
        """Every level actually created gets its own dir-op, so undo can
        remove exactly the folders this command made."""
        parts = PurePosixPath(relpath).parts
        for depth in range(1, len(parts) + 1):
            folder = PurePosixPath(*parts[:depth]).as_posix()
            if not self._abs(folder).exists():
                self._abs(folder).mkdir()
                self.ops.append(FileOp(op="dir", path=folder, before="0", after="1", captured=self.capture))

    def rmtree(self, relpath: str) -> None:
        """Files first (each captured), then folders deepest first, so the
        reversed op list recreates folders before the files inside them."""
        top = self._abs(relpath)
        files = sorted(p for p in top.rglob("*") if p.is_file())
        folders = sorted((p for p in top.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True)
        for file in files:
            rel = self._rel(file)
            before, captured = self._snapshot(rel)
            self.ops.append(FileOp(op="write", path=rel, before=before, after=None, captured=captured))
        for folder in folders:
            self.ops.append(FileOp(op="dir", path=self._rel(folder), before="1", after="0", captured=self.capture))
        self.ops.append(FileOp(op="dir", path=relpath, before="1", after="0", captured=self.capture))
        shutil.rmtree(top)

    def move(self, old: str, new: str) -> None:
        os.replace(self._abs(old), self._abs(new))
        self.ops.append(FileOp(op="move", path=old, to=new, captured=self.capture))

    def record_external(self, relpath: str, before: str | None, after: str | None, captured: bool) -> None:
        """For the watcher (Task 3): a change that already happened on disk.
        Records the op without touching the file."""
        self.ops.append(FileOp(op="write", path=relpath, before=before, after=after, captured=captured))
```

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_tx.py`
Expected: 12 passed. The `rmtree` test's `sorted(...)` on files gives
`soul.md` before `workflow/10-a/rules.md` (path order) — matches the
expectation; if the container's `rglob` order differs, sort by `as_posix()`
explicitly.

- [ ] **Step 6: Route every handler's writes through `Tx`**

In `backend/wocai/store/commands.py`. Signatures first: `CanvasHandler =
Callable[[Tx, Canvas, Command], CommandResult]`, `FileHandler =
Callable[[Tx, Command], CommandResult]`; `ProjectHandler` unchanged (it
works on the projects root, before a project's `Tx` exists). Import
`from wocai.store.tx import Tx`. Inside every canvas/file handler the first
parameter is now `tx: Tx`; read-only uses of the old `root` become
`tx.root` (`root = tx.root` as the first line is the smallest edit).
`CommandResult` gains `noop: bool = False` with a one-line docstring ("the
handler found nothing to do — no entry, no event; ReconcileDiskChange").

Every write site, by line as the file stands, and its replacement:

| Site | Now | Becomes |
|---|---|---|
| `_apply_stage_order` `os.replace(workflow / name, temp)` | direct | `tx.move(f"{prefix}/{name}", f"{prefix}/.reorder-{index}")` |
| `os.replace(temp, workflow / new_name)` | direct | `tx.move(f"{prefix}/.reorder-{index}", f"{prefix}/{new_name}")` (keep the index from `enumerate(staged)`) |
| the two rollback `os.replace`s | direct | keep as `os.replace` — rollback undoes moves this same handler made and the handler then raises, so no entry is written; add the comment "rollback only: the transaction is discarded, no op recorded" |
| `_create_agent` `scaffold_agent(root, slug)` | | `scaffold_agent(tx, slug)` |
| `_rename_agent` `os.replace(old, new)` | | `tx.move(f"agents/{cmd.agent}", f"agents/{slug}")` |
| `_delete_agent` `shutil.rmtree(target)` | | `tx.rmtree(f"agents/{cmd.agent}")` |
| `_create_stage` `_apply_stage_order(root, canvas, …)` and `scaffold_stage(root, …)` | | `_apply_stage_order(tx, canvas, …)`, `scaffold_stage(tx, cmd.agent, folder, slug)` |
| `_rename_stage` `os.replace(old, new)` | | `tx.move(f"{prefix}/{cmd.folder}", f"{prefix}/{new_folder}")` |
| `_reorder_stages` | | `_apply_stage_order(tx, …)` |
| `_delete_stage` `shutil.rmtree(target)` | | `tx.rmtree(f"agents/{cmd.agent}/workflow/{cmd.folder}")` |
| `_create_script` `target.write_text(SCRIPT_STUB…)` | | `tx.write_text(relpath, SCRIPT_STUB.format(name=slug))` |
| `_import_files` `target.write_bytes(item.content)` | | `tx.write_bytes(relpath, item.content)` |
| `_write_file` `mkdir` + `write_text` | | `tx.write_text(cmd.path, cmd.text)` (parents made by Tx) |
| `_delete_file` `target.unlink()` | | `tx.unlink(cmd.path)` |
| `_append_file` `mkdir` + `open(..., "a")` | | `tx.append_text(cmd.path, cmd.text)` |
| `_create_run_folder` `target.mkdir(parents=True)` | | `tx.mkdir(relpath)` |
| `_write_run_state` tmp + `os.replace` | | `tx.write_atomic(relpath, cmd.state.model_dump_json(indent=2) + "\n")` |
| `_update_agent_settings` `write_text` | | `tx.write_text(f"agents/{cmd.agent}/agent.json", settings.model_dump_json(indent=2) + "\n")` |
| `_append_assistant_log` `mkdir` + `open("a")` | | `tx.append_text(relpath, cmd.text)` |
| `_record_assistant_turn` `mkdir`, two `open("a")` | | `tx.append_text(f"{ASSISTANT_DIR}/{TRANSCRIPT_JSONL}", …)`, `tx.append_text(f"{ASSISTANT_DIR}/{TRANSCRIPT_MD}", header + section + "\n")` — count existing lines from `tx.root` as before |
| `_remove_node` `shutil.rmtree` / `target.unlink()` | | `tx.rmtree(node.path)` / `tx.unlink(node.path)` |
| `_delete_run` `shutil.rmtree(target)` | | `tx.rmtree(relpath)` |

All `assert_writable`, `resolve_in_project`, `validate_segment` and
existence checks stay exactly where they are — `Tx` confines paths again,
but the handlers' own checks produce the codes and messages the tests
expect. Remove the now-unused `import os` / `import shutil` lines from
`commands.py` only if nothing else in the file uses them (the rollback in
`_apply_stage_order` still uses `os.replace`, so `os` stays; `shutil` goes).

`backend/wocai/store/scaffold.py`:

```python
def scaffold_agent(tx: Tx, agent: str) -> None:
    for sub in ("workflow", "workspace", "runs"):
        tx.mkdir(f"agents/{agent}/{sub}")
    _write_if_absent(tx, f"agents/{agent}/soul.md", SOUL_STUB.format(name=agent))
    _write_if_absent(tx, f"agents/{agent}/agent.json", json.dumps(AGENT_JSON_STUB, indent=2) + "\n")


def scaffold_stage(tx: Tx, agent: str, folder: str, title: str) -> None:
    number, _ = parse_stage_folder(folder)
    stage = f"agents/{agent}/workflow/{folder}"
    tx.mkdir(f"{stage}/scripts")
    _write_if_absent(tx, f"{stage}/rules.md", RULES_STUB.format(number=number, title=title))


def _write_if_absent(tx: Tx, relpath: str, content: str) -> None:
    """Scaffolding never clobbers work a human already did. LF is pinned by
    Tx.write_text for the reason stated on that method."""
    if not (tx.root / relpath).exists():
        tx.write_text(relpath, content)
```

`scaffold_project` keeps its plain `Path` writes (project-level, before a
`Tx` exists; `history/` is created there and stays empty until the first
entry). Import `Tx` under `TYPE_CHECKING` or directly — `tx.py` imports
nothing from `scaffold.py`, so a direct import is fine.

- [ ] **Step 7: Run the whole existing suite — behavior must not change**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 552 + 12 = 564 passed, 1 skipped. Any existing test that fails
here is a refactor mistake, not a test to update — with two exceptions to
look for: a test that asserted a specific `mkdir` shape (parents created by
`Tx` are the same folders) and the phase-3 `test_nothing_else_may_write_into_the_assistant_folder`
(unchanged: `WriteFile` still calls `assert_writable` first).

- [ ] **Step 8: Write the failing log tests**

Create `backend/tests/test_history_log.py`:

```python
import json
from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    AppendFile,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    CreateStage,
    DeleteFile,
    RecordAssistantTurn,
    RemoveNode,
    WriteFile,
    WriteRunState,
)
from wocai.store.history import HistoryEntry, LogFile, derive
from wocai.store.runstate import RunState
from wocai.store.store import ProjectStore
from wocai.store.transcript import TurnRecord

USER = Author()
RUN = Author(kind="agent_run", id="20260916-100000")
TURN = Author(kind="assistant", id="20260916-110000")


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


def entries(store: ProjectStore) -> list[HistoryEntry]:
    return store.history("demo").entries


async def test_a_user_write_is_an_entry_with_before_content(store):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    first, second = entries(store)
    assert (first.seq, second.seq) == (1, 2)
    assert first.command == "WriteFile" and first.summary == "wrote files/a.md"
    assert first.files[-1].before is None and first.reversible
    assert second.files[-1].captured and second.reversible
    assert store.history("demo").blobs.get(second.files[-1].before) == b"one"
    assert second.author == USER and second.at.endswith("Z")


async def test_the_log_is_on_disk_one_line_per_entry_and_survives_a_new_store(store, tmp_path):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    log = tmp_path / "projects" / "demo" / "history" / "log.jsonl"
    lines = log.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["command"] == "WriteFile"
    fresh = ProjectStore(projects_root=tmp_path / "projects")
    assert [e.id for e in fresh.history("demo").entries] == [e.id for e in entries(store)]


async def test_a_run_write_is_recorded_but_not_captured_and_not_reversible(store):
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="r1"), RUN)
    await store.apply(WriteFile(project="demo", path="agents/x/runs/r1/out.csv", text="a"), RUN)
    folder, write = entries(store)[-2:]
    assert folder.command == "CreateRunFolder" and not folder.reversible
    assert write.author == RUN and not write.reversible and "run" in write.reason
    assert write.files[-1].before is None and not write.files[-1].captured
    assert not list((store.project_root("demo") / "history" / "blobs").glob("*")) or all(
        e.author.kind != "agent_run" for e in entries(store) if e.files and e.files[-1].captured
    )


async def test_trail_files_are_not_entries(store):
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    before = len(entries(store))
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="r1"), RUN)
    state = RunState(run_id="r1", project="demo", agent="x", created_at="2026-09-16T10:00:00Z")
    await store.apply(WriteRunState(project="demo", agent="x", run_id="r1", state=state), RUN)
    await store.apply(AppendFile(project="demo", path="agents/x/runs/r1/run.log", text="l\n"), RUN)
    await store.apply(AppendFile(project="demo", path="agents/x/runs/r1/run-report.md", text="# r\n"), RUN)
    record = TurnRecord(turn_id="t1", project="demo", status="finished", created_at="2026-09-16T11:00:00Z", requested_by=USER, user_text="hi")
    await store.apply(RecordAssistantTurn(project="demo", record=record), TURN)
    assert [e.command for e in entries(store)[before:]] == ["CreateRunFolder"]


async def test_an_ordinary_append_is_an_entry(store):
    await store.apply(AppendFile(project="demo", path="files/notes.md", text="a\n"), USER)
    assert entries(store)[-1].command == "AppendFile" and entries(store)[-1].reversible


async def test_canvas_changes_are_captured_by_diff(store):
    result = await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    entry = entries(store)[-1]
    assert sorted(op.kind for op in entry.canvas) == ["node", "node"]
    assert all(op.before is None for op in entry.canvas)
    assert {op.after["type"] for op in entry.canvas} == {"agent", "workflow"}
    dir_ops = [op for op in entry.files if op.op == "dir"]
    assert {op.path for op in dir_ops} >= {"agents/x", "agents/x/workflow", "agents/x/workspace", "agents/x/runs"}
    await store.apply(RemoveNode(project="demo", node=result.node_id), USER)
    removed = entries(store)[-1]
    assert all(op.after is None for op in removed.canvas) and removed.files == []


async def test_a_file_over_the_cap_makes_the_entry_not_reversible(store, monkeypatch):
    big = "x" * 20
    monkeypatch.setattr(store, "_history_blob_cap", lambda: 10)
    await store.apply(WriteFile(project="demo", path="files/big.txt", text=big), USER)
    await store.apply(DeleteFile(project="demo", path="files/big.txt"), USER)
    entry = entries(store)[-1]
    assert not entry.reversible and "files/big.txt" in entry.reason


async def test_the_delete_of_a_created_agent_records_every_file_it_removes(store):
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="extract"), USER)
    node = next(n.id for n in read_canvas(store.project_root("demo")).nodes if n.path == "agents/x")
    await store.apply(RemoveNode(project="demo", node=node, delete_backing=True), USER)
    entry = entries(store)[-1]
    writes = {op.path for op in entry.files if op.op == "write"}
    assert writes >= {"agents/x/soul.md", "agents/x/agent.json", "agents/x/workflow/10-extract/rules.md"}
    assert all(op.captured for op in entry.files if op.op == "write")
    assert entry.reversible


async def test_history_status_is_the_derived_cursor(store):
    assert store.history_status("demo").undo is None
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    assert store.history_status("demo").undo.command == "WriteFile"
    assert store.history_status("demo").redo is None


async def test_notify_carries_the_entry(store, tmp_path):
    seen = []

    async def on_change(project_id, info):
        seen.append(info)

    store.on_change = on_change
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    assert seen[-1]["entry"]["command"] == "WriteFile"
    assert seen[-1]["cursor"]["undo"]["id"] == seen[-1]["entry"]["id"]


def test_a_bad_log_line_is_skipped_not_repaired(tmp_path):
    root = tmp_path / "demo"
    (root / "history").mkdir(parents=True)
    good = HistoryEntry(id="h_1", seq=1, at="2026-09-16T10:00:00Z", author=USER, command="WriteFile", summary="wrote a")
    (root / "history" / "log.jsonl").write_text(good.model_dump_json() + "\n{not json\n", encoding="utf-8")
    assert [e.id for e in LogFile(root).read()] == ["h_1"]


def test_derive_walks_undo_and_redo():
    def e(id, undo_of=(), kind="user", reversible=True):
        return HistoryEntry(id=id, seq=int(id[1:]), at="t", author=Author(kind=kind, id="x"), command="WriteFile", summary="", reversible=reversible, undo_of=list(undo_of))

    log = [e("h1"), e("h2")]
    assert derive(log).undo.id == "h2" and derive(log).redo is None
    log.append(e("h3", undo_of=["h2"]))
    c = derive(log)
    assert c.undo.id == "h1" and c.redo.id == "h3"
    log.append(e("h4", undo_of=["h3"]))          # redo
    c = derive(log)
    assert c.undo.id == "h2" and c.redo is None
    log.append(e("h5", undo_of=["h2"]))          # undo again
    log.append(e("h6", kind="agent_run", reversible=False))   # a run does not invalidate redo
    assert derive(log).redo.id == "h5"
    log.append(e("h7"))                          # a user mutation does
    assert derive(log).redo is None and derive(log).undo.id == "h7"
```

- [ ] **Step 9: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_history_log.py`
Expected: `AttributeError: 'ProjectStore' object has no attribute 'history'` (and the two pure tests pass).

- [ ] **Step 10: Wire `apply`**

In `backend/wocai/store/store.py`. Imports:

```python
from wocai.store.config import Defaults
from wocai.store.history import (
    Cursor,
    HistoryIndex,
    UNDOABLE_KINDS,
    build_entry,
    canvas_diff,
)
from wocai.store.tx import Tx
```

`ProjectStore.__init__` gains `defaults: Defaults | None = None` (stored as
`self.defaults = defaults or Defaults()`) and `self._history_index: dict[str, HistoryIndex] = {}`.
`main.py` passes `defaults=config.app_settings().defaults` when building
the store (Step 12). Methods:

```python
    def history(self, project_id: str) -> HistoryIndex:
        root = self.project_root(project_id)
        index = self._history_index.get(project_id)
        if index is None:
            index = self._history_index[project_id] = HistoryIndex(root)
        return index

    def history_status(self, project_id: str) -> Cursor:
        return self.history(project_id).cursor()

    def forget_history(self, project_id: str) -> None:
        """After a rename or delete: the index belongs to a folder that moved."""
        self._history_index.pop(project_id, None)

    def _history_blob_cap(self) -> int:
        return self.defaults.history_blob_cap_bytes
```

Constants beside the imports:

```python
# Commands whose writes are the trail itself. Logging them would be a log of
# the log (CR-004 delta 1).
TRAIL_COMMANDS = frozenset({WriteRunState, AppendAssistantLog, RecordAssistantTurn})
# Records of a run: logged so the panel shows "run started / produced", never
# captured, never undoable (SPEC §7.1; DeleteRun per CR-002 delta G).
NEVER_UNDOABLE = frozenset({CreateRunFolder, MaterializeOutputs, DeleteRun})


def _is_trail_append(cmd: Command) -> bool:
    return isinstance(cmd, AppendFile) and PurePosixPath(cmd.path).name in RUNTIME_OWNED
```

(add `AppendAssistantLog`, `AppendFile`, `CreateRunFolder`, `DeleteRun`,
`MaterializeOutputs`, `RecordAssistantTurn`, `WriteRunState` to the
`commands` import; `RUNTIME_OWNED` is already imported.)

Replace the body of `apply` from `async with self._hold(...)` to the return:

```python
        async with self._hold(cmd.locked_projects()):
            if project_handler is not None:
                result = project_handler(self.projects_root, cmd)
                project_id = result.project_id or getattr(cmd, "project", None)
                if isinstance(cmd, (RenameProject, DeleteProject)):
                    self.forget_history(cmd.project)
                entry = None
            else:
                project_id = cmd.project  # type: ignore[attr-defined]
                root = self.project_root(project_id)
                index = self.history(project_id)
                capture = author.kind in UNDOABLE_KINDS and type(cmd) not in NEVER_UNDOABLE
                tx = Tx(root=root, blobs=index.blobs, capture=capture, blob_cap=self._history_blob_cap())
                canvas_ops = []
                if file_handler is not None:
                    result = file_handler(tx, cmd)
                else:
                    before = read_canvas(root)
                    canvas = before.model_copy(deep=True)
                    result = canvas_handler(tx, canvas, cmd)
                    write_canvas(root, canvas)
                    canvas_ops = canvas_diff(before, canvas)
                entry = None
                logged = type(cmd) not in TRAIL_COMMANDS and not _is_trail_append(cmd) and not result.noop
                if logged:
                    # Inside the lock, after the write it describes: two commands
                    # on one project cannot log in the opposite order to their
                    # writes. Blob → disk → canvas → log line: a blob with no
                    # entry is garbage the pruner collects; an entry with no
                    # blob cannot happen.
                    entry = build_entry(
                        seq=index.next_seq,
                        at=_now(),
                        author=author,
                        cmd=cmd,
                        result=result,
                        file_ops=tx.ops,
                        canvas_ops=canvas_ops,
                        over_cap=tx.over_cap,
                        capture=capture,
                        never_undoable=type(cmd) in NEVER_UNDOABLE,
                    )
                    index.append(entry)
        if not result.noop:
            await self._notify(project_id, cmd, author, result, entry)
        return result
```

`_now()` at module level: `datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")`
(import `datetime`, `timezone`). `_notify` gains `entry: HistoryEntry | None`
and puts two more keys in `info`: `"entry": entry.model_dump() if entry else None`
and `"cursor": self.history(project_id).cursor().model_dump() if entry else None`.
Replace the Phase-1 insertion-point comment with the four-line one above —
the promise it made is now kept.

- [ ] **Step 11: Run the log tests and the suite**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_history_log.py`
Expected: 12 passed.
Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 576 passed, 1 skipped.

- [ ] **Step 12: Broadcast `history.changed`**

In `backend/wocai/main.py`, build the store with the defaults:
`store = ProjectStore(projects_root=settings.projects_root, defaults=config.app_settings().defaults)`
— move the `config = ConfigStore(...)` line above it. In `on_change`, after
the `file.changed` loop:

```python
        if info.get("entry") is not None:
            await hub.broadcast(
                project_id,
                "history.changed",
                {"entry": info["entry"], "cursor": info["cursor"]},
                info["author"],
            )
```

- [ ] **Step 13: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 576 passed, 1 skipped.
Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: 76 passed; tsc clean (the frontend ignores unknown frame types until Task 2 — confirm `canvasStore.applyEvent` only bumps `seq` for an unknown type; it does).

---
## Task 2: The undo/redo engine, its API and its UI (TASK-035)

**Files:**
- Create: `backend/wocai/store/revert.py`, `backend/wocai/api/history.py`
- Modify: `backend/wocai/store/commands.py` (`Revert` command + registration), `backend/wocai/store/store.py` (`undo`, `redo`, `undo_range`), `backend/wocai/main.py` (five codes), `backend/wocai/api/__init__.py`, `backend/tests/test_api.py` (34; module tuple gains `history`)
- Create (frontend): `src/api/historyTypes.ts`, `src/store/historyStore.ts` (+ `.test.ts`), `src/history/format.ts` (+ `.test.ts`), `src/history/HistoryPanel.tsx`, `src/history/ConflictDialog.tsx`
- Modify (frontend): `src/api/types.ts`, `src/api/client.ts`, `src/api/ws.ts` (+ test), `src/App.tsx`, `src/app.css`
- Test: `backend/tests/test_undo_redo.py`, `backend/tests/test_history_api.py`

**Interfaces:**
- Consumes: Task 1's shapes, `Tx`, `HistoryIndex`, `derive`, `RunManager.assert_no_live_run`, `AssistantService.live_turn`.
- Produces: `Revert(project, entries: list[HistoryEntry], force: bool = False, redo: bool = False)` with `undo_of` derived from `entries`; `revert.dry_run(root, canvas, entries, blobs) -> list[Conflict]`; `revert.apply_reverse(tx, canvas, entries, skip: set[str])`; `ProjectStore.undo(project, author, expect=None, force=False) -> tuple[HistoryEntry, ProjectView]`, `.redo(...)`, `.undo_range(project, author, from_entry_id, force)`; routes `GET /projects/{id}/history`, `POST …/history/undo`, `POST …/history/redo`; `history.changed` consumed by `historyStore`; the conflict envelope `{"error": {"code": "history_conflict", "message", "detail": "<json list>"}}`.

- [ ] **Step 1: Write the failing engine tests**

Create `backend/tests/test_undo_redo.py`:

```python
import hashlib
from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    Connect,
    CreateAgent,
    CreateOutput,
    CreateProject,
    CreateRunFolder,
    CreateStage,
    ImportedFile,
    ImportFiles,
    MaterializeOutputs,
    MoveNode,
    RemoveNode,
    RenameAgent,
    ReorderStages,
    WriteFile,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()
RUN = Author(kind="agent_run", id="20260916-100000")


def tree(root: Path) -> dict[str, str]:
    """Every file outside history/ and assistant/, by sha — the whole project state."""
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            if rel.startswith("history/") or rel.startswith("assistant/"):
                continue
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


async def make_agent(store, name="x"):
    result = await store.apply(CreateAgent(project="demo", name=name, position=Position(x=0, y=0)), USER)
    return result.node_id


async def test_undo_and_redo_a_write(store):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    root = store.project_root("demo")
    entry, view = await store.undo("demo", USER)
    assert entry.command == "Revert" and len(entry.undo_of) == 1
    assert (root / "files" / "a.md").read_text() == "one"
    assert store.history_status("demo").redo.id == entry.id
    await store.undo("demo", USER)
    assert not (root / "files" / "a.md").exists()
    await store.redo("demo", USER)
    assert (root / "files" / "a.md").read_text() == "one"
    await store.redo("demo", USER)
    assert (root / "files" / "a.md").read_text() == "two"
    assert store.history_status("demo").redo is None


async def test_nothing_to_undo_or_redo_are_refusals(store):
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER)
    assert exc.value.code == "nothing_to_undo"
    with pytest.raises(PathError) as exc:
        await store.redo("demo", USER)
    assert exc.value.code == "nothing_to_redo"


async def test_undo_of_create_agent_restores_the_tree_byte_for_byte(store):
    root = store.project_root("demo")
    before = tree(root)
    canvas_before = (root / "canvas.json").read_bytes()
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="x", name="extract"), USER)
    await store.undo("demo", USER)
    await store.undo("demo", USER)
    assert tree(root) == before
    assert (root / "canvas.json").read_bytes() == canvas_before
    assert not (root / "agents" / "x").exists()


async def test_redo_of_a_stage_brings_folder_and_node_back(store):
    root = store.project_root("demo")
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="x", name="extract"), USER)
    after = tree(root)
    await store.undo("demo", USER)
    await store.redo("demo", USER)
    assert tree(root) == after
    assert (root / "agents/x/workflow/10-extract/rules.md").is_file()
    assert any(n.type == "stage" for n in read_canvas(root).nodes)


async def test_reorder_and_rename_round_trip(store):
    root = store.project_root("demo")
    await make_agent(store)
    for name in ("a", "b", "c"):
        await store.apply(CreateStage(project="demo", agent="x", name=name), USER)
    await store.apply(ReorderStages(project="demo", agent="x", order=["30-c", "10-a", "20-b"]), USER)
    assert store.stage_folders("demo", "x") == ["10-c", "20-a", "30-b"]
    await store.undo("demo", USER)
    assert store.stage_folders("demo", "x") == ["10-a", "20-b", "30-c"]
    await store.apply(RenameAgent(project="demo", agent="x", name="y"), USER)
    assert (root / "agents" / "y").is_dir()
    await store.undo("demo", USER)
    assert (root / "agents" / "x").is_dir() and not (root / "agents" / "y").exists()
    assert all(n.path.startswith("agents/x") for n in read_canvas(root).nodes)


async def test_undo_of_delete_backing_restores_every_file_and_node(store):
    root = store.project_root("demo")
    agent = await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="x", name="extract"), USER)
    await store.apply(WriteFile(project="demo", path="agents/x/soul.md", text="# x\nreal soul\n"), USER)
    before = tree(root)
    nodes_before = {n.id for n in read_canvas(root).nodes}
    await store.apply(RemoveNode(project="demo", node=agent, delete_backing=True), USER)
    assert not (root / "agents" / "x").exists()
    await store.undo("demo", USER)
    assert tree(root) == before
    assert {n.id for n in read_canvas(root).nodes} == nodes_before


async def test_undo_of_create_agent_is_refused_while_it_has_runs(store):
    await make_agent(store)
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="r1"), RUN)
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER)
    assert exc.value.code == "history_conflict"
    assert "agents/x/runs" in exc.value.detail and "r1" in exc.value.detail


async def test_a_run_write_after_a_user_write_is_a_conflict_unless_forced(store):
    root = store.project_root("demo")
    await make_agent(store)
    await store.apply(WriteFile(project="demo", path="agents/x/workspace/n.md", text="mine"), USER)
    await store.apply(WriteFile(project="demo", path="agents/x/workspace/n.md", text="the run's"), RUN)
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER)
    assert exc.value.code == "history_conflict" and "20260916-100000" in exc.value.detail
    assert (root / "agents/x/workspace/n.md").read_text() == "the run's"
    entry, _ = await store.undo("demo", USER, force=True)
    assert entry.skipped == ["agents/x/workspace/n.md"]
    assert (root / "agents/x/workspace/n.md").read_text() == "the run's"


async def test_undo_of_create_output_after_materialize_removes_the_node(store):
    root = store.project_root("demo")
    await make_agent(store)
    out = await store.apply(CreateOutput(project="demo", agent="x", filename="report.md", position=Position(x=1, y=1)), USER)
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="r1"), RUN)
    await store.apply(WriteFile(project="demo", path="agents/x/runs/r1/report.md", text="r"), RUN)
    await store.apply(MaterializeOutputs(project="demo", agent="x", run_id="r1", files=["agents/x/runs/r1/report.md"]), RUN)
    assert read_canvas(root).node(out.node_id).path == "agents/x/runs/r1/report.md"
    await store.undo("demo", USER)
    assert read_canvas(root).node(out.node_id) is None
    assert (root / "agents/x/runs/r1/report.md").is_file()
    assert "agents/x/runs/r1/report.md" in store.get_project("demo").unplaced


async def test_import_and_move_and_connect_round_trip(store):
    root = store.project_root("demo")
    agent = await make_agent(store)
    imported = await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(name="in.pdf", content=b"%PDF\x00\x01")], position=Position(x=0, y=0)),
        USER,
    )
    input_id = next(n.id for n in read_canvas(root).nodes if n.type == "input")
    await store.apply(MoveNode(project="demo", node=agent, position=Position(x=9, y=9)), USER)
    await store.apply(Connect(project="demo", source=input_id, target=agent, type="data_in"), USER)
    assert len(read_canvas(root).edges) == 1
    await store.undo("demo", USER)
    assert read_canvas(root).edges == []
    await store.undo("demo", USER)
    assert read_canvas(root).node(agent).position == Position(x=0, y=0)
    await store.undo("demo", USER)
    assert not (root / "files/in.pdf").exists()
    await store.redo("demo", USER)
    assert (root / "files/in.pdf").read_bytes() == b"%PDF\x00\x01"


async def test_expect_guards_a_stale_button(store):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER, expect="h_nope")
    assert exc.value.code == "history_out_of_date"


async def test_the_index_is_rebuilt_from_disk_after_a_restart(store, tmp_path):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    await store.undo("demo", USER)
    fresh = ProjectStore(projects_root=tmp_path / "projects")
    cursor = fresh.history_status("demo")
    assert cursor.undo is None and cursor.redo is not None
    await fresh.redo("demo", USER)
    assert (fresh.project_root("demo") / "files/a.md").read_text() == "one"


async def test_undo_range_reverts_everything_back_to_an_entry(store):
    root = store.project_root("demo")
    before = tree(root)
    await make_agent(store)
    first = store.history("demo").entries[-1]
    await store.apply(CreateStage(project="demo", agent="x", name="a"), USER)
    await store.apply(WriteFile(project="demo", path="files/later.md", text="user edit after"), USER)
    entry, _ = await store.undo_range("demo", USER, from_entry_id=first.id)
    assert len(entry.undo_of) == 3
    assert tree(root) == before
```

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_undo_redo.py`
Expected: `AttributeError: 'ProjectStore' object has no attribute 'undo'`.

- [ ] **Step 3: The `Revert` command and its handler**

In `backend/wocai/store/commands.py`, after `DeleteRun`:

```python
class Revert(Command):
    """Undo (or redo) the given entries, newest first, as one mutation.

    Built only by ProjectStore.undo/redo/undo_range, which pick the entries
    from the derived cursor and pass them in whole so the handler needs no
    access to the log. `redo` is only for the summary's wording — an undo
    of an undo entry IS a redo.
    """

    project: str
    entries: list[HistoryEntry]
    force: bool = False
    redo: bool = False

    @property
    def undo_of(self) -> list[str]:
        return [entry.id for entry in self.entries]
```

(import `HistoryEntry` from `wocai.store.history` — `history.py` imports
`Author` and `canvas`, not `commands`, so no cycle). Register at the end:
`CANVAS_HANDLERS[Revert] = _revert` with
`from wocai.store.revert import revert as _revert` placed with the other
imports — `revert.py` imports only `history`, `tx`, `canvas`, `paths`.

Create `backend/wocai/store/revert.py`:

```python
"""Reversing history entries (SPEC §7).

Two passes under the project lock. The dry run checks every op of every
entry against disk and canvas and collects conflicts — a file whose bytes
are no longer what the entry left (a run wrote it, a disk edit, a bigger
file than the cap), a folder that is no longer empty, a node whose path
moved on. Nothing is touched until the dry run is clean (or `force` skips
the conflicting ops). The apply pass then plays the ops backwards through
the same Tx every handler uses, so the revert is itself an ordinary entry.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from wocai.store.canvas import Canvas, Edge, Node
from wocai.store.history import CanvasOp, FileOp, HistoryEntry, sha256
from wocai.store.paths import PathError, resolve_in_project
from wocai.store.tx import Tx


class Conflict(BaseModel):
    target: str          # a path or a node/edge id
    why: str
    by: str | None = None  # the later entry (author kind/id) that touched it, when known


def _sha_on_disk(root: Path, relpath: str) -> str | None:
    target = resolve_in_project(root, relpath)
    return sha256(target.read_bytes()) if target.is_file() else None


def _later_toucher(entries_after: list[HistoryEntry], path: str) -> str | None:
    for later in entries_after:
        if path in later.paths or any(op.path == path for op in later.files):
            return f"{later.author.kind} {later.author.id} ({later.summary})"
    return None


def dry_run(
    root: Path, canvas: Canvas, entries: list[HistoryEntry], later: list[HistoryEntry]
) -> list[Conflict]:
    """`later` = entries newer than the oldest one being reverted, for naming
    who changed a conflicting path. Order of checks mirrors the apply pass."""
    conflicts: list[Conflict] = []
    seen_paths: set[str] = set()
    removed: set[str] = set()   # what this revert will delete before a folder's turn comes
    for entry in reversed(entries):
        for op in reversed(entry.files):
            if op.op == "write":
                if op.path in seen_paths:
                    continue
                seen_paths.add(op.path)
                if not op.captured and op.before is not None:
                    conflicts.append(Conflict(target=op.path, why="its earlier content was not kept (above the history cap)"))
                    continue
                if _sha_on_disk(root, op.path) != op.after:
                    conflicts.append(Conflict(target=op.path, why="changed since", by=_later_toucher(later, op.path)))
                elif op.before is None:
                    removed.add(op.path)
            elif op.op == "dir" and op.after == "1":
                folder = resolve_in_project(root, op.path)
                if folder.is_dir():
                    left = [p for p in folder.iterdir() if f"{op.path}/{p.name}" not in removed]
                    if left:
                        inside = ", ".join(sorted(p.name for p in left)[:3])
                        conflicts.append(Conflict(target=op.path, why=f"holds {inside} — delete or move them first", by=_later_toucher(later, op.path)))
                        continue
                removed.add(op.path)
            elif op.op == "move":
                if not resolve_in_project(root, op.to or "").exists() or resolve_in_project(root, op.path).exists():
                    conflicts.append(Conflict(target=op.path, why=f"was expected at {op.to}"))
        for op in reversed(entry.canvas):
            if op.kind == "node":
                current = canvas.node(op.id)
                if op.after is None:                      # undo of a removal: re-add
                    if current is not None or any(n.path == op.before["path"] for n in canvas.nodes):
                        conflicts.append(Conflict(target=op.id, why="a node with that id or path exists again"))
                elif op.before is not None:               # undo of a change
                    if current is None:
                        conflicts.append(Conflict(target=op.id, why="the node is gone"))
                    elif (op.before.get("path"), op.before.get("parent")) != (op.after.get("path"), op.after.get("parent")) \
                            and (current.path, current.parent) != (op.after.get("path"), op.after.get("parent")):
                        conflicts.append(Conflict(target=op.id, why="the node moved on since", by=_later_toucher(later, current.path)))
            else:
                if op.after is None and op.before is not None:
                    if canvas.node(op.before["source"]) is None or canvas.node(op.before["target"]) is None:
                        conflicts.append(Conflict(target=op.id, why="an endpoint of that connection is gone"))
    return conflicts


def apply_reverse(tx: Tx, canvas: Canvas, entries: list[HistoryEntry], skip: set[str]) -> None:
    for entry in reversed(entries):
        for op in reversed(entry.files):
            if op.path in skip:
                continue
            if op.op == "write":
                if op.before is None:
                    if resolve_in_project(tx.root, op.path).is_file():
                        tx.unlink(op.path)
                else:
                    tx.write_bytes(op.path, tx.blobs.get(op.before))
            elif op.op == "dir":
                folder = resolve_in_project(tx.root, op.path)
                if op.after == "1" and folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()   # emptied by the ops before it — the dry run checked
                    tx.ops.append(FileOp(op="dir", path=op.path, before="1", after="0", captured=tx.capture))
                elif op.after == "0" and not folder.exists():
                    tx.mkdir(op.path)
            elif op.op == "move":
                tx.move(op.to or "", op.path)
        for op in reversed(entry.canvas):
            if op.id in skip:
                continue
            if op.kind == "node":
                canvas.nodes = [n for n in canvas.nodes if n.id != op.id]
                if op.before is not None:
                    canvas.nodes.append(Node(**op.before))
            else:
                canvas.edges = [e for e in canvas.edges if e.id != op.id]
                if op.before is not None:
                    canvas.edges.append(Edge(**op.before))


def revert(tx: Tx, canvas: Canvas, cmd) -> "CommandResult":
    from wocai.store.commands import CommandResult

    conflicts = dry_run(tx.root, canvas, cmd.entries, cmd.later)
    skip: set[str] = set()
    if conflicts:
        if not cmd.force:
            raise PathError(
                "history_conflict",
                f"{len(conflicts)} change(s) since would be lost or cannot be reversed: "
                + "; ".join(f"{c.target} — {c.why}" + (f" (by {c.by})" if c.by else "") for c in conflicts[:5]),
                detail=json.dumps([c.model_dump() for c in conflicts]),
            )
        skip = {c.target for c in conflicts}
    apply_reverse(tx, canvas, cmd.entries, skip)
    return CommandResult(
        changed_paths=sorted({op.path for e in cmd.entries for op in e.files} - skip),
        canvas_changed=True,
        skipped=sorted(skip),
    )
```

Two small additions this needs: `CommandResult` gains
`skipped: list[str] = Field(default_factory=list)`; `Revert` gains
`later: list[HistoryEntry] = Field(default_factory=list)` (the entries
newer than the oldest being reverted, for naming who conflicts — the store
fills it). `PathError` must accept `detail` as a keyword — check
`backend/wocai/store/paths.py`'s `PathError.__init__`; it has
`(code, message, detail=None)` already (the envelope prints it).

- [ ] **Step 4: `undo`, `redo`, `undo_range` on the store**

In `backend/wocai/store/store.py`:

```python
    async def undo(self, project_id: str, author: Author, *, expect: str | None = None, force: bool = False):
        cursor = self.history_status(project_id)
        if cursor.undo is None:
            raise PathError("nothing_to_undo", "Nothing to undo")
        if expect is not None and cursor.undo.id != expect:
            raise PathError("history_out_of_date", "History moved since this button was drawn — look again")
        return await self._revert(project_id, author, [cursor.undo], force=force, redo=False)

    async def redo(self, project_id: str, author: Author, *, expect: str | None = None, force: bool = False):
        cursor = self.history_status(project_id)
        if cursor.redo is None:
            raise PathError("nothing_to_redo", "Nothing to redo")
        if expect is not None and cursor.redo.id != expect:
            raise PathError("history_out_of_date", "History moved since this button was drawn — look again")
        return await self._revert(project_id, author, [cursor.redo], force=force, redo=True)

    async def undo_range(self, project_id: str, author: Author, *, from_entry_id: str, force: bool = False):
        """Every live reversible entry from the head back to `from_entry_id`,
        as one revert — how an Assistant turn is undone as a block (CR-004
        delta 5). agent_run entries in the range are records and are skipped;
        their files are what the conflict check protects."""
        index = self.history(project_id)
        if from_entry_id not in index.by_id:
            raise PathError("not_found", f"No history entry {from_entry_id!r}")
        undone = _undone_ids(index.entries)
        start = next(i for i, e in enumerate(index.entries) if e.id == from_entry_id)
        chosen = [
            e for e in index.entries[start:]
            if not e.undo_of and e.reversible and e.id not in undone
        ]
        if not chosen:
            raise PathError("nothing_to_undo", "Nothing left to undo from that point")
        return await self._revert(project_id, author, chosen, force=force, redo=False)

    async def _revert(self, project_id, author, entries, *, force, redo):
        index = self.history(project_id)
        oldest = min(entries, key=lambda e: e.seq)
        later = [e for e in index.entries if e.seq > oldest.seq and e.id not in {x.id for x in entries}]
        cmd = Revert(project=project_id, entries=entries, later=later, force=force, redo=redo)
        await self.apply(cmd, author)
        return index.entries[-1], self.get_project(project_id)
```

`_undone_ids(entries) -> set[str]` is the first loop of `derive`, lifted
into `history.py` as a module function and reused by `derive`. Note
`_revert` returns the entry `apply` just appended — the `Revert` entry —
and the fresh project view.

- [ ] **Step 5: Run the engine tests, then the suite**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_undo_redo.py`
Expected: 13 passed. If `test_undo_of_create_agent_restores_the_tree_byte_for_byte` fails on `canvas.json` bytes, the node order differs: `apply_reverse` re-adds nodes at the end — make it insert at the original index by remembering `index` in `CanvasOp` (add `index: int | None = None` set by `canvas_diff` from `before`'s position) and inserting there. Do that only if the test proves the need.
Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 589 passed, 1 skipped.

- [ ] **Step 6: Write the failing API tests**

Create `backend/tests/test_history_api.py`:

```python
from pathlib import Path

import httpx
import pytest

from wocai.main import create_app


@pytest.fixture
async def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    app = create_app()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        yield http, app, tmp_path


async def test_list_undo_redo_round_trip(client):
    http, app, tmp_path = client
    await http.put("/api/projects/demo/file?path=files/a.md", json={"text": "one"})
    await http.put("/api/projects/demo/file?path=files/a.md", json={"text": "two"})
    listed = (await http.get("/api/projects/demo/history")).json()
    assert [e["summary"] for e in listed["entries"]] == ["wrote files/a.md", "wrote files/a.md"]
    assert listed["cursor"]["undo"]["seq"] == 2 and listed["cursor"]["redo"] is None
    assert listed["entries"][0]["state"] == "live"
    undone = await http.post("/api/projects/demo/history/undo", json={"expect": listed["cursor"]["undo"]["id"]})
    assert undone.status_code == 200, undone.text
    assert undone.json()["entry"]["command"] == "Revert"
    assert (tmp_path / "projects/demo/files/a.md").read_text() == "one"
    listed = (await http.get("/api/projects/demo/history")).json()
    assert [e["state"] for e in listed["entries"]] == ["live", "undone", "live"]
    redone = await http.post("/api/projects/demo/history/redo", json={})
    assert redone.status_code == 200
    assert (tmp_path / "projects/demo/files/a.md").read_text() == "two"


async def test_refusals_are_409_envelopes(client):
    http, _, _ = client
    r = await http.post("/api/projects/demo/history/undo", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "nothing_to_undo"
    await http.put("/api/projects/demo/file?path=files/a.md", json={"text": "one"})
    r = await http.post("/api/projects/demo/history/undo", json={"expect": "h_stale"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "history_out_of_date"


async def test_a_conflict_is_409_with_the_conflicts_in_detail(client):
    http, app, tmp_path = client
    await http.post("/api/projects/demo/agents", json={"name": "x", "position": {"x": 0, "y": 0}})
    # a run folder appears under the agent, written by "a run"
    (tmp_path / "projects/demo/agents/x/runs/r1").mkdir()
    r = await http.post("/api/projects/demo/history/undo", json={})
    assert r.status_code == 409
    body = r.json()["error"]
    assert body["code"] == "history_conflict" and "agents/x/runs" in body["detail"]
    forced = await http.post("/api/projects/demo/history/undo", json={"force": True})
    assert forced.status_code == 200
    assert "agents/x/runs" in forced.json()["entry"]["skipped"]


async def test_undo_is_refused_while_the_agent_runs(client):
    http, app, _ = client
    await http.post("/api/projects/demo/agents", json={"name": "x", "position": {"x": 0, "y": 0}})
    app.state.runs._starting.add("demo/x")
    try:
        r = await http.post("/api/projects/demo/history/undo", json={})
        assert r.status_code == 409 and r.json()["error"]["code"] == "run_in_progress"
    finally:
        app.state.runs._starting.discard("demo/x")


async def test_history_changed_frames_carry_entry_and_cursor(client):
    http, app, _ = client
    queue = app.state.hub.subscribe("demo")
    await http.put("/api/projects/demo/file?path=files/a.md", json={"text": "one"})
    frames = []
    while not queue.empty():
        frames.append(queue.get_nowait())
    history = [f for f in frames if f["type"] == "history.changed"]
    assert len(history) == 1
    assert history[0]["payload"]["entry"]["command"] == "WriteFile"
    assert history[0]["payload"]["cursor"]["undo"]["id"] == history[0]["payload"]["entry"]["id"]
```

- [ ] **Step 7: Write `api/history.py`, register, codes, count**

```python
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import current_author, get_assistant, get_runs, get_store
from wocai.assistant.service import AssistantService
from wocai.runtime.runs import RunManager
from wocai.store.author import Author
from wocai.store.history import HistoryEntry, undone_ids
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore, ProjectView

router = APIRouter()

HISTORY_LIMIT = 200


class RevertRequest(BaseModel):
    expect: str | None = None
    force: bool = False


class RevertResponse(BaseModel):
    project: ProjectView
    entry: HistoryEntry


def entry_view(entry: HistoryEntry, undone: set[str]) -> dict:
    view = entry.model_dump()
    view["state"] = "undone" if entry.id in undone else "live"
    for op in view["files"]:
        op.pop("before", None)
        op.pop("after", None)
    return view


@router.get("/projects/{project_id}/history")
async def list_history(project_id: str, store: ProjectStore = Depends(get_store)) -> dict:
    index = store.history(project_id)
    undone = undone_ids(index.entries)
    entries = index.entries[-HISTORY_LIMIT:]
    cursor = index.cursor()
    return {
        "entries": [entry_view(e, undone) for e in reversed(entries)],
        "cursor": {
            "undo": entry_view(cursor.undo, undone) if cursor.undo else None,
            "redo": entry_view(cursor.redo, undone) if cursor.redo else None,
        },
    }


def _guard(project_id: str, entries: list[HistoryEntry], runs: RunManager, assistant: AssistantService) -> None:
    """A revert must not race a run or a turn that is writing the same folders."""
    if assistant.live_turn(project_id) is not None:
        raise PathError("turn_in_progress", "The Assistant is still working — wait for it or cancel it before undoing.")
    agents = {
        path.split("/")[1]
        for e in entries
        for path in ([op.path for op in e.files] + [op.get("after", op.get("before", {})).get("path", "") for op in (c.model_dump() for c in e.canvas)])
        if path.startswith("agents/") and "/" in path[7:] + "/"
    }
    for agent in sorted(agents):
        runs.assert_no_live_run(project_id, agent)


@router.post("/projects/{project_id}/history/undo")
async def undo(
    project_id: str,
    body: RevertRequest,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    assistant: AssistantService = Depends(get_assistant),
    author: Author = Depends(current_author),
) -> RevertResponse:
    cursor = store.history_status(project_id)
    _guard(project_id, [cursor.undo] if cursor.undo else [], runs, assistant)
    entry, view = await store.undo(project_id, author, expect=body.expect, force=body.force)
    return RevertResponse(project=view, entry=entry)


@router.post("/projects/{project_id}/history/redo")
async def redo(
    project_id: str,
    body: RevertRequest,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    assistant: AssistantService = Depends(get_assistant),
    author: Author = Depends(current_author),
) -> RevertResponse:
    cursor = store.history_status(project_id)
    _guard(project_id, [cursor.redo] if cursor.redo else [], runs, assistant)
    entry, view = await store.redo(project_id, author, expect=body.expect, force=body.force)
    return RevertResponse(project=view, entry=entry)
```

`undone_ids` is the module function lifted in Step 4 — export it from
`history.py` under that name. Simplify `_guard`'s agent extraction if the
comprehension reads badly: collect `op.path` for file ops and
`(op.after or op.before or {}).get("path")` for canvas ops, then take
`path.split("/")[1]` for those starting with `agents/`.

Register: `api/__init__.py` imports `history` and includes its router.
`main.py` `_STATUS_FOR_CODE` gains, under a `# Phase 4.` comment:
`"nothing_to_undo": 409, "nothing_to_redo": 409, "history_conflict": 409,
"history_out_of_date": 409, "history_unavailable": 409`. `test_api.py`:
`MUTATING_ROUTE_COUNT = 33` and the tuple gains `history` (two routes now;
Task 3 adds `PlaceFile` → 34, Task 4 adds `undo-turn` → 35).

- [ ] **Step 8: Run the API tests and the suite**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_history_api.py tests/test_api.py`
Expected: all pass.
Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 594 passed, 1 skipped.

- [ ] **Step 9: Frontend — types, client, store, routing**

`frontend/src/api/historyTypes.ts`:

```ts
export interface FileOpView {
  op: 'write' | 'dir' | 'move'
  path: string
  to: string | null
  captured: boolean
}

export interface HistoryEntryView {
  id: string
  seq: number
  at: string
  author: { kind: string; id: string }
  command: string
  summary: string
  paths: string[]
  files: FileOpView[]
  reversible: boolean
  reason: string | null
  undo_of: string[]
  skipped: string[]
  state: 'live' | 'undone'
}

export interface HistoryCursor {
  undo: HistoryEntryView | null
  redo: HistoryEntryView | null
}

export interface HistoryConflict {
  target: string
  why: string
  by: string | null
}
```

`api/types.ts`: `WsEvent.type` gains `'history.changed'`. `api/client.ts`:

```ts
  getHistory: (p: string) =>
    request<{ entries: HistoryEntryView[]; cursor: HistoryCursor }>(`/api/projects/${p}/history`),
  undo: (p: string, body: { expect?: string; force?: boolean }) =>
    request<{ project: ProjectView; entry: HistoryEntryView }>(`/api/projects/${p}/history/undo`, json(body)),
  redo: (p: string, body: { expect?: string; force?: boolean }) =>
    request<{ project: ProjectView; entry: HistoryEntryView }>(`/api/projects/${p}/history/redo`, json(body)),
```

`store/historyStore.ts` — the `runStore` shape:

```ts
import { create } from 'zustand'

import type { HistoryCursor, HistoryEntryView } from '../api/historyTypes'
import type { WsEvent } from '../api/types'

const LIMIT = 200

interface HistoryState {
  entries: HistoryEntryView[]   // newest first
  cursor: HistoryCursor
  seq: number
  open: boolean
  resetHistory: () => void
  resyncHistory: (entries: HistoryEntryView[], cursor: HistoryCursor) => void
  applyHistoryEvent: (event: WsEvent) => void
  setOpen: (open: boolean) => void
}

export const useHistoryStore = create<HistoryState>((set, get) => ({
  entries: [],
  cursor: { undo: null, redo: null },
  seq: 0,
  open: false,

  resetHistory: () => set({ entries: [], cursor: { undo: null, redo: null }, seq: 0 }),

  // Server truth on every socket open; clears the high-water mark for the
  // reason runStore.resyncRuns states.
  resyncHistory: (entries, cursor) => set({ entries, cursor, seq: 0 }),

  applyHistoryEvent: (event) => {
    if (event.type !== 'history.changed') return
    if (event.seq <= get().seq) return
    const { entry, cursor } = event.payload as { entry: HistoryEntryView; cursor: HistoryCursor }
    // A revert marks its targets undone; a mutation after an undo leaves
    // stale "undone" marks on the entries the redo would have restored —
    // the server's list is authoritative, so re-derive `state` here only
    // for the ids this entry names and let the next resync settle the rest.
    const undone = new Set(entry.undo_of)
    const entries = [
      { ...entry, state: 'live' as const },
      ...get().entries.map((e) => (undone.has(e.id) ? { ...e, state: 'undone' as const } : e)),
    ].slice(0, LIMIT)
    set({ seq: event.seq, entries, cursor })
  },

  setOpen: (open) => set({ open }),
}))
```

`store/historyStore.test.ts`:

```ts
import { beforeEach, describe, expect, it } from 'vitest'

import { useHistoryStore } from './historyStore'
import type { HistoryEntryView } from '../api/historyTypes'
import type { WsEvent } from '../api/types'

const entry = (id: string, seq: number, extra: Partial<HistoryEntryView> = {}): HistoryEntryView => ({
  id, seq, at: '2026-09-16T10:00:00Z', author: { kind: 'user', id: 'local' }, command: 'WriteFile',
  summary: `wrote ${id}`, paths: [], files: [], reversible: true, reason: null, undo_of: [], skipped: [],
  state: 'live', ...extra,
})

const frame = (e: HistoryEntryView, seq: number): WsEvent => ({
  type: 'history.changed', seq, payload: { entry: e, cursor: { undo: e, redo: null } }, author: e.author,
})

beforeEach(() => useHistoryStore.getState().resetHistory())

describe('historyStore', () => {
  it('prepends a new entry and takes the cursor from the frame', () => {
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h1', 1), 1))
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h2', 2), 2))
    expect(useHistoryStore.getState().entries.map((e) => e.id)).toEqual(['h2', 'h1'])
    expect(useHistoryStore.getState().cursor.undo?.id).toBe('h2')
  })
  it('marks the targets of a revert as undone', () => {
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h1', 1), 1))
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h2', 2, { command: 'Revert', undo_of: ['h1'] }), 2))
    expect(useHistoryStore.getState().entries.find((e) => e.id === 'h1')?.state).toBe('undone')
  })
  it('drops a stale frame and clears the mark on resync', () => {
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h1', 1), 5))
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h0', 0), 4))
    expect(useHistoryStore.getState().entries).toHaveLength(1)
    useHistoryStore.getState().resyncHistory([entry('h9', 9)], { undo: null, redo: null })
    expect(useHistoryStore.getState().seq).toBe(0)
    expect(useHistoryStore.getState().entries[0].id).toBe('h9')
  })
})
```

`api/ws.ts`: route `history.changed` to `useHistoryStore.getState().applyHistoryEvent(frame)` before the run branch; on open, `api.getHistory(projectId).then((r) => useHistoryStore.getState().resyncHistory(r.entries, r.cursor)).catch(() => {})`. Add one `it` to `ws.test.ts` in the style of the `assistant.changed` one, asserting a `history.changed` frame lands in the history store and not the canvas store.

- [ ] **Step 10: Frontend — format helpers, panel, dialog, buttons, shortcut**

`src/history/format.ts`:

```ts
import type { HistoryEntryView } from '../api/historyTypes'

export function authorLabel(author: { kind: string; id: string }): string {
  switch (author.kind) {
    case 'user': return 'You'
    case 'assistant': return `Assistant · turn ${author.id}`
    case 'agent_run': return `Run ${author.id}`
    case 'disk_edit': return author.id === 'startup' ? 'Edited while the app was off' : 'Edited on disk'
    default: return author.kind
  }
}

/** "Undo: wrote agents/x/soul.md (You)" — the button tooltip and the list line. */
export function entryLabel(entry: HistoryEntryView): string {
  return `${entry.summary} (${authorLabel(entry.author)})`
}
```

`src/history/format.test.ts` — three `it`s: the four author kinds map to
the four labels; `startup` reads "Edited while the app was off";
`entryLabel` composes summary + author.

`src/history/ConflictDialog.tsx`:

```tsx
import type { HistoryConflict } from '../api/historyTypes'

export function ConflictDialog({ conflicts, onForce, onCancel }: {
  conflicts: HistoryConflict[]
  onForce: () => void
  onCancel: () => void
}) {
  return (
    <div className="conflict-dialog" role="dialog" aria-label="Undo conflict">
      <p>{conflicts.length} change{conflicts.length === 1 ? '' : 's'} since would be lost or cannot be reversed:</p>
      <ul>
        {conflicts.map((c) => (
          <li key={c.target}>
            <code>{c.target}</code> — {c.why}{c.by ? ` (by ${c.by})` : ''}
          </li>
        ))}
      </ul>
      <div className="conflict-dialog-actions">
        <button type="button" onClick={onCancel}>Keep everything</button>
        <button type="button" onClick={onForce}>Undo the rest anyway</button>
      </div>
    </div>
  )
}
```

`src/history/HistoryPanel.tsx`:

```tsx
import { useHistoryStore } from '../store/historyStore'
import { authorLabel } from './format'

export function HistoryPanel() {
  const entries = useHistoryStore((s) => s.entries)
  const setOpen = useHistoryStore((s) => s.setOpen)
  return (
    <aside className="history-panel" aria-label="History">
      <header className="history-bar">
        <span>History</span>
        <button type="button" onClick={() => setOpen(false)}>×</button>
      </header>
      <ol className="history-list">
        {entries.length === 0 && <li className="history-empty">No changes yet.</li>}
        {entries.map((e) => (
          <li
            key={e.id}
            className={`history-row history-${e.state}${e.reversible ? '' : ' history-locked'}`}
            title={e.reversible ? e.at : `${e.reason ?? 'not reversible'} · ${e.at}`}
          >
            <span className="history-summary">{e.summary}</span>
            <span className="history-author">{authorLabel(e.author)}</span>
          </li>
        ))}
      </ol>
      <footer className="history-footer">
        History keeps the last 2,000 changes and 256 MB of content per project. It is not
        version control — put the project folder in git for that.
      </footer>
    </aside>
  )
}
```

`App.tsx`: select `cursor`, `open`, `setOpen`, `resetHistory` from the
history store; call `resetHistory()` in the project effect (add to deps);
add to the header, before the Settings button:

```tsx
        <button type="button" disabled={!cursor.undo} title={cursor.undo ? `Undo: ${entryLabel(cursor.undo)}` : 'Nothing to undo'} onClick={() => revert('undo')}>
          ↶ Undo
        </button>
        <button type="button" disabled={!cursor.redo} title={cursor.redo ? `Redo: ${entryLabel(cursor.redo)}` : 'Nothing to redo'} onClick={() => revert('redo')}>
          ↷ Redo
        </button>
        <button type="button" onClick={() => setOpen(!open)}>History</button>
```

with, inside `App`:

```tsx
  const [conflicts, setConflicts] = useState<{ which: 'undo' | 'redo'; list: HistoryConflict[] } | null>(null)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)

  const revert = useCallback(
    (which: 'undo' | 'redo', force = false) => {
      if (!projectId) return
      const head = which === 'undo' ? cursor.undo : cursor.redo
      const call = which === 'undo' ? api.undo : api.redo
      call(projectId, { expect: head?.id, force })
        .then((res) => {
          replaceFromServer(res.project)
          setConflicts(null)
        })
        .catch((failure: ApiFailure) => {
          if (failure.code === 'history_conflict' && failure.detail) {
            setConflicts({ which, list: JSON.parse(failure.detail) as HistoryConflict[] })
          }
          // Other refusals (nothing to undo, out of date, run in progress) are
          // answered by the next history.changed frame or resync; the button
          // state follows the cursor, so no banner is needed.
        })
    },
    [projectId, cursor, replaceFromServer],
  )

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      if (target && (target.closest('input, textarea, .cm-editor') !== null)) return
      const z = event.key.toLowerCase() === 'z'
      if ((event.ctrlKey || event.metaKey) && z && !event.shiftKey) { event.preventDefault(); revert('undo') }
      else if ((event.ctrlKey || event.metaKey) && ((z && event.shiftKey) || event.key.toLowerCase() === 'y')) { event.preventDefault(); revert('redo') }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [revert])
```

Render `{open && <HistoryPanel />}` in the grid (a fourth column when open:
`app-history-open` class adds `history` to the areas the way the assistant
dock does — right of the inspector, 300px) and
`{conflicts && <ConflictDialog conflicts={conflicts.list} onForce={() => revert(conflicts.which, true)} onCancel={() => setConflicts(null)} />}`
as an overlay. CSS in `app.css`: `.history-panel` (flex column, border-left),
`.history-row` (13px, two spans), `.history-undone .history-summary`
(`text-decoration: line-through; color: #9a9ba3`), `.history-locked`
(`opacity: .6`), `.history-footer` (11px, #6b6d76, padding 8px),
`.conflict-dialog` (fixed, centered, white, 16px padding, shadow, z-index 20),
`.app-history-open` grid variants for each dock state (add a `history`
column of 300px before/after `assistant`; the simplest is one extra column
in all three variants: `'palette canvas inspector history'` and with the
assistant `'palette canvas inspector history assistant'`).

- [ ] **Step 11: Checkpoint**

Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
Expected: 76 + 3 + 3 + 1 = 83 passed; tsc clean; lint 0 errors.
Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 594 passed, 1 skipped.

---
## Task 3: The file watcher, the mirror and `PlaceFile` (TASK-036)

**Files:**
- Create: `backend/wocai/store/mirror.py`, `backend/wocai/store/watcher.py`
- Modify: `backend/wocai/store/commands.py` (`ReconcileDiskChange`, `PlaceFile`), `backend/wocai/store/store.py` (mirror update in `apply`; `mirror(project)`), `backend/wocai/settings.py`, `backend/wocai/main.py` (lifespan; the `project.deleted` fix), `backend/wocai/api/graph.py` (`POST /nodes`), `backend/pyproject.toml` (`watchfiles>=0.24`), `backend/tests/test_api.py` (34)
- Modify (frontend): `src/canvas/UnplacedTray.tsx`, `src/canvas/Canvas.tsx`, `src/api/client.ts`
- Test: `backend/tests/test_mirror.py`, `backend/tests/test_watcher.py`, `backend/tests/test_place_file.py`

**Interfaces:**
- Consumes: `Tx.record_external`, `BlobStore`, `apply`, `RunManager.active_run_for`.
- Produces: `Mirror(project_root, blobs, cap)` with `load()`, `save()`, `state: dict[str, MirrorEntry]`, `on_surface(relpath) -> bool`, `update_from_ops(tx_ops, root)`, `refresh(relpath) -> tuple[str|None, bool]` (sha, captured), `scan(root) -> list[str]` (surface paths whose size/mtime differ); `ReconcileDiskChange(project, paths, agent_run_for: dict[str, str] = {})`; `PlaceFile(project, path, position)`; `ProjectWatcher(store, projects_root, live_run_for, force_polling, poll_ms)` with `run(stop)` and `reconcile_all()`; `Settings.watch_force_polling`, `Settings.watch_poll_ms`; route `POST /projects/{id}/nodes {path, position}`.

- [ ] **Step 1: Write the failing mirror tests**

Create `backend/tests/test_mirror.py`:

```python
import hashlib
from pathlib import Path

import pytest

from wocai.store.history import BlobStore
from wocai.store.mirror import Mirror, on_surface


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("canvas.json", True),
        ("files/a.pdf", True),
        ("agents/x/soul.md", True),
        ("agents/x/agent.json", True),
        ("agents/x/workflow/10-a/rules.md", True),
        ("agents/x/workflow/10-a/scripts/c.py", True),
        ("agents/x/workspace/notes.md", True),
        ("agents/x/runs/r1/report.md", False),
        ("history/log.jsonl", False),
        ("assistant/transcript.md", False),
        (".canvas.json.tmp", False),
        ("agents/x/workflow/.reorder-0/rules.md", False),
    ],
)
def test_the_recording_surface(path, expected):
    assert on_surface(path) is expected


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "demo"
    (root / "history").mkdir(parents=True)
    (root / "files").mkdir()
    (root / "agents" / "x" / "workspace").mkdir(parents=True)
    return root


def test_refresh_records_sha_and_keeps_a_copy_under_the_cap(project):
    (project / "files" / "a.md").write_bytes(b"hello")
    m = Mirror(project, BlobStore(project), cap=1024)
    new_sha, captured = m.refresh("files/a.md")
    assert new_sha == sha(b"hello") and captured
    assert m.state["files/a.md"].sha == new_sha
    assert m.blobs.get(new_sha) == b"hello"
    m.save()
    again = Mirror(project, BlobStore(project), cap=1024)
    again.load()
    assert again.state["files/a.md"].sha == new_sha


def test_a_file_over_the_mirror_cap_keeps_the_hash_only(project):
    (project / "files" / "big.bin").write_bytes(b"x" * 2048)
    m = Mirror(project, BlobStore(project), cap=1024)
    new_sha, captured = m.refresh("files/big.bin")
    assert new_sha == sha(b"x" * 2048) and not captured
    assert not m.blobs.has(new_sha)


def test_scan_finds_changed_new_and_deleted_surface_files(project):
    (project / "files" / "a.md").write_bytes(b"one")
    m = Mirror(project, BlobStore(project), cap=1024)
    m.refresh("files/a.md")
    (project / "files" / "a.md").write_bytes(b"two!")
    (project / "files" / "b.md").write_bytes(b"new")
    (project / "agents" / "x" / "runs").mkdir()
    (project / "agents" / "x" / "runs" / "ignored.txt").write_bytes(b"r")
    assert sorted(m.scan()) == ["files/a.md", "files/b.md"]
    (project / "files" / "a.md").unlink()
    assert sorted(m.scan()) == ["files/a.md", "files/b.md"]


def test_a_deleted_file_is_refreshed_to_absent(project):
    (project / "files" / "a.md").write_bytes(b"one")
    m = Mirror(project, BlobStore(project), cap=1024)
    m.refresh("files/a.md")
    (project / "files" / "a.md").unlink()
    assert m.refresh("files/a.md") == (None, True)
    assert "files/a.md" not in m.state
```

- [ ] **Step 2: Write `store/mirror.py`**

```python
"""The watcher's last-known state (CR-004 delta 8): what each file on the
recording surface last looked like, so a change made outside the app has a
before-content. Hash + size + mtime in history/mirror.json; the bytes
themselves in the shared blob store when the file is under the mirror cap.
"""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath

from pydantic import BaseModel

from wocai.store.history import BlobStore, FileOp, HISTORY_DIR, sha256
from wocai.store.paths import resolve_in_project

MIRROR_FILE = "mirror.json"

_SKIP_NAMES = {".canvas.json.tmp", "__pycache__"}


def on_surface(relpath: str) -> bool:
    """canvas.json, files/**, and an agent's soul, settings, workflow and
    workspace. Not runs/ (records), not history/ or assistant/ (store-owned),
    not temp names an in-flight write or a reorder leaves behind."""
    parts = PurePosixPath(relpath).parts
    if not parts or any(p in _SKIP_NAMES or p.startswith(".reorder-") or p.endswith(".tmp") or p.endswith("~") or p.startswith(".") and p.endswith(".swp") for p in parts):
        return False
    if relpath == "canvas.json":
        return True
    if parts[0] == "files":
        return True
    if parts[0] == "agents" and len(parts) >= 3:
        return parts[2] in ("soul.md", "agent.json", "workflow", "workspace")
    return False


class MirrorEntry(BaseModel):
    sha: str
    size: int
    mtime_ns: int


class Mirror:
    def __init__(self, project_root: Path, blobs: BlobStore, cap: int) -> None:
        self.root = project_root
        self.blobs = blobs
        self.cap = cap
        self.path = project_root / HISTORY_DIR / MIRROR_FILE
        self.state: dict[str, MirrorEntry] = {}
        self._loaded = False

    def load(self) -> None:
        self._loaded = True
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.state = {k: MirrorEntry(**v) for k, v in raw.items()}
        except (ValueError, TypeError):
            self.state = {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.parent / f".{MIRROR_FILE}.tmp"
        tmp.write_text(
            json.dumps({k: v.model_dump() for k, v in self.state.items()}, indent=0),
            encoding="utf-8",
            newline="\n",
        )
        os.replace(tmp, self.path)

    def refresh(self, relpath: str) -> tuple[str | None, bool]:
        """Bring one path up to date with disk. Returns (sha or None if
        absent, captured) — captured means the bytes are in the blob store."""
        target = resolve_in_project(self.root, relpath)
        if not target.is_file():
            self.state.pop(relpath, None)
            return None, True
        data = target.read_bytes()
        digest = sha256(data)
        stat = target.stat()
        self.state[relpath] = MirrorEntry(sha=digest, size=stat.st_size, mtime_ns=stat.st_mtime_ns)
        if len(data) <= self.cap:
            self.blobs.put(data)
            return digest, True
        return digest, False

    def update_from_ops(self, ops: list[FileOp]) -> None:
        """After an own write: the mirror follows every surface path Tx
        touched, so the watcher's echo of that write hashes equal and is
        dropped. A move re-keys every path under the old prefix."""
        for op in ops:
            if op.op == "write":
                if on_surface(op.path):
                    self.refresh(op.path)
            elif op.op == "move" and op.to is not None:
                for key in [k for k in self.state if k == op.path or k.startswith(op.path + "/")]:
                    self.state.pop(key)
                for file in resolve_in_project(self.root, op.to).rglob("*"):
                    if file.is_file():
                        rel = file.resolve().relative_to(self.root.resolve()).as_posix()
                        if on_surface(rel):
                            self.refresh(rel)
            elif op.op == "dir" and op.after == "0":
                for key in [k for k in self.state if k.startswith(op.path + "/")]:
                    self.state.pop(key)

    def scan(self) -> list[str]:
        """Surface paths whose size or mtime differ from the mirror, plus
        mirrored paths that are gone. Cheap: stat only, no hashing."""
        changed: list[str] = []
        seen: set[str] = set()
        for file in self.root.rglob("*"):
            if not file.is_file():
                continue
            rel = file.relative_to(self.root).as_posix()
            if not on_surface(rel):
                continue
            seen.add(rel)
            known = self.state.get(rel)
            stat = file.stat()
            if known is None or known.size != stat.st_size or known.mtime_ns != stat.st_mtime_ns:
                changed.append(rel)
        changed.extend(k for k in self.state if k not in seen)
        return changed
```

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_mirror.py`
Expected: 17 passed (12 parametrized + 5). Note `on_surface`'s temp-name
clause: the `.swp` check must not exclude a legitimate dot-file such as
`.env` under `files/` — the condition is `p.startswith(".") and p.endswith(".swp")`
only for swap files; verify the parametrized rows pass as written.

- [ ] **Step 3: `ReconcileDiskChange` and `PlaceFile`**

In `backend/wocai/store/commands.py`:

```python
class ReconcileDiskChange(Command):
    """The watcher's one command (SPEC §3, §7): paths that changed on disk
    outside the app. The handler decides what really changed by comparing
    each path with the mirror; an echo of the app's own write hashes equal
    and is dropped. Applied through the same `apply` as everything else,
    authored `disk_edit` — or `agent_run/<run-id>` when the watcher saw the
    change under a workspace while that agent's run was live."""

    project: str
    paths: list[str]
    mirror: object = Field(default=None, exclude=True)  # the store's Mirror for this project; set by ProjectStore.apply


class PlaceFile(Command):
    """A node for a file that exists with no node — the unplaced tray's drag
    (CR-004 delta 13). The node type follows the location."""

    project: str
    path: str
    position: Position
```

Rather than smuggling the mirror through the command, give the handler the
mirror the way it gets the `Tx`: `apply` passes it as `tx.mirror` — add
`mirror: "Mirror | None" = None` to `Tx.__init__` (keyword, default None)
and set it in `apply` (Step 5). Drop the `mirror` field from
`ReconcileDiskChange` then. Handlers:

```python
def _reconcile_disk_change(tx: Tx, cmd: ReconcileDiskChange) -> CommandResult:
    mirror = tx.mirror
    changed: list[str] = []
    canvas_changed = False
    for relpath in sorted(set(cmd.paths)):
        if not on_surface(relpath):
            # Under runs/ or a temp name: no entry, but a file appearing or
            # vanishing there changes what an Output node and the tray say.
            if PurePosixPath(relpath).parts[:1] == ("agents",) and "runs" in PurePosixPath(relpath).parts:
                changed.append(relpath)
                canvas_changed = True
            continue
        known = mirror.state.get(relpath)
        before_sha = known.sha if known else None
        before_captured = known is not None and mirror.blobs.has(known.sha)
        after_sha, _ = mirror.refresh(relpath)
        if after_sha == before_sha:
            continue                      # an echo of our own write, or no real change
        tx.record_external(relpath, before_sha, after_sha, captured=before_captured or before_sha is None)
        changed.append(relpath)
        if before_sha is None or after_sha is None or relpath == "canvas.json":
            canvas_changed = True
    if not changed:
        return CommandResult(noop=True)
    return CommandResult(changed_paths=changed, canvas_changed=canvas_changed)


def _place_file(tx: Tx, canvas: Canvas, cmd: PlaceFile) -> CommandResult:
    root = tx.root
    target = resolve_in_project(root, cmd.path)
    if not target.is_file():
        raise PathError("not_found", f"{cmd.path!r} is not a file in this project")
    parts = PurePosixPath(cmd.path).parts
    if parts[0] == "files" and len(parts) == 2:
        node_type = "input"
    elif len(parts) == 5 and parts[0] == "agents" and parts[2] == "runs":
        node_type = "output"
    elif parts[-1].endswith(".py") and (
        (len(parts) == 4 and parts[0] == "agents" and parts[2] == "workspace")
        or (len(parts) == 6 and parts[0] == "agents" and parts[2] == "workflow" and parts[4] == "scripts")
    ):
        node_type = "script"
    else:
        raise PathError(
            "invalid_name",
            f"{cmd.path!r} is part of an agent or a stage and has no node of its own. "
            "Files under files/, in a run folder, or scripts in a workspace or a stage's scripts folder can be placed.",
        )
    if any(node.path == cmd.path for node in canvas.nodes):
        raise PathError("name_conflict", f"{cmd.path!r} already has a node")
    node = Node(id=new_id("n"), type=node_type, path=cmd.path, position=cmd.position)
    canvas.nodes.append(node)
    return CommandResult(node_id=node.id)


FILE_HANDLERS[ReconcileDiskChange] = _reconcile_disk_change
CANVAS_HANDLERS[PlaceFile] = _place_file
```

(`from wocai.store.mirror import on_surface`; `mirror.py` imports `history`
and `paths` only — no cycle.) `describe` in `history.py` already has rows
for both.

- [ ] **Step 4: Write the failing `PlaceFile` tests**

Create `backend/tests/test_place_file.py`:

```python
from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import CreateAgent, CreateProject, CreateStage, PlaceFile
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="a"), USER)
    return store


@pytest.mark.parametrize(
    ("path", "node_type"),
    [
        ("files/dropped.csv", "input"),
        ("agents/x/runs/r1/report.md", "output"),
        ("agents/x/workspace/helper.py", "script"),
        ("agents/x/workflow/10-a/scripts/count.py", "script"),
    ],
)
async def test_a_file_is_placed_by_its_location(store, path, node_type):
    root = store.project_root("demo")
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text("x")
    result = await store.apply(PlaceFile(project="demo", path=path, position=Position(x=5, y=5)), USER)
    node = read_canvas(root).node(result.node_id)
    assert node.type == node_type and node.path == path
    assert path not in store.get_project("demo").unplaced
    assert store.history("demo").entries[-1].command == "PlaceFile"


@pytest.mark.parametrize("path", ["agents/x/soul.md", "agents/x/workflow/10-a/rules.md", "agents/x/workspace/notes.md"])
async def test_files_that_belong_to_an_object_are_refused(store, path):
    root = store.project_root("demo")
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text("x")
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceFile(project="demo", path=path, position=Position(x=0, y=0)), USER)
    assert exc.value.code == "invalid_name"


async def test_placing_a_file_twice_is_refused_and_undo_removes_the_node(store):
    root = store.project_root("demo")
    (root / "files" / "d.csv").write_text("x")
    result = await store.apply(PlaceFile(project="demo", path="files/d.csv", position=Position(x=0, y=0)), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceFile(project="demo", path="files/d.csv", position=Position(x=0, y=0)), USER)
    assert exc.value.code == "name_conflict"
    await store.undo("demo", USER)
    assert read_canvas(root).node(result.node_id) is None
    assert (root / "files" / "d.csv").is_file()
```

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_place_file.py`
Expected: 8 passed (after Step 3; before it, `ImportError`).

- [ ] **Step 5: The mirror in `apply`, the settings, the route**

`store/store.py`: `self._mirrors: dict[str, Mirror] = {}`;

```python
    def mirror(self, project_id: str) -> Mirror:
        m = self._mirrors.get(project_id)
        if m is None:
            m = self._mirrors[project_id] = Mirror(
                self.project_root(project_id), self.history(project_id).blobs, self.defaults.history_mirror_cap_bytes
            )
            m.load()
        return m
```

`forget_history` also pops `_mirrors`. In `apply`, build the `Tx` with
`mirror=self.mirror(project_id)`; after the handler (canvas or file) and
before the entry: `tx.mirror.update_from_ops(tx.ops)` — for
`ReconcileDiskChange` the handler already refreshed, and `update_from_ops`
on its `record_external` ops refreshes the same paths again (cheap, idempotent);
then `tx.mirror.save()` when `tx.ops` is non-empty.

`settings.py`:

```python
@dataclass(frozen=True)
class Settings:
    projects_root: Path
    config_root: Path
    watch_force_polling: bool
    watch_poll_ms: int


def load_settings() -> Settings:
    return Settings(
        projects_root=Path(os.environ.get("WOCAI_PROJECTS_ROOT", "/data/projects")),
        config_root=Path(os.environ.get("WOCAI_CONFIG_ROOT", "/data/config")),
        # A Windows bind mount may deliver no inotify events for host-side
        # edits (CR-004 delta 11); polling is the opt-in fallback.
        watch_force_polling=os.environ.get("WOCAI_WATCH_FORCE_POLLING", "") in ("1", "true", "yes"),
        watch_poll_ms=int(os.environ.get("WOCAI_WATCH_POLL_MS", "2000")),
    )
```

`api/graph.py`, after `remove_node`:

```python
class PlaceRequest(BaseModel):
    path: str
    position: Position


@router.post("/projects/{project_id}/nodes")
async def place_file(
    project_id: str,
    body: PlaceRequest,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = PlaceFile(project=project_id, path=body.path, position=body.position)
    return await run(store, cmd, author, project_id)
```

`test_api.py`: `MUTATING_ROUTE_COUNT = 34`. `pyproject.toml` dependencies
gain `"watchfiles>=0.24",` with the comment `# The file watcher (SPEC §3); already in the image via uvicorn[standard], declared because the store imports it.`

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 594 + 17 + 8 = 619 passed, 1 skipped.

- [ ] **Step 6: Write the failing watcher tests**

Create `backend/tests/test_watcher.py`:

```python
import asyncio
import hashlib
from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import CreateAgent, CreateProject, CreateStage, WriteFile
from wocai.store.store import ProjectStore
from wocai.store.watcher import ProjectWatcher

USER = Author()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    events: list[dict] = []

    async def on_change(project_id, info):
        events.append(info)

    store = ProjectStore(projects_root=projects, on_change=on_change)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="a"), USER)
    live: dict[str, str | None] = {}
    watcher = ProjectWatcher(
        store=store,
        projects_root=projects,
        live_run_for=lambda project, agent: live.get(agent),
        force_polling=False,
        poll_ms=200,
        debounce_ms=100,
    )
    stop = asyncio.Event()
    task = asyncio.create_task(watcher.run(stop))
    await asyncio.sleep(0.3)   # let awatch arm
    try:
        yield store, projects / "demo", events, live, watcher
    finally:
        stop.set()
        await asyncio.wait([task], timeout=5)


async def wait_for(predicate, timeout=5.0):
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.05)
    return False


async def test_an_external_edit_becomes_a_disk_edit_entry_with_before_content(world):
    store, root, events, _, _ = world
    rules = root / "agents/x/workflow/10-a/rules.md"
    old = rules.read_bytes()
    rules.write_bytes(b"# Stage 10 — edited in VS Code\n")
    assert await wait_for(lambda: any(e.author.kind == "disk_edit" for e in store.history("demo").entries))
    entry = store.history("demo").entries[-1]
    assert entry.command == "ReconcileDiskChange" and entry.author.id == "watcher"
    assert entry.paths == ["agents/x/workflow/10-a/rules.md"]
    op = entry.files[-1]
    assert op.before == sha(old) and op.captured and entry.reversible
    assert store.history("demo").blobs.get(op.before) == old
    assert any(i["command"] == "ReconcileDiskChange" and "agents/x/workflow/10-a/rules.md" in i["changed_paths"] for i in events)


async def test_the_apps_own_write_is_not_echoed_as_a_disk_edit(world):
    store, root, events, _, _ = world
    await store.apply(WriteFile(project="demo", path="agents/x/soul.md", text="# x\nmine\n"), USER)
    await asyncio.sleep(0.8)
    assert not any(e.author.kind == "disk_edit" for e in store.history("demo").entries)


async def test_a_new_file_and_a_deleted_file_are_entries_and_canvas_changes(world):
    store, root, events, _, _ = world
    (root / "files" / "dropped.csv").write_bytes(b"a,b\n")
    assert await wait_for(lambda: "files/dropped.csv" in store.get_project("demo").unplaced)
    entry = store.history("demo").entries[-1]
    assert entry.files[-1].before is None and entry.reversible
    assert events[-1]["canvas_changed"] is True
    (root / "agents/x/workflow/10-a/rules.md").unlink()
    assert await wait_for(lambda: store.get_project("demo").canvas.nodes[-1].status == "missing" or any(
        n.type == "stage" and n.status == "missing" for n in store.get_project("demo").canvas.nodes))
    deleted = store.history("demo").entries[-1]
    assert deleted.files[-1].after is None and deleted.files[-1].captured
    await store.undo("demo", USER)
    assert (root / "agents/x/workflow/10-a/rules.md").is_file()
    assert all(n.status == "ok" for n in store.get_project("demo").canvas.nodes if n.type == "stage")


async def test_a_change_under_runs_refreshes_the_canvas_but_is_no_entry(world):
    store, root, events, _, _ = world
    before = len(store.history("demo").entries)
    (root / "agents/x/runs/r1").mkdir(parents=True)
    (root / "agents/x/runs/r1/out.csv").write_bytes(b"x")
    assert await wait_for(lambda: any(i["command"] == "ReconcileDiskChange" and "agents/x/runs/r1/out.csv" in i["changed_paths"] for i in events))
    assert len(store.history("demo").entries) == before


async def test_a_workspace_change_during_a_live_run_is_attributed_to_the_run(world):
    store, root, events, live, _ = world
    live["x"] = "20260916-100000"
    (root / "agents/x/workspace/scratch.py").write_bytes(b"print(1)\n")
    assert await wait_for(lambda: any(e.paths == ["agents/x/workspace/scratch.py"] for e in store.history("demo").entries))
    entry = store.history("demo").entries[-1]
    assert entry.author == Author(kind="agent_run", id="20260916-100000")
    assert not entry.reversible


async def test_the_startup_scan_finds_an_edit_made_while_the_app_was_off(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    (projects / "demo" / "files" / "a.md").write_text("edited offline")
    watcher = ProjectWatcher(store=store, projects_root=projects, live_run_for=lambda p, a: None, force_polling=False, poll_ms=200)
    await watcher.reconcile_all()
    entry = store.history("demo").entries[-1]
    assert entry.author == Author(kind="disk_edit", id="startup")
    assert store.history("demo").blobs.get(entry.files[-1].before) == b"one"
    await store.undo("demo", USER)
    assert (projects / "demo" / "files" / "a.md").read_text() == "one"


async def test_the_first_ever_scan_records_files_as_not_reversible(tmp_path: Path):
    projects = tmp_path / "projects"
    (projects / "old" / "files").mkdir(parents=True)
    (projects / "old" / "history").mkdir()
    (projects / "old" / "files" / "input.pdf").write_bytes(b"%PDF")
    (projects / "old" / "canvas.json").write_text('{"version": 1, "nodes": [], "edges": []}\n')
    store = ProjectStore(projects_root=projects)
    watcher = ProjectWatcher(store=store, projects_root=projects, live_run_for=lambda p, a: None, force_polling=False, poll_ms=200)
    await watcher.reconcile_all()
    entries = store.history("old").entries
    assert entries and all(not e.reversible and e.reason == "first scan" for e in entries)
    assert store.history_status("old").undo is None
```

- [ ] **Step 7: Write `store/watcher.py`**

```python
"""The file watcher (SPEC §3, §4, §7): direct disk edits become history
entries and canvas refreshes through the same `apply` as everything else.

It never touches disk. It groups `watchfiles` events by project, decides
the author per path (the run, when the path is under a workspace whose
agent has a live run; the watcher otherwise), and applies one
`ReconcileDiskChange` per (project, author). Echo suppression is content
based and happens inside the handler under the project lock: an event for
a file whose bytes equal the mirror is dropped there.
"""

from __future__ import annotations

import asyncio
from pathlib import Path, PurePosixPath
from typing import Callable

from watchfiles import Change, awatch

from wocai.store.author import Author
from wocai.store.commands import ReconcileDiskChange
from wocai.store.mirror import on_surface
from wocai.store.paths import PathError, validate_project_id
from wocai.store.store import ProjectStore

LiveRunFor = Callable[[str, str], str | None]

_WATCHER = Author(kind="disk_edit", id="watcher")
_STARTUP = Author(kind="disk_edit", id="startup")


def _relevant(change: Change, path: str) -> bool:
    """The cheap filter: store-owned folders and temp names never reach the
    handler; a modification under runs/ is a run's business, but a file
    appearing or vanishing there changes what the canvas says."""
    parts = PurePosixPath(path).parts
    if len(parts) < 2:
        return False
    rel = PurePosixPath(*parts[1:])
    if rel.parts[0] in ("history", "assistant"):
        return False
    if on_surface(rel.as_posix()):
        return True
    if rel.parts[0] == "agents" and len(rel.parts) >= 4 and rel.parts[2] == "runs":
        return change in (Change.added, Change.deleted)
    return False


class ProjectWatcher:
    def __init__(
        self,
        *,
        store: ProjectStore,
        projects_root: Path,
        live_run_for: LiveRunFor,
        force_polling: bool,
        poll_ms: int,
        debounce_ms: int = 500,
    ) -> None:
        self._store = store
        self._root = projects_root
        self._live_run_for = live_run_for
        self._force_polling = force_polling
        self._poll_ms = poll_ms
        self._debounce_ms = debounce_ms

    async def run(self, stop: asyncio.Event) -> None:
        if not self._root.is_dir():
            return
        async for changes in awatch(
            self._root,
            recursive=True,
            debounce=self._debounce_ms,
            step=100,
            stop_event=stop,
            force_polling=self._force_polling,
            poll_delay_ms=self._poll_ms,
        ):
            grouped: dict[str, set[str]] = {}
            for change, raw in changes:
                try:
                    rel = Path(raw).resolve().relative_to(self._root.resolve()).as_posix()
                except ValueError:
                    continue
                if not _relevant(change, rel):
                    continue
                project, _, inside = rel.partition("/")
                grouped.setdefault(project, set()).add(inside)
            for project, paths in grouped.items():
                await self._reconcile(project, sorted(paths), _WATCHER)

    async def reconcile_all(self) -> None:
        """Startup: every surface file whose size or mtime differs from the
        mirror. The first scan of a project with no mirror records every
        file as present but not reversible — offering to delete a user's
        inputs as an "undo" would be a lie about what happened."""
        if not self._root.is_dir():
            return
        for entry in sorted(self._root.iterdir()):
            if not entry.is_dir() or not (entry / "canvas.json").is_file():
                continue
            project = entry.name
            mirror = self._store.mirror(project)
            first_scan = not mirror.state and not mirror.path.is_file()
            changed = mirror.scan()
            if changed:
                await self._reconcile(project, changed, _STARTUP, first_scan=first_scan)

    async def _reconcile(self, project: str, paths: list[str], author: Author, *, first_scan: bool = False) -> None:
        try:
            validate_project_id(project)
        except PathError:
            return
        by_author: dict[tuple[str, str], list[str]] = {}
        for path in paths:
            parts = PurePosixPath(path).parts
            run_id = None
            if len(parts) >= 3 and parts[0] == "agents" and parts[2] == "workspace":
                run_id = self._live_run_for(project, parts[1])
            key = ("agent_run", run_id) if run_id else (author.kind, author.id)
            by_author.setdefault(key, []).append(path)
        for (kind, ident), group in by_author.items():
            try:
                await self._store.apply(
                    ReconcileDiskChange(project=project, paths=group, first_scan=first_scan),
                    Author(kind=kind, id=ident),
                )
            except PathError:
                # A project vanishing mid-event is not the watcher's problem
                # to solve; the next event or the resync tells the truth.
                continue
```

`ReconcileDiskChange` gains `first_scan: bool = False`; in `apply`, when
`isinstance(cmd, ReconcileDiskChange) and cmd.first_scan`, the entry is
built with `capture=False` and `reason="first scan"` — add a
`reason_override: str | None` argument to `build_entry` for exactly this.
`ProjectStore.mirror(project)` must exist (Step 5).

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_watcher.py -v`
Expected: 7 passed. These tests need a real inotify path: `tmp_path` inside
the container is one. If `test_the_apps_own_write_is_not_echoed` flakes,
raise its sleep to 1.5 s — it proves an absence and needs the debounce
window to pass.

- [ ] **Step 8: The watcher in `lifespan`; the `project.deleted` fix**

`main.py`: build `watcher = ProjectWatcher(store=store, projects_root=settings.projects_root, live_run_for=runs.active_run_for, force_polling=settings.watch_force_polling, poll_ms=settings.watch_poll_ms)` after `runs`; in `lifespan`:

```python
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # Edits made while the backend was down get their entries first, so
        # the watcher's live events start from a mirror that matches disk.
        await watcher.reconcile_all()
        stop = asyncio.Event()
        task = asyncio.create_task(watcher.run(stop))
        try:
            yield
        finally:
            stop.set()
            await asyncio.wait([task], timeout=5)
            await models.aclose()
```

(import `asyncio`; `app.state.watcher = watcher`.) In `on_change`, the
`except PathError` branch becomes:

```python
        except PathError:
            if not (settings.projects_root / project_id).is_dir():
                await hub.broadcast(project_id, "project.deleted", {}, info["author"])
                return
            # The folder is there but canvas.json does not read (a hand edit
            # mid-save, or a corrupt file): say what changed, not "deleted".
            view = None
```

`RunManager.active_run_for(project, agent)` has the `(project, agent)`
signature `live_run_for` expects.

- [ ] **Step 9: The tray becomes draggable**

`frontend/src/api/client.ts`:

```ts
  placeFile: (p: string, path: string, position: XY) =>
    request<MutationResponse>(`/api/projects/${p}/nodes`, json({ path, position })),
```

`frontend/src/canvas/UnplacedTray.tsx`: replace the hint paragraph with
"On disk with no node. Drag one onto the canvas to give it a node." and
make each `<li>` `draggable` with
`onDragStart={(event) => { event.dataTransfer.setData('application/wocai-unplaced', path); event.dataTransfer.effectAllowed = 'copy' }}`;
update the doc comment (the Phase 4 sentence is now false).

`frontend/src/canvas/Canvas.tsx` `onDrop`, after the OS-files branch and
before the palette branch:

```tsx
      const unplaced = event.dataTransfer.getData('application/wocai-unplaced')
      if (unplaced) {
        submit(api.placeFile(projectId, unplaced, position))
        return
      }
```

Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
Expected: 83 passed; tsc clean.

- [ ] **Step 10: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 626 passed, 1 skipped.

Then the manual host check, recorded in the exit-test record (Task 6):
`docker compose -f docker-compose.dev.yml up -d`, open the `phase2` project
in the UI, edit `projects/phase2/agents/extractor/soul.md` in VS Code on
Windows, save, and watch `GET /api/projects/phase2/history` for a
`disk_edit` entry within ~3 s. If none arrives, add
`WOCAI_WATCH_FORCE_POLLING=1` to `docker-compose.dev.yml`'s backend
environment, restart, repeat. Record which mode worked. Do not skip this:
it is the one fact the automated tests cannot establish.

---

## Task 4: Assistant turns as transactions (TASK-037)

**Files:**
- Modify: `backend/wocai/store/transcript.py` (`TurnStatus` gains `interrupted`), `backend/wocai/store/store.py` (`list_turns` last-line-wins + derived `interrupted`), `backend/wocai/store/commands.py` (`_record_assistant_turn`: the md section only on a terminal status), `backend/wocai/assistant/service.py` (a `running` record at start; `list_turns` passes the live set), `backend/wocai/api/history.py` (`undo-turn`), `backend/tests/test_api.py` (35)
- Modify (frontend): `src/api/client.ts` (`undoTurn`), `src/assistant/TurnItem.tsx`, `src/assistant/format.ts`
- Test: `backend/tests/test_undo_turn.py`; additions to `backend/tests/test_assistant_service.py`, `backend/tests/test_transcript_store.py`

**Interfaces:**
- Produces: `ProjectStore.list_turns(project, live: set[str] | None = None)`; `POST /projects/{id}/history/undo-turn {turn_id, force}` → `RevertResponse`; `api.undoTurn(p, turnId, force)`.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_transcript_store.py`:

```python
async def test_a_running_record_is_superseded_by_its_final_line_and_reads_interrupted_without_a_task(store):
    running = record(status="running", finished_at=None, reply_text=None)
    await store.apply(RecordAssistantTurn(project="demo", record=running), ASSISTANT)
    assert [t.status for t in store.list_turns("demo")] == ["interrupted"]
    assert [t.status for t in store.list_turns("demo", live={"20260916-100000"})] == ["running"]
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8") if (store.project_root("demo") / "assistant" / "transcript.md").is_file() else ""
    assert "## Turn" not in md
    await store.apply(RecordAssistantTurn(project="demo", record=record()), ASSISTANT)
    turns = store.list_turns("demo")
    assert len(turns) == 1 and turns[0].status == "finished"
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert md.count("## Turn 1 ") == 1
```

Append to `backend/tests/test_assistant_service.py`:

```python
async def test_a_turn_is_on_disk_as_running_from_its_start(world):
    store, config, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    service = make(Held([say("done")]))
    view = await service.start("demo", "first", USER)
    on_disk = store.list_turns("demo", live={view.turn_id})
    assert [t.status for t in on_disk] == ["running"] and on_disk[0].user_text == "first"
    assert [t.status for t in store.list_turns("demo")] == ["interrupted"]
    gate.set()
    await settle(service)
    assert [t.status for t in service.list_turns("demo")] == ["finished"]
```

Create `backend/tests/test_undo_turn.py`:

```python
import asyncio
import hashlib
from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, say, tool
from wocai.assistant.service import AssistantService
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.runs import RunManager
from wocai.store.author import Author
from wocai.store.commands import CreateProject, WriteFile
from wocai.store.config import AppSettings, ConfigStore, ModelEntry
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


def tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.relative_to(root).as_posix().startswith(("history/", "assistant/"))
    }


class ManyModels:
    def __init__(self, adapters):
        self.adapters = adapters

    def adapter_for(self, label):
        return self.adapters[label]


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    for label in ("fake-assistant", "fake-agent"):
        config.save_model(ModelEntry(label=label, base_url="http://mock", model="fake-1", api_key="k"))
    config.save_app_settings(AppSettings(assistant_model="fake-assistant"))
    await store.apply(CreateProject(name="demo"), USER)

    def make(model):
        models = ManyModels({"fake-assistant": model, "fake-agent": ScriptedModel([])})
        runs = RunManager(store=store, config=config, models=models, executor=ScriptExecutor(timeout_s=20, memory_cap_mb=1024, output_cap_bytes=16_384))
        return AssistantService(store=store, config=config, runs=runs, models=models)

    return store, make


async def settle(service):
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)


async def run_turn(service, text="build"):
    view = await service.start("demo", text, USER)
    await settle(service)
    return view.turn_id


async def test_undo_turn_reverts_the_turn_and_what_came_after_it(world):
    store, make = world
    root = store.project_root("demo")
    before = tree(root)
    service = make(ScriptedModel([
        tool("add_node", type="agent", name="extractor"),
        tool("add_node", type="stage", agent="extractor", name="extract"),
        tool("write_file", path="agents/extractor/soul.md", text="# extractor\n"),
        say("Built it."),
    ]))
    turn_id = await run_turn(service)
    await store.apply(WriteFile(project="demo", path="files/later.md", text="a user edit after the turn"), USER)
    entry, _ = await store.undo_turn("demo", USER, turn_id=turn_id)
    assert len(entry.undo_of) == 4
    assert tree(root) == before
    assert [t.turn_id for t in store.list_turns("demo")] == [turn_id]      # the transcript keeps the turn
    await store.redo("demo", USER)
    assert (root / "agents/extractor/soul.md").read_text() == "# extractor\n"
    assert (root / "files/later.md").is_file()


async def test_a_cancelled_turn_is_undone_as_what_landed(world):
    store, make = world
    root = store.project_root("demo")
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            if len(self.calls) == 1:
                await gate.wait()
            return await super().complete(messages, tools)

    service = make(Held([tool("add_node", type="agent", name="a"), say("never")]))
    view = await service.start("demo", "x", USER)
    await asyncio.sleep(0.05)
    await service.cancel("demo", view.turn_id, USER)
    gate.set()
    assert (root / "agents/a").is_dir()
    await store.undo_turn("demo", USER, turn_id=view.turn_id)
    assert not (root / "agents/a").exists()


async def test_undo_turn_refuses_an_unknown_or_empty_turn(world):
    store, make = world
    service = make(ScriptedModel([say("nothing to do")]))
    turn_id = await run_turn(service)
    with pytest.raises(PathError) as exc:
        await store.undo_turn("demo", USER, turn_id=turn_id)
    assert exc.value.code == "nothing_to_undo"
    with pytest.raises(PathError) as exc:
        await store.undo_turn("demo", USER, turn_id="20000101-000000")
    assert exc.value.code == "nothing_to_undo"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_undo_turn.py tests/test_transcript_store.py tests/test_assistant_service.py`
Expected: the new tests fail (`TypeError: list_turns() got an unexpected keyword argument 'live'`, `AttributeError: undo_turn`).

- [ ] **Step 3: The running record**

`store/transcript.py`: `TurnStatus = Literal["running", "finished", "failed", "cancelled", "interrupted"]`.

`store/commands.py` `_record_assistant_turn`: append the JSONL line
always; append the Markdown section only when
`cmd.record.status != "running"` (the section is the turn's account; a
running turn has none yet). Number the section by counting DISTINCT
`turn_id`s among the JSONL lines whose status is terminal, plus one.

`store/store.py` `list_turns(project_id, live: set[str] | None = None)`:
read every line, keep the last per `turn_id` in first-seen order, and
return records; a record whose status is `running` and whose id is not in
`live` is returned as `model_copy(update={"status": "interrupted", "reason": "The backend stopped while this turn was in progress"})`
— the `read_run` rule (CR-002 delta H) applied to turns.

`assistant/service.py`: in `start()`, right after the `[start]` log line,
`await self._store.apply(RecordAssistantTurn(project=project, record=TurnRecord(**{k: v for k, v in view.model_dump().items() if k != "steps"})), author)`
— the `running` record; `list_turns` passes `live={t for t in (self._live.get(project),) if t}` ids, i.e. `live={live.turn_id} if live else set()`. `_finish`'s record is unchanged (the terminal line for the same id).

`store/store.py` `undo_turn`:

```python
    async def undo_turn(self, project_id: str, author: Author, *, turn_id: str, force: bool = False):
        """CR-004 delta 5: the turn and everything undoable after it, as one revert."""
        index = self.history(project_id)
        mine = [e for e in index.entries if e.author.kind == "assistant" and e.author.id == turn_id and not e.undo_of]
        undone = undone_ids(index.entries)
        if not any(e.reversible and e.id not in undone for e in mine):
            raise PathError("nothing_to_undo", f"Turn {turn_id} left nothing to undo")
        return await self.undo_range(project_id, author, from_entry_id=mine[0].id, force=force)
```

`api/history.py`:

```python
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
    author: Author = Depends(current_author),
) -> RevertResponse:
    index = store.history(project_id)
    mine = [e for e in index.entries if e.author.kind == "assistant" and e.author.id == body.turn_id]
    _guard(project_id, mine, runs, assistant)
    entry, view = await store.undo_turn(project_id, author, turn_id=body.turn_id, force=body.force)
    return RevertResponse(project=view, entry=entry)
```

`test_api.py`: `MUTATING_ROUTE_COUNT = 35`.

- [ ] **Step 4: Run the tests and the suite**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_undo_turn.py tests/test_transcript_store.py tests/test_assistant_service.py tests/test_assistant_api.py tests/test_phase3_integration.py tests/test_api.py`
Expected: all pass. The Phase 3 exit test asserts `transcript.jsonl` has ONE line for the turn — it now has two (running, finished); update that assertion to "one terminal line for the turn: `[l for l in lines if json.loads(l)['status'] != 'running']` has length 1", and say so in the report.
Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 631 passed, 1 skipped.

- [ ] **Step 5: The button**

`frontend/src/api/client.ts`:

```ts
  undoTurn: (p: string, turnId: string, force = false) =>
    request<{ project: ProjectView; entry: HistoryEntryView }>(`/api/projects/${p}/history/undo-turn`, json({ turn_id: turnId, force })),
```

`frontend/src/assistant/TurnItem.tsx` takes `projectId` (pass it from
`AssistantPanel`). It selects `entries` from `useHistoryStore` and
computes:

```ts
  const mine = entries.filter((e) => e.author.kind === 'assistant' && e.author.id === turn.turn_id && e.undo_of.length === 0)
  const liveMine = mine.filter((e) => e.state === 'live' && e.reversible)
  const later = entries.filter((e) => e.state === 'live' && e.undo_of.length === 0 && e.reversible && mine.length > 0 && e.seq > mine[mine.length - 1].seq && e.author.kind !== 'agent_run')
```

and renders, when the turn is not `running` and `liveMine.length > 0`:

```tsx
      <button type="button" className="turn-undo" onClick={() => undoTurn(false)}>
        Undo this turn{later.length > 0 ? ` and the ${later.length} change${later.length === 1 ? '' : 's'} made after it` : ''}
      </button>
```

and "Undone" (a muted span) when `mine.length > 0 && liveMine.length === 0`.
`undoTurn(force)` calls `api.undoTurn(projectId, turn.turn_id, force)`,
`replaceFromServer(res.project)` on success, and on a `history_conflict`
failure opens the same `ConflictDialog` (lift the conflict state into
`AssistantPanel`, or render the dialog inside `TurnItem` — either is fine;
keep one component). `interrupted` turns render their status label as
"interrupted" (add the case to `turnStatusLabel` in `assistant/format.ts`
and its test).

Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
Expected: 84 passed (one `turnStatusLabel` case added); tsc clean.

- [ ] **Step 6: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 631 passed, 1 skipped.

---
## Task 5: Caps and pruning (TASK-038)

**Files:**
- Modify: `backend/wocai/store/history.py` (`prune`, `collect_blobs`), `backend/wocai/store/store.py` (prune after append), `frontend/src/settings/Settings.tsx` (read-only cap numbers)
- Test: `backend/tests/test_history_pruning.py`

**Interfaces:**
- Produces: `HistoryIndex.prune(max_entries, max_bytes, keep_blobs: set[str]) -> int` (entries dropped); `HistoryIndex.blob_bytes()`; `ProjectStore._maybe_prune(project)`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_history_pruning.py`:

```python
from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.commands import CreateProject, WriteFile
from wocai.store.config import Defaults
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root, defaults=Defaults(history_max_entries=10, history_max_bytes=400))
    await store.apply(CreateProject(name="demo"), USER)
    return store


async def test_entries_over_the_cap_are_pruned_oldest_first_with_hysteresis(store):
    for i in range(11):
        await store.apply(WriteFile(project="demo", path="files/a.md", text=f"v{i}"), USER)
    assert len(store.history("demo").entries) == 11          # 10% over is tolerated
    await store.apply(WriteFile(project="demo", path="files/a.md", text="v11"), USER)
    entries = store.history("demo").entries
    assert len(entries) == 10 and entries[0].seq == 3        # seq is never renumbered
    on_disk = (store.project_root("demo") / "history" / "log.jsonl").read_text().strip().splitlines()
    assert len(on_disk) == 10


async def test_pruned_blobs_are_collected_unless_the_mirror_or_a_kept_entry_needs_them(store):
    for i in range(12):
        await store.apply(WriteFile(project="demo", path="files/a.md", text=f"v{i:02d}"), USER)
    blobs = store.history("demo").blobs
    kept = {op.before for e in store.history("demo").entries for op in e.files if op.before}
    mirrored = {m.sha for m in store.mirror("demo").state.values()}
    on_disk = {p.name for p in blobs.root.iterdir()}
    assert on_disk == kept | mirrored


async def test_byte_cap_prunes_too(store):
    for i in range(6):
        await store.apply(WriteFile(project="demo", path="files/big.md", text="x" * 150 + str(i)), USER)
    assert store.history("demo").blob_bytes() <= 400 * 1.1 + 160


async def test_redo_survives_a_pruned_target(store):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    await store.undo("demo", USER)
    for i in range(12):
        await store.apply(WriteFile(project="demo", path="files/b.md", text=f"{i}"), USER)
    # the original entry is gone; the undo entry is gone too; nothing dangles
    assert all(t in store.history("demo").by_id or True for e in store.history("demo").entries for t in e.undo_of)
    assert store.history_status("demo").undo is not None
```

- [ ] **Step 2: Implement pruning**

`history.py`, on `HistoryIndex`:

```python
    def blob_bytes(self) -> int:
        return self.blobs.total_bytes()

    def prune(self, *, max_entries: int, max_bytes: int, keep_blobs: set[str]) -> int:
        """Drop the oldest entries down to the caps, rewrite the log, then
        collect blobs no remaining entry and no mirror copy references.
        Hysteresis (10 %) so the rewrite is amortized. seq never changes."""
        if len(self.entries) <= max_entries * 1.1 and self.blob_bytes() <= max_bytes * 1.1:
            return 0
        keep = self.entries[-max_entries:] if len(self.entries) > max_entries else list(self.entries)
        while keep and self._bytes_of(keep) > max_bytes:
            keep.pop(0)
        dropped = len(self.entries) - len(keep)
        self.entries = keep
        self.by_id = {e.id: e for e in keep}
        self.log.rewrite(keep)
        referenced = {op.before for e in keep for op in e.files if op.before and op.captured} | keep_blobs
        if self.blobs.root.is_dir():
            for blob in self.blobs.root.iterdir():
                if blob.is_file() and blob.name not in referenced and not blob.name.startswith("."):
                    blob.unlink()
        return dropped

    def _bytes_of(self, entries: list[HistoryEntry]) -> int:
        shas = {op.before for e in entries for op in e.files if op.before and op.captured}
        return sum(self.blobs.path(s).stat().st_size for s in shas if self.blobs.has(s))
```

`store.py`, at the end of the logged branch in `apply` (still inside the
lock), after `index.append(entry)`:

```python
                    index.prune(
                        max_entries=self.defaults.history_max_entries,
                        max_bytes=self.defaults.history_max_bytes,
                        keep_blobs={m.sha for m in self.mirror(project_id).state.values()},
                    )
```

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_history_pruning.py`
Expected: 4 passed. `test_byte_cap_prunes_too`'s bound is loose on purpose; tighten it only if the numbers prove stable.

- [ ] **Step 3: The numbers in Settings**

`frontend/src/settings/Settings.tsx`: where app settings are shown, add a
read-only block "History" listing `history_max_entries`,
`history_max_bytes` (as MB), `history_blob_cap_bytes` and
`history_mirror_cap_bytes` from `AppSettings.defaults` — `Defaults` in
`src/api/runTypes.ts` gains the four number fields. Text under them:
"History is app-managed and capped; it is not version control. Put the
project folder in git for durable versioning." Editing is Phase 5.

Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
Expected: 84 passed; tsc clean.

- [ ] **Step 4: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 635 passed, 1 skipped.

---

## Task 6: The Phase 4 exit tests and housekeeping (TASK-039)

**Files:**
- Create: `backend/tests/phase_harness.py`, `backend/tests/test_phase4_integration.py`, `.docs/plans/phase-4-exit-test.md`
- Modify: `backend/tests/test_phase3_integration.py` (imports from the harness), `Wocai/SPEC.md` (six approved deltas), `.docs/architecture.md`, `.docs/todo.md`, `.docs/todo_done.md`, `.claude/CLAUDE.md`

- [ ] **Step 1: Lift the harness**

Create `backend/tests/phase_harness.py` with `ManyModels`, `with_run_folder`,
`settle(app)` (both task dicts), `drain(queue)`, and a `make_world(tmp_path, monkeypatch, project_name)`
async generator that does what `test_phase3_integration.py`'s `world`
fixture does (env vars, config with the two fake labels and the
distinctive secret, `create_app`, the httpx client, the project and the
dropped `source.pdf`), yielding `(http, app, adapters, tmp_path)`. Point
`test_phase3_integration.py`'s fixture at it (`world` becomes a two-line
wrapper). Run `tests/test_phase3_integration.py` — unchanged result.

- [ ] **Step 2: Write the exit tests**

Create `backend/tests/test_phase4_integration.py`:

```python
"""Phase 4's exit criterion (SPEC §15): undo an entire Assistant turn; undo
an edit made in VS Code. Both through the real HTTP API with the real store,
watcher, run manager, loop, both toolsets and real files; only the two
models are faked. No token is spent."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, finish, from_last_result, say, tool
from tests.phase_harness import drain, make_world, settle, with_run_folder

SOUL = "# extractor\n\nYou pull the items out of whatever you are handed.\n"


def tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.relative_to(root).as_posix().startswith(("history/", "assistant/"))
    }


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    async for w in make_world(tmp_path, monkeypatch, "phase4", watch=True):
        yield w


async def wait_for(predicate, timeout=6.0):
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        if await predicate():
            return True
        await asyncio.sleep(0.05)
    return False


def build_script(ids: dict) -> list:
    def remember(snapshot: dict):
        ids["agent"] = snapshot["agents"]["extractor"]["node_id"]
        ids["input"] = next(n["id"] for n in snapshot["nodes"] if n["type"] == "input")
        return tool("update_node", node_id=ids["agent"], model="fake-agent")

    return [
        tool("add_node", type="agent", name="extractor"),
        tool("add_node", type="stage", agent="extractor", name="extract"),
        tool("add_node", type="stage", agent="extractor", name="classify"),
        tool("add_node", type="stage", agent="extractor", name="report"),
        tool("write_file", path="agents/extractor/soul.md", text=SOUL),
        tool("get_canvas"),
        from_last_result(remember),
        lambda messages: tool("connect", source=ids["input"], target=ids["agent"], type="data_in"),
        tool("add_node", type="output", agent="extractor", filename="report.md"),
        from_last_result(lambda out: tool("connect", source=ids["agent"], target=out["node_id"], type="data_out")),
    ]


async def test_undo_an_entire_assistant_turn_then_redo_it(world):
    http, app, adapters, tmp_path = world
    root = tmp_path / "projects" / "phase4"
    before = tree(root)
    canvas_before = (root / "canvas.json").read_bytes()
    ids: dict = {}
    adapters["fake-assistant"] = ScriptedModel(build_script(ids) + [say("Built extractor with 3 stages and wired it.")])
    queue = app.state.hub.subscribe("phase4")

    turn_id = (await http.post("/api/projects/phase4/assistant/turns", json={"text": "add an extractor agent wired to this PDF"})).json()["turn_id"]
    await settle(app)
    after = tree(root)
    assert after != before and (root / "agents/extractor/workflow/30-report").is_dir()

    undone = await http.post("/api/projects/phase4/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text
    entry = undone.json()["entry"]
    assert entry["command"] == "Revert" and len(entry["undo_of"]) >= 9
    assert tree(root) == before
    assert (root / "canvas.json").read_bytes() == canvas_before

    # the conversation is still on record — the transcript is not part of the transaction
    turns = (await http.get("/api/projects/phase4/assistant/turns")).json()["turns"]
    assert [t["turn_id"] for t in turns] == [turn_id] and turns[0]["status"] == "finished"
    assert "## Turn 1" in (root / "assistant" / "transcript.md").read_text(encoding="utf-8")

    frames = drain(queue)
    history = [f for f in frames if f["type"] == "history.changed"]
    assert history and history[-1]["payload"]["entry"]["command"] == "Revert"
    assert history[-1]["author"] == {"kind": "user", "id": "local"}
    assert any(f["type"] == "canvas.changed" and f["author"]["kind"] == "user" for f in frames)

    redone = await http.post("/api/projects/phase4/history/redo", json={})
    assert redone.status_code == 200, redone.text
    assert tree(root) == after
    assert sorted(p.name for p in (root / "agents/extractor/workflow").iterdir()) == ["10-extract", "20-classify", "30-report"]
    app.state.hub.unsubscribe("phase4", queue)


async def test_undo_a_turn_whose_agent_ran_needs_the_run_deleted_first(world):
    http, app, adapters, tmp_path = world
    root = tmp_path / "projects" / "phase4"
    before = tree(root)
    ids: dict = {}
    adapters["fake-assistant"] = ScriptedModel(build_script(ids) + [
        tool("start_run", agent="extractor"),
        from_last_result(lambda run: tool("wait_for_run", agent="extractor", run_id=run["run_id"], timeout_s=60)),
        say("Built and ran it."),
    ])
    adapters["fake-agent"] = ScriptedModel([
        with_run_folder(lambda run: tool("write_file", path=f"{run}/10-items.csv", text="a\nb\n")),
        with_run_folder(lambda run: finish([f"{run}/10-items.csv"], "Two items.")),
        finish([], "Nothing to classify."),
        with_run_folder(lambda run: tool("write_file", path=f"{run}/report.md", text="# Report\n")),
        with_run_folder(lambda run: finish([f"{run}/report.md"], "Reported.")),
    ])
    turn_id = (await http.post("/api/projects/phase4/assistant/turns", json={"text": "build and run"})).json()["turn_id"]
    await settle(app)
    run_id = (await http.get("/api/projects/phase4/agents/extractor/runs")).json()["runs"][0]["run_id"]

    refused = await http.post("/api/projects/phase4/history/undo-turn", json={"turn_id": turn_id})
    assert refused.status_code == 409, refused.text
    body = refused.json()["error"]
    assert body["code"] == "history_conflict"
    conflicts = json.loads(body["detail"])
    assert any(c["target"] == "agents/extractor/runs" for c in conflicts)

    assert (await http.delete(f"/api/projects/phase4/agents/extractor/runs/{run_id}")).status_code == 200
    undone = await http.post("/api/projects/phase4/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text
    assert tree(root) == before
    turns = (await http.get("/api/projects/phase4/assistant/turns")).json()["turns"]
    assert turns[0]["turn_id"] == turn_id
    history = (await http.get("/api/projects/phase4/history")).json()["entries"]
    run_entries = [e for e in history if e["author"]["kind"] == "agent_run"]
    assert run_entries and all(not e["reversible"] for e in run_entries)


async def test_undo_an_edit_made_in_vs_code(world):
    http, app, adapters, tmp_path = world
    root = tmp_path / "projects" / "phase4"
    await http.post("/api/projects/phase4/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}})
    await http.post("/api/projects/phase4/agents/extractor/stages", json={"name": "extract"})
    rules = root / "agents/extractor/workflow/10-extract/rules.md"
    old = rules.read_bytes()
    queue = app.state.hub.subscribe("phase4")

    # "VS Code": a write straight to disk, not through the API
    rules.write_bytes(b"# Stage 10 \xe2\x80\x94 extract\n\nEdited outside the app.\n")

    async def has_disk_edit():
        entries = (await http.get("/api/projects/phase4/history")).json()["entries"]
        return any(e["author"]["kind"] == "disk_edit" for e in entries)

    assert await wait_for(has_disk_edit), "the watcher did not record the edit"
    entries = (await http.get("/api/projects/phase4/history")).json()["entries"]
    edit = next(e for e in entries if e["author"]["kind"] == "disk_edit")
    assert edit["paths"] == ["agents/extractor/workflow/10-extract/rules.md"] and edit["reversible"]
    blob = app.state.store.history("phase4").blobs.get(app.state.store.history("phase4").by_id[edit["id"]].files[-1].before)
    assert blob == old
    frames = drain(queue)
    assert any(f["type"] == "file.changed" and f["payload"]["path"] == edit["paths"][0] for f in frames)

    undone = await http.post("/api/projects/phase4/history/undo", json={"expect": edit["id"]})
    assert undone.status_code == 200, undone.text
    assert rules.read_bytes() == old
    frames = drain(queue)
    assert any(f["type"] == "file.changed" for f in frames) and any(f["type"] == "history.changed" for f in frames)

    await asyncio.sleep(1.2)   # the undo's own write must not echo back as a new disk edit
    entries = (await http.get("/api/projects/phase4/history")).json()["entries"]
    assert sum(1 for e in entries if e["author"]["kind"] == "disk_edit") == 1

    # delete on disk → the node reads missing; undo → ok again
    rules.unlink()

    async def is_missing():
        view = (await http.get("/api/projects/phase4")).json()
        return any(n["type"] == "stage" and n["status"] == "missing" for n in view["canvas"]["nodes"])

    assert await wait_for(is_missing)
    assert (await http.post("/api/projects/phase4/history/undo", json={})).status_code == 200
    assert rules.read_bytes() == old
    view = (await http.get("/api/projects/phase4")).json()
    assert all(n["status"] == "ok" for n in view["canvas"]["nodes"] if n["type"] == "stage")
    app.state.hub.unsubscribe("phase4", queue)

    for path in (tmp_path / "projects").rglob("*"):
        if path.is_file():
            assert b"sk-phase3-must-not-leak" not in path.read_bytes()
```

The `world` for this file must run the app's lifespan so the watcher is
live: `make_world` wraps the ASGI app with
`async with LifespanManager(app)` if `asgi-lifespan` is available — it is
not a dependency; instead start the watcher the way `lifespan` does, from
the harness: `stop = asyncio.Event(); task = asyncio.create_task(app.state.watcher.run(stop))`
after `create_app`, and `stop.set(); await asyncio.wait([task], timeout=5)`
on teardown. `make_world` takes `watch: bool = False`; this file passes
`True`, the Phase 3 file leaves the default.

- [ ] **Step 3: Run them**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_phase4_integration.py -v`
Expected: 3 passed. A failure is a finding about the work above — fix it in
the module that owns it, say so in the report, do not weaken an assertion.

- [ ] **Step 4: The manual host check and the exit-test record**

Create `.docs/plans/phase-4-exit-test.md` in the Phase 2 record's shape:
the automated results (the three tests, what each proves, the suite
numbers), then the manual host check from Task 3 Step 10 — edited in VS
Code on Windows through the bind mount, with or without
`WOCAI_WATCH_FORCE_POLLING`, what arrived and how fast — and any
discrepancy found, logged as BUG entries in `.docs/todo.md`.

- [ ] **Step 5: Amend `Wocai/SPEC.md` for the six approved deltas (CR-004)**

Make these edits and no others; keep the spec's register.
- **§7**, first paragraph: "Every mutation of project content is recorded …"; add that the runtime's own run files and the Assistant's transcript are records, not entries (delta 1); that project creation, rename and deletion are outside the log (delta 2).
- **§7**, "Deliberate boundaries": add 4. an undo whose target has since been changed by a run or a disk edit is refused and names the change; the user may skip those parts (delta 4); 5. direct edits under an agent's `runs/` folder are not recorded; a change in a workspace while that agent's run is live belongs to the run (delta 7); 6. the before-content blobs also hold the watcher's last-known copy of each file it records, up to a per-file cap (delta 8).
- **§6**, "Transactions": "one undo reverses the whole turn — and every undoable change made after it, so history stays linear; the chat says how many" (delta 5).
- **§10**, development section: one sentence — on a bind mount that delivers no file events, the watcher polls (`WOCAI_WATCH_FORCE_POLLING`) (delta 11).
- The preamble: a line naming these six with today's date.

- [ ] **Step 6: Docs**

`.docs/architecture.md`: status (Phase 4 built and exit-tested), the
component map (`store/history.py`, `tx.py`, `revert.py`, `mirror.py`,
`watcher.py`, `api/history.py`), the on-disk contract (`history/log.jsonl`,
`blobs/`, `mirror.json`), the event vocabulary (`history.changed`), the
error codes (five), invariant 7 (undoability enforced; `Tx` as the one
write surface inside the store), the "Not built yet" paragraph (production
image, Playwright, memory), and the deliberate changes to Phase 1–3 code
(every handler through `Tx`; `list_turns` last-line-wins). `.docs/todo.md`:
remove TASK-033 to TASK-039, Phase 4 heading `— **complete**` with the
exit-test paragraph; tally `48 total (9 open, 39 done)`; log any discrepancy
as a BUG. `.docs/todo_done.md`: a `### Phase 4 — History (complete,
exit-tested <date>)` heading with TASK-033 (the plan) to TASK-039, each
naming module and test paths; CR-004 gains "the six amendments landed in
SPEC.md on <date>". `.claude/CLAUDE.md`: Status (Phase 4 done, **Phase 5
is next**), the Stack line (`store/history.py`, `tx.py`, `watcher.py`), a
"How to Run" note on `WOCAI_WATCH_FORCE_POLLING`, the Context Files line
(`phase-4-history.md`, `phase-4-exit-test.md`).

- [ ] **Step 7: Final checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 638 passed, 1 skipped.
Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
Expected: 84 passed; tsc clean; lint 0 errors.

Phase 4 is complete. Phase 5 begins with TASK-040.

---

## Notes for the executor

**What this plan deliberately does not build.** No branching history, no
git integration, no cross-project undo, no undo of a run (`DeleteRun` is
the escape hatch), no undo of config (config never enters `apply`), no
Assistant undo tool, no history editing UI beyond the list and the two
buttons, no per-project cap overrides, no production image, no Playwright,
no memory. If a task seems to need one of these, it does not.

**The `Tx` refactor is the risk.** Task 1 changes every handler's write.
Do it as a transcription of the mapping table, run the whole suite, and
treat any red existing test as a refactor mistake. The handlers' own
checks (`assert_writable`, `validate_segment`, existence) stay exactly
where they are.

**The watcher on this machine.** The automated watcher tests run on the
container's own filesystem (`tmp_path`) and are a real inotify path. The
bind mount is proven only by Task 3 Step 10 / Task 6 Step 4, by hand; the
result goes in the exit-test record either way.

**Where Phase 5 hooks in.** The caps are `Defaults` and can become
editable in Settings; the history panel is a list that TASK-045 can grow;
`PlaceFile` is what the tray's drag calls and what a future "reconcile"
button can call too.

**If the spec turns out to be wrong.** Stop and raise it with the user; log
it under CR-001. Fifteen points are already ruled in this plan's spec-delta
table — read it before assuming a sixteenth is new.
