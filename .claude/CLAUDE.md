# CLAUDE.md

Language:
You talk in ASD-STE100 under all circumstances.

## What This Project Does

**Wocai (Work Canvas AI)** — a portable reasoning workbench. You describe work
visually: drop files onto a canvas, wire them into agents whose jobs are written
in plain markdown, and watch them execute staged workflows that produce scripts,
files and images — every artifact landing back on the canvas as a real,
inspectable file. An embedded Assistant builds alongside you: it can write an
agent's soul, add stages, rewire the graph and kick off runs, all through
conversation, with undo/redo protecting every step.

Wocai generalizes the Req_Extractor pipeline (now in `archive/`): what was one
hand-run, file-based staged pipeline driven by Claude Code becomes something you
can build, run and evolve visually for any document/file-processing job. The key
change is that execution moves from "a human drives Claude Code" to a **built-in
agent runtime** — Wocai itself calls LLM APIs via user-configured keys and runs
the agentic loop. One `docker compose up` command starts it: three
containers, built from two images.

Core ethos, inherited from Req_Extractor: **state is files**, **rules are
markdown**, **reports are the trail**, **agents have real workspaces**.

**Status:** all seven phases — Skeleton, Runtime, Assistant, History, Polish &
hardening, UI overhaul, Stabilization — are built and exit-tested; v1 was complete per SPEC
§15 after Phase 5. The project store, `canvas.json`,
the FastAPI + WebSocket API and the React Flow canvas persist across a
container restart
([`.docs/plans/phase-1-exit-test.md`](../.docs/plans/phase-1-exit-test.md)),
and on top of that sit the model registry, the OpenAI-compatible adapter, the
script executor, the agent scope gate, the tool loop, run orchestration with
reports and resume, the run API and `run.changed` events, the Settings screen
and the run monitor. Phase 2's exit test passed in full — the automated half
on 2026-09-03, the live half against z.ai / `glm-5.3-flash` on 2026-09-14
(`.docs/plans/phase-2-exit-test.md`; five discrepancies logged, BUG-009 and
BUG-008 fixed, BUG-010 to BUG-012 open). On top of that, the Assistant: a
14-tool toolset (16 since Phase 5's TASK-048 added `remember`/`forget`,
18 since Phase 8C added `run_script` and `sync_environment`) on
the same tool loop, the turn service, the per-project
transcript store, the `assistant/turns` API, `assistant.changed` events and
the chat panel. Phase 3's exit test passed in full on 2026-09-16, under the
fake LLM — both SPEC §15 flows, no discrepancy logged
(`.docs/plans/phase-3-assistant.md`, `backend/tests/test_phase3_integration.py`).
And on top of that, History: a per-project append-only log with content
blobs under `history/`, every handler writing through the recording `Tx`
facade, undo/redo with conflict refusal, Assistant turns undone as one step,
the file watcher with its mirror and startup scan (edits made in VS Code are
entries, undoable), the unplaced tray's drag, caps with pruning, the
`history` API and `history.changed` events, the history panel and controls.
Phase 4's exit test passed on 2026-09-17, under the fake LLM — both SPEC §15
flows; one defect found and fixed in the same pass
(`.docs/plans/phase-4-exit-test.md`, `backend/tests/test_phase4_integration.py`).
And on top of that, Phase 5: the production image and compose file (one
process serves the API and the built UI; Host and Origin guards), live
per-call spend with the rails and how each stage ended recorded in
`run.json`, the stage timeline with hard-stop messages, run-folder links,
the first-run setup flow, "Open in VS Code" links, the
Assistant's memory (`remember`/`forget`), the Playwright happy path, the
SPEC §11 audit and its fixes, and BUG-006, 007, 010–023 closed. Phase 5's
exit checks ran on 2026-09-18
(`.docs/plans/phase-5-exit-test.md`; the audit is
`.docs/plans/phase-5-audit.md`). And on top of that, Phase 6, the UI
overhaul: the agent is one compound canvas node that owns its workflow and
its **output template** in `agent.json` (Output nodes are derived from it,
never stored in `canvas.json`, which is version 2 with no workflow node and
no `data_out` edge); runs never write the canvas and Outputs resolve from
the runs when the canvas is read; a dockview panel shell, floating file windows with a stale-save
guard, the Assistant's replies saved and paged, Markdown, tool cards and
attachments, prominent "Open in VS Code" buttons, one dark design system,
generated API types. Phase 6's exit test passed on 2026-09-24
(`.docs/plans/phase-6-exit-test.md`; plan `.docs/plans/phase-6-ui-overhaul.md`,
spec deltas CR-006). And on top of that, Phase 7, Stabilization: every bug
open after Phase 6 closed (BUG-005 accepted for the SPEC §16 sandbox), a
resumed stage told what the last attempt did and left, a paged and capped
`read_file`, a hashed backend lockfile, a graceful stop for live runs, and an
interface pass — a readable canvas zoom and type scale, file windows that
open inside the canvas panel with maximize and Escape, a wider canvas.
Phase 7's exit test passed on 2026-09-25 (`.docs/plans/phase-7-exit-test.md`;
plan `.docs/plans/phase-7-stabilization.md`, spec deltas CR-008, flagged for
the user's review). Three checks stay manual (listed in that record).
Phase 8 is complete: 8A, the container workspace, is built and
exit-tested (2026-09-26, `.docs/plans/phase-8a-exit-test.md`) — the
projects live in the `wocai-projects` volume and "Open in VS Code" opens
them inside the container; 8B, the worker container, is built and
exit-tested (2026-09-26, `.docs/plans/phase-8b-exit-test.md`) — scripts
run in `wocai-worker`, which has no keys and reaches the network only
through the `wocai-egress` proxy; 8C, the project environment, is built
and exit-tested (2026-09-27, `.docs/plans/phase-8c-exit-test.md`) — each project has one uv venv
in the worker, made from `environment/requirements.in` by Sync or
Update, a `script` run kind runs one `.py` with no model, and the
Assistant has `run_script` and `sync_environment`; 8D, the token
economy, is built and exit-tested (2026-09-28,
`.docs/plans/phase-8d-exit-test.md`; TASK-068; plan `.docs/plans/phase-8d-token-economy.md`, rulings R1–R16,
SPEC deltas CR-009 D1–D23 applied) — each request puts the fixed text
first so the provider's prompt cache can hit, the cached tokens and the hit
rate are recorded and shown, and old read-only tool results are masked in
the request (a view; the stored list does not change), with the Masking
settings and a model's context window in Settings. Open: those items,
the post-v1 backlog in `.docs/todo.md` (TASK-062, TASK-064, TASK-070, TASK-072, TASK-073, TASK-075) and SPEC §16.
Phase 9, the interface redesign, is built (2026-10-01; TASK-074; plan
`.docs/plans/phase-9-interface-redesign.md`, rulings R1–R25, spec deltas
CR-011, closed 2026-10-26 when the user accepted them; exit record
`.docs/plans/phase-9-exit-test.md`): light, dark and automatic themes, six
accents and four text sizes from generated design tokens; the user's own
settings, panel layouts and app-wide memory in `config/users/local/` (the
`/me` routes); a collapsed Palette; the Files panel with import from the
computer and from another project, rename and delete (it replaces the
unplaced-files tray); the Console and the Runs panel; rendered Markdown
files; the Assistant's message box with a model picker, a context meter and
a working spark; model prices and the cost; pinned projects with a live
status and a project switcher. The automated suites pass, and the checks on
the user's machine ran on 2026-10-02 (the results, and what stays open —
Firefox and a live look at "reduce motion" — are in the exit record); they
found BUG-039 to BUG-044, and the shortcut ruling X13 (Cmd/Ctrl+E caught
while a Markdown window is active; no All projects shortcut). The open work
after Phase 9 is in eight follow-up passes in `.docs/todo.md` (TASK-077 to
TASK-081, TASK-083, TASK-071 and TASK-069; Pass 1 done 2026-10-15, with CR-013: a reply cut at the output
limit fails loudly; Pass 2 done 2026-10-16, with CR-012 — the Assistant puts
project files on the canvas — and CR-014 — the model's reasoning, kept and
sent back when a model entry's `send_reasoning` is on, `reasoning_effort`,
named stop reasons; Pass 3 done 2026-10-16: keyboard, focus and look; Pass 4
done 2026-10-17, with CR-015: request size limits, one name limit of 255
characters and bytes, names the app cannot use hidden with a count, a
project rename or delete waits for the Assistant turn; Pass 5 done
2026-10-18, with CR-016: export and import of a project in the app — a `.zip`
of the app's parts only, an import that makes a new project in one step and
starts no Sync, the project import rails of SPEC §11; Pass 7 done 2026-10-18,
with CR-018 (the user approved its seven SPEC alignments on 2026-10-26):
context compaction — when masking is not enough, a stage attempt
or an Assistant turn sends a summary that the same model writes, in place of
its older steps (a view, never an edit; on by default; at most 3 summaries for
each attempt or turn; a provider refusal for a request that is too large gives
one forced summary; each one is recorded in `run.log` or `assistant.log`,
`run.json`, the report and the UI); Pass 8 done 2026-10-25, with CR-019 (the
user approved its 28 SPEC alignments on 2026-10-26): stage runs — one stage runs alone in a
new run folder (`kind: "stage"`), from the declared results of the earlier
stages, copied from one source run that the app chooses; with no such run
the start is refused and names the stage that must run first; the Outputs
that later stages made from older results show "stale" — the Output pins
removed (an Output shows the file of the newest successful run that made it;
export format version 2), Save a copy in each file window (a copy into
`files/` with the browser's local date and time in its name, one undoable
edit), and BUG-045 (the Settings controls wait for the user's settings)): what is broken, the
Assistant putting files on the canvas
(CR-012, SPEC amended 2026-10-15), keyboard and look, backend hardening,
export and import, context compaction, stage runs, and the user's review. On 2026-10-18 (CR-017) the user
set the project export and import limits to 1 GiB in all and 256 MiB a
file (an export over them is refused), and deferred Phase 10.
Phase 10 (users: sign-in with an email allow list and a one-time code, a
projects folder per user) is **deferred** (the user, 2026-10-18): v1 has one
user (author id `local`) and no sign-in; **each person runs their own set
of Wocai containers** and reaches their projects through VS Code. The users
design is kept in SPEC §16, and its plan (TASK-075) is in the post-v1
backlog. The design spec, [Wocai/SPEC.md](../Wocai/SPEC.md), stays the
authoritative source.

**Stack:** Python 3.12 + FastAPI backend — `wocai/store/` (project store, the `/data/config` config store and the per-user
`user_config.py`; `history.py`, `tx.py`, `revert.py`,
`mirror.py` and `watcher.py` for the history log, the recording facade,
undo/redo and the file watcher; `transfer_format.py`, `export.py`,
`keyscan.py`, `zip_directory.py` and `project_import.py` for the export and
import of a project), `wocai/models/` (provider contract,
OpenAI-compatible adapter, model manager), `wocai/runtime/` (`WorkerClient`,
the project environment's state, Sync and Update in `environment.py`, the
scope gate, tools, the loop, the pure masking view in `masking.py` and the pure compaction module in
`compaction.py`, stage
context, run report, wiring, the pure stage-run planner in `stage_run.py`,
and the run manager with agent runs, stage runs and script runs),
`wocai/worker/` (the script worker: a minimal ASGI app on a Unix socket —
`POST /run`, `GET /health`, and `POST /env/state`, `/env/sync`,
`/env/delete`, which drive uv to build one venv per project — with no API
keys, ships in its own container),
`wocai/assistant/` (Assistant toolset, prompt, turn service, changelog,
placement), `wocai/api/` (every JSON route typed, `api/transfer.py` for the
export and import routes; `api/schema.py` writes `backend/openapi.json`) and the WebSocket hub; React + TypeScript frontend
(React Flow canvas with the compound agent node, a dockview shell, floating
file windows on `react-rnd` with CodeMirror 6, `react-markdown` for the
Assistant and the Markdown viewer, `lucide-react` icons, Zustand, Vite, API
types generated by `npm run gen:api`, design tokens generated from
`.docs/design-system/tokens.json` by `npm run gen:tokens` into
`src/design/tokens.css` (light, dark, six accents, four text sizes), plus the
Settings sheet, the Files, Console, Runs, Environment, History and Assistant
panels, the project picker and setup screens; five Playwright specs); one four-stage Docker image
(`frontend-build`, `base`, `dev`, `runtime`) shared by the app and the
worker — Python 3.12 and uv, with no package for scripts (those are in
each project's environment) — plus a pinned squid image for the egress
proxy — three containers,
started from a production and a development compose file; both install
the backend from the hashed `backend/requirements.lock` (its header gives the
refresh command).

## How to Run

```
Production (SPEC §10, §14):
  docker compose up -d                                # build + run; UI and API at http://localhost:8700
  docker compose down                                 # stops in about 8 s with sockets attached

Development:
  docker compose -f docker-compose.dev.yml up -d      # backend at 127.0.0.1:8700
  cd frontend && npm run dev                          # UI at http://localhost:5173

Tests:
  docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest
  cd frontend && npm test
  cd frontend && npm run e2e   # the browser happy path (Chromium, the dev container, a temp root)
```

**First run:** with no model configured, the app opens on the setup screen —
add one model, test the connection, choose the Assistant's model, create
the first project. Skipping it lands on the picker; Settings offers the same
steps later.

**Before an agent can run, configure at least one model.** Open the Settings
screen in the UI (the button on the project picker, and on the canvas
toolbar): add an entry with a label, a base URL, a model name and a key, then
press Test connection. The key never leaves the backend — give it inline, or
name a **file** in `config/` instead (`api_key_file`, so a key already on disk
is never pasted through a browser). Everything under `config/` stays out of
every project folder, and no key is ever sent to the frontend. Note for z.ai:
a GLM Coding Plan key works only on `https://api.z.ai/api/coding/paas/v4`; the
general `.../api/paas/v4` endpoint answers it with `429 1113 Insufficient
balance`. An agent with no model gets `model_not_configured` when you press
Run.

Choose the Assistant's model in Settings → Assistant or in the message box
(each user's own setting, `config/users/local/settings.json`), or the chat
panel says so and offers the Settings button. The Assistant keeps two
memory files — `assistant/memory.md` in the project (undoable) and
`config/users/local/assistant-memory.md` app-wide (not undoable) — shown in the chat
panel's Memory drawer and in Settings; a memory file that holds a
configured key stops the Assistant until it is removed.

**Production** is `docker-compose.yml`: three containers from two images —
`wocai` (the app: the API, the built UI served by one FastAPI process, the
tool loop, and the only container with the keys in `/data/config`),
`wocai-worker` (runs agent scripts, has no keys, and is the container
"Open in VS Code" attaches to) and `wocai-egress` (a pinned squid image,
the worker's only network exit, refusing the host, the app and private
addresses). Every container runs non-root with `init`, `no-new-privileges`
and every capability dropped. Volumes: `wocai-projects` (the app and the
worker), `./config` (the app only), `wocai-socket` (the Unix socket between
them), `wocai-home` (the worker's VS Code server) and `wocai-envs` (the
worker only: the project venvs and the uv cache — not state, not in the
backup, rebuilt by Sync). The app publishes on
`127.0.0.1:8700` only. To reach the app from another machine, change the
left side of `ports` to `0.0.0.0` AND set `WOCAI_ALLOWED_HOSTS` to that
host name — the Host and Origin guards refuse everything else (there is no
authentication in v1: one user, and each person runs their own set of
containers). The user documentation — the prerequisites for
"Open in VS Code" (VS Code and the Dev Containers extension), where the
projects are, backup and restore, share or move one project with Export and Import, and the one-time upgrade to three
containers — is `Wocai/USER-GUIDE.md`.

The development compose file sets `WOCAI_WATCH_FORCE_POLLING: "1"`: its
projects are a Windows bind mount, which delivers no inotify events for
edits made on the host (checked on 2026-09-16, 2026-09-17 and 2026-09-18),
so the watcher polls every 2 s (`WOCAI_WATCH_POLL_MS`). Production keeps
the projects in a named volume, which delivers native events (checked
2026-09-25). The backend logs `file watcher: polling every 2000 ms` or
`file watcher: native events` at startup.

`npm run e2e` starts a second backend in the dev container on a temporary
root (`backend/tests/e2e_backend.py`, port 8701) with a scripted
OpenAI-compatible mock playing the agent, and Vite on 5174; it never reads
the repository's `config/` and spends no token. A lingering `wocai-e2e`
container is removed by the runner.

The archived Req_Extractor pipeline still runs as before from `archive/` — see
[archive/CLAUDE.md](../archive/CLAUDE.md). It is **reference material only**;
do not extend it.

## Rules (auto-loaded)

Essential rules live in `.claude/rules/rules.md` — edit there to add/remove.

## Agents

Available in `.claude/agents/`:

- **architect** *(read-only)* — system design, component boundaries, phase planning, technical trade-offs
- **agent-runtime-specialist** — the LLM tool loop, model adapters, budgets, tool dispatch, fake-LLM test harness
- **backend-developer** — FastAPI routes, project store, the script worker, WebSocket hub, Python
- **frontend-developer** — React Flow canvas, inspector, Assistant panel, Runs panel and Console, Files panel, TypeScript
- **code-reviewer** *(read-only)* — quality, correctness, invariant adherence
- **security-expert** *(read-only)* — path confinement, script rails, secret handling (SPEC.md §11); its Phase 5 audit is `.docs/plans/phase-5-audit.md`

## Context Files (load on demand)

- [Wocai/SPEC.md](../Wocai/SPEC.md) — **the design spec.** Authoritative for anything about intended behavior
- [Wocai/USER-GUIDE.md](../Wocai/USER-GUIDE.md) — the user documentation: prerequisites, where the projects are, backup, export and import of a project
- `.docs/architecture.md` — component map, on-disk contracts, invariants, repo layout
- `.docs/todo.md` — open tasks, bugs, change requests, docs work
- `.docs/todo_done.md` — completed archive
- `.docs/design-system/` — the visual reference of Phases 9 and 10: the brand book (`brand.md`), the tokens (`tokens.json`, `tokens.css`), the reference stylesheet (`components.css`) and one guideline per component (`components/`); copied from the Design System artifact it links
- `.docs/conventions.md` — the house style the Assistant teaches and the scaffolds follow (twelve rules distilled from `archive/`)
- `.docs/plans/` — one implementation plan per build phase, plus each phase's exit-test record; `phase-1-skeleton.md`, `phase-1-exit-test.md`, `phase-2-runtime.md`, `phase-2-exit-test.md`, `phase-3-assistant.md`, `phase-4-history.md` and `phase-4-exit-test.md`, `phase-5-polish.md`, `phase-5-exit-test.md` and `phase-5-audit.md` are all delivered. The Phase 2 plan's 14 spec deltas were ruled on 2026-09-03 (CR-002, closed, in `.docs/todo_done.md`) and the six approved ones are now in `Wocai/SPEC.md`. The Phase 3 plan's twelve spec deltas were ruled on 2026-09-16 (CR-003, closed, in `.docs/todo_done.md`) and the four approved ones are now in `Wocai/SPEC.md`; Phase 3's exit test passed the same day, under the fake LLM in `backend/tests/test_phase3_integration.py`. The Phase 4 plan's fifteen spec deltas were ruled on 2026-09-16 (CR-004, closed, in `.docs/todo_done.md`) and the seven approved ones landed in `Wocai/SPEC.md` on 2026-09-17; Phase 4's exit test passed the same day, under the fake LLM in `backend/tests/test_phase4_integration.py`, with the host bind mount checked by hand. The Phase 5 plan's fifteen spec deltas were ruled on 2026-09-18 (CR-005, closed, in `.docs/todo_done.md`) and the fourteen approved ones landed in `Wocai/SPEC.md` the same day; Phase 5's exit checks ran on 2026-09-18 (`phase-5-exit-test.md`) and its SPEC §11 audit is `phase-5-audit.md`. v1 is complete. `phase-6-ui-overhaul.md` is the Phase 6 plan (compound agent node, output template, dockview shell, file windows, Assistant fixes, dark redesign); its spec deltas are CR-006 (closed, in `.docs/todo_done.md`), and its exit record is `phase-6-exit-test.md` (2026-09-24). `phase-7-stabilization.md` is the Phase 7 plan (the open bugs, the resume context, the interface pass); its spec deltas are CR-008 (closed, in `.docs/todo_done.md`), and its exit record is `phase-7-exit-test.md` (2026-09-25). Phase 8 has four approved design specs, one per item, each with its own plan and build cycle: `phase-8a-container-workspace-design.md` (projects in a named volume, the VS Code link into the container; its implementation plan is `phase-8a-container-workspace.md`, its exit record `phase-8a-exit-test.md`), `phase-8b-worker-container-design.md` (scripts in a second container with no keys; its implementation plan is `phase-8b-worker-container.md`, its exit record `phase-8b-exit-test.md`), `phase-8c-project-environment-design.md` (a uv environment per project, script runs, the Assistant's script tools; needs 8B; its implementation plan, with the rulings R1–R11, is `phase-8c-project-environment.md`; its exit record `phase-8c-exit-test.md`), `phase-8d-token-economy-design.md` (prompt caching and masking of old tool results; its implementation plan, with the rulings R1–R16, is `phase-8d-token-economy.md`; its exit record `phase-8d-exit-test.md`); their spec deltas are CR-009 (closed, in `.docs/todo_done.md`; A1–A6, B1–B8, C1–C19 and D1–D23 applied). `phase-9-interface-redesign.md` is the Phase 9 plan (rulings R1–R25, merge decisions D1–D11), `phase-9-tasks/` its 14 task files, `phase-9-exit-test.md` its exit record (the automated suites, the security review and the user's checks of 2026-10-02); its spec deltas are CR-011 (closed, in `.docs/todo_done.md`)
- `archive/` — the Req_Extractor pipeline Wocai generalizes: `archive/extractor/pipeline.md` (run contract), `archive/extractor/stages/*/rules.md` (stage rule style to imitate), `archive/CLAUDE.md`
