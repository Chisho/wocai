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

### Phase 8 — Containers, environment, token economy — **in progress**

Brainstormed with the user on 2026-09-25 (a probe on the user's machine
proved the container link). Four items, each with its own spec → plan →
build cycle. Build order: 8A and 8D are independent; 8C needs 8B. Spec
deltas: CR-009.

8A (TASK-065), 8B (TASK-066) and 8C (TASK-067) are done and exit-tested —
see `.docs/todo_done.md`,
[`.docs/plans/phase-8a-exit-test.md`](plans/phase-8a-exit-test.md),
[`.docs/plans/phase-8b-exit-test.md`](plans/phase-8b-exit-test.md) and
[`.docs/plans/phase-8c-exit-test.md`](plans/phase-8c-exit-test.md).

#### TASK-068 — 8D Token economy: caching and masking — **High**

Fixed-first context order, `cached_tokens` and the hit rate, masking of old
tool results as a view with batching; tested thoroughly (the user's
condition). Design:
[`.docs/plans/phase-8d-token-economy-design.md`](plans/phase-8d-token-economy-design.md).
Plan (rulings R1–R16):
[`.docs/plans/phase-8d-token-economy.md`](plans/phase-8d-token-economy.md).
**Built on branch `phase-8d` (Tasks 1–8; SPEC D1–D23 applied); the exit
check (the production upgrade and the live checks) is pending.**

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

#### TASK-063 — Light theme — **Low**

Out of scope in Phase 6 (dark only). The TASK-059 tokens make it a second
`:root` block under `prefers-color-scheme: light` plus a Settings toggle;
every colour already reads a token, so the work is the palette, an AA check
of each pair, and the CodeMirror, React Flow and dockview theme variants.
Confirm with the user before it is scheduled.

#### TASK-064 — Keyboard shortcuts and a command palette — **Low**

Deferred from Phase 6 (review C) to keep that phase's scope. Candidates:
undo/redo, open file, run agent, focus Assistant, toggle panels, a Ctrl+K
palette over the same actions. Confirm with the user before it is scheduled.

#### TASK-073 — Agents install packages — revisit after use (8C design backlog) — **Low**

From the 8C design's backlog. In 8C, only the human and the Assistant
change the project environment; agents do not. The user is not sure that
this is correct. Look at it again after real use of 8C. If agents must
install packages, decide how (a tool that edits `requirements.in` and
syncs, or an agent-only environment), and how that agrees with the rule
that a live run refuses a Sync. Needs a spec ruling.

*Tally: 73 total (9 open, 64 done)*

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

### CR-009 — Phase 8 spec deltas — **High**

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
2026-09-27 (8D).** CR-009 stays open until the 8D exit check passes.

*Tally: 9 total (2 open, 7 done)*

---

## DOCS — Documentation

*Tally: 3 total (0 open, 3 done)*
