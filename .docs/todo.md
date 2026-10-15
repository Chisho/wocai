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

#### TASK-077 — Pass 1: what is broken — **High**

The defects that a user meets in normal work. Each with a test.

- BUG-041: the file list of "Import from another project" (High).
- BUG-040: an Assistant turn that stops with no reply (High). First read
  the transcript and the log of the project where the user saw it.
- BUG-039: the Inspector grows when the Palette collapses (Medium).
- BUG-038: a blank number field in Settings saves 0 (Medium).
- A layout that cannot be read for a moment (a network error) opens the
  default layout, and the next change saves the default over the good
  layout. Save nothing until a read succeeds; open the default only for a
  layout that is missing or not valid.

#### TASK-078 — Pass 2: the Assistant puts files on the canvas (CR-012) — **High**

SPEC §6 since 2026-10-15. `add_node` with `type: "input"` and a `path` of a
file that is already in the project runs the same `PlaceFile` command as
the user's drag from the Files panel: one history entry inside the turn,
the node type from the place of the file, an optional `position` or a free
one, a refusal that names the node that already shows the path, no file
made or copied. Update the tool's description, the system prompt (it now
says that the user must drop the file) and the `get_canvas` text, so that
the Assistant uses `not_on_canvas` to find such files. Tests under the fake
LLM: a turn that places two files and wires them, the refusal for a path
already shown, a missing path, a path outside the project, and one Undo of
the turn that removes the nodes and keeps the files.

#### TASK-079 — Pass 3: keyboard, focus and look — **Medium**

Frontend polish, mostly accessibility. Each with a test where a test can
show it.

- BUG-042 (three focus gaps), BUG-043 (the folder name cut to "fil"),
  BUG-044 (the Console time column breaks).
- A roving tabindex for the file tiles and the run rows (today each is a
  Tab stop); the Delete button of a run row sits inside a list option; the
  focus goes back to the opener after the import sheet closes, after a tile
  is deleted and after Cancel in the memory discard dialog.
- Files panel: "Close" on an ancestor of the current folder does nothing;
  the canvas `reveal` is not cleared (a remount fits the view again); the
  listing is read more than once and a repeated error gives repeated
  toasts; `useScopeIndex` keeps its failed state until the retry ends.
- Console: cap the kept tail text (today all of it is parsed again every
  250 ms); `.wc-meta` has no style in the run detail.
- Composer: the `@` list stays open after a caret move or a blur, does not
  show index errors or truncation, moves the caret to the end on a pick,
  shows an old index when it opens again, and holds rows that are not
  options; the context meter goes away while a turn has no usage yet; the
  elapsed time is not clamped at 0.
- Markdown: `#anchor` links do nothing and change `location.hash`; a link
  to a folder opens a window with an error; the view toggle shows for a
  binary or an unloaded `.md` file; `setUnsavedDraft` runs on each key.
- Settings and projects: the price message names no field; a blank page
  shows while the user settings load hangs; `userStore.patch` answers can
  arrive out of order; the `.wc-project-row` and `.wc-project-open:hover`
  rules do not work; the pinned list is made in two places.
- Clean-up: the unused classes `conn-open`, `conn-connecting`,
  `conn-closed`, `panel-tab`; the orphan BUG-032 comment above
  `.settings-hint`; the redundant `strokeWidth` in `Setup.tsx`; the name
  pair `canvas/palette.ts` and `canvas/Palette.tsx`; the global `input`,
  `select`, `textarea` and `button` rules that repeat `.wc-field` and
  `.wc-btn`; a comment on the `readClock` lint workaround.

#### TASK-080 — Pass 4: backend hardening and tests (before Phase 10) — **High**

What Phase 10 builds on. M1 must be done before Phase 10 starts (TASK-075).

- M1: a body-size limit on the upload route, before Starlette writes the
  body to a temporary file (SPEC §11).
- The 250-character name limit at the root: a temp file name of fixed
  length, so that `WriteFile` and `MoveFile` agree with the import; the
  numbering of an import case-folds the names; the listing cap also bounds
  the scan.
- `turn_status` is not pruned when a project is deleted or renamed; the
  first `GET /projects` reads the full history of each project;
  `hub.broadcast` is outside the try block of `notify_project_status`;
  frames for an unknown project id start overlapping `load()` calls; the
  user-config rename and forget run after the store commit (an OS error
  gives a 5xx and a stale pin); a missing project reads as an empty root
  (one `not_found` code for both).
- Small code: the guard on `is_store_owned` in `_scoped` cannot be reached
  (dead code); `read_range` returns at least 4 bytes for a length of 1 to
  3; `_iso` goes through a float; `/raw?v=` with an empty value counts as
  given; `openapi.json` still lists `input` and `ctx` in the 422 schema;
  the `append_output: null` summary names the output template twice; the
  React Flow `nodeTypes` warning in the e2e log.
- Missing tests: `./canvas.json`, `History/x` and a link to a store-owned
  file through a range read; a failed resume leaves no stale `_kinds` key;
  remember and forget for a user other than "local"; a script run has no
  Resume; the layout flush on a project switch and no PUT while a layout
  load is pending; the first two tests of `App.test` call the real
  `getLayout`; `%2e%2e`, entities, a backslash, `classifyLink` alone and
  the raw-edit then toggle then save `base_sha` path in the Markdown links.

#### TASK-081 — Pass R: the user's review and the last checks — **High**

Work for the user, no code. Then Phase 9 closes.

- Review CR-011 (R6–R25 and X1–X13) and CR-012: accept, or change a ruling
  (a change becomes a task in the pass it touches).
- The last manual checks: Firefox (the look and Ctrl+E), and a live look at
  "reduce motion" (Windows: Accessibility → Visual effects → Animation
  effects off; the running stage and the spark do not move).
- Then: CR-010 E1–E10 and CR-011 closed, the exit record final, Phase 9
  marked complete in `.claude/CLAUDE.md`.

### Phase 10 — Users — **specified, not started**

SPEC §1, §3, §8–§11, §13, §14 and §16 since 2026-10-01 (CR-010 U1–U9).
Needs Phase 9's project picker and Settings sheet.

#### TASK-075 — Define the Phase 10 (users) plan — **High**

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
with `docker volume ls` first), and the USER-GUIDE text for them. **Before
Phase 10 ships, fix the upload body limit** (CR-011 X9, security finding M1:
Starlette keeps an upload in a temporary file before the caps are checked):
put a limit on the request body in front of the app, or read the body as a
stream.

```
docker compose down
docker volume rm wocai_wocai-projects wocai_wocai-envs   # all projects and their venvs (production)
rm -rf ./projects/*                                      # the development projects
rm -rf ./config/users/local                              # Phase 9's user folder: its pins and layouts name projects that are deleted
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

*Tally: 81 total (13 open, 68 done)*

---

## BUG — Defects

### BUG-038 — A blank number field in Settings saves 0 — **Medium**

In Settings → History and Run defaults, `Number('')` is 0, so a blank
field is sent as 0 instead of being refused. The server accepts 0 for the
script memory cap (0 means "no cap"), so a blank script memory cap turns
the memory rail off. The server refuses 0 for the other fields with a 422,
so the user sees an error that names no reason. Fix: treat a blank field as
"not set" in `SharedSections.tsx` (`RunDefaultsSection` and
`HistorySection`), keep Save off until every field holds a number, and add a
test for each section.

Found by the Task 7 review of Phase 9.

### BUG-039 — The Inspector becomes very wide when the Palette collapses — **Medium**

Found by the user on 2026-10-02, in the Phase 9 build. When the expanded
Palette is collapsed back to the capsule, the Inspector panel grows to about
half the window width. Expected: the Inspector keeps its width (248 px in
the default layout) and the canvas takes the space. A lead to check first:
`shell/Layout.tsx` closes the Palette panel when the mode changes, and the
Task 8 review noted that closing a side panel does not run
`applyConstraints` again, so the freed width goes to the neighbor group. Fix
with a test that collapses the Palette and checks the Inspector width.
Reproduced on 2026-10-02 (Chrome, 1600 × 900, Larger text): the Inspector
was 246 px wide; with the Palette expanded, 245 px; after the collapse,
550 px, and the canvas shrank from 853 px to 549 px.

### BUG-040 — An Assistant turn stops with no reply and no working indicator — **High**

Found by the user on 2026-10-02, in the Phase 9 build, with a live model.
The Assistant said that it ran a flow (a run or a script), and then nothing
happened: no working spark, no step line, no reply and no failure in the
turn footer. A reply came only when the user asked if it had stopped. It is
not known if the turn ended without a reply, or if it continued with no
indicator. First step: read that project's `assistant/transcript.jsonl`
(the turn's status and `messages`) and `assistant/assistant.log` (the last
loop events) to find which case it is. Then check the working indicator's
state rule (`assistant/working.ts`, `WorkingIndicator.tsx`) for a turn that
waits on `wait_for_run` or `run_script`, and the turn footer for a turn
that ends with no reply text. Fix with a fake-LLM test of the case found.

### BUG-041 — The file list of "Import from another project" shows only empty lines — **High**

Found in the manual checks on 2026-10-02 (Chrome). Import → From another
project → choose a project: the right side shows a grid of thin lines, with
no file names, no thumbnails and no check marks. The files are there (466
entries for `first-project`), and an import made by script works, so only
the look is broken. Cause: each file is a `<button class="wc-asset">`
(`files/FileImport.tsx`), and the global `button` rule in `app.css` gives it
a fixed height of 28 px, so the thumbnail and the name are squeezed to
about 3 px. Also, `.wc-check-badge` has no rule in `app.css` (the design
system's `components.css` has one). Fix: let `.wc-asset` set
`height: auto` (or not inherit the global button size) and add the
`.wc-check-badge` rules from `components.css`; add a test that the sheet
shows the file names. Also check the sheet's layout with many files.

### BUG-042 — Three keyboard focus gaps — **Low**

Found in the manual checks on 2026-10-02 (keyboard only, Tab through the
project screen):

1. The title of a panel group with one panel ("Files", "Assistant") is a
   dockview tab that takes focus (`tabindex=0`) and shows no focus ring.
2. The Assistant's text field shows its focus as a lighter border of the
   message box, not as the accent focus ring that every other control uses.
3. A file window opened from a link in a Markdown window does not take the
   focus: the first Escape closes the window under it, not the new window
   on top.

Every other control on the screen (toolbar, Palette capsule, canvas
controls, Files tree, search, filters, Import, tiles, Console tabs, the +
menu and the model picker) showed the accent focus ring.

### BUG-043 — The current folder name is cut in the Files panel at large text sizes — **Low**

Found in the manual checks on 2026-10-02 (text size Larger, 1600 px wide):
in the Files panel, the folder name before the search field shows as "fil"
for `files`. Give the name a minimum width or put it on its own line when
the panel is narrow.

### BUG-044 — The time column of the Console breaks at large text sizes — **Low**

Found in the live run of the manual checks on 2026-10-02 (text size Larger,
1600 px wide): the time of each Console line wraps, "11:42:3" on one line and
"6" on the next. Give the time column a width that holds `HH:MM:SS` at every
text size (for example `white-space: nowrap` and a width in `ch`), and check
the four text sizes.

Other bugs are fixed or closed — see `.docs/todo_done.md`.

*Tally: 44 total (7 open, 37 done)*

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
wait for Phase 10.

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
  is `local` until Phase 10. No history entry (SPEC §3, §6).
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
  Sign out are Phase 10.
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
- **X6 An imported file name** has at most 250 characters (the ` (n)` stem is
  shortened); every name and path is checked before the first write; `rules.md`
  is compared case-folded (SPEC §4, §11).
- **X7 A 422 body** carries only `loc`, `msg` and `type`; a position must be
  finite (SPEC §11).
- **X8 A Files-panel delete** of a file that a node shows removes the node in
  the same entry, after a confirmation (plan D5; SPEC §4).
- **X9 Known limits** recorded by the security review (SPEC §11): M1, no limit
  on the upload body before the caps (**fix before Phase 10**, TASK-075); L5, a
  move checks and then renames, so a script can take the path between the two
  steps; L6, import I/O on the event loop; L7, two places read the author id
  and change with Phase 10; L8, the browser walks a dropped folder fully before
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

### CR-012 — The Assistant puts files on the canvas — **High**

Asked by the user on 2026-10-15, after the live run of the Phase 9 checks:
the Assistant must act on the canvas as a person does, so it must be able
to put a file that is already in the project on the canvas. The build
refused `add_node` of type input and asked the user to drop the file,
although the tool table of SPEC §6 listed input. The user approved the SPEC
change (§4, §6, the amendment of 2026-10-15): `add_node(type="input",
path)` runs the same command as the user's drag from the Files panel; it
never makes, copies or uploads a file. Applied to SPEC on 2026-10-15; built
in TASK-078 (Pass 2).

### CR-013 — A model reply cut at its output limit — **High**

Found in BUG-040 on 2026-10-15: an Assistant turn's tenth reply was cut at
4096 completion tokens (the `max_tokens` of the model entry `zai`), with no
text and no complete tool call. The tool loop does not read the provider's
`finish_reason`, so it took the cut reply for a final answer and ended the
turn as finished with an empty reply. The user approved the SPEC change
(§5, the amendment of 2026-10-15): a cut reply is never a final answer and
its tool calls are not run; the loop asks once to continue in shorter
steps; a second cut in a row fails the stage or the turn as a model error
that names `max_tokens`; a turn with no reply text says so. Applied to SPEC
on 2026-10-15; built in TASK-077 (Pass 1).

*Tally: 13 total (5 open, 8 done)*

---

## DOCS — Documentation

*Tally: 3 total (0 open, 3 done)*
