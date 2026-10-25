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

### Phase 9 — Interface redesign — **built 2026-10-01, manual checks pending**

TASK-074 is done (see `.docs/todo_done.md`): plan
[`.docs/plans/phase-9-interface-redesign.md`](plans/phase-9-interface-redesign.md),
exit record [`.docs/plans/phase-9-exit-test.md`](plans/phase-9-exit-test.md).
The visual reference is [`.docs/design-system/`](design-system/README.md).
The automated checks pass. Open: the checks on the user's machine, listed
in the exit record under "Pending — the user's checks" (the upgrade with the
move of `config/assistant-memory.md`, the shortcut probe in Chromium and
Firefox, the look in light and dark, the Files panel and a real folder drop,
keyboard-only use, and one live agent run). CR-011 (spec deltas) stays open
until the user reviews it.

### After Phase 9 — the follow-up passes

The open work after Phase 9, in passes. Each pass is one small cycle: a
short plan for the user's approval, the build, a review, the suites. Do the
passes in their order. The user's review (Pass R) can happen at any time
before Pass 4, because a changed ruling can change the code of the later
passes. The minors of the old TASK-076 are in Passes 3 and 4; the ones that
were already fixed are gone from the list.

#### TASK-081 — Pass R: the user's review and the last checks — **High**

Work for the user, no code. Then Phase 9 closes.

- Review CR-011 (R6–R25 and X1–X13): accept, or change a ruling
  (a change becomes a task in the pass it touches).
- The last manual checks: Firefox (the look and Ctrl+E), and a live look at
  "reduce motion" (Windows: Accessibility → Visual effects → Animation
  effects off; the running stage and the spark do not move).
- Then: CR-010 E1–E10 and CR-011 closed, the exit record final, Phase 9
  marked complete in `.claude/CLAUDE.md`.

### Phase 10 — Users — **deferred 2026-10-18 by the user**

The user, 2026-10-18: "we skip the users for now; each can run its own
docker container and can access data through VS Code." v1 has one user
(author id `local`) and no sign-in; each person runs their own set of
Wocai containers. The users design (CR-010 U1–U10) moved from the
current-behavior sections of SPEC into SPEC §16, "Users and sign-in"
(CR-017). Its planning task, TASK-075, is in the post-v1 backlog below.

### Post-v1 backlog

Deferred by the Phase 7 plan (the user did not confirm them, and TASK-062
needs a spec ruling), by the Phase 8 designs, and by the user (TASK-075,
2026-10-18). Not scheduled in a phase.

#### TASK-070 — Chain run — **Low**

From 8C's principle. Run this agent, then each agent downstream, in order.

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
palette over the same actions. Phase 9 already defines Cmd/Ctrl+E for a
Markdown file's raw view (caught while a Markdown window is active) and Esc
to stop an Assistant turn; "All projects…" has no key (Shift+Ctrl+O is
taken by other software on the user's machine). Confirm the rest with the user before it is
scheduled.

#### TASK-073 — Agents install packages — revisit after use (8C design backlog) — **Low**

From the 8C design's backlog. In 8C, only the human and the Assistant
change the project environment; agents do not. The user is not sure that
this is correct. Look at it again after real use of 8C. If agents must
install packages, decide how (a tool that edits `requirements.in` and
syncs, or an agent-only environment), and how that agrees with the rule
that a live run refuses a Sync. Needs a spec ruling.

#### TASK-075 — Define the Phase 10 (users) plan — **Deferred 2026-10-18 by the user** (was High)

Deferred with Phase 10 (CR-017): the user skips users for now; each person
runs their own set of containers. The text below is kept as the record.
The users section it names is now SPEC §16, "Users and sign-in", not §9.
The work starts again only when the user asks for it.

Turn SPEC §9's users section (CR-010 U1–U9) into an implementation plan
before any code: the allow list and its reader, the code and session rules,
the auth middleware on every route and the WebSocket, the user folder under
`/data/projects/`, the per-user settings in `config/users/<email>/` (Phase 9 builds
them under `config/users/local/`; `current_author()` is the one place that
changes, and an email must be checked before it is a path segment), the
author of history entries and runs, the venv key, the account menu and
Sign out. Also: the server sends `project.status` when a run, a turn or a
history entry changes, but not when a project is created, renamed or
deleted, so the list of another tab is old until it reconnects; send it on
those three changes. The security-expert agent reviews the plan.

The user ruled on 2026-10-01: **no migration.** The projects that exist
before Phase 10 (in `wocai-projects` and the dev `./projects`) are deleted
when it ships, with their venvs in `wocai-envs`, and the app starts empty.
The first allow list holds one address, `stefanchisozan@gmail.com`. The
plan includes these steps for the user's machine, run only when Phase 10
ships (each deletes data and cannot be undone; confirm the volume names
with `docker volume ls` first), and the USER-GUIDE text for them. The
upload body limit (security finding M1) is done: CR-015, TASK-080.

```
docker compose down
docker volume rm wocai_wocai-projects wocai_wocai-envs   # all projects and their venvs (production)
rm -rf ./projects/*                                      # the development projects
rm -rf ./config/users/local                              # Phase 9's user folder: its pins and layouts name projects that are deleted
echo "stefanchisozan@gmail.com" > ./config/allowed-emails.txt
docker compose up -d
```

*Tally: 83 total (7 open, 76 done)*

---

## BUG — Defects

*Tally: 45 total (0 open, 45 done)*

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
details added to make the spec complete, not choices the user made. Phase 9
(E1–E10) is built (2026-10-01); what the build changed is in CR-011. U1–U10
are deferred with Phase 10 (the user, 2026-10-18, CR-017): they are kept in
SPEC §16, not in the sections that describe v1.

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

### CR-011 — Phase 9 spec deltas — **High**

Found while the plan and the build of Phase 9 showed that CR-010 left a
point open or described one wrongly. R1–R5 are the user's rulings of
2026-10-01. R6–R25 are the architect's recommendations; the user approved
the plan on 2026-10-01 and said they apply as written, and that D1–D11 of
the plan apply too. X1–X13 are rulings made while the phase was built.
Applied to `Wocai/SPEC.md` on 2026-10-01 (the amendment paragraph names the
sections; the design-system text changed the same day). **Open until the
user reviews R6–R25 and X1–X13.** The plan, `.docs/plans/phase-9-interface-redesign.md`,
has the full text of R1–R25.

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

### CR-018 — Context compaction — **Medium** — *built 2026-10-18; open until the user reviews the seven SPEC alignments (R8)*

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

**Open (controller ruling R9):** the final whole-branch review found seven
places where the SPEC text and the built code were different. Controller
ruling R8: the SPEC follows the code. The seven alignments are applied to
`Wocai/SPEC.md` (2026-10-18), and this entry stays open until the user
reviews them:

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

### CR-019 — Stage run, Output pins removed, Save a copy — **Medium** — *SPEC amended 2026-10-25; built 2026-10-25 (TASK-069); open until the user reviews the rulings*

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

**Open: the user's review.** TASK-069 is built (see `.docs/todo_done.md`).
The build made rulings that the SPEC text does not hold yet. The SPEC is not
changed until the user approves; the proposed SPEC sentences go to the user
with the final report of the pass.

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

*Tally: 19 total (5 open, 14 done)*

---

## DOCS — Documentation

*Tally: 3 total (0 open, 3 done)*
