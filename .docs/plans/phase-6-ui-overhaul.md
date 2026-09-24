# Wocai Phase 6 (UI Overhaul) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Each task is expanded into checkbox steps (`- [ ]`) when it starts; this document fixes the design, the file list, the tests and the done-when check.

**Goal:** Make the agent the owner of its workflow and its deliverables on the
canvas (one compound agent node, an output template in `agent.json`, stage
outputs on the stage row), move the UI to a dockable panel shell with
floating file windows, fix and polish the Assistant chat (persisted replies,
paging, markdown, tool cards, attachments), make "Open in VS Code"
prominent, and restyle the whole app on one dark token system. Along the
way: split `commands.py`, generate the frontend API types, guard saves
against stale edits, and index runs so reads stay fast.

**Architecture:** No new seam. The canvas loses the `workflow` node and the
`data_out` edge; stage nodes hang off the agent node through `parent`.
**Output nodes are not stored in `canvas.json` at all:** the read model
derives them from each agent's output template in `agent.json`, with a stable
id, so the template is the single source of truth and a VS Code edit of it
needs no reconcile step. Runs stop writing the canvas; an Output's file is
resolved at read time from its pin through an in-memory run index kept by the
store. The Assistant transcript gains persisted replies, attachments and
paging. The frontend shell becomes a dockview layout with a window layer over
the whole shell.

**Tech Stack:** unchanged (Python 3.12, FastAPI, pydantic v2 · React 19,
TypeScript, Zustand 5, React Flow 11, CodeMirror 6, vitest, Playwright). New
frontend dependencies: `dockview`, `react-rnd`, `react-markdown`,
`remark-gfm`; dev only: `openapi-typescript`. No font dependency: system
font stacks.

**Spec:** [`Wocai/SPEC.md`](../../Wocai/SPEC.md) — §1, §2, §3, §4, §5, §6,
§7, §9, §12, §13, §15 change; the deltas are CR-006 in
[`.docs/todo.md`](../todo.md), approved by the user on 2026-09-23. Source:
the user's Phase 6 brief (2026-09-23), checked against the code by the
architect agent the same day, then revised by the controller's review
(A1–A9, B1–B4 below), all approved by the user the same day.

**Delivers:** TASK-049 to TASK-060 and BUG-028.

---

## User rulings (2026-09-23)

- The minimalist dark redesign is part of TASK-059, not a separate task.
- Text tokens meet WCAG AA (4.5:1) on every surface they sit on; the brief's
  `--ink-3` (0.38) fails and is raised (values in TASK-059).
- Fonts: system stacks only, no bundled font.
- Test commands are the repository's (Global Constraints).
- CR-006 R1–R10: every recommendation approved; R8 — delete
  `projects/phase2` and `projects/smoke`.
- Review A1–A9 and B1–B4: all approved. The deferred items (review part C)
  are logged for Phase 7 (TASK-061 onward).

## Brief → code name map

| Brief | Code |
|---|---|
| `LinkOutputs`, `RunOrchestrator._link_declared_outputs` | `MaterializeOutputs` (`store/commands.py`), called by `RunManager._materialize` (`runtime/runs.py`) — both deleted |
| `SetAgentConfig` | `UpdateAgentSettings` (`store/commands.py`) |
| `PUT …/agents/{a}/config` | `PATCH /projects/{p}/agents/{a}/settings` (`api/config.py`) |
| agent.json `{model, max_iterations, outputs}` | `{model, budgets: {stage_token_budget, max_iterations}, outputs}` |
| `GET …/assistant/history`, `POST …/assistant/send` | `GET`/`POST /projects/{p}/assistant/turns` |
| `run.stage.finished` + `output_paths` | no such event; `run.changed` carries the whole `RunView`, whose `StageState.outputs` holds declared stage outputs |
| `MutationResponse.changed_paths` | dropped (R2): every changed path already reaches the UI as `file.changed` |
| `VscodeButton` (new) | extend `vscode/OpenInVsCode.tsx` |
| `set_agent_config` tool | `update_node`'s agent settings gain `outputs` (R1; tool count stays 16) |
| sample project, `test_sample_project`, `test_orchestrator`, `test_run_integration` | do not exist; `projects/phase2` and `projects/smoke` are v1 data, deleted (R8) |

---

## Global Constraints

Carried over from Phases 2–5 unchanged unless marked.

- **No git in this repository.** Tasks end with a checkpoint (full suites), never a commit.
- **Tests:** `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`;
  `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`;
  `cd frontend && npm run e2e` as a separate named step.
- *(new, A2)* **Every checkpoint is green on both sides.** A contract change
  lands with its frontend adaptation in the same task; no task leaves the
  frontend broken.
- *(new, B2)* **Frontend logic ships with tests.** Every new store, pure
  module and non-trivial component gets a vitest file in the same task.
- *(new, A3)* **`frontend/src/api/generated.ts` is generated, never edited.**
  `npm run gen:api` regenerates it from the backend's OpenAPI schema; a
  backend test dumps the schema and a frontend test fails when the generated
  file is stale. Hand-written `types.ts` keeps only frontend-only types and
  re-exports.
- **Disk:** only `wocai.store` (+ `store/config.py`) and `wocai.runtime.executor` touch disk; `wocai.api.static` reads the image. *(new)* The raw-file route reads through `ProjectStore.read_bytes`, never `open()` in the API.
- **Every mutating route takes `author`.** `MUTATING_ROUTE_COUNT` in `backend/tests/test_api.py` is 37 today and becomes **36**: `POST /outputs` is removed; the pin route stays as a thin template edit (D2); the stale-save guard and paging add no mutating route.
- **No secret reaches a project or the frontend. No automated test spends a real token.**
- **Imports:** `wocai.assistant` never imports `wocai.hub`/`wocai.api`; `wocai.runtime` never imports `wocai.assistant`.
- **No compatibility paths (D14).** `Canvas.version` becomes `Literal[2]`; a v1 `canvas.json` is refused as not valid canvas data. History entries whose canvas ops name a `workflow` or `output` node do not load.
- **No Tailwind. No SPEC §11 hardening work** — except that the new raw route is reviewed by the security-expert agent (it resolves a request path).

---

## Design

### D1 — Compound agent node

One React Flow node per agent: header (name, model, run state, VS Code
button), ordered stage rows, docked output rows. `canvas.json` keeps a
`stage` entry per stage with `parent = <agent node id>` and no `position`.
The `workflow` node type is deleted; `_agent_node_id(canvas, agent)` replaces
`_workflow_node_id`. `CreateAgent` no longer creates a workflow node.
`layout.py`'s child offsets lose the workflow reason. `MoveNode` on a node
without a position is refused with a named reason.

### D2 — Output template in `agent.json`; Output nodes are derived (A1)

```json
{
  "model": null,
  "budgets": {"stage_token_budget": null, "max_iterations": null},
  "outputs": [
    {"name": "report.md", "description": "The requirements report.", "pin": null}
  ]
}
```

- `name`: a relative file name inside a run folder (may contain `/`,
  validated like any run-relative path, unique within the template).
- `pin`: `null` (follow the latest succeeded run) or a run id.
- **No `output` entries in `canvas.json`.** `NodeType` in `canvas.py` is
  `input | agent | stage | script`. The read model (`get_project`) adds one
  `NodeView` of type `output` per template entry, with the stable id
  `out:<agent node id>:<name>`, `parent = <agent node id>`, no position, the
  template's description, its pin and a resolved file (D3). The frontend's
  `NodeType` still has `output` (it is a view type).
- A `chain` edge in `canvas.json` stores the derived id as its `source`.
  `Connect` checks that id against the agent's template. An edge whose output
  id no longer exists in the template is shown as a broken edge (status
  `missing`) — the canvas never lies, and the user deletes it.
- `UpdateAgentSettings` is a **partial** command: the fields the caller set
  (`model_fields_set`) are merged into the document on disk under the
  project lock. It is a CANVAS handler only so that it can remove the `chain`
  edges of template entries it removes, in the same history entry; a disk
  edit of the template leaves such edges broken (shown, not repaired).
- Pinning is a template edit: `POST /projects/{p}/nodes/{id}/pin` stays as a
  thin route over `UpdateAgentSettings` (sets that entry's `pin`), so the pin
  is undoable as a file edit. `PinOutput` is deleted.
- `CreateOutput` and `POST /projects/{p}/outputs` are deleted.
  `RemoveNode`/`RepointNode` on a derived id are refused ("edit the output
  template"). `delete_model` in `api/config.py` sends only `model`, so it no
  longer drops `budgets` or `outputs`.
- Renaming a template entry is remove + add: its chain edges go with the
  removed entry (API) or show broken (disk edit).

### D3 — Outputs resolve through the pin; runs never write the canvas

An Output view carries `resolved_path` and a status:

| Status | When |
|---|---|
| `ok` | the pinned run holds `name`, or (no pin) the newest **succeeded** run holds it |
| `placeholder` | no such run yet |
| `missing` | the pinned run, or its file, is gone |

`MaterializeOutputs`, `RunManager._materialize`, its `NEVER_UNDOABLE` entry
and its `describe` line are deleted. `DeleteRun` clears a pin that names the
deleted run (a template edit in the same entry). `wiring`'s
`_require_produced` returns `resolved_path` (a chain from an unresolved
Output stops the run and names the agent that must run first).

**Behavior change (R6):** today a failed run's files are linked; under
`latest_success` they are not, unless the user pins that run.

`WriteRunState` reports `canvas_changed=True` when the new status is
terminal, so `canvas.changed` fires and docked outputs refresh.

The stage context's manifest (`runtime/context.py`) gains `deliverables`
(name + description) so the agent knows what it must produce.

### D3a — Run index (A4)

`ProjectStore` keeps, per project and agent, an in-memory index of runs
(`run_id`, `status`, `finished_at`), built lazily on first use from the
`run.json` files, updated by `WriteRunState` and `DeleteRun`, and dropped for
an agent when the watcher reports a change under that agent's `runs/`.
`get_project`, `list_runs` and output resolution read the index, not the
disk; resolution checks only that the chosen file exists (one `stat` per
output). The index is a cache of files, never a source of truth: dropping it
changes nothing but speed.

### D4 — Stage outputs live on the stage row

The stage row reads `RunView.stages[*].outputs` (sent in `run.changed` and in
the run views). Each output is openable (file window) and promotable ("add to
template" → `PATCH …/settings` with the entry appended). No new event (R3).

### D5 — The tray lists only undeclared files

`ProjectStore._unplaced`: `files/` without a node, plus files in each agent's
latest run that are neither a template name nor declared by any stage
(`finish_stage`), minus `RUNTIME_OWNED`, minus resolved paths. `PlaceFile` on
a run file is refused; the tray offers "promote to template" instead.

### D6 — Edges

`LEGAL_EDGES` = `data_in` (input → agent), `chain` (output → agent),
`attach` (script ⟂ stage). The `data_out` ownership check is deleted.

### D7 — Shell: dockview

`shell/Layout.tsx`: palette (left), canvas (center, locked, not closable),
inspector (right), Assistant (right of inspector), bottom group with Runs,
Unplaced files and History. Layout JSON persisted in `localStorage` (wrapped
in try/catch; a corrupt or missing layout falls back to the default). The
header's View menu reopens a closed panel. The palette and tray drags into
React Flow must survive dockview's drop overlay (covered by the e2e).

### D8 — Floating file windows (A6)

`store/windowStore.ts` (open, focus, move, resize, minimize, restore, close;
one window per path), `windows/WindowLayer.tsx` rendered through a portal
**over the whole shell** (not inside the canvas panel), `windows/FileWindow.tsx`
on `react-rnd` (drag by title bar, resize, focus-to-front, kept inside the
viewport), a chip bar for minimized windows. Text opens in CodeMirror (the
editor moves out of the inspector); files under `runs/` are read-only;
raster images render through `GET /raw`. Window geometry is session state,
not layout state. Unsaved edits ask before close.

### D8a — Stale-save guard (A5)

`WriteFile` gains an optional `base_sha` (sha256 of the text the editor
loaded; `GET /file` returns `sha`). When it is given and the file on disk has
a different hash, the store refuses with `409 conflict` and writes nothing.
The window then offers **Reload** (drop the draft), **Overwrite** (save
again without `base_sha`) and **Show diff** (CodeMirror merge view of disk vs
draft). The Assistant's and the runtime's writes do not send `base_sha`; they
are recorded in history as today.

### D9 — Inspector is a summary

Name, type, path, status, Open (file window), Open in VS Code, agent settings
(model, budgets), `OutputsEditor` (ordered list of name + description + pin,
add, remove, reorder, save as one PATCH).

### D10 — Assistant replies persist (TASK-050)

The architect found no parsing bug; the code shows four causes:

1. Replies between tool calls live only in live `Step`s (capped at 200
   characters) and are lost when the turn ends or the page reloads; only the
   final no-tool reply is persisted.
2. A failed, stopped, cancelled or interrupted turn persists no reply.
3. No auto-scroll: a new turn lands below the fold of the oldest-first list.
4. A socket reconnect replaces the turn map with step-less records, and
   `start()` notifies before it registers the live turn, so a GET in that gap
   reads the turn as `interrupted`.

Fix: `TurnRecord.messages: list[str]` (every assistant reply text, full
length, persisted as it happens); the panel renders them during and after the
turn and after reload; auto-scroll to the newest turn unless the user
scrolled up; `start()` sets `_live` before `_notify`; `resyncTurns` keeps the
live steps of a turn whose `seq` has not moved.

**Paging (A8):** `GET /projects/{p}/assistant/turns?before=<turn_id>&limit=<n>`
(default and max 50) returns the newest `n` turns older than `before`, oldest
first, plus `has_more`. The panel loads the newest page, and the next older
page when the user scrolls to the top. The turn context (`_prior_messages`)
is unaffected.

### D11 — Attachments (A9)

`POST /projects/{p}/assistant/turns` body gains `attachments: string[]`
(project-relative paths, each validated inside the project and existing).
Uploads go through the existing `POST /files` import first and become Inputs.
`TurnRecord.attachments` persists them; the turn context names them. The
adapter is text-only: an image is named, not seen — the composer says so on
an image chip ("the model sees the file name, not the image").

### D12 — Open in VS Code, prominent

`OpenInVsCode.tsx` is always enabled. With no `host_projects_path`, the first
press opens an inline dialog that saves it through `PUT /config/app`, then
opens the link. Buttons: header (project folder), inspector, agent node
header, stage rows, file windows, run rows. Settings keeps its field.

### D13 — Look & feel (with the redesign)

Tokens on `:root` only (values in TASK-059); one button, input, select and
panel style; header toolbar 40–44 px; node state rings; edge colours;
150–200 ms transitions. Dark only. No colour literal outside `:root`.
*(A7)* Secondary actions shown on hover are also shown on `:focus-within`
and always on the selected node; every action is reachable by keyboard.

### D13a — One error path (B3)

`api/client.ts` maps every non-2xx response to one typed `ApiError`
(`status`, `code`, `message`, `detail`). A single `toastStore` shows errors
and confirmations; screens stop rendering ad-hoc error strings except inline
form validation. A `409 conflict` from a save is handled by its window, not
the toast.

### Raw-file route

`GET /projects/{p}/raw?path=` serves `image/png`, `image/jpeg`, `image/gif`
and `image/webp` only (by content sniff, not extension); everything else is
refused. Headers: `X-Content-Type-Options: nosniff`,
`Content-Security-Policy: sandbox`. SVG and HTML are never served from the
app's origin.

### B1 — `commands.py` becomes a package

`store/commands.py` (1,283 lines) becomes `store/commands/` with
`base.py` (Command, CommandResult, registries), `canvas.py`, `files.py`,
`agents.py`, `runs.py`, `disk.py` (watcher reconcile) and `__init__.py`
re-exporting the public names. Pure move: no behavior change, the suite is
the proof.

### BUG-028 — `during_runs` names the agent

`HistoryEntry.during_runs` holds `agent/run-id` strings from
`RunManager.live_run_ids`; the history panel shows both.

---

## Tasks

Order: 049 → 050 → 051 → 052 → 053 → 054 → 055 → 056 → 057 → 058 → 059 → 060.
Every checkpoint is green on both sides.

### TASK-049 — SPEC amendments and todo entries
- Modify: `Wocai/SPEC.md` (CR-006 S1–S17), `.claude/rules/rules.md` ("six object types" → five).
- Done when: `grep -n "data_out\|Workflow node\|Agent → Output\|six object types" Wocai/SPEC.md` returns nothing that contradicts this plan.

### TASK-050 — Assistant replies persist, show and page
- Modify: `store/transcript.py`, `assistant/service.py`, `api/assistant.py` (paging), `frontend/src/store/assistantStore.ts`, `assistant/TurnItem.tsx`, `assistant/AssistantPanel.tsx`, `api/assistantTypes.ts`, `api/client.ts`.
- Tests: `test_transcript_store.py`, `test_assistant_service.py`, `test_assistant_api.py`, `assistantStore.test.ts`.
- Done when: a sent message and every reply are visible immediately, after the turn ends, after a reconnect and after a reload, once each, on their own turn — including a failed turn; a project with 120 turns loads the newest 50 and pages back.

### TASK-051 — Groundwork: split commands, generated types, one error path
- B1: `store/commands.py` → `store/commands/` (pure move).
- A3: `frontend/package.json` `gen:api` script; `backend/tests/test_openapi_dump.py` writes the schema; `frontend/src/api/generated.ts`; `types.ts`, `runTypes.ts`, `assistantTypes.ts`, `historyTypes.ts` re-export generated types; `api/generated.test.ts` fails when stale.
- B3: `ApiError` in `client.ts`, `store/toastStore.ts`, `shell/Toasts.tsx`; screens switched to it.
- Tests: full backend suite unchanged and green; `client.test.ts`, `toastStore.test.ts`, `generated.test.ts`.
- Done when: both suites are green, no module imports `wocai.store.commands` internals other than through the package, and no API type is hand-copied.

### TASK-052 — Model slice: compound agent, template, derived outputs, run index
- Backend: `store/canvas.py` (v2; no `workflow`, `output`, `data_out`), `store/commands/*` (no workflow node; `_agent_node_id`; partial `UpdateAgentSettings`; delete `CreateOutput`, `PinOutput`, `MaterializeOutputs`; `DeleteRun`; refusals; `PlaceFile`; `WriteRunState` terminal refresh), `store/store.py` (derived output views, run index, `_unplaced`, `NEVER_UNDOABLE`), `store/scaffold.py`, `store/layout.py`, `store/history.py`, `runtime/runs.py` (delete `_materialize`), `runtime/wiring.py`, `runtime/context.py` (deliverables), `api/objects.py`, `api/config.py`.
- Frontend (minimal adaptation, so the app works): regenerated types; `Canvas.tsx` renders stages and derived outputs inside the agent node with the existing styles; `WorkflowNode.tsx` deleted; `edgeRules.ts`; `Palette.tsx` (no workflow, no output); `client.ts` (no `createOutput`).
- Delete: `projects/phase2`, `projects/smoke`; `backend/tests/test_materialize.py`.
- Tests: `test_canvas`, `test_object_commands`, `test_scaffold`, `test_file_and_graph_commands`, `test_pin_output` (becomes a template-pin test), `test_place_file`, `test_undo_redo`, `test_reconcile`, `test_watcher`, `test_read_model` (derived outputs, broken chain edge, run index invalidation), `test_run_manager`, `test_wiring`, `test_stage_context`, `test_phase2_integration`, `test_api` (count), `test_config_api`; `edgeRules.test.ts`, `canvasStore.test.ts`.
- Done when: both suites green; the fake-LLM run resolves the docked output with no canvas write by the run; a template edit made in VS Code shows the new Output with no reconcile code; `grep -rn "CreateOutput\|PinOutput\|MaterializeOutputs\|data_out\|\"workflow\"" backend/wocai frontend/src` returns nothing.

### TASK-053 — Assistant backend: prompt, tools, attachments
- Modify: `assistant/tools.py` (`add_node` loses `output`; `update_node` settings gain `outputs`; `connect` loses `data_out`), `assistant/prompt.py` (five object types, three edges, the template, stage outputs, attachments), `api/assistant.py`, `store/transcript.py` (`attachments`), `assistant/service.py`; regenerated types.
- Tests: `test_assistant_canvas_tools`, `test_assistant_authoring_tools`, `test_assistant_placement`, `test_assistant_prompt`, `test_assistant_api`, `test_phase3_integration`, `test_phase4_integration`.
- Done when: both Phase 3 flows pass with a template instead of `data_out`, and a turn with an attachment names it in the context and after reload.

### TASK-054 — Frontend canvas: compound agent node
- Create: `canvas/nodes/AgentNode.tsx`, `inspector/OutputsEditor.tsx`. Modify: `canvas/Canvas.tsx`, `canvas/nodes/ObjectNode.tsx`, `canvas/stages.ts`, `inspector/Inspector.tsx` (summary; `StageList` moves into the node), `inspector/OutputPin.tsx`.
- Tests: `stages.test.ts`, `AgentNode.test.tsx`, `OutputsEditor.test.tsx`, `canvasStore.test.ts`.
- Done when: an agent renders as one node with its stage rows (with their stage outputs) and docked outputs; the template is edited from the inspector and undone as one step.

### TASK-055 — Shell: dockview layout (+ BUG-028)
- Create: `shell/Layout.tsx`, `shell/layout.ts`, `shell/ViewMenu.tsx`. Modify: `App.tsx`, `app.css`, `canvas/UnplacedTray.tsx`, runs and history panel wrappers.
- BUG-028: `store/history.py`, `runtime/runs.py` (`live_run_ids` with agent), `history/format.ts`.
- Tests: `layout.test.ts`, `App.test.tsx`, `test_history_log.py`, `history/format.test.ts`.
- Done when: panels dock, resize and close; the View menu reopens a closed panel; the layout survives a reload; a history entry names the agent and run.

### TASK-056 — Floating file windows and the stale-save guard
- Create: `store/windowStore.ts`, `windows/WindowLayer.tsx`, `windows/FileWindow.tsx`, `windows/ChipBar.tsx`, `windows/ConflictBar.tsx`. Modify: `inspector/FileEditor.tsx` (hosted by a window), open handlers in `Canvas.tsx`, tray, run monitor.
- Backend (A5): `store/commands/files.py` (`base_sha`), `store/store.py` (`GET /file` returns `sha`), `api/files.py`; `api/files.py` `GET /raw`; `store/store.py` `read_bytes`.
- Review: security-expert on `GET /raw` and the `base_sha` check.
- Tests: `windowStore.test.ts`, `FileWindow.test.tsx`, `test_file_and_graph_commands.py` (conflict), `test_api.py` (raw: type allow-list, headers, confinement).
- Done when: two files are open, one is minimized and restored, one is saved; a save over a newer disk edit is refused and each of Reload, Overwrite and Show diff works; a run file opens read-only; an image renders.

### TASK-057 — Assistant panel: polish and attachments
- Modify: `assistant/AssistantPanel.tsx`, `TurnItem.tsx`, `Composer.tsx`, `format.ts`; create `assistant/ToolCard.tsx`, `assistant/Markdown.tsx` (react-markdown + remark-gfm, no `rehype-raw`, default `urlTransform`), `assistant/AttachmentChip.tsx`.
- Tests: `assistantStore.test.ts`, `AssistantPanel.test.tsx`, `format.test.ts`.
- Done when: replies render as markdown, tool calls are collapsed cards, each turn shows its usage, Enter sends and Shift+Enter breaks a line, an attached input reaches the backend and renders after reload, and an image chip says the model sees only its name.

### TASK-058 — Open in VS Code, prominent
- Modify: `vscode/OpenInVsCode.tsx`, `vscode.ts`, placements in header, inspector, agent node, stage rows, windows, run rows, settings.
- Tests: `vscode.test.ts`, `OpenInVsCode.test.tsx`.
- Done when: with no host path, the first press from the header asks once inline, saves it, and later presses open links directly.

### TASK-059 — Look & feel and the dark redesign
- Modify: `app.css` (tokens, components), CodeMirror theme (oneDark adjusted to the surface scale), React Flow overrides (background, minimap, controls, edges), dockview theme overrides; header toolbar; node, window, chat, button and empty-state styles per the redesign brief; hover-revealed actions also on `:focus-within` and on the selected node (A7).
- Tokens (AA-checked by the architect; text values raised where the brief's failed):

  ```css
  --surface-0:#13131f; --surface-1:#1a1a2e; --surface-2:#222236; --surface-3:#2a2a3e; --surface-4:#32324a;
  --line-1:rgba(255,255,255,.06); --line-2:rgba(255,255,255,.12); --line-3:rgba(255,255,255,.20);
  --ink-1:rgba(255,255,255,.92); --ink-2:rgba(255,255,255,.60); --ink-3:rgba(255,255,255,.52);
  --accent:#6c8aec; --accent-hover:#7d9bf0; --accent-muted:rgba(108,138,236,.15); --accent-text:#8aa4f2; --on-accent:#13131f;
  --accent-agent:#8a9ad6; --accent-stage:#82b3a1; --accent-input:#b8946c; --accent-output:#a597d4; --accent-script:#8aab7c;
  --state-ok:#44aa99; --state-error:#e58585; --state-running:#6c8aec; --state-warning:#cc9966;
  --radius-s:4px; --radius-m:8px; --radius-l:12px;
  --space-xs:4px; --space-s:8px; --space-m:16px; --space-l:24px; --space-xl:32px;
  --shadow-s:0 1px 3px rgba(0,0,0,.3); --shadow-m:0 4px 12px rgba(0,0,0,.4); --shadow-l:0 8px 24px rgba(0,0,0,.5);
  --font-sans:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
  --font-mono:ui-monospace,"Cascadia Code",Consolas,monospace;
  ```
  Text on an `--accent` button uses `--on-accent`; accent-coloured text uses `--accent-text`.
- Tests: existing suites stay green; visual check on the dev stack.
- Done when: `grep` finds no hex/rgb/hsl literal in `frontend/src` outside `:root` (theme objects read `var(--…)`), every text token/surface pair in use meets 4.5:1, and every hover-revealed action is reachable by Tab.

### TASK-060 — Exit test, Playwright, docs
- Modify: `frontend/e2e/happy-path.spec.ts` (drop input → create agent → declare the output in the template → wire → run with the mock → the docked output resolves and opens in a file window; one drag from the palette through dockview), `backend/tests/e2e_backend.py`; create `.docs/plans/phase-6-exit-test.md`; update `.docs/architecture.md`, `.claude/CLAUDE.md`, READMEs; move TASK-049–060, BUG-028 and CR-006 to `todo_done.md`; append every defect found during the exit test to `.docs/todo.md` as a BUG for Phase 7 (TASK-061).
- Done when: all suites and the e2e pass, and no doc mentions a workflow node or `data_out` except as history in `todo_done.md`.
