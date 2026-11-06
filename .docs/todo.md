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

### The `copilot-local` branch — **parts 1 and 2 built 2026-10-27; part 3 open**

This branch runs Wocai on native Windows with GitHub Copilot CLI as the only
AI (design `.docs/plans/copilot-local-design.md`, plan
`.docs/plans/copilot-local.md`). TASK-084, the build (Tasks 1–11), is done —
see `.docs/todo_done.md`. The phase sections after this one are the history
of the main line; the tasks there that name Docker, the worker, the project
environments or the model engine are main-line work and do not apply here.

#### TASK-085 — The connection at work (part 3) — **High**

Work for the user, on a work computer with Copilot CLI. Follow
`.docs/copilot-connection.md`.

1. Run `.\setup.ps1`, sign in to Copilot CLI, run `.\probe-copilot.ps1`.
2. For each checklist item (19.1–19.26) of `copilot-probe-report.md`, make
   the change that the item asks for (the event module, the flags, the deny
   rules, the fake Copilot), and fill "Results at work" in
   `.docs/copilot-connection.md`. Changes of SPEC text (the image note of
   19.18, a sign-in text or check of 19.20/19.21) need the user's approval
   first. Item 19.25 can add `--no-custom-instructions` to `copilot_args`
   (a new flag of SPEC §5: ask the user first).
3. Run the tests (`.docs/copilot-connection.md`, Step 3).
4. Run one demo workflow with the real Copilot (Step 4).
5. Record the Copilot CLI version in `README.md` (Step 5).
6. The manual checks that no automated test can make:
   - A real Ctrl+C in the window of `.\start.ps1` while a browser tab is
     open: Wocai stops within about 3 s ("Wocai stopped.").
   - A real Ctrl+C during `npm run e2e` (in `frontend`) while the browser
     tests run: Playwright and Vite stop, the backend stops, port 8701 is
     free, and no `%TEMP%\wocai-e2e-*` folder stays.

**Status (bring-up on a work computer, 2026-10-29):** step 1 is done without
the probe: setup, the sign-in and one short Assistant message work. Copilot
CLI 1.0.88 (WinGet) was used. Open: the probe, the checklist, one full demo
workflow, the two Ctrl+C checks. These use Copilot requests, so run them only
when the user asks.

#### TASK-086 — The deferred minors of the branch build — **Low**

From the reviews of Tasks 1–10 (each one checked against the code on
2026-10-27; still true) and from the final review and the security audit
(ruling R34, 2026-10-28). None blocks the demo, but the first item is
**high priority on work machines with OneDrive or an antivirus program**.

- **High priority.** A store write that Windows still refuses after the
  10 tries of `replace_with_retry` / `rename_with_retry` (a file that
  OneDrive, an antivirus program or the indexer holds) gives an unmapped
  500 (finding F4 of Task 1). Map it to an error envelope that names the
  file and says "try again", and look at a longer retry for these
  machines.
- The Origin guard (`api/guard.py`) accepts a loopback Origin on any port,
  so a page of another local server (another port of 127.0.0.1) can
  change state (audit L3). `WOCAI_ALLOWED_HOSTS` has no use while the app
  binds 127.0.0.1 only: decide to remove it or to keep it for a later
  bind.
- A read gate of the store checks names only: a Windows 8.3 short name
  (for example `CANVAS~1.JSO`) passes a check by name for a read (audit
  L8). Writes are not affected.
- Hashes (`--require-hashes`) for `backend/requirements.txt` and
  `requirements-docs.txt`; the versions are pinned with `==` now.
- An export has no scan for token forms: a workspace output, or a Copilot
  session file that Save a copy put into `files/`, can hold a GitHub token
  that a shell command printed, and the export takes both. Add a scan of
  the exported files for the token forms that the probe knows (`gh*_`,
  `github_pat_`, `NAME=value`), and refuse or warn.

- Tests: `tests/test_object_commands.py` (about line 198) patches the global
  `time.sleep`; patch `confined._MOVE_DELAY_SECONDS` instead. The
  held-file test of `tests/test_confined_windows.py` holds the file 0.2 s
  against a retry of about 0.45 s: a slow machine can make it flaky. The
  timeout test of `tests/test_local_scripts.py` can flake on a slow machine
  (use the `SLEEPING_CHILD` wait pattern). No test covers the drop of an
  output line over 16 MiB in `_read_events` (`wocai/copilot/runner.py`);
  the tail of such a line can parse as a raw event.
- Junctions by `is_symlink`/`S_ISLNK`: `store/user_config.py` (the list of
  users) takes a junction as a user; `store/commands/runs.py` (about lines
  218 and 245) checks `S_ISLNK`, which misses a junction (safe: `confined`
  refuses it later).
- `wocai/copilot/stage.py` `_folder_exists` catches every `PathError` and
  returns False (safe; catch only `not_found`, or say why); `list_dir`
  reads the whole folder only to test that it exists.
- `wocai/runtime/scripts.py`: the `project_root` parameter of
  `LocalScriptExecutor.run` is not used; the return value of
  `TerminateJobObject` is not checked; an `OSError` of `_active_processes`
  is not a `ScriptStartError`; `_SETTLE_S = 0.5` can read a slow console
  host as a left-over process.
- Dependency direction: `store/runstate.py` imports
  `runtime.scripts.ScriptLimits`, and `store/store.py` imports
  `settings.REPO` (`DEFAULT_EXPORTS_ROOT` is the same value as the
  setting's default).
- `wocai/copilot/runner.py`: `shutil.which` searches the cwd first on
  Windows (low risk); `CREATE_NEW_PROCESS_GROUP` has no comment (it is
  there so that CTRL_BREAK can reach Copilot, see copilot-connection 19.22).
- `wocai/cli.py`: a string value that really starts with `@` cannot be
  given inline (no `@@` escape).
- `wocai/assistant/tools.py`: the change mark of `run_script` is taken
  after its wait, so a direct edit during the script sorts before it.
- Frontend: StrictMode runs the first Copilot check twice in development;
  a late "not found" can replace the picker while the user types (at most
  20 s, one time); a `\\?\` path is read as UNC in `src/vscode.ts`; one
  weak assertion in `src/App.test.tsx` (about line 110).
- The probe (`probe_copilot.py`): the `redact` docstring says "a name in a
  sentence stays" (true only in the middle of a sentence); forms that it
  does not catch by name (a JSON `\t` escape after the name,
  `'GH_TOKEN' = 'abc'`, `Format-List` Name/Value rows, an old 40-character
  hex token in a sentence; `gh*_` and `github_pat_` values are always
  caught); sections 16 and 19.5 use different words for the same count;
  it imports the private names `CopilotRunner._env` and
  `scripts._active_processes` (a public helper would be better).
- `npm ci` reports 5 audit findings (1 moderate, 2 high, 2 critical) in the
  frontend dependency tree.
- From the re-review of the final fix (2026-10-28):
  - `_reach_folders` (`backend/wocai/copilot/stage.py`) leaves out a reach
    folder that is inside an own folder, but not one that holds an own
    folder. A hand-edited `canvas.json` with an Input at `notes.md` gives
    `write(<project root>)`; at `agents/<a>/x.md` it gives
    `write(agents/<a>)`. If a folder rule also covers the files under it
    (probe 8.5), the stage cannot write its workspace (fails closed). Refuse
    such an Input in `resolve_wiring`, or leave out the rule when an own
    folder is in the reach folder.
  - `_folder_exists` (`stage.py`) catches every `PathError`, so a workspace
    that is a junction is reported as "missing". Name a link as a link.
  - `AssistantService.stop` (`backend/wocai/assistant/service.py`): check
    `_stopping` at the start of `supervise`, and skip the 10 s settle wait
    when `_stopping` is set.
  - F12: wait only for the mutating `wocai` calls at the end of a turn, so a
    cancel during `wait-for-run`, `get-run-status` or `get-canvas` ends at
    once.
  - `stage_prompt` gets the attempt number from two places (`attempt`, and
    `previous.attempt + 1` in `_resume`): use `attempt` in both.
  - `ToolCall.arguments` (`backend/wocai/tooltypes.py`): `dict[str, Any]`.

#### TASK-087 — Bring the changes of the work computer into this repo — **High**

The bring-up of 2026-10-29 changed a copy of the repo on a work computer. This
repo has only the user's report of those changes: `origin/copilot-local` is
still at `eb12cbb`, and `start.cmd` is not here. Do this task first.

1. Nothing can leave the work computer (the user's ruling, 2026-11-06). So
   build the changes again here from the report: TASK-088, TASK-089, TASK-090,
   BUG-049 (done, in `.docs/todo_done.md`) and BUG-051. The IDs, counts and
   test names in those entries come from that report.
2. The report is the only evidence of the work results. Run each check here
   again. What needs the work computer (the real Copilot, company SSO) stays
   in TASK-085.

#### TASK-088 — Setup: Python 3.12 or later, and a portable Node — **High**

Work-computer change. The tested versions are Python 3.14.3, Node 24.22.1 and
npm 11.19.1, with no change of the pinned Python packages.

- `setup.ps1` uses `py -3` for the version check and for the environment. It
  accepts Python 3.12 or later, and an existing `.venv` with such a version.
- `setup.ps1` prefers the portable `node.exe` and `npm.cmd`
  (`.libs/node-v24.22.1-win-x64` at work). It adds their folder to the PATH of
  the process only while npm runs, and a `finally` block restores that PATH.
  The user and system PATH do not change.
- Decide how the setup finds the folder: one fixed name, or any supported
  version under `.libs/`. Add the folder to `.gitignore`: `.libs/` is not in
  it now.
- `backend/tests/test_confined_windows.py`: the fake `os.stat_result` excludes
  duplicate positional fields, because Python 3.14 refuses them. The production
  path checks do not change.
- `backend/tests/test_scripts_ps1.py` expects the text "Python 3.12" and must
  change with the setup. Add tests for competing Node tools on PATH, and for
  the PATH restore after a good and a failed npm step.
- Update the docs that say Python 3.12: `.claude/CLAUDE.md`, `AGENTS.md`,
  `README.md`, `Wocai/USER-GUIDE.md`, `Wocai/SPEC.md` (a spec change: the user
  approves it first).

#### TASK-089 — `start.cmd`, and the sign-in of a managed account in the docs — **Medium**

Work-computer change.

- `start.cmd` calls `start.ps1` from a separate console, for a double-click in
  File Explorer. It keeps the final output visible and returns the exit code.
  The change of a VS Code project window does not close that console. Six batch
  tests use a fake app and check error visibility, exit codes, folders,
  environment values, and paths with spaces, `&` and `!`.
- Manual check, which the batch tests cannot prove: a double-click, a VS Code
  window change, and Ctrl+C (Windows can ask to end the batch job: answer `Y`).
- `Wocai/USER-GUIDE.md`, `AGENTS.md`, `.docs/copilot-connection.md`:
  - `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1`. This
    changes the policy for that process only.
  - `copilot login --device-code`. For a managed account on GitHub.com: type
    the full username with its `_SHORTCODE` part, select **Sign in with your
    identity provider**, and finish the company SSO and MFA. The tested account
    needed no `--host`.
  - A good version check does not prove the sign-in or the right to make model
    requests. Only an Assistant message proves them, and it uses a request.
- `README.md`: the tested Copilot CLI version is 1.0.88.

#### TASK-090 — Confirm the test state after the changes — **High**

- Run the whole backend suite here. The last run at work (1,871 tests) ended
  with exit code 1: `test_a_project_with_a_non_ascii_id_downloads_and_exports_again`
  in `backend/tests/test_export_api.py` failed, and it passed alone in 1.84 s.
  Find out why. Export code did not change. Until then, a clean suite is not
  confirmed.
- Run the frontend tests, lint and build, and `npm --prefix frontend run e2e`.
  The browser suite did not run at work.
- Python 3.12 and 3.13 were not tested on the work computer. Test at least
  Python 3.12, the minimum.

#### TASK-091 — The follow-ups of the bring-up — **Low**

- `npm audit` gives five findings: one moderate, two high, two critical. Review
  them before any deployment. No automatic audit fix was run.
- Replace the deprecated asyncio event-loop policy APIs before support for
  Python 3.16 (ten warnings in the backend run).

#### TASK-092 — Run Copilot in its sandbox — **High** (a new branch)

The user's request of 2026-11-06: IT will check the app, so isolate as much as
possible. Build this on a new branch, `copilot-sandbox`, made from
`copilot-local` after TASK-087 to TASK-090. No design is written yet.

Decisions of the user:

- Sandbox mode comes from a key in `app.json` (`defaults`), proposed name
  `sandbox`, type boolean. **A missing key means sandbox on.** The key is
  temporary, for tests of both modes: delete it and the mode without a sandbox
  later.
- In sandbox mode, no script runs through Wocai's executor: the Assistant's
  `run_script` tool and the UI's run of one script both go. The Assistant runs
  a script in its own sandboxed shell.
- MXC around the script executor (`wxc-exec.exe`) is parked.

Open before the design:

- The work computer: Windows 11 Enterprise 24H2, build 26100.9711, Copilot CLI
  1.0.88. GitHub's docs name 25H2 and 26H1; the MXC docs also list 24H2 up to
  build 26100.9550, so this build can be supported. `copilot help sandbox` shows
  its manual, and `/sandbox policy` says that sandboxing is off and that no
  policy is in force. Live result there: with `--sandbox --allow-all
  --no-ask-user`, the sandbox blocked a shell write to the parent folder of the
  working folder. Without `--allow-all-paths`, Copilot's own permission check
  refuses such a write first, and nobody can approve it with `--no-ask-user`.
- A live test on this computer (it uses requests, so only when the user says):
  loopback from the sandbox to `127.0.0.1`, `--add-dir` in the sandbox,
  `--allow-all-tools` with the sandbox, no bypass with `-p` and `--no-ask-user`,
  `wocai.exe` and Python of `<repo>\.venv` in the sandbox, and what `--sandbox`
  does on a Windows version that cannot run it.
- How `wocai` reaches the app with no local network: a request file (preferred
  now), the SDK's custom tools, or `127.0.0.1` with "Allow local network".

#### TASK-093 — Connect to the company's MCP tools — **Low** (waits for the company)

The user's note of 2026-11-06: the company plans to open MCP access to its own
tools, so Wocai can need them. Do not build this before those servers exist.
A design needs these answers from IT: the server type (remote or local), the
sign-in, and which tools can change data.

- `--allow-all-tools` also allows each MCP tool that Copilot has configured,
  with no approval. Decide which tools an agent and the Assistant can use
  (`--allow-tool`, `--deny-tool`, `--available-tools`). Do this in
  `copilot_args`, and check how the allow list and TASK-092 work together.
- GitHub's docs say that remote MCP servers are never sandboxed. Tell IT this.
- `-p --no-ask-user` cannot do an interactive sign-in. The sign-in must be
  ready before a stage or a turn starts.
- Selecting servers per agent changes `agent.json` and the SPEC, so the user
  approves that first.

### Main line: Phase 1 — Skeleton (project store, canvas, no LLM) — **complete**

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
2026-10-18). Not scheduled in a phase. On the `copilot-local` branch,
TASK-062, TASK-072, TASK-073 and TASK-075 are main-line work: they name
parts that this branch does not have.

#### TASK-070 — Chain run — **Low**

From 8C's principle. Run this agent, then each agent downstream, in order.

#### TASK-072 — Remote Docker host — **Medium** (main line only)

From 8A/8B: a host-folder volume option (TrueNAS datasets), the Docker host
in the VS Code link (Dev Containers over SSH; probe first), authentication
and HTTPS, and closing the path from a script to the published port.

#### TASK-062 — Vision attachments — **Low** (main line only; on this branch the image question is item 19.18 of TASK-085)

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

#### TASK-073 — Agents install packages — revisit after use (8C design backlog) — **Low** (main line only)

From the 8C design's backlog. In 8C, only the human and the Assistant
change the project environment; agents do not. The user is not sure that
this is correct. Look at it again after real use of 8C. If agents must
install packages, decide how (a tool that edits `requirements.in` and
syncs, or an agent-only environment), and how that agrees with the rule
that a live run refuses a Sync. Needs a spec ruling.

#### TASK-075 — Define the Phase 10 (users) plan — **Deferred 2026-10-18 by the user** (was High; main line only)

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

*Tally: 93 total (16 open, 77 done)*

---

## BUG — Defects

### BUG-046 — A held file or a too-long name gives an unmapped 500 — **Low**

`copilot-local`, from the review of Task 1 (F4) and its fix round. When a
store write still gets `PermissionError` after the 10 tries of
`replace_with_retry`/`rename_with_retry` (an antivirus or the indexer holds
the file), and when Windows refuses a name as too long (`EINVAL`, WinError
123), the API answers 500. `backend/wocai/main.py` `_STATUS_FOR_ERRNO` maps
only `ENOENT`, `ENOTDIR`, `EISDIR` and `EEXIST`. Map them to named codes
(for example "the file is held open by another program; try again"), with
a test each. SPEC §11 ("Known limits of the branch") says only that such a
write "gives an error"; `.docs/architecture.md` ("Known limits") names the
500.

### BUG-048 — A script run's command line uses POSIX quoting — **Low**

`copilot-local`, from the review of Task 2 (M7). `backend/wocai/runtime/runs.py`
(about line 1304) writes the command line of a script run into the report
and `run.log` with `shlex.join`, which quotes for a POSIX shell. On Windows
the process gets its arguments as `subprocess.list2cmdline` quotes them.
The record does not say what Windows ran when an argument holds a space or
a quote. Use `list2cmdline`, with a test.

### BUG-050 — A stage removed from the canvas can still run — **High**

`copilot-local`, seen on a work computer on 2026-10-29. Open and blocking there:
an orphaned stage 30 stops stage 40.

- The user asked the Assistant to move a comparison into a separate agent. The
  Assistant removed the nodes but kept their workflow folders (`55-compare`,
  `60-compare`), and it said again and again that the removal was not complete.
  `30-verify-gt` stayed too. A temporary `25-verify-gt` did not remove it.
- Cause: `remove_node` (`backend/wocai/assistant/tools.py`) keeps the backing
  folder unless `delete_backing` is true. The runner finds stages from the
  workflow folders, not from canvas nodes. The stage-run planner is correct: it
  needs every earlier workflow folder.
- After the node is gone, the Assistant has no way to remove the folder:
  `remove_node` needs a node id. `DeleteStage` and its DELETE route remove a
  stage by agent and folder through the store, but no Assistant tool uses them.
- Expected: for a request to remove or move a stage, the Assistant checks the
  canvas and the executable stage list before it reports success. It states
  clearly when a removal is on the canvas only. Run outputs and history do not
  change.
- Also check that the UI shows a workflow folder with no node. "The canvas
  never lies" must apply here. This was not checked.
- A new tool (for example `delete_stage` with `wocai delete-stage`) changes the
  twelve tools and SPEC §6a, so the user approves it first. Repair the blocked
  project only when the user asks.

### BUG-051 — WebSocket cancellation tracebacks after a stop — **Low**

`copilot-local`, seen on a work computer on 2026-10-29. The server stopped on
Ctrl+C, but it logged WebSocket cancellation tracebacks after the graceful
shutdown wait. Repeat the Ctrl+C check with the fix of BUG-049, and then find
the cause if the tracebacks stay. Shutdown handling did not change at work.

*Tally: 51 total (4 open, 47 done)*

---

## CR — Change Requests

### CR-001 — Track spec deltas found during implementation — **Low**

Standing entry: when implementation shows `Wocai/SPEC.md` is wrong or
under-specified, log the delta here and get the user's approval before code
diverges from the spec.

*Tally: 19 total (1 open, 18 done)*

---

## DOCS — Documentation

*Tally: 3 total (0 open, 3 done)*
