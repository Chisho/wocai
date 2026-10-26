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

### Phase 9 — Interface redesign — **built 2026-10-01, reviewed 2026-10-26, two manual checks open**

TASK-074 is done (see `.docs/todo_done.md`): plan
[`.docs/plans/phase-9-interface-redesign.md`](plans/phase-9-interface-redesign.md),
exit record [`.docs/plans/phase-9-exit-test.md`](plans/phase-9-exit-test.md).
The visual reference is [`.docs/design-system/`](design-system/README.md).
The automated checks pass, and the checks on the user's machine ran on
2026-10-02. The user reviewed CR-011 on 2026-10-26 and accepted it; CR-010
and CR-011 are closed (in `.docs/todo_done.md`). Open: the two manual checks
of TASK-081.

### After Phase 9 — the follow-up passes

The open work after Phase 9, in passes. Each pass is one small cycle: a
short plan for the user's approval, the build, a review, the suites. Do the
passes in their order. The user's review (Pass R) can happen at any time
before Pass 4, because a changed ruling can change the code of the later
passes. The minors of the old TASK-076 are in Passes 3 and 4; the ones that
were already fixed are gone from the list.

#### TASK-081 — Pass R: the user's review and the last checks — **High**

Work for the user, no code. Then Phase 9 closes.

- Done 2026-10-26: the review of CR-011 (R6–R25 and X1–X13), accepted as
  written; CR-010 and CR-011 closed.
- The last manual checks: Firefox (the look and Ctrl+E), and a live look at
  "reduce motion" (Windows: Accessibility → Visual effects → Animation
  effects off; the running stage and the spark do not move).
- Then: the results in the exit record, and Phase 9 marked complete in
  `.claude/CLAUDE.md`.

### Phase 10 — Users — **deferred 2026-10-18 by the user**

The user, 2026-10-18: "we skip the users for now; each can run its own
docker container and can access data through VS Code." v1 has one user
(author id `local`) and no sign-in; each person runs their own set of
Wocai containers. The users design (CR-010 U1–U10, in
`.docs/todo_done.md`) moved from the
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

Turn SPEC §9's users section (CR-010 U1–U9, in `.docs/todo_done.md`) into an implementation plan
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

*Tally: 19 total (2 open, 17 done)*

---

## DOCS — Documentation

*Tally: 3 total (0 open, 3 done)*
