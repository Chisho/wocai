# Architecture

**Wocai (Work Canvas AI)** — a portable, file-first visual agent workbench.
Authoritative design source: [Wocai/SPEC.md](../Wocai/SPEC.md). This document
records the architecture as it stands and is updated as code lands; where the
implementation does not exist yet, that is stated explicitly rather than
invented.

**Status (2026-10-25):** Phase 1 (Skeleton) complete and exit-tested — see
[`.docs/plans/phase-1-exit-test.md`](plans/phase-1-exit-test.md). Phase 2
(Runtime) complete and exit-tested, automated half on 2026-09-03 and live half
against z.ai / `glm-5.3-flash` on 2026-09-14 — see
[`.docs/plans/phase-2-exit-test.md`](plans/phase-2-exit-test.md). Phase 3
(Assistant) complete and exit-tested 2026-09-16 — see
[`.docs/plans/phase-3-assistant.md`](plans/phase-3-assistant.md) and
`backend/tests/test_phase3_integration.py`. Phase 4 (History) complete and
exit-tested 2026-09-17 — see
[`.docs/plans/phase-4-exit-test.md`](plans/phase-4-exit-test.md) and
`backend/tests/test_phase4_integration.py`. Phase 5 (Polish & hardening)
complete and exit-tested 2026-09-18 — see
[`.docs/plans/phase-5-exit-test.md`](plans/phase-5-exit-test.md): the
production image and compose file, the built frontend served by the one
process, the Host and Origin guards, live per-call spend with the rails
and `ended_by` recorded in `run.json`, the stage timeline with hard-stop
messages, run-folder links, the first-run setup flow,
"Open in VS Code" links, the Assistant's memory, the Playwright happy
path, the SPEC §11 audit and its fixes, and every Phase 2–4 defect the
phase could close. v1 was complete per SPEC §15 at that point.

Phase 6 (UI Overhaul) complete and exit-tested 2026-09-24 — see
[`.docs/plans/phase-6-ui-overhaul.md`](plans/phase-6-ui-overhaul.md) (CR-006)
and [`.docs/plans/phase-6-exit-test.md`](plans/phase-6-exit-test.md): the
agent is now the owner of its workflow and its deliverables. One compound
agent node carries its stage rows and its docked Outputs; there is no
`workflow` node and no `Agent → Output` edge; Outputs are entries of an
output template in `agent.json` (name and description), derived onto the
canvas at read time rather than stored in `canvas.json` (`canvas.json` is
version 2: nodes `input | agent | stage | script`, edges `data_in | chain |
attach`; a file of any other version is refused); runs never write the canvas
(`WriteRunState` refreshes the canvas only on a terminal status); an
in-memory run index serves output resolution and reads; the stage context
tells the agent its declared deliverables. The frontend shell is now a
dockview panel layout (palette, canvas, inspector, Assistant,
a bottom group — resizable, movable, closable, reopened from a View menu;
since Phase 9 the layout is kept on the server for each user and project)
with floating file
windows (`react-rnd`) over the whole shell, a stale-save guard (`base_sha` →
`409 write_conflict`, with Reload/Overwrite/Show-diff) and a `GET /raw` route
for raster images. `store/commands.py` became the `store/commands/` package;
the backend's OpenAPI schema (`backend/openapi.json`) generates the
frontend's `src/api/generated.ts` (`npm run gen:api`), checked for staleness
on both sides; the frontend gained one `ApiError`/`toastStore` error path.
Assistant replies now persist and page (`TurnRecord.messages`, `GET
…/turns?before=&limit=`) and turns carry attachments. The whole UI was
restyled on one dark token system. v1 remains complete per SPEC §15; nothing
in the object model, wiring or run semantics regressed — SPEC.md was amended
the same day (CR-006).

Phase 7 (Stabilization) complete and exit-tested 2026-09-25 — see
[`.docs/plans/phase-7-stabilization.md`](plans/phase-7-stabilization.md)
(spec deltas CR-008) and
[`.docs/plans/phase-7-exit-test.md`](plans/phase-7-exit-test.md): every bug
open at the end of Phase 6 closed (BUG-024 to BUG-027, BUG-030, BUG-031;
BUG-005 accepted — the honest fix is the SPEC §16 sandbox), BUG-032 and
BUG-033 found and fixed in the phase, plus an interface pass on file
windows and readability. The backend installs from a
hashed lockfile; a `base_url` carrying a key is refused; a formatting-only
`canvas.json` edit no longer blocks its undo; a run in flight at shutdown is
stopped with a `run.log` line and reads back `interrupted`; the run index
sees a hand edit of `run.json`; an agent whose `agent.json` is broken says
so (`NodeView.template_error`); a resumed stage is told how the last attempt
ended and what is already in its run folder, and `read_file` returns a
bounded, pageable window. Backend suite: **949 passed, 1 skipped**
(`docker compose -f docker-compose.dev.yml run --rm backend pytest -q`; the
skip is an 8.3-alias path test the container filesystem cannot produce).
Frontend: **482 tests across 44 files** (`npm test`), `npm run lint` clean
(no warning); the browser test (`npm run e2e`) is two Playwright scenarios
— the compound-agent-node happy path ending in a docked output opened in a
file window, and the Assistant's replies surviving a reload — against a
second backend on a temporary root.

Phase 8 (containers, environment, token economy) is complete. 8A (the
projects in the `wocai-projects` volume, "Open in VS Code" into the
container) and 8B (scripts in the `wocai-worker` container, which has no
keys, behind the `wocai-egress` proxy) are built and exit-tested
([`.docs/plans/phase-8a-exit-test.md`](plans/phase-8a-exit-test.md),
[`.docs/plans/phase-8b-exit-test.md`](plans/phase-8b-exit-test.md)). **8C
(the project environment, script runs, the Assistant's script tools) is
built and exit-tested (2026-09-27,
[`.docs/plans/phase-8c-exit-test.md`](plans/phase-8c-exit-test.md))** — plan
[`.docs/plans/phase-8c-project-environment.md`](plans/phase-8c-project-environment.md)
with the rulings R1–R11, spec deltas CR-009 C1–C19 (applied to SPEC.md on
2026-09-27). Each project has one uv venv in the worker, made from
`environment/requirements.in`; a `script` run kind runs one `.py` with no
model; the Assistant has 18 tools. **8D (token economy) is built** to
[`.docs/plans/phase-8d-token-economy.md`](plans/phase-8d-token-economy.md)
(9 tasks, rulings R1–R16, spec deltas CR-009 D1–D23, applied to SPEC.md on
2026-09-27) and exit-tested on 2026-09-28
([`.docs/plans/phase-8d-exit-test.md`](plans/phase-8d-exit-test.md)). Fixed text goes first in each
request so the provider's prompt cache can hit, `cached_tokens` and the hit
rate are recorded and shown, and `runtime/masking.py` clears old read-only
tool results from the request (a view; the stored list is not changed).

**Open, and said plainly:** no open bug (see
[`.docs/todo.md`](todo.md)). Scripts are not sandboxed (SPEC
§11, §16), and BUG-005 (a hard link inside a workspace) is accepted on the
same ground. The post-v1 backlog in [`.docs/todo.md`](todo.md) holds
TASK-062 (vision attachments) and TASK-064 (keyboard shortcuts and a
command palette). Three checks stay manual
for the user: the "Open in VS Code" link into the container (Phase 8A),
a live smoke test against a real model, and the look
of a running agent under a live run.

**Phase 9 (interface redesign) is built (2026-10-01).** Plan
[`.docs/plans/phase-9-interface-redesign.md`](plans/phase-9-interface-redesign.md)
(14 tasks, rulings R1–R25, merge decisions D1–D11), exit record
[`.docs/plans/phase-9-exit-test.md`](plans/phase-9-exit-test.md), spec
deltas CR-011 (closed 2026-10-26 when the user accepted them), visual reference
[`.docs/design-system/`](design-system/README.md). The look is generated
from `.docs/design-system/tokens.json` into `frontend/src/design/tokens.css`
(`npm run gen:tokens`); `<html>` carries `data-theme`, `data-accent` and
`data-text-size` (light, dark or automatic; six accents; four text sizes).
The user's own settings (appearance, the Assistant's model, pins, the panel
layouts, the app-wide Assistant memory) are in `config/users/<author id>/`,
read through `/me/*` (`store/user_config.py`, `api/me.py`); the author id is
`local`, the one user of v1. The Files panel (folder tree, tiles, import from the
computer and from another project, rename, delete) replaces the
unplaced-files tray; the Console follows a run's `run.log`; the Runs panel
replaces the run monitor; a Markdown file opens rendered; the Assistant has
a message box with a model picker, a context meter and a working spark; the
project picker and the project switcher show a live status line for each
project (`project.status` on the user's WebSocket topic). Eight checks
stay manual for the user (the exit record lists them).

**Pass 7 (context compaction) is built (2026-10-18; TASK-071, CR-018).** Plan
`.docs/plans/pass-7-context-compaction.md`, design
`.docs/plans/pass-7-context-compaction-design.md`. When masking is not
enough, `run_loop` replaces the older part of a stage attempt or of an
Assistant turn, in the request only, with a summary that the same model
writes in a separate request (`runtime/compaction.py`). It is on by default,
at most 3 summary calls for each attempt or turn. A provider refusal of a
request that is too large starts one forced compaction. Each summary call is
recorded in `run.log` or `assistant.log`, in `run.json` or the turn record,
in the report or `transcript.md`, and in the UI. See "Compaction" below.

**Pass 8 (stage runs, Output pins removed, Save a copy, BUG-045) is built
(2026-10-25; TASK-069, CR-019).** Plan `.docs/plans/pass-8-stage-run.md`,
design `.docs/plans/pass-8-stage-run-design.md`. A **stage run** (`kind:
"stage"`) runs one stage of an agent's workflow in a new run folder. The
pure planner (`runtime/stage_run.py`) chooses one source run, the newest
workflow run that holds every earlier stage, and the store copies the
declared results of those stages into the new folder (`CopyRunFiles`, a
record of the run, in a worker thread under the project lock). With no
source, the start is refused and names the stage that must run first. The
Output pin is gone: an Output shows the file of the newest successful run
that made it, and an Output that a later stage made from older results is
**stale** (`store/outputs.py`, derived when the canvas is read, never
stored). Each file window has **Save a copy**: a copy of the file into
`files/` with the browser's local date and time in its name (`SaveCopy`,
one undoable user edit). The export format is version 2. BUG-045: the
Settings controls wait until the user's settings have loaded. See "Stage
runs", "Output resolution" and "Save a copy" below.

**Deferred:** Phase 10 (users: sign-in, a projects folder for each user,
the author of every change) was deferred by the user on 2026-10-18
(CR-017). Its design is kept in SPEC.md §16 ("Users and sign-in"), and its
plan, TASK-075, is in the post-v1 backlog. v1 has one user (`local`) and no
sign-in: each person runs their own set of containers and reaches their
projects through VS Code. Nothing in this document describes the users
design: it describes the code that exists.

---

## Directory Layout

### Repository (as of Pass 8)

`archive/` still holds its own subtree unchanged from before implementation
(`CLAUDE.md`, `extractor/`, `docs/`, `work/`, `tools/` — read-only reference,
never modified).

```
.
├── Wocai/
│   ├── SPEC.md              # the approved design spec — authoritative (amended 2026-09-03, 2026-09-16,
│                            #   2026-09-17, 2026-09-18, 2026-09-23, 2026-09-24, 2026-09-25, 2026-09-26,
│                            #   2026-09-27, 2026-09-28, 2026-10-01 twice, 2026-10-15 twice, 2026-10-16,
│                            #   2026-10-17 twice, 2026-10-18 twice, 2026-10-25)
│   └── USER-GUIDE.md        # the user documentation: prerequisites, the projects, the new interface, the environment, backup
├── archive/                 # Req_Extractor, the pipeline Wocai generalizes — READ-ONLY reference
├── .claude/                 # Claude Code configuration (CLAUDE.md, rules/, agents/, skills/)
├── .docs/                   # architecture, todo, todo_done, conventions, plans/, design-system/
│   ├── plans/                 # one implementation plan per build phase + each phase's exit-test record
│   └── design-system/         # the visual reference of Phases 9–10: brand book, tokens, component guidelines (the source of
│                              #   frontend/src/design/tokens.css)
├── Dockerfile               # four stages: frontend-build (node), base, dev (bind-mounted source, --reload),
│                            #   runtime (non-editable install of wocai + uv, the built UI at /app/static,
│                            #   uid 1000, healthcheck, --timeout-graceful-shutdown 3); dev and runtime both install
│                            #   backend/requirements.lock with --require-hashes, then run pip check, and both
│                            #   create /run/wocai for the worker's socket (Phase 8B) and /data/envs (Phase 8C)
├── docker-compose.yml       # PRODUCTION (project name `wocai`): three containers from two images — `wocai` (the
│                            #   app: API, UI, the tool loop, the keys), `wocai-worker` (runs scripts, no keys,
│                            #   "Open in VS Code" attaches here), `wocai-egress` (squid, the worker's only network
│                            #   exit); app-net / worker-net (internal) / egress-net; the wocai-projects,
│                            #   wocai-socket and wocai-home volumes + ./config mounted; wocai-envs on the worker
│                            #   only (Phase 8C); init, no-new-privileges, cap_drop ALL on every container (Phase 8B)
├── docker-compose.dev.yml   # DEV (project name `wocai-dev`): backend (`wocai-dev`), worker-dev
│                            #   (`wocai-dev-worker`, VS Code attaches here), egress-dev (`wocai-dev-egress`);
│                            #   bind-mounted source, uvicorn --reload, port 8700, WOCAI_WATCH_FORCE_POLLING=1
│                            #   (the Windows bind mount delivers no inotify events); wocai-dev-envs on worker-dev
├── docker/
│   └── egress/
│       └── squid.conf         # the proxy's ACL (Phase 8B): refuses the host, the app and private, loopback,
│                              #   link-local and CGNAT addresses; allows CONNECT:443 and plain HTTP:80 to the rest
├── .dockerignore
├── config/                  # bind-mounted /data/config — models.json, app.json, key files, users/<author id>/
│                            #   (Phase 9: settings.json, layouts/<project>.json, assistant-memory.md); mounted on the app
│                            #   only — the worker has no `/data/config` mount (its own copy of
│                            #   that folder, created by the image, stays empty) (Phase 8B)
├── projects/                # dev only: bind-mounted /data/projects, shared by the backend and worker-dev
│                            #   (production uses the wocai-projects volume)
├── backend/
│   ├── pyproject.toml       # + httpx, watchfiles; the `worker` extra = uv (Phase 8C; no package for scripts)
│   ├── requirements.lock    # pip-compile --generate-hashes: runtime deps, the `worker` extra and setuptools
│                            #   (never `dev`, never wocai itself); its header has the refresh command (BUG-024)
│   ├── openapi.json         # generated by api/schema.py; frontend/src/api/generated.ts is generated from it
│   ├── wocai/
│   │   ├── __init__.py
│   │   ├── settings.py      # env-driven roots, the watcher's polling switch, WOCAI_STATIC_ROOT, WOCAI_ALLOWED_HOSTS,
│   │   │                    #   WOCAI_CONTAINER_NAME, WOCAI_EXPORTS_ROOT (the export area, default /tmp/wocai-exports; Pass 5)
│   │   ├── main.py          # app factory, routers then the static mount, TrustedHost + Origin guards, error envelope,
│   │   │                    #   event fan-out, the watcher's lifespan (at startup: the export sweep and the staging sweep), the hub's close and
│   │   │                    #   RunManager.stop at shutdown
│   │   ├── hub.py           # WebSocket connection registry, per-topic seq, broadcast; a topic is a project id
│   │   │                    #   or `user:<author id>` (user_topic, Phase 9)
│   │   ├── api/
│   │   │   ├── __init__.py    # router, /health
│   │   │   ├── deps.py        # current_author() — the inert auth seam — plus settings/store/config/models/runs/exports
│   │   │   ├── projects.py    # project lifecycle routes; create starts the first Sync, rename and delete refuse
│   │   │   │                  #   during a sync and forget the venv (Phase 8C)
│   │   │   ├── environment.py # GET /environment, POST /environment/sync ({update}), DELETE /environment/logs/{name}
│   │   │   ├── objects.py     # agent / stage / script routes (no output route — the template lives on
│   │   │   │                  #   agent settings, api/config.py)
│   │   │   ├── files.py       # GET /file (returns sha), PUT /file (optional base_sha -> 409 write_conflict),
│   │   │   │                  #   delete; GET /listing (one folder, capped at 5,000), GET /index (every path of a
│   │   │   │                  #   root), GET /file/range (a window of a file; its `end` is the next offset);
│   │   │   │                  #   POST /files (upload, optional `into`), POST /import (from another project),
│   │   │   │                  #   POST /move (rename); GET /raw (sniffed raster images; with `v`, a private
│   │   │   │                  #   Cache-Control) — Phase 9; POST /copy ({path, stamp}, Save a copy, SavedCopy) — Pass 8
│   │   │   ├── graph.py       # node move/repoint/delete, edge create/delete, POST /nodes (PlaceFile)
│   │   │   ├── me.py          # the user's own settings (Phase 9, R1): GET/PATCH /me/settings (appearance,
│   │   │   │                  #   Assistant model), PUT/DELETE /me/pins/{project}, GET/PUT/DELETE /me/layouts/{project},
│   │   │   │                  #   GET/PUT /me/memory — all keyed by current_author().id
│   │   │   ├── config.py      # model registry CRUD (prices, context window), connection test, app defaults, agent
│   │   │   │                  #   settings incl. the output template (PATCH .../agents/{a}/settings, also
│   │   │   │                  #   `append_output`)
│   │   │   ├── runtime.py     # GET /runtime: the container name and the projects root (Phase 8A)
│   │   │   ├── transfer.py    # export and import of a project (Pass 5, CR-016): POST /projects/{id}/export, GET and DELETE
│   │   │   │                  #   /exports/{token} (ExportTickets: single-use tokens, app memory), POST /project-imports
│   │   │   ├── runs.py        # start / list / get / resume / cancel / delete a run; POST …/script-runs; RunView;
│   │   │   │                  #   POST …/stage-runs ({stage}) and GET …/stage-runs/plan?stage= (Pass 8; a refusal
│   │   │   │                  #   of the plan is in the body, 200; only a missing project is a 404)
│   │   │   ├── assistant.py   # list/start/cancel turns; GET/POST /projects/{id}/assistant/turns
│   │   │   ├── history.py     # GET /history, GET /history/turns/{id}; POST /history/undo, /redo, /undo-turn; the guard
│   │   │   │                  #   (also environment_busy for environment/ or the syncing turn, Phase 8C);
│   │   │   │                  #   the store does the guard again under the lock (Revert.guard, Pass 8)
│   │   │   ├── guard.py       # OriginGuard: a cross-origin mutating request or /ws upgrade is refused (audit I-1);
│   │   │   │                  #   RequestSizeGuard (CR-015): a body over the route's limit gets 413 before it is stored;
│   │   │   │                  #   three limits since Pass 5: upload, project import, every other route
│   │   │   ├── static.py      # SpaStaticFiles + mount_frontend: the built UI from the image, mounted after the routers
│   │   │   ├── ws.py          # /ws endpoint: project id and Origin checked before accept; with no `project` it
│   │   │   │                  #   follows the user's own topic (`project.status`); ends on the hub's sentinel
│   │   │   ├── openapi_doc.py # install_openapi(app): app.openapi() + the WS-only payload shapes, without
│   │   │   │                  #   `input`/`ctx` in the 422 schema; built once, the served and the dumped document
│   │   │   └── schema.py      # build_schema(): the dump; `python -m wocai.api.schema > backend/openapi.json`
│   │   │                      #   (TASK-051 A3)
│   │   ├── models/
│   │   │   ├── types.py       # provider contract: Message, ToolSpec, ToolCall, Usage (+ cached_tokens,
│   │   │   │                  #   figures()), ChatResponse (+ cache_reported), ModelError, and the one-method
│   │   │   │                  #   ModelAdapter Protocol
│   │   │   ├── openai_compat.py  # the single v1 adapter, with bounded retry/backoff; reads the cached tokens
│   │   │   │                  #   (prompt_tokens_details.cached_tokens, else prompt_cache_hit_tokens)
│   │   │   └── manager.py     # label -> adapter, one shared httpx client, test-connection
│   │   ├── runtime/
│   │   │   ├── environment.py # EnvironmentManager (Phase 8C): the derived state, Sync/Update, the install a run
│   │   │   │                  #   start begins and others join, forget, the log and the pins through the store,
│   │   │   │                  #   environment.changed / environment.line
│   │   │   ├── worker_client.py  # WorkerClient: run(*, project_root, script, cwd, args, limits) -> ScriptResult;
│   │   │   │                  #   env_state, sync (NDJSON lines, one overall deadline), forget (Phase 8C);
│   │   │   │                  #   now an HTTP call to the worker over a Unix socket (WOCAI_WORKER_SOCKET), its
│   │   │   │                  #   own deadline, a size-capped strict parse; WorkerUnavailable / WorkerRefused
│   │   │   │                  #   both end the run as infrastructure (Phase 8B; the old in-process subprocess
│   │   │   │                  #   runner is gone from this package — see `wocai/worker/` below)
│   │   │   ├── scope.py       # AgentScope: resolve_read / resolve_write / resolve_script; read adds
│   │   │   │                  #   environment/requirements.txt (Phase 8C)
│   │   │   ├── tools.py       # the six tools + AgentToolset; the Toolset Protocol; refuse_secret_arguments; read_window (read_file's
│   │   │   │                  #   20 000-character window, offset/limit, 50 MB refusal — shared with the Assistant);
│   │   │   │                  #   CLEARABLE, the agent's masking map (Phase 8D)
│   │   │   ├── loop.py        # run_loop: the shared engine. Knows no store — emits to an observer; sends the
│   │   │   │                  #   masking view, "mask" events (Phase 8D); the compaction step, the forced
│   │   │   │                  #   compaction at a refusal, "compact" events, `_summarize` (Pass 7)
│   │   │   ├── masking.py     # the masking view (Phase 8D): MaskingSettings, MaskState, Clearing, estimate,
│   │   │   │                  #   trigger_tokens, stub, describe, build_request_view — pure, no I/O, no clock;
│   │   │   │                  #   skips the indices below a compaction cut (Pass 7)
│   │   │   ├── compaction.py  # context compaction (Pass 7): CompactionSettings, CompactState, Span,
│   │   │   │                  #   compaction_trigger, plan_span, render_span, summary_request, compose_view,
│   │   │   │                  #   request_size, should_compact, summary_failure, advance, counted, end_reason,
│   │   │   │                  #   SUMMARY_PROMPT and SUMMARY_FRAME — pure, no I/O, no clock
│   │   │   ├── context.py     # Manifest + stage context assembly (paths, never inlined content); PreviousAttempt,
│   │   │   │                  #   what a resumed stage is told; a fixed system message, the run facts in the
│   │   │   │                  #   first user message (Phase 8D R1); the stage-run line and "Produced by earlier
│   │   │   │                  #   stages (copied from run <S>)" (Pass 8)
│   │   │   ├── report.py      # run-report.md sections (this attempt's figures + the stage total, "N cached",
│   │   │   │                  #   one masking line per clearing, one line per compaction), summary_lines (the
│   │   │   │                  #   summary text in run.log, Pass 7), a script run's
│   │   │   │                  #   header and `## Script — <date>` section, and run.log lines — pure text;
│   │   │   │                  #   stream_lines: the script's stdout/stderr as continuation lines (Phase 9, R4);
│   │   │   │                  #   stage_run_header and the `Warning:` lines of a run's header (Pass 8)
│   │   │   ├── wiring.py      # edges -> the files a run receives; names what must run first; StaleUpstream,
│   │   │   │                  #   the stale upstream Outputs of a run (Pass 8)
│   │   │   ├── stage_run.py   # the pure planner of a stage run (Pass 8): choose_source (the source rule, the
│   │   │   │                  #   refusals, the warnings), check_files (the source files and the copy limits),
│   │   │   │                  #   plan_view; StageRunPlan, PlannedStage, Refusal — no I/O, no clock
│   │   │   └── runs.py        # RunManager: run folders, stage sequencing, the observer as the one spend accumulator,
│   │   │                      #   rails resolved per stage and recorded, ended_by, resume (the route is the identity),
│   │   │                      #   stop() at shutdown (backend_stopping while it runs); the environment check at every
│   │   │                      #   start; start_script and script runs; busy(project) for the environment (Phase 8C);
│   │   │                      #   plan_stage, start_stage, the copy step and stage-run resume (Pass 8)
│   │   ├── worker/             # the script worker (Phase 8B) — ships in its own container, imports only
│   │   │   │                   #   wocai.worker.* and pydantic (a subprocess test asserts no wocai.store,
│   │   │   │                   #   wocai.models or wocai.settings module loads)
│   │   │   ├── schema.py        # RunRequest (+ project_root), ScriptResult, ScriptLimits, EnvRequest, SyncRequest,
│   │   │   │                   #   EnvSynced, EnvSyncResult, SYNC_TIMEOUT_S, PINS_HEADER — pydantic only
│   │   │   ├── runner.py        # the spawn/capture/kill code: cwd lock, timeout, memory cap, output cap, env
│   │   │   │                   #   scrub, unconditional process-group kill; Linux only; check_project, venv_dir,
│   │   │   │                   #   the project venv's interpreter (Phase 8C)
│   │   │   ├── env.py           # uv (Phase 8C): compile, venv, pip sync, the marker, the uv environment allowlist
│   │   │   │                   #   (UV_LINK_MODE=copy), the per-key claim, the capped requirements read
│   │   │   ├── app.py           # a minimal ASGI app, not FastAPI: GET /health, POST /run, POST /env/state,
│   │   │   │                   #   POST /env/sync (NDJSON), POST /env/delete; cancel-on-disconnect SIGKILLs the
│   │   │   │                   #   process group at once; shutdown waits for it to die
│   │   │   ├── __main__.py      # binds /run/wocai/worker.sock, mode 0600, serves with uvicorn.Server; WOCAI_ENVS_ROOT
│   │   │   └── health.py        # the healthcheck probe: a stdlib GET /health over the socket
│   │   ├── assistant/
│   │   │   ├── tools.py       # AssistantToolset: 18 tools (canvas, authoring, remember/forget, runs, run_script,
│   │   │   │                  #   sync_environment); may not write requirements.txt or environment/logs/;
│   │   │   │                  #   ASSISTANT_CLEARABLE, its masking map (Phase 8D)
│   │   │   ├── prompt.py      # build_turn_context: fixed system message (identity, object model, house style,
│   │   │   │                  #   working agreement, the models, the two memories); the earlier turns in a
│   │   │   │                  #   batch window (kept_prior_turns); the canvas snapshot opens the current user
│   │   │   │                  #   message (R2)
│   │   │   ├── service.py     # AssistantService: one turn = one background task on the shared loop; the
│   │   │   │                  #   compaction settings and trigger per turn, the `compact` step (Pass 7)
│   │   │   ├── changelog.py   # summarize(): a turn's Change list -> one compact line
│   │   │   └── placement.py   # next_position: where a node the Assistant adds without one goes
│   │   └── store/
│   │       ├── __init__.py
│   │       ├── paths.py       # path resolution + confinement, store-owned names (is_store_owned), assert_import_target and
│   │       │                  #   assert_import_source — the security gate;
│   │       │                  #   STAGING_DIR (`.wocai-staging`), printable_cut; a project id never starts with "." (Pass 5);
│   │       │                  #   MAX_RELPATH_BYTES (4096, checked before the parse), assert_copy_source, SCOPE_ROOTS (Pass 8)
│   │       ├── confined.py    # every store read and write of a project path: descriptor-relative, O_NOFOLLOW
│   │       │                  #   at each component, a link anywhere refused (security C1);
│   │       │                  #   create_file and make_folder (O_EXCL, fixed modes) for an import (Pass 5);
│   │       │                  #   write_stream (a streamed copy, read cap at the limit + 1 byte) and write_stream_new
│   │       │                  #   (ends with os.link, never replaces a file; an inode check after it) (Pass 8)
│   │       ├── canvas.py      # canvas.json v2 models (input|agent|stage|script nodes, data_in|chain|attach
│   │       │                  #   edges; Node.path validated at read), atomic read/write, edge legality
│   │       ├── layout.py      # folder conventions, stage numbering arithmetic, child_position; ENV_IN, ENV_TXT,
│   │       │                  #   ENV_LOGS, DEFAULT_REQUIREMENTS (Phase 8C)
│   │       ├── scaffold.py    # project / agent / stage folder creation + stubs (a stage's "Done when" names the
│   │       │                  #   output template's files); a project's default requirements.in
│   │       ├── config.py      # ConfigStore: the /data/config model registry (a base_url with no query, fragment
│   │       │                  #   or user-info; an optional context_window; optional `prices`, R3; send_reasoning
│   │       │                  #   and reasoning_effort, CR-014), app settings
│   │       │                  #   (optional rails, Defaults.masking, Defaults.compaction and its save-time rule,
│   │       │                  #   Pass 7), contains_secret; files written 0600
│   │       ├── user_config.py # UserConfigStore (Phase 9, R1): `config/users/<author id>/` — settings.json (appearance,
│   │       │                  #   the Assistant's model, pins), layouts/<project>.json (at most LAYOUT_MAX_BYTES), the
│   │       │                  #   app-wide memory file; the id checked with validate_segment; files 0600; a project
│   │       │                  #   rename moves the pins and layouts, a delete drops them; no history entry, not undoable
│   │       ├── runstate.py    # RunState (kind: agent | stage | script, required; WORKFLOW_KINDS) / StageState / ScriptRecord (+ Budget,
│   │       │                  #   ScriptLimits, EndedBy), run folder names, RUNTIME_OWNED, SCRIPT_STREAM_FILES;
│   │       │                  #   cache_reported, attempt_cache_reported, MaskRecord, masking_settings,
│   │       │                  #   masking_trigger_tokens (Phase 8D); CompactionRecord, StageCompaction,
│   │       │                  #   compaction_settings, compaction_trigger_tokens, compaction_failure_words (Pass 7);
│   │       │                  #   StageRunRecord, CopiedStage, holds, made_at, results_of, stage_order, made_files,
│   │       │                  #   maker_of, source_path, plain_path, stage_position (Pass 8)
│   │       ├── outputs.py     # Pass 8: output_run (the run whose file an Output shows), stale_note, StaleNote,
│   │       │                  #   stale_sentence — pure, derived when the canvas is read, never stored
│   │       ├── sizes.py       # Pass 8: size_text, the same words as the frontend's formatSize
│   │       ├── author.py      # Author: kind (user/assistant/agent_run/disk_edit) + id
│   │       ├── transfer_format.py # Pass 5: the manifest, the limits an export and an import share, the allow-list of the parts that go
│   │       │                  #   out (app_part), the name and path refusals, the zip root rule (root_refusal, R9),
│   │       │                  #   the NFC and case-fold key (fold_key); no disk access
│   │       ├── export.py      # Pass 5: plan_export (walks the app's parts through `confined`, follows no link), write_export (a zip
│   │       │                  #   from bytes, the key scan, canvas.json and agent.json written again), ExportArea (the
│   │       │                  #   zip files, in the app container only, mode 0600)
│   │       ├── keyscan.py     # Pass 5: KeyScanner and FileScan, a scan of streamed bytes for the configured keys; never shows a key
│   │       ├── zip_directory.py # Pass 5: read_zip_directory reads the end records by hand and refuses a big directory before
│   │       │                  #   `ZipFile()` opens the zip (security M1)
│   │       ├── project_import.py # Pass 5: plan_import (reads the directory and the few files to parse; writes nothing) and
│   │       │                  #   stage_import (writes a staging folder through `confined`)
│   │       ├── transcript.py  # TurnRecord/TurnView/Change/Step (+ model, context_tokens, Phase 9), transcript.md section formatting, parse_turn_line
│   │       │                  #   (one transcript.jsonl line, split on LF only; a broken line is skipped)
│   │       ├── commands/      # Command types and their three handler tables; every handler writes through Tx
│   │       │   ├── __init__.py    # re-exports every public name; importing it wires the tables
│   │       │   ├── base.py        # Command/CommandResult (`in_thread`: the handler runs in a worker thread, Pass 8), the
│   │       │   │                  #   three dispatch tables, Revert, shared helpers
│   │       │   ├── agents.py      # agents, stages, scripts, the partial UpdateAgentSettings (model, budgets,
│   │       │   │                  #   the output template of {name, description} entries) (api/objects.py, api/config.py)
│   │       │   ├── canvas.py      # move/repoint/remove a node, place a file, MoveFile (rename; a node on the path
│   │       │   │                  #   follows), connect/disconnect (api/graph.py, api/files.py)
│   │       │   ├── files.py       # project lifecycle, plain file writes (WriteFile's optional base_sha), ImportFiles (into a folder,
│   │       │   │                  #   dropped folders, files of another project; Phase 9), the
│   │       │   │                  #   Assistant's own trail; ImportProject (Pass 5): moves one staging folder to a new
│   │       │   │                  #   project id in one step; SaveCopy (Pass 8): a dated copy into files/, in_thread
│   │       │   ├── runs.py        # run folders, run state (WriteRunState refreshes the canvas on a terminal
│   │       │   │                  #   status only), DeleteRun (RunManager, api/runs.py); CopyRunFiles (Pass 8): the
│   │       │   │                  #   copies of a stage run, a record, in_thread, 256 MiB a file and 1 GiB in all
│   │       │   ├── environment.py # WriteEnvironmentLog, DeleteEnvironmentLog — a sync log is a record (Phase 8C)
│   │       │   └── disk.py        # ReconcileDiskChange — the watcher's one command
│   │       ├── history.py     # FileOp/CanvasOp/HistoryEntry, BlobStore, LogFile, HistoryIndex (derive, prune), build_entry
│   │       ├── tx.py          # Tx: the recording filesystem facade — captures before-content by construction;
│   │       │                  #   copy_from and copy_new, the streamed copies (Pass 8)
│   │       ├── revert.py      # the Revert handler: dry run on a simulated view (store-owned op paths refused), conflicts,
│   │       │                  #   canvas.json hand edits reverted through their canvas ops, a formatting-only one
│   │       │                  #   skipped (_formatting_only), apply in reverse
│   │       ├── mirror.py      # Mirror: the watcher's last-known state (history/mirror.json), the recording surface
│   │       │                  #   (+ requirements.in and requirements.txt; not environment/logs/)
│   │       ├── watcher.py     # ProjectWatcher: watchfiles → ReconcileDiskChange through apply; the startup scan
│   │       │                  #   (`store.scan_mirror`, under the project lock, Pass 8)
│   │       └── store.py       # ProjectStore: apply() (+ the entry; a partial entry when a handler raises after writing),
│   │                          #   the read model (derived Output nodes, resolved through the in-memory run
│   │                          #   index; template_error), read_file(max_bytes), walk_dir, list_turns_page,
│   │                          #   undo/redo/undo_turn/turn_range, per-project lock; read_environment,
│   │                          #   kind-aware Outputs (Phase 8C); not_on_canvas and not_declared, list_folder, file_index,
│   │                          #   read_range, import_from_project (Phase 9)
│   │                          #   export_snapshot, import_project and sweep_staging (Pass 5); an `in_thread` command
│   │                          #   and its mirror update in a worker thread under the lock, a queued undo checked
│   │                          #   again under the lock, regular_file_sizes, scan_mirror, Outputs and stale notes
│   │                          #   through store/outputs.py (Pass 8)
│   └── tests/
│       ├── fake_llm.py, mock_openai.py            # the two test doubles; no test spends a token
│       ├── run_fixtures.py                        # a finished (or failed) run folder built through the store,
│       │                                          #   as the runtime itself would, without driving the loop
│       ├── test_health.py, test_paths.py, test_canvas.py, test_layout.py
│       ├── test_scaffold.py, test_project_lifecycle.py, test_object_commands.py
│       ├── test_file_and_graph_commands.py, test_read_model.py
│       ├── test_reconcile.py, test_api.py
│       ├── test_config_store.py, test_config_api.py
│       ├── test_model_adapter.py
│       ├── test_agent_scope.py, test_agent_tools.py, test_agent_loop.py
│       ├── test_stage_context.py, test_run_report.py, test_wiring.py
│       ├── test_run_store.py, test_run_manager.py, test_run_api.py, test_live_run_guards.py
│       ├── test_phase2_integration.py             # Phase 2's stack, fake model, real subprocesses
│       ├── test_transcript_store.py, test_assistant_canvas_tools.py
│       ├── test_assistant_authoring_tools.py, test_assistant_placement.py
│       ├── test_assistant_prompt.py, test_assistant_changelog.py
│       ├── test_assistant_service.py, test_assistant_api.py
│       ├── test_phase3_integration.py             # both SPEC §15 exit flows, two fake models
│       ├── phase_harness.py                       # the world the phase exit tests share (make_world, watch=)
│       ├── test_history_log.py, test_tx.py, test_undo_redo.py, test_history_api.py
│       ├── test_mirror.py, test_watcher.py, test_place_file.py, test_undo_turn.py
│       ├── test_history_pruning.py, test_history_hostile.py, test_partial_entries.py
│       ├── test_phase4_integration.py             # undo a whole turn; undo an edit made on disk
│       ├── test_static.py, test_ws_shutdown.py, test_origin_guard.py     # Phase 5: the image's serving and guards
│       ├── test_assistant_memory.py               # Phase 5: the Assistant's memory
│       ├── test_user_config.py, test_me_api.py, test_ws.py, test_project_status.py   # Phase 9: the per-user config
│       │                                          #   store and the /me routes, the `user:` topic, project status
│       ├── test_file_routes.py, test_store_views.py, test_import.py, test_move_file.py   # Phase 9: listing, index,
│       │                                          #   range read, import (into, folders, from a project), MoveFile
│       ├── test_export_plan.py, test_export_snapshot.py, test_export_api.py, test_key_scan.py   # Pass 5: the export plan
│       │                                          #   (no link followed, the allow-list, left-out names, the refusals), the zip written
│       │                                          #   under the lock (keys, pins, no suspension inside the lock), the tickets and
│       │                                          #   routes, the key scan on streamed bytes
│       ├── test_zip_directory.py, test_import_plan.py, test_project_import.py, test_import_api.py   # Pass 5: the zip
│       │                                          #   directory before `ZipFile()`, every name and entry refusal of the plan, the
│       │                                          #   staging writer and the final move, the route and the body limit
│       ├── zip_helpers.py, transfer_fixtures.py   # hostile zips built with `zipfile` and by hand; a project and an export to start from
│       ├── user_helpers.py                        # the Assistant's model as a user setting, for tests and the e2e backend
│       ├── test_mock_openai.py, test_e2e_backend.py
│       ├── test_openapi_dump.py                   # backend/openapi.json matches a fresh api/schema.py dump (TASK-051 A3)
│       ├── test_worker_runner.py, test_worker_app.py, test_worker_client.py   # Phase 8B: the moved subprocess
│       │                                          #   rails, the ASGI app (import rule, disconnect, shutdown),
│       │                                          #   WorkerClient against a real worker subprocess
│       ├── test_redaction.py, test_runtime_api.py # Phase 8B: the key-redaction function, GET /runtime
│       ├── worker_harness.py                      # starts `python -m wocai.worker` on a temporary socket for
│       │                                          #   every test that needs a real worker (conftest's `script_worker`)
│       ├── test_worker_env.py, test_environment_store.py, test_environment_manager.py,
│       │   test_environment_api.py, test_script_runs.py, test_phase8c_assistant.py, test_wheels.py
│       │                                          # Phase 8C: uv in the worker, the environment files, the
│       │                                          #   manager, its routes, script runs, the Assistant's two tools
│       ├── test_masking.py, test_masking_integration.py   # Phase 8D: the view unit by unit; the loop, the
│       │                                          #   records and the message-wise prefix test (R16)
│       ├── test_compaction.py, test_compaction_records.py   # Pass 7: the pure module (trigger, span, render,
│       │                                          #   view, checks, end reasons); the records, the failure words
│       ├── test_compaction_loop.py, test_compaction_runs.py   # Pass 7: the loop (proactive and reactive path, the
│       │                                          #   cap, the budget, the prefix test); the stage, run.json,
│       │                                          #   the report, run.log, resume and the Assistant turn
│       ├── test_stage_run_records.py, test_stage_run_planner.py, test_copy_run_files.py   # Pass 8: the record and
│       │                                          #   its helpers, the pure planner (source rule, refusals, warnings,
│       │                                          #   limits), the stage-run copy (links, special files, limits, thread)
│       ├── test_stage_runs.py, test_output_resolution.py   # Pass 8: stage runs end to end with the fake LLM (the
│       │                                          #   design's integration tests); Output resolution and stale notes
│       ├── test_save_copy.py, test_pin_removal.py # Pass 8: Save a copy (names, sources, limits, races, Undo, the
│       │                                          #   thread); no pin in agent.json, the API, the tools or an export
│       ├── loop_helpers.py                        # Pass 7: a toolset with results of a fixed size, replies that
│       │                                          #   report the request size, the tool-call pairing check
│       ├── wheels.py, env_helpers.py              # small local wheels built with zipfile; ready environments
│       ├── conftest.py                            # WOCAI_ALLOWED_HOSTS for the test clients' Host header; the
│       │                                          #   session-wide `script_worker` fixture (Phase 8B); the wheels
│       │                                          #   folder and the envs root, uv offline (Phase 8C)
│       └── e2e_backend.py                         # the browser test's backend: a temp root + MockOpenAI(policy=)
│                                                  #   + its own worker subprocess (Phase 8B)
└── frontend/
    ├── package.json                  # + dockview-react, react-rnd, react-markdown, remark-gfm, lucide-react; dev: @testing-library/react,
    │                                 #   openapi-typescript (with a `typescript` override so npm ci resolves one copy); `gen:api`, `gen:tokens`
    ├── vite.config.ts (WOCAI_BACKEND), vitest.config.ts, playwright.config.ts, tsconfig*.json, index.html
    ├── scripts/
    │   └── gen-tokens.mjs                # .docs/design-system/tokens.json → src/design/tokens.css (`npm run gen:tokens`); the file is committed
    ├── e2e/
    │   ├── happy-path.spec.ts            # a real DOM drag from the Palette capsule through dockview to React Flow creates an
    │   │                                 #   input and an agent; an output is declared through the inspector's OutputsEditor (never
    │   │                                 #   the API); wire, run with the mock; the docked output loses its placeholder state and opens
    │   │                                 #   in a file window; the Console shows the run; then a stage run from the stage row's Run icon
    │   │                                 #   (its `stage` badge in the Runs panel) and Save a copy of the Output's file (the toast, the
    │   │                                 #   copy in the Files panel under files/, "Not on canvas"; Pass 8). A second scenario: an
    │   │                                 #   Assistant reply survives a page reload (read back through GET /assistant/turns)
    │   ├── redesign.spec.ts              # Phase 9: appearance applies at once and survives a reload; import from this computer and from
    │   │                                 #   another project, place the file from the Files panel, run, follow the Console, read the
    │   │                                 #   run report; a pinned project shows its status on the picker
    │   ├── project-transfer.spec.ts      # Pass 5: export a project from the picker, import the zip, the new project opens and its
    │   │                                 #   Environment panel says "Not synced"
    │   ├── focus.spec.ts, layout.spec.ts # BUG-042: the focus rings; BUG-043 and BUG-044: the Files bar and the Console time at the four text sizes
    │   ├── helpers.ts                    # shared by the specs: the canvas drags, createProject, leaveProject, scriptMockAgent
    │   └── run.mjs                       # npm run e2e: removes a lingering wocai-e2e container, runs Playwright
    └── src/
        ├── main.tsx, App.tsx             # App.tsx: the picker or the project shell (toolbar, Layout, WindowLayer, Toasts); Settings is a sheet
        │                                 #   over a scrim (the shell and the window layer `inert` while it is open, focus returned to the
        │                                 #   opener); the user's settings load before the shell mounts; leaving the project or the tab
        │                                 #   asks when a window is dirty
        ├── app.css                       # every rule reads tokens (`--surface-*`, `--text-*`, `--accent-*`, `--fs-*`); no colour literal
        ├── theme.test.ts                 # every text/surface pair of brand.md meets WCAG AA in both themes with all six accents
        ├── colorLiterals.test.ts         # fails on a hex/rgb/hsl literal or a named CSS colour anywhere in src/ outside design/tokens.css
        ├── runPath.ts                    # parseRunPath: the one place a project-relative path is parsed into (agent, run id, rest) inside a
        │                                 #   run folder (+ .test.ts)
        ├── time.ts, useNow.ts            # formatWhen, formatDay, formatDuration, formatDateTime ("24 Oct 09:15", the stale sentence,
        │                                 #   Pass 8); a clock hook that refreshes when it is switched on
        ├── money.ts                      # costOf / formatCost / costLabel: the cost from a Usage and the model's prices, calculated when shown
        ├── design/
        │   ├── tokens.css                    # GENERATED by `npm run gen:tokens`; `tokens.test.ts` fails when it is stale
        │   ├── appearance.ts                 # the three `<html>` attributes (data-theme, data-accent, data-text-size) and their defaults
        │   └── SegmentedControl.tsx, roving.ts  # one segmented control (a radio group, one Tab stop) and the arrow-key arithmetic
        ├── api/
        │   ├── generated.ts                  # generated by `npm run gen:api` from backend/openapi.json — never hand-edited
        │   ├── generated.test.ts             # regenerates it in memory and fails when the file on disk is stale
        │   ├── wire.ts                       # Wire<T>: strips the false optionality openapi-typescript adds to a field the backend always serializes
        │   ├── types.ts, runTypes.ts, assistantTypes.ts, historyTypes.ts, userTypes.ts  # aliases of the generated schemas (+ the frontend-only WsEvent envelope)
        │   ├── client.ts                     # REST calls; every path segment encoded (seg), every response typed by a generated schema; every
        │   │                                 #   non-2xx becomes one typed ApiError (+ client.test.ts); the first `msg` of a 422 is its message
        │   ├── errorMessage.ts               # an ApiError's message plus its detail — the one place a failure becomes text
        │   └── ws.ts                         # WebSocket client (project topic, or the user topic with no project), backoff reconnect, resync trigger
        ├── vscode.ts, vscode/OpenInVsCode.tsx  # vscodeUrl: the one place a container path becomes a Dev Containers link; the link (or a
        │                                 #   disabled label when runtime.container_name is null)
        ├── setup/
        │   └── Setup.tsx, setup.ts           # the first-run flow: model → test → the Assistant's model (the user's setting) → first project
        ├── store/
        │   ├── canvasStore.ts                # server state verbatim + drag positions + notOnCanvas / notDeclared + a per-path file.changed counter
        │   ├── runStore.ts                   # runs by agent, newest first; spend/stage labels; hitRateLabel; a stored terminal run is never overwritten
        │   ├── appStore.ts, userStore.ts     # app settings, models and the runtime; the user's settings (appearance applies at once, pins;
        │   │                                 #   loading / ready / failed, and a change before the load is refused — BUG-045)
        │   ├── projectsStore.ts              # the project list with status and changed_at, fed by project.status
        │   ├── assistantStore.ts, historyStore.ts  # the live and the finished turns; the history entries and heads
        │   ├── windowStore.ts                # open file windows (position, size, z-order, minimized, maximized, dirty, the Markdown view)
        │   └── toastStore.ts, shellStore.ts  # the one error/confirmation channel; the Palette mode, the script a Run button asked to start, a panel to open
        ├── shell/
        │   ├── Layout.tsx, dockLayout.ts, layout.ts  # the dockview shell: the default layout (Palette collapsed on the canvas, Inspector left, Assistant
        │   │                                 #   right, Files and a Console group below), panel ids and labels, the canvas width floor
        │   ├── useLayoutPersistence.ts       # the layout kept on the server for this user and project, saved 500 ms after the last change
        │   ├── PanelTabs.tsx, ViewMenu.tsx   # a panel's tab; the View menu (open or focus a panel, Palette collapsed/expanded, Reset layout)
        │   ├── shortcuts.ts                  # Cmd/Ctrl+E, the Markdown toggle, caught while a Markdown window is active
        │   ├── loadState.ts, useLoad.ts, LoadFailed.tsx  # loading / ready / failed for a "fetch once" pane, and its Retry
        │   └── ConnectionState.tsx, Toasts.tsx  # the connection dot; renders toastStore's queue
        ├── ui/
        │   └── menu.ts, dialog.ts            # the keyboard of a menu (arrows, Escape) and of a dialog (Escape, Tab kept inside)
        ├── settings/
        │   ├── SettingsSheet.tsx             # the sheet: a sidebar of sections; Escape asks before it drops a memory draft
        │   ├── AppearanceSection.tsx         # theme, six accent swatches, four text sizes; a change applies at once; disabled until
        │   │                                 #   the user's settings have loaded (BUG-045)
        │   ├── SettingsLoadNote.tsx, settingsWaitText.ts  # BUG-045: the note while the user's settings load, or the error and Try again
        │   ├── ModelsSection.tsx, ModelForm.tsx, modelForm.ts  # the model registry; a model's context window and prices; the key field is write-only
        │   ├── AssistantSection.tsx          # the user's Assistant model and the app-wide memory
        │   └── SharedSections.tsx, sharedSettings.ts, masking.ts, compaction.ts  # Run defaults, Masking (with the Compaction block) and History: one draft of config/app.json
        ├── projects/
        │   ├── ProjectPicker.tsx             # create; Pinned projects with a live status; All projects, newest change first; the empty account slot
        │   ├── ProjectSwitcher.tsx, status.ts  # the toolbar's project switcher (pins, All projects…); statusLine, statusTone
        │   ├── ExportProject.tsx             # Pass 5: Export project (a picker row, the canvas toolbar): the dialog shows the size, the left-out
        │   │                                 #   count and the warnings, then a plain link to the single-use token URL; a closed dialog DELETEs the token
        │   ├── ImportProject.tsx             # Pass 5: Import project…: the dialog says "code from its sender" and counts the scripts, Stop aborts the upload
        │   └── zipDirectory.ts, transferText.ts  # the script count read from the zip directory (a hint; the server decides); the words of both dialogs
        ├── windows/
        │   ├── WindowLayer.tsx, useOpenWindow.ts, placement.ts  # every open file window, portalled over the whole shell; where windows may sit
        │   ├── FileWindow.tsx                # one window on react-rnd: drag, resize, focus-to-front, maximize (Escape restores, then closes), the
        │   │                                 #   stale-save guard, read-only under runs/, an image through GET /raw, a Markdown file rendered;
        │   │                                 #   Save a copy (POST /copy, disabled while dirty or while its request runs; Pass 8)
        │   ├── copyStamp.ts                  # localStamp: the browser's local date and time as YYYY-MM-DD-HHMM (Pass 8, never UTC)
        │   ├── FileEditor.tsx, DiffView.tsx, ConflictBar.tsx, editorTheme.ts  # the CodeMirror 6 pane, the merge view, the 409 write_conflict bar, the one theme (reads tokens)
        │   ├── MinimizedFilesTray.tsx        # minimized windows as small boxes docked to the canvas panel's top-left corner
        │   └── paths.ts                      # splitPath, isImagePath: what a window opens read-only or as an image
        ├── files/
        │   ├── FileManager.tsx               # the Files panel: tree, bar (breadcrumb, search, filter, view, Import), tiles; the import drop
        │   ├── FileTree.tsx, FileTiles.tsx, FileMenu.tsx  # the two-scope folder tree; tiles or list with thumbnails and marks; Open, Show on canvas,
        │   │                                 #   Promote, Rename, Delete (off where a file keeps an agent working)
        │   ├── FileImport.tsx                # Import > From another project: projects, files with check marks, the target folder
        │   ├── fileScopes.ts, canvasLinks.ts  # the two scopes and the import rules (canImportInto, isImportSource); the node that shows a path
        │   ├── filesStore.ts, useFolderListing.ts, useScopeIndex.ts  # the folder and view; the listing and the file index reads
        │   └── transfer.ts, format.ts        # the caps of one import, a dropped folder walked, the drag type; sizes and counts
        ├── console/
        │   ├── Console.tsx                   # the live log of a run: run picker, All/Errors, Follow, Open run.log
        │   └── parseRunLog.ts, useRunLogTail.ts  # run.log → lines (stage, tool, stdout, stderr, summary, copy, warn, error, end); the debounced range-read tail (R8)
        ├── markdown/
        │   ├── Markdown.tsx, links.ts        # react-markdown + remark-gfm; raw HTML shown as text; urlTransform and link classification
        │   └── MarkdownView.tsx, meta.ts     # the rendered view of a Markdown window and its meta line (who, size, when)
        ├── environment/
        │   └── EnvironmentPanel.tsx, environmentStore.ts  # the state badge, the files, Sync and Update, the live log, past logs; the view per project
        ├── runs/
        │   ├── RunsPanel.tsx, runActions.ts, runStatus.ts  # the runs of the project, newest first; Resume (agent and stage runs), Delete, Show in Files;
        │   │                                 #   the state dot and words; the `stage <folder>` badge and the "Source: run <S>" line (Pass 8)
        │   ├── RunScriptDialog.tsx, splitArgs.ts, scriptRun.ts, ScriptDetail.tsx  # the Run dialog for a script, the shell-like split, a script run's command line and detail
        │   └── StageTimelineView.tsx, stageTimeline.ts, CacheRate.tsx, RunLinks.tsx  # one row per stage with spend, cache rate, masking, the "Compacted N×" (or "Compaction failed") chip and hard stop; report and log links
        ├── assistant/
        │   ├── AssistantPanel.tsx, TurnItem.tsx, ToolCard.tsx, AttachmentChip.tsx, Greeting.tsx  # the docked chat: turns, replies as Markdown, tool cards, attachments, first-run state
        │   ├── Composer.tsx, mention.ts, ModelPicker.tsx, provider.ts  # the message box: text, @ file list, + menu, the model picker (provider = URL host), Send / Stop
        │   ├── ContextMeter.tsx, meter.ts    # the share of the context window the last request used, with its tooltip ("Compacted N× in this turn")
        │   ├── WorkingIndicator.tsx, working.ts, TurnFooter.tsx  # the spark and its step line (Waiting, Working, Done); the footer with time, tokens, cost, Undo this turn
        │   ├── MemoryDrawer.tsx              # the two memory files: this project (through PUT /file), the user's (PUT /me/memory)
        │   └── scroll.ts, format.ts          # stick-to-bottom math; text formatting for steps and changelog
        ├── history/
        │   └── HistoryControls.tsx, HistoryPanel.tsx, ConflictDialog.tsx, format.ts  # Undo / Redo / History, the entries list, the 409 history_conflict dialog
        ├── canvas/
        │   ├── Canvas.tsx                    # React Flow surface, drop target (OS files, a Files-panel tile, a Palette object), selection
        │   ├── Palette.tsx, PaletteCapsule.tsx, paletteItems.ts  # the Palette in both modes (the capsule on the canvas, the expanded panel) and the objects it adds
        │   ├── UndrawableEdges.tsx, edgeRules.ts, edgeAnchors.ts  # the banner for an edge with no end left; the legal edges; the anchor of a broken chain edge
        │   ├── positions.ts, stages.ts, outputs.ts, fitOnOpen.ts  # no-op PATCH check; stage order and the declared outputs of the newest
        │   │                                 #   workflow run that ran a stage; docked Output rows; the opening viewport
        │   ├── stale.ts                      # staleSentence: the words of the backend's stale_sentence, with formatDateTime (Pass 8)
        │   └── nodes/
        │       └── AgentNode.tsx, ObjectNode.tsx, MissingBadge.tsx  # the compound agent node (stage rows with their Run icon, docked Output
        │                                     #   rows with "run <R>" and the "stale" badge); Input and Script nodes; the missing badge
        └── inspector/
            ├── Inspector.tsx, AgentSettings.tsx, agentSettingsForm.ts  # a summary of the selected object; the model, budgets and Run button (refused
            │                                 #   while a workflow run of the agent is live); one partial PATCH at a time
            ├── StageRun.tsx                  # Pass 8: the stage pane's "Run this stage" and the line of its plan (GET …/stage-runs/plan),
            │                                 #   fetched again when a run of the agent or its agent.json changes
            ├── OutputInfo.tsx                # Pass 8: which run's file an Output shows, the placeholder text, the stale sentence
            └── OutputsEditor.tsx, outputsForm.ts, displayPath.ts  # the output template editor ({name, description}) and its checks; an Output's resolved path
```

This is the real, as-built tree — not the plan's aspiration (the frontend part lists every folder; a
test file sits beside the file it tests). It follows the
shape the component map below describes.

### A project on disk (the file-first contract — SPEC.md §3)

This layout **is** settled; it is the app's core data contract.

```
projects/<project>/
  canvas.json              # version 2: input|agent|stage|script nodes, data_in|chain|attach edges, the
                           #   node-id -> path registry. No workflow or output node (D1, D2) — a v1 file is refused
  .canvas.json.tmp         # transient: write_canvas renames this onto canvas.json. Store-owned
                           #   like canvas.json and history/ — nothing else may occupy the name
  files/                   # user-dropped input files
  agents/<agent>/
    soul.md                # who the agent is, its job, its style, standing constraints
    agent.json             # model label, budgets ({stage_token_budget, max_iterations}, null = app default, itself no limit unless set), and the
                           #   output template: outputs: [{name, description}] — the only source
                           #   of Output nodes, derived onto the canvas at read time (D2); a key the app
                           #   does not know is ignored on read, and the next write drops it
    workflow/
      10-extract/
        rules.md           # exactly one rules.md per stage (v1)
        scripts/           # scripts attached to this stage (design; read-only to the agent)
      20-classify/
        rules.md
    workspace/             # agent's free scratch space, persists across runs
    runs/<run-id>/         # run-id is YYYYMMDD-HHMMSS, so lexical order is chronological
      run.json             # RunState: kind (agent | stage | script — required, R1), status, per-stage
                           #   status/attempts/usage/outputs, the latest attempt's attempt_iterations/
                           #   attempt_usage; a script run: `script` (ScriptRecord); a stage run: `stage_run`
                           #   (StageRunRecord: the stage, its position, the source, the copied stages, copy_done,
                           #   the counts, the warnings) and one stage in `stages`. App-managed
      run-report.md        # one `## Stage <nn> — <date>` section per ATTEMPT, appended, never rewritten;
                           #   a script run: one `## Script — <date>` section; a stage run starts with its
                           #   `# Stage run <id>` header (the source, the copied files, the warnings)
      run.log              # the loop trail: iterations, tool calls, tool results; a script's redacted stdout and
                           #   stderr as `    stdout | …` / `    stderr | …` continuation lines (Phase 9, R4);
                           #   `[copy]` and `[warn]` lines (Pass 8)
      stdout.txt, stderr.txt  # a script run only: the script's streams, capped, redacted
      <agent files>        # everything the agent (or the script) wrote — including failed attempts, kept on
                           #   purpose; a stage run also holds the copies of the earlier stages' results
                           #   (records of the run); an Output resolves to a file of an agent run or of a
                           #   stage run that made it, never of a script run, and a run never writes
                           #   canvas.json (D3)
  environment/             # the project's Python environment as files (Phase 8C)
    requirements.in        # the packages the project wants; the user and the Assistant edit it; undoable
    requirements.txt       # the pins; first line `# wocai: requirements.in sha256=<hex>`; written by
                           #   Sync, authored by who started it (undoable); the Assistant may not write it
    logs/<YYYYMMDD-HHMMSS>[-<n>]-<sync|update|install>.log
                           # one per sync; first line `# wocai: <mode> <ok|failed> in=<sha|-> txt=<sha|->`;
                           #   a record (never undoable), deletable
  assistant/                # store-owned, like canvas.json and run.json — except memory.md
    transcript.md            # every turn, human-readable: one ## Turn <n> section
    transcript.jsonl         # every turn, machine-readable: one TurnRecord per line (messages, attachments)
    assistant.log             # the Assistant's loop trail, run.log's format
    memory.md                # the Assistant's project memory: dated bullets, human-editable, undoable
  history/                 # store-owned: the undo/redo log — nothing but the store writes here
    log.jsonl                # one HistoryEntry per line, append-only; rewritten only by pruning
    blobs/<sha256>           # content-addressed before-content, plus the watcher's last-known copies
    mirror.json              # the watcher's last-known state per surface file (sha, size, mtime)
```

`run.json`, `run-report.md` and `run.log` are the **runtime-owned** carve-out
inside a run folder (`store/runstate.py`'s `RUNTIME_OWNED`, SPEC §5): the agent
owns everything else there and may not overwrite these three, because a run
that can edit its own trail has no trail. SPEC §3 was amended on 2026-09-03 to
name `run.json` as a second app-managed file, and on 2026-09-16 to add the
`assistant/` folder as store-owned alongside it (`store/transcript.py`).

`history/` is the third store-owned folder. A `HistoryEntry` in `log.jsonl`
carries `id` (`h_` + 10 hex), a per-project monotonic `seq`, a UTC `at`, the
`author`, the command name and a one-line `summary`, the `paths` touched, one
`FileOp` per disk effect (`write` with before/after sha, `dir`, `move`; each
marked `captured` when the before-bytes are in `blobs/`), one `CanvasOp` per
node or edge delta, `reversible` with a `reason` when not, `undo_of` (the ids
a `Revert` reversed) and `skipped` (what a forced revert left alone). Blobs
are written once per distinct content and unlinked only by the pruner's
`BlobStore.collect`. The watcher never writes; the mirror is saved by `apply`
after the write it describes.

**Names that start with "." are the app's (Pass 5).** A project id never
starts with a dot (`paths.validate_project_id` refuses it with
`invalid_name`), and `ProjectStore.project_ids` skips such a name, so the
project list, the API and the watcher never take one for a project. The one
such name in use is `.wocai-staging/` in the projects root (`paths.STAGING_DIR`).
Each import in progress has one folder in it, `.wocai-staging/<32 hex>/`, with a
random name. The import writes the project into that folder. One step then
moves the folder to the new project id (see "Export and import of a project"
below). A failed import removes its folder. The startup sweep
(`sweep_staging`) removes what a crash left. The export zip files are not in
the projects root. They are in `/tmp/wocai-exports/` of the app container
(`WOCAI_EXPORTS_ROOT`), mode 0600, and never on a shared volume.

Mounted volumes (Phase 8B, 8C): on `wocai`, `wocai-projects → /data/projects`
(a named volume), `./config → /data/config`, `wocai-socket → /run/wocai`
(read-only — connecting to a socket works on a read-only mount); on
`wocai-worker`, the same `wocai-projects` volume (read-write), `wocai-socket
→ /run/wocai` (read-write — it binds the socket there), `wocai-home →
/home/wocai` (the VS Code server) and `wocai-envs → /data/envs` (the venvs
and the uv cache, Phase 8C — on the worker only); the worker gets **no**
`/data/config` mount, so it never sees a key. Development: `./backend`,
`./projects → /data/projects` and `./config → /data/config` on the app,
`./backend`, `./projects` and `wocai-dev-envs` on `worker-dev`, each with
its own socket volume.

**Outside the project: the venvs (Phase 8C).** `/data/envs/venvs/<key>/`
is a project's venv, where the key is the project root relative to the
worker's projects root with `%` and `/` escaped (`runner.venv_dir` — one
flat folder per project; in production the project's name). It holds
`.wocai-synced` (`EnvSynced`: the sha256 of the `requirements.txt` it was
installed from, and the Python version — a new base interpreter makes
every venv stale). `/data/envs/cache/` is uv's cache. A venv is **not
state**: it is derived from `requirements.txt`, rebuilt by Sync, not in any
backup, and forgotten on a project rename or delete.
`config/` holds `models.json`, `app.json`, any key file a model entry names,
and `users/<author id>/` (Phase 9, R1): `settings.json` (the appearance, the
Assistant's model, the pins), `layouts/<project>.json` (the dockview layout
and the Palette mode of one project) and `assistant-memory.md` (the
Assistant's app-wide memory). The author id is `current_author().id`, always
`local` in v1 (one user; the users design is deferred, SPEC §16). A user's folder is config like the rest: no history entry,
never in a project, not undoable. **Config holds API keys; projects never
do** — a project folder is portable, zippable and shareable.

**The Assistant's memory (TASK-048, CR-005 delta 15).** Two Markdown files,
one dated bullet (`- YYYY-MM-DD: <fact>`) per remembered fact, both shown in
the turn's system message (tail-capped at `prompt.MEMORY_CAP`) and both
editable by hand. `assistant/memory.md` is project memory: the one file in
the store-owned `assistant/` folder a `WriteFile` may reach —
`paths.assert_writable` exempts exactly that resolved path
(`paths.ASSISTANT_MEMORY`, never a prefix, never a symlink placed at that
name), the mirror keeps it on the watcher's surface, so a `remember` is a
captured entry authored by the turn (undone with it) and a VS Code edit is
a `disk_edit` entry. `config/users/<author id>/assistant-memory.md` is the user's app-wide
memory, read and written by `UserConfigStore` only (`read_memory`,
`append_memory`, `remove_memory`, `write_memory`; `GET/PUT /me/memory`):
never in a project, never in history, not undoable. `ConfigStore.contains_secret`
compares a text with every configured key and returns a bool; both tools,
`PUT /me/memory` and `PUT /file` on the memory path refuse a text that
holds one with `invalid_name`, and `AssistantService.start` refuses the turn
(before any record of it is written) while either file holds one — the
read-side guard for a key that arrived through VS Code or a hand edit. A
`dir` op on exactly `assistant` is the one store-owned op an undo may
reverse: the first memory write in a project no turn has touched creates
the folder, and reversing that is an rmdir of an empty folder.

---

## Key Systems

### Object model (SPEC.md §2)

Six object types, each backed by real files — but only **five** are canvas
nodes; the sixth, the Workflow, renders inside its agent's node rather than
as a node of its own (CR-006, Phase 6):

| Object | What it is | Backing files |
|---|---|---|
| Input | user-provided files (PDF, images, CSV, …), at any depth under `files/` | `files/` |
| Agent | an LLM worker: soul, workspace, model choice, an output template | `agents/<name>/soul.md` + `agent.json` + `workspace/` |
| Workflow | the agent's staged plan; belongs to exactly one agent; rendered inside the agent node, never a node of its own | `agents/<name>/workflow/` |
| Stage | one step: rules + optional attached scripts; a row inside the agent node | `workflow/<nn>-<name>/rules.md` (+ `scripts/`) |
| Script | a Python file, user-written or agent-generated | a `.py` in its owning location |
| Output | a file an agent declares in its output template; docked to the agent node | an entry in `agent.json`'s `outputs`, resolving to a file in `runs/<run-id>/` |

Three typed, **executable** edges: Input→Agent (`data_in`), Output→Agent
(`chain`, chaining one agent's output into the next — this is how
multi-agent pipelines form), Script⟂Stage (`attach`). There is no
`Agent→Output` edge: an Output is **docked** to its agent (declared in the
output template) rather than wired to it — ownership, not an edge. Pressing
Run resolves edges to determine which files the run receives; docked Outputs
resolve independently, through the runs of their agent (below).

Stages are numbered with gaps (`10-`, `20-`, `30-`) so stages can be inserted
later — inherited from Req_Extractor. A "deterministic" stage is simply one
whose `rules.md` says "run this script, do not improvise"; one stage model
covers judgment and deterministic work alike.

**The output template (SPEC §2, D2).** An agent declares what it delivers as
an ordered list in `agent.json`: `outputs: [{name, description}]`. The
template is the *only* source of Output nodes — `canvas.json` stores none.
The read model derives one `NodeView` per entry, id `out:<agent node
id>:<name>`, `parent` the agent node, in template order, right after the
project is read; a VS Code edit of the template needs no reconcile step,
because there is nothing on the canvas to reconcile. A template edit goes
through the partial `UpdateAgentSettings`, so it is an ordinary, undoable
file edit rather than a special canvas op. The user cannot choose the run
that an Output shows (Pass 8, D7): there is no pin. A key that the app does
not know (for example the `pin` of an `agent.json` that an earlier Wocai
wrote) is ignored when the file is read, and the next write of the agent's
settings does not write it again. A `chain` edge
whose source id no longer exists in the template (the entry was renamed or
removed) renders **broken** — shown with status `missing`, never repaired —
until the user deletes it. An edge with no end left to draw on at all is
listed in a banner over the canvas (`canvas/UndrawableEdges.tsx`, BUG-030),
each with a Delete through the normal disconnect route. When an agent's
`agent.json` is gone or does not parse or validate, the read model derives
no Outputs for it and sets `NodeView.template_error` to the reason, rather
than failing the whole project read or showing an empty template that says
nothing; the agent node shows that line and the inspector shows it in place
of the agent settings, with an "Open agent.json" button.

### Component map (SPEC.md §9)

One app process, one script worker, one egress proxy — three containers
with clear boundaries (Phase 8B).

| Component | Responsibility | Tech | State |
|---|---|---|---|
| **Frontend** | a dockview panel shell (canvas with the Palette, inspector, Assistant, Files, Console, Runs, Environment, History) plus floating file windows over it; the Settings sheet and the project picker | React + TypeScript, React Flow, dockview-react, react-rnd, CodeMirror 6, react-markdown, lucide-react, Zustand, Vite; tokens generated from `.docs/design-system/tokens.json` | built |
| **API layer** | REST for all mutations/queries + WebSocket hub for live events (canvas, run, Assistant) | FastAPI, uvicorn | built |
| **Project store** | project folders, `canvas.json`, path-safety validation, the run read model, the transcript store, the history log and blobs, undo/redo, the mirror and the file watcher. *The only component that touches disk.* | Python, watchfiles | built |
| **Agent runtime** | the tool loop: stage context assembly, model calls, tool dispatch, budget/timeout enforcement, run folders and reports. Shared by agents and the Assistant, different toolsets. | Python (async) | built |
| **Assistant** | a builder's toolset on the same loop engine: canvas/authoring/run tools, turn service, changelog | Python (async) | built |
| **Model manager** | model registry, key storage, OpenAI-compatible adapter, usage metering | Python, httpx | built |
| **User config** | one user's settings, panel layouts and app-wide Assistant memory in `config/users/<author id>/`, behind the `/me` routes; the author id is `local` (one user in v1) | Python (`store/user_config.py`) | built |
| **Export and import** | one project as a `.zip` and back, inside the app (Pass 5, CR-016): `store/export.py` makes the zip from the app's parts, `store/project_import.py` plans and stages an import, `api/transfer.py` holds the routes and the download tokens. No new container; the zip files stay in the app container | Python (`zipfile`), FastAPI | built |
| **Script worker** | a separate container (`wocai-worker`), reached over a Unix socket: subprocess runner with cwd lock, timeout, memory cap, output capture; builds each project's venv with uv (Phase 8C); no `/data/config` mount (its own copy of that folder is empty), so no key | Python (`wocai.worker`), uvicorn, uv | built |
| **Environment manager** | the app side of the project environment: the derived state, Sync/Update, the install a run start begins, the pins and logs through the store, `environment.*` events (Phase 8C) | Python (async) | built |
| **Egress proxy** | the worker's only network exit; refuses the host, the app and private, loopback, link-local and CGNAT addresses | squid | built |

No package for scripts ships in the image (Phase 8C, R11): one image
serves the app and the worker, and it holds Python 3.12 and uv (the
`worker` extra in `backend/pyproject.toml`, pinned and hashed in
`backend/requirements.lock`, installed in the `dev` and the `runtime`
stage alike). pandas and the other former curated packages are the default
`requirements.in` of a new project (`layout.DEFAULT_REQUIREMENTS`: numpy,
pandas, openpyxl, pillow, pypdf). The image has no C compiler: wheels only.

### Data flow

- **Mutation:** UI or inspector → REST → `ProjectStore.apply` writes the file
  through `Tx`, diffs the canvas, appends the history entry and updates the
  mirror, all inside the project lock → `canvas.changed` / `file.changed` /
  `history.changed` over the hub → canvas and history panel update.
- **Undo:** `POST …/history/undo` (or `redo`, `undo-turn`) → the route's guard
  (no live turn, no live run on a touched agent, no live sync on `environment/` or the
  syncing turn's entries) → `ProjectStore.undo` builds
  a `Revert` command → `revert.dry_run` checks every op against disk and
  canvas without writing (a conflict is `409 history_conflict`, skippable
  with `force`) → `apply_reverse` plays the ops backwards through the same
  `Tx` → the `Revert` is itself an entry, so redo is the revert of an undo.
- **Disk edit:** an editor writes a file → `watchfiles` (native events, or
  polling when `WOCAI_WATCH_FORCE_POLLING` is set) → `ProjectWatcher` groups
  paths per project and author → `ReconcileDiskChange` through `apply`,
  before-content from the mirror's blob; an echo of the app's own write
  hashes equal and is dropped under the lock. Edits made while the backend
  was down are found by the startup scan (`disk_edit/startup`).
- **Run:** `POST …/runs` → `RunManager` resolves wiring, creates the run folder,
  drives each stage through `run_loop` → the loop calls the model manager and
  dispatches tools → tools write through `ProjectStore.apply` and run scripts
  through `WorkerClient` to the script worker → `run.changed` over the hub →
  the canvas node glows, then turns red with the cause or links its outputs.
  Every start first calls `EnvironmentManager.ensure_ready` (Phase 8C).
- **Sync (Phase 8C):** `POST …/environment/sync` → `EnvironmentManager.start_sync`
  claims the project's slot (refused while a run or a sync is live) and
  answers `syncing` at once → `WorkerClient.sync` streams uv's lines from
  `POST /env/sync` (NDJSON) → each line, redacted, goes out as
  `environment.line` → the app writes `requirements.txt` (a `WriteFile`,
  authored by who pressed Sync) and the log (`WriteEnvironmentLog`, a
  record) through `ProjectStore.apply` → `environment.changed` with the
  final view.

### Export and import of a project (SPEC.md §3, §4, §11; Pass 5)

**Export** has two steps, so that the user reads the facts before the
download.

1. `POST /api/projects/{id}/export` (the Origin guard runs first). The route
   refuses the export while a run, a Sync or an Assistant turn works in the
   project (`run_in_progress`, `environment_busy`, `turn_in_progress`). It takes
   the configured keys from the config store (`key_scanner`) and reserves a place
   in `ExportTickets` (one export for each project and two for the app, else
   `export_busy`). `ProjectStore.export_snapshot` then runs under the project
   lock. `plan_export` refuses a project id that cannot be the root folder of
   the zip (`transfer_format.root_refusal`, ruling R9: the id must give a slug
   with a letter or a digit). It walks the app's parts through `confined` (no
   link is followed). The free space is checked (`export_no_space`). `write_export`
   writes the zip into the export area: each file is read as bytes, goes
   through the key scan, and then goes into the zip. A key, a URL with a user
   name or a password in a requirements file, a content that an import would
   refuse, or a size that an import would refuse (files that total more than
   1 GiB, a file larger than 256 MiB, a zip larger than the import route's
   body limit of 1,032 MiB; CR-017) gives `export_refused`, and no file
   stays. Only the count limits of an import (5,000 files, 10,000 zip
   entries) give `warnings`. The answer is
   `ProjectExportView`: a single-use token (128 bits, valid 10 minutes, bound to
   the author), `file_name`, `expires_at` and the facts (`zip_bytes`,
   `content_bytes`, `files`, `left_out`, `importable`, `warnings`).
2. `GET /api/exports/{token}` streams the file once. A cross-site request is
   refused (`forbidden_origin`), and the ticket is then not taken. The file and
   the token end with the response: at the end of the stream, and when the
   client goes away. `DELETE /api/exports/{token}` gives the slot back when the
   user closes the dialog. A token that nobody uses expires, and its file is
   removed then. The startup sweep removes the files that a crash left.

**The snapshot is synchronous (decision I2).** `export_snapshot` does not
suspend between its first read and its last write while it holds the project
lock (`test_the_snapshot_never_suspends_inside_the_project_lock`). Because of
this, no other command of the app changes the project during the export, and
no undo works from an old read. The cost is that the export runs on the event
loop of the app, so a large export stops all other requests for its duration
(about 5 to 10 seconds for a project of 1 GiB, the largest that an import
accepts; the user accepted this cost on 2026-10-18, CR-017). The export
refuses more than 50,000 files and folders in the parts that go out
(`EXPORT_MAX_ENTRIES`), and that number limits the stall.

**Import** is one request, and it makes a new project.

1. `POST /api/project-imports` (multipart, one field `upload`).
   `RequestSizeGuard` applies its own limit to this one path: the project
   import's total of 1 GiB plus 8 MiB for the zip and the form (1,032 MiB,
   1,082,130,432 bytes). Starlette keeps the upload in a temporary file, not
   in memory. A project import has its own limits (`transfer_format`: 5,000
   files, 256 MiB a file, 1 GiB in all, before compression), not the Files
   panel's caps (CR-017).
2. `ProjectStore.import_project` allows one import at a time (`import_busy`).
   A thread (`_stage`) calls `read_zip_directory` before `ZipFile()` opens the
   zip. Then it calls `plan_import`, which reads only the directory and the few
   files it must parse, and writes nothing. Then it calls `stage_import`. The
   thread takes no lock. It writes into a new `.wocai-staging/<hex>/` through
   `confined` (each file new, mode 0644; each folder 0755), reads each entry to
   its end (the CRC), writes `canvas.json` and each `agent.json` again from the
   parsed model, removes every line at the start of `requirements.txt` that
   starts with the pins header (the header is not trusted, so the state of
   the environment is `stale`), and fills the mirror, so the watcher records
   no entry.
3. `ImportProject` goes through `apply`. It is one synchronous step under the
   lock of the base slug. It opens the projects root and `.wocai-staging` with
   O_NOFOLLOW, checks that the staging folder is the one the store made
   (`st_dev` and `st_ino`), takes the first free id (`name`, `name-2`,
   `name-3`…) and renames the folder onto it. The import writes no history
   entry.
4. The route calls `EnvironmentManager.forget` for the new root (a venv can
   stay at that path from a project that was deleted by hand). It starts no
   Sync (H1): the user reads `environment/requirements.in` and
   `requirements.txt`, and then presses Sync. The answer, `ProjectImportView`,
   gives the new id and, for each agent, its model label and whether a model
   with that label is configured. The frontend then opens the new project.

A client that goes away during an import cancels the request. A thread cannot
be stopped, so the import stays "running" until the thread has seen the cancel
(it checks at each block) and its staging folder is gone.

### The three handler tables (the main structural change to Phase 1's store)

`store/commands/` (split into `base.py`, `agents.py`, `canvas.py`, `files.py`,
`runs.py` and `disk.py` — TASK-051 B1; `__init__.py` re-exports every public
name, so every other module still writes `from wocai.store.commands import
X`) registers commands in **three** tables, and `ProjectStore.apply` picks
whichever matches:

- `PROJECT_HANDLERS` — act on the projects root and have no canvas of their own
  (`CreateProject`, `RenameProject`, `DeleteProject`).
- `CANVAS_HANDLERS` — the store loads `canvas.json`, hands it over for in-place
  mutation and writes it back (every object and graph command, `ImportFiles`,
  and — since Phase 6 — `UpdateAgentSettings`: it needs the canvas open so
  that removing a template entry can drop that entry's `chain` edges in the
  same history entry).
- `FILE_HANDLERS` — **write files and never load the canvas** (`WriteFile`,
  `DeleteFile`, `AppendFile`, `CreateRunFolder`, `WriteRunState`, `DeleteRun`).

The third table exists because of what a run does per second. A stage appends a
`run.log` line on every iteration, every tool call and every tool result, and
rewrites `run.json` after each stage transition. Routed through the canvas
path, each of those would re-read `canvas.json`, rewrite it byte-for-byte and
broadcast a full project view — dozens of times per stage. `FILE_HANDLERS`
still takes the same per-project lock (a run's append must not interleave with
a canvas transaction on that project), it only skips the
`read_canvas`/`write_canvas` round trip.

Its companion is `CommandResult.canvas_changed`: for a file command that flag
is true only when a path was **created or removed**, because a node's derived
status turns on a file's existence, not its content. `main.py`'s `on_change`
consults the flag before building a `canvas.changed` payload, and still emits a
`file.changed` per changed path either way.

This is not a second write path. All three tables are reached only through
`ProjectStore.apply`, under the same lock, with the same `Author`, and the
history entry has one insertion point. Since Phase 4 every handler in
`store/commands/` and `scaffold.py` takes a `Tx` (`store/tx.py`) instead of a
root path and writes only through it — `write_bytes`, `write_text`,
`write_atomic`, `append_text`, `unlink`, `mkdir`, `rmtree`, `move`. `Tx`
snapshots the old bytes into the blob store before each write (when the
author is undoable and the file is under the 8 MiB cap) and records one
`FileOp` per effect; `apply` diffs the canvas before and after a canvas
handler for the `CanvasOp`s. Before-content is captured by construction,
not by each handler remembering to. Trail writes (`WriteRunState`,
`AppendAssistantLog`, `RecordAssistantTurn`, an `AppendFile` onto a
runtime-owned name inside a run folder) and the project lifecycle commands
produce no entry; `CreateRunFolder` and `DeleteRun` (`NEVER_UNDOABLE`,
`store/store.py`) are logged but never reversible.

### Execution model (SPEC.md §5)

Run lifecycle: `RunManager.start` resolves wiring (`runtime/wiring.py` refuses
and **names what must run first** when a required upstream Output cannot be
resolved to a file, raising `upstream_not_produced`) → mints a run id → creates
`runs/<run-id>/` and writes the report header → executes stages in order, each
through `run_loop` → appends a `## Stage <nn> — <date>` section per attempt.
**Runs never write the canvas (D3):** a docked Output resolves through the
run index at read time (below), and `WriteRunState` sets
`canvas_changed` only when the new status is terminal, so `canvas.changed`
fires once per run end and every docked Output refreshes then, not on every
iteration. `resume` re-resolves the wiring and restarts from the first
unfinished stage, because prior stages' outputs are files that already exist.
The route's project, agent and run id are the run's identity on resume — a
copied project resumes in the copy, and a `run.log` line records it when the
file's copy of those names differed (audit I-3).

**The record, since Phase 5.** The observer in `_run_stage` is the one
accumulator of a stage's usage and iterations: every model call adds to the
stage and the run and persists `run.json` (a trail write, no history
entry), so `run.changed` carries the spend mid-stage (BUG-012). At every
stage's start the manager resolves the `Budget` (agent overrides over the
app defaults; `None` on a rail means no limit, and the loop skips it) and the `ScriptLimits` from `app.json` and writes both into
`run.json` — the denominator the UI shows is what the loop enforces, and a
limit edited in Settings applies to the next stage (BUG-006). Each stage
records `ended_by` (`finish_stage`, `fail_stage`, `budget`, `iterations`,
`model_error`, `internal_error`, `infrastructure`, `cancelled`) — what the timeline's
hard-stop sentence is chosen by, never by parsing `reason`. A running
stage of an interrupted run reads `interrupted`, derived like the run;
resume appends an `(INTERRUPTED)` section for the attempt the stop ended
and a `[resume]` log line (BUG-010). Each stage also keeps its latest
attempt's own figures, `attempt_iterations` and `attempt_usage`, beside the
stage totals, reset when an attempt starts; a report section's closing line
gives both, labelled — `this attempt: …; stage total: …` — so a reader
adding up a resumed stage's sections never counts an earlier attempt twice
(BUG-033). Since Phase 8D each `Usage` also carries `cached_tokens`, and
the stage and the run keep `cache_reported` (true once any call reported
the cache), and the stage keeps `attempt_cache_reported` for its latest
attempt; each figure of the closing line adds "N cached (P%)" only when its
own flag is true, and the percent is rounded down.
The stage's `masking` list holds one `MaskRecord` per clearing (attempt,
iteration, count, estimated tokens), persisted when the clearing happens,
so a section written at resume lists the clearings of its attempt; the
run's `masking_settings` is the rail the latest stage ran under, and
`masking_trigger_tokens` the trigger computed from it at that stage's
start, beside `budget` and `script_limits`. The stage's `compactions` list
holds one `StageCompaction` per summary call, done or failed (attempt,
iteration, trigger `estimate` or `provider`, messages replaced, the estimated
tokens of the span and of the summary, the call's usage with `usage_reported`
and `cache_reported`, outcome, failure code), persisted when the call ends, so
a section written at resume lists the compactions of its attempt. The run's
`compaction_settings` and `compaction_trigger_tokens` (None when the model
entry sets no `context_window`) are written with the masking figures. Numbers
and short codes only: the summary text is never in `run.json`.

**Stopping.** At shutdown `main.py`'s lifespan calls `RunManager.stop`
(BUG-027): every live run's inner task is cancelled and the manager waits at
most 5 s in total, sharing that bound with the watcher's own wait. Each
run's supervisor appends a `[stop]` line to `run.log` and reconciles the
workspace as a run's end always does; `run.json` is not rewritten, so the
run reads back `interrupted` and resumes like any other. From the moment
`stop` begins, `start` and `resume` refuse with `backend_stopping` (503) —
an Assistant turn still in flight could otherwise start a run nothing would
cancel.

Per-stage loop context (`runtime/context.py`): `soul.md`, the stage's
`rules.md`, a `Manifest` of input, upstream, prior-stage, run, workspace and
stage-script files (**paths, not inlined content**), the agent's declared
**deliverables** (name + description, read from the output template — Phase
6, so the agent is told what it must produce, not left to infer it from the
template alone), a working agreement, and the tool descriptions. It is two
messages (Phase 8D R1, so the provider's prompt cache can hit on the
prefix): the system message is fixed text for a given agent and stage, with
no run folder, run id or date, and goes from the most shared text to the
least — the working agreement first (the same for every agent and stage, so
all agents share it as one cache prefix), then the identity line and the
soul (the same for every run of the agent), then the stage position and the
rules; the first user message opens
with `Run stage <folder>.` and `Your run folder for this run is <path>.`, then
the manifest (each path in both forms, BUG-009), the deliverables and, on a
resumed stage, the resume facts last. The `Manifest`'s run files come from `ProjectStore.walk_dir`: breadth first, at
most 50 (`RUN_FILES_CAP`), a symlink named (without the folder mark) but
never entered, and the section says so when the list was cut. The working
agreement tells every stage to call `finish_stage` as soon as the rules'
"Done when" is met. A resumed stage (attempt 2 and later) gets a
`PreviousAttempt` — its number, `ended_by` (none when the backend stopped
during it) and its message — rendered last in the first user message:
the attempt number, how the last one ended, and the instruction to check
what the run folder and workspace already hold before doing any work again
(BUG-033; each attempt used to start blind and redo finished work). The
`rules.md` stub `scaffold.py` writes names the output template's files in
its "Done when", so the rules and the template start out naming the same
files.

Tools (`runtime/tools.py`), deliberately small: `read_file`, `write_file`,
`list_files`, `run_script`, `finish_stage`, `fail_stage`. `read_file`
returns a window, not the file (`read_window`, CR-008): at most 20 000
characters (`READ_CAP_CHARS`) cut at a line boundary, `offset`/`limit` to
page by line, and a note when cut that gives the file's size and the
offset to read on from; a file over 50 MB (`READ_MAX_BYTES`) is refused as
`file_too_large` before a byte of it is read (`ProjectStore.read_file`'s
`max_bytes`). The Assistant's `read_file` shares the same window and adds
`tail`, the last lines that fit (right for `run.log`). `runtime/scope.py`
gates them with three verbs, not one — read (workspace, run folder, own
workflow, the exact wired inputs and upstream outputs, and
`environment/requirements.txt` since Phase 8C), write (workspace
and run folder, minus `RUNTIME_OWNED`), and execute, which is narrower than
read on purpose: a stage's `scripts/` folder is runnable but never writable.
Every check is two gates in order — `resolve_in_project` first, then
containment of the **resolved** path inside the **resolved** allowed roots — so
a symlink that never leaves the project but does leave the agent's scope is
still refused. Refusals name the roots the agent may use instead, because
self-recovery only works if the agent is told enough to correct itself.

Only outputs the agent **declares** through `finish_stage` are shown, on the
declaring stage's own row (D4, Phase 6) — openable, and promotable to the
output template with one PATCH — never a node of their own (the CR-002 delta
B "become Output nodes" wording is superseded: a stage output is not
promoted to a canvas node until a human or the Assistant adds it to the
template). Everything else a run produced stays on disk, is named in the
report, and surfaces in the Files panel as a "Not declared" mark:
`ProjectStore._not_declared` (the read model's `not_declared`) covers each agent's **latest** run of each kind (agent, stage and script, R6; the copies of a stage run are not listed), excluding `RUNTIME_OWNED` names, every
template name and every name a stage already declared (D5) — a run file that
is genuinely unclaimed offers "Promote to output template" (one
`UpdateAgentSettings` with `append_output`, Phase 9, R11), since a run's own
file has no node of its own. `not_on_canvas` is the other mark: files under
`files/` that no node shows.

**Output resolution (Pass 8, `store/outputs.py`).** A docked Output follows
one rule (`output_run`): the candidates are the `finished` runs of the agent
that are an agent run, or a stage run whose **own** stage declared the file
through `finish_stage` (a file that a stage run only copied does not count;
the declared paths are compared in their plain form, `plain_path`). The
Output follows the newest candidate by `(created_at, run_id)`. Its status is
`ok` when that run holds a file of that name at its folder root, else
`placeholder` (legitimate, never an error). It never falls back to an older
run, and it is never `missing`. A script run, a failed run and a live run
are never candidates: the user opens their files from the Runs panel or the
Files panel. **Stale** (`stale_note`): after a successful stage run T of
stage N, an Output whose run R made its file in a stage M after N, from
results of N older than T's, carries a `StaleNote` on `NodeView.stale` (the
newest such T; `made_at` gives the two times). M is the maker of the file
(`maker_of`: in a stage run its own stage; in an agent run the last stage
that declared the file, else the last finished stage). Only a stage run
makes an Output stale. The note is derived each time the canvas is read and
is never stored; it ends when a newer run, a resume or a delete changes the
facts. `stale_sentence` (and the frontend's `staleSentence`, with the local
day and time "24 Oct 09:15") gives the sentence of the badge, the inspector
pane and the downstream `[warn]` line; the backend texts keep the ISO times.
A downstream run wired from a stale Output is not refused: `runtime/wiring.py`
returns its `StaleUpstream` items, and the run writes one `Warning:` line in
its report header and one `[warn]` line in `run.log` at each start and each
resume. `get_canvas` gives the stale note too, and its `latest_run` is the
newest workflow run, with its `kind`. An in-memory **run index** (D3a,
`ProjectStore`, per project and agent, built lazily from `run.json` files)
serves this resolution, the stale notes and the run read model without a disk read per
Output. It is a cache of files, never a source of truth: each entry keeps
a `(mtime_ns, size)` stamp of its `run.json`, and the index is refreshed
once per agent per project read (`get_project`), re-reading every entry
whose stamp changed — so a `run.json` edited in place by hand, one that
vanishes, or one that comes back is seen (BUG-031). `apply` keeps it in
step with the app's own writes (`WriteRunState` and `DeleteRun` in place;
any other write under an agent's folder or `runs/` drops that agent's index
to be rebuilt).

**Self-recovery:** a script crash is a *tool result*, not a run failure. The
traceback returns into the loop and the agent reacts freely — read the error,
edit the script, rerun, change approach. A run fails only on explicit
`fail_stage`, an exhausted budget or iteration limit, or infrastructure
breakage (a `ModelError` propagates out of the loop untouched); it then halts
at its stage, marks the node red with the cause, and keeps every file produced
so far. A backend that stops mid-run leaves `run.json` saying `running`;
`read_run` reports that as **`interrupted`** when no task is actually running
it — derived at read time and never written back, because a read that repairs
state is a canvas that lies about when it was repaired.

### The project environment and script runs (SPEC.md §5) — built, Phase 8C

**The state is derived, never stored.** `EnvironmentManager.view`
(`runtime/environment.py`) reads `ProjectStore.read_environment` (the
sha256 of `requirements.in`, of `requirements.txt` and the hash in its
header line, and the logs, newest first) and, only when the pins are
current and no sync is live, asks the worker `POST /env/state` for the
venv's marker. The states: `missing` (no `requirements.in`), `stale` (the
header hash is not the `.in`'s), `not_built` (the marker is absent or names
a different `requirements.txt`), `failed` (`stale` or `not_built` **and**
the newest log is a failure — R4; a failed Update that left a working venv
reads `ready`), `syncing` (the manager's slot for the project is taken),
`ready`. The API's `EnvironmentView` carries the state, the live mode, the
two paths, `last_failed_log` and the logs.

**One slot per project.** `_live[project] = (mode, task)`; the check and
the claim have no await between them, so two Sync presses cannot both
start (the second gets `environment_busy`). `start_sync` also refuses while
`RunManager.busy(project)` names a live or starting run of either kind.
`sync` (the Assistant's path) shields the task: a cancelled turn stops
waiting, the sync goes on to its log. The task never raises: every
failure — the worker busy, refused or unavailable, the redactor missing, a
write refused — becomes a line of the log and a failed outcome.

**The worker (`worker/env.py`).** Three routes beside `/run`:
`POST /env/state` (`EnvRequest` → `EnvStateAnswer{synced}`), `POST /env/sync`
(`SyncRequest{project_root, mode}` → NDJSON: `{"line": …}` per uv stderr
line, then one `{"result": EnvSyncResult}`; a line frame is at most
`SYNC_LINE_FRAME_CAP` = 16,384 characters as sent, and `app.line_frame` cuts
a longer uv line and adds ` [wocai: line cut]`; the result frame, with the
pins, is bounded only by the client's 4 MiB answer cap), `POST /env/delete` (removes
the venv; `must_exist=False`, so a renamed or deleted project still frees
it). Modes: `sync` compiles only when the pins are not current, with the
old pins as uv's `-o` preference file (a copy under the envs root — the
worker never writes into a project), so a pin moves only when the `.in`
needs it; `update` compiles with `--upgrade` and makes a new venv, so no
planted file stays; `install` uses the pins on disk as they are (refused
`pins_missing` / `pins_stale` otherwise). The marker is removed before the
install and written after it, so a half install reads `not_built`. uv runs
with an environment allowlist (`uv_env`: `UV_CACHE_DIR`, `UV_LINK_MODE=copy`,
`UV_NO_CONFIG`, `UV_PYTHON_DOWNLOADS=never`, low concurrency to stay under
`pids_limit`, the proxy variables, and `WOCAI_UV_INDEX_URL` /
`WOCAI_UV_FIND_LINKS` / `WOCAI_UV_OFFLINE` mapped for the tests). Copy mode,
not hard links: with hard links an in-place edit in one venv changes the
cache and every other project, and survives a rebuild. The venv is made
with `uv venv --python /usr/local/bin/python3.12` (`WOCAI_ENV_PYTHON`) and
no system site packages, so a script cannot import the backend's
packages. `read_requirements` opens with `O_NOFOLLOW`, requires a regular
file and reads at most 256 KiB (`requirements_not_a_file`,
`requirements_too_large`, `requirements_unreadable`). A per-key claim
refuses a second sync or a delete of the same venv (`env_busy`). One sync
has `SYNC_TIMEOUT_S = 900`; the app keeps one overall deadline over the
whole stream. `/run` refuses `env_not_built` when the venv has no marker,
and runs the script with the venv's interpreter.

**Run starts (R7).** `RunManager.start`, `start_script` and `resume` do the
cheap refusals, then `ensure_ready`: `ready` returns; `not_built` starts an
`install` (authored `agent_run/environment-install`, so its log is a
record) and every other run start in the project joins it (shielded);
anything else, or a user's Sync or Update, raises `environment_not_ready`
naming the action and the failed log. Two more refusals: `not_built` while
a run of the project is live (`RunManager.busy`) starts no install and
names the run, because an install removes the marker and syncs the venv
under the live scripts (no await from that check to the install's start);
and an install writes only its log, never `requirements.txt`, so pins
edited during the install stay and the start refuses with "files changed
during the install". From the return of `ensure_ready` to the run's claim
there is no await, so a Sync cannot slip in.

**Script runs.** `POST …/agents/{a}/script-runs {path, args}` →
`RunManager.start_script`: the command line is refused (`invalid_name`)
when `ConfigStore.contains_secret` finds a key in the path or an argument
(`refuse_secret_arguments`; the agent's `run_script` has the same check),
and `arguments_too_large` when the arguments pass the caps (at most 256,
each at most 4,096 characters, 65,536 in total: `refuse_oversized_arguments`
in `runtime/tools.py`, for the agent's and the Assistant's `run_script` too;
`ScriptRunBody` declares the same caps, so the route answers 422);
the path must be a `.py` resolving under `agents/<agent>/`. The run folder,
the report header and `run.json` (`kind="script"`, a `ScriptRecord`) are
written before the script starts. The script runs in the worker with the
app's script limits; the streams go to `stdout.txt` / `stderr.txt`,
redacted; `ScriptRecord` gets the exit code, `ended` (`exit`, `timeout`,
`killed`, `cancelled`, `infrastructure`), the duration and `made` (at most
200 names, `made_truncated`); the report gets one `## Script — <date>`
section. Status (R5): exit 0 `finished`; otherwise `failed`; a cancel
`cancelled`. `resume` refuses a script run. The "one live workflow run per
agent" rule does not apply to script runs: script runs and a workflow run
(an agent run or a stage run) of one agent run together. A script run is never a candidate of an Output (above).
`not_declared` lists the latest run of each kind per agent (R6).

**History.** `requirements.in` and `requirements.txt` are on the mirror's
recording surface, so a VS Code edit is a `disk_edit` entry;
`environment/logs/` is not (the watcher only refreshes on a log coming or
going). `WriteEnvironmentLog` and `DeleteEnvironmentLog` are
`NEVER_UNDOABLE`. While a sync is live, the history routes refuse undo,
redo and undo-turn with `environment_busy` when the range touches a path
under `environment/` (so `requirements.in` is never reverted under the
sync that reads it), or holds an entry of the Assistant turn that started
the sync (`EnvironmentManager.live_author`; the late pins would split the
turn into two undo steps). Other reverts pass: a user's entries are one
step each, and the Sync that a project create starts can take minutes.

**Project lifecycle (R2, R9).** `POST /projects` scaffolds the default
`requirements.in` and starts a Sync authored by the creator. Rename and
delete refuse `environment_busy` during a sync, and then call
`EnvironmentManager.forget` (best effort) for the old root.

**Known limits** (SPEC §11): a sync can build a pure-Python sdist; the
options of `requirements.in` (`--index-url`, `-r`, `file://`, VCS URLs)
are honoured; the venv is writable by uid 1000, so "agents cannot change
it" is a policy — a planted file stays until an Update; `wocai-envs` is not
backed up and its cache grows; every `environment.changed` /
`environment.line` event is authored `agent_run/environment-install`, also
for a user's Sync; with an agent run and a script run of one
agent live at once, the workspace-write attribution can name the other run
(both are records); a Sync pressed in the narrow window while a rename, a
delete or an undo is in progress is not refused (worst case an orphan
venv).

### Stage runs and Save a copy (SPEC.md §4, §5, §11) — built, Pass 8

**A stage run** (`kind: "stage"`) runs one stage of an agent's workflow in a
new run folder; the later stages do not run. A **workflow run** is a run of
kind `agent` or `stage` (`WORKFLOW_KINDS`). The human starts it with the Run
icon of a stage row (`Run stage <folder> alone`) or with "Run this stage"
in the stage pane (`inspector/StageRun.tsx`); the Assistant with
`start_run(agent, stage)`. All go to `POST
/projects/{p}/agents/{a}/stage-runs` with `{stage}`, and then to
`RunManager.start_stage`.

- **The planner** (`runtime/stage_run.py`) is pure: no I/O, no clock. The
  needed stages are the folders before the stage in the current workflow.
  `choose_source` takes the runs of the agent as read and chooses one
  source: the workflow run that holds every needed stage (`holds`: an agent
  run whose stage finished, or a stage run that copied it or ran it; a live
  run and a script run hold nothing; a run of each end status counts) with
  the latest finish time of the last needed stage (`made_at`), then the
  newest run. With no source it gives the refusal `upstream_not_produced`,
  which names the stage that must run first. It also gives the warnings: a
  newer result of a needed stage that the source does not use, a needed
  stage that declared no file, and a declared path that is not copied (a
  path that the app cannot use, a path outside the source run folder, or a
  record of the source run such as `run.json`). `check_files` checks the
  source files with the sizes that the store measured
  (`store.regular_file_sizes`): a file that is gone or is not a regular file
  gives `upstream_not_produced`; more than 256 MiB in one file or 1 GiB in
  all gives `copy_too_large`. `plan_view` makes the `StageRunPlan` of `GET
  …/stage-runs/plan?stage=`: the source, the copied stages and files, the
  size, the warnings, or the refusal. A refusal of the plan is in the body
  (200); only a missing project is a 404. The plan is redacted.
- **The start** (`start_stage`) has three steps. First `plan_stage`: all
  the checks of `_check_stage_run`, with no claim. Then `await
  ensure_ready` (the environment check). Then `_check_stage_run` again,
  with the claim: the agent is claimed and the run id made, then the
  planner runs again, with no await between. `_check_stage_run` makes
  these checks, in this order: the backend is not stopping
  (`backend_stopping`) and no sync runs (`environment_not_ready`); the
  agent and the stage exist (`not_found`, "Agent 'a' has no stage
  '25-x'"); the model (`model_not_configured`); the wiring, as for Run; no
  workflow run of the agent is live (`run_in_progress`, in the two
  directions; a live script run does not refuse); then the source rule and
  the source files with the limits. A refusal of the second check (the
  state changed during the environment check) is redacted, as the plan's
  refusal is. A refused start leaves no run folder. The folder, `run.json` with its
  `StageRunRecord` (the stage, its position and the stage count at the
  start, the source, each `CopiedStage` with the run in which it really
  ran and its finish time, `copy_done`, the counts and the warnings) and the
  report header (`report.stage_run_header`) are written, and then the route
  answers.
- **The copy** is the first step of the run's task. `CopyRunFiles` copies
  each declared path from the source run folder to the same relative path
  in the new folder. It runs in a worker thread under the project lock
  (`in_thread`; a cancel waits for the thread to end), streams each file
  (`confined.write_stream`, the read stops at the limit plus one byte),
  follows no link and copies only regular files. It checks each path and
  the limits again. It is a record of the run: one logged entry, authored by
  the run, in `NEVER_UNDOABLE`. `run.log` gets one `[warn]` line for each
  warning of the record first (only at the first start: a resume has
  `resumed_at`), before the copy. When the copy has ended, `copy_done` and
  the counts are written, and `run.log` gets `[copy] <count>, <size> from
  run <S> (<stages>)` (or `[copy] no file to copy from run <S> (…)`). Then
  `_drive` writes one `[warn]` line for each stale upstream Output, at each
  start and each resume. A count of files in a text of a stage run is
  `sizes.files_text`: "1 file", "<n> files", "no files" (the report header,
  the `[copy]` line, the history summary of the copy; the user's ruling of
  2026-10-25). With no file to copy, the header says "Copied into this
  folder: no files." and lists nothing. A failed copy ends the run `failed`
  with "The copy from run <S> failed: <detail>."; a stage run that ends with
  0 attempts gets the report line "Stage <stage> did not run. <reason>." and
  an `[end]` line.
- **The stage** then runs through `_drive` with one stage, the same loop,
  scope gate, masking and compaction as a stage of a full run. The system
  message does not change ("stage 2 of 3"), so the cache prefix is the same
  as in a full run. The first user message adds the stage-run line ("This
  is a stage run: … copied from run <S> …", or "… This is the first stage,
  so there are no earlier results."), and its prior-outputs section is
  "Produced by earlier stages (copied from run <S>)".
- **Resume** of a failed, cancelled or interrupted stage run uses the same
  folder. It copies again only when `copy_done` is false, from the recorded
  source; a source that is gone gives `not_found` ("Run <S> is gone. Start a
  new stage run."). A copied path in the record that is not in the folder
  of the run (the agent got a new name after the run, or `run.json` was
  edited) gives `name_conflict` from `runstate.source_path`, which names
  the recorded path and the folder. A stage with 0 attempts gets no `(INTERRUPTED)` section
  (this is also true for a full run that the backend stopped between two
  stages).
- **The UI.** The stage row's Run icon is disabled with its reason when the
  agent has no model or a workflow run of the agent is live; a refusal is
  a toast. The stage pane shows the plan line ("Uses the results of … from
  run <S> (finished …)", "First stage: uses only the wired inputs", or the
  refusal) and the warnings, and gets the plan again when a run of the
  agent or its `agent.json` changes. Every run list shows the `stage
  <folder>` badge; the Runs panel adds "Source: run <S>" (or "No earlier
  stage") and Resume. The Console picker names a stage run, and its
  `[copy]` and `[warn]` lines are events. The project status gives the
  stage position at the start.

**Save a copy** (`SaveCopy`, `POST /projects/{p}/copy` with `{path,
stamp}`). Each file window has the icon button "Save a copy", after Run and
before VS Code; it is disabled while the window is dirty and while its
request runs. The browser sends `stamp`, its own local date and time as
`YYYY-MM-DD-HHMM` (`windows/copyStamp.ts`); the server checks only its form
(`check_stamp`: ASCII digits, a real date and time) and reads no clock. The
copy goes into `files/` as `<stem>-<stamp><suffix>`, then `-2`, `-3` … while
the name is taken (case-folded; a link at the name counts). `fit_name` cuts
the stem so that the name keeps 255 characters and 255 bytes. The sources:
`assert_copy_source` accepts a path under `files/`, `agents/` or
`environment/` with a name below it, and refuses the rest, a temp name, a
name the app cannot use and every store-owned path with `copy_source`
(400). A link (at any component) gives `path_outside_project`; a folder, a
FIFO or a missing file gives `not_found`; a missing `files/` gives
`not_found` ("The folder files/ is missing."); more than 100 MiB gives
`file_too_large` (413). The handler runs in a worker thread under the
project lock, with the mirror update in the same thread. `Tx.copy_new`
streams into a temp file and ends with `os.link`, which never replaces a
file: a file that appears at the name takes the next name. After the link,
an inode check: a temp file that changed gives `write_conflict` (409) and no
copy stays. A file system that cannot make a hard link gives
`copy_not_supported` (507). The copy is one undoable user entry ("saved a
copy of <path> as files/<name>"); the watcher records no second entry. The
copy is "Not on canvas" in the Files panel, and a delete of the source run
does not touch it. The success toast is "Saved a copy as files/<name>.".

**The project lock and a thread.** A command with `in_thread`
(`CopyRunFiles`, `SaveCopy`) runs in a worker thread while it holds the
project lock, so the event loop and the other projects do not wait; the
commands of the same project wait. An undo, a redo or an undo-turn that
waited behind such a command is checked again under the lock
(`_fresh_revert`): when an undoable entry or a revert landed in between, it
is refused with `history_out_of_date`, also for an API call with no
`expect`. A run's records do not make it out of date, so `apply` then does
the route's guard again (`Revert.guard`, the one function that
`api/history.py` `_guard` gives): a turn, a sync or a run that started
while the revert waited refuses it with `turn_in_progress`,
`environment_busy` or `run_in_progress`, and nothing changes. The watcher's startup scan of the mirror (`store.scan_mirror`)
runs under the project lock, so it cannot read the mirror while a thread
writes it.

**Upgrade.** The export format is version 2 (`transfer_format.py`): an
export of version 1 does not import, and the user exports the project again.
An `agent.json` that still holds a `pin` key reads with no error; the next
write of the agent's settings removes the key.

### The loop is the seam Phase 3 reuses

`runtime/loop.py`'s `run_loop` takes an adapter, a message list, a `Toolset`
and a `Budget`, and returns a `LoopOutcome`. It knows nothing about the project
store, run folders, reports or the canvas; progress leaves it as `LoopEvent`s
handed to an **injected observer**. `RunManager` supplies the observer that
appends to `run.log` and emits `run.changed`. `AssistantService` (Phase 3)
runs the same function with a different `Toolset` and a different observer
instead of forking a second engine that drifts. `ModelAdapter` still has one
method, `complete`, non-streaming: CR-003 delta 3 settled that "streaming" in
SPEC §9/§15 means per-event streaming over the existing `/ws` hub (one
`assistant.changed` frame per reply, tool call and result), not token-level
streaming from the provider, so no `stream()` method was added to the adapter.

Two deliberate changes to Phase 2 code made this reuse possible, recorded here
rather than left implicit: `run_loop` gained the `text_ends_loop` flag above
(an agent stage ends only through `finish_stage`/`fail_stage`, so a bare reply
is nudged; an Assistant turn has no terminal tool and ends on a plain,
complete reply),
and `RunManager` gained `wait` (block until a run ends or a timeout passes,
what the Assistant's `wait_for_run` tool calls) alongside the live-run guard
`assert_no_live_run`, moved from the API route layer onto `RunManager` itself
so `AssistantToolset` can share the exact same guard without importing
`api/`. Neither changes what a Phase 2 agent run does.

**A reply cut at the output limit** (CR-013, 2026-10-15; the cause of
BUG-040). `run_loop` reads the response's `finish_reason`. A `length` reply
is never a final answer and its tool calls are not dispatched: only its
(redacted) text stays in `messages` (no assistant message when it has no
text), a `cut` event goes to `run.log` / `assistant.log`, and one fixed
`CUT_NOTICE` user message asks the model to continue in shorter steps. A
second cut in a row ends the loop with `LoopOutcome.status = "model_error"`
and a reason that names the adapter's `label` and `max_tokens` (both read
from the `ModelAdapter`); a stage then fails with `ended_by = "model_error"`
and an Assistant turn fails. A complete reply resets the count. The cut
call's usage is counted once, in the observer, as every call is. The
adapter's `_parse` lets an empty reply through only for a known stop reason
(`length`, `sensitive`, `model_context_window_exceeded`, `network_error`);
any other empty reply is still `bad_response`. Test connection reports a
`length`, `sensitive` or `model_context_window_exceeded` reply as
`ok=False` with the reason the loop would give (`network_error` is retried).

**The model's reasoning and the other stop reasons** (CR-014, 2026-10-16).
`_parse` keeps the provider's `reasoning_content` on `Message.reasoning`.
The loop redacts it with the same redactor as `content` before it is kept;
it lives only in the in-memory `messages` of one stage attempt or one turn
(`LoopEvent` has no field for it, so no log, report, run.json, transcript or
WebSocket frame can carry it). `_to_wire` sends it back as
`reasoning_content` on assistant messages only when the adapter's
`send_reasoning` (from the model entry, off by default) is on; the masking
estimate counts it only then, and masking never edits it. An optional
`reasoning_effort` is sent as it is. `sensitive` and
`model_context_window_exceeded` end the loop at once as `model_error` with
named reasons (with compaction on, the second one first gives a forced
compaction: see "Compaction"); `network_error` is retried inside the adapter like a server
error, and the usage of a retried attempt is not counted (as for a 5xx).

### Prompt caching and masking (SPEC.md §5) — built, Phase 8D

**Caching.** The provider's prompt cache hits only on a request that starts
with the same bytes as an earlier one, so both conversations put the fixed
text first: the stage context above (R1) and the Assistant's prompt below
(R2). No system message holds a run id, a date, a time or a counter. The
tool list keeps its fixed order (R3, not sorted); a test pins that its
serialized bytes are the same on every call. `openai_compat.py` reads
`usage.prompt_tokens_details.cached_tokens`, else
`usage.prompt_cache_hit_tokens`, else 0, and sets
`ChatResponse.cache_reported` when either field was sent (R13). The
observer sums the cached tokens with the rest (the one accumulator,
BUG-012). The stage token budget stays prompt + completion, cached tokens
included (R11). The UI (`hitRateLabel`, `CacheRate.tsx`) shows the hit
rate only when the usage is known and the cache was reported; a call with
no cache field counts as not cached, so with mixed calls the percent is a
lower bound.

**Masking.** `runtime/masking.py` is pure (no I/O, no clock, no config
store): `build_request_view(messages, state, settings, *, head, tools,
last_prompt_tokens, sent_upto, trigger, clearable)` returns the view to
send, the new `MaskState` and the `Clearing` made now (or none). `run_loop`
keeps its `messages` list unchanged, calls it before each model call with
`head = len(messages)` at the start (R7: the seeded messages are never
cleared), `sent_upto` = the number of stored messages when the previous
call was made (a count of stored messages, not the length of its view, which
a compaction makes shorter) and
`last_prompt_tokens` = that call's reported `prompt_tokens` (0 when none),
and emits a `mask` event for a clearing. The state starts empty for each
`run_loop` call — one stage attempt or one Assistant turn (R9) — and is
never written to disk. The estimate (R5), the trigger (`trigger_tokens`:
`trigger_ratio × context_window`, else `FLAT_TRIGGER_TOKENS` = 100,000,
R6), the batch minimum, `keep_recent`, "not longer than its stub is not
eligible", "only a result the model has received (index before
`sent_upto`) is eligible" (D22) and the three stub texts are in SPEC §5.
The `saved_output` stub names the saved files, which `saved_paths` reads
from the result's `stdout_path`, `stderr_path` and `log_path`; a result
with none of them is not eligible (D23). The clearable maps
are `runtime/tools.py`'s `CLEARABLE` and `assistant/tools.py`'s
`ASSISTANT_CLEARABLE` (R4). The view reads only `messages`, which the loop
redacted before it stored them (R8).

The callers read `Defaults.masking` once at the start of each stage and
each turn and convert it to `MaskingSettings` (the runtime does not import
the store's `Masking`; the store does not import the runtime); they keep it
fixed for the life of the state. `ConfigStore.context_window(label)` gives
the model entry's `context_window`, or `None` when the entry sets none or
no longer exists — then the flat trigger applies, never a failed stage.
`RunManager`'s observer writes each `mask` event as a `run.log` line and a
`MaskRecord` in `run.json`; `report.stage_section` gives one `Context
masking: cleared N tool results, about T tokens (iteration I).` line per
clearing of the attempt, also in an `(INTERRUPTED)` section. The
Assistant's observer writes the same words to `assistant.log` and shows no
chat step. Tool-call arguments (for example `write_file`'s `text`) are
never cleared; compaction (below) is what removes them from the request.

**Compaction** (SPEC.md §5, Pass 7, CR-018). Masking cannot remove the
arguments of a tool call, the assistant messages, the results of the tools
that change things, or the last `keep_recent` results. When these fill the
context, `runtime/compaction.py` replaces the older part of the attempt or
turn, in the request only, with a summary that the same model writes. The
module is pure (no I/O, no clock, no config store, no model call); the loop
sends the summary request to its own adapter, and the callers convert
`Defaults.compaction` to `CompactionSettings` with `model_dump()`, as for
masking.

- **State.** `CompactState` holds the *cut* (the stored index where the tail
  starts), the redacted summary and the number of summary calls. It only
  grows; it starts empty for each `run_loop` call, so a resumed attempt does
  not get the summary of the attempt before, and it is never on disk. The
  stored `messages` list is never changed. The request is `compose_view`:
  the head, one `user` summary message (the fixed `SUMMARY_FRAME`, an empty
  line, the summary), then the masked view from the cut. Masking skips the
  indices below `max(head, cut)`.
- **Steps and span.** A step is one assistant message and every message
  after it up to the next assistant message. `plan_span` starts the span at
  the old cut (or the end of the head) and ends it at the start of the last
  `keep_recent` steps (1 on the reactive path), so a call is never separated
  from its result and the last step is always in the tail. No span, no
  compaction.
- **Trigger.** `compaction_trigger` = the smaller of `round(trigger_ratio ×
  context_window)` and `context_window − max_tokens`; None with no
  `context_window` (or a result of 0 or less). `request_size` is the
  reported `prompt_tokens` of the last main call plus chars ÷ 4 of the
  stored messages added since (less the saving of a clearing in this step),
  or, with no reported count, the estimate of the whole composed request.
- **Order in each iteration.** Iteration and budget checks; masking; the
  composed view; then, when the compaction is on, the size is above the
  trigger, `calls < max_per_attempt` and the span is at least
  `MIN_SPAN_SHARE` (25 %) of the trigger, one summary call (`_summarize`)
  and a `compact` event; the budget check again; the main call. A summary
  call is not an iteration, but its tokens count in the spend and in the
  stage token budget. A failed summary on this path (the *proactive* path)
  does not end the loop: the main call goes on with the request as it was.
- **Summary request.** `summary_request`: `SUMMARY_PROMPT` as the system
  message, then one user message with the earlier summary (if any) and
  `render_span` (arguments cut to 2,000 characters, results to 4,000 with
  both ends kept; no reasoning). No tools; the same adapter, so the same
  `max_tokens` and `reasoning_effort`. `summary_failure` gives the failure
  code: `cut` (a reply cut at the output limit), `stopped`, `empty`,
  `too_long` (the summary is over half of the span), or
  `model_error:<kind>` (a `ModelError` after the adapter's retries; its
  message is not kept). A done reply is redacted before it is checked,
  kept, logged or returned; its reasoning and tool calls are dropped. Each
  call, done or failed, counts toward the cap.
- **Reactive path.** When the provider refuses a request as too large
  (`model_context_window_exceeded`) and compaction is on, the refused reply
  is not stored (its usage counts) and the loop checks, in this order: a
  refusal again after a done forced compaction with no other reply between
  (the loop resets that flag at any reply that `stop_reason` does not stop,
  a reply cut at the output limit too); the cap; the budget (then
  `budget_exhausted`); a span with the last step only (none: "nothing").
  Then one forced summary call in the same iteration, and the main call
  again in the next one; a failed forced summary ends the loop. After a done
  forced compaction `last_prompt_tokens` is 0, so the next estimate is of the
  whole new request. This works with no `context_window`. With compaction
  off, the refusal ends the loop at once and its advice also names the
  Compaction switch (`stop_reason(..., compaction_off=True)`).
- **End reasons.** `end_reason` gives the four texts (`cap`: "Compaction was
  tried N times in this attempt, the limit"; `again`; `failed`; `nothing`)
  for a stage or, with `unit="turn"`, for an Assistant turn. All name the
  model's label and its `context_window` (or "no context_window is set").
- **Records.** `LoopEvent` has `kind="compact"` with `compaction` (the
  `CompactionRecord`) and `summary` (the redacted text, for the log only).
  `RunManager`'s observer appends a `[compact]` line to `run.log`, with the
  summary under it as `    summary | …` continuation lines (at most 16,000
  characters, `report.summary_lines`), adds the spend through its one
  accumulator (`add_spend`), appends a `StageCompaction` to `run.json`, and
  `report.stage_section` gives one `Context compaction: N messages replaced
  by a summary of about T tokens (iteration I; the summary call: …).` line
  for each compaction of the attempt after the masking lines, or `Context
  compaction failed at iteration I: <words>.` with `The stage continued
  without it.` (proactive) or `The stage ended.` (reactive). A failed call
  with no spend (a `ModelError`) adds nothing and leaves the spend known.
- **Assistant.** The same engine with `unit="turn"`: the service reads the
  settings at the start of each turn and uses the Assistant model's
  `context_window`. A `compact` event is a live `Step` of kind `compact`
  (`Context compacted: N messages → summary of about T tokens`, or
  `Context compaction failed: <words>` as an error), a `TurnRecord.compactions`
  entry, a line in `assistant.log` with the summary under it, and one line
  in the turn's `transcript.md` section (`compaction_summary_line`). A
  summary call never sets `context_tokens`, so the context meter keeps the
  size of the last main request.
- **Settings.** `Defaults.compaction` (below). Compaction works on redacted
  text only, and the summary text is written only to `run.log` and
  `assistant.log`.

### The Assistant (SPEC.md §6) — built, Phase 3; revised, Phase 6

`wocai/assistant/` uses the same loop engine (`run_loop`) with a different
toolset, `AssistantToolset` (`assistant/tools.py`): canvas tools (`get_canvas`,
`add_node`, `update_node`, `remove_node`, `connect`, `disconnect`,
`move_node`), authoring tools (read/write any project file except the three
runtime-owned run files and `agent.json`, SPEC §6 delta 2), the two memory
tools (`remember`, `forget` — TASK-048, below), and run tools
(`start_run`, `resume_run`, `wait_for_run`, `get_run_status`, reading reports,
logs and outputs), and, since Phase 8C, `run_script` (start a script run
and wait: the exit code, how it ended, the last 4,000 characters of each
stream, the paths of the streams and of the files it made) and
`sync_environment` (Sync or Update and wait: the state, the last 4,000
characters of the log, the log path and a one-line pins diff) — eighteen
tools total. The Assistant edits `requirements.in` with `write_file`; it
may not write `requirements.txt` or `environment/logs/` (`store_owned`).
The prompt teaches the loop edit `.in` → `sync_environment` →
`run_script` → read → fix, and one full agent run at the end. `add_node` never
creates an Output and `connect` never draws an Agent → Output edge (an
Output is a template entry, not a canvas node), and `update_node`'s
agent-settings branch carries `outputs` — the Assistant declares an output the same partial way a `PATCH .../settings`
does, never through `add_node`. Every mutating tool applies the same
`Command`s the HTTP routes apply, through `ProjectStore.apply`, authored
`Author(kind="assistant", id=<turn-id>)` — one turn, one author id, which is
Phase 4's transaction key. `assistant/prompt.py`'s `build_turn_context`
builds a fixed system message (identity, five object types as canvas nodes
plus the Workflow rendered inside its agent, the house style inherited from
Req_Extractor, the three edge types, the output template and how to declare
one — keeping each stage's "Done when" naming exactly the template's file
names, and leaving an agent's budgets unset unless the user asks — stage
outputs, the Files panel's two marks (`not_on_canvas`, `not_declared`), the working agreement, the configured
models, then the two memory files (the user's app-wide file from `UserConfigStore`) — no id, no time, no canvas snapshot), then the
kept window of earlier turns as plain text, then the current user message,
which opens with the project snapshot from `get_canvas` and attachment
names (Phase 8D R2, so the provider's prompt cache can hit on the system
message and the earlier turns' shared prefix). The earlier-turn window
slides in batches (`kept_prior_turns`): it holds every earlier turn up to
`PRIOR_TURNS_MAX` (30); past that, the kept turns start at a fixed earlier
turn that moves only every ten turns (21 to 29 kept for 31 to 39 earlier
turns, then 20 to 29 for each next ten, `PRIOR_TURNS_KEEP` being 20), so
the kept turns and the prompt's shared prefix change only at a drop, not
on every turn. Each turn runs the masking view and compaction (above) with
their own states, the settings read at the turn's start, and the triggers from
the Assistant model's `context_window`; a `TurnRecord` keeps
`cache_reported` beside its usage, and the turn footer shows the hit rate.

`assistant/service.py`'s `AssistantService` runs one turn as a background
task, the same shape as `RunManager`: `start` registers the live turn
**before** it notifies (TASK-050 fix: closes a gap where a `GET` landing in
that instant read the turn as `interrupted`), an observer records every
`LoopEvent` into `assistant.log` and a live `TurnView` broadcast as
`assistant.changed`, and a supervisor task makes the final record say
something true however the inner task ends (finished, failed, cancelled or
interrupted). `assistant/changelog.py`'s `summarize` turns the turn's
`Change` list into the one compact line the panel and `transcript.md` show.
`wocai/store/transcript.py` holds the turn shapes (`TurnRecord`, `TurnView`,
`Change`, `Step`) and the `## Turn <n>` section format;
`TurnRecord.messages: list[str]` persists every assistant reply of a turn,
full length, as each one happens (TASK-050) — not only the final reply — so
a failed, stopped, cancelled or interrupted turn still shows what the
Assistant said, in the panel during and after the turn, after a reload, and
in `transcript.md`. `RecordAssistantTurn` and `AppendAssistantLog` in
`store/commands/files.py` write `transcript.md` / `transcript.jsonl` /
`assistant.log`, store-owned.

`api/assistant.py` exposes `GET /projects/{id}/assistant/turns` (paged:
`before`/`limit`, default and max 50, newest page first, oldest first within
it, plus `has_more` — TASK-050; `ProjectStore.list_turns_page` reads
`transcript.jsonl` backwards in blocks and stops once the page is known,
so opening the chat does not parse the whole transcript; lines are split on
LF only, since a record's JSON may hold an unescaped U+2028, and a line that
is not UTF-8 or does not parse is skipped — `transcript.parse_turn_line`),
`POST` on the same path (body gains
`attachments: string[]`, project-relative paths validated inside the
project and already existing, capped at `ATTACHMENTS_CAP` = 20 — TASK-053),
and `POST …/turns/{turn_id}/cancel`. An attachment is named in the turn's
user message and replayed the same way in later turns' prior context; the
v1 adapter is text-only, so an attached image is named, never seen (TASK-062
tracks giving it vision). The frontend's `frontend/src/assistant/`
(`AssistantPanel.tsx`, `Composer.tsx`, `TurnItem.tsx`, `Markdown.tsx`,
`ToolCard.tsx`, `AttachmentChip.tsx`, `Greeting.tsx`) and
`store/assistantStore.ts` render the docked chat panel — replies as Markdown,
tool calls as collapsed cards, auto-scroll to the newest turn unless the user
scrolled up, a "Load older" page fetch at the top — fed by `assistant.changed`
over the same WebSocket canvas and run events use. Since Phase 9 the
Assistant's model is the user's setting (`UserSettings.assistant_model`,
`PATCH /me/settings`; the message box's model picker, Setup and Settings →
Assistant set it) and `AssistantService.start` reads it for the current
author; with none chosen the chat panel says so and offers the Settings
button rather than the route guessing a model. Each `TurnRecord` carries the
`model` it ran on and the `context_tokens` of its last request, which the
context meter reads.

### History (SPEC.md §7) — built, Phase 4

**The log.** `store/history.py` holds the shapes and the three stores under
`history/`: `LogFile` (append, read, rewrite for pruning), `BlobStore`
(content-addressed, `put`/`get`/`has`/`collect`; `path` is the one gate —
a blob id that is not a sha raises `history_unavailable`, and a log line or
mirror entry carrying one is dropped on read, since `history/` is a folder
a human can edit) and `HistoryIndex` — the
in-memory entries per project, loaded once and appended under the lock, with
`derive` computing the `Cursor` (`undo`: the newest live, reversible entry;
`redo`: the newest undo not yet redone and not superseded by a later
mutation). There is no cursor file; the cursor is a function of the log.
`UNDOABLE_KINDS = {user, assistant, disk_edit}`: a run's entries are on
record and never captured (invariant 7). `undone_ids` marks entries a
`Revert` has reversed so the panel strikes them through.

**Phase 5 hardened the log as input.** `history/` is a folder a human can
edit, so everything read from it is validated at load and a bad line or
entry is dropped, never repaired: `FileOp.path`/`.to` normalized,
`CanvasOp` sides validated as `Node`/`Edge`, mirror keys normalized, a line
over 1 MiB skipped without being kept in memory (BUG-019). The revert's
dry run refuses any op on a store-owned path (`history_unavailable`), so a
crafted line cannot make an undo write into `assistant/` or `history/`;
the one exemption is a `dir` op on exactly `assistant` (the empty folder a
first memory write creates). A command that raises after `Tx` has written
leaves a **partial entry** (`failed` set, ops from `tx.ops`, no canvas ops)
so the log never lags disk; one undo is the rollback (BUG-014, CR-005 delta
11). A `ReconcileDiskChange` that changed a parsable `canvas.json` records
node-level canvas ops and is reverted through them, so a later canvas
command does not block it (BUG-022). A `disk_edit` entry records
`during_runs`, the runs live when it was recorded (BUG-020, delta 12). One
entry shape (`entry_view`) reaches the client from `GET /history`, the
`history.changed` frame and the revert responses (BUG-018), and `GET
/history/turns/{turn_id}` answers what "Undo this turn" would revert from
the server's own range (BUG-021).

**Revert.** One command, `Revert(entries, later, force, redo)`, handled in
`store/revert.py` and applied through the same `apply` as everything else, so
an undo is an entry with `undo_of` and redo is the revert of that entry. The
dry run walks the ops in the order the apply pass will, on a small simulated
view of disk and canvas (`_View`, plus a deep copy of the canvas), and
collects `Conflict`s: a file whose bytes are not what the entry left
(attributed to the later entry whose write produced them, or to "a change
on disk the history has not recorded yet"), a folder that still holds
files, a node whose path moved on, an endpoint that is gone. A missing blob
is not a conflict but `history_unavailable`. With `force`, the conflicting
targets are skipped and recorded in the new entry's `skipped`. A
`canvas.json` write with no canvas ops whose earlier graph equals the graph
the revert sees — a hand edit that changed only whitespace, key order or
the order of the node and edge arrays — is skipped with a note in
`skipped` rather than compared by bytes (`_formatting_only`, BUG-026); a
graph changed outside the log still differs and fails closed. The dry run
applies a whole-file restore to its simulated graph as the apply pass
will, so both passes agree. Undoing an
agent's creation while its `runs/` holds runs is refused; `DeleteRun` is the
escape hatch.

**Turns.** `ProjectStore.turn_range` finds the turn's own entries (author
`assistant/<turn-id>`) and selects the range from the first of them — every
live reversible entry to the head; `undo_turn` reverts it as one `Revert`
covering the turn and every undoable change after it, so history stays
linear (CR-004 delta 5), and the route guards that whole range against a
live run. The transcript is a record, not part of the
transaction. A turn is on disk as `running` from its start; `list_turns`
keeps the last line per turn and reads a `running` record with no live task
as `interrupted`, so an interrupted turn has an item and an undo button.

**The watcher.** `store/watcher.py` runs one `watchfiles.awatch` over the
projects root (started in `main.py`'s lifespan after `reconcile_all`, the
startup scan). Store-owned folders, temp names and modifications under
`runs/` never reach the handler; a folder event expands to the files below
it. The author is `disk_edit/watcher`, `disk_edit/startup`, or — for a
workspace path whose agent has a live run — that run, so a run's late
write is never captured as a user edit; a run also reconciles its own
workspace when it ends. `store/mirror.py` keeps the last-known sha, size
and mtime of every file on the recording surface in `history/mirror.json`
and its bytes (up to 1 MiB) in the blob store — that is what gives a disk
edit its before-content. The first-ever scan of a project records what it
finds as present but not reversible. On a bind mount that delivers no
events, `WOCAI_WATCH_FORCE_POLLING=1` polls every `WOCAI_WATCH_POLL_MS`
(2000) — the Windows case, set in `docker-compose.dev.yml`.

**Caps and pruning.** Four `Defaults` fields in `app.json`, shown read-only
in Settings, edited in `app.json`: `history_max_entries` (2000),
`history_max_bytes` (256 MiB of entry-referenced blobs),
`history_blob_cap_bytes` (8 MiB per captured file; above it the entry is
recorded but not reversible, with the reason), and
`history_mirror_cap_bytes` (1 MiB per mirrored file). `HistoryIndex.prune`
runs after an `apply` that crosses a cap, drops the oldest entries, rewrites
the log and collects the blobs nothing references any more — the mirror's
current copies are kept. The copies the mirror superseded (a file re-read
after an uncaptured write) are collected on their own count, every 200,
without touching the entries.

**`PlaceFile`.** A node for a file that is already on disk, typed by location
(`files/` → Input, a script home → Script, anything else refused); a path
inside a run folder is refused (D5, Phase 6 — a run's own file has no node of
its own, so the Files panel offers "Promote to output template" for it
instead). `POST /projects/{id}/nodes` is what a Files-panel tile dropped on
the canvas calls.

**The API and the panel.** `api/history.py`: `GET /history` (entries newest
first, capped at 200, each with a derived `state` and without the engine's
hashes, plus the cursor), `POST /history/undo`, `/redo` (with `expect` to
pin the entry a button was drawn for, and `force`) and `/undo-turn`. Each
mutating route refuses while the Assistant is live or a touched agent is
running. The frontend's `historyStore` is fed by `history.changed` and
re-fetched on every socket open; `HistoryControls` carries the buttons and
the Ctrl/Cmd-Z family; `HistoryPanel` the list, its author badge naming the
agent and run id since BUG-028 (`during_runs` holds `agent/run-id` strings,
`RunManager.live_run_ids`, fixed in TASK-055); `ConflictDialog` the 409
with "Undo the rest anyway?"; `TurnItem` the per-turn undo, saying how many
later changes go with it.

### Model manager (SPEC.md §8)

`store/config.py` owns the app-level registry on `/data/config` — never inside
a project. A `ModelEntry` is label, base URL, model name, sampling defaults,
and exactly one key source: an inline `api_key` **or** an `api_key_file` naming
a file beside `models.json` (SPEC §8, amended 2026-09-03; it means a key
already on disk is never copied into a second place). The frontend only ever
sees `ModelView`, which carries `key_set` and `key_file` — no key, and
deliberately no last-4 hint either, since a value the UI never receives is a
value the UI can never leak. Because `ModelView` shows `base_url` verbatim,
`_validate_base_url` refuses one with a query, a fragment or user-info (the
places a provider's `?key=` or a `user:token@` would sit), a scheme other
than http/https, no host, or one `urlsplit` cannot parse —
`invalid_base_url`, whose message never echoes the URL (BUG-025).

`ConfigStore` is **deliberately not routed through `ProjectStore.apply`**, and
that is a design constraint rather than an omission: `apply` writes inside a
project root, broadcasts a canvas event, and appends a history entry with
before-content blobs. Routing an API key through it would
write the key into `history/` inside a portable project folder. Keeping config
out of `apply` makes that impossible by construction rather than by remembering
not to. `ConfigStore.resolve_key` is the one place a secret is read, and it
reuses the store's own resolver so a symlink planted in `config/` cannot point
at a file outside it.

`models/types.py` holds the provider contract — `Message`, `ToolSpec`,
`ToolCall` (raw JSON arguments, unparsed on purpose so a malformed call is a
recoverable tool error rather than a crash inside the adapter), `Usage`,
`ChatResponse` and `ModelError` with five causes (`auth`, `rate_limited`,
`server`, `unreachable`, `bad_response`) — and the `ModelAdapter` Protocol:
one method, `complete`, non-streaming in v1, and three read-only properties,
`label`, `max_tokens` and `send_reasoning`, so a native Anthropic adapter is a
new class implementing it and nothing in `runtime/` changes.

`models/openai_compat.py` is the single v1 adapter (GLM/z.AI, OpenAI,
OpenRouter, Mistral, Copilot-style endpoints, local Ollama and LM Studio), with
bounded retry and backoff on 429/5xx and auth failures surfaced immediately.
`models/manager.py` turns a label into an adapter — built fresh per call, so a
rotated key or an edited base URL takes effect on the next run rather than
after a restart — owns the process's one `httpx.AsyncClient`, and implements
the connection test.

Token usage is metered per stage and per run into `run.json`. `ChatResponse`
carries `usage_reported`, so a provider that sends no usage block (Ollama, LM
Studio) makes the run report say the spend is unknown rather than a confident
zero, and the token budget is not enforced against numbers nobody has.
Since Phase 8D, `Usage.cached_tokens` and `ChatResponse.cache_reported`
carry the provider's cached-token count (see "Prompt caching and masking"),
and a `ModelEntry` has an optional `context_window` (at least 1024; a PATCH
with an explicit `null` clears it) that sets the masking trigger. Since Phase 9
it also has optional `prices` (USD per million tokens: input, cached input,
output; finite and not negative): the frontend calculates a cost from them
when it shows one, and nothing stores a cost. Since 2026-10-16 (CR-014) it
also has `send_reasoning` (off by default) and an optional `reasoning_effort`
(one lowercase word, `^[a-z]{1,16}$`; an explicit `null` clears it).
`Defaults.masking` (`enabled`, `trigger_ratio` 0.6 in (0, 0.95],
`keep_recent` 5 ≥ 1, `min_clear_tokens` 20000 ≥ 0) is an `app.json`
field with pydantic defaults, so an `app.json` without it loads them.
`Defaults.compaction` (Pass 7: `enabled` true, `trigger_ratio` 0.8 in (0,
0.95], `keep_recent` 4 ≥ 1, `max_per_attempt` 3 in 1–20) works the same way.
The rule that `compaction.trigger_ratio` is at least `masking.trigger_ratio`
is checked only at save, by `PUT /config/app` (`Defaults.compaction_conflict`,
answered as a 422 that names `compaction.trigger_ratio`): an `app.json` that
breaks it still loads, so Settings can open on it and show the problem. The
frontend's `toError` takes the first `msg` of such a 422 as the message of
the `ApiError`, so a toast shows the rule and not "Unprocessable Entity".

### Errors (SPEC.md §12)

`main.py` maps error codes to HTTP status at the one envelope boundary; a code
missing from that table would silently become a 400, so each is added by the
task that first raises it. Phase 1's codes: `path_outside_project` (400),
`invalid_name` (400), `store_owned` (400), `not_found` (404), `name_conflict`
(409), `invalid_edge` (409). Phase 2 added six:

| Code | Status | Raised when |
|---|---|---|
| `out_of_scope` | 403 | an agent tool asked for a path outside its read, write or execute scope (`runtime/scope.py`) |
| `model_not_configured` | 409 | a run was started for an agent whose `agent.json` names no model (a label that is set but not in the registry is a plain `not_found`) |
| `model_in_use` | 409 | deleting a model entry that agents still reference — `detail` names them |
| `run_in_progress` | 409 | a second run, a resume, a delete, or a structural edit while a workflow run of that agent (an agent run or a stage run, Pass 8) is live |
| `upstream_not_produced` | 409 | wiring names an upstream Output that cannot yet be resolved to a produced file, or the agent has no stages; a stage run has no source run, or a declared source file is gone (Pass 8) |
| `model_unreachable` | 502 | a connection test reached the boundary with a `ModelError`; its kind goes in `detail` |

Phase 3 added one: `turn_in_progress` (409) — a second turn was posted while
the project's live turn (there is at most one per project) is still running;
`model_not_configured` (409) is now also raised by `AssistantService.start`
when the user's `assistant_model` is unset, the same code an agent run with
no model uses.

Phase 4 added five, all 409: `nothing_to_undo` and `nothing_to_redo` (the
cursor has no entry that way), `history_conflict` (the dry run found
something changed since — `detail` is a JSON list of `{target, why, by}`),
`history_out_of_date` (the `expect` the client pinned is no longer the
cursor's entry) and `history_unavailable` (a blob the entry promised is no
longer in `history/blobs/` — pruned, or a folder copied without it).

One more: `write_conflict` (409) — a `PUT /file` carried `base_sha` and the
file's current hash does not match it (D8a's stale-save guard); nothing is
written and no history entry is made.

Phase 8C added three: `environment_busy` (409) — a Sync while a run or a
sync is live, a second Sync, a run start during a user's Sync, and a
project rename or delete, an undo, a redo or an undo-turn while a sync
runs; `environment_not_ready` (409) — a run start that finds the
environment `missing`, `stale`, `failed` or being synced, or whose install
failed (the message names the action and the log); `worker_unavailable`
(503) — the environment state needs the worker, and it does not answer.

Phase 7 added two: `invalid_base_url` (400) — a model entry's `base_url`
carries a query, a fragment or user-info, or is not an http(s) URL with a
host (BUG-025) — and `backend_stopping` (503) — a run was started or
resumed after `RunManager.stop` began (BUG-027). `file_too_large` (413),
which `GET /raw` raises past its bound, is now also the code with which
both `read_file` tools refuse a file over 50 MB.

`main.py` also translates a small set of `OSError` errnos onto the existing
codes, because a project folder is a bind mount a human is invited to edit.

Pass 4 (TASK-080, CR-015) added two: `project_not_found` (404) — the project
id names no project folder (`project_root`, and a project rename or delete);
a missing path inside a project stays `not_found`, and the frontend reads
only `not_found` as "this path is missing" — and `request_too_large` (413)
— `RequestSizeGuard` refused the body (see the security notes).
`turn_in_progress` (409) is now also the answer to a project rename or
delete while the project's Assistant turn is live.
Pass 5 (TASK-083, CR-016) added seven, in `main.py`'s `_STATUS_FOR_CODE`:

| Code | Status | Raised when |
|---|---|---|
| `export_refused` | 409 | an export cannot be made, or could not be imported again: a file holds a configured key; a requirements file holds a URL with a user name or a password; `canvas.json` or an `agent.json` is not valid; two names are equal after NFC and case folding; a path is deeper than 32 levels or longer than 1,024 bytes; a requirements file is over 256 KiB or not UTF-8; the files total more than 1 GiB, a file is larger than 256 MiB, or the zip is larger than the import route's body limit (CR-017); there are more than 50,000 files and folders; the project id gives no slug with a letter or a digit (`root_refusal`, ruling R9); or the model settings cannot be read, are not UTF-8 or are not valid (the key scan fails closed). The message names the file, never the key |
| `export_busy` | 409 | an export of the project is in progress (its file streams), or two exports wait in the app |
| `export_no_space` | 507 | the export area has less free space than the plan needs |
| `import_refused` | 400 | the upload is not a Wocai export: not a zip, a damaged or spanned directory, a refused entry (named), a format version the app does not know, or a content that fails the rules. One error names the first problem. Nothing is written |
| `import_busy` | 409 | another project import runs |
| `import_blocked` | 409 | the state of the projects folder stops the import: no permission to write in `.wocai-staging`, a name that was already there, or a staging folder that another program replaced |
| `import_no_space` | 507 | the disk is full while the import writes (ENOSPC, EDQUOT) |

An import can also give older codes: `import_too_many` and `import_too_large`
(413) for the file and size limits, `name_conflict` (409) when a folder
appeared at the new id during the final move, and `path_outside_project` when
`.wocai-staging` is a link or a file. A project id with a leading dot gives
`invalid_name`.

Pass 8 (TASK-069, CR-019) added three, in `_STATUS_FOR_CODE`:

| Code | Status | Raised when |
|---|---|---|
| `copy_too_large` | 413 | the results that a stage run copies are more than 256 MiB in one file or 1 GiB in all |
| `copy_source` | 400 | Save a copy got a source that it does not accept: not under `files/`, `agents/` or `environment/`, a store-owned path, a temp name, or a name the app cannot use |
| `copy_not_supported` | 507 | the file system of `files/` cannot make the hard link at the end of a Save a copy |

Save a copy also gives older codes: `write_conflict` (409) when its temp file
changed before the link, `file_too_large` (413) above 100 MiB,
`path_outside_project` for a link, `not_found` for a folder, a special file,
a missing file or a missing `files/`, and 422 for a stamp of the wrong form.
A path over 4096 bytes in UTF-8 gives `invalid_name` everywhere
(`normalize_relpath`, before the parse).

Anything else — EACCES, EIO, ENOSPC — is left to surface as a 500: that
boundary translates, it does not swallow. Paths in messages are named relative
to the projects root, never absolutely.

### WebSocket events

`/ws?project=<id>` carries `{type, seq, payload, author}` frames from `hub.py`,
after validating the project id and before accepting the socket. Types:
`canvas.changed` (the whole project view), `file.changed` (one path),
`project.deleted`, Phase 2's **`run.changed`** — the whole `RunView`, not a
delta, authored `{"kind": "agent_run", "id": <run-id>}`. It carries the same
shape `GET …/runs/<id>` returns, produced by the same `run_view` function, so
the frontend keeps one reader rather than two and a client that reconnects
mid-run replaces rather than reconciles. The server is authoritative on resync.

Phase 3 added **`assistant.changed`** — the whole `TurnView` (record fields
plus the live `steps` list), authored `{"kind": "assistant", "id": <turn-id>}`,
emitted once per `LoopEvent` (`AssistantService._notify`) so the panel shows
each reply, tool call and result as it happens without token-level streaming
(CR-003 delta 3). Every mutation the turn makes also raises the normal
`canvas.changed` / `file.changed` frames, authored by the same turn id — a
subscriber sees the graph change and the narration of why on the same socket.

Phase 4 added **`history.changed`** — `{entry, cursor}` after every logged
mutation, authored by whoever made it (an undo is authored by the user who
pressed it, not by the turn it reverses). A disk edit the watcher records
raises `file.changed`, `canvas.changed` when a path appeared or vanished,
and `history.changed`, authored `disk_edit`.

Phase 9 added a second kind of topic. `/ws` with no `project` follows the
user's own topic, `user:<author id>` (`hub.user_topic`; a client cannot name
it, because `user:` is no project id), and carries **`project.status`** —
`{project, status, changed_at}` — whenever a run, a turn or a resume changes
what a project's status line says (`main.notify_project_status`, fed by
`RunManager.held_run_keys` and `AssistantService.live_projects`). A failure
of that side channel is logged and never fails the run or the turn. The
project list (`GET /projects`) carries the same `status` and `changed_at`.
`AssistantService.has_live_turn` is the one answer to "does this project
have a live turn": true from the top of `start` (the slot is claimed before
the first await) until `_finish` has written the terminal record. The
status line, the undo guard and the project rename and delete guard
(`turn_in_progress`) all read it; the service's `on_status` hook pushes
`project.status` at a turn's start and after its slot is released.
`changed_at` comes from the loaded history index,
or else from `LogFile.newest_at()`, which reads the end of the log only (64
KiB first, doubled up to one line's cap) and falls back to the whole log
when no line there parses.

Phase 8C added **`environment.changed`** (payload `EnvironmentView`, at a
sync's start and at its end) and **`environment.line`**
(payload `{line}`, one redacted uv log line of the live sync). Both are
authored `agent_run/environment-install`, also for a user's Sync (a known
cosmetic limit). `run.changed` carries script runs too (`RunView.kind`,
`RunView.script`).

---

## Invariants

These are the load-bearing rules. Full statements live in
`.claude/rules/rules.md`.

1. **State is files.** If a file exists, the work it represents is done.
2. **One write path.** UI, inspector, agent tools, the Assistant's tools, the
   watcher and undo itself all mutate through the same API into
   `ProjectStore.apply`, each carrying an author. The three handler tables are
   three shapes of handler behind that one entry point, not three entry
   points; inside the store, `Tx` is the one write surface the handlers use,
   so the history entry is a by-product of the write rather than a second
   thing to remember.
   One import (Pass 5) is the only write before `apply`: it fills a staging
   folder that no project, no route and no other command can see, and the
   move of that folder to the new project id is the command `ImportProject`
   through `apply`.
3. **The project store is the only component that touches disk** — the seam for
   the future database backend. Two sanctioned exceptions, both narrow: the
   script worker (`wocai.worker`, a separate container reached over a Unix
   socket, Phase 8B) spawns a child process whose cwd is a run folder the
   store already created, and binds its own socket — it opens no project file
   of its own and never sees `/data/config`; since Phase 8C it also writes
   under `/data/envs/` (the venvs and the uv cache), never into a project —
   the app writes `requirements.txt` and the logs from what the worker
   returns; and `store/config.py` owns
   `/data/config`, which is outside every project. One more sanctioned reader
   since Phase 5:
   `api/static.py` serves the built frontend from the image's own files
   (`/app/static`) — a read of the image, not of project or config state
   (CR-005 delta 1).
4. **Path confinement.** Every path resolved and validated inside the owning
   project, and inside the agent's scope for agent tools — resolved-path
   containment, not string matching. Fail closed. Known limit, accepted
   (BUG-005): a hard link a script creates inside a workspace resolves to a
   path that really is inside it, so it widens an agent's read reach within
   its own project; the fix is the SPEC §16 per-script sandbox.
5. **No secrets in projects.** Keys live in `config/`, never reach the frontend,
   and cannot reach a project folder because config never goes through `apply`.
   The Assistant's memory files are text the model or the user writes, so
   `ConfigStore.contains_secret` guards every writer of them (the tools,
   `PUT /file`, `PUT /me/memory`), the Assistant refuses to start while
   a memory file holds a configured key, and a chat message holding one is
   refused before it is recorded. Config files are written mode 0600.
   Redaction (`ConfigStore.redactor()`, resolved once per run in
   `RunManager._drive` and once per Assistant turn) replaces every
   configured key with `[redacted]`, and a start of a key of 8 or more
   characters at the very end of a text (a key an output cap cut). A text
   is redacted whole before it is cut: `read_file` redacts the whole file
   before it takes a window, `run_script` each stream (the worker's notes
   split off) before `SCRIPT_OUTPUT_IN_RESULT`. Stored reasons — a stage's
   and a run's reason, a turn's error text, the report sections — go
   through the same redactor before `run.json`, `run-report.md` or the
   transcript holds them. `resolve_key` refuses a key shorter than 16
   characters from any source (inline, key file, hand-edited
   `models.json`), so no short key is used or given to the redactor.
6. **The canvas never lies.** A node's status is tri-valued — `ok`,
   `missing` (a backing file that was expected is gone), or `placeholder`
   (SPEC §2: an Output docked before any run has produced it, legitimately
   not on disk yet, never treated as an error) — computed fresh from disk on
   every read
   (`wocai/store/store.py`'s `_status_for`), never cached into `canvas.json`.
   The server is authoritative. A Stage's status is derived from its `rules.md`
   rather than its folder (BUG-002, fixed); its `path` stays the folder because
   rename and reorder operate on it. Reconcile by re-pointing a node back to
   its own path works, including when the node owns a child such as an attached
   script (BUG-001, fixed). Phase 2 extends the same rule to runs: `read_run`
   reports a stale `running` as `interrupted` at read time and never writes the
   correction back, and files a run produced but did not declare surface in the
   Files panel as "Not declared" rather than vanishing from the app while
   sitting on disk.
7. **Undoability follows the author, not the location** — enforced in code.
   `UNDOABLE_KINDS = {user, assistant, disk_edit}`; every write a run makes is
   authored `Author(kind="agent_run", id=<run-id>)` — not the user who
   pressed Run — and is recorded but never captured and never reversible. A
   user's, the Assistant's or an editor's edit is undoable wherever it
   landed. Every write the Assistant makes in one turn is authored
   `Author(kind="assistant", id=<turn-id>)` — one turn, one id — and that is
   the filter `undo_turn` groups on. An undo whose target has since been
   changed by something not undoable is refused and names the change; it is
   never forced silently.
8. **Fail loudly, but only when the loop cannot continue.** Crashing scripts are
   tool results. A run ends on `fail_stage`, an exhausted budget or iteration
   limit, infrastructure breakage, cancellation, or interruption.
9. **Reports are the trail.** Every stage attempt appends its own section to
   `run-report.md`, truthfully. A resumed stage adds a second section rather
   than replacing the first, so the trail shows what actually happened rather
   than only how it ended; its closing line gives that attempt's own figures
   and the stage total separately.

## Trust boundaries

- **Browser ↔ API** — localhost only in v1; the auth middleware slot is present
  but inert, every route carrying an author identity defaulting to "local user"
  (`api/deps.py`'s `current_author`). Since Phase 5's audit (I-1):
  `TrustedHostMiddleware` refuses a `Host` that is not loopback or in
  `WOCAI_ALLOWED_HOSTS` (DNS rebinding could otherwise make a web page a
  same-origin client and send a configured key to an attacker's host
  through the test-connection route), and `api/guard.py`'s `OriginGuard`
  refuses a mutating request or a `/ws` upgrade whose `Origin` is not
  loopback or allowed (`403 forbidden_origin`; a request with no `Origin`
  passes). `/ws` validates its `project` parameter and the origin before
  accepting the socket. In production the built UI is served by the same
  process (`api/static.py`), so the browser's origin is the app's own.
- **API ↔ filesystem** — `store/paths.py` is the enforcement point for all
  user- and LLM-supplied paths; `runtime/scope.py` adds the per-agent gate on
  top of it, reusing the same resolver so there is one confinement
  implementation in the codebase, not two. The check is by name; the disk
  access after it is not. Scripts in the worker change the project folders
  while the store works on them, so a script can put a symlink on a path
  after the check (security C1, Phase 8B final review). Every store read and
  write of a project path therefore goes through `store/confined.py`: it
  opens the project folder as a descriptor and each component relative to
  the one before it with `O_NOFOLLOW`, requires a regular file for a read
  (`fstat`), writes a temp file in the verified parent and renames it onto
  the name relative to the same descriptor, and deletes, renames and makes
  folders the same way. A symlink at any component is refused with
  `path_outside_project` — also a link that stays inside the project. The
  mirror's refresh and the history blob capture read through it too, and
  history/ itself (blobs, log, mirror) is reached the same way.
- **API ↔ browser, serving raw bytes (Phase 6, TASK-056).** `GET
  /projects/{p}/raw` is the one route that hands the browser a file's raw
  bytes rather than JSON. It reads through `ProjectStore.read_bytes` like
  every other read (never `open()` in `api/`), sniffs the content instead of
  trusting the extension, and serves only `image/png|jpeg|gif|webp`;
  everything else is refused. `X-Content-Type-Options: nosniff` and
  `Content-Security-Policy: sandbox` stop a served image from ever being
  interpreted as HTML or script, `Cross-Origin-Resource-Policy: same-site`
  stops another origin from embedding it, and the read is bounded (20 MB)
  before and during the copy so a huge file cannot exhaust memory. SVG and
  HTML are never served from the app's own origin through this route.
  Security-reviewed as part of TASK-056.
- **API ↔ filesystem, import, move and listing (Phase 9).** An import
  writes only into `assert_import_target`'s folders (`files/`, an agent's
  `workspace/` and `workflow/`, and their sub-folders) and reads another
  project only through `assert_import_source` (`files/`, `workspace/`, run
  folders but no `run.json`); a link in a source is refused, and every name
  and path is checked before the first write. The caps (100 MiB a file, 256
  MiB and 1,000 files an import) apply while the upload is read.
  `MoveFile` refuses a path that another node owns. Listing, index and range
  read go through `confined`, never list store-owned names
  (`paths.is_store_owned`), and a folder listing stops at 5,000 entries with
  a `truncated` flag; it examines at most 4 × 5,000 entries
  (`LISTING_SCAN_FACTOR`), so `truncated` also means "not every entry was
  examined". A range read asks for at least 4 bytes, so its `end` always
  moves past one whole character. A 422 body carries only `loc`, `msg` and
  `type`, and a position must be finite, in the dumped and the served
  schema alike (`api/openapi_doc.install_openapi`). Known limits (SPEC
  §11): a check-then-rename race on a move, import I/O on the event loop;
  `file_index` and the list of script-made files still walk a whole folder.
- **Request size and names (Pass 4, CR-015).** `RequestSizeGuard` is the
  innermost middleware, after the Host and Origin guards. The upload route
  (`POST /api/projects/{p}/files`, matched in full) accepts 256 MiB + 1 MiB
  of body, the project import route (`POST /api/project-imports`, Pass 5)
  1,032 MiB (1 GiB + 8 MiB; CR-017), every other route 32 MiB. A `Content-Length` over the limit gets
  413 `request_too_large` and the app is not called; a body with no length
  is counted as it arrives and refused at the limit (Starlette closes the
  files it spooled). WebSocket and lifespan pass through. Every write the
  store and the config store make goes through a temp file of fixed length,
  `.wocai-<16 hex of sha256(name)>.tmp` (`confined.temp_name_for`), created
  with O_EXCL and O_NOFOLLOW, and hidden like every `.tmp` name; so every
  file name the app writes has one limit: 255 characters and 255 bytes in
  UTF-8 (`paths.validate_segment`), checked before the first write. A
  project id has at most 250 characters, so `layouts/<id>.json` fits in
  that limit. Import numbering case-folds the names. A name already on
  disk that the store cannot use (not UTF-8, or a name Windows does not
  allow, such as `a:b`; `paths.is_usable_relpath`) is skipped by every
  scan — the Files listing and index, "Not on canvas", "Not declared", the
  agent and run folders, `list_dir` and `walk_dir`, the environment logs,
  the script-made files — and such a folder is not entered; the agent's and
  the Assistant's `list_files` add one line that counts the skipped names.
  One odd name never fails a whole listing (before Pass 4 it gave a 400 or
  a 500). The counts reach the user (SPEC §12): `FolderListing.hidden`,
  `ProjectView.not_on_canvas_hidden` and `not_declared_hidden`,
  `ScriptRecord.made_hidden` (in `run.json`), the report's "Made" line, the
  stage context and `list_files` (`runtime/tools.hidden_note`, one
  wording). A folder command checks before its first op
  (`paths.refuse_unusable`): `Tx.rmtree` (DeleteRun, DeleteAgent,
  DeleteStage, RemoveNode), `Tx.move` of a folder (RenameAgent,
  RenameStage), the stage reorder and a renumbering CreateStage (every
  stage is checked before the first move), and the dry run of an undo or
  redo that moves a folder refuse with `invalid_name`, name the file, and
  leave no op and no history entry; `Mirror.scan` and `update_from_ops`
  skip the name. A project delete or rename is one whole-folder step and
  is not refused.
- **Project export and import (Pass 5, CR-016).** An export gives a
  project's files to a browser, and an import writes a stranger's zip into the
  volume that every script can write. The rails are in two groups.
  *Export rails.* The export reads each file through `confined` and follows no
  link, at the root or below it. It walks only the app's parts
  (`transfer_format.app_part`: exact, case-sensitive names), so it never reads
  `config/`, `history/`, `assistant/`, `runs/`, `environment/logs/` or another
  project. It writes each zip entry from the bytes it read, never from a path,
  and the entry names come from the walk, not from the disk read. The key scan
  (`keyscan.py`) reads the same bytes: every configured key, inline or from an
  `api_key_file`, is searched for in each file before the file goes into the
  zip, and a key cut over two blocks is found. A hit refuses the export and
  names the file, never the key (`KeyScanner` has no `repr` that shows a key;
  a parse error message that would show a decoded key is cut). A URL with a
  user name or a password in a requirements file also refuses it.
  `canvas.json` and each `agent.json` are written again from
  the parsed model, so a field the model does not know never goes out. The
  token is 128 bits, valid 10 minutes, bound to the author, and good for one
  GET; a cross-site GET is refused before the ticket is taken. The zip file is
  in `/tmp/wocai-exports/` of the app container only, mode 0600, and it is
  removed after the download, on a disconnect, at the expiry and at startup.
  *Project import rails.* (This is the name of the group; SPEC §11 has the same
  list.) The upload route has its own body limit (1,032 MiB), and the
  body is a temporary file. `read_zip_directory` reads the end records by hand
  before `ZipFile()` parses the directory, and refuses more than 10,000
  entries, a directory over 8 MiB, a spanned archive, and an end record that
  `zipfile` would read in another place. The root folder of the zip must be
  the manifest's `project` and pass `transfer_format.root_refusal`: a project
  id that `validate_project_id` takes and from which `slugify` gives an id.
  The root is not a path inside the project (ruling R9), so the rules below
  for a temp name or `__pycache__` do not apply to it; the export uses the
  same function, so a folder renamed by hand to `notes.tmp` exports and
  imports. `plan_import` accepts only the entries below the root that an
  export can hold, with exact names: no absolute path, `..`, backslash,
  drive letter, NUL or control character, no name that starts with ".", no
  `__pycache__` or temp name, nothing deeper than 32 levels or longer than 1,024
  bytes, no two names equal after NFC and case folding, no path that is a file
  and a folder. It refuses a link, a device, an encrypted entry, a method
  other than stored or deflate, a manifest that is not valid version 2 with one
  root folder (a version 1 export: "This export has format version 1. This
  Wocai reads version 2 only."), an unknown field, and a requirements
  file over 256 KiB or not UTF-8. The limits (5,000 files, 256 MiB a file,
  1 GiB in all; CR-017) are checked in the directory and again while the bytes
  are read. The export refuses the same sizes, so a project too large to
  import does not go out.
  `stage_import` writes only through `confined` (O_EXCL, O_NOFOLLOW; modes
  0644 and 0755 from `fchmod`; the modes and times of the zip are not used) into
  `.wocai-staging/<random>/`. The final move is one step under the lock, with
  both folders opened O_NOFOLLOW and the staging folder's identity checked.
  There is one import at a time. An imported project is code from its sender:
  its scripts and its Sync can read and change every project and reach the
  internet when they run (the worker's known limits, below). The import starts
  no Sync, and the dialog says this before the upload.
  *Known limits* (SPEC §11):
  - (I3) The snapshot lock stops the commands of the app, but it does not stop
    a script in the worker or an edit made in VS Code. Thus a file can change
    while the export reads it.
  - (I2) The export runs on the event loop, so a large export stops other
    requests for its duration: about 5 to 10 seconds at 1 GiB.
  - A script can put a link at `.wocai-staging`, or swap a staging folder, in
    the volume that it already writes. Thus the writes of an import can land
    in a place that a script can already write. The final move checks the
    folder's identity and refuses a folder that is not the one the store
    made.
  - An empty folder that a script makes at the new id in the moment of the
    move is replaced, as in a project rename.
  - An import has no free-space check. A full disk ends it with
    `import_no_space`, and the staging folder is removed.
  - The key scan does not find a key inside a compressed or encoded file, a
    key cut over two lines, or a secret of another service.
- **Copy rails (Pass 8, CR-019).** The store makes every copy. A stage run
  copies only the declared paths in its source run folder, to the same
  relative paths, through `confined.write_stream` (O_NOFOLLOW at each
  component, regular files only, a copy and never a hard link, at most
  256 MiB a file and 1 GiB in all, the read stopped at the limit plus one
  byte); a record of the run (`run.json`, `run-report.md`, `run.log`) is
  never a target. Save a copy reads only under `files/`, `agents/` or
  `environment/`, never a store-owned path, and writes only a new name in
  `files/` (`write_stream_new` ends with `os.link`, which cannot replace a
  file; then the inode check). A path is at most 4096 bytes in UTF-8, and a
  link loop gives `path_outside_project`. *Known limits*: both copies run
  in a worker thread under the project lock, so the other commands of that
  project wait (at most 100 MiB for Save a copy, 1 GiB for a stage run); a
  cancel of a stage run waits for its copy to end; a copy of a file that a
  live script writes at that moment can hold a part of it; the other writes
  of the store end with `os.replace` of a temp file with a known name, with
  no inode check (as before Pass 8).
- **User config (Phase 9).** `UserConfigStore` writes under
  `config/users/<author id>/` with mode 0600, checks the id with
  `validate_segment`, caps a layout at 65,536 bytes, and answers a corrupt
  `settings.json` with `invalid_config`. The `user:<id>` WebSocket topic comes
  from `current_author()` only, which returns `local` in v1. If the
  deferred users design (SPEC §16) is built, it changes what
  `current_author()` returns, and it must check an email before it is a
  path segment.
- **Runtime ↔ model provider** — outbound HTTPS from the backend only; keys
  never cross into the frontend.
- **Runtime ↔ agent scripts (Phase 8B)** — the app never runs a script
  itself; `WorkerClient` sends it to the script worker over a Unix socket.
  The worker: cwd locked to the run folder, per-script timeout, memory cap
  (POSIX `resource`), output-size cap, scrubbed environment (plus the four
  proxy variables), process-group signalling, its own non-root user, no
  `/data/config` mount, and no network route except the egress proxy (which
  refuses the host, the app and private, loopback, link-local and CGNAT
  addresses — SPEC.md §11). Since Phase 8C a script runs with its
  project's venv interpreter, and a script command line that holds a
  configured key is refused before it reaches the worker. *Known v1
  limitations:* a script can read every project in the volume, not only its
  own, and can reach public internet addresses through the proxy; a sync
  runs third-party build code of a pure-Python sdist; a script can write
  into the venv (policy, not enforcement, until the next Update);
  per-script sandboxing is deferred hardening (§16).

## Build phases (SPEC.md §15)

Each phase is its own spec → plan → implement cycle. Phases 1–2 carried the
risk. The phase-by-phase task breakdown lives in [`.docs/todo.md`](todo.md),
where TASK entries are grouped under these phase headings; each phase opens
with a planning task producing a written plan under `.docs/plans/` before any
code is written.

1. **Skeleton** — *complete, exit-tested 2026-09-02.* Project store,
   `canvas.json`, FastAPI + React Flow canvas with manual create/drag/wire/edit,
   inspector editor, Docker dev setup. *No LLM.*
2. **Runtime** — *built 2026-09-03, exit-tested 2026-09-14*, to
   [`.docs/plans/phase-2-runtime.md`](plans/phase-2-runtime.md). Model manager,
   agent loop, script executor, runs, run monitor (replaced by the Runs panel
   and the Console in Phase 9). The exit test's automated
   half passes — `backend/tests/test_phase2_integration.py` builds a project
   through the real API and drives a two-stage workflow through a crashing
   script to a finish, plus a resume, against a scripted model with real
   subprocesses and real files. The live half ran on 2026-09-14 against
   z.ai / `glm-5.3-flash` and passed — four runs, an unplanned and a planted
   self-recovery, a refused run on a missing input, a mid-run restart and
   resume. *Complete, exit-tested*, with five discrepancies logged
   (BUG-008 to BUG-012).
3. **Assistant** — *built and exit-tested 2026-09-16*, to
   [`.docs/plans/phase-3-assistant.md`](plans/phase-3-assistant.md). Chat
   panel, the 14-tool `AssistantToolset` (canvas, authoring, runs; 16 since
   TASK-048's memory tools, 18 since Phase 8C's `run_script` and
   `sync_environment`), the turn
   service on the shared loop, per-event streaming over `assistant.changed`,
   changelog grouping. Both SPEC §15 exit flows pass under the fake LLM in
   `backend/tests/test_phase3_integration.py`: "add an extractor agent wired
   to this PDF and run it" builds a 3-stage agent, wires the dropped PDF, runs
   it and lands `report.md` on the canvas in one conversation; "look at what
   failed and fix it" diagnoses a real `TypeError` from a deliberately broken
   attached script, patches it, resumes the failed run, and the run finishes.
   No defect found in either flow.
4. **History** — *built and exit-tested 2026-09-17*, to
   [`.docs/plans/phase-4-history.md`](plans/phase-4-history.md). The history
   log and blobs, the `Tx` facade, undo/redo with conflicts, Assistant turns
   as transactions, the watcher with its mirror and startup scan, `PlaceFile`,
   caps and pruning, the `history` API and the panel. Both SPEC §15 exit
   flows pass under the fake LLM in
   `backend/tests/test_phase4_integration.py` — a whole Assistant turn undone
   and redone, a turn whose agent ran refused until the run is deleted, and
   an edit and a deletion made straight on disk recorded by the watcher and
   undone without echo — and the host bind mount was checked by hand
   ([`.docs/plans/phase-4-exit-test.md`](plans/phase-4-exit-test.md)). One
   defect found by the exit test and fixed (a misattributed conflict).
5. **Polish & hardening** — *built and exit-tested 2026-09-18*, to
   [`.docs/plans/phase-5-polish.md`](plans/phase-5-polish.md) (8 tasks; the
   fifteen spec deltas ruled as CR-005). The production image and compose
   file, the static mount and the Host/Origin guards, live spend and the
   rails as records, the stage timeline with hard stops, run links,
   the setup flow, "Open in VS Code", the Assistant's
   memory, the Playwright happy path (`npm run e2e`), the SPEC §11 audit
   ([`.docs/plans/phase-5-audit.md`](plans/phase-5-audit.md)) and its
   fixes, and BUG-006, 007, 010–023 closed. The exit checks are in
   [`.docs/plans/phase-5-exit-test.md`](plans/phase-5-exit-test.md). v1 was
   complete per SPEC §15 at that point.
6. **UI Overhaul** — *built and exit-tested 2026-09-23/24*, to
   [`.docs/plans/phase-6-ui-overhaul.md`](plans/phase-6-ui-overhaul.md)
   (12 tasks plus BUG-028; the seventeen spec deltas ruled as CR-006). The
   agent owns its workflow and its deliverables: one compound agent node,
   the output template in `agent.json` with Output nodes derived rather than
   stored, runs that never write the canvas, the in-memory run index; the
   dockview panel shell, floating file windows, the stale-save guard, the
   `GET /raw` route; `store/commands.py` split into a package; generated
   frontend API types (`npm run gen:api`) with staleness tests on both
   sides; one `ApiError`/toast error path; Assistant replies that persist
   and page, and attachments; prominent "Open in VS Code"; the full dark
   redesign. The exit test is
   [`.docs/plans/phase-6-exit-test.md`](plans/phase-6-exit-test.md): the
   compound-agent-node happy path (drag through dockview, declare an output
   in the template, wire, run under the mock, open the docked output in a
   file window) and the Assistant's replies surviving a reload, both against
   `frontend/e2e/happy-path.spec.ts` and `backend/tests/e2e_backend.py` — no
   discrepancy against application code found. v1 remains complete per SPEC
   §15.
7. **Stabilization** — *built and exit-tested 2026-09-25*, to
   [`.docs/plans/phase-7-stabilization.md`](plans/phase-7-stabilization.md)
   (four workstreams — backend, runtime, interface pass, frontend
   stabilization; the spec deltas applied as CR-008). Every bug open at the
   end of Phase 6 closed or, for BUG-005, accepted; BUG-032 and BUG-033
   found and fixed in the phase. The hashed backend lockfile, the
   `base_url` check, the formatting-only `canvas.json` undo, the stop at
   shutdown, the run index's stamps, `template_error`, the resume context
   and the bounded `read_file`; the undrawable-edge banner, the modal
   Settings, `useLoad` and `errorMessage`, the canvas's width floor; file
   windows that open over the canvas, maximize and close on Escape, a
   readable opening zoom, a type scale and brighter secondary text. The
   exit record is
   [`.docs/plans/phase-7-exit-test.md`](plans/phase-7-exit-test.md). No
   bug is open; SPEC §16 and the post-v1 backlog remain.
8. **Containers, environment, token economy** — four items, each its own
   design, plan and exit record. **8A** (the `wocai-projects` volume, "Open
   in VS Code" into the container) and **8B** (the `wocai-worker` container
   with no keys, the `wocai-egress` proxy) are built and exit-tested
   2026-09-26. **8C** (the project environment, script runs, `run_script`
   and `sync_environment`) is built to
   [`.docs/plans/phase-8c-project-environment.md`](plans/phase-8c-project-environment.md)
   (10 tasks, rulings R1–R11, spec deltas CR-009 C1–C19) and exit-tested
   2026-09-27. **8D** (token economy: the fixed-first context order,
   `cached_tokens` and the hit rate, masking of old tool results) is built
   to [`.docs/plans/phase-8d-token-economy.md`](plans/phase-8d-token-economy.md)
   (9 tasks, rulings R1–R16, spec deltas CR-009 D1–D23); exit-tested
   2026-09-28.
9. **Interface redesign** — *built 2026-10-01; the checks on the user's
   machine ran on 2026-10-02, and two (Firefox, reduce motion) are open*, to
   [`.docs/plans/phase-9-interface-redesign.md`](plans/phase-9-interface-redesign.md)
   (14 tasks, rulings R1–R25, merge decisions D1–D11; the spec deltas are
   CR-011, closed 2026-10-26 when the user accepted them). Generated design tokens with
   light, dark and automatic themes, six accents and four text sizes; the
   per-user config store and the `/me` routes; the read routes (listing,
   index, range read) and the write commands (a wider `ImportFiles`, import
   from another project, `MoveFile`, `append_output`); the script streams in
   `run.log`; `TurnRecord.model` and `context_tokens`; model prices;
   `project.status` on the user topic; and the interface built on them (the
   Settings sheet, the shell and the Palette capsule, the Files panel, the
   Console and the Runs panel, the Markdown viewer, the message box with its
   model picker, context meter and working spark, the project picker and
   switcher). A security review ran on the diff; its findings and fixes, and
   the known limits it left, are in the exit record
   [`.docs/plans/phase-9-exit-test.md`](plans/phase-9-exit-test.md).
After Phase 9, the follow-up passes (`.docs/todo.md`): Pass 1 (what is
broken), Pass 2 (the Assistant puts files on the canvas, the model's
reasoning), Pass 3 (keyboard, focus and look), Pass 4 (backend hardening),
Pass 5 (export and import of a project), Pass 7 (context compaction) and
Pass 8 (stage runs, Output pins removed, Save a copy, BUG-045; built
2026-10-25 to `.docs/plans/pass-8-stage-run.md`, 13 tasks, spec deltas
CR-019, closed 2026-10-26 when the user approved its 28 SPEC alignments).

10. **Users** — *deferred 2026-10-18 by the user* (CR-017). Each person runs
   their own set of containers; the design is in SPEC.md §16, and its plan,
   TASK-075, is in the post-v1 backlog.

## Testing strategy (SPEC.md §13)

- **Unit** — project store (path safety, `canvas.json` integrity, reconcile,
  the run read model), the config store and key handling, the model adapter
  against `tests/mock_openai.py`, the script worker per rail (timeout, memory
  cap, output cap, cwd lock), the scope gate per refusal, the loop's budget and
  iteration rails, wiring, stage context, and report text. Phase 4: the log,
  blobs and `Tx` (`test_history_log.py`, `test_tx.py`), undo/redo and
  conflicts (`test_undo_redo.py`, `test_undo_turn.py`), the mirror
  (`test_mirror.py`), the watcher on real `watchfiles` over `tmp_path` inside
  the container — a real inotify path (`test_watcher.py`), `PlaceFile`,
  pruning, and the history API and its frames. Phase 5: the static mount
  and the guards (`test_static.py`, `test_ws_shutdown.py`,
  `test_origin_guard.py`), the live spend and the rails
  (`test_run_manager.py`), the hostile log and partial entries
  (`test_history_hostile.py`, `test_partial_entries.py`), memory
  (`test_assistant_memory.py`). Phase 6: `canvas.json` v2 and the output
  template (`test_canvas.py`, `test_object_commands.py`), derived Output
  nodes, broken chain edges and run-index invalidation (`test_read_model.py`),
  the stale-save guard
  and `GET /raw` (`test_file_and_graph_commands.py`, `test_api.py`,
  security-reviewed), persisted Assistant messages and paging
  (`test_transcript_store.py`, `test_assistant_service.py`,
  `test_assistant_api.py`), attachments (`test_assistant_authoring_tools.py`,
  `test_assistant_api.py`), and the OpenAPI dump matching `api/schema.py`
  (`test_openapi_dump.py`). Phase 7: the `base_url` check
  (`test_config_store.py`, `test_config_api.py`), the formatting-only
  `canvas.json` undo (`test_undo_redo.py`), `template_error` and the run
  index's stamps (`test_read_model.py`), the transcript read from the end
  (`test_transcript_store.py`, `test_assistant_service.py`), the `read_file`
  window (`test_agent_tools.py`, `test_assistant_authoring_tools.py`), the
  resume context (`test_stage_context.py`), the per-attempt report line
  (`test_run_report.py`), `RunManager.stop` and `backend_stopping`
  (`test_run_manager.py`), and the stub's "Done when"
  (`test_scaffold.py`). Phase 8B: the worker's own rails and import rule
  (`test_worker_runner.py`), the ASGI app's disconnect and shutdown
  (`test_worker_app.py`), `WorkerClient` against a real worker subprocess
  and its `WorkerUnavailable`/`WorkerRefused` errors (`test_worker_client.py`),
  key redaction in tool results and `run.log` (`test_redaction.py`), and
  `GET /runtime` naming the worker (`test_runtime_api.py`). Phase 8C: uv in
  the worker against local wheels — compile, sync, update, the caps, the
  claim, a client disconnect that kills uv (`test_worker_env.py`,
  `test_worker_app.py`, `test_worker_client.py`); the environment files,
  the pins header and the logs (`test_environment_store.py`); the derived
  states, the install join, the redaction of the log
  (`test_environment_manager.py`); the routes, two Sync presses, create,
  rename and delete (`test_environment_api.py`, `test_project_lifecycle.py`);
  script runs — folder, record, report, streams, a crash, Outputs,
  a script run beside an agent run, the key refusal (`test_script_runs.py`);
  the Assistant's two tools and the undo guard
  (`test_phase8c_assistant.py`). uv runs `--offline`
  against a folder of small wheels built with `zipfile` in the session
  (`tests/wheels.py`); no test uses the network. Pass 5: the export plan —
  the allow-list, the left-out count, no link followed, the refusals
  (`test_export_plan.py`); the zip under the lock — keys, user-info URLs,
  a snapshot that never suspends inside the lock (`test_export_snapshot.py`);
  the routes, the tickets, the busy refusals and the sweep
  (`test_export_api.py`); the key scan on streamed bytes (`test_key_scan.py`);
  the zip directory before `ZipFile()` (`test_zip_directory.py`); every name,
  type and content refusal of the import plan (`test_import_plan.py`); the staging
  writer, the final move, a cancelled import and the sweep
  (`test_project_import.py`); the import route and its body limit
  (`test_import_api.py`, `test_request_size.py`); the dot id and the staging
  folder in the picker and the watcher (`test_paths.py`, `test_watcher.py`,
  `test_project_lifecycle.py`). The hostile zips are built by hand with
  `tests/zip_helpers.py`; `tests/transfer_fixtures.py` makes a project and its
  export. Pass 8: the stage-run record and its helpers
  (`test_stage_run_records.py`); the pure planner — the source rule, the
  refusals, the warnings, the limits (`test_stage_run_planner.py`); the copy
  of a stage run — the paths, links, special files, the limits, the thread
  (`test_copy_run_files.py`); Output resolution and stale notes
  (`test_output_resolution.py`); Save a copy — the names, the sources, the
  stamp, the limits, the races, Undo and Redo, the thread
  (`test_save_copy.py`, `test_name_limit.py`); no pin anywhere
  (`test_pin_removal.py`); the routes and their codes (`test_run_api.py`).
- **Integration** — `tests/test_phase2_integration.py`: two tests that build a
  project through the real API and drive a multi-stage workflow — including a
  deliberately crashing script, to prove self-recovery — with
  `tests/fake_llm.py` supplying scripted tool calls.
  `tests/test_phase3_integration.py`: the two SPEC §15 Assistant exit flows,
  through the real HTTP API, store, run manager, loop, both toolsets, the
  scope gate and the script worker (over its socket, through `WorkerClient`),
  with **two** scripted models (one plays the Assistant, one plays the
  agent) via `tests/fake_llm.py`'s
  `from_last_result` (reads an id the store minted back out of a tool result,
  the way the model would). `tests/test_phase4_integration.py`: the two
  SPEC §15 history flows on the same world (`tests/phase_harness.py`,
  `make_world(watch=True)` starts the watcher as the lifespan does). No
  automated test spends a token. `tests/test_stage_runs.py` (Pass 8): the
  design's stage-run integration tests on the same world (a full run, then a
  stage run of 20; a chain of stage runs; a failed source; no source;
  `run_in_progress` in the two directions; Resume with and without a new
  copy; a delete that ends the staleness; `start_run` with `stage`; a stale
  upstream; a crashing script). Every integration test runs against a real
  worker subprocess (`tests/worker_harness.py`, the session-wide
  `script_worker` fixture, Phase 8B) — no in-process shortcut.
- **Live smoke** — manual and explicitly invoked only. The Phase 2 live half
  ran on 2026-09-14 against z.ai / `glm-5.3-flash` on the coding endpoint.
  The host bind mount (what the container's watcher tests cannot reach) is
  checked by hand, recorded in each phase's exit-test record.
- **Frontend** — store, pure-logic and component tests under Vitest (the
  latter with `@testing-library/react`, added Phase 6): 1411 across 104 files (2026-10-25, Pass 8). Backend:
  2516 passed, 1 skipped on the same day.
  The Playwright happy path (`frontend/e2e/happy-path.spec.ts`, `npm run
  e2e`, Chromium) drags an input drop and an agent through the palette,
  dockview and React Flow, declares an output through the inspector's
  `OutputsEditor` (never the API — the output template is the only source of
  Outputs), wires it, chooses the model, runs under the mock, and
  double-clicks the docked Output once it resolves to open its file in a
  floating window (and the Console shows the run); then it starts a stage run
  with the stage row's Run icon (the `stage 10-extract` badge in the Runs
  panel), and Save a copy in the Output's file window gives the toast and a
  copy under `files/`, marked "Not on canvas" in the Files panel (Pass 8);
  a second scenario sends an
  Assistant message, reloads the page and confirms the reply is still there.
  `frontend/e2e/redesign.spec.ts` (Phase 9) adds three more: the appearance
  applies at once and survives a reload; a file imported into one project and
  then into another is placed on the canvas from the Files panel, run, followed
  in the Console and read in the run report; a pinned project shows its status
  on the picker. `frontend/e2e/project-transfer.spec.ts` (Pass 5) exports a
  project through the picker's dialog and its download link, imports the file
  again, and checks that the dialog counts the one script, that a toast names
  `share-me-2`, that the new project opens, and that its Environment panel says
  "Not synced". Shared helpers are in `frontend/e2e/helpers.ts`. All run
  against
  `backend/tests/e2e_backend.py`, a second backend in the dev container on a
  temporary root with `MockOpenAI(policy=)` playing the agent. The only key
  string is `e2e-not-a-real-key`; `npm test` never runs it (CR-005 delta 10).
  `frontend/src/api/generated.test.ts` and `backend/tests/test_openapi_dump.py`
  fail independently the moment `src/api/generated.ts` or `backend/openapi.json`
  drifts from the live schema (A3, TASK-051).

## Deployment (SPEC.md §10)

Production (built, Phase 5; three containers since Phase 8B): `docker
compose up` builds the `runtime` stage of the four-stage `Dockerfile` —
`frontend-build` (`node:22-alpine`, `npm ci && npm run build`), `base`
(`python:3.12-slim`, the `wocai` user), the `dev` target, and `runtime`
(the dependencies from `backend/requirements.lock` with `--require-hashes`,
then a non-editable `pip install --no-deps --no-build-isolation .` of
`backend/wocai/` and `pyproject.toml` only — never `backend/tests/` — and
`pip check`, the built UI at `/app/static`, `WOCAI_STATIC_ROOT`, uid 1000,
`/app` root-owned, `/run/wocai` for the worker's socket, a Python
healthcheck, `uvicorn` with `--timeout-graceful-shutdown 3` and no
`--reload`). `docker-compose.yml` (project name `wocai`) starts three
containers from that one image plus a pinned squid image: `wocai` (one
process serves the API and the UI — `api/static.py` mounts `SpaStaticFiles`
at `/` after both routers; a client route falls back to `index.html`;
`index.html` is `no-cache`, `assets/*` immutable), `wocai-worker` (`python
-m wocai.worker`, no `/data/config` mount, "Open in VS Code" attaches here)
and `wocai-egress` (squid, a pinned image digest,
`docker/egress/squid.conf`). The app publishes `127.0.0.1:8700:8700`
(SPEC §11's localhost bind; reaching the app from another machine needs
`0.0.0.0` on the left AND `WOCAI_ALLOWED_HOSTS` naming that host);
`WOCAI_CONTAINER_NAME` in the app's own environment names the worker's
container (`wocai-worker`), since that is what "Open in VS Code" attaches
to. Networks: `app-net` (the app only, reaching the model provider),
`worker-net` (`internal: true` — the worker and the egress container, no
route out and no host gateway), `egress-net` (the egress container's own
route to the internet). Volumes: `wocai-projects` on the app and the worker
(both read-write); `./config` on the app only; `wocai-socket`
(`/run/wocai/worker.sock`) read-only on the app, read-write on the worker,
which binds it; `wocai-home` on the worker only (it keeps the VS Code
server); `wocai-envs` (`/data/envs`, the venvs and the uv cache, Phase 8C)
on the worker only — not state, not in the backup. Every container runs with `init`, `no-new-privileges` and every
capability dropped; the worker also gets `mem_limit: 2g`, `pids_limit: 256`
and a 15 s `stop_grace_period` (it waits for a running script to be killed
before it exits). A named volume delivers native file events, so production
does not poll; the backend logs `file watcher: polling every 2000 ms` or
`native events` at startup.

Development: `docker-compose.dev.yml` (project name `wocai-dev`) runs the
same three-container shape — `backend` (container `wocai-dev`,
bind-mounts `./backend`, `./projects` and `./config`, runs uvicorn with
`--reload` as the non-root `wocai` user, publishes `127.0.0.1:8700`),
`worker-dev` (container `wocai-dev-worker`, `./backend` and `./projects`
bind-mounted — never the repository root — `python -m wocai.worker`) and
`egress-dev` — each with its own socket volume, on the same `app-net` /
`worker-net` (internal) / `egress-net` networks. The Vite dev server on
5173 proxies `/api` and `/ws` to the backend (`WOCAI_BACKEND` points it
elsewhere — the e2e uses 8701). `WOCAI_CONTAINER_NAME` on `backend` names
`wocai-dev-worker`. "Open in VS Code" (Phase 8A) builds
`vscode://vscode-remote/attached-container+<hex
name>/<container path>` links (`:1` for a file) from `GET /api/runtime`,
which returns `WOCAI_CONTAINER_NAME` and the projects root; outside Docker
the buttons are disabled. The dev compose file sets
`WOCAI_WATCH_FORCE_POLLING=1` because the Windows bind mount delivers no inotify events for host-side
edits (checked 2026-09-16, 2026-09-17 and 2026-09-18: nothing natively, an
entry within about 2 s polling). BUG-007 (the dev reload wedge) is fixed:
the hub closes every socket at lifespan exit and uvicorn's graceful cap
ends what the drain cannot reach.

Pinned dependencies (BUG-024, SPEC §10): `backend/requirements.lock` is a
`pip-compile --generate-hashes` lock of the runtime dependencies, the
`worker` extra (uv) and setuptools (the build backend), never the `dev` extra
and never wocai itself. Both image stages install it with
`--require-hashes`; the `dev` stage then installs the package editable
with the `dev` extra (the one set that still resolves afresh), and both
run `pip check`, so a conflict fails the build. The lock is refreshed on
purpose, not on every build; its header holds the command.

## Relationship to `archive/` (Req_Extractor)

`archive/extractor/` is the hand-run staged pipeline Wocai generalizes: numbered
stage folders with one `rules.md` each, a run folder whose file presence *is* the
state, `run-report.md` per run, flags for open judgment calls, and the "stop and
name the stage" rule. Read it for conventions worth carrying over — especially
`archive/extractor/pipeline.md` and `archive/extractor/stages/*/rules.md`, which
show the house style Wocai's Assistant is meant to teach. It is **read-only
reference**: never modified, never extended, never a runtime dependency.

## Out of scope for v1 (SPEC.md §16)

Users and sign-in (Phase 10, deferred 2026-10-18; the design is in SPEC §16),
database-backed store, team mode, per-script sandbox isolation, additional model
adapters (the native Anthropic one with its `cache_control` markers), a remote Docker host, richer canvas objects, branching
history, scheduled runs.
