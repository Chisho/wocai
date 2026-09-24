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

### Phase 7 — Stabilization — **next after Phase 6**

Agreed with the user on 2026-09-23: after Phase 6, one phase fixes the open
bugs and whatever the Phase 6 exit test and hands-on use turn up. Its scope
is fixed by TASK-061, not before. SPEC §15 names the phase (CR-006 S17).

#### TASK-061 — Define the Phase 7 (Stabilization) implementation plan — **Medium**

Inputs: every BUG open at the end of Phase 6 — today BUG-005 (hard link
defeats path confinement; its honest fix is the SPEC §16 sandbox, so decide
fix-or-accept), BUG-024 (backend lockfile), BUG-025 (key in `base_url`),
BUG-026 (formatting-only `canvas.json` edit undo), BUG-027 (runs cancelled,
not drained, at shutdown), BUG-030, BUG-031, BUG-032, BUG-033 (a resumed
attempt re-does finished work; Medium) — plus every BUG
logged during hands-on testing, plus TASK-062 to TASK-064 below, plus these
items deferred from Phase 6's reviews:

- Checks to do by hand (not automatable): the `vscode://` link opens after
  the host-path dialog's asynchronous save (the browser's user-activation
  window); a live smoke test against a real model; the look of a running
  agent (glow, animated edges).
- A hand-broken `agent.json` hides the agent's Outputs with no sign on the
  node (`store.py` `_template` returns `[]`): show an error state.
- The Assistant's `list_turns_page` re-reads the whole `transcript.jsonl` on
  every page.
- Load-once panes repeat the same fetch effect (lint `set-state-in-effect`
  warnings): a shared hook.
- `errorMessage` is duplicated in four components.
- `colorLiterals.test.ts` does not catch named CSS colours.
- The canvas panel has no hard minimum width.
- Two host-path dialogs can be open at once; `openVscodeLink` clicks a
  detached anchor.
- No in-flight guard on "promote to template" and template saves.
- The browser test cannot drive an OS-level native drag, so the browser's
  protected drag-data rule is not tested end to end.
- One frontend unit test failed once on 2026-09-24 (425 total, run right
  after the backend suite, under load) and did not fail in nine re-runs: a
  timing-sensitive test. Find it (run `npx vitest run --retry=0` in a loop
  under CPU load) and remove the timing dependency. Output:
`.docs/plans/phase-7-stabilization.md`, reviewed by the user before code.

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
Confirm the user wants it during TASK-061.

#### TASK-064 — Keyboard shortcuts and a command palette — **Low**

Deferred from Phase 6 (review C) to keep that phase's scope. Candidates:
undo/redo, open file, run agent, focus Assistant, toggle panels, a Ctrl+K
palette over the same actions. Confirm the user wants it during TASK-061.

*Tally: 64 total (4 open, 60 done)*

---

## BUG — Defects

### BUG-005 — A hard link inside the workspace defeats path-based scope confinement — **Low**

Found 2026-09-03 while building the agent scope gate
(`backend/wocai/runtime/scope.py`), by the security-expert agent, and recorded
rather than quietly accepted.

`AgentScope` confines by resolving a path and checking containment. `resolve()`
sees through symlinks, which is why a symlink from the workspace to `files/` or
to another agent's folder is correctly refused and is covered by four tests
that genuinely run on Linux in the container. It cannot see through a **hard
link**: a hard link created inside the workspace pointing at `files/other.pdf`
resolves to a path that really is inside the workspace, so the gate allows it.

An agent can create one, because it can write and run scripts in its own
workspace (`os.link`). The script executor's cwd lock does not prevent it.

**Severity is low and the reason matters:** this widens an agent's *read* reach
within a project it is already running inside — it does not cross the project
boundary and does not reach `/data/config`. SPEC §11 already accepts a larger
version of the same exposure ("scripts are not further isolated from the
container … Wocai v1 trusts its single user"), and a script can read any config
key directly regardless of this. So this is inherent to path-based confinement,
not a regression, and the honest fix is the §16 sandbox hardening rather than a
patch here.

Do not "fix" it by banning symlinks; the symlink tests prove the check is about
the destination, and a link that lands on a genuinely wired input is allowed on
purpose.

### BUG-024 — The backend has no lockfile — **Low**

Found 2026-09-18 by the Phase 5 security audit (M-8). `backend/pyproject.toml`
declares `>=` ranges only and the runtime image runs `pip install
".[scripts]"` at build time, so every build resolves dependencies afresh; the
frontend is pinned (`package-lock.json`, `npm ci`). Installed today: starlette
1.6.0, fastapi 0.141.1, uvicorn 0.53.0, httpx 0.28.1, pydantic 2.13.5 — none
with a known vulnerability. Reproducibility and supply-chain drift, not an
exploit. Fix: a `backend/requirements.lock` produced by `pip freeze` in the
runtime stage, installed with `-r` (or `--require-hashes`), refreshed on
purpose.

### BUG-025 — A key the user embeds in a model's `base_url` is displayed as the URL — **Low**

Found 2026-09-18 by the Phase 5 security audit (N-12 edge). `ModelView`
carries `base_url` verbatim; a user who puts a token into the URL (some
providers accept `?key=`) sees it in Settings and in the model list the
Assistant's prompt names. Self-inflicted and outside the key fields the
guards cover. Fix: strip a query string from the displayed URL, or refuse a
`base_url` with a query in `_validate_entry`.

### BUG-026 — A formatting-only hand edit of `canvas.json` still uses the byte path on undo — **Low**

Found 2026-09-18 by Task 5 of Phase 5, the residual of BUG-022. A hand edit
that changes no node or edge (whitespace, key order) yields no canvas ops, so
its entry is reverted by whole-file bytes and a later canvas command blocks
that undo as before. Fix: treat an entry whose canvas ops are empty and whose
parsed graphs are equal as a no-op on revert (skip it with a note) instead of
comparing bytes.

### BUG-027 — A run in flight at shutdown is cancelled, not drained — **Low**

Found 2026-09-18 by the Phase 5 Task 1 security pass. The lifespan's exit
closes the hub and waits for the watcher only; `RunManager`'s tasks are
cancelled by the event loop, and `_drive`'s crash arms catch `Exception`, not
`CancelledError`, so `run.json` can stay `running` on disk. `read_run`
reports it `interrupted` (derived, honest) and resume works, so nothing
lies; but a graceful stop could wait a bounded time for the live runs, or
mark them interrupted on disk before exit. Pre-existing since Phase 2.

### BUG-030 — A chain edge whose two ends are both gone is not drawn — **Low**

Found 2026-09-23 by the TASK-052 re-review. The canvas anchors a broken
chain edge on its agent node, or on the surviving end when that agent is
gone too (`frontend/src/canvas/edgeAnchors.ts`). When both ends are gone —
possible only through a hand edit of `canvas.json` or `agent.json` that
removes both — React Flow has no endpoint and the edge is not drawn, so it
cannot be seen or deleted. The backend still returns it with status
`missing`. Fix: list edges with no drawable endpoint in a visible place
(the unplaced tray or a canvas banner) with a delete action. Phase 7
(TASK-061).

### BUG-031 — The run index does not see a hand edit of `run.json` — **Low**

Found 2026-09-23 by the TASK-052 review. The store's in-memory run index
(plan D3a) is dropped when the watcher reports a change under an agent's
`runs/`, but the watcher does not report modifications there (SPEC §7.5), so
a `run.json` edited by hand shows its old status until a restart or another
run change. `run.json` is runtime-owned, so this is rare. Fix: keep each
indexed run's `run.json` mtime and re-read an entry whose mtime changed, or
state the limit in SPEC §7. Phase 7 (TASK-061).

### BUG-032 — The Settings overlay leaves the shell reachable by keyboard — **Low**

Found 2026-09-24 by the re-review of Phase 6's final fix wave. Settings is an
overlay so that open file windows keep their drafts (I-3), but the shell and
the window layer under it are not `inert`: Tab reaches the hidden header, and
the Undo/Redo buttons still work there (only their keyboard shortcuts are
off). A keyboard user can undo a project edit while Settings covers the
screen. Fix: make the shell and the window layer `inert` while Settings is
open, and move focus into the overlay. Phase 7 (TASK-061).

### BUG-033 — Each resumed attempt re-does finished work, and a successful stage needs four attempts — **Medium**

Found 2026-09-24 in a live run (`glm-5.3-flash`), reported by the Assistant as
"the agent loops on verification". The run log does not show that. Checked
the same day against the evidence below.

What the run log shows, attempt by attempt (stage `10-extract`; the Assistant
raised the budget after each failure, history seq 8, 13, 15):

1. **Budget 20 000.** The extraction script ran with exit 0 on iteration 4
   (529 entries → 465 files, 19.5 MB), and the same call spent the budget
   (20 397). The agent had no turn left to call `finish_stage`. No loop: the
   budget the Assistant chose was too small for the work.
2. **Budget 40 000.** A resume starts with a new context. The agent read
   `index.md` (67 KB) and `extract_zip.py`, so each later call sent about
   24 000 prompt tokens. It ran the extraction again (the script deletes
   `extracted/` first), wrote `verify_extract.py`, and spent 52 865.
3. **Budget 90 000.** It read the files and `10-index.md` again, ran the
   extraction a third time, ran `verify_extract.py` (465/465 — the only
   verification run in the whole run), ran `inspect_zip.py` again, and spent
   114 229 (27 % over the budget: the rail is checked after a call, and one
   call cost about 26 000).
4. The Assistant appended two amendments to `rules.md` (history seq 17,
   00:31:50: "`10-index.md` is the deliverable" and a STOP condition) and
   resumed. The agent read `10-index.md` and called `finish_stage` in three
   iterations. Status `finished`, `ended_by: finish_stage`.

So the repeated work is the **extraction (three runs) and the file reads**,
not the verification. The causes, in order of cost:

- **A resume keeps the files but not the knowledge.** Each attempt starts
  with an empty context, does not trust the files the previous attempt made,
  and does the work again. The stage context does not tell the agent that
  this is attempt N, why attempt N−1 stopped, or what it left in the run
  folder.
- **One large `read_file` stays in every later prompt.** Reading a 67 KB
  index made each call cost about 24 000 tokens; three calls spent the 40 000
  budget. `read_file` has no size cap or head/tail default for agents.
- **The first budget was too small.** The Assistant set 20 000 tokens for a
  stage whose first reply alone was 2 325 completion tokens.
- **The rules and the output template disagree.** `rules.md` "Done when"
  names `index.md`; the agent's output template names `10-index.md`. The
  agent wrote both, and the first amendment exists only to fix this.

Also found:

- **The report's per-attempt line is cumulative.** Each section's header
  gives that attempt's spend, but its `outputs: …; N iterations; P prompt / C
  completion` line gives the stage total since attempt 1 (attempt 3 shows 14
  iterations = 4 + 3 + 7, and 179 601 prompt tokens). `run.json`
  `stages[].usage` and `iterations` (17, above `max_iterations` 14) are also
  cumulative, with no per-attempt figures. Say so in the line, or record each
  attempt.
- **The Assistant's own turn** that built this agent stopped on its budget
  too (227 995 of 200 000, `assistant.log` line 96).

Checked and correct: attempt 4 used the amended `rules.md` (its report quotes
the STOP condition); each exhausted attempt has its own `(FAILED)` section
with its spend; the scope gate refused `run_script` on `extract_zip.py`
(relative path) and on a `..` path. Only one model has been seen so far.

What to look into:

- **The resume context.** Give a resumed stage the attempt number, the
  previous attempt's stop reason and the run folder's file list, with the
  instruction to check what exists before it does work again.
- **`read_file` size.** A cap or a head/tail default for agent reads, with a
  note in the result when it is cut.
- **The system prompt.** Say that `finish_stage` is called as soon as "Done
  when" is met, and that a check which passed is not run again.
- **The scaffold and the Assistant.** The `rules.md` stub's "Done when" must
  name the same file as the output template; the Assistant must keep them
  in sync, and choose a first budget that fits the stage (or keep the
  default).
- **Loop detection.** Is a hint for repeated identical tool calls still
  needed once the items above are fixed? This run does not show one.
- **The model.** Repeat the run with a second model.

Evidence (in `projects/test/`; keep it until TASK-061 reads it):

- `agents/zip-unpacker/runs/20260924-001943/run.log`, `run-report.md`,
  `run.json`
- `agents/zip-unpacker/workflow/10-extract/rules.md` (the amended version)
- `history/log.jsonl` seq 8, 13, 15 (budgets 20 000 → 40 000 → 90 000) and
  seq 17 (the `rules.md` amendment)
- `assistant/assistant.log` lines 1–96 (turn `20260924-001814`, built the
  agent and raised the budgets) and 97 on (turn `20260924-002751`, amended
  the rules and resumed)

Phase 7 (TASK-061).

*Tally: 35 total (9 open, 26 done)*

---

## CR — Change Requests

### CR-001 — Track spec deltas found during implementation — **Low**

Standing entry: when implementation shows `Wocai/SPEC.md` is wrong or
under-specified, log the delta here and get the user's approval before code
diverges from the spec.

*Tally: 6 total (1 open, 5 done)*

---

## DOCS — Documentation

*Tally: 3 total (0 open, 3 done)*
