# DONE — Wocai Completed Tasks & Bugs

Only DONE items. For open tasks, see `.docs/todo.md`.

---

## TASK — Features & Implementation

### Phase 1 — Skeleton (complete, exit-tested 2026-09-02)

See [`.docs/plans/phase-1-exit-test.md`](plans/phase-1-exit-test.md) for the
full run record (passed with two discrepancies, logged as BUG-001/BUG-002,
and a UI gap logged as BUG-003). All four of BUG-001 through BUG-004 have
since been fixed and are recorded below.

#### TASK-001 — Define the Phase 1 (Skeleton) implementation plan — *done 2026-09-02*

Delivered as [`.docs/plans/phase-1-skeleton.md`](plans/phase-1-skeleton.md):
repo source-tree layout, backend module split (`wocai/api/`, `wocai/store/`),
frontend app location, Docker dev setup, and task-by-task order of work. The
two `{{TODO}}` markers it named were settled by TASK-007/DOCS-001 once the
skeleton actually landed, not speculatively at plan time.

#### TASK-002 — Design the project store interface — *done 2026-09-02*

Delivered as `backend/wocai/store/paths.py` (path resolution + confinement,
the security gate) and the `Command`/`ProjectStore.apply()` shape in
`backend/wocai/store/commands.py` and `store.py` — one write path for every
mutation, the seam Phase 4's history hooks into at a single point.

#### TASK-003 — Phase 1: project store file backend + `canvas.json` — *done 2026-09-02*

Delivered as `backend/wocai/store/scaffold.py` (project/agent/stage folder
scaffolding + stubs), `backend/wocai/store/canvas.py` (`canvas.json` models,
atomic read/write, edge legality), and `backend/wocai/store/layout.py`
(numbered-stage-folder arithmetic). Tests: `test_scaffold.py`,
`test_canvas.py`, `test_layout.py`, `test_paths.py`.

#### TASK-004 — Phase 1: FastAPI API layer + WebSocket hub — *done 2026-09-02*

Delivered as `backend/wocai/api/{projects,objects,files,graph,ws}.py`,
`backend/wocai/hub.py` (WebSocket registry, per-project `seq`, broadcast),
and `backend/wocai/api/deps.py` (`current_author()`, the inert auth seam
every mutating route depends on). Tests: `test_api.py`,
`test_project_lifecycle.py`, `test_object_commands.py`,
`test_file_and_graph_commands.py`.

#### TASK-005 — Phase 1: React Flow canvas, palette, and inspector — *done 2026-09-02*

Delivered as `frontend/src/canvas/` (`Canvas.tsx`, `Palette.tsx`,
`nodes/ObjectNode.tsx`, `nodes/WorkflowNode.tsx`) and
`frontend/src/inspector/` (`Inspector.tsx`, `FileEditor.tsx` — CodeMirror 6,
not Monaco). Six-object palette with drag-to-create, typed-edge wiring,
node selection, delete-with-confirmation (two-step: remove from canvas,
then an explicit opt-in to also delete the backing file), workflow stage
sub-lists (reorder/insert/remove), and inspector saves through the same API
as every other mutation.

#### TASK-006 — Phase 1: Docker dev setup — *done 2026-09-02*

Delivered as `Dockerfile` (dev target) and `docker-compose.dev.yml`:
bind-mounted `./backend`, uvicorn `--reload`, backend on `127.0.0.1:8700`;
the Vite dev server (`npm run dev`, port 5173) proxies `/api` and `/ws` to
it. Production multi-stage image is Phase 5, TASK-041.

#### TASK-007 — Phase 1 exit test — *done 2026-09-02*

Delivered as [`.docs/plans/phase-1-exit-test.md`](plans/phase-1-exit-test.md)
and its harness, `.sdd/phase-1-skeleton/task-16-harness/verify.js`: built a
full project by hand end to end (agent, workflow, three stages incl. an
insert and a reorder, an attached script, two wired Inputs, a placeholder
Output) against the real dev stack in a real browser, restarted the
container (`down` then `up -d`, genuinely dropping and reconnecting the
WebSocket), and confirmed `canvas.json`'s node set and edges were
byte-for-byte identical before and after. **Passed with two discrepancies**
(logged as BUG-001, BUG-002) and one UI gap (BUG-003) — none blocking; all
recorded rather than smoothed over per run-report discipline.

#### TASK-009 — Phase 1: project lifecycle and project picker — *done 2026-09-02*

Delivered as `CreateProject`/`RenameProject`/`DeleteProject` in
`backend/wocai/store/commands.py`, routed through `backend/wocai/api/projects.py`,
and `frontend/src/projects/ProjectPicker.tsx` (list/create/rename/delete).
Tests: `test_project_lifecycle.py`.

#### TASK-010 — Phase 1: frontend canvas store + WebSocket client — *done 2026-09-02*

Delivered as `frontend/src/store/canvasStore.ts` (Zustand, server state
verbatim + local drag positions) and `frontend/src/api/ws.ts` (backoff
reconnect, full-resync trigger — never merges stale local state). Tests:
`canvasStore.test.ts`, `ws.test.ts`.

#### TASK-011 — Phase 1: missing-backing-file node state + reconcile — *done 2026-09-02*

Delivered as `_status_for` in `backend/wocai/store/store.py` (tri-valued
`ok`/`missing`/`placeholder`, computed fresh from disk on every read, never
cached into `canvas.json`), `RepointNode`/`RemoveNode` commands, and
`MissingReconcile` in `frontend/src/inspector/Inspector.tsx` (one-click
drop or re-point, no confirmation dialog — the file is already gone).
Tests: `test_reconcile.py`, `test_read_model.py`. The Phase 1 exit test
found two edges this coverage doesn't reach yet — see BUG-001, BUG-002.

#### TASK-012 — Phase 1: drag-and-drop file import into `files/` — *done 2026-09-02*

Delivered as `ImportFiles` in `backend/wocai/store/commands.py` (collision
handling via `_unique_name`, project-confined writes) and the OS-file-drop
branch of `Canvas.tsx`'s `onDrop`, which takes priority over the palette's
own `application/wocai-object` drag data. Tests:
`test_file_and_graph_commands.py`.

### Phase 2 — Runtime (complete, exit-tested 2026-09-03 / 2026-09-14)

See [`.docs/plans/phase-2-exit-test.md`](plans/phase-2-exit-test.md) for the
full run record: the automated half and the UI walk on 2026-09-03, the live
half against z.ai / `glm-5.3-flash` on 2026-09-14. Passed, with five
discrepancies logged as BUG-008 to BUG-012 in `.docs/todo.md`.

#### TASK-013 — Define the Phase 2 (Runtime) implementation plan — *done 2026-09-03*

Delivered as [`.docs/plans/phase-2-runtime.md`](plans/phase-2-runtime.md): 17
tasks, 122 steps, every code step carrying real code. Module split —
`store/config.py` (app config on `/data/config`, deliberately outside
`ProjectStore.apply` so no key can ever reach a Phase 4 history blob),
`wocai/models/` (the provider contract plus the one OpenAI-compatible adapter),
`wocai/runtime/` (executor, scope gate, tools, loop, wiring, context, report,
run manager), and two new route modules. The adapter interface is a
one-method Protocol so a native Anthropic adapter drops in without the runtime
noticing; streaming is explicitly deferred to Phase 3 rather than baked into
the loop.

Three structural decisions worth naming. `ProjectStore.apply` gains a **third
handler table** for commands that write files but never load the canvas —
without it, appending one `run.log` line per loop iteration would rewrite
`canvas.json` and broadcast a full project view dozens of times per stage. The
**loop knows nothing about the store**: it emits `LoopEvent`s to an injected
observer, which is the seam Phase 3's Assistant reuses. And run state lives in
`runs/<id>/run.json`, read back with `running` corrected to `interrupted` when
no task is actually running it — derived at read time, never rewritten, because
a read that repairs state is a canvas that lies.

The plan raised fourteen spec deltas, logged as CR-002. The user ruled on all
fourteen on 2026-09-03; six change what the spec says and are now in
`Wocai/SPEC.md`, amended after the behavior existed rather than ahead of it.

#### TASK-014 — Config store + model registry — *done 2026-09-03*

Delivered as `backend/wocai/store/config.py` and `backend/wocai/api/config.py`.
`ConfigStore` owns `/data/config`: `models.json` (a list of `ModelEntry` —
label, base URL, model name, sampling defaults, and exactly one key source) and
`app.json` (`AppSettings`: the Assistant's model, the host projects path, and
the `Defaults` rails). Both written tmp-then-rename, the same discipline
`canvas.json` uses. It is **deliberately not routed through
`ProjectStore.apply`**: `apply` writes inside a project root and is where Phase
4 appends a history entry with before-content blobs, so a key routed through it
would end up in `history/` inside a portable project folder. Keeping config out
of `apply` makes that impossible by construction. The frontend only ever
receives `ModelView`, which carries `key_set` and `key_file` and no key — no
last-4 hint either, since a value the UI never receives is a value it cannot
leak. Deleting an entry that agents still reference raises `model_in_use` (409)
with the referencing agents named in the envelope's `detail`, resolved by
`ProjectStore.agents_using_model`. CR-002 delta L is honored: an entry may name
an `api_key_file` in the config folder instead of carrying an inline key, so
the key already at `config/zai.key` was never copied into a second place;
`ConfigStore.resolve_key` is the one place a secret is read, and it reuses the
store's own resolver so a symlink planted in `config/` cannot escape it. Tests:
`backend/tests/test_config_store.py`, `test_config_api.py`.

#### TASK-015 — OpenAI-compatible model adapter — *done 2026-09-03*

Delivered as `backend/wocai/models/types.py` (the provider contract: `Message`,
`ToolSpec`, `ToolCall`, `Usage`, `ChatResponse`, `ModelError`, and the
`ModelAdapter` Protocol) and `backend/wocai/models/openai_compat.py` (the
single v1 adapter for `/chat/completions`, covering GLM/z.AI, OpenAI,
OpenRouter, Mistral, Copilot-style endpoints and local Ollama / LM Studio).
Chat completions with tool calling, bounded retry with backoff on 429/5xx, auth
failures surfaced immediately and never retried. Two shape decisions carry
weight: `ToolCall.arguments` stays raw JSON text so a model that emits
malformed arguments produces a recoverable tool error rather than an exception
inside the adapter, and `ModelAdapter` is one method — `complete`, non-streaming
in v1 — so a native Anthropic adapter is a new class and nothing in `runtime/`
changes. Tested against `backend/tests/mock_openai.py`, an in-process
OpenAI-compatible ASGI endpoint, in `backend/tests/test_model_adapter.py`.

#### TASK-016 — Model connection test + usage metering — *done 2026-09-03*

Delivered as `backend/wocai/models/manager.py` (`ModelManager.adapter_for`
builds a fresh adapter per call so a rotated key takes effect on the next run
rather than after a restart; one shared `httpx.AsyncClient` for the process,
closed in the app's lifespan) and `POST /api/config/models/{label}/test`, which
returns a `TestConnectionResult` or raises `model_unreachable` (502) with the
`ModelError` kind in `detail`. Metering lands in
`backend/wocai/store/runstate.py`: `Usage` accumulates per stage and per run
into `run.json`, and `ChatResponse.usage_reported` is carried through as
`usage_known` so a provider that sends no usage block (Ollama, LM Studio) makes
the report say the spend is unknown instead of a confident zero.

The live check against z.ai / `GLM-5.3-Flash` ran on 2026-09-03 and **confirmed
the key and the endpoint while finding the account empty**: `POST
/api/config/models/zai/test` against `https://api.z.ai/api/paas/v4` with
`api_key_file: zai.key` reached z.ai and came back with the provider's own
`429 {"error":{"code":"1113","message":"Insufficient balance or no resource
package. Please recharge."}}`. Not a 401, so the key is accepted and the base
URL and model name are correct. That blocked TASK-025's live half until
2026-09-14, when a GLM Coding Plan key (valid only on
`https://api.z.ai/api/coding/paas/v4`) tested `ok` in 1.8 s. The key was
never read, echoed, logged or serialized in the process.

#### TASK-017 — Script executor — *done 2026-09-03*

Delivered as `backend/wocai/runtime/executor.py`. Rails, all from SPEC §11: cwd
locked to the run folder, per-script timeout with escalating signals to the
whole process group, memory cap through POSIX `resource`, output-size cap with
truncation recorded rather than hidden, and a scrubbed child environment. It
runs as the non-root `wocai` user the Dockerfile creates. A crash returns its
traceback and exit code as a **tool result**, never as a run failure. This is
the one sanctioned exception to "only the project store touches disk", and the
module keeps the exception narrow on purpose: it opens no file, creates no
directory and renames nothing — it spawns a child in a folder the store already
made. Its docstring states plainly what the rails are *not*: scripts are not
isolated from the container and can read `/data/config`, which SPEC §11 accepts
for v1 and §16 defers. Tests: `backend/tests/test_script_executor.py`, one per
rail.

#### TASK-018 — Agent loop engine — *done 2026-09-03*

Delivered as `backend/wocai/runtime/loop.py` (`run_loop`) and
`backend/wocai/runtime/context.py` (the `Manifest` and stage-context assembly:
`soul.md`, the stage's `rules.md`, input/upstream/prior-stage/run/workspace/
stage-script files as **paths, not inlined content**, a working agreement, and
the tool descriptions). One model call is one iteration; a reply with words and
no tool call earns a nudge rather than ending the stage; a terminal tool ends
the whole batch so a finished stage cannot keep writing files (CR-002 delta J).
The engine **knows nothing about the store, run folders, reports or the
canvas** — it takes a conversation, a `Toolset` and a `Budget` and returns a
`LoopOutcome`, emitting `LoopEvent`s to an injected observer. That is
deliberately the seam Phase 3's Assistant reuses instead of forking a second
engine that drifts. A `ModelError` propagates untouched, because infrastructure
breakage is a run-level decision. Tests: `backend/tests/test_agent_loop.py`,
`test_stage_context.py`.

#### TASK-019 — Agent toolset and scope enforcement — *done 2026-09-03*

Delivered as `backend/wocai/runtime/tools.py` (the six tools — `read_file`,
`write_file`, `list_files`, `run_script`, `finish_stage`, `fail_stage` — behind
the `Toolset` Protocol, with a read cap so a huge file cannot become an
unrecoverable provider 400) and `backend/wocai/runtime/scope.py` (`AgentScope`).
The gate is two checks in order, always: `resolve_in_project` first, then
containment of the **resolved** path inside the **resolved** allowed roots — a
path is in scope because of where it ends up, not how it was spelled, which is
what catches a symlink that never leaves the project but does leave the agent.
Three verbs rather than one: read (workspace, run folder, own workflow, the
exact wired inputs and upstream outputs), write (workspace and run folder,
minus the runtime-owned `run.json` / `run-report.md` / `run.log`, CR-002 delta
C), and execute, which is narrower than read because a stage's `scripts/`
folder is runnable but never writable. Refusals raise `out_of_scope` (403) and
name the roots the agent may use instead, since self-recovery only works if the
agent is told enough to correct itself. Tests:
`backend/tests/test_agent_scope.py` (every out-of-scope path, `..` traversal
and symlink escape) and `test_agent_tools.py`. One limit found and recorded
rather than quietly accepted: BUG-005, hard links.

#### TASK-020 — Budget and iteration rails — *done 2026-09-03*

Delivered as `Budget` in `backend/wocai/runtime/loop.py`, `Defaults` in
`backend/wocai/store/config.py`, and the per-agent override path —
`Budgets`/`AgentSettings`/`UpdateAgentSettings` in
`backend/wocai/store/commands.py`, written to `agent.json` and edited through
`PATCH /api/projects/{id}/agents/{agent}/settings`. `RunManager._drive` reads
`app_settings().defaults` per run, so an edited budget takes effect on the next
run without a restart. Both rails are checked **before** the model call, not
after: a budget that only notices a breach after paying for it is a report, not
a rail. The token check is skipped entirely when the provider reports no usage
(CR-002 delta I), because enforcing a limit on numbers nobody has would stop
runs at an arbitrary point. A breach ends the stage with the cause spelled out
in the outcome and the report. Known gap recorded rather than papered over:
BUG-006 — the *script* limits are read once at startup and need a restart,
which the two budget rails do not.

#### TASK-021 — Run orchestration — *done 2026-09-03*

Delivered as `backend/wocai/runtime/wiring.py` and
`backend/wocai/runtime/runs.py` (`RunManager`). `resolve_wiring` is a pure
function over the project view — it needs no disk of its own, which is what
keeps the runtime from learning the folder layout — and it refuses rather than
proceeding when something wired in is not there, raising
`upstream_not_produced` (409) that **names what must run first**, Req_Extractor's
rule generalized. `start` creates `runs/<run-id>/`, writes the report header and
the first `run.json`, then returns immediately and drives the run as a
background task, so the UI renders "running" instead of holding an HTTP request
open for minutes. Stages execute in order; a failure halts at its stage and
keeps every file produced so far, including failed attempts. `resume`
re-resolves the wiring (CR-002 delta E, because SPEC §6's repair flow fixes a
bad input and re-runs) and restarts at the first unfinished stage, refusing if
that stage was renamed away. Cancel and interrupt are handled too:
`ProjectStore.read_run` reports a stale `running` as `interrupted` at read time
and never writes the correction back. Tests:
`backend/tests/test_wiring.py`, `test_run_manager.py`, `test_run_store.py`.

#### TASK-022 — Run report and run log — *done 2026-09-03*

Delivered as `backend/wocai/runtime/report.py` — pure text, no disk — and the
`AppendFile` command that writes it. Every stage **attempt** appends its own
`## Stage <nn> — <date>` section built from the `finish_stage` / `fail_stage`
payload, with `(FAILED)` / `(CANCELLED)` suffixes and a machine-readable footer
(CR-002 delta F, now in SPEC §5). A resumed stage adds a second section rather
than replacing the first, so the trail shows what actually happened rather than
only how it ended (delta E). `run.log` captures the loop trail — iterations,
tool calls, tool results — fed by the `LoopEvent` observer the run manager
injects. All three runtime-owned files are listed in
`backend/wocai/store/runstate.py`'s `RUNTIME_OWNED` and refused to the agent's
`write_file`, because a run that can edit its own trail has no trail. Tests:
`backend/tests/test_run_report.py`.

#### TASK-023 — Output materialization and canvas linking — *done 2026-09-03*

Delivered as `MaterializeOutputs` and `DeleteRun` in
`backend/wocai/store/commands.py`, plus the widened
`ProjectStore._unplaced`. Only files the agent **declared** through
`finish_stage` become Output nodes (CR-002 delta B, ruled 2026-09-03 and now in
SPEC §5) — a chatty agent's `v1.py` and `tmp.csv` no longer land on the canvas
every run. Placeholder Output nodes wired before any run resolve on completion
by name; everything else a run produced stays on disk, is named in the report,
and surfaces in the unplaced-files tray, which now covers each agent's **latest**
run as well as `files/`. Only the latest, deliberately: every run of every agent
would grow without bound and bury today's work. `DeleteRun` is the explicit
escape hatch SPEC §7 describes for run files, and it puts every node that
pointed into the deleted run back to the truth — re-pointing to a surviving
**successful** run's file, or back to a placeholder if a human wired it, or
removing the node if the run itself created it and nobody ever wired it. A
failed run's file is never fallen back to. Tests:
`backend/tests/test_materialize.py`.

#### TASK-024 — Run monitor + run WebSocket events — *done 2026-09-03*

Delivered as `backend/wocai/api/runs.py` (start / list / get / resume / cancel /
delete, and the `RunView` shape), the `run.changed` broadcast wired in
`backend/wocai/main.py`, and the frontend's `src/api/runTypes.ts`,
`src/store/runStore.ts`, `src/runs/RunMonitor.tsx`, `src/runs/RunReport.tsx`,
`src/inspector/AgentSettings.tsx` (model choice, budget overrides, the Run
button, this agent's runs) and the running/failed states in
`src/canvas/nodes/ObjectNode.tsx`. `run.changed` carries the **whole** `RunView`
rather than a delta, produced by the same `run_view` function `GET` uses, so
the frontend keeps one reader and a client reconnecting mid-run replaces rather
than reconciles. A live run also guards structural edits: renaming, reordering
or deleting anything while that agent's run is in flight raises
`run_in_progress` (409), checked at the route layer so Phase 3's Assistant is
covered by the same check without needing its own. Tests:
`backend/tests/test_run_api.py`, `test_live_run_guards.py`, and
`frontend/src/store/runStore.test.ts`.

**Verification caveat, stated rather than glossed:** the plan's Task 15 lists
hand-verification steps in a browser for this UI, and **they were never
performed** — no agent in the 2026-09-03 session had a browser-driving tool.
The code typechecks (`tsc -b --noEmit`, clean) and the store logic is unit
tested, but the screens have not been driven. Unverified, not passed. Tracked
in TASK-025.

#### TASK-025 — Phase 2 exit test + manual live smoke — *done 2026-09-14*

Delivered in three parts, on two dates, all recorded in
[`.docs/plans/phase-2-exit-test.md`](plans/phase-2-exit-test.md).

*Automated — 2026-09-03.* `backend/tests/test_phase2_integration.py`: two tests
that build a project through the real API and drive it end to end with
`backend/tests/fake_llm.py` supplying scripted tool calls; the first through a
deliberately crashing script to a finish with the declared output on the
canvas, the second a resume from a failed stage. Nothing but the model is
faked; no token is spent.

*The UI — 2026-09-03.* The plan's Tasks 14 and 15 hand-verification steps
walked in a headless Chromium against the live dev stack: 16 checks, 16
passed, harness at `.sdd/phase-2-runtime/verify.js`. One real defect found
and fixed (budget fields overflowing the inspector column).

*Live — 2026-09-14.* Blocked for eleven days on provider credit (`429 1113
Insufficient balance`), then run once the z.ai account had a GLM Coding Plan.
That plan's key works only on `https://api.z.ai/api/coding/paas/v4`, so the
`zai` entry's base URL was changed through the config API; nothing else in
the app changed. Project `projects/phase2/` — a 12-row CSV, agent `extractor`,
stages `10-extract` and `20-report` — was built through the API and run four
times against `glm-5.3-flash`: a clean run (which recovered on its own from a
path error the model made — an unplanned self-recovery), the forced crash
through an attached script with a real `TypeError` (recovered in 6
iterations), the forced failure (input removed on disk: node `missing`, run
refused with `409 upstream_not_produced` naming the file, no token spent), and
a mid-run backend restart (`run.json` untouched on disk, the API reads
`interrupted`, resume completes as attempt 2). Every run report was judged
against `run.log` and found truthful. About 148,000 tokens in total, all
manual, none from an automated test. Five discrepancies logged as BUG-008 to
BUG-012, none fixed in that pass.

### Phase 3 — Assistant (complete, exit-tested 2026-09-16)

See [`.docs/plans/phase-3-assistant.md`](plans/phase-3-assistant.md) for the
full plan. Both SPEC §15 exit flows ran once, under the fake LLM, in
`backend/tests/test_phase3_integration.py`: "add an extractor agent wired to
this PDF and run it" (one Assistant turn builds a 3-stage agent, writes its
soul and stage 10's rules, wires the dropped PDF, sets its model, adds and
wires an Output, starts and waits on the run, reports on it) and "look at
what failed and fix it" (a run planted to fail on a `TypeError` in an
attached script; a second turn reads the report and log tail, reads and
patches the script, resumes the run, waits, and reports). Both tests through
the real HTTP API, store, run manager, loop, both toolsets, the scope gate
and real subprocesses — nothing but the two models is faked. Passed on the
first run; no discrepancy logged.

#### TASK-026 — Define the Phase 3 (Assistant) implementation plan — *done 2026-09-16*

Delivered as [`.docs/plans/phase-3-assistant.md`](plans/phase-3-assistant.md):
10 tasks, 83 steps, in the Phase 2 plan's format, designed with the
architect agent and written after the user ruled on its twelve spec deltas
(CR-003). The decisions that shape it: an Assistant turn runs on the same
`run_loop` an agent stage runs on, with a new `AssistantToolset` (fourteen
tools, no `run_script`) and two small, recorded changes to the loop
(`text_ends_loop`, `LoopEvent.content`); every mutation is a
`ProjectStore.apply` with `Author(kind="assistant", id=<turn-id>)` — the
same commands the routes apply, and Phase 4's transaction key; turn
progress reaches the panel as `assistant.changed` events on the existing
hub, one per reply, tool call and result, no token streaming; the
conversation persists in a store-owned `assistant/` folder (`transcript.md`,
`transcript.jsonl`, `assistant.log`); the changelog is built server-side
from the turn's `Change` list. Both SPEC §15 exit flows are scripted under
the fake LLM with two models (Assistant and agent) and read ids back from
tool results. The plan also fixes BUG-008 in the command handler (Task 2),
moves the live-run guard onto `RunManager` so the toolset can share it
without importing the API layer (Task 4), and closes one gap in the built
frontend — the inspector did not refresh a file the Assistant rewrote
(Task 9). Persistent Assistant memory, asked for during the ruling, is
TASK-048 for a later phase.

#### TASK-027 — Assistant system prompt — *done 2026-09-16*

Delivered as `backend/wocai/assistant/prompt.py`. `build_turn_context`
assembles one system message from five constants — `IDENTITY`,
`OBJECT_MODEL` (the six node types, four edge types, and what a run does),
`HOUSE_STYLE` (the twelve rules inherited from `archive/extractor/`: numbered
stages with gaps, one `rules.md` per stage, run-report discipline, "stop and
name what must run first", and the rest), `WORKING_AGREEMENT` (how to use the
tools to build and repair), and the configured models — plus the project
snapshot `get_canvas` would return, then feeds back up to the last 20 prior
turns as plain text (`PRIOR_TURNS_CAP`) and the new user message. No tool
trail is replayed; the Assistant re-reads the present with `get_canvas`
instead (CR-003 delta 12). Tests: `backend/tests/test_assistant_prompt.py`.

#### TASK-028 — Assistant canvas tools — *done 2026-09-16*

Delivered in `backend/wocai/assistant/tools.py`'s `AssistantToolset`:
`get_canvas`, `add_node` (agent/stage/script/output — not input, the tool
refuses and points at dropping the file), `update_node` (name, model +
budgets, stage order, or re-point — one thing per call), `remove_node`,
`connect`, `disconnect`, `move_node`. `backend/wocai/assistant/placement.py`
picks a position when the model does not give one, mirroring the canvas's own
drop offsets so an Assistant-added node lands where a dragged one would. Every
call is the same `Command` the matching HTTP route applies, through
`ProjectStore.apply`. Tests: `backend/tests/test_assistant_canvas_tools.py`,
`test_assistant_placement.py`.

#### TASK-029 — Assistant authoring and run tools — *done 2026-09-16*

Delivered in the same `AssistantToolset`: `read_file`/`write_file` reach any
project file except the runtime-owned `run.json`/`run-report.md`/`run.log`
inside a run folder and `agent.json` (CR-003 delta 2 — `update_node` is the
door to a model label, so it is checked against the registry), `list_files`,
and the run tools `start_run`, `resume_run`, `wait_for_run` (blocks on
`RunManager.wait`, capped at 600 s), `get_run_status`. Unlike an agent, the
Assistant carries no `AgentScope` — only the store's own project confinement
applies, which is what "any project file" in SPEC §6 means in code. Tests:
`backend/tests/test_assistant_authoring_tools.py`.

#### TASK-030 — Assistant chat panel with streaming — *done 2026-09-16*

Delivered as `backend/wocai/assistant/service.py` (`AssistantService`: one
turn is one background task, mirroring `RunManager` — `start` returns as
soon as the turn exists, an observer appends every `LoopEvent` to
`assistant.log` and broadcasts a live `TurnView` as `assistant.changed`, a
supervisor makes the final record true however the turn ends), `POST/GET
/api/projects/{id}/assistant/turns` and the cancel route in
`backend/wocai/api/assistant.py`, and the frontend's
`frontend/src/assistant/` (`AssistantPanel.tsx` docked right/bottom/hidden,
`Composer.tsx` disabled with a "choose a model" placeholder when none is
configured, `TurnItem.tsx`, `Greeting.tsx` for the empty state) plus
`frontend/src/store/assistantStore.ts`, fed by `assistant.changed` over the
same `/ws` the canvas and run events use — one frame per reply, tool call and
result (CR-003 delta 3: per-event, not token-level). Tests:
`backend/tests/test_assistant_service.py`, `test_assistant_api.py`,
`frontend/src/store/assistantStore.test.ts`.

#### TASK-031 — Turn changelog in chat — *done 2026-09-16*

Delivered as `backend/wocai/assistant/changelog.py`'s `summarize`: turns a
turn's `Change` list into one line ("added Agent 'extractor' + 3 stages,
wired source.pdf → extractor, wrote soul.md, rules.md"), grouping stage
creation under the agent that owns it and consecutive writes into one
`wrote a, b` clause rather than listing every command. `TurnItem.tsx` renders
it under the reply. Becomes the undo unit once Phase 4 lands (TASK-037).
Tests: `backend/tests/test_assistant_changelog.py`.

#### TASK-032 — Phase 3 exit tests and housekeeping — *done 2026-09-16*

Delivered as `backend/tests/test_phase3_integration.py` (two tests, both SPEC
§15 flows, described at the top of this Phase 3 section) and
`from_last_result` in `backend/tests/fake_llm.py` — reads a mutating tool's
JSON result back out of the conversation the way the model would, since a
scripted turn cannot know a node id or a run id the store is about to mint.
Both tests passed on the first run; no defect found in the Phase 3 code
under test. `Wocai/SPEC.md` amended for the four CR-003 deltas (§3, §6, §9,
§15), `.docs/architecture.md` brought current, and this file and
`.docs/todo.md` updated to close out Phase 3.

### Phase 4 — History (complete, exit-tested 2026-09-17)

See [`.docs/plans/phase-4-history.md`](plans/phase-4-history.md) for the
full plan and [`.docs/plans/phase-4-exit-test.md`](plans/phase-4-exit-test.md)
for the run record. Both SPEC §15 exit flows ran on 2026-09-17, under the
fake LLM, in `backend/tests/test_phase4_integration.py`: one Assistant turn
that builds and wires a 3-stage agent is undone in one step and redone; the
same turn plus a run is refused until the run is deleted, then undone; an
edit and a deletion made straight on disk are recorded by the watcher with
true before-content and undone without echo. Through the real HTTP API,
store, history log and blobs, mirror, watcher, run manager, loop and both
toolsets — nothing but the two models is faked. The host bind mount was
checked by hand the same day (polling: an entry within 2.3 s; native
inotify: nothing). One defect found by the exit test and fixed in the same
pass.

#### TASK-040 — Define the Phase 5 (Polish & hardening) implementation plan — *done 2026-09-18*

Delivered as [`.docs/plans/phase-5-polish.md`](plans/phase-5-polish.md):
8 tasks, designed with the architect agent on 2026-09-17; its fifteen spec
deltas ruled by the controller (CR-005) under the user's standing
delegation. The shape: the production image adds one static mount after
the routers (`api/static.py`), the compose file binds localhost and
defaults the watcher to polling; the run manager's observer becomes the
one accumulator of spend so `run.json` is live and records the rails each
stage ran under; `PinOutput` joins the canvas handlers; the first-run flow
is a screen over two existing GETs and ends by creating the first project;
"Open in VS Code" is one pure function over `host_projects_path`; the
Assistant's memory is two Markdown files (project, app-wide) read into the
turn context and kept by `remember`/`forget`; the store fixes land where
the defects are (`apply` records partial entries, `history/` is validated
at load, a hand-edited `canvas.json` carries node-level deltas); the
browser test runs a second backend on a temporary root against the
scripted mock; the SPEC §11 audit closes the phase. Delivers TASK-041 to
TASK-048 and BUG-006, 007, 010 to 022.

#### TASK-033 — Define the Phase 4 (History) implementation plan — *done 2026-09-16*

Delivered as [`.docs/plans/phase-4-history.md`](plans/phase-4-history.md):
6 tasks, 51 steps, designed with the architect agent; its fifteen spec deltas
ruled by the controller (CR-004) under the user's standing delegation. The
shape: before-content is captured by construction — every handler in
`commands.py` writes through a recording facade `Tx` that stores the old
bytes in a content-addressed blob store under `history/blobs/` and records
one op per disk effect; canvas changes are captured by diffing the in-memory
canvas inside `apply`; the log is `history/log.jsonl`, appended inside the
project lock after the write it describes. An undo is one new command,
`Revert`, applied through the same `apply` (so it is itself an entry and
redo is the revert of an undo entry); the cursor is derived from the log.
Conflicts with later non-undoable writes are refused with
`history_conflict`, skippable with `force`. The watcher (`watchfiles`,
inside the store) applies `ReconcileDiskChange` through `apply` with
before-content from a mirror of the last-known state; echo suppression is by
content hash under the project lock; a startup scan catches offline edits.
Assistant turns are transactions by author id, undone as one linear step
(the turn and everything undoable after it). `PlaceFile` gives the unplaced
tray its drag. Caps in `Defaults` with pruning and blob GC.

#### TASK-034 — History log + content blobs — *done 2026-09-16*

Delivered as `backend/wocai/store/history.py` (`FileOp`, `CanvasOp`,
`HistoryEntry`, `Cursor`, `BlobStore`, `LogFile`, `HistoryIndex` with
`derive`, `canvas_diff`, `describe`, `build_entry`) and
`backend/wocai/store/tx.py` — the recording facade `Tx` (`write_bytes`,
`write_text`, `write_atomic`, `append_text`, `unlink`, `mkdir`, `rmtree`,
`move`) that snapshots before-content into `history/blobs/` and records one
op per disk effect. Every handler in `commands.py` and `scaffold.py` now
takes a `Tx` instead of a root path; `ProjectStore.apply` builds one per
command, diffs the canvas, appends the entry to `history/log.jsonl` inside
the lock and carries it on `history.changed`. Trail writes and the project
lifecycle produce no entry; a run's entries are recorded but never
captured. The four caps are `Defaults` fields. Tests:
`backend/tests/test_history_log.py`, `test_tx.py`; the whole existing
command suite is the net for the refactor.

#### TASK-035 — Undo/redo engine, API and UI — *done 2026-09-16*

Delivered as `backend/wocai/store/revert.py` (`Conflict`, `dry_run` on a
simulated view of disk and canvas that writes nothing, `apply_reverse`
through the same `Tx`), the `Revert` command (`undo_of`, `skipped`),
`ProjectStore.undo` / `redo` / `undo_range` / `history_status`, and
`backend/wocai/api/history.py` — `GET /history`, `POST /history/undo` and
`/redo` with `expect` and `force`, each guarded against a live turn or a
live run on a touched agent — plus the five 409 codes in `main.py`. An undo
is itself an entry; redo is the revert of an undo; the cursor is derived.
Conflicts are refused with `history_conflict` naming what and who, and can
be skipped with `force`. Frontend: `api/historyTypes.ts`,
`store/historyStore.ts`, `history/HistoryControls.tsx` (Undo / Redo /
History, the Ctrl-Z family), `history/HistoryPanel.tsx`,
`history/ConflictDialog.tsx`, `history/format.ts`. Tests:
`backend/tests/test_undo_redo.py`, `test_history_api.py`;
`frontend/src/store/historyStore.test.ts`, `history/format.test.ts`.

#### TASK-036 — File watcher: disk-edit capture and reconciliation — *done 2026-09-16*

Delivered as `backend/wocai/store/watcher.py` (`ProjectWatcher`: one
`watchfiles.awatch` over the projects root, started in `main.py`'s lifespan
after the startup scan `reconcile_all`; paths grouped per project and
author; a workspace path of an agent with a live run is the run's) and
`backend/wocai/store/mirror.py` (`Mirror`: the last-known state per surface
file in `history/mirror.json`, bytes in the blob store up to 1 MiB — the
before-content of a disk edit). The watcher writes nothing: every change is
a `ReconcileDiskChange` through `apply`, echo-suppressed by content hash
under the project lock; a run reconciles its own workspace when it ends.
`PlaceFile` and `POST /projects/{id}/nodes` give the unplaced tray its drag.
`WOCAI_WATCH_FORCE_POLLING` / `WOCAI_WATCH_POLL_MS` in `settings.py`;
`docker-compose.dev.yml` forces polling because the Windows bind mount
delivers no inotify events. Tests: `backend/tests/test_mirror.py`,
`test_watcher.py` (real `watchfiles` on `tmp_path` in the container),
`test_place_file.py`.

#### TASK-037 — Assistant turns as transactions — *done 2026-09-16*

Delivered as `ProjectStore.undo_turn` — the turn's own entries (author
`assistant/<turn-id>`) plus everything undoable after them, one `Revert` —
and `POST /projects/{id}/history/undo-turn` in `backend/wocai/api/history.py`.
A turn is recorded as `running` from its start (`AssistantService.start`);
`list_turns` keeps the last line per turn and reads a `running` record with
no live task as `interrupted`. `TurnItem.tsx` carries "Undo this turn…"
with the count of later changes that go with it, and the conflict dialog.
Tests: `backend/tests/test_undo_turn.py`, additions to
`test_transcript_store.py` and `test_assistant_service.py`;
`frontend/src/assistant/format.test.ts`.

#### TASK-038 — History caps and pruning — *done 2026-09-17*

Delivered as `HistoryIndex.prune` (`backend/wocai/store/history.py`): after
an `apply` that crosses `history_max_entries` or `history_max_bytes` (bytes
of entry-referenced blobs, tracked incrementally), the oldest entries are
dropped, the log rewritten, and `BlobStore.collect` unlinks every blob no
surviving entry and no mirror copy references. A file over
`history_blob_cap_bytes` is recorded but not reversible, with the reason;
the panel's footer states the boundary. The four caps are editable in
Settings. Tests: `backend/tests/test_history_pruning.py`.

#### TASK-039 — Phase 4 exit test — *done 2026-09-17*

Delivered as `backend/tests/test_phase4_integration.py` (three tests,
described at the top of this Phase 4 section) on the shared
`backend/tests/phase_harness.py` (lifted from the Phase 3 exit test;
`make_world(watch=True)` starts the watcher as the lifespan does), the
run record `.docs/plans/phase-4-exit-test.md` with the host bind mount
check, and the housekeeping: `Wocai/SPEC.md` amended for the seven approved
CR-004 deltas (§6, §7, §10), `.docs/architecture.md` brought current, and
this file, `.docs/todo.md` and `.claude/CLAUDE.md` updated to close out
Phase 4. The test found one defect: a conflict's "changed since" message
named the newest logged entry that touched the path even when that entry
had left the file exactly as expected and the real change was an
unrecorded deletion on disk. Fixed in `backend/wocai/store/revert.py`
(`_changed_by`), with a regression test in `test_undo_redo.py`.

### Phase 5 — Polish & hardening (complete, exit-tested 2026-09-18)

See [`.docs/plans/phase-5-exit-test.md`](plans/phase-5-exit-test.md) for the
run record and [`.docs/plans/phase-5-polish.md`](plans/phase-5-polish.md) for
the plan (8 tasks; the fifteen spec deltas ruled as CR-005). v1 is complete
per SPEC §15.

#### TASK-041 — Production multi-stage image + compose — *done 2026-09-18*

Delivered as the four-stage `Dockerfile` (`frontend-build`, `base`, `dev`,
`runtime`) and `docker-compose.yml`: the runtime image installs `wocai` and
the curated script libraries non-editably, ships the built frontend at
`/app/static` (served by `wocai/api/static.py`, mounted after both
routers, SPA fallback, cache headers), runs as uid 1000 with `init`,
`no-new-privileges` and every capability dropped, a Python healthcheck,
`--timeout-graceful-shutdown 3`, and `chown` scoped to `/data`. The compose
file binds `127.0.0.1:8700`, mounts `./projects` and `./config`, and sets
`WOCAI_WATCH_FORCE_POLLING=1` (CR-005 delta 2). The backend logs its
watcher mode at startup; `TrustedHostMiddleware` and an Origin guard
(`WOCAI_ALLOWED_HOSTS`) close the DNS-rebinding and CSRF paths the audit
found. BUG-007 fixed with it (the hub's close sentinel + uvicorn's
graceful-shutdown cap). Tests: `test_static.py`, `test_ws_shutdown.py`,
`test_origin_guard.py`; the image checked by hand
(`.docs/plans/phase-5-exit-test.md`).

#### TASK-042 — First-run setup flow — *done 2026-09-18*

Delivered as `frontend/src/setup/Setup.tsx` over the app-settings store
(`store/appStore.ts`): shown instead of the picker when no model or no
Assistant model is configured (`setup.ts`: `needsSetup`, `setupStep`),
skippable for the session; add a model (the existing `ModelForm`), test
the connection (a failure does not block), choose the Assistant's model
and the optional host projects path in one save, then create the first
project and land on its empty canvas with the greeting (CR-005 delta 3).
No new backend route. Tests: `setup.test.ts`, `appStore.test.ts`; the
flow run by hand in the exit test.

#### TASK-043 — "Open in VS Code" deep links — *done 2026-09-18*

Delivered as `frontend/src/vscode.ts` (`vscodeFileUrl`: scheme fixed,
host path in the host's own form, backslashes to slashes, `.`/`..`
segments dropped, every segment percent-encoded) and
`vscode/OpenInVsCode.tsx`, placed on the project header, the agent pane,
the inspector's file header and the run links; disabled with a hint and a
jump to Settings until `host_projects_path` is set (CR-005 delta 4). No
path literal with a username anywhere. Tests: `vscode.test.ts`.

#### TASK-044 — Budget and spend UI — *done 2026-09-18*

Delivered on both sides. Backend: the run manager's observer is the one
accumulator of spend, so `run.json` and `run.changed` are live per model
call (BUG-012); `run.json` records `budget`, `script_limits` (resolved at
every stage's start — BUG-006) and each stage's `ended_by`; a running
stage of an interrupted run reads `interrupted`, resume writes the
`(INTERRUPTED)` section and a `[resume]` line (BUG-010); `Budget` moved to
`store/runstate.py`; `ScriptExecutor.run(..., limits=)`. Frontend: the
stage timeline shows spend against the budget while a stage runs and a
hard-stop sentence chosen by `ended_by` naming the rail and both numbers
(`runs/stageTimeline.ts`, `StageTimelineView.tsx`); the app defaults are
bounded (`gt=0`). Tests: `test_run_manager.py`, `test_run_store.py`,
`test_script_executor.py`, `stageTimeline.test.ts`, `runStore.test.ts`.

#### TASK-045 — Run monitor UX polish — *done 2026-09-18*

Delivered: the stage timeline (status glyph, attempt, iterations against
the limit, spend against the budget, duration, reason or hard stop) in
the run monitor and the agent pane; run links (report, log, the run
folder's listing through the new read route `GET /projects/{id}/dir`,
each file in the inspector's read-only view, the VS Code button); Output
pinning (`Node.pinned_run`, `PinOutput`, `POST /nodes/{id}/pin`, the
inspector's pin control, the Assistant's `update_node(pinned_run)`;
CR-005 delta 8); and BUG-011 (`layout.child_position` places a
run-created node clear of the workflow node). Tests: `test_pin_output.py`,
`test_materialize.py`, `test_api.py`, `canvasStore.test.ts`.

#### TASK-046 — Playwright happy path — *done 2026-09-18*

Delivered as `frontend/e2e/happy-path.spec.ts` (`npm run e2e`, Chromium):
drop an input, drop an agent, wire them by a handle drag, add a stage,
choose the model, run, and see the Output node appear — against
`backend/tests/e2e_backend.py`, a second backend in the dev container on
a temporary root (refuses `/data/*` and relative roots) with
`MockOpenAI(policy=…)` playing the agent (CR-005 delta 10). The only key
string is `e2e-not-a-key`; `npm test` never runs it. It found BUG-023 on
its first runs. Tests: the e2e, `test_mock_openai.py`,
`test_e2e_backend.py`.

#### TASK-047 — Security rails audit — *done 2026-09-18*

Done by the security-expert agent over the ten-item SPEC §11 surface
(`.sdd/phase-5-polish/audit.md`, kept as `.docs/plans/phase-5-audit.md`):
3 Important, 8 Minor, 13 Notes. Fixed in the same pass: no Host/Origin
check (DNS rebinding could send a configured key to an attacker's host
through the test-connection route; simple-request CSRF could start runs)
→ `TrustedHostMiddleware` + an Origin guard on mutating routes and `/ws`;
the executor's group kill never fired once the script had exited (an
orphaned helper survived and the result lied) → unconditional `killpg`
and honest reporting; resume ran where `run.json` said, not where the
folder is (a copied project resumed into the original) → the route is the
identity; `Node.path` validated at read; case-insensitive runtime-owned
check for the Assistant; the secret guard on the Assistant's `write_file`
onto the memory file and on chat text; a bad symlink no longer aborts a
reconcile batch; bounded rails; compose/image hardening; config files
0600. Left open as BUG entries: BUG-024 (no backend lockfile), BUG-025 (a
key embedded in `base_url` is displayed); BUG-005 stays §16. Every
earlier per-task security pass (Tasks 1, 2, 4, 5, 6) is in
`.sdd/phase-5-polish/`.

#### TASK-048 — Assistant persistent memory — *done 2026-09-18*

Delivered (CR-005 deltas 14, 15) as two Markdown files of dated bullets:
`assistant/memory.md` in the project (the one human-writable file in the
store-owned `assistant/` folder, exempted in `assert_writable` by exact
resolved path; on the watcher's surface; written through `apply`, so
undoable with the turn) and `config/assistant-memory.md` (app-wide, across
projects, through `ConfigStore`, not undoable — the UI says so). Tools
`remember(scope, fact)` / `forget(scope, fact)` (sixteen tools now); both
files in the system prompt, tail-capped at 8 KiB, with a memory paragraph
in the working agreement; `ConfigStore.contains_secret` refuses a memory
write that holds a configured key on every writer (the tools, `PUT
/file`, `PUT /config/memory`) and the Assistant refuses to start while a
memory file holds one. UI: the Memory drawer in the chat panel and the
app-wide editor in Settings. Tests: `test_assistant_memory.py`,
`test_paths.py`, `test_config_store.py`, `test_assistant_prompt.py`,
`test_watcher.py`, `test_phase3_integration.py`.

### Phase 6 — UI Overhaul (complete, exit-tested 2026-09-24)

#### TASK-049 — SPEC amendments for Phase 6 — *done 2026-09-23*

Applied CR-006 S1–S17 to `Wocai/SPEC.md`: the amendment paragraph; six
object types, five of them canvas nodes (R7 as revised — `.claude/rules/rules.md`
unchanged); the object and edge tables without `Agent → Output`; the output
template in `agent.json` as the only source of Outputs, pins in the template,
stage outputs on the stage row; `canvas.json` without workflow or output
nodes; the dockable shell, file windows and the stale-save guard (§4); runs
that do not change the canvas and the stage context's deliverables (§5);
Assistant tools, attachments and paging (§6); template edits as file edits
(§7); the frontend stack (§9); tray sources, broken chain edges and save
conflicts (§12); the browser test (§13); Phases 6 and 7 (§15). Also updated
`.claude/agents/frontend-developer.md`'s canvas description.

#### TASK-050 — Assistant replies persist, show and page — *done 2026-09-23*

The "messages not appearing" bug, fixed at its four causes. Backend:
`TurnRecord.messages` holds every reply of a turn, full length, persisted as
each reply happens, so a failed, stopped, cancelled or interrupted turn keeps
what the Assistant said; `transcript.md` renders them all (with the turn's
end status when it did not finish); `start()` registers the live turn before
it notifies; `GET …/assistant/turns?before=&limit=` pages (default and max
50, oldest first, `has_more`). Frontend: `TurnItem` renders `messages`; the
panel sticks to the newest turn unless the user scrolled up and loads the
older page at the top (`assistant/scroll.ts`); `resyncTurns` merges the page
into what is held, keeps a turn's live steps while its `iterations` has not
moved, and never raises `hasMore` past a beginning already reached. Tests:
`test_transcript_store.py`, `test_assistant_service.py`,
`test_assistant_api.py` (+17), `assistantStore.test.ts`, `scroll.test.ts`
(+21). Backend 783 passed, frontend 143 passed.

#### TASK-051 — Groundwork: split commands, generated types, one error path — *done 2026-09-23*

No behavior change except that API errors now reach the user through one
toast. Backend: `store/commands.py` became the package `store/commands/`
(`base`, `canvas`, `files`, `agents`, `runs`, `disk`; a pure move, checked
body by body); every JSON route declares its response model;
`wocai/api/schema.py` adds the WebSocket payload models to the OpenAPI
schema and `python -m wocai.api.schema` writes `backend/openapi.json`
(`test_openapi_dump.py` fails when it is stale). Frontend: `npm run gen:api`
generates `src/api/generated.ts` from it (`openapi-typescript`, dev only,
with an `overrides` entry for its TypeScript peer so `npm ci` works);
the API type modules re-export generated schemas; `generated.test.ts` fails
when the file is stale; `ApiError` in `client.ts`, `toastStore`,
`shell/Toasts.tsx`; load-once panes show a terminal "Couldn't load" state
with Retry (`shell/loadState.ts`, `LoadFailed.tsx`). Backend 784 passed,
frontend 152 passed, the image's frontend stage builds.

#### TASK-052 — Model slice: compound agent, template, derived outputs, run index — *done 2026-09-23*

`canvas.json` version 2: node types input, agent, stage, script; edges
`data_in`, `chain`, `attach`; stages parented to the agent node; a v1 file
is refused. `agent.json` gains `outputs: [{name, description, pin}]`;
Output nodes are derived in the project view (`out:<agent node id>:<name>`,
`resolved_path`, status ok / placeholder / missing) and never stored; the
pin is a template field (the pin route is a thin template edit); a partial
`UpdateAgentSettings` removes the chain edges of removed entries in the same
entry; a chain edge whose Output left the template is shown broken. Runs no
longer write the canvas (`MaterializeOutputs` deleted); `WriteRunState`
refreshes the canvas on a terminal status; an in-memory run index serves
reads; the stage context names the deliverables; the tray lists only
undeclared files and offers "Promote to template". `CreateOutput`,
`POST /outputs` and `PinOutput` deleted; `MUTATING_ROUTE_COUNT` 36;
`projects/phase2` and `projects/smoke` deleted (CR-006 R8). Frontend adapted
with the existing styles (stages and docked outputs inside the agent node,
`WorkflowNode.tsx` deleted, broken edges anchored and deletable, an Output
opens its `resolved_path`). Backend 828 passed, frontend 176 passed, e2e
passed. Two narrow gaps logged as BUG-030 and BUG-031.

#### TASK-053 — Assistant backend: prompt, tools, attachments — *done 2026-09-23*

`update_node`'s agent settings gain `outputs` (the same partial semantics as
`model`/`budgets`: the tool sends the whole list it was given, the handler
merges it under agent.json's other fields); `get_canvas` now shows each
Output's description and the latest run's stage outputs (cheap — the run
index already holds the whole `RunState`); `connect` already accepted a
`chain` from a derived Output id, confirmed with a test. The prompt teaches
five object types as canvas nodes plus Workflow rendered inside its agent's
node, the three edge types, the output template (declare with `update_node`,
never `add_node`; pin), stage outputs on the stage row, the unplaced-files
tray, and attachments. `POST …/assistant/turns` gains `attachments:
list[str]` (project-relative, validated inside the project and existing,
else a 4xx naming the path); `TurnRecord.attachments` persists them; the
turn's user message gets a short "Attached files:" block, replayed the same
way in a later turn's prior context; the v1 adapter never sees the bytes.
Four findings carried from the TASK-052 review, each with its own test:
`OutputEntry`'s `RUNTIME_OWNED` check folds case like the uniqueness check;
`runtime/runs.py` passes one stage's `AgentSettings` from `_drive` into
`_run_stage` instead of re-reading it for the deliverables manifest; pinning
an Output to a run and then deleting that run makes a later undo of the pin
refused, naming the `DeleteRun`; the pin route's `UpdateAgentSettings` gained
a narrow `pin: {name, run_id}` field so the merge (and the check that the run
holds the file) happens under the lock, from the live document, instead of
`pin_command` rebuilding the whole `outputs` list from a read taken before
it. `test_phase3_integration.py`'s Assistant now declares its output through
`update_node` itself, mid-turn, replacing the TASK-052 stopgap PATCH after
the turn. `MUTATING_ROUTE_COUNT` unchanged at 36. A turn carries at most `ATTACHMENTS_CAP` (20) attachments. Backend 852
passed, 1 skipped; `backend/openapi.json` regenerated and the frontend types
with it.

#### TASK-054 — Frontend canvas: compound agent node — *done 2026-09-23*

`canvas/nodes/AgentNode.tsx`: one node per agent with a header (name,
model, run state, "Open in VS Code"), ordered stage rows showing the latest
run's declared stage outputs (openable, promotable to the template), and
docked Output rows (status, pin, chain handle); `ObjectNode` keeps input and
script. `inspector/OutputsEditor.tsx` edits the template (ordered name,
description, pin; add, remove, reorder; validation mirrors the backend; one
PATCH per save). The inspector is a summary; the model and budget controls
send only the field they change (`agentSettingsForm.ts`). Component tests
with `@testing-library/react` (new dev dependency). Frontend 208 passed,
e2e passed.

#### TASK-055 — Shell: dockview layout (+ BUG-028) — *done 2026-09-23*

The canvas screen is a dockview shell (`shell/Layout.tsx`): palette left,
canvas center (not closable, not movable), inspector right, Assistant right
of it, a bottom group with Runs, Unplaced files and History. The layout is
saved per browser under a versioned `localStorage` key (`shell/layout.ts`,
every access guarded); a corrupt, incompatible or canvas-less layout falls
back to the default. The header's View menu reopens a closed panel. The old
CSS grid and the Assistant panel's own dock control are deleted. Palette,
tray and OS-file drags pass through dockview to React Flow. BUG-028 fixed
with it. Backend 852 passed, frontend 232 passed, e2e passed.

#### TASK-056 — Floating file windows and the stale-save guard — *done 2026-09-23*

Backend: `GET /file` returns the file's `sha`; a write with `base_sha` is
refused with 409 `write_conflict` (nothing written, no entry) when the file
changed since; `GET /raw` serves PNG, JPEG, GIF and WebP chosen by their
bytes, with `nosniff`, `CSP: sandbox`, `CORP: same-site`, a 20 MB cap
enforced before and during a bounded `ProjectStore.read_bytes`
(security-reviewed). Frontend: `store/windowStore.ts`, `windows/` (a portal
layer over the whole shell, `react-rnd` windows, a chip bar, windows
re-clamped when the browser window shrinks, z-index tokens above dockview);
the CodeMirror editor lives in the window (runs/ read-only, images shown,
binary files named); a save sends `base_sha`, a conflict shows Reload /
Overwrite / Show diff, the window's own save echo is ignored; every "open"
in the app goes through the window store; `OutputsEditor` reseeds from the
live template when clean and warns when dirty. Backend 872 passed, frontend
283 passed, e2e passed.

#### TASK-057 — Assistant panel: polish and attachments — *done 2026-09-23*

Replies render as Markdown (`react-markdown` + `remark-gfm`, no raw HTML,
the default URL transform; links open in a new tab; an image in a reply is
shown as a link and never fetched). Tool calls are collapsed cards; each turn
shows its usage and iterations. The composer sends on Enter (not during IME
composition), breaks lines on Shift+Enter, grows, and keeps the draft when a
send fails. Attachments: a project-file picker (store-owned folders hidden)
and OS-file drops imported into `files/` first; chips with remove; an image
chip says the model sees the file name, not the image; at most 20, refused
before any upload; sent turns show chips that open file windows. Blank
replies are skipped; a "Load older" button appears when the list cannot
scroll. Frontend 311 passed, e2e passed.

#### TASK-058 — Open in VS Code, prominent — *done 2026-09-23*

`vscode/OpenInVsCode.tsx` is always enabled. With no host projects path,
the first press opens an inline dialog (what the path is, a neutral example,
validation of an absolute Windows or POSIX path) that saves only that field
(read-merge-write of the app config), then opens the link; Cancel and Escape
are ignored while a save is in flight and a stale save never acts. Buttons in
the header (project folder), the inspector, the agent node header, stage
rows, file window title bars and run rows; an Output uses its resolved file.
Frontend 327 passed, e2e passed.

#### TASK-059 — Look & feel and the dark redesign — *done 2026-09-24*

One dark design system: the token set on `:root` (layered surfaces, subtle
lines, an opacity ink scale with `--ink-3` at .52, one muted blue accent,
desaturated type accents, state colours, radii, spacing, shadows, system
font stacks, z-index tokens). Every colour goes through a token
(`colorLiterals.test.ts`); every text pair in use meets WCAG AA, checked with
alpha blending (`theme.test.ts`). Slim header with ghost buttons; nodes with
a 3px type accent and an accent selection border; minimal panel headers;
windows, chat bubbles, tool cards, edges (animated into a running agent),
buttons and empty states per the direction; CodeMirror, React Flow and
dockview themed from the tokens; 150–200 ms transitions, off under
`prefers-reduced-motion`; focus rings; hover actions also on focus and on the
selected node. The default layout got real proportions and minimum sizes
(storage key `wocai.layout.v2`), the inspector stacks at its minimum width,
and the canvas fits its nodes once per opened project. Frontend 411 passed,
e2e passed.

#### TASK-060 — Phase 6 exit test, Playwright, docs — *done 2026-09-24*

The browser happy path follows the Phase 6 flow: an input file dropped, an
agent created by a real palette drag through the dockview shell, `report.md`
declared in the output template through the inspector, wired, run under the
mock; one agent node with its stage row and a docked Output that turns from
placeholder to resolved and opens in a file window; plus a test that an
Assistant reply survives a reload. The exit record is
[`.docs/plans/phase-6-exit-test.md`](plans/phase-6-exit-test.md);
`.docs/architecture.md` and `frontend/README.md` describe the current
system. A final whole-phase review found three defects (Output names with
`/`, `#`, `?` or `%` could not be pinned over HTTP; clearing a pin dropped
unsaved rows; leaving for Settings or the project list dropped unsaved
windows) and several smaller items; all were fixed in one wave: the pin moved
to `POST /projects/{id}/outputs/pin` with the id in the body, every path
segment is encoded, Settings is an overlay, leaving a project with a dirty
window asks first, file-change counters are kept per path, and the response
and WebSocket types come from the generated schema. One residual is
BUG-032. Backend 874 passed, 1 skipped; frontend 425 passed; e2e 2 passed;
the production image builds.

### Phase 9 — Interface redesign (built 2026-10-01; the user's manual checks pending)

#### TASK-074 — Phase 9 interface redesign: plan and build — *done 2026-10-01*

Plan `.docs/plans/phase-9-interface-redesign.md` (rulings R1–R25, merge
decisions D1–D11, 14 task files in `.docs/plans/phase-9-tasks/`), exit record
`.docs/plans/phase-9-exit-test.md`, spec deltas CR-011 (open in
`.docs/todo.md`, applied to SPEC). Generated design tokens with light, dark
and automatic themes, six accents and four text sizes; the per-user config
store and the `/me` routes (settings, pins, layouts, the app-wide memory in
`config/users/local/`); the read routes (listing, index, range read) and the
write commands (a wider `ImportFiles`, import from another project,
`MoveFile`, `append_output`); script streams in `run.log`; the turn's model
and context tokens; model prices; `project.status` on the user topic; and the
interface on them: the Settings sheet, the shell with the Palette capsule, the
Files panel (it replaces the unplaced-files tray), the Console and the Runs
panel (they replace the run monitor), the Markdown viewer, the message box
with its model picker, context meter and working spark, and the project picker
with the project switcher. A code review followed each task; the security
review of the whole branch found no Critical or High finding, and its fixes
are in. Suites: backend 1544 passed, 1 skipped; frontend 1115 passed (86
files); lint clean; e2e 6 passed. The checks on the user's machine are
pending and are listed in the exit record. CR-010 E1–E10 are built; U1–U10
wait for Phase 10.

### Phase 8 — Containers, environment, token economy (complete, exit-tested 2026-09-26 to 2026-09-28)


#### TASK-076 — Phase 9 deferred minors — *split 2026-10-15*

The small findings of the Phase 9 reviews were sorted into the follow-up
passes: the frontend ones into TASK-079 (Pass 3), the backend ones and the
missing tests into TASK-080 (Pass 4). Four items were already fixed in
Phase 9 and were dropped (the old `Settings.tsx` reload, `SettingsSheet.md`
on History, the `fail` kind of the Console parser, `_json_safe`). Nothing
was built under this ID.

#### TASK-077 — Pass 1 after Phase 9: what is broken — *done 2026-10-15*

The first follow-up pass. Built by the agent-runtime-specialist (the loop)
and the frontend-developer (the rest), each part reviewed, with fix rounds:
`6e8259a`, `750e5df`, `96afc03`, `8194761`, `8abb8f6` (SPEC `f951722`).
Suites on the final commit: backend 1565 passed, 1 skipped; frontend 1151;
lint clean; build; e2e 7 (one new: 120 import tiles do not overlap).

- BUG-040 and CR-013: a reply cut at the output limit is never a final
  answer; its tool calls are not run; the loop asks once to continue; a
  second cut in a row fails the stage or the turn as a model error that
  names `max_tokens`; no empty reply entry is kept; a finished turn with no
  reply says so; Test connection reports a cut reply as a failure.
- BUG-041, BUG-039, BUG-038: see the BUG section.
- A layout read that fails (a network or server error) opens the default
  layout but saves nothing until a read succeeds; a toast says so once; a
  late read never crosses to another project.

#### TASK-078 — Pass 2: the Assistant puts files on the canvas — *done 2026-10-16*

CR-012. `add_node(type="input", path)` runs the same `PlaceFile` command as
the user's drag from the Files panel: one entry inside the turn, the node
type from the place of the file, a free position (a column left of the other
nodes), a refusal that names the node that already shows the path, and a
refusal that states the rule for a file that cannot be on the canvas. The
prompt and the tool texts tell the Assistant to use `not_on_canvas`.
Built by the backend-developer, reviewed, one fix round: `b4d9870`,
`28756cf`.

#### TASK-082 — Pass 2: the model's reasoning in the tool loop — *done 2026-10-16*

CR-014. The adapter keeps `reasoning_content` on `Message.reasoning`; the
loop redacts it and keeps it in memory for the attempt or the turn only; a
model entry's `send_reasoning` (off by default) sends it back unchanged;
`reasoning_effort` is sent when set; `sensitive` and
`model_context_window_exceeded` end the loop as named model errors (Test
connection names them too); `network_error` is retried. Settings → Models
has the two fields. Built by the agent-runtime-specialist and the
frontend-developer, reviewed, two fix rounds each: `ca8a611`, `2a12c97`,
`464ba93`, `173b43b`, `16e7330`. Suites at the end: backend 1627 passed,
1 skipped; frontend 1170; lint; build; e2e 7.

Live check against z.ai (`glm-5.3-flash`, the Coding Plan endpoint, the
user's approval), 2026-10-16: a two-call tool loop with `send_reasoning` on
and off. Call 1 gave a tool call with 105 characters of reasoning in both
cases. With the switch on, z.ai accepted `reasoning_content` in the request
(prompt 253 tokens, 27 more than with it off; 192 cached in both), and the
answer was the same. About 1,100 tokens in all. A `network_error` did not
happen, so the billing of such a call stays unchecked (the usage of a
retried attempt is not counted).

#### TASK-079 — Pass 3: keyboard, focus and look — *done 2026-10-16*

Frontend polish in three parts, each built by a frontend-developer and
reviewed, with fix rounds: 3a Files, Console, Runs (`c33e561`, `92e77e3`);
3b the Assistant and Markdown (`f6120f2`, `9e37881`, `6e598b3`); 3c
Settings, projects and clean-up (`5562bdc`, `6e4b9e0`). Suites at the end:
backend 1627 passed, 1 skipped; frontend 1244; lint; build; e2e 16 (new
`e2e/layout.spec.ts` and `e2e/focus.spec.ts`).

- One Tab stop with arrow keys for the file tiles and the run rows
  (`design/useRovingList.ts`); no button inside a list option; the run-row
  Delete key stays in the list (`nokey`) and is announced
  (`aria-keyshortcuts`); row actions show on keyboard focus and on touch.
- Focus goes back after the import sheet, a tile delete and the memory
  discard question, never from a place the user moved to.
- The Files panel: a user's Close on an ancestor wins; the tree shows new
  folders at any depth (a first attempt that watched only direct children
  hid a new agent or stage — found by the review, reverted); the current
  folder is read once; one toast per failure; loading on retry.
- The Console keeps the last 8,000 lines; `.wc-meta` styled in the run
  detail.
- The `@` list closes on a caret move or a blur, shows index errors and
  truncation, keeps the caret, and reloads; the context meter keeps the last
  known size; the elapsed time is never negative.
- Markdown: `#anchor` links scroll to the heading or footnote inside the
  text (our own heading ids with a per-text prefix; footnote ids prefixed
  too; never `location.hash`); a link to a folder opens it in the Files
  panel (a 400 or 404 from the listing opens a file window; other failures
  give a toast); a window opened from a link takes the focus; the view
  toggle waits for a loaded text body.
- Settings: the price message names the field and the value; "Loading your
  settings…" instead of a blank page; only the newest settings action
  changes what the screen shows, and a failed newest patch goes back to the
  last server answer.
- Clean-up: one pinned-projects selector; `canvas/palette.ts` renamed
  `paletteItems.ts`; unused classes and an orphan comment deleted; the
  declarations that `.wc-btn` and `.wc-field` repeated from the global
  element rules removed from the classes (40 screenshots before and after:
  at most 4/255 in 29 pixels, inside the noise of identical runs; 0
  differences in the computed styles of 2,308 controls).

#### TASK-080 — Pass 4: backend hardening and tests — *done 2026-10-17*

CR-015 (SPEC §4, §5, §11, §12, amended 2026-10-17 with the user's
approval). Built by the backend-developer and the frontend-developer; a
security review and four code reviews, with four backend fix rounds.
Commits: frontend `19b3a41`, `3f804f9`, `c39debd`, `2c70682`; backend
`f2419be`, `217f241`, `36e2433`, `72443db`, `d26325e`, `84b0005`; SPEC
`2c0a3d7`, `5473afb`, `b435503`, `0a21a6b`.

- M1 done: `RequestSizeGuard` refuses a body over 257 MiB on the upload
  route and over 32 MiB elsewhere before it is stored (413
  `request_too_large`; a chunked body is counted).
- One name limit: every write uses a temp file of fixed length
  (`.wocai-<16 hex>.tmp`, also in the config store), so a name has at most
  255 characters and 255 bytes in UTF-8, checked before the first write;
  import numbering case-folds and cuts by bytes; a project id has at most
  250 characters.
- Names the app cannot use (not UTF-8, or not allowed on Windows) are
  skipped by every scan and counted (Files panel, Not on canvas, Not
  declared, a script run's made files and its report, the stage context,
  `list_files`); a delete, rename, move, reorder, undo or redo of a folder
  that holds one is refused before it changes anything and names the file.
  Before, one such name failed a whole listing or left a delete halfway.
- `project_not_found` (404) for a missing project; the frontend reads only
  `not_found` as a missing path.
- The Assistant: one live-turn predicate (`has_live_turn`); `start` claims
  its slot before its first await; a project rename or delete during a
  turn gets `turn_in_progress`; status pushes at start and end.
- `newest_at` reads the tail of the history log; the listing scan is
  bounded; `read_range` asks for at least 4 bytes; the served and the
  dumped OpenAPI document are one; the 422 schema has no `input`/`ctx`;
  small items and the missing tests of the task list.
- Frontend: one project-list load at a time, the React Flow false alarm,
  Markdown link checks, keepalive for a settings save, the hidden-name
  notes.

Suites at the end: backend 1735 passed, 1 skipped; frontend 1277; lint;
build; e2e 16. Still open (not in this task): `file_index` and the
script-made list walk a whole folder; a project delete or rename is not
refused for an unusable name (one whole-folder step).
#### TASK-083 — Pass 5: export and import a project — *done 2026-10-18*

CR-016 (SPEC §3, §4, §5, §11, §12, §16; the second amendment of 2026-10-17,
with the user's approval). Design
`.docs/plans/pass-5-project-export-import-design.md` (with its security
review), plan `.docs/plans/pass-5-project-export-import.md`. Built in 13
tasks with a review and fix rounds after most of them; commits
`a61c9c8..1ff406e` on the branch `pass-5-export-import`, then merged to
`main`.

- Export in the app: `POST /api/projects/{id}/export` makes one zip under the
  project lock (the app's parts only; no history, chat, runs, logs or config;
  every Output pin `null`; `canvas.json` and each `agent.json` written again
  from the parsed model), and gives the facts and a single-use token (128 bits,
  10 minutes, bound to the author); `GET /api/exports/{token}` streams the file
  once and deletes it; `DELETE` gives the slot back. The key scan reads the
  bytes of each file (inline and file keys) and refuses the export with the
  name of the file. Busy refusals during a run, a Sync or an Assistant turn.
  The export area is `/tmp/wocai-exports/` in the app container (0600), swept at
  startup.
- Import in the app: `POST /api/project-imports` with its own body limit (the
  import cap + 8 MiB). `read_zip_directory` runs before `ZipFile()` (M1);
  `plan_import` refuses every entry that an export cannot hold; `stage_import`
  writes `.wocai-staging/<hex>/` through `confined`; `ImportProject` moves it to
  a new id in one step. No history entry, no Sync, the pins header of
  `requirements.txt` removed. The answer names each agent's model.
- A project id never starts with a dot; `.wocai-staging` is not a project.
- Seven new error codes (`export_refused`, `export_busy`, `export_no_space`,
  `import_refused`, `import_busy`, `import_blocked`, `import_no_space`).
- Frontend: Export project (picker row, toolbar) with a dialog of the facts;
  Import project… with the "code from its sender" sentence and the script
  count; the Playwright spec `project-transfer.spec.ts`.
- USER-GUIDE section "Share or move a project" (D11); architecture, CLAUDE.md.
- Known limits (SPEC §11; `.docs/architecture.md` "Trust boundaries"): the
  snapshot lock does not stop a script or a VS Code edit (I3); the export runs
  on the event loop (I2); the link race at `.wocai-staging`; no free-space check
  before an import; a key in a compressed or encoded file is not found.
- Found on the way, open: BUG-045 (Settings controls before the user's
  settings have loaded).

Suites at the end: backend 2135 passed, 1 skipped; frontend 1329 tests in
97 files; lint; build; e2e 17. The final whole-branch review found one
Important gap (an export of a project folder renamed by hand, for example
`notes.tmp`, that its own import refused) and eight small items; one fix
wave closed them, and the user approved the root-name rule (SPEC §4,
§11) on 2026-10-18. Backlog from the reviews: the export runs on the event
loop with no size cap (a multi-GB project blocks the app for minutes; a
SPEC decision); a `models.json` that is a dangling link reads as "no
models", so the export key scan has no keys; an expired download has no
"Export again" state in the dialog; the Export and Import dialogs repeat
about 30 lines of dialog code.

#### TASK-071 — Context compaction (Pass 7) — *done 2026-10-18*

CR-018 (SPEC §3, §5, §6, §8, §11, §13, §16; the second amendment of
2026-10-18, with the user's approval of the design and of Q1 on, Q2 a
separate request, Q3 stop at the refusal). Design
`.docs/plans/pass-7-context-compaction-design.md`, plan
`.docs/plans/pass-7-context-compaction.md`. Built in 11 tasks, with a review
after most of them; commits `1b43df6..HEAD` on the branch
`pass-7-compaction` (not yet merged).

- `runtime/compaction.py`: a pure module (no I/O, no clock, no model call).
  The compaction state (the cut, the redacted summary, the count of summary
  calls), the trigger (the smaller of `trigger_ratio × context_window` and
  `context_window − max_tokens`; none with no window), the span (whole
  steps, from the old cut to the last `keep_recent` steps), the rendered
  span, the summary request and its fixed prompt, the summary message with
  its fixed frame, the reply checks (`cut`, `stopped`, `empty`, `too_long`)
  and the end reasons. Masking skips the indices below the cut and estimates
  the composed view.
- `run_loop`: after masking, one summary call when the request is above the
  trigger, the cap is not reached and the span is at least 25 % of the
  trigger; the budget is checked again after it. A provider refusal of a
  request that is too large gives one forced compaction (a tail of one
  step) and one more call; the loop ends as `model_error` with a named
  reason at the cap, after a compaction, when the forced summary fails or
  when there is nothing to summarize (`budget_exhausted` when the budget is
  used up). A failed summary before a call does not end the loop. A summary
  call is not an iteration, and its tokens count in the spend and the budget.
- Records: `run.json` (`compactions`, `compaction_settings`,
  `compaction_trigger_tokens`), the report line for each compaction, `[compact]`
  lines and the summary text in `run.log` and `assistant.log` (the only place
  of the text), `TurnRecord.compactions`, a `compact` chat step and a line in
  `transcript.md`. Resume starts with an empty state.
- Settings: `Defaults.compaction` (on, 0.8, 4, 3) with a Compaction block in
  Settings → Masking. The rule `compaction.trigger_ratio >= masking.trigger_ratio`
  is checked only at save (`PUT /config/app`, a 422); an `app.json` that
  breaks it still loads, and Settings shows the problem. The frontend shows
  the first `msg` of a 422.
- UI: the "Compacted N×" chip (or "Compaction failed") on the stage timeline, the chat step, the
  meter tooltip line "Compacted N× in this turn", and the summary lines in
  the Console. A summary call never sets the context meter.
- Docs: SPEC.md (CR-018), `.docs/architecture.md`, USER-GUIDE section
  "Compaction", `.claude/CLAUDE.md`.
- The live check against z.ai with a low `context_window` did **not** run
  in this pass: it spends tokens and needs the user's explicit approval. Run
  it by hand when needed: one stage with a low `context_window`, then read
  the cache hit rate after the compaction.

Suites at the end (after the fixes of the final whole-branch review,
2026-10-18): backend pytest 2337 passed, 1 skipped; frontend vitest 1366
passed (98 files); `tsc -b`, lint (oxlint, no warning) and build clean;
e2e 17 passed. The OpenAPI schema did not change.

#### TASK-069 — Pass 8: Stage run, Output pins removed, Save a copy — *done 2026-10-25*

CR-019 (SPEC §2, §3, §4, §5, §6, §7, §11, §12, §13, §16; the amendment of
2026-10-25, with the user's approval of the design, of D7–D9 and of Q1, the
browser's local stamp). Design `.docs/plans/pass-8-stage-run-design.md`,
plan `.docs/plans/pass-8-stage-run.md`. Built in 13 tasks, with a review
(and a security review for the copies) after each task and fix rounds;
commits `6154a21..HEAD` on the branch `pass-8-stage-run` (not yet merged).
The pass also fixed BUG-045.

- **Output pins removed (D7).** No `pin` field in `agent.json`, no
  `outputs/pin` route, no `pinned_run` argument of `update_node`, no
  `OutputPin` control. An `agent.json` that holds a `pin` key reads with no
  error, and the next write drops it. The export format is version 2; a
  version 1 export is refused at the manifest.
- **Output resolution and stale (`store/outputs.py`).** An Output shows the
  file of the newest `finished` agent run, or of a newer `finished` stage
  run whose own stage declared the file; it never falls back and is never
  missing. After a successful stage run of an earlier stage, the Output is
  stale (`StaleNote` on `NodeView.stale`, derived when the canvas is read).
  A downstream run of a stale Output starts, with a `Warning:` line in its
  report header and a `[warn]` line in `run.log`.
- **Stage runs.** `kind: "stage"`, the `StageRunRecord`; the pure planner
  `runtime/stage_run.py` (one source run, the refusals that name the stage
  to run first, the warnings, the limits 256 MiB a file and 1 GiB in all);
  `RunManager.plan_stage` and `start_stage`; `CopyRunFiles` (a record, in a
  worker thread under the project lock, streamed, no link followed); the
  stage-run header of the report, the `[copy]` and `[warn]` lines, the
  stage-run lines of the first user message; Resume copies again only when
  the copy did not end. No `(INTERRUPTED)` section for a stage with 0
  attempts. Routes `POST …/stage-runs` and `GET …/stage-runs/plan`;
  `start_run(agent, stage)` for the Assistant, and the prompt sentences.
- **Save a copy (D8, Q1).** `POST /projects/{p}/copy` with `{path, stamp}`;
  the browser's local `YYYY-MM-DD-HHMM`, the server checks only its form;
  `files/<stem>-<stamp><ext>`, then `-2` …; one undoable user entry. It
  runs in a worker thread under the project lock, ends with `os.link` (it
  never replaces a file) and an inode check. New codes `copy_too_large`
  (413), `copy_source` (400) and `copy_not_supported` (507). A path is at
  most 4096 bytes in UTF-8; a link loop is refused. The watcher's startup
  scan of the mirror runs under the project lock.
- **Frontend.** The stage row's Run icon; "Run this stage" and the plan line
  in the stage pane (`StageRun.tsx`); the Output pane (`OutputInfo.tsx`),
  the "run <R>" hint and the "stale" badge; the `stage` badge, "Source: run
  <S>" and Resume in the run lists; the Console's `[copy]` and `[warn]`
  events; Save a copy in each file window (`copyStamp.ts`).
- **Docs.** `.docs/architecture.md` (the section "Stage runs and Save a
  copy", Output resolution, the codes, the trust boundaries),
  `Wocai/USER-GUIDE.md` ("Run one stage", "Keep a version of a file", the
  upgrade note), `.claude/CLAUDE.md`. The SPEC is not changed by the build:
  the differences between the SPEC text and the build are listed in CR-019
  for the user's review.

Suites at the end (2026-10-25): backend pytest 2516 passed, 1 skipped;
frontend vitest 1411 passed (104 files); `tsc -b` and oxlint clean; e2e 17
passed (the happy path has the stage-run and Save a copy steps). Left for
later (from the reviews): the count texts say "1 files" for one file; a
cancel of a stage run waits for its whole copy; the 422 of a bad stamp
starts with pydantic's "Value error, "; the other store writes end with
`os.replace` of a temp file with a known name, with no inode check; the
Output rows on the canvas cannot get keyboard focus.

#### TASK-068 — 8D Token economy: caching and masking — *done 2026-09-28*

Plan `.docs/plans/phase-8d-token-economy.md` (rulings R1–R16), design
`phase-8d-token-economy-design.md`, exit record `phase-8d-exit-test.md`.
Each request puts fixed text first: the stage system message is the
working agreement, the identity and soul, the position and rules; the
run folder, manifest, deliverables and resume facts open the first user
message; the Assistant's canvas snapshot opens its current user message
and its earlier turns slide in batches. `Usage.cached_tokens` and
`cache_reported` are read from the provider and recorded per stage,
attempt, run and turn; the hit rate shows only when known. A pure
masking view (`runtime/masking.py`) clears old read-only tool results in
one batch above a trigger, with exact stubs, never a result the model
has not received; clearings are in `run.json`, the report and
`assistant.log`. Masking settings and a model's `context_window` in
Settings. SPEC deltas D1–D23 applied. Suites: backend 1340 passed,
frontend 577, e2e 3; four live checks on z.ai passed (78% cached on a
normal run; a forced clearing; a fail and resume; Assistant turns about
87% cached).

#### TASK-067 — 8C Project environment, script runs, Assistant script tools — *done 2026-09-27*

Plan `.docs/plans/phase-8c-project-environment.md` (rulings R1–R11), design
`phase-8c-project-environment-design.md`, exit record
`phase-8c-exit-test.md`. One uv venv per project in the worker-only
`wocai-envs` volume, made from `environment/requirements.in` by Sync (keeps
the pins) or Update (moves every pin, rebuilds the venv); uv in copy mode;
the worker's `/env/state`, `/env/sync` (NDJSON log) and `/env/delete`; the
`EnvironmentManager` derives the state from the files, runs syncs, joins a
run start's install, and writes `requirements.txt` (undoable, by the Sync's
author) and a log (a record); every run start checks the environment; a
`script` run kind (`RunState.kind` required); the Assistant's `run_script`
and `sync_environment` (18 tools); the Environment panel, the Run action and
the `script` badge; a new project syncs at once; the curated packages left
the image. SPEC deltas C1–C19 applied. Built task by task with reviews,
security reviews of the worker and the run manager, a final whole-branch
review and one fix wave. Suites: backend 1238 passed, frontend 533, e2e 3;
the seven manual checks passed on the production containers, the Assistant
check against the live model.

#### TASK-066 — 8B Worker container and egress proxy — *done 2026-09-26*

Plan `.docs/plans/phase-8b-worker-container.md`, design
`phase-8b-worker-container-design.md`, exit record
`phase-8b-exit-test.md`. The script executor moved into `wocai.worker`, a
minimal ASGI app on a Unix socket (`POST /run`, `GET /health`) in its own
container `wocai-worker`, with no `/data/config` content and no keys; the
app reaches it through `WorkerClient` with one total deadline, and a
worker failure ends the stage with `ended_by = "infrastructure"`; a client
disconnect SIGKILLs the script's process group; configured keys are
redacted in every tool result, report and log line; the worker's only
network exit is the pinned squid proxy `wocai-egress`, which refuses the
host, the app and private and reserved addresses; "Open in VS Code"
attaches to the worker; the project store opens project paths
descriptor-relative (final fix A1). SPEC deltas B1–B8 applied. Suites:
backend 1011 passed, frontend 482, e2e 3; the isolation checks and all
five manual checks passed. Found BUG-037.

#### TASK-065 — 8A Container workspace and VS Code link — *done 2026-09-26*

Plan `.docs/plans/phase-8a-container-workspace.md`, design
`phase-8a-container-workspace-design.md`, exit record
`phase-8a-exit-test.md`. `GET /api/runtime` returns
`WOCAI_CONTAINER_NAME` and the projects root; `vscodeUrl` builds
`vscode://vscode-remote/attached-container+<hex>/…` links (`:1` for a
file); `host_projects_path`, its dialog, store, CSS and form fields are
gone; production keeps projects in the `wocai-projects` volume and the VS
Code server in `wocai-home`, with native file events; `Wocai/USER-GUIDE.md`
is new; SPEC deltas A1–A6 applied. Suites: backend 946 passed, frontend
481, e2e 2; the user's manual check passed all four steps. Found BUG-036.

### Phase 7 — Stabilization (complete, exit-tested 2026-09-25)

#### TASK-061 — Define and deliver the Phase 7 (Stabilization) plan — *done 2026-09-25*

The plan is `.docs/plans/phase-7-stabilization.md`, written by the
controller from the open bugs, the items Phase 6's reviews deferred and a
look at the running app; the user directed the work to go on without a stop
for plan review, so its scope rulings are recorded there for the user to
reverse. Four workstreams, run by the backend-developer (A),
agent-runtime-specialist (B) and frontend-developer (C, D) agents, each
reviewed by the code-reviewer agent and the backend by the security-expert
agent, with every finding fixed:

- **A — backend:** BUG-024, BUG-025, BUG-026, BUG-031; `NodeView.
  template_error` for a missing or invalid `agent.json`;
  `ProjectStore.list_turns_page` reads `transcript.jsonl` from the end
  (transcript lines are split on LF only — pydantic leaves U+2028 unescaped,
  which `splitlines()` broke in two; a non-UTF-8 line is skipped, and no
  longer blocks recording later turns).
- **B — runtime:** BUG-033 and BUG-027 (below).
- **D — interface pass** (the user's brief: "the windows are still a bit
  iffy, and the text is too hard to read in the menus"): the canvas opens at
  a readable zoom (0.8–1, `canvas/fitOnOpen.ts`; it opened at 0.5, node text
  5–6 px on screen); type-scale tokens `--text-xs`…`--text-xl` with a 12 px
  floor and 14 px body; `--ink-2` 60 → 74 %, `--ink-3` 52 → 60 %; tabs,
  panel headings and labels in sentence case. File windows open cascaded
  inside the canvas panel (they drew at twice their stored position: the
  `wocai-rise` keyframe's transform replaced react-rnd's translate at
  mount — now an opacity fade), show the file name with the folder dimmed,
  keep their buttons visible, maximize/restore (button or double-click),
  mark the top window, and close on Escape (a dirty one asks, with focus on
  the confirm). The View menu has larger rows and full keyboard support.
  `.canvas .react-flow { overflow: clip }` stops the browser scrolling the
  canvas box sideways on focus.
- **C — frontend stabilization:** BUG-030, BUG-032; the agent node and the
  inspector show `template_error`; `shell/useLoad.ts` replaces the repeated
  load-once effects (lint `set-state-in-effect` warnings 8 → 0); one
  `api/errorMessage.ts`; `colorLiterals.test.ts` catches the 148 named CSS
  colours; the canvas panel keeps a 480 px minimum when the shell is wide
  enough, and default widths palette 200 / inspector 300 / assistant 360
  (layout key `wocai.layout.v3`, so a saved layout resets once); one
  host-path dialog at a time and an attached anchor in `openVscodeLink`;
  in-flight guards on "promote to template" and the template saves;
  duplicate panel headings removed. The timing-sensitive unit test was
  `FileWindow`'s dirty-state tests: `FileEditor` reported "clean" from a
  passive effect that could run after the first keystroke under load — now
  a layout effect, with a regression test.

Accepted, not fixed: BUG-005 (below); the browser test still cannot drive an
OS-level native drag (Playwright cannot synthesise one; unit tests cover the
protected drag-data rule). Deferred to the post-v1 backlog in
`.docs/todo.md`: TASK-062, TASK-063, TASK-064.

---

### Post-v1 backlog

#### TASK-063 — Light theme — *closed 2026-10-01, moved into Phase 9*

The post-v1 backlog item for a light theme. CR-010 E1 puts light, dark and
automatic themes, six accents and four text sizes into SPEC §4, to be built
in Phase 9 (TASK-074). Nothing was built under this ID.

### Cross-phase — test infrastructure

#### TASK-008 — Build the fake-LLM test harness — *done 2026-09-03*

Delivered as `backend/tests/fake_llm.py` — `ScriptedModel`, which satisfies the
same `ModelAdapter` Protocol the real adapter does, plays a fixed list of
replies in order, records every conversation it was handed, and can raise a
`ModelError` on cue. Helpers (`say`, `tool`, `batch`, `finish`, `fail`) make a
scripted turn one line, including the parallel-tool-call case. Because only the
model is replaced, everything under test is real: the loop, the toolset, the
scope gate, the executor, the store and the run manager. Its companion is
`backend/tests/mock_openai.py`, an in-process OpenAI-compatible ASGI endpoint
for adapter tests, written with no test-framework coupling so Phase 5's
Playwright path can serve it under uvicorn on a real port. Neither ships in
`wocai/` — nothing that fakes a provider may reach the product. Used by
`test_agent_loop.py`, `test_run_manager.py`, `test_live_run_guards.py` and
`test_phase2_integration.py`. No automated test spends a token.

---

### The `copilot-local` branch (parts 1 and 2 built 2026-10-27)

#### TASK-084 — The `copilot-local` branch: Wocai on Windows with Copilot CLI — *done 2026-10-27*

Design `.docs/plans/copilot-local-design.md` (approved 2026-10-27, with
§17 "Changes after approval"), plan `.docs/plans/copilot-local.md`
(Tasks 1–11), built task by task with a review after each task (the
ledger of rulings R1–R32 is in the local `.superpowers/` folder, which is
not in git). Commits `088696f` (the plan) to the Task 11 docs commit:

1. The store on Windows: path-based confinement, junctions and
   name-surrogate reparse points refused, `replace_with_retry` and
   `rename_with_retry` for held files (`8632072`, `cc39b1a`).
2. No Docker, no worker, no project environments; local scripts in
   Windows Job Objects (`09bd43c`, `5bf8548`).
3. The Copilot runner, the event module and the fake Copilot (`74e66f6`,
   `735cf2f`).
4. The call tokens, the call route and the `wocai` command (`5de8f8f`,
   `9a4cb8c`).
5. Agent stages through Copilot; the model engine deleted (`2a88a96`,
   `750195b`).
6. Assistant turns through Copilot (`d891431`, `11660db`).
7. The Copilot settings; keys, models and prices deleted; a strict
   `app.json` in its own folder `config-copilot/`; the Host and Origin
   guards kept by the user's decision (`8eb4fe9`, `57b418b`; the title of
   `8eb4fe9` says "guards deleted", which is wrong).
8. The interface for Copilot (`4e7768b`, `4837f1c`).
9. `setup.ps1`, `start.ps1`, `dev.ps1`, `probe-copilot.ps1` and
   `probe_copilot.py` (`ef813c8`, `a3cd94e`, `f988b26`).
10. The e2e path on Windows with the fake Copilot; one server recipe with a
    shutdown limit of 3 s (`4f30310`, `bf5bc42`).
11. The docs: 11a `Wocai/SPEC.md`, `.docs/architecture.md`, the design and
    plan amendments, and script arguments at most 32,000 characters
    (`860e9b7`); 11b `Wocai/USER-GUIDE.md`, `README.md`,
    `frontend/README.md`, `AGENTS.md`, `.docs/copilot-connection.md`,
    `.claude/CLAUDE.md`, `.claude/rules/rules.md`, `.claude/agents/*.md`,
    the design-system component docs, this file and `.docs/todo.md`.

Tests on Windows at the end of Task 11a: backend 1825 passed; frontend
1244 tests; the browser suite 18 tests in five specs. No test spends a
Copilot request. Open: TASK-085 (the connection at work), TASK-086 (the
deferred minors), BUG-046 and BUG-048 (BUG-047 was fixed in the
Task 11 fix round).

#### TASK-088 — Setup: Python 3.12 or later, and a portable Node — *done 2026-11-06*

Built here again from the report of the work computer (TASK-087). The user
approved the change of the SPEC.

1. `setup.ps1` uses `py -3` for the version check and for the environment. It
   accepts Python 3.12 or later, and an existing `.venv` with such a version
   (`Test-PythonVersion` compares numbers, not text).
2. `Find-PortableNode`: any `.libs\node-v<version>-win-x64` folder with
   `node.exe` and `npm.cmd` comes before a Node on `PATH`. Of more than one,
   the setup uses the highest version, compared as numbers. The version check
   applies to the Node that is used, and an unsupported version stops the
   setup. The setup names a folder that it does not use.
3. The folder is on the `PATH` of the process only while npm runs, and a
   `finally` block restores `PATH`. The user and system `PATH` do not change.
   The setup names the portable `npm.cmd` in full, because PowerShell prefers
   an `npm.ps1` in the same folder.
4. `.gitignore`: `/.libs/`.
5. `probe_copilot.py` looked for the fixed text "Python 3.12" in Copilot's
   shell, so a `.venv` with Python 3.14 gave a false CHANGE in item 19.17. It
   now looks for the version of its own Python (`VENV_PYTHON`). `make_server`,
   `start.ps1` and `dev.ps1` have no version check.
6. `test_confined_windows.py`: the fake `os.stat_result` excludes the
   positional fields (`os.stat_result.__match_args__`), because Python 3.14
   refuses a value in both. The production path checks did not change.
7. The docs: `.claude/CLAUDE.md`, `AGENTS.md`, `README.md`,
   `Wocai/USER-GUIDE.md`, `Wocai/SPEC.md` §10, `frontend/README.md`,
   `.docs/architecture.md`, design §17.

Tests here, on Python 3.12.13: `test_scripts_ps1.py` and
`test_confined_windows.py` went from 79 passed to 97 passed. Each of ten
deliberate breaks of `setup.ps1` failed at least one test. The tests use a
small program that Windows PowerShell compiles (`fake_tool`), because the setup
asks for `node.exe` by name.

Not checked here: this computer has no Python 3.14 and no portable Node, so
those results (Python 3.14.3, Node 24.22.1, npm 11.19.1, no change of the
pinned packages) come from the report only. `.\setup.ps1` did not run here in
full, because `npm ci` deletes `frontend/node_modules` first. TASK-090 holds
the checks of the whole suite.

#### TASK-089 — `start.cmd`, and the sign-in of a managed account in the docs — *done 2026-11-06*

Built here again from the report of the work computer (TASK-087).

1. `start.cmd` runs `start.ps1` through `powershell.exe -NoProfile
   -ExecutionPolicy Bypass -File`, in the console that a double-click opens.
   The policy applies to that process only. It uses the full path of
   `powershell.exe`, because `cmd.exe` looks in the current folder first, and it
   has no `cd`, because `start.ps1` finds the repo by itself.
2. The final output stays visible with `pause`. In a console it waits for a key.
   With stdin at NUL it ends at once, so the tests need no environment variable.
   Then `start.cmd` gives the exit code of `start.ps1`.
3. Line endings: `start.cmd` has CRLF, and the rule `*.cmd text eol=crlf` in
   `.gitattributes` keeps it on each checkout. `test_each_script_is_ascii_text`
   needed no exception, because it does not list `start.cmd`. A separate test
   checks CRLF.
4. The docs: `Wocai/USER-GUIDE.md`, `AGENTS.md`, `.docs/copilot-connection.md`,
   `README.md`, `.claude/CLAUDE.md`, `.docs/architecture.md`. `README.md` says
   "brought up at work with 1.0.88; the probe has not run", and Step 5 of
   `.docs/copilot-connection.md` quotes that line.

Tests here, on Python 3.12.13: 13 new tests in `test_scripts_ps1.py`, with a fake
app. They check the exit codes, error visibility, the working folder, environment
values, paths with spaces, `&` and `!`, and the wait in a hidden console. Four
deliberate breaks of `start.cmd` each failed at least one test. An open through
ShellExecute (`Start-Process`) ran `start.cmd` in the folders `R&D` and
`R & D, ready! now`, and the console stayed at the pause.

Not checked here: a real double-click, a VS Code window change, and a real
Ctrl+C. That manual check is in TASK-085, step 6. The sign-in text comes from the
report only: it needs company SSO.

## BUG — Defects

### BUG-037 — `docker compose down` kills the egress proxy after 10 s — *fixed 2026-09-26*

Found in the Phase 8B exit check: `down` took 12.2 s, and `wocai-egress`
exited 137. On SIGTERM squid waits `shutdown_lifetime` (30 s by default)
for open connections, and Docker kills the container at 10 s. Fix:
`docker/egress/squid.conf` sets `shutdown_lifetime 1 seconds` — `down`
stops the app and the worker first, so no connection is left. The proxy
now exits 0 in 3 s; `down` takes about 7.5 s (three containers in
sequence), and the expected time in `.claude/CLAUDE.md` and the 8B design
is "about 8 s". The proxy's refusals were checked again after the change.

### BUG-036 — The watcher fails on a project that arrives before its `canvas.json` — *fixed 2026-09-26*

Found in the Phase 8A exit check: a project copied into the running app's
volume made the change notice fail with a raw `FileNotFoundError` for
`canvas.json` (`main.on_change` → `store.get_project` → `read_canvas`), because
the notice handles only `PathError`. Fix: `read_canvas` raises
`PathError("not_found", "<project>/canvas.json is missing")`, the same named error as a
broken file, so the notice's existing "folder there, canvas unreadable"
branch runs. Tests: `test_canvas.py::test_a_missing_canvas_is_a_named_not_found`,
`test_bug036_partial_project.py` (the real app's notice through
`ReconcileDiskChange`, and a 404 for such a folder).

### BUG-001 — Repointing a node to its own path is refused when it owns a child node — *fixed 2026-09-02*

Found by the Phase 1 exit test (`.docs/plans/phase-1-exit-test.md`, Step 12).
`_assert_no_node_collision` in `backend/wocai/store/commands.py` refuses a
`RepointNode` whenever another node's path is nested under the target path —
meant to stop an unrelated node's folder from becoming a deletable ancestor.
It does not exempt the repointed node's **own** children: a stage that owns
an attached script (the script's path lives under the stage's own folder)
can never be re-pointed back to its own original path once its backing
folder goes missing and is restored, because the collision check treats its
own child as a colliding "other" node. Observed as HTTP 409 in 2 of 3 test
runs, and a spurious 409 immediately following a 200 in the third — the
non-determinism itself is unexplained and worth a second look alongside the
fix. `backend/tests/test_reconcile.py`'s existing repoint-reconcile test
does not catch this: its fixture stage has no attached script and repoints
to a different path, not back to the same one.

*Fixed:* `_assert_no_node_collision` in `backend/wocai/store/commands.py` now
exempts paths already nested under the repointed node's own current path — that
nesting predates the repoint and makes nothing newly deletable.

### BUG-004 — Selecting a node writes to disk and broadcasts an event — *fixed 2026-09-02*

Found while investigating BUG-001's non-determinism
(`.sdd/phase-1-skeleton/task-9-report.md`). React Flow fires `onNodeDragStop`
on a plain click as well as a real drag — a click is a zero-distance drag — and
`Canvas.tsx` calls `api.patchNode(..., { position })` unconditionally in that
handler. So merely *selecting* a node issues a `PATCH /nodes/{id}`, which goes
through `store.apply`, rewrites `canvas.json` with identical content, and
broadcasts a `canvas.changed` event to every subscriber.

Harmless today beyond wasted writes, but it becomes a real defect in Phase 4:
history is appended inside `store.apply`, so every click would create a
spurious undo entry, and "undo" would walk back through selections rather than
edits. It also made BUG-001 look non-deterministic, because this stray PATCH
shares the `PATCH /nodes/{id}` route with the real repoint and the exit-test
harness could not tell the two responses apart.

*Fixed:* `Canvas.tsx`'s `onNodeDragStop` compares the dropped position against
the node's current position via `samePosition` and skips the `PATCH` when
unchanged, so a plain click no longer writes `canvas.json` or broadcasts.

### BUG-002 — Deleting a stage's `rules.md` alone does not mark the stage "missing" — *fixed 2026-09-02*

Found by the Phase 1 exit test (`.docs/plans/phase-1-exit-test.md`, Step 11).
A stage node's `path` in `canvas.json` points at the stage folder, and
`_status_for` in `backend/wocai/store/store.py` derived status purely from
whether that folder existed — so deleting only `rules.md` (folder and
`scripts/` left intact) left the node reading `"ok"`, and opening the stage
in the inspector then hit a raw `GET /file` 404 instead of the
`.inspector-missing` reconcile panel SPEC §12/§14 describe.

*Fixed:* `_status_for` now takes `(root, node)` and, for `node.type ==
"stage"`, checks `(target / "rules.md").is_file()` specifically — SPEC §2's
"a stage IS its `rules.md`" — instead of the folder's mere existence. The
node's `path` still points at the folder (rename/reorder still operate on
it); only the derived status changed. No frontend change was needed —
`Inspector.tsx`'s `StageList` already branched on `status === 'missing'` to
render the existing `MissingReconcile` panel. Tests:
`test_reconcile.py::test_deleting_only_rules_md_flags_the_stage_missing`
(written RED-first) and `test_a_stage_with_rules_md_intact_is_ok`. Verified
live via `.sdd/phase-1-skeleton/bugfix-harness/`. Full report:
`.sdd/phase-1-skeleton/bugfix-report.md`.

### BUG-003 — No canvas drop target creates a Script inside a stage's own `scripts/` folder — *fixed 2026-09-02*

Found by the Phase 1 exit test (`.docs/plans/phase-1-exit-test.md`, Step 7).
`Canvas.tsx`'s `onDrop` accepted a Script drop only onto an Agent node, so a
Script always landed at `agents/<agent>/`, never inside a specific stage's
`workflow/<nn>-<name>/scripts/` — stage rows aren't separate React Flow
nodes, so there was no drop target reaching one. The backend already
accepted any folder as `CreateScript.owner`; this was UI-only.

*Fixed:* `Palette.tsx`'s `onDragStart` now also writes a kind-specific
`application/wocai-object-kind:<type>` marker (readable via
`dataTransfer.types` during `dragover`, unlike `getData`, which browsers
restrict to `drop`) so a drop target can tell a Script drag apart from an
Agent/Output one before the drop lands. `WorkflowNode.tsx`'s stage rows are
now drop targets: `onDragOver` shows a `.wf-stage-row-dragover` affordance
only for a Script drag, `onDrop` stops the event from also reaching
`Canvas.tsx`'s pane-level handler and creates the script via
`api.createScript(projectId, `${stage.path}/scripts`, name, at)`. The
existing Agent-target path is unchanged. Verified live via
`.sdd/phase-1-skeleton/bugfix-harness/`: the script lands at
`agents/<agent>/workflow/<nn>-<name>/scripts/<name>.py`, never at
`agents/<agent>/<name>.py`, and the Agent-target regression path still
lands at `agents/<agent>/<name>.py`. Full report:
`.sdd/phase-1-skeleton/bugfix-report.md`.

### BUG-009 — The stage context does not say how a script reaches the inputs — *fixed 2026-09-15*

Found 2026-09-14 in the Phase 2 live exit test, in all four live runs: the
context said tool paths are project-relative and a script's cwd is the run
folder, but not how those two meet, so every run handed a script a wired
input's tool path (`files/items.csv`), got `FileNotFoundError`, and guessed
at `..` segments for 1–3 iterations.

Fixed in `backend/wocai/runtime/context.py`, wording only: every path in
"What you can reach" is now listed twice — as the tool takes it and, in
brackets, as a script sees it (`posixpath.relpath` against the run folder,
so `files/items.csv` shows `../../../../files/items.csv` and a prior output
in the run folder shows its bare name). The `run_script` bullet of the
working agreement now states the project root is `../../../../` from the
cwd and that `args` reach the script unchanged, so a script gets the second
form. Relative rather than absolute on purpose: scripts stay portable with
the project folder and no container path reaches a prompt. Tool paths stay
project-relative, which is what the scope gate validates. Two tests in
`backend/tests/test_stage_context.py`, both failing before the change. Not
re-run live: the automated suite proves the wording, only the next live run
proves the model reads it.

### BUG-008 — A script can be created where no agent can run it — *fixed 2026-09-16*

Found 2026-09-14 in the Phase 2 live exit test (run 2, see
`.docs/plans/phase-2-exit-test.md`).

`POST /projects/{id}/scripts` took any project folder as `owner`. The
frontend always passes `<stage>/scripts`, and the scope gate
(`AgentScope.resolve_script`) permits running exactly
`workflow/<stage>/scripts/*`, the workspace and the run folder. A script
created with the stage folder itself as owner — which the API accepted —
landed at `workflow/<stage>/count.py`: readable by the agent, listed by
`list_files`, refused by `run_script` as out of scope. The agent spent eight
iterations on that before copying the file into its run folder.

Wider than first recorded (2026-09-16, while planning Phase 3): the
palette's Script drop onto an **Agent** node
(`frontend/src/canvas/Canvas.tsx`, the `kind === 'script'` branch) sent the
agent folder as owner, so the UI itself created `agents/<a>/<name>.py` — a
script no agent can run. Only the Workflow node's drop
(`WorkflowNode.tsx`) sent `<stage>/scripts`.

*Fixed* in `_create_script` and the Agent drop target; tests in
`test_object_commands.py`. `backend/wocai/store/commands.py` gains
`_assert_script_home`, called before an owner is resolved, refusing any
owner that is not `agents/<a>/workflow/<stage>/scripts` or
`agents/<a>/workspace` — the two places a designed script can run from (a
run folder is a record, not a place to design in) — with `invalid_name` and
a message naming both. `frontend/src/canvas/Canvas.tsx`'s Agent drop target
now sends `${target.path}/workspace`. The fix sits in the command handler,
so the route, the UI and the Assistant's future `add_node` all get it from
one place. Task 2 of `.docs/plans/phase-3-assistant.md`.

### BUG-006 — Script limits are read once at startup, so changing them needs a restart — *fixed 2026-09-18*

Found 2026-09-03 while wiring the run manager into `create_app`.

`backend/wocai/main.py` builds the `ScriptExecutor` from
`config.app_settings().defaults` at app-creation time and injects it into the
`RunManager`. Editing `script_timeout_s`, `script_memory_cap_mb` or
`script_output_cap_bytes` through `PUT /api/config/app` therefore has no effect
until the backend restarts, with nothing in the UI saying so. The two budget
rails do NOT have this problem — `RunManager._drive` reads
`app_settings().defaults` per run, so token budget and iteration limits take
effect immediately.

The executor is injected rather than built per run because that injection is
what makes it substitutable in tests. The fix is to have the run manager apply
the current limits per stage without giving up that seam; the wrong fix is a
second construction path inside `RunManager`, which would leave two ways to
build an executor.

Low because the defaults are sane and script limits are rarely tuned. Worth
folding into TASK-044 (budget and spend UI), which is the point where a user
first sees these numbers and expects editing them to do something.

Fixed by Task 2 of Phase 5: `ScriptLimits` are built from the app
defaults at every stage's start and passed to `ScriptExecutor.run(...,
limits=)`; the executor holds no numbers. `test_script_limits_are_read_at_every_stage_start`.

### BUG-007 — The dev backend wedges on reload while a WebSocket is open — *fixed 2026-09-18*

Found 2026-09-03, and hit repeatedly by three separate agents in the same
session, which is why it is written down rather than shrugged off.

With `uvicorn --reload` (the dev image's `CMD`) and a browser tab attached to
`/ws`, saving any backend source file makes the server print `Waiting for
background tasks to complete` and then stop answering HTTP **entirely** — the
port still accepts TCP, no request ever gets a response — until the container
is restarted. It never recovers on its own.

Workaround: `docker compose -f docker-compose.dev.yml restart backend`.

**This is a dev-loop defect, not a product one.** Nothing a user of the shipped
app can reach behaves this way: the production image (TASK-041) runs uvicorn
without `--reload`, so the reload path that wedges does not exist there.

Likely cause, worth confirming before fixing: `canvas_socket` in
`backend/wocai/api/ws.py` sits in a `while True` that blocks forever on
`await queue.get()`, with no shutdown path. Nothing cancels it when uvicorn
begins a graceful shutdown, so the reloader waits on a task that will never
finish. A shutdown event the loop also selects on — or cancelling every
subscriber queue from the app's lifespan — is the shape of the fix. Whatever
lands must not weaken the "server is authoritative on resync" behavior a
dropped socket depends on.

Fixed by Task 1 of Phase 5: `EventHub.close()` puts a sentinel into every
subscriber queue at lifespan exit and the socket loop ends on it (1001);
uvicorn's `--timeout-graceful-shutdown 3` ends a socket the drain cannot
reach. `docker compose down` returns in about 4 s; the dev reload completes
with a tab attached. `test_ws_shutdown.py`.

### BUG-010 — An interrupted run under-reports itself — *fixed 2026-09-18*

Found 2026-09-14 in the Phase 2 live exit test (run 4, restart at iteration 3).

Three small things, all about the record, none about the resume itself,
which worked:

1. While the run reads `interrupted` (with a correct reason), the stage
   that was in progress still reads `running` — the two disagree.
2. The two model calls made before the restart (4,066 tokens, visible in
   `run.log` as `replied [1588p/481c]` and `[1741p/256c]`) are in no count:
   not the stage's, not the run's, not the run monitor's. The tokens were
   spent; the run says they were not.
3. `run.log` has no line for the interruption or the resume — attempt 1's
   iterations run straight into attempt 2's `#1` with nothing between them,
   and the report has no section for the interrupted attempt (delta F's
   "one section per attempt" holds only for attempts that ended in the loop).

Worth folding into TASK-044 (spend UI) and TASK-045 (run monitor polish).

Fixed by Task 2 of Phase 5: a running stage of an interrupted run reads
`interrupted`; the observer persists spend per model call, so the
pre-restart tokens are in the record; resume appends the `(INTERRUPTED)`
section and a `[resume]` log line.
`test_resume_of_an_interrupted_run_writes_the_missing_section_and_a_log_line`.

### BUG-011 — A run-created Output node lands on top of the workflow node — *fixed 2026-09-18*

Found 2026-09-14 in the Phase 2 live exit test.

When a stage declares a second output that no placeholder is wired for,
output materialization creates a node for it. Its position is computed so
that it overlaps the agent's workflow node — the `10-items.csv` node sits
across the `10-extract` row (screenshot in the run record's browser step).
The node is right; only its placement is wrong. UI, Phase 5.

Fixed by Task 3 of Phase 5: `layout.child_position` places a run-created
node at `agent.x + 520` (the Assistant's placement uses it too).
`test_new_nodes_are_placed_beside_their_agent_not_stacked_at_the_origin`.

### BUG-012 — Per-stage token spend is visible only when the stage ends — *fixed 2026-09-18*

Found 2026-09-14 in the Phase 2 live exit test.

`run.json` and the `run.changed` event carry a stage's `usage` only once the
stage finishes; while it runs — up to a minute here, longer for a real job —
the run monitor shows 0 tokens for it, then jumps. The loop already knows
the per-iteration usage (it logs `replied [Np/Mc]` on every call), so the
run manager can update the stage's usage per iteration instead of per
stage. Worth doing with TASK-044, which is where a spend counter "during
runs" is specified.

Fixed by Task 2 of Phase 5: the run manager's observer accumulates usage
and iterations per `iteration` event and persists `run.json`, so
`run.changed` carries the spend mid-stage.
`test_spend_is_live_per_iteration_and_never_double_counted`.

### BUG-013 — `POST /projects/{id}/edges` returns the new edge's id in `node_id` — *fixed 2026-09-18*

Found 2026-09-16 by the Phase 3 final review's re-review, after the fix
wave. `_connect` in `backend/wocai/store/commands.py` now returns the new
edge's id in `CommandResult.node_id` so the Assistant's `connect` tool can
report it without diffing two canvas reads (final-review finding 8). The
`POST /edges` route shares the generic `run()` helper in `api/objects.py`,
which copies `result.node_id` into `MutationResponse.node_id` — so that one
route now answers with an edge id under a field named and typed as a node
id. Nothing reads it today (`Canvas.tsx` and `WorkflowNode.tsx` use only
`res.project`; verified by grep), so no behavior is wrong. The honest fix is
a separate `edge_id` field on `CommandResult` and `MutationResponse`, set by
`_connect` only, and `_tool_connect` reading that. Small; do it before
anything consumes `node_id` from that route.

Fixed by Task 5 of Phase 5: `CommandResult.edge_id` / `MutationResponse.edge_id`;
`node_id` stays None for `Connect`. `test_connect_returns_the_edge_id_in_its_own_field`.

### BUG-014 — A revert that fails mid-apply leaves replayed ops on disk with no entry — *fixed 2026-09-18*

Found 2026-09-16 by the Phase 4 Task 2 review. `Revert` replays an entry's
ops in reverse through `Tx`; an `OSError` at op N (an editor or scanner
holding a folder on the Windows bind mount, the case `_apply_stage_order`'s
forward rollback exists for) leaves ops 1..N-1 applied and no history entry
describing them, because `apply` writes the entry only after the handler
returns. Blast radius: one project, files intact, the log lags disk until
the watcher records the delta as a `disk_edit`. The fix is a rollback in
`apply_reverse` mirroring the forward one, or a partial entry written from
`tx.ops` on failure. Phase 5 hardening (TASK-047's territory).

Widened 2026-09-17 by the Phase 4 final review: the same gap covers every
handler that raises after `Tx` has written, not only `Revert` — a
`CreateStage` that renumbers the workflow (`_apply_stage_order`, moves
recorded in `tx.ops`) and then finds its folder name taken raises
`name_conflict` with the renumbering on disk and unlogged. `apply` writes
the entry after the handler returns, so the fix is one place: `apply`
writes a partial entry from `tx.ops` when a handler raises.

Fixed by Task 5 of Phase 5 (CR-005 delta 11): `apply` records a partial
entry from `tx.ops` when a handler raises after writing (`failed` set; the
original error propagates even if the log append fails); one Undo is the
rollback. `test_partial_entries.py`.

### BUG-015 — The prune's `keep_blobs` set is built eagerly on every logged apply — *fixed 2026-09-18*

Found 2026-09-17 by the Phase 4 final review (minor M2). `ProjectStore.apply`
builds `{m.sha for m in mirror.state.values()}` before calling
`HistoryIndex.prune`, on every logged command, although `prune` needs it only
when a cap or the mirror's superseded count triggers a collect — a set
comprehension over every mirrored file per mutation. Cost: O(mirrored files)
per apply; noticeable only on a project with thousands of surface files.
Fix: pass a callable, or let `prune` decide first and ask for the set.

Fixed by Task 5 of Phase 5: `HistoryIndex.prune(keep_blobs=callable)` is
called only when a collect runs. `test_history_pruning.py`.

### BUG-016 — The history panel's footer numbers are hard-coded — *fixed 2026-09-18*

Found 2026-09-17 by the Phase 4 final review (minor M4).
`frontend/src/history/HistoryPanel.tsx` says "History keeps the last 2,000
changes and 256 MB of content per project" as literal text, while the caps
are `Defaults` fields in `app.json` (`history_max_entries`,
`history_max_bytes`) that a user can edit. The footer lies as soon as they
do. Fix: read the caps from the app settings the Settings screen already
fetches.

Fixed by Task 4 of Phase 5: the footer reads `history_max_entries` and
`history_max_bytes` from the app-settings store.

### BUG-017 — A file nested under `files/` cannot be placed from the tray — *fixed 2026-09-18*

Found 2026-09-17 by the Phase 4 final review (minor M5). `_place_file` in
`backend/wocai/store/commands.py` makes an Input node only for
`files/<name>` (two segments); `_unplaced` lists every file under `files/`
recursively, so `files/batch/a.txt` (a folder dropped in whole, which the
watcher records file by file) shows in the tray and its drag is refused with
`invalid_name`. Either the tray lists only what can be placed, or an Input
node may point at a nested path — SPEC §2 does not say; rule it, then fix.

Fixed by Task 5 of Phase 5 (CR-005 delta 13): an Input may point at any
depth under `files/`. `test_a_nested_file_under_files_can_be_placed_as_an_input`.

### BUG-018 — Three shapes of one history entry reach the frontend — *fixed 2026-09-18*

Found 2026-09-17 by the Phase 4 final review (minor M11). `GET /history`
strips `before`/`after` from file ops and adds `state` (`entry_view`); the
`history.changed` frame carries `entry.model_dump()` whole, hashes and
canvas op dumps included; `RevertResponse.entry` is the raw `HistoryEntry`.
The history store then recomputes `state` for frames and never sees it on a
response. Harmless today (the hashes are ignored), but one view for all
three — `entry_view` applied in `_notify` and in `RevertResponse` — would
make the frame and the response what the panel reads.

Fixed by Task 5 of Phase 5: `entry_view` lives in `store/history.py` and
shapes `GET /history`, the `history.changed` frame (entry and cursor) and
the revert responses alike.
`test_one_entry_shape_reaches_the_client_from_get_frame_and_response`.

### BUG-019 — `history/` is untrusted input beyond the blob ids — *fixed 2026-09-18*

Found 2026-09-17 by the Phase 4 final review, after C1 (a blob id from
`log.jsonl` used as a path) was closed by the gate in `BlobStore.path` and
the `FileOp` shape check. The same folder feeds more into the engine: a
`FileOp.path` or a canvas op's `path` from a hand-edited log line reaches
`resolve_in_project` (confined) but a node re-added on undo takes its
`path`, `type` and `parent` from the line unchecked, and `Mirror`'s keys are
used as relpaths. Audit every field read from `history/` for what it can
make the store do, in TASK-047's security pass.

Fixed by Task 5 of Phase 5: `FileOp.path`/`.to` normalized, `CanvasOp`
sides validated as `Node`/`Edge` with a project-relative node path, mirror
keys normalized, a log line over 1 MiB dropped without being kept in
memory, and the revert's dry run refuses any op on a store-owned path
(`history_unavailable`) — a crafted line can no longer make an undo write
into `assistant/` or `history/`. Task 8 added the `Node.path` validator at
read time. `test_history_hostile.py`.

### BUG-020 — A script's write outside its workspace is recorded as a disk edit — *fixed 2026-09-18*

Found 2026-09-17 by the Phase 4 final review. Scripts are not sandboxed
(SPEC §11, known v1 limitation): a stage's script can write into `files/`
or another agent's folder. The watcher attributes a path to the live run
only under `agents/<a>/workspace/`, so such a write becomes a
`disk_edit/watcher` entry — reversible, and blamed on an editor. Attributing
every surface path to a live run is wrong the other way (a user's own edit
during a run would become a run's record). The honest fix is on the
executor's side (TASK-047: confine what a script may write), and until then
the panel should say a run was in flight when the entry was recorded.

Fixed by Task 5 of Phase 5 (CR-005 delta 12): a `disk_edit` entry records
`during_runs`, the runs live in the project when it was recorded, and the
panel says "while run … was running". Executor-side confinement stays §16.
`test_a_disk_edit_during_a_run_names_the_run`.

### BUG-021 — A turn whose entries left the 200-entry window loses its "Undo this turn" button — *fixed 2026-09-18*

Found 2026-09-17 by the Phase 4 final review. `GET /history` and the
history store keep the newest 200 entries (`HISTORY_LIMIT`); the Assistant
panel lists every turn from the transcript. `TurnItem` shows "Undo this
turn" only when one of the turn's own entries is in the window and live, so
an older turn the server's `turn_range` would still revert has no button,
and a turn straddling the window's edge under-counts the changes made after
it. Either the panel window grows to the turn's first entry on demand, or
the button asks the server what the range holds.

Fixed by Task 5 of Phase 5: `GET /projects/{id}/history/turns/{turn_id}`
answers `{undoable, undone, count, later}` from the server's own range and
`TurnItem` asks it. `test_the_turn_route_says_what_undoing_a_turn_would_revert`.

### BUG-022 — A `canvas.json` disk edit cannot be undone after a later canvas command — *fixed 2026-09-18*

Found 2026-09-17 by the Phase 4 final re-review. `Revert`'s dry run compares
the file's bytes on disk with the op's `after` sha; any later canvas command
re-serializes `canvas.json` (`write_canvas`), so the bytes differ and the
undo of an earlier hand edit is refused as "a change on disk the history has
not recorded yet" (`force` then skips it — a Revert that changed nothing).
"Undo an edit made in VS Code" therefore holds for `canvas.json` only while
nothing touched the canvas since. Fix: compare the parsed graph for
`canvas.json` ops (or a canvas-aware `_changed_by`), and let the dry run
apply a parsed canvas blob to its simulated canvas (`revert.py`, the two
suggestion-level notes of the same review: gate the parse on `op.captured`;
`sim.nodes, sim.edges = restored.nodes, restored.edges`). Phase 5.

Fixed by Task 5 of Phase 5: a `ReconcileDiskChange` that changed a
parsable `canvas.json` records node-level canvas ops (the diff of the
before blob's graph against the graph on disk) and is reverted through them,
so a later canvas command no longer blocks the undo. Residual (BUG-026): a
formatting-only hand edit yields no canvas ops and still uses the byte path.
`test_a_hand_edit_of_canvas_json_can_be_undone_after_a_later_canvas_command`.

### BUG-023 — An HTTP response overwrote a newer `run.changed` frame in the run store — *fixed 2026-09-18*

Found 2026-09-18 by the Phase 5 browser test on its first runs: under the
instant mock the final `run.changed` (finished) could arrive before the
`POST /runs` response, and `runStore.upsertRun` (no `seq` on a response)
replaced the finished run with the response's `running` copy — the monitor
showed `running` for a run that had ended (2 of 8 instrumented runs).
Fixed the same day: `upsertRun` keeps the stored run when it is terminal and
the incoming one is live. `runStore.test.ts`; the e2e asserts the verbatim
`finished` again.

### BUG-029 — The setup screen disappears after the Assistant model is saved — *fixed 2026-09-18*

Found 2026-09-18 by the Phase 5 exit check, on the production image. `App.tsx`
shows `Setup` while `needsSetup(models, settings)` is true; step 3's save
sets `assistant_model`, the app store updates, `needsSetup` turns false and
the app swaps to the project picker before step 4 ("Create your first
project") can show. The user still reaches a canvas through the picker, but
SPEC §14's step 3 never renders. Fix: latch the setup once it is shown
(`setupActive`), and leave it only through `onOpen`/`onSkip`.

Fixed the same day in Phase 5's final wave: `App.tsx` keeps the setup on
screen once it was shown (`decideSetup` in `setup.ts`, a three-state latch
cleared only by opening or skipping); re-checked on the production image
(`.docs/plans/phase-5-exit-test.md`, check 1).

---

### BUG-034 — File windows do not scroll — *fixed 2026-09-24*

Reported by the user after Phase 6: a long file in a file window could not be
scrolled. Cause: `react-rnd` sets an inline `display: inline-block` on its
root, which overrode `.file-window`'s flex column, so the body grew to the
file's full height and was clipped. Fixed by passing the flex column in
`<Rnd style>`; the image pane and the conflict/diff view also got a bounded
height; scroll bars are themed from the tokens.

### BUG-035 — Minimized windows sit at the bottom-left of the screen — *fixed 2026-09-24*

Reported by the user after Phase 6: the chip bar for minimized windows lay
over the bottom Runs panel. Replaced by `windows/MinimizedFilesTray.tsx`: small
file boxes at the top-left of the canvas panel (type badge, name, dirty dot,
close on hover, "+N" past six); click restores the window. The tray lets
canvas clicks through between its boxes.

### BUG-005 — A hard link inside the workspace defeats path-based scope confinement — *closed 2026-09-25, accepted*

Found 2026-09-03 by the security-expert agent. `AgentScope` confines by
resolving a path and checking containment, which sees through symlinks but
not through a hard link an agent's script makes with `os.link`. It widens an
agent's read reach inside a project it already runs in; it does not cross
the project boundary. SPEC §11 already accepts the larger exposure (scripts
are not isolated from the container in v1). Accepted by the Phase 7 plan:
the honest fix is the SPEC §16 per-script sandbox, not a patch here.

### BUG-024 — The backend has no lockfile — *fixed 2026-09-25*

`backend/requirements.lock` is a hashed `pip-compile --generate-hashes`
lock (setuptools pinned as the build backend); both image stages install it
with `--require-hashes`, then the package with `--no-deps
--no-build-isolation` (runtime) or the `dev` extra (dev), then run `pip
check`. The lock header has the refresh command.

### BUG-025 — A key the user embeds in a model's `base_url` is displayed as the URL — *fixed 2026-09-25*

`_validate_base_url` (`store/config.py`) refuses a `base_url` with a query,
a fragment or user-info, a scheme other than http/https, no host, or one
`urlsplit` cannot parse (`invalid_base_url`, 400); the message never echoes
the URL.

### BUG-026 — A formatting-only hand edit of `canvas.json` still uses the byte path on undo — *fixed 2026-09-25*

`revert.py`'s `_formatting_only`: an entry with no canvas ops whose graph
equals the one on disk (whitespace, key order, list order) is skipped with a
note instead of compared by bytes. A graph changed outside the log still
fails closed. The dry run now applies a whole-file restore to its simulated
graph, so both passes agree.

### BUG-027 — A run in flight at shutdown is cancelled, not drained — *fixed 2026-09-25*

`RunManager.stop(timeout_s=5)` cancels each live run and waits at most 5 s;
the supervisor writes a `[stop]` line to `run.log`; `run.json` is not
rewritten, so the run reads back `interrupted`. No run starts or resumes
while stopping (`backend_stopping`, 503).

### BUG-030 — A chain edge whose two ends are both gone is not drawn — *fixed 2026-09-25*

`canvas/UndrawableEdges.tsx`: a banner at the top of the canvas lists every
edge with no drawable end, each with a Delete through the normal disconnect
path.

### BUG-031 — The run index does not see a hand edit of `run.json` — *fixed 2026-09-25*

The run index keeps every run folder with a `(mtime_ns, size)` stamp of its
`run.json` and re-reads an entry whose stamp changed, including a file that
appears, vanishes or comes back; it is refreshed once per agent per project
read.

### BUG-032 — The Settings overlay leaves the shell reachable by keyboard — *fixed 2026-09-25*

While Settings is open, the shell and the window layer are `inert`; the
overlay is a modal dialog that takes focus and returns it to the opener.

### BUG-033 — Each resumed attempt re-does finished work, and a successful stage needs four attempts — *fixed 2026-09-25*

A resumed stage's context states the attempt number, how the last attempt
ended and its message, and the run folder's files (breadth first, at most
50, symlinked folders not entered), and tells the agent to check what exists
first. Every stage is told to call `finish_stage` as soon as "Done when" is
met. `read_file` (agents and the Assistant) returns at most 20 000
characters cut at a line boundary, with `offset`/`limit` paging and a note
when cut, without a per-line copy of the file; a file over 50 MB is refused.
The `rules.md` stub's "Done when" names the output template's files; the
Assistant keeps the two in sync and leaves budgets unset unless asked. Each
report section's closing line gives the attempt's own figures and the stage
total; `run.json` adds `attempt_iterations`/`attempt_usage`. No loop
detection: the run showed none. A live repeat of the run is left to the
user.

### BUG-038 — A blank number field in Settings saves 0 — *fixed 2026-10-15*

A blank rail is "not set": only `stage_token_budget` and `max_iterations`
may be blank (no limit, saved as null); every other rail needs a whole
number in the server's range (`settings/rails.ts`), a non-number entry is a
problem too, Save stays off while a field has a problem, and the message
names the field (TASK-077, `750e5df`, `96afc03`).

### BUG-039 — The Inspector becomes very wide when the Palette collapses — *fixed 2026-10-15*

Cause: dockview gave the Palette's width to its neighbors when the panel
closed. `closePalette` (`shell/dockLayout.ts`) keeps the Inspector's and
the Assistant's widths and gives the space back to the canvas; a test runs
the real dockview API (TASK-077, `750e5df`). Moving the Palette next to
another panel by hand is not covered.

### BUG-040 — An Assistant turn stops with no reply and no working indicator — *fixed 2026-10-15*

Cause (found in `first-project`'s transcript and log): the tenth reply of a
turn was cut at 4096 completion tokens, the `max_tokens` of the model entry
`zai`, with no text and no complete tool call; the loop did not read
`finish_reason` and ended the turn as finished with an empty reply. Fixed
by CR-013 (TASK-077, `6e8259a`, `8194761`, `8abb8f6`). The model's
reasoning most likely counts against `max_tokens` (TASK-082).

### BUG-041 — The file list of "Import from another project" shows only empty lines — *fixed 2026-10-15*

Cause: the global `button` rule's `min-height` and the grid stretch held
each tile button at 28 px. `button.wc-asset` now has `height: auto` and
`min-height: auto` (a `min-height` of 0 made the tiles of a long list
overlap; the review found it in Chrome); an e2e test lays out 120 tiles
(TASK-077, `750e5df`, `96afc03`). The `.wc-check-badge` rules were already
there.

### BUG-042 — Three keyboard focus gaps — *fixed 2026-10-16*

The one-panel group title has its whole focus ring (the tab strip cut it);
the Assistant's message box already had the accent ring (checked in a
browser); a window opened from a Markdown link takes the focus, and its
pane once the text loads (TASK-079, 3b).

### BUG-043 — The current folder name is cut in the Files panel at large text sizes — *fixed 2026-10-16*

The current folder keeps its whole name; the folders above it shrink first;
a name wider than the whole bar ends with an ellipsis inside the bar,
measured in a browser at the four text sizes (TASK-079, 3a and 3b).

### BUG-044 — The time column of the Console breaks at large text sizes — *fixed 2026-10-16*

The time column is 9ch wide and does not wrap, checked at the four text
sizes (TASK-079, 3a).

### BUG-045 — Settings controls act before the user's settings have loaded — *fixed 2026-10-25*

Found 2026-10-18 by the e2e work of Pass 5: while `userStore.load` had not
ended, a choice in Appearance was built on the defaults, and `patch` sent
the whole appearance, so the other two choices of the user went back to
the defaults on the server. Fixed in Pass 8 (TASK-069, design C17,
`322a4d6`, `f2c4657`): `userStore` has `loading` and `loadError`, and
`patch` refuses a change before the load ("Your settings have not loaded
yet."); the Appearance and Assistant sections and the Assistant-model step
of Setup are disabled until the settings load, with a live note ("Loading
your settings…", or "Your settings could not be loaded: <error>." and Try
again); the model button of the message box says "Loading…" or "Not
loaded". No SPEC change.

### BUG-047 — The export's "no space" message names the app container — *fixed 2026-10-27*

`copilot-local`, found in Task 11b. `backend/wocai/store/store.py` (about
line 1524) answers `export_no_space` with "Free space in the app container,
then export." There is no container on this branch: the export area is
`<repo>/.tmp/exports` (`WOCAI_EXPORTS_ROOT`). Name the disk of the export
area instead, and change the test that checks the text, if one does.

Fixed in the Task 11 fix round (ruling R33): the message is now "There is
not enough free space for the export file. Free space on the disk of the
export folder (.tmp/exports in the Wocai folder, or WOCAI_EXPORTS_ROOT),
then export." `tests/test_export_snapshot.py` pins the new text.

### BUG-055 — `wocai finish-stage` could make the app use the network — *fixed 2026-11-09*

Found by `security-expert` in the review of the sandbox design (2026-11-07).
`_output_path` (`backend/wocai/copilot/stage.py`) called `Path(text).resolve()`
on an absolute path from the agent. `resolve()` opens the path, so a UNC path
made the app, which is not sandboxed, do a DNS lookup and an SMB attempt, and a
device path opened a pipe. Fixed: a UNC or device path (`\\host\...`, `//host/...`,
`\\?\...`, `\\.\...`) is refused, and an absolute path is compared as text to the
project root (as the app spells it, and as it resolves) before any disk call.
A mapped drive outside the project gets no disk call either. Tests:
`test_an_output_off_this_computer_is_refused_with_no_disk_call` (six forms) and
`test_an_absolute_output_through_the_spelling_of_the_root_is_kept`. A spelling
of the root by its 8.3 short name is now refused; the run's folder in the
prompt is the long name.

### BUG-053 — Another spelling of a project or stage name passes a check — *fixed 2026-11-07*

NTFS finds a folder in any case and by its 8.3 name, but the guards and the
locks compare text. Fixed: `require_project`, `_require_stage_folder`,
`require_exact_path` on node paths and moves, `require_run` for `DeleteRun` and
`resume`, and the checks of `MoveFile`, `RenameProject`, `DeleteProject` and
`DeleteRun` under the lock. `RepointNode` now keeps each node type on a path of
that type, and an agent node can move back with its stage nodes. Two findings
of the security review were of this class in code from before: a repointed
input node in another case could delete another node's folder, and
`DELETE .../agents/EXTRACTOR/runs/<id>` deleted a live run folder. `_agents_touched`
now folds the first folder. Open from this work: BUG-054.

### BUG-052 — The UI hides a stage folder that has no node — *fixed 2026-11-07*

An agent `NodeView` has `stage_folders`, `stages_not_on_canvas` and
`stages_error`, and `ProjectView` has `agents_not_on_canvas` (with its hidden
count). A folder with no node has a row in stage order, with "Add to canvas"
(`PlaceStage`, which also repairs a stage node in another case) and delete. A
reorder sends `stage_folders`. The Files panel marks an agent folder with no
node. `_status_for` gives "missing" for another spelling. A name that the app
cannot use no longer stops the view: it counts as a stray folder. An empty
folder made outside the app now refreshes the canvas. The confirm text of a
stage delete no longer says that it cannot be undone.

### BUG-050 — A stage removed from the canvas can still run — *fixed 2026-11-06*

`copilot-local`, seen on a work computer on 2026-10-29. The user asked the
Assistant to move a comparison into a separate agent. The Assistant removed the
nodes but kept the workflow folders (`55-compare`, `60-compare`), and it said
again and again that the removal was not complete. An orphaned `30-verify-gt`
stopped stage 40. The blocked project at work was not repaired.

Cause: `remove_node` keeps the backing folder unless `delete_backing` is true,
and the runner finds stages from the workflow folders, not from canvas nodes.
After the node is gone, the Assistant has no way to remove the folder:
`remove_node` needs a node id, and no Assistant tool used `DeleteStage`.

Fix (the user approved the tool and the SPEC §6a change on 2026-11-06):

- The new turn tool `delete_stage` (`wocai delete-stage --agent --folder`)
  applies `DeleteStage` through `_apply`, with the live-run guard of the DELETE
  route, and records the change. One turn stays one transaction. A stage token
  still gives only `finish-stage` and `fail-stage`. The Assistant has thirteen
  tools.
- `get_canvas` already gave each agent's `stages`. It now also gives
  `stages_not_on_canvas`, the ones with no node.
- `remove_node` on a stage without `delete_backing` keeps its behavior. Its
  result (`stage_still_runs`, `note`) and its changelog say that the folder
  stays and that the stage still runs.
- The prompt tells the Assistant to use `delete_stage` when the user wants a
  stage gone, to check both the nodes and `stages` before it reports success,
  and to say clearly when a removal is on the canvas only.
- `_delete_stage` checked only `is_dir`. `.` named the whole workflow folder,
  `10-x/scripts` a folder inside a stage, and `10-X` the same folder in another
  case with its node left behind. It now takes only the exact name of a real
  numbered folder, also for the DELETE route.
- `AssistantToolset.dispatch` read an undefined name when a tool got an
  `OSError`, so a held folder ended as a 500. It is now a tool result.

Tests: `test_assistant_delete_stage.py`, and in `test_copilot_turns.py` two real
turns through the fake Copilot (a stage whose node is gone, and a stage with its
node, an attached script and a direct edit), with undo; `test_copilot_stage.py`
has the stage token.

The UI does not show a workflow folder that has no node. This fix did not
change the frontend.

The review of `eb12cbb..HEAD` (2026-11-06) gave these changes:

- The exact agent name: `require_agent` (the store) replaces
  `RunManager._require_agent`. `delete_stage`, `add_node`, the routes that take
  an agent (`assert_free_agent`), the move route, and the agent, stage, script
  and settings handlers use it before the guard. `Extractor` and `EXTRAC~1`
  passed the guard and deleted the folder of a live run. The node paths have
  the same check (`require_exact_agent`, `agent_of`): a repoint to
  `agents/EXTRACTOR`, then `delete_backing`, deleted the agent too. When a
  folder has the name in another case, the error names the spelling on disk.
- `delete_stage` refuses a file above the history cap, before it deletes
  anything (SPEC §6a). The delete of a stage row does not change. `Tx` compares
  the `lstat` size with the cap before it reads, and hashes such a file in
  blocks.
- `Tx.rmtree` adds its ops after the capture, so a file that cannot be read
  leaves no entry. When a file is held, it keeps only the ops of what really
  went and takes the paths that stayed out of `over_cap`, so undo restores that
  part. The tool's error names the held file, and for a partial entry it says
  that part of the folder went and if undo restores it.
- `get_canvas` lists the numbered folders also when a stray folder is there,
  and `stages_error` names the stray folder. `remove_node` folds case as
  `get_canvas` does, and a stage node with a one-part path no longer crashes it.
- `GuardedCommand.guard`: the live-run guard runs again under the lock for
  `CreateStage`, `RenameAgent`, `DeleteAgent`, `RenameStage`, `ReorderStages`,
  `DeleteStage` and `RemoveNode` with `delete_backing`.
- `snapshot` skips an agent node off its folder: `update_node` with
  `path="notes"` made it raise, and each later turn failed.
- `setup.ps1`, `start.ps1`, `dev.ps1` and `probe-copilot.ps1` remove
  `PSExecutionPolicyPreference` while pip, npm, Wocai or the probe runs, and put
  it back. `setup.ps1` runs `npm.cmd`: an `npm.ps1` would need that policy.

### BUG-049 — Each log and record update copies the full file for undo — *fixed 2026-11-06*

`copilot-local`, found on a work computer on 2026-10-29. Each streamed event
of a turn copied the whole log into `history/blobs/`. One project had 13,503
unreferenced history copies, 31.737 GiB. The fix at work cannot leave that
computer (TASK-087), so it was built again here. At work, 12 regression cases
failed before the fix, and 18 focused checks and 147 related tests passed after
it.

Cause: `ProjectStore.apply` kept internal updates out of history entries, but
its `capture` check tested only the author and `NEVER_UNDOABLE`. The Assistant
is an undoable author, so `AppendAssistantLog`, `RecordAssistantTurn` and a
second `WriteTurnPrompt` of one turn stored the old bytes, and no entry cited
them. `WriteRunState` and an `AppendFile` onto a runtime-owned name in a run
folder had the same gap. The run manager writes these as `agent_run`, which is
never captured, so they made no copy in the app.

Fix: `_is_trail` in `backend/wocai/store/store.py` is the one check for the
capture, the entry and the partial entry. The records keep their contents.
User and Assistant edits keep undo and redo, also "Undo this turn". A user's
own `files/run.log` stays an ordinary edit. The watcher was not a second route:
`assistant/` and `runs/` are not on the mirror's surface. Tests hold this too.
No SPEC change: SPEC §7 already calls these files records, not entries.

`backend/tests/test_trail_capture.py` has 46 cases: 21 failed before the fix,
all on the blob check, and 25 are guards that passed before it. All 46 pass
after it, with 741 other related tests.

The sweep for old unreferenced copies: not built, by the user's choice. Old
copies stay in a project until `HistoryIndex.prune` next collects blobs (when
a cap is crossed, or after more than 200 superseded mirror copies in one
process). The project at work was cleaned one time by hand, offline: 52 history
entries, 17 mirror records and 35 referenced copies stayed, and no log was
deleted.

## CR — Change Requests

### BUG-028 — `during_runs` carries bare run ids, unique only within an agent — *fixed 2026-09-23*

**Scheduled in Phase 6, TASK-055** (the history panel moves there;
approved 2026-09-23, review B4).

Found 2026-09-18 by the Phase 5 Task 5 review. `HistoryEntry.during_runs`
lists run ids (`YYYYMMDD-HHMMSS`), and two agents started in the same second
share one; the panel's "while run … was running" is then ambiguous. Fix:
`agent/run-id` strings from `RunManager.live_run_ids` (with the agent), and
the label shows both.

Fixed in TASK-055: `during_runs` holds `agent/run-id` strings from
`RunManager.live_run_ids`; the run store and the delete-run check use the
same qualified ids; the history panel's label names the agent and the run.

### CR-018 — Context compaction — *closed 2026-10-26, built*

From TASK-071 (Pass 7). The design is
`.docs/plans/pass-7-context-compaction-design.md`; the user approved it on
2026-10-18, with these answers: **Q1** compaction is on by default; **Q2**
the summary is a separate request (a fixed summary prompt and the rendered
span, no tools; C1); **Q3** at the cap the stage or the turn stops at the
provider's next refusal. Applied to `Wocai/SPEC.md` on 2026-10-18 (the
second amendment of that day). Built in TASK-071 (Pass 7); the SPEC text
is the user's to review. At the end of the build, one wording of the SPEC was
aligned with the code (the cap reason: "compaction was tried N times in this
attempt, the limit").

The final whole-branch review found seven places where the SPEC text and
the built code were different. Controller ruling R8: the SPEC follows the
code. The seven alignments are applied to `Wocai/SPEC.md` (2026-10-18).
The user reviewed them on 2026-10-26, in two groups (what the files and
the screen show: A1, A3, A4, A5; the rules: A2, A6, A7), and accepted
each as written; nothing changed:

- **A1 §5, the record** — the example of a failed `[compact]` line is now
  `10-extract #37 42 messages → compaction failed: the summary was cut at
  the output limit [41000p/8192c]` (the words of `describe_compaction`), not
  "… failed: summary cut at 8192 tokens".
- **A2 §5, "The run fails loudly…"** — the second refusal ends the stage
  only when no other reply came between the two refusals. Each reply that
  the provider does not stop resets the rule, also a reply cut at the output
  limit (it was "no complete reply").
- **A3 §5, the record** — the report line of a failed compaction ends
  "The stage ended." on the reactive path, and "The stage continued without
  it." on the proactive path.
- **A4 §5, the record** — the stage timeline chip shows "Compaction failed"
  when every compaction of the stage failed, and "Compacted N×" (N done
  compactions) otherwise. USER-GUIDE "Compaction" says the same.
- **A5 §4, `run.log`** — the continuation lines also include `summary | `
  lines under a done `[compact]` line, and the Console shows them.
- **A6 §11, the compaction rails** — the rule `compaction.trigger_ratio` ≥
  `masking.trigger_ratio` is checked when the settings are saved (a 422 on
  `PUT /config/app`); an `app.json` that breaks it still loads, and Settings
  shows the problem and blocks the save (ruling R1).
- **A7 §6, compaction in a long turn (and the §5 list of reasons)** — a head
  that is too large alone gives the `nothing` reason ("… there is no earlier
  step to summarize. The start of the turn and its last step are too large
  alone …"); the reason "also after compaction" comes only after a done
  compaction.

- **S1 §3** — `run.json` records each stage's compactions (numbers and codes
  only), and the compaction settings and trigger of its latest stage.
- **S2 §5 Run lifecycle, item 4** — after the masking lines, one report line
  for each compaction of the attempt.
- **S3 §5 "Prompt caching and masking"** — a new **Compaction** part (the
  trigger, the span and the tail, the summary request, the prompt's facts,
  the frame, the reply checks, "a view, never an edit", "mask first, then
  compact", the cap of 3, "a summary call is not an iteration; its tokens
  count", the record); the masking "Known limit" sentence changes.
- **S4 §5 "The run fails loudly…"** — with compaction on, a refusal first
  gives one forced compaction; at the cap, after a compaction or when the
  summary fails, the refusal ends the stage as `model_error` with a named
  reason; with compaction off, the reason adds "or turn on Compaction".
- **S5 §5 "The model's reasoning"** — the summary request carries no
  reasoning; the summary reply's reasoning is dropped.
- **S6 §6** — "Compaction in a long turn" (the same engine, the head never
  summarized, the `compact` chat step, `assistant.log`, the turn's record);
  the context meter counts the last main call only; the tooltip line.
- **S7 §8** — with no `context_window`, compaction starts only when the
  provider refuses; the summary call uses the same model entry; the usage
  includes the summary calls.
- **S8 §11** — the Compaction rails (`enabled` true, `trigger_ratio` 0.8,
  above 0, at most 0.95 and at least `masking.trigger_ratio`, `keep_recent`
  4, at least 1, `max_per_attempt` 3, 1 to 20); the budget counts the
  summary calls; the summary is redacted, its text only in
  `run.log`/`assistant.log`.
- **S9 §16** — the compaction item is removed (the words "in the
  request-view function" are not kept: the view function is pure and makes
  no model call).
- **S10 §13** — the compaction tests with the fake LLM and the mock server.

### CR-011 — Phase 9 spec deltas — *closed 2026-10-26, built*

Found while the plan and the build of Phase 9 showed that CR-010 left a
point open or described one wrongly. R1–R5 are the user's rulings of
2026-10-01. R6–R25 are the architect's recommendations; the user approved
the plan on 2026-10-01 and said they apply as written, and that D1–D11 of
the plan apply too. X1–X13 are rulings made while the phase was built.
Applied to `Wocai/SPEC.md` on 2026-10-01 (the amendment paragraph names the
sections; the design-system text changed the same day). The plan,
`.docs/plans/phase-9-interface-redesign.md`, has the full text of R1–R25.

The user's review, 2026-10-26 (TASK-081): R6–R25 and X1–X13 were explained
in five groups (the Assistant panel, the Console and the Runs panel; the
Files panel; the look and the design tokens; the shortcuts, the Palette,
the Markdown viewer, the project list and Settings; the security notes),
and the user accepted each group as written. Nothing changed. The known
limits L5, L6 and L8 of X9 stay in SPEC §11; a later task can move the
import off the event loop (L6).

- **R1 Per-user config.** A user's settings are in `config/users/<author id>/`
  (`settings.json`, `layouts/<project>.json`, `assistant-memory.md`); the id
  is `local` (one user in v1; Phase 10 is deferred, CR-017). No history
  entry (SPEC §3, §6).
- **R2 The Assistant's model** is a user setting; `AppSettings.assistant_model`
  is gone; the user chooses it again after the upgrade (SPEC §6, §8).
- **R3 Prices.** `ModelEntry.prices` (optional); the cost is calculated when
  shown, never stored; "—" with no prices; a budget stays in tokens (SPEC §8).
- **R4 A fuller `run.log`.** A script's stdout and stderr as continuation
  lines, the last 4,000 characters of each (SPEC §3).
- **R5 Text scale.** 11 px caption by default, 10 px at Small; replaces
  Phase 7's 12 px floor (SPEC §4 via the design tokens).
- **R6 Context meter.** The `prompt_tokens` of the last request of the last
  turn; the window of that turn's model; no ring without `context_window`;
  nothing before the first turn. "The next request" became "the last
  request" (SPEC §6).
- **R7 No "Writing" state.** The working indicator has Waiting, Working and
  Done; the spark is the second motion (SPEC §6).
- **R8 The Console follows `file.changed`.** A debounced (250 ms) range read
  from the last offset; the first read takes the last 256 KiB (SPEC §4).
- **R9 Import rules.** Targets, sources, caps, folder structure, flat files
  from another project, `(n)` naming, a canvas drop makes Input nodes and a
  Files-panel import makes none (SPEC §4).
- **R10 Thumbnails.** Images through `/raw` (up to 5 MiB), the first 2 KiB
  of text files, a glyph for the rest (SPEC §4).
- **R11 Promote** sends `append_output`; one `UpdateAgentSettings` entry.
- **R12 Rename and Delete.** A new `MoveFile`; a delete removes the node of
  the file in the same entry; folders cannot be renamed or deleted (SPEC §4).
- **R13 Files outside the two scopes** do not show in the Files panel
  (SPEC §4, USER-GUIDE).
- **R14 Project status.** `GET /projects` carries `status` and `changed_at`;
  `project.status` on the user topic; the wording of the status line
  (SPEC §4).
- **R15 The accent list.** Focus, selection, the running stage, the primary
  action, links and the active label; folder icons, Console tool lines and
  task-list check boxes use `text-secondary` (SPEC §4).
- **R16 Hover tokens.** `accent-<name>-fill-hover` for the six accents in
  both themes; text on a fill uses `text-on-accent`.
- **R17 Generated tokens.** `npm run gen:tokens`; the file is committed;
  `tokens.test.ts` fails when it is stale.
- **R18 Settings → History** stays editable (shared settings).
- **R19 Shortcuts.** Esc stops a turn only when focus is in the Assistant
  panel; in a maximized window, Escape restores first, then closes (SPEC §4).
  The keys themselves changed after the probe: see X13.
- **R20 The model picker** shows the host of the base URL (SPEC §6).
- **R21 Palette.** Where it docks; Enter on Stage or Script; a click on Input
  (SPEC §4).
- **R22 Markdown viewer.** The meta line; the view is kept for the browser
  session only (SPEC §4).
- **R23 No drag of a script onto a stage** in Phase 9.
- **R24 The account slot** is empty in Phase 9; sign-in, the account menu and
  Sign out are in the deferred users design (SPEC §16, CR-017).
- **R25 Design-system text** corrected (`size-row`, `bundle.js`,
  Workspace per user and project, the motions).
- **X1 MoveFile** refuses (`name_conflict`) a path that another node already
  shows, followers excepted (code review of Task 4).
- **X2 Delete is off** for `agent.json`, `soul.md`, a stage's `rules.md` and
  every file of `environment/`; Rename is off outside the import targets and
  for a stage's `rules.md`; the tooltip says why (SPEC §4).
- **X3 Delete on each run row** in the Runs panel; a stored terminal run is
  never replaced by an older live snapshot; a new live run replaces a deleted
  run in the Console (SPEC §4).
- **X4 Every end that is not "finished"** shows as an error line in the
  Console; the stream buttons appear only for runs that ended by exit,
  timeout or kill (SPEC §4).
- **X5 The folder listing** stops at 5,000 entries with a `truncated` flag
  and a note in the panel (SPEC §4).
- **X6 An imported file name** has at most 255 characters and 255 bytes (the
  ` (n)` stem is shortened; CR-015 replaced the 250 of Phase 9); every name and path is checked before the first write; `rules.md`
  is compared case-folded (SPEC §4, §11).
- **X7 A 422 body** carries only `loc`, `msg` and `type`; a position must be
  finite (SPEC §11).
- **X8 A Files-panel delete** of a file that a node shows removes the node in
  the same entry, after a confirmation (plan D5; SPEC §4).
- **X9 Known limits** recorded by the security review (SPEC §11): M1, no limit
  on the upload body before the caps (fixed in Pass 4, CR-015); L5, a
  move checks and then renames, so a script can take the path between the two
  steps; L6, import I/O on the event loop; L7, two places read the author id
  and must change if the deferred users design is built (now a note in SPEC
  §16, CR-017); L8, the browser walks a dropped folder fully before
  it checks the caps.
- **X10 The Palette capsule cannot be hidden**; the View menu switches it
  between collapsed and expanded (plan D6; SPEC §4).
- **X11 Two classes** with no user (`.wc-field-error`, `.wc-toast .wc-detail`)
  were deleted from `app.css` at the exit (plan D8).
- **X12 The Files filter** goes back to "All" when the scope changes between
  Inputs and Workflow, because "Not on canvas" and "Not declared" are two
  different filters (final review; SPEC §4).
- **X13 Shortcuts after the probe** (the user, 2026-10-02): the Markdown
  toggle stays Cmd/Ctrl+E and is caught at the document while a Markdown
  window is the active file window (in Chrome on Windows, Ctrl+E with the
  focus outside the window opened the address bar); "All projects…" has no
  shortcut (Shift+Ctrl+O started the user's AMD software). The R19 Alt
  forms are not used (SPEC §4).

### CR-010 — Interface redesign and users (Phases 9 and 10) — *closed 2026-10-26: E1–E10 built; U1–U10 deferred*

Designed with the user on 2026-10-01 as the Design System artifact
<https://claude.ai/artifact/G8C5xBeZgWTonLesAZJw8o>, copied to
`.docs/design-system/`. The user asked for every change to go into the spec,
and ruled the open points: models and keys are shared and the rest belongs
to each user; the sign-in screen says "No access" for an email that is not
on the list; two phases; the design system is linked and copied. Applied to
`Wocai/SPEC.md` on 2026-10-01 (the amendment paragraph names the sections).
The points marked (flagged) are details added to make the spec complete,
not choices the user made. Phase 9 (E1–E10) is built (2026-10-01); what the
build changed is in CR-011. U1–U10 are deferred with Phase 10 (the user,
2026-10-18, CR-017): they are kept in SPEC §16, not in the sections that
describe v1.

Closed 2026-10-26, when the user finished the review of CR-011. The flagged
point of E2 (the layout kept per user and project) is the user's own ruling
R1 of CR-011. The flagged points of U4, U5, U6 and U8 stay with the users
design in SPEC §16; TASK-075 takes them to the user again if Phase 10
starts.

Phase 9 — interface redesign (SPEC §4, §6, §15):

- **E1 Look.** Light, Dark and Automatic; six accents (Blue, Purple, Pink,
  Orange, Green, Graphite); four text sizes that change all text, canvas
  nodes and editors too. Every color is a token; text meets WCAG AA in every
  theme with every accent. System fonts only; Lucide icons. Settings gets an
  Appearance section. Replaces Phase 6's one dark design system and
  TASK-063.
- **E2 Default layout.** Toolbar; Inspector left; canvas center; Assistant
  right at full height; under the Inspector and the canvas, Files (left)
  and a group of Console, Runs, Environment and History (right). "Reset
  layout" in View returns to it. The layout is kept per user and project
  (flagged: it was per browser).
- **E3 Palette.** Collapsed by default: an icon capsule in the canvas's
  top-left corner, one icon per object type and "Expand palette"; expanded,
  the left panel as before.
- **E4 Files panel.** The project's file manager: a folder tree in two
  scopes, Inputs (`files/`) and Workflow (`agents/`, `environment/`), and
  large tiles with thumbnails. "Not on canvas" (an Input with no node) and
  "Not declared" (a latest-run file nothing declared, with "Promote to
  output template") replace the unplaced-files tray. Drag a tile onto the
  canvas to make an Input.
- **E5 Import.** From this computer (file picker or drop) into the current
  folder, and from another of the user's own projects (`files/`,
  `workspace/` and run folders only). An import copies, renames on a name
  clash, and is one history entry.
- **E6 Console.** The live log of a run — stage headings, tool calls,
  script output, tracebacks — read from `run.log`, `stdout.txt` and
  `stderr.txt`. It adds no state.
- **E7 Markdown viewer.** A `.md` file window opens rendered, with one
  raw/rendered toggle (Cmd/Ctrl+E). HTML in Markdown is shown as text.
- **E8 Composer.** Attachment capsules; a + menu (attach a project file,
  upload, open memory); a model picker that sets the user's Assistant
  model; `@` to attach a project file; a context meter (share of the
  context window, with tokens, cache hit rate and turn cost in its tooltip);
  Send that becomes Stop.
- **E9 Working indicator.** A wiggling spark and one line that names the
  current step while a turn runs; the turn ends with a footer (time,
  tokens, cache hit rate, cost, Copy, "Undo this turn"). With the
  running-stage pulse, the only motion that no user action starts; none
  with reduce motion.
- **E10 Projects.** Pinned projects on the project picker with a live
  status; the project name in the toolbar opens a switcher of the pinned
  projects with their status (Shift+Cmd/Ctrl+O for all projects). Pins are
  user settings, never in a project.

Phase 10 — users (deferred 2026-10-18, CR-017; now SPEC §16 only):

- **U1 Sign-in.** Email first; an email on the allow list gets a one-time
  code by email; one not on the list sees "No access for this email".
  Sign out on the project picker's account menu and in the Settings
  sidebar.
- **U2 Placeholder code.** Until an email sender is configured, the code is
  `DEMO` and the code step says so.
- **U3 Separate folders.** Each user has a projects folder,
  `/data/projects/<email>/`; the API confines every path to it. No access
  between users; no sharing.
- **U4 Config scope.** Shared: models and keys, run defaults, script
  limits, masking. Per user, under `config/users/<email>/`: the
  Assistant's model, the app-wide Assistant memory, appearance, pins,
  layout. There is no admin role: every signed-in user can edit the shared
  models (flagged).
- **U5 The allow list** is `config/allowed-emails.txt`, one address per
  line, edited by the person who runs Wocai (flagged: file name and form).
- **U6 Sessions** (flagged): a code works once, for 10 minutes; five wrong
  codes end it; Send again waits 60 s; the session is an HttpOnly,
  SameSite=Strict cookie that Sign out ends.
- **U7 The author** of every history entry and run is the signed-in
  user's email (the seam of §9 is activated).
- **U8 Known limits.** The "No access" answer shows which emails are on
  the list; `DEMO` lets anyone in who knows a listed email; scripts can
  still read every user's projects in the volume, because the worker is
  shared (flagged); no HTTPS.
- **U9 Future.** A manager container that starts one set of containers for
  each user, a slice of the app per user (§16).
- **U10 No migration** (ruled 2026-10-01): Phase 10 starts with no
  projects; the projects made before it are deleted, not moved. The first
  allow list holds the user's own address (TASK-075).

Staleness check (the user asked that the spec not be stale): on 2026-10-01
the architect agent compared the rest of the spec with the code and the
docs and found 27 statements that no longer matched the build. Each was
checked against the code and corrected: the missing 2026-09-24 (CR-007) and
2026-09-28 amendments and the closed CRs' location (header); Req_Extractor
in `archive/`, the worker container (§1); one Input per file, where a
Script lives (§2); the store-owned files, `ended_by` values, the second log
of a second (§3); the agent scaffold (§4); every reason a run refuses to
start, the ` — attempt <n>` heading, cancel and resume, the full stage
manifest, the read scope, `finish_stage`'s check, `model_error` (§5, §12);
the Assistant without a model, its store-owned write limit (§6); the key
sources and the fixed label (§8, §14); the dev compose file, the container
hardening (§10); the proxy's ports and blocked ranges (§11); the browser
suite and the real worker in tests (§13); TASK-062, TASK-069, TASK-070 and
TASK-072 in §16. Outside the spec, `docker-compose.yml` and
`.claude/agents/security-expert.md` still say "no authentication yet
(TASK-072)", which stays true: Phase 10 is deferred (CR-017).

### CR-019 — Stage run, Output pins removed, Save a copy — *closed 2026-10-26, built*

From TASK-069 (Pass 8). The design is
`.docs/plans/pass-8-stage-run-design.md`; the user approved it on
2026-10-25, with these decisions and the calls C1–C29 as written:

- **D7** Output pinning goes away completely. Every Output follows the
  newest successful run whose stage made the file.
- **D8** Each file window gets **Save a copy**: a copy of the file as it is
  now, into `files/` as `<stem>-<YYYY-MM-DD-HHMM><ext>`.
- **D9** Only a successful **stage run** makes the Outputs of later stages
  stale; a full run that fails later does not.
- **Q1** The stamp in the copy's name is the browser's local time: the
  browser sends its `stamp`, and the server checks only its form (C26
  changed).

Applied to `Wocai/SPEC.md` on 2026-10-25 (header date and amendment
paragraph added):

- **S1 §2 "Outputs"** — an Output follows the newest successful agent run, or the newest successful stage run whose own stage declared the file (a copy does not count); no pin; a template entry is a name and a description; a failed run's file never shows on an Output; the stale state (definition, derived at read time, only after a successful stage run, the badge sentence).
- **S2 §2 "Stage outputs"** — a stage row shows the declared outputs of the newest workflow run that ran that stage.
- **S3 §3** — `run.json` `kind` `agent`, `stage` or `script`; the `stage_run` record; the stage run's report header; the `[copy]` and `[warn]` lines in `run.log`; `agent.json` entries `{name, description}`, an unknown key ignored on read; export format version 2, and the "pin is null" sentence removed.
- **S4 §4** — the Run icon on each stage row; "Run this stage" and the plan line in the stage inspector; the Output row hint and stale badge; the Output's inspector line; the `stage` badge, the source line and Resume in the Runs panel and the inspector run list; the Console picker label; the status line of a stage run; Save a copy in the file windows (the name form with the local stamp and `-2`, disabled while unsaved, the toast, the copy in `files/` "Not on canvas", undoable).
- **S5 §5** — a new part "Stage runs" (only that stage runs, the source rule, the copy of the declared results, the refusals and the "run first" messages, the warnings, the first stage, the start checks and the plan, Resume, Cancel and Delete, one live workflow run per agent); three objects can run (agent, stage, script), and only the chain run stays future work; a failed stage run can be resumed; Run lifecycle steps 1 and 5 "resolved as §2 says"; a stale upstream warns and does not refuse; "Script runs": a script run is never a candidate; the environment check and Sync name the stage run.
- **S6 §5 "The agent loop"** — the first user message of a stage run says so and names the source; the prior-outputs title; the system message does not change.
- **S7 §6** — `start_run` takes an optional `stage`; the run summary, `get_canvas`'s stale note, and the two prompt sentences.
- **S8 §7** — item 7 "Adding or removing an Output"; new item 11, the copies of a stage run are records that cannot be undone; new item 12, a Save a copy is a user edit, one entry, undoable.
- **S9 §11** — new "Copy rails": the stage-run copy limits (256 MiB a file, 1 GiB in all, `copy_too_large`), links and special files refused, only paths in the source run folder; the Save a copy sources (`files/`, `agents/`, `environment/`; never store-owned, never `assistant/`, never a link; `copy_source`), its 100 MiB limit and the stamp form; the project import: "A pin that is not null" removed, the manifest is version 2, a version 1 export refused.
- **S10 §12** — a stale Output is a state, not an error; an Output is a file or a placeholder, never missing; the new codes `copy_too_large` and `copy_source`; "Not declared" counts the stage kind.
- **S11 §13** — the stage-run and Save a copy tests with the fake LLM; the two e2e steps.
- **S12 §16** — the stage run removed from the "Stage run and chain run" item (now "Chain run").
- **S13 the CR-005 paragraph at the top** — "Output pinning (§2);" removed.

**The user's review, 2026-10-26.** TASK-069 is built (see the TASK
section). The build made rulings that the SPEC text did not hold. The user
approved all 28 proposed SPEC sentences on 2026-10-26, in three groups
(texts; codes and refusals; behavior details), and they were applied to
`Wocai/SPEC.md` the same day (§2, §3, §4, §5, §6, §7, §11, §12 and the
amendment paragraph at the top). The rulings, as approved:

- **Texts and forms.** The stale sentence shows the local day and time in
  the UI ("24 Oct 09:15"), and the ISO time in the report, `run.log` and
  `get_canvas`. The size examples "12.4 MB" cannot occur: from 10 the size
  is a whole number ("12 MB"). The stale lines of a report header start
  with "Warning: ". Two stages are "10-extract and 20-classify"; three or
  more are "10-extract to 30-report". The user ruled on 2026-10-25: a count
  of one file is "1 file" (singular) in all count texts of the pass
  (`sizes.files_text`: "1 file", "<n> files", "no files"), in the report
  header ("<k>: made in run <S>; 1 file copied.", "Copied into this folder
  (1 file, <size>):"), the `[copy] 1 file, <size> from run <S> (…)` line and
  the history summary "copied 1 file of run <S> into run <T> of <agent>".
  With no file to copy, the header says "Copied into this folder: no
  files." and lists nothing, and a stage line says "<k>: made in run <S>;
  no files copied." (new texts for the user's review).
- **New texts.** The W-newer forms for more than one stage between and for
  the last needed stage; the warnings for a declared path that is not
  copied (a path the app cannot use, a path outside the source run folder,
  a record of the source run); the per-file limit message (256 MiB);
  `[copy] no file to copy from run <S> (…)`; a resume whose record names a
  copied path that is not in the folder of the run (`name_conflict`): "Run
  <T> records <path> as a copied file, but the path is not in the folder of
  the run, <folder>/. This can occur when the agent got a new name after
  the run. Start a new stage run."; "The copy from run <S> failed:
  …"; "Stage <stage> did not run. …" and an `[end]` line for a stage run
  with 0 attempts; `[stop] backend stopped during the copy; run
  interrupted`; the first stage's context line; the renamed-stage sentence
  only when the agent has a workflow run and no run had that folder.
- **Codes.** `copy_not_supported` (507); `write_conflict` (409) for a temp
  file that changed before the link; `path_outside_project` for a link and
  `not_found` for a folder, a special file or a missing file in Save a copy;
  `not_found` for a Resume whose source is gone; `name_conflict` for a
  hand-edited record with no source; `backend_stopping` for a start while
  the backend stops; `invalid_name` for a path over 4096 bytes.
- **Behavior.** No `(INTERRUPTED)` section for a stage with 0 attempts (also
  in a full run, P18); the stale upstream `[warn]` lines at each start and
  each resume; the stage pane gets the plan again also when `agent.json`
  changes; an undo or a redo that waited behind a copy is refused with
  `history_out_of_date` when an undoable entry or a revert came between,
  also with no `expect`, and, when only a run's records came between, it
  gets the route's guard again under the lock (a turn, a sync or a run
  that started while it waited refuses it with the guard's code); a
  refusal of the second check of a stage-run start is redacted;
  `get_canvas`'s `latest_run` is the newest workflow run, with its kind;
  the `start_run` description names the stage run; the "(finished <when>)"
  of the stage pane's plan line is the time when the last needed stage
  finished in the run that made it (for a source that copied the stage,
  the time of the run it copied from).
- **Known limits (§11).** Both copies run in a worker thread under the
  project lock: the event loop and the other projects do not wait, the
  commands of the project do (also for the up to 1 GiB of a stage run); a
  cancel waits for the copy; the read cap of limit plus one byte applies to
  the stage-run copy too.
- **BUG-045 (§4 Settings).** The Settings controls are disabled until the
  user's settings load, with an error and Try again; the model button says
  "Loading…" or "Not loaded".

### CR-017 — Users deferred; the project export and import limits — *closed 2026-10-18, built*

The user's decisions of 2026-10-18, applied to `Wocai/SPEC.md` the same day
(the amendment of 2026-10-18). Built in Pass 6 (branch
`pass-6-size-limits`, commits `96759cd`, `d0aec63`, `8171f78`, `251981e`;
reviewed, one fix round that also removed the multi-user wording from two
Settings texts and from the code comments). Suites at the end: backend
2150 passed, 1 skipped; frontend 1331 tests in 97 files; lint; build;
e2e 17.

- **D1 Users deferred.** The user's words: "we skip the users for now; each
  can run its own docker container and can access data through VS Code."
  Phase 10 (CR-010 U1–U10, TASK-075) is deferred. v1 has one user, author
  id `local`; the account slot stays empty; the auth seam stays inert. Each
  person runs their own set of Wocai containers and reaches their projects
  through VS Code (SPEC §1, §10). The users design moved out of SPEC §1, §3,
  §4, §6, §8, §9, §10, §11, §13 and §14 into one §16 item, "Users and
  sign-in", which keeps its essential points: the auth middleware, the
  allow list and the one-time code (`DEMO`), the session, the account menu
  and Sign out, the email as the author id, a projects folder per user, the
  shared and per-user settings, no migration, the known limits, the tests
  and the exit test, and the former §11 known limit "two places read the
  author id". §15 marks Phase 10 as deferred. D1 changes no code.
- **D2 Project import limits.** At most 1 GiB in all (uncompressed: the
  files under `<id>/`) and 256 MiB for one file; 5,000 files and 10,000 zip
  entries stay. The body limit of the import route is the 1 GiB total plus
  8 MiB (1,032 MiB, 1,082,130,432 bytes). The Files-panel import does not
  change: 100 MiB a file, 256 MiB and 1,000 files an import (SPEC §4, §11).
- **D3 An export refuses the size limits.** An export over the size limits
  of an import is refused (409 `export_refused`), not warned: a project
  whose files total more than 1 GiB, or a file larger than 256 MiB (the
  refusal names the file). The count limits (more than 5,000 files, more
  than 10,000 files and folders) stay warnings; the refusal of more than
  50,000 files and folders stays (SPEC §4, §11, §12). From the build
  (flagged for the user's review): the old warning for a zip larger than
  the import route's body limit is a refusal too, with the other sizes.
- **D4 The accepted cost.** The export packs the project under the project
  lock on the event loop, so a large export stops other requests for its
  duration: about 5–10 s at 1 GiB (it was about 1–3 s at 256 MiB). SPEC
  §11's known limit and decision I2 in `.docs/architecture.md` give this
  figure.

The docs changed with it: `Wocai/SPEC.md`, `Wocai/USER-GUIDE.md` ("Start
Wocai", "Share or move a project"), `.docs/architecture.md`,
`.claude/CLAUDE.md` and this file.

### CR-016 — Export and import a project — *closed 2026-10-18, built*

From TASK-083 (Pass 5). The user approved D1–D11 on 2026-10-17; D1–D10 are in
`Wocai/SPEC.md` (the second amendment of 2026-10-17: §3 what an export holds
and a project id that never starts with ".", §4 the picker and the two
dialogs, §5 no Sync after an import and no export while the project is busy,
§11 the project export and import rails and their known limits, §12 the
errors, §16 the portability path), and D11 (the USER-GUIDE section "Share or
move a project") was written when the feature was built. The points S1, S3,
S4, S5 and S12 of the plan's review, approved on 2026-10-17, are in SPEC too:
the import removes the pins header of `requirements.txt`; an export packs
under the project lock on the event loop (a known limit); an export refuses
more than 50,000 files and folders; every export can be imported (content
refusals; size and count only warn); after an import the app opens the new
project. Built in TASK-083. The error code names are plan choices and are in
`.docs/architecture.md`, not in the SPEC.

### CR-015 — Request size limits and one name limit — *closed 2026-10-17, built*

From TASK-080 (Pass 4). The user approved on 2026-10-17 (SPEC §4, §11, the
amendment of 2026-10-17): a limit in front of the app refuses a request
body over 257 MiB on the upload route and over 32 MiB on every other route
before Starlette stores any of it (M1 of the Phase 9 security review, no
longer a known limit); the temporary file of every write gets a name of
fixed length, so every file name the app writes has the same limit of 255
characters (the import's 250 goes). Built in TASK-080. On 2026-10-17 the
user also approved a byte limit (found by the reviews): a name has at most
255 characters and 255 bytes in UTF-8, checked before the first write. The
user also approved (same day) that a project rename or delete is refused
with `turn_in_progress` while the project's Assistant turn runs (before, the
folder moved under the turn and the turn failed). And (same day, found by
the review) a name the app cannot use (not UTF-8, or not allowed on
Windows) is hidden with a count, and a delete, rename or move of a folder
that holds one is refused and names it (SPEC §12). Derived, for the user's
review in Pass R: a project id has at most 250 characters, so that
`layouts/<id>.json` fits in 255.

### CR-012 — The Assistant puts files on the canvas — *closed 2026-10-16, built*

Approved by the user on 2026-10-15 (SPEC §4, §6). Built in TASK-078.

### CR-014 — The model's reasoning in the tool loop, and other stop reasons — *closed 2026-10-16, built*

Approved by the user on 2026-10-16 (SPEC §5, §8). Built in TASK-082, with
the live check recorded there.

### CR-013 — A model reply cut at its output limit — *closed 2026-10-15, built*

Approved by the user on 2026-10-15 (SPEC §5, the second amendment of that
day). Built in TASK-077: a cut reply is never a final answer, its tool
calls are not run, the loop asks once to continue, and a second cut in a
row is a model error that names `max_tokens`.

### CR-005 — Phase 5 spec deltas — **ruled 2026-09-18 by the controller under the user's delegation; closed**

Designing [`.docs/plans/phase-5-polish.md`](plans/phase-5-polish.md)
(TASK-040, with the architect agent) surfaced fifteen points where SPEC.md
is silent, has no text for what the app already has, or where the design
deviates. The user's standing delegation ("take decisions yourself and flag
them for me") covers them — every ruling below is the controller's, flagged
for review, and each is reversible by editing the plan before the task
that depends on it runs. `Wocai/SPEC.md` is amended in the plan's last
task, after the behavior exists.

Approved, with a SPEC amendment:

- **1** — §9: serving the built frontend from the image is a read of the
  image's own files, not of project or config state; `api/static.py` is
  outside the "only the project store touches disk" rule by design, and
  the rule says so. Cost if wrong: one module moves.
- **2** — §10: the production compose file sets
  `WOCAI_WATCH_FORCE_POLLING=1` (the image defaults to native events); both
  variables documented; the backend logs its mode. The wrong default must
  fail visibly: polling's cost is CPU one can see, a missed edit is a
  history that lies. Cost if wrong: one line to delete on a Linux host.
- **3** — §14 step 3: the setup ends by creating the first project (the
  app has a picker the spec does not mention) and can be skipped for the
  session. Cost if wrong: one screen's last step.
- **4** — §4/§10: the host projects path is given in the host's own form;
  the UI builds `vscode://file/…`; the buttons are disabled with a hint
  until it is set. Cost if wrong: one pure function.
- **5** — §3/§11: `run.json` records per-call spend, the budget and script
  limits the latest stage ran under, and how each stage ended; the hard
  stop names the rail and both numbers. Cost if wrong: the record shape.
- **6** — §5: resume writes the `(INTERRUPTED)` section and a `run.log`
  line; a running stage of an interrupted run reads `interrupted`
  (derived); a run never resumed gets no section. Cost if wrong: report
  wording.
- **7** — §11: script limits are read at every stage's start; no restart
  (BUG-006). Cost if wrong: none — the record says what applied.
- **8** — §2: Output pinning in `canvas.json`; a materialization never
  moves a pinned node (the newer file goes to the tray); deleting the
  pinned run unpins. Cost if wrong: `_materialize_outputs`'s case 2.
- **10** — §13: the browser test runs against a separate backend on a
  temporary root with a scripted OpenAI-compatible endpoint, by `npm run
  e2e`, never by the unit suites. Cost if wrong: the test's harness.
- **11** — §7: a command that fails after writing records a partial entry
  marked failed; undoing it is the rollback (BUG-014). Cost if wrong: one
  branch in `apply`.
- **12** — §7: a disk-edit entry notes the runs live at the time; the
  executor-side write confinement for scripts stays §16 (BUG-020). Cost if
  wrong: a field and a label.
- **13** — §2: an Input may point at any depth under `files/` (BUG-017).
  Cost if wrong: one condition.
- **14** — §6: "It remembers" — two Markdown memory files, `remember` and
  `forget`, no secrets (a write holding a configured key is refused),
  app-wide memory not undoable. This is TASK-048, the user's own ask;
  the design is the modest one (explicit tools, dated bullets, no
  summarization). Cost if wrong: a task the user asked for, built the
  wrong shape — the loudest ruling to review.
- **15** — §3: `assistant/memory.md` is the one human-writable file in
  the store-owned `assistant/` folder; the watcher records edits to it.
  Cost if wrong: the exemption in `assert_writable`.

Accepted as a plan decision, no SPEC change: **9** a node a run creates is
placed clear of the agent's workflow node (BUG-011) — behavior, no text.

Amended with the phase, outside the numbered deltas: §10 and §11 describe the
Host and Origin checks the audit's I-1 fix added (`WOCAI_ALLOWED_HOSTS`).

Design choices worth the user's eye (not deltas): `Budget` moves to
`store/runstate.py` (the record shape) and `runtime/loop.py` imports it;
`ScriptExecutor()` takes no numbers and `run(..., limits=)` is required
(BUG-006 cannot come back silently); the `/ws` loop ends on a hub sentinel
at lifespan exit (BUG-007); what lets `docker stop` and the dev reload
finish is uvicorn's `--timeout-graceful-shutdown 3`, because uvicorn drains
connections before the lifespan runs and closes a parked socket with 1012 —
the sentinel covers the cooperative case the test drives; a hand-edited
`canvas.json` that parses is recorded with node-level canvas ops and
reverted through them (BUG-022); `history/` is validated at load and a bad
line is dropped, never repaired (BUG-019); polling is the production
compose default (delta 2).

### CR-004 — Phase 4 spec deltas — **ruled 2026-09-16 by the controller under the user's delegation; closed**

Designing [`.docs/plans/phase-4-history.md`](plans/phase-4-history.md)
(TASK-033, with the architect agent) surfaced fifteen points where SPEC.md
§7 is silent or under-specified. The user delegated the rulings ("take
decisions yourself and flag them for me") — every ruling below is therefore
the controller's, flagged for review, and each is reversible by editing the
plan before the task that depends on it runs. `Wocai/SPEC.md` is amended in
the plan's last task, after the behavior exists.

Approved, with a SPEC amendment:

- **1** — the runtime's trail files (`run.json`, `run.log`, `run-report.md`
  appends) and the Assistant's transcript files are NOT history entries:
  they are records already, and a log of the log helps no one. §7 says
  "every mutation is recorded"; it will say "every mutation of project
  content".
- **2** — `CreateProject`, `RenameProject`, `DeleteProject` are not logged
  and not undoable: the per-project log does not exist yet, moves with the
  folder, or dies with it.
- **4** — an undo whose target was changed since by a non-undoable write (a
  run, a disk edit) is refused with `409 history_conflict` naming the path
  and the later author; `force` skips those ops and records them.
- **5** — "undoable as a block" (§6) means: undo the turn AND everything
  undoable after it, as one linear step; the UI states the count. History
  stays linear; no out-of-order revert.
- **7** — direct disk edits under `agents/*/runs/` are not history entries
  (records); they still refresh nodes and the tray. A `workspace/` change
  while that agent has a live run is attributed to the run, not undoable.
- **8** — the blob store also holds the watcher's last-known copy of each
  file on the recording surface (≤ 1 MiB per file), which is what gives a
  disk edit its before-content.
- **11** — the watcher uses native events by default; polling is opt-in
  (`WOCAI_WATCH_FORCE_POLLING`) for a Windows bind mount that delivers none.

Accepted as plan decisions, no SPEC change: **3** an undo is itself an
appended entry (`undo_of`), redo is the undo of an undo entry, the cursor is
derived from the log (no cursor file); **6** undoing an agent's creation is
refused while its `runs/` holds runs (delete them first — runs are deleted
explicitly, §7.1); **9** a hand-edited `canvas.json` that parses is a
`disk_edit` entry with node/edge deltas, a corrupt one is `file.changed`
only; **10** edits made while the backend was down are found by a startup
scan against the mirror and authored `disk_edit/startup`; the first-ever
scan is not reversible; **12** a turn is recorded as `running` at its start
(last line per turn wins; `interrupted` derived at read time), so an
interrupted turn has an item and an undo button; **13** `PlaceFile` gives a
node to an existing file by location — `files/` → Input, a run folder →
Output, a script home → Script, anything else refused; **14** caps in
`Defaults`: 2000 entries, 256 MiB of blobs, 8 MiB per captured file, 1 MiB
per mirrored file; **15** no Assistant undo tool — undo stays the human's.

Design choices worth the user's eye (not deltas): every handler in
`commands.py` writes through a recording `Tx` facade so before-content is
captured by construction, not by remembering (the largest blast radius of
the phase; the existing command tests are the net); canvas changes are
captured by diffing the in-memory canvas inside `apply`.

The seven amendments (1, 2, 4, 5, 7, 8, 11 — the "six" the plan counted
plus delta 11, which its table also marked for the spec) landed in
`Wocai/SPEC.md` on 2026-09-17 (TASK-039).

### CR-003 — Phase 3 spec deltas — **ruled 2026-09-16; closed**

Designing [`.docs/plans/phase-3-assistant.md`](plans/phase-3-assistant.md)
(TASK-026, with the architect agent) surfaced twelve points where SPEC.md §6
is silent or says something the plan cannot implement literally. The plan's
"Spec deltas" table states each one. **The user ruled on 2026-09-16: yes to
all, with delta 8 deferred as recommended.** `Wocai/SPEC.md` is amended in
the plan's last task, after the behavior exists — the Phase 2 discipline.

Four change what the spec says and are **approved**:

- **1** — an app-managed, store-owned `assistant/` folder per project holds
  the Assistant's transcript (`transcript.md` for humans, `transcript.jsonl`
  for the app, `assistant.log` as the loop trail). §3 names two app-managed
  files; this adds a folder. The user added: this is recall of one project's
  conversation, not memory — a persistent memory for the Assistant is wanted
  later, logged as TASK-048.
- **2** — the Assistant may write any project file **except** the three
  runtime-owned files inside a run folder, `agent.json` (the model label must
  pass the registry check, so `update_node` is the door), and the store-owned
  `canvas.json`, `history/` and `assistant/`. §6 says "any project file".
- **3** — "streaming" in §9 and §15 means event-level streaming over `/ws`
  (one event per reply, tool call and result); no token streaming in v1, and
  the adapter's `stream()` seam stays open.
- **5** — the §6 tool table gains `resume_run` and `wait_for_run`.

One was **deferred**: **8** — `add_node(type="input")` is refused in Phase 3;
placing an existing file as a node is the unplaced-tray work in TASK-036.

The other seven (a text reply ends a turn; one live turn per project; the
app defaults are the per-turn rails; `Author(kind="assistant", id=<turn-id>)`
as the transaction seam; no code limit on deletes before undo exists, stated
as an accepted risk; the inspector refreshes an open file the Assistant
rewrites; prior turns reach the model as text only, last 20) fill silences
and were accepted as plan decisions with no spec change.

The four amendments landed in `Wocai/SPEC.md` on 2026-09-16 (TASK-032).

### CR-002 — Phase 2 spec deltas — **ruled and amended 2026-09-03; closed**

Writing [`.docs/plans/phase-2-runtime.md`](plans/phase-2-runtime.md) surfaced
fourteen points where SPEC.md is silent, ambiguous, or says something the plan
cannot implement literally. The plan's "Spec deltas" table states each one, what
the plan does, and why. **The user ruled on all fourteen on 2026-09-03.** The
plan now matches those rulings.

Six change what the spec says and were **approved and applied**.
`Wocai/SPEC.md` was amended on 2026-09-03 — after the behavior existed, not
ahead of it — and its preamble names exactly these six.

- **A** — `runs/<id>/run.json` is a second app-managed file; §3 calls
  `canvas.json` "the only app file".
- **B** — *(ruled: departs from the spec)* only files the agent declares
  through `finish_stage` become Output nodes. §5.5 says undeclared-but-produced
  files get nodes too; that would put a chatty agent's `v1.py` and `tmp.csv` on
  the canvas every run. Everything a run produced is still on disk, named in the
  run report, and listed in the unplaced-files tray — the plan's Task 3, Step 8
  widens that tray to cover the latest run, which is what makes this safe.
- **C** — the agent may write anywhere in its run folder (§5) except
  `run.json`, `run-report.md` and `run.log`, which the runtime owns.
- **F** — report headings gain `(FAILED)` / `(CANCELLED)` suffixes and a
  machine-readable footer, beyond §5.4's `## Stage <nn> — <date>`.
- **H** — `interrupted` is a fourth way a run ends (backend restarted
  mid-run); §5 names three.
- **L** — *(ruled: approved)* a model entry may name a key **file** in
  `/data/config` instead of carrying an inline key; §8 lists only "API key".
  The key at `config/zai.key` is then never copied into a second place.

Eight fill silences rather than contradicting the spec, and were accepted as
planned (D, E, G, I, J, K, M, N): Output ownership, resume semantics, run
deletion not being undoable, the token-budget definition and unmetered
providers, parallel tool calls, structural edits during a live run, the path
convention, and placeholder matching. No amendment needed.


---

### CR-009 — Phase 8 spec deltas — *closed 2026-09-28; C and D items flagged for the user's review where the SPEC says so*

Proposed 2026-09-25 by the Phase 8 designs; the user approved the designs
in the brainstorm. The SPEC text lands with each item's implementation:
A1–A6 (8A: named volume, container link, no host path, §16 remote host),
B1–B8 (8B, revised 2026-09-26: script worker, egress proxy, three
containers, keys absent from the worker, VS Code attaches to the worker,
`ended_by = "infrastructure"`, redacted tool results, known limits), C1–C8 (8C: `environment/`, Environment panel, run-start
check, script run kind, the "every runnable object" principle, two
Assistant tools, curated list leaves the image, local-wheel tests), D1–D5
(8D: context order, masking, `context_window`, `cached_tokens`, masking
settings, compaction in §16). Each item is listed in its design file. The
8D rulings changed D1–D5 where they differ: D1's order is the design's
(the working agreement first, R1 and the build ruling of D6), D2's stub is
one of three (D9) and the message list is not stored on disk (D14), D3's
canvas snapshot is in the current user message, not in the system message
(D7), D5's budget stays prompt + completion (D16).

The 8C rulings of 2026-09-27 (R1–R11, in
[`.docs/plans/phase-8c-project-environment.md`](plans/phase-8c-project-environment.md))
add C9–C19, one per ruling. Where the build's reviews changed a point, the
item says so:

- **C9** (R1, §3): `run.json` has a required `kind`, `agent` or `script`;
  a `run.json` with no `kind` is not read (no legacy path).
- **C10** (R2, §4, §14): a new project starts its first Sync in the
  background, authored by the creator.
- **C11** (R3, §3, §10): the venv is `/data/envs/venvs/<key>/`, the key is
  the project's path under the projects root with `%` and `/` escaped (one
  flat folder; in production the project's name); the uv cache is
  `/data/envs/cache/`; `wocai-envs` is on the worker only. Build ruling:
  uv copies packages into each venv (`UV_LINK_MODE=copy`), not hard links,
  so an edit in one venv cannot change the cache or another project.
- **C12** (R4, §5): `failed` = the pins are stale or the venv is not
  built, and the newest log records a failure; a failed Update that left a
  working venv reads `ready`.
- **C13** (R5, §5): a script run ends `finished` on exit 0, `failed` on a
  different exit, a timeout or a kill, `failed` with `infrastructure` on a
  worker failure, `cancelled` on a cancel; it cannot be resumed. Build
  rulings: `made` is capped at 200 names (`made_truncated`); a script path
  or argument that holds a configured key is refused (script runs and an
  agent's `run_script`). Final review: a script's arguments are capped
  (256, each 4,096 characters, 65,536 in total; `arguments_too_large`, and
  422 at the script-run route).
- **C14** (R6, §12): the unplaced-files tray lists the latest run of each
  kind per agent.
- **C15** (R7, §5): a run start that finds `not_built` installs from the
  pins; other run starts join that install. A user Sync refuses runs, and
  runs refuse a user Sync. Build rulings: Sync keeps the old pins as
  preferences, only Update moves every pin, and Update builds a new venv;
  the requirements files are capped at 256 KiB and must be regular files
  (`requirements_too_large`, `requirements_not_a_file`,
  `requirements_unreadable`). Final review: a run start that finds
  `not_built` while a run of the project is live refuses and names that
  run (no install under a live run); an install writes only its log, never
  `requirements.txt`.
- **C16** (R8, §4): the Run action is on Script nodes and on `.py` file
  windows under `agents/<agent>/`. Build rulings: Run is disabled while the
  window has unsaved changes; the inspector's run list shows script runs
  with a `script` badge (Delete, no Resume).
- **C17** (R9, §5, §7): a project rename or delete forgets the venv (best
  effort); both refuse while a sync runs. Build ruling, narrowed in the
  final review: during a sync, undo, redo and "Undo this turn" refuse
  (`environment_busy`) only when they change a file under `environment/`
  or hold an entry of the Assistant turn that started the sync, so one
  Assistant turn stays one undo step; a sync log is a record.
- **C18** (R10, §11): the known limits — a sync can build a pure-Python
  sdist; the options of `requirements.in` are honoured; the venv is
  writable by uid 1000 (policy, not enforcement; a planted file stays
  until an Update); `wocai-envs` is not backed up and its cache grows.
  From the build: with an agent run and a script run of one agent live,
  workspace-write attribution can name the other run; a Sync pressed while
  a rename, a delete or an undo starts is not always refused (worst case,
  an orphan venv); every `environment.changed` / `environment.line` event
  is authored `agent_run/environment-install`, also for a user's Sync.
- **C19** (R11, §9, §10): one image for the app and the worker; uv is in
  both; the curated packages leave both.

The 8D rulings of 2026-09-27 (R1–R16, in
[`.docs/plans/phase-8d-token-economy.md`](plans/phase-8d-token-economy.md))
add D6–D21, one per ruling. Where the build changed a point, the item says
so:

- **D6** (R1, §5): the stage system message is fixed text — the working
  agreement first (shared by every agent as one cache prefix), then the
  identity line and the soul, then the stage position and the rules; no run
  folder, run id, date or time. The first user message holds `Run stage
  X.`, `Your run folder for this run is …`, the manifest (both path forms),
  the deliverables and the resume facts last. Build ruling: the working
  agreement goes first, as the design says, not after the soul.
- **D7** (R2, §6): the Assistant's system message holds the identity, the
  object model, the house style, the working agreement, the models list,
  the app memory and the project memory — no id, no time; the canvas
  snapshot opens the current user message (`Canvas now:`); the earlier-turn
  window keeps every turn up to 30, then drops the oldest at once down to
  20.
- **D8** (R3, §5): the tool order stays fixed, not sorted (corrects the
  design); a test pins that the serialized tool list is byte-identical on
  every call.
- **D9** (R4, §5, §6): each toolset gives a map tool → stub kind. Agent:
  `read_file`, `list_files` → `refetch`; `run_script` → `rerun_agent`.
  Assistant: `get_canvas`, `read_file`, `list_files`, `get_run_status`,
  `wait_for_run` → `refetch`; `run_script`, `sync_environment` →
  `saved_output`. A tool not in the map is never cleared. The three stub
  texts are in SPEC §5.
- **D10** (R5, §5): the size estimate — the last reported `prompt_tokens`
  plus characters ÷ 4 of the messages added since; without a report,
  characters ÷ 4 of the whole view plus the JSON of the tool specs; always
  the view that was sent.
- **D11** (R6, §5, §8): the trigger is `trigger_ratio × context_window`,
  else a flat 100,000 tokens. Build ruling: a model entry that no longer
  exists gives the flat trigger, never a failed stage.
- **D12** (R7, §5, §6): the head (every seeded message) is never cleared —
  for an agent the system and first user messages, for the Assistant the
  system message, the earlier turns and the current user message.
- **D13** (R8, §5, §11): masking works after redaction; the stub's `<N>` is
  the length of the redacted text.
- **D14** (R9, §5): the masking state starts empty at each stage attempt
  and each Assistant turn; the resume facts are in the head. The clearings
  of an attempt go into `run.json` (with the attempt number) and into that
  attempt's report section, also the `(INTERRUPTED)` section written at
  resume. The message list lives in memory for one attempt only, not on
  disk (corrects the design); tool-call arguments (for example
  `write_file`'s `text`) are never cleared — a known limit for compaction.
  Build rulings: one report line per clearing, "cleared 1 tool result" in
  the singular; a result not longer than its stub is never cleared.
- **D15** (R10, §6): the Assistant uses the same engine and settings, read
  at the start of each turn, with its own state per turn; the trigger uses
  the Assistant model's `context_window`; a clearing writes a line to
  `assistant.log`, not a step in the panel.
- **D16** (R11, §11): the stage token budget stays prompt + completion,
  cached tokens included; the hit rate is shown beside it.
- **D17** (R12, §8, §11): `defaults.masking` — `enabled` true,
  `trigger_ratio` 0.6 (above 0, at most 0.95), `keep_recent` 5 (at least
  1), `min_clear_tokens` 20000 (at least 0); an `app.json` with no
  `masking` gets the defaults. `ModelEntry.context_window` (at least
  1024); an explicit `null` in a PATCH clears it.
- **D18** (R13, §5): `cache_reported` on the response, the stage, the run
  and the turn record; the hit rate and "N cached" are shown only when the
  usage is known and the cache was reported, never 0%. Build: when some
  calls of a stage reported the cache and others did not, the percent is a
  lower bound.
- **D19** (R14): no Coding Plan cost figures in the code or the SPEC; the
  exit check records the real `cached_tokens` and hit rate only.
- **D20** (R15, §16): "Context compaction (TASK-071): an LLM summary step
  in the request-view function, when masking is not enough."
- **D21** (R16, §13): the prefix test compares message by message (the
  canonical JSON of each earlier message, and the `tools` bytes); at a
  clearing, the first changed message is after the head; the mock server
  keeps the raw body.

The final review of 2026-09-27 added two deltas. **Flagged for the user's
review:**

- **D22** (§5): a tool result is eligible for masking only after the model
  has received it at least once (its index is before the length of the
  previous request). Without this, one assistant message with more than
  `keep_recent` parallel calls could lose an unread result, for example a
  `run_script` output. Cost: masking clears one call later.
- **D23** (§5): the `saved_output` stub names the saved files:
  `[Old tool result cleared: <N> chars. The full output is in <path>[,
  <path>…]; read it with read_file.]`, with the paths from the result's
  `stdout_path`, `stderr_path` and `log_path` fields, in that order. A
  result with none of these paths is not cleared. The old text pointed to
  "the file named in the call's result", which the stub itself removed.

**A1–A6 applied to `Wocai/SPEC.md` on 2026-09-26 (8A); B1–B8 applied on
2026-09-26 (8B); C1–C19 applied on 2026-09-27 (8C); D1–D23 applied on
2026-09-27 (8D).** Closed on 2026-09-28, when the 8D exit check passed.

### CR-008 — Phase 7 spec deltas — *closed 2026-09-25, flagged for the user's review*

Applied to `Wocai/SPEC.md` on 2026-09-25 by the controller, under the
user's direction to finish Phase 7 without a stop for review: §5 what a
resumed stage is told and the "finish as soon as Done when is met" rule;
§5 `read_file`'s 20 000-character window, `offset`/`limit` paging and the
50 MB refusal (§6: the Assistant's read shares them, plus `tail`); §5 the
per-attempt report line and the attempt figures in `run.json`; §5 what a
backend stop writes, and no run starting while it stops; §7 a
formatting-only `canvas.json` edit skipped on undo; §8 a `base_url` with no
query, fragment or user-info; §10 pinned backend dependencies; §12 the
undrawable-edge banner and an agent's broken `agent.json`. Each follows a
BUG fixed in Phase 7 (entries above).

### CR-007 — Loop rails optional and off by default — *closed 2026-09-24*

Requested by the user on 2026-09-24: the per-stage token budget and the
max-iteration limit stopped test runs on a cheap model (GLM 5.3) at
artificial points; the provider's own usage limit is the stop the user
wants. Ruling: both loop rails stay available, but they are optional and
**off by default** ("no limit"). `Defaults.stage_token_budget` and
`Defaults.max_iterations` are `int | None = None`; `Budget` in `run.json`
records `None` on a rail the stage did not run under; `run_loop` skips a
rail that is `None`. An agent's `budgets` still override the app default
(null = app default, itself no limit unless set). Applied to
`Wocai/SPEC.md` §2, §5 and §11 the same day. The Settings screen and the
agent settings accept a blank field as "no limit"; the stage timeline
shows a denominator only for a rail that was set. The script rails and
the history caps are unchanged.

### CR-006 — Phase 6 spec deltas — *closed 2026-09-24*

Raised 2026-09-23 by the Phase 6 plan
([`.docs/plans/phase-6-ui-overhaul.md`](plans/phase-6-ui-overhaul.md)).
**Approved in full by the user on 2026-09-23:** R1–R10 (every
recommendation; R8 — delete `projects/phase2` and `projects/smoke`), the
review items A1–A9 and B1–B4, and S1–S17 below. Applied to `Wocai/SPEC.md`
by TASK-049 on 2026-09-23; stays open as the record of Phase 6's rulings
until TASK-060 moves it.

**Rulings on the brief (R):**

- **R1** — No `set_agent_config` tool: `update_node`'s agent settings gain
  `outputs`; the merge happens in the handler under the project lock.
- **R2** — No `MutationResponse.changed_paths` (`file.changed` carries them).
- **R3** — No `run.stage.finished` event: stage rows read
  `StageState.outputs` from `run.changed`.
- **R4** — Real routes: `PATCH …/agents/{a}/settings` gains `outputs`;
  `POST …/assistant/turns` gains `attachments`.
- **R5** — `react-rnd` for file windows.
- **R6** — A failed run's files show on an Output only when pinned.
- **R7** — Revised while applying TASK-049: SPEC keeps "six object types"
  (the Workflow is still an object type) and states that five are canvas
  nodes; `.claude/rules/rules.md` stays correct and is not changed. The
  Assistant's prompt speaks of the five node types.
- **R8** — Delete the v1 projects `projects/phase2`, `projects/smoke`.
- **R9** — TASK-050 follows the real causes (plan D10).
- **R10** — The raw route serves raster images only, `nosniff`, `CSP: sandbox`.

**Review items (A = design concerns, B = app-wide):**

- **A1** — Output nodes are derived from the template, not stored in
  `canvas.json`; stable id `out:<agent node id>:<name>`; the pin lives in the
  template entry. No reconcile code.
- **A2** — Vertical slices: every checkpoint green on both sides.
- **A3** — Frontend API types generated from OpenAPI, with a staleness test.
- **A4** — In-memory run index in the store (a cache of files).
- **A5** — `WriteFile` `base_sha`: a stale save is refused with a conflict;
  Reload / Overwrite / Show diff.
- **A6** — File windows over the whole shell (portal).
- **A7** — Hover-revealed actions also on focus and on the selected node.
- **A8** — Assistant turn paging (`before`, `limit`).
- **A9** — An attached image is named, not seen; the composer says so.
- **B1** — `commands.py` becomes a package (pure move).
- **B2** — Frontend logic ships with tests.
- **B3** — One `ApiError` and a toast store.
- **B4** — BUG-028 fixed in TASK-055.
- Deferred (review C), logged for Phase 7: vision attachments (TASK-062),
  light theme (TASK-063), shortcuts and command palette (TASK-064); the
  other open Low bugs go to TASK-061.

**SPEC.md changes (S):**

1. Header: an "Amended 2026-09-23 … CR-006" paragraph.
2. §2 opening: six object types, five of them canvas nodes (R7 as revised).
3. §2 object table: Workflow → rendered inside the agent node, never a node
   of its own; Output → an entry in the agent's output template, shown docked
   to the agent, resolving to a file in `runs/<run-id>/`.
4. §2 edge table: remove `Agent → Output`; an Output is docked to its agent
   (ownership, not wiring).
5. §2 Outputs paragraph: the template in `agent.json` is the only source of
   Outputs (A1); `canvas.json` stores no Output node; the pin is a template
   field; a failed run's file shows only when pinned; stage outputs are shown
   on the stage row and are not nodes; a chain edge from a removed entry is
   shown broken.
6. §3 tree and `canvas.json` text: `agent.json` holds model, budgets and the
   output template; `canvas.json` holds no workflow or output nodes.
7. §4 layout: dockable panels (dockview), floating file windows over the
   shell, inspector as summary; editing happens in a file window; a save over
   a newer version is refused and offers reload, overwrite or diff (A5).
8. §4 interactions: agent nodes render their stages and their outputs.
9. §4 live rendering: docked outputs resolve when a run finishes; stage
   outputs appear on the stage row.
10. §4 VS Code: buttons always enabled; an unset host path is asked for
    inline.
11. §5 step 5: template outputs resolve through the pin policy; other
    declared files are stage outputs on the stage row; undeclared files go
    to the tray; the stage context names the agent's deliverables; runs do
    not change the canvas.
12. §6: `add_node` drops `output`; `update_node` settings gain `outputs`;
    `connect` drops `data_out`; attachments (paths; uploads become Inputs;
    images named, not seen); the chat pages older turns (A8).
13. §7: a template edit (including a pin) is a file edit of `agent.json`,
    undoable like any other; runs no longer change the canvas.
14. §9: frontend row names CodeMirror 6, dockview, react-rnd,
    react-markdown, remark-gfm; API types generated from OpenAPI.
15. §12: tray sources (files/ without a node; undeclared run files); broken
    chain edges; save conflicts.
16. §13: the Playwright path declares the output in the template.
17. §15: add "6. UI overhaul" and "7. Stabilization".

## DOCS — Documentation

### DOCS-001 — Fill the architecture `{{TODO}}` markers as Phase 1 lands — *done 2026-09-02*

`.docs/architecture.md` → "Repository (planned)" replaced with "Repository
(as of Phase 1)", the real tree; `.claude/CLAUDE.md` → "How to Run" replaced
with the real dev commands (`docker compose -f docker-compose.dev.yml up -d`
+ `npm run dev`), stating plainly that the production image doesn't exist
yet (Phase 5, TASK-041) rather than describing `docker compose up` as if it
worked. Delivered alongside TASK-007's exit test
([`.docs/plans/phase-1-exit-test.md`](plans/phase-1-exit-test.md)).

### DOCS-003 — Record the phase-plan convention — *done 2026-09-02*

`.docs/plans/` now exists, created by TASK-001 with `phase-1-skeleton.md`. Added
to the repo layout in `.docs/architecture.md` and to the Context Files list in
`.claude/CLAUDE.md`.

### DOCS-002 — Extract the reusable conventions from `archive/` — *done 2026-09-16*

Delivered as `.docs/conventions.md`: twelve rules distilled from
`archive/extractor/pipeline.md` and the stage rules — numbered stages with
gaps, one `rules.md` per stage with an Amendments section that overrides the
body, outputs that carry the stage number, "stop and name what must run
first", no stage edits another's rules, judgment and deterministic stages
under one model, run-report discipline, judgment calls as questions, soul
versus rules, the trail stays on disk. Task 6 of the Phase 3 plan encodes
the same twelve in `wocai/assistant/prompt.py::HOUSE_STYLE`.
