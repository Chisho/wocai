# TODO — Wocai Open Tasks & Bugs

Only NOT DONE items. For completed tasks and fixed bugs, see `.docs/todo_done.md`.

> **Convention:** New entries are always added **at the end** of their type section.
> After adding an entry, **increment the tally** at the bottom of that section to keep the count accurate.
> The tally tracks: total count (open + done across both files). Used to correctly index the next entry when adding.

---

## Priority Legend

- **High** — blocking or next-up; nothing further in this phase moves without it
- **Medium** — needed for the current phase to be complete, but not blocking today
- **Low** — worth doing, safe to defer

Entries are grouped by **type**:

- **TASK** — feature and implementation work
- **BUG** — defects in existing behavior
- **CR** — change requests: revisions to agreed design, spec amendments, reworked decisions
- **DOCS** — documentation, spec and `.docs/` upkeep

Within TASK, entries are additionally grouped by **build phase** (SPEC.md §15).
Phase order is binding: do not start a later phase's work while an earlier
phase's exit test is unmet. IDs are stable identifiers, not an ordering — a task
added later can sit under an earlier phase heading.

Each phase opens with a **planning task**: turn that phase's spec sections into a
concrete implementation plan under `.docs/plans/` before any code is written.

---

## TASK — Features & Implementation

### Phase 1 — Skeleton (project store, canvas, no LLM) — **complete**

Exit test: build a full project (agent, workflow, stages, wiring) by hand,
restart the container, everything persists and the canvas reconstructs from
disk. **Run 2026-09-02; see [`.docs/plans/phase-1-exit-test.md`](plans/phase-1-exit-test.md)
— passed with two discrepancies logged there, not fixed here (that pass is
scoped to record and report, not to write application code).**

All of TASK-001 through TASK-012 are done — see `.docs/todo_done.md`.

### Phase 2 — Runtime (models, agent loop, scripts, runs) — **complete**

Exit test: a real agent runs a multi-stage workflow against a real model,
self-recovers from a crashing script, and its outputs appear on the canvas.
**Automated half and UI walk run 2026-09-03; live half run 2026-09-14 against
z.ai / `glm-5.3-flash` — passed, with five discrepancies logged as BUG-008 to
BUG-012, not fixed in that pass. See
[`.docs/plans/phase-2-exit-test.md`](plans/phase-2-exit-test.md).**

All of TASK-013 through TASK-025 are done — see `.docs/todo_done.md`. The plan
is [`.docs/plans/phase-2-runtime.md`](plans/phase-2-runtime.md), 17 tasks. It
raised fourteen spec deltas, logged as CR-002 (closed, in `.docs/todo_done.md`)
and all ruled on by the user on 2026-09-03; the six approved ones are in
`Wocai/SPEC.md`.

### Phase 3 — Assistant — **complete**

Exit tests: "add an extractor agent wired to this PDF and run it" works
end-to-end in one conversation; and given a deliberately failing run, "look at
what failed and fix it" produces a diagnosis, a fix, and a successful re-run.
**Both run 2026-09-16, under the fake LLM in
`backend/tests/test_phase3_integration.py`, through the real HTTP API, store,
run manager, loop, both toolsets, the scope gate and the script executor —
passed, no discrepancies found.** The plan is
[`.docs/plans/phase-3-assistant.md`](plans/phase-3-assistant.md), 10 tasks, 83
steps.

All of TASK-026 through TASK-032 are done — see `.docs/todo_done.md`. Its
twelve spec deltas were ruled by the user on 2026-09-16 (CR-003, closed, in
`.docs/todo_done.md`); the four approved amendments are now in `Wocai/SPEC.md`.

### Phase 4 — History (undo/redo) — **complete**

Exit test: undo an entire Assistant turn; undo an edit made in VS Code.
**Both run 2026-09-17, under the fake LLM in
`backend/tests/test_phase4_integration.py`, through the real HTTP API, store,
history log, watcher, run manager, loop and both toolsets — passed; one
defect found by the test and fixed in the same pass (a conflict message that
named the wrong author). The host bind mount was checked by hand: polling
records a host edit within 2.3 s, native inotify delivers nothing. See
[`.docs/plans/phase-4-exit-test.md`](plans/phase-4-exit-test.md).**

All of TASK-033 through TASK-039 are done — see `.docs/todo_done.md`. The plan
is [`.docs/plans/phase-4-history.md`](plans/phase-4-history.md), 6 tasks, 51
steps. Its fifteen spec deltas were ruled by the controller on 2026-09-16
under the user's delegation (CR-004, closed, in `.docs/todo_done.md`); the
seven approved amendments landed in `Wocai/SPEC.md` on 2026-09-17.

### Phase 5 — Polish & hardening — **complete**

Exit checks: the production image from a clean `config/` and `projects/`
through the setup screen with a key file, `npm run e2e`, a VS Code edit
through the production image's polling watcher, a budget stop, `docker
compose down` with a socket attached, and the dev reload. **Run 2026-09-18;
see [`.docs/plans/phase-5-exit-test.md`](plans/phase-5-exit-test.md).**

All of TASK-040 through TASK-048 are done — see `.docs/todo_done.md`. The plan
is [`.docs/plans/phase-5-polish.md`](plans/phase-5-polish.md), 8 tasks. Its
fifteen spec deltas were ruled by the controller on 2026-09-18 under the
user's delegation (CR-005, closed, in `.docs/todo_done.md`); the fourteen
approved amendments landed in `Wocai/SPEC.md` the same day. The SPEC §11
audit is [`.docs/plans/phase-5-audit.md`](plans/phase-5-audit.md). v1 is
complete per SPEC §15; what is left is `.docs/todo.md`'s open bugs and SPEC
§16.

### Phase 6 — UI Overhaul — **complete**

Exit test: an input dropped, an agent created with an output declared in its
template, wired and run under the mock model shows one agent node whose
docked output resolves and opens in a file window; the Assistant's replies
survive a reload. **Run 2026-09-24; see
[`.docs/plans/phase-6-exit-test.md`](plans/phase-6-exit-test.md) — passed,
with three checks left to do by hand (listed there and in TASK-061).**

All of TASK-049 through TASK-060 are done — see `.docs/todo_done.md`. The plan
is [`.docs/plans/phase-6-ui-overhaul.md`](plans/phase-6-ui-overhaul.md), from
the user's brief of 2026-09-23, checked by the architect agent and revised by
the controller's review (A1–A9, B1–B4). Its spec deltas were ruled by the
user on 2026-09-23 (CR-006, closed, in `.docs/todo_done.md`).

### Phase 7 — Stabilization — **complete**

Exit test: backend `pytest`, frontend `npm test`, `npm run build`, `npm run
lint` and `npm run e2e` green; a test for each fixed bug; screenshots of the
canvas, file windows and menus at 1600×950; the production image built from
the hashed lockfile. **Run 2026-09-25; see
[`.docs/plans/phase-7-exit-test.md`](plans/phase-7-exit-test.md).** Three
checks stay manual for the user: the `vscode://` link (now the container
link, checked in Phase 8A's exit), a live smoke test against a real model (repeat
the BUG-033 run), and the look of a running agent under a live run.

TASK-061 is done — see `.docs/todo_done.md`. The plan is
[`.docs/plans/phase-7-stabilization.md`](plans/phase-7-stabilization.md):
four workstreams (backend, runtime, interface pass, frontend stabilization),
every BUG open at the end of Phase 6 closed, and an interface pass on the
user's brief (file windows, readability). Its spec deltas are CR-008
(closed, in `.docs/todo_done.md`), applied under the user's direction to
finish without a stop for review and flagged for their review.

### Phase 8 — Containers, environment, token economy — **complete**

Brainstormed with the user on 2026-09-25 (a probe on the user's machine
proved the container link). Four items, each with its own spec → plan →
build cycle. Spec deltas: CR-009 (closed, in `.docs/todo_done.md`).

8A (TASK-065), 8B (TASK-066), 8C (TASK-067) and 8D (TASK-068) are done and
exit-tested — see `.docs/todo_done.md`,
[`.docs/plans/phase-8a-exit-test.md`](plans/phase-8a-exit-test.md),
[`.docs/plans/phase-8b-exit-test.md`](plans/phase-8b-exit-test.md),
[`.docs/plans/phase-8c-exit-test.md`](plans/phase-8c-exit-test.md) and
[`.docs/plans/phase-8d-exit-test.md`](plans/phase-8d-exit-test.md).

### Phase 9 — Interface redesign — **specified, not started**

SPEC §4, §6 and §15 since 2026-10-01 (CR-010 E1–E10); the visual reference
is [`.docs/design-system/`](design-system/README.md).

#### TASK-074 — Define the Phase 9 (interface redesign) plan — **High**

Turn SPEC §4 and §6 (CR-010 E1–E10) and `.docs/design-system/` into an
implementation plan under `.docs/plans/` before any code: the token layer in
`frontend/src/app.css` (two themes, six accents, four text sizes, the
contrast test for every accent), the Appearance settings and where the
backend keeps them, the default layout and its storage per user and
project, the collapsed Palette, the Files panel (it replaces the
unplaced-files tray; keep "Promote to output template"), import from the
computer and from another project (the API and its history entry), the
Console, the Markdown viewer, the message box and the working spark, pins
and the project switcher. List the spec deltas the plan finds as a new CR.

### Phase 10 — Users — **specified, not started**

SPEC §1, §3, §8–§11, §13, §14 and §16 since 2026-10-01 (CR-010 U1–U9).
Needs Phase 9's project picker and Settings sheet.

#### TASK-075 — Define the Phase 10 (users) plan — **High**

Turn SPEC §9's users section (CR-010 U1–U9) into an implementation plan
before any code: the allow list and its reader, the code and session rules,
the auth middleware on every route and the WebSocket, the user folder under
`/data/projects/`, the per-user settings in `config/users/<email>/`, the
author of history entries and runs, the venv key, the account menu and
Sign out. The security-expert agent reviews the plan.

The user ruled on 2026-10-01: **no migration.** The projects that exist
before Phase 10 (in `wocai-projects` and the dev `./projects`) are deleted
when it ships, with their venvs in `wocai-envs`, and the app starts empty.
The first allow list holds one address, `stefanchisozan@gmail.com`. The
plan includes these steps for the user's machine, run only when Phase 10
ships (each deletes data and cannot be undone; confirm the volume names
with `docker volume ls` first), and the USER-GUIDE text for them:

```
docker compose down
docker volume rm wocai_wocai-projects wocai_wocai-envs   # all projects and their venvs (production)
rm -rf ./projects/*                                      # the development projects
echo "stefanchisozan@gmail.com" > ./config/allowed-emails.txt
docker compose up -d
```

### Post-v1 backlog

Deferred by the Phase 7 plan (the user did not confirm them, and TASK-062
needs a spec ruling), and by the Phase 8 designs. Not scheduled in a phase.

#### TASK-069 — Stage run — **Medium**

From 8C's principle "every runnable object has a Run action". Run one
stage in a new run folder; take the earlier stages' outputs from a source
run (default: the latest successful one); refuse and name the stage that
must run first when none has them; record the source run in the report.

#### TASK-070 — Chain run — **Low**

From 8C's principle. Run this agent, then each agent downstream, in order.

#### TASK-071 — Context compaction — **Medium**

From 8D: an LLM summary step in the request-view function when masking is
not enough. Start from the 8D research notes (Codex CLI, OpenHands,
Anthropic compaction).

#### TASK-072 — Remote Docker host — **Medium**

From 8A/8B: a host-folder volume option (TrueNAS datasets), the Docker host
in the VS Code link (Dev Containers over SSH; probe first), authentication
and HTTPS, and closing the path from a script to the published port.

#### TASK-062 — Vision attachments — **Low**

Deferred from Phase 6 (review C). The Assistant and agents name an attached
image but cannot see it: the OpenAI-compatible adapter sends text only. Needs
an image content part in the provider contract (`wocai/models/`), a per-model
"supports images" flag in the model registry, the image read through the
store, size caps, and a fallback to the file name for text-only models. Spec
change (§6, §8). Remove the "file name only" notice from TASK-057 when done.

#### TASK-064 — Keyboard shortcuts and a command palette — **Low**

Deferred from Phase 6 (review C) to keep that phase's scope. Candidates:
undo/redo, open file, run agent, focus Assistant, toggle panels, a Ctrl+K
palette over the same actions. Phase 9 already defines two (Cmd/Ctrl+E for
a Markdown file's raw view, Shift+Cmd/Ctrl+O for all projects) and Esc to
stop an Assistant turn. Confirm the rest with the user before it is
scheduled.

#### TASK-073 — Agents install packages — revisit after use (8C design backlog) — **Low**

From the 8C design's backlog. In 8C, only the human and the Assistant
change the project environment; agents do not. The user is not sure that
this is correct. Look at it again after real use of 8C. If agents must
install packages, decide how (a tool that edits `requirements.in` and
syncs, or an agent-only environment), and how that agrees with the rule
that a live run refuses a Sync. Needs a spec ruling.

*Tally: 75 total (9 open, 66 done)*

---

## BUG — Defects

All bugs are fixed or closed — see `.docs/todo_done.md`.

*Tally: 37 total (0 open, 37 done)*

---

## CR — Change Requests

### CR-001 — Track spec deltas found during implementation — **Low**

Standing entry: when implementation shows `Wocai/SPEC.md` is wrong or
under-specified, log the delta here and get the user's approval before code
diverges from the spec.

### CR-010 — Interface redesign and users (Phases 9 and 10) — **High**

Designed with the user on 2026-10-01 as the Design System artifact
<https://claude.ai/artifact/G8C5xBeZgWTonLesAZJw8o>, copied to
`.docs/design-system/`. The user asked for every change to go into the spec,
and ruled the open points: models and keys are shared and the rest belongs
to each user; the sign-in screen says "No access" for an email that is not
on the list; two phases; the design system is linked and copied. Applied to
`Wocai/SPEC.md` on 2026-10-01 (the amendment paragraph names the sections).
**Open until the user reviews the points marked (flagged)**, which are
details added to make the spec complete, not choices the user made.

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

Phase 10 — users (SPEC §1, §3, §8–§11, §14, §16):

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
(TASK-072)", which is true of the build until Phase 10.

*Tally: 10 total (2 open, 8 done)*

---

## DOCS — Documentation

*Tally: 3 total (0 open, 3 done)*
