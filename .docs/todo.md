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
   - `start.cmd` (TASK-089): double-click it in File Explorer. A separate
     console opens. Change the VS Code project window: the console stays
     open. Push Ctrl+C: Wocai stops. If Windows asks to end the batch job,
     answer `Y`.

**Status (bring-up on a work computer, 2026-10-29):** step 1 is done without
the probe: setup, the sign-in and one short Assistant message work. Copilot
CLI 1.0.88 (WinGet) was used. Open: the probe, the checklist, one full demo
workflow, the manual checks of step 6. The probe and the demo use Copilot
requests, so run them only when the user asks.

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
  it imports the private name `scripts._active_processes` (a public helper would be better).
- `npm ci` reports 5 audit findings (1 moderate, 2 high, 2 critical) in the
  frontend dependency tree.
- From the re-review of the final fix (2026-10-28):
  - `reach_folders` (`backend/wocai/copilot/open_mode.py`, mode off) leaves out a reach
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
still at `eb12cbb`. Do this task first.

1. Nothing can leave the work computer (the user's ruling, 2026-11-06). So
   build the changes again here from the report: TASK-088 (done), TASK-089
   (done), TASK-090, BUG-049 (done) and BUG-051. The done items are in
   `.docs/todo_done.md`. The IDs, counts and
   test names in those entries come from that report.
2. The report is the only evidence of the work results. Run each check here
   again. What needs the work computer (the real Copilot, company SSO) stays
   in TASK-085.

#### TASK-090 — Confirm the test state after the changes — **High**

Results on this computer, 2026-11-06, after commit `697ea50` (Python 3.12.13):
backend 2,046 passed, frontend 1,244 passed, lint and build good, e2e 18 of 18
in three runs. Open:

- The last run at work (1,871 tests) ended with exit code 1:
  `test_a_project_with_a_non_ascii_id_downloads_and_exports_again` in
  `backend/tests/test_export_api.py` failed, and it passed alone in 1.84 s.
  Here it passed in both whole runs and in 25 of 25 runs alone, so the cause is
  not known. Get the error text from the work computer if it fails again.
- `npm --prefix frontend run e2e` failed one time in nine runs here: 17 passed,
  and in `redesign.spec.ts` (the import test) `createProject` did not see the
  canvas in 5 s. The seven runs after it passed 18 of 18. The cause is not
  known.
- Python 3.14 is not on this computer, so only the work computer can run the
  test change of `test_confined_windows.py` on it. Python 3.13 is not tested.

#### TASK-091 — The follow-ups of the bring-up — **Low**

- `npm audit` gives five findings: one moderate, two high, two critical. Review
  them before any deployment. No automatic audit fix was run.
- Replace the deprecated asyncio event-loop policy APIs before support for
  Python 3.16 (ten warnings in the backend run). `setup.ps1` has no upper limit
  for Python, and `backend/wocai/__main__.py` calls
  `asyncio.set_event_loop_policy`. So on Python 3.16 or later, setup can pass
  and the app can fail at start.

#### TASK-092 — Run Copilot in its sandbox — **High**

The user's request of 2026-11-06: IT will check the app, so isolate as much as
possible. Build this on `copilot-local` (the user's decision: no new branch).

The design is [`plans/copilot-sandbox-design.md`](plans/copilot-sandbox-design.md),
draft 2 of 2026-11-07, **approved on 2026-11-09** with option A and the build
before the probe at work. The build follows its §14. It
holds the measured facts F1 to F32, the findings of `architect` and
`security-expert`, the two options for how `wocai` reaches the app, and the
order of the work. Ten live requests were used on this computer (Copilot CLI
1.0.107, 25H2). None of this is proved on the work computer (1.0.88, 24H2).

Decisions of the user:

- Sandbox mode comes from a key in `app.json`, `defaults.sandbox`, boolean.
  **A missing key means sandbox on.** The key is temporary, for tests of both
  modes.
- In sandbox mode, no script runs through Wocai's executor: the Assistant's
  `run_script` tool and the UI's run of one script both go. The Assistant runs
  a script in its own sandboxed shell.
- MXC around the script executor (`wxc-exec.exe`) is parked.
- If the sandbox cannot start, the attempt stops. The UI shows the mode, and
  `run-report.md` records it (the user's approval of 2026-11-07).

Progress (design §14):

- Done: step 0 (BUG-055), step 2 (the SPEC and the rules), step 3 (the
  exchange folder, no HTTP and no token), steps 4 and 5 (the mode key, the
  mode holder `CopilotRunner.sandbox`, `Sandboxed` and `Open`,
  `copilot/open_mode.py`, the lists of a stage and a turn, stop 2, the
  flags, the short environment, the policy file in the attempt's home,
  `CreateRunsFolders`). The tests run in sandbox mode with the fake
  Copilot; the fake does not enforce the policy.
- Done: step 6 (stops 1 and 3 to 6, the runner's stop path,
  `SandboxWatch`). The checked versions are 1.0.107 only (run i): until
  `probe-sandbox.ps1` passes on the work computer and adds its version
  (1.0.88), each stage and each turn there stops with "Sandbox stop (the
  version)". The stop 3 words and the shell tool names are from two
  versions only; the probe checks them.
- For step 9 (from the code review of step 6): record Copilot's standard
  error, so the words of stop 3 follow what it says; check when Copilot
  writes the policy files against the first tool start; check whether
  `network.egress.default` of each policy is `deny` (then stop 4 can
  compare it); check whether a policy path has a `\\?\` prefix; check
  that `copilot --version` with the app's environment gives the version
  that runs with the attempt's environment; check the shell tool names and
  the place of the `builtin` folder for an npm install of Copilot.
- Unstable test: `test_a_flood_of_large_requests_does_not_hold_another_attempt`
  (`backend/tests/test_copilot_exchange.py`, a 1-second bound while two
  16 MiB requests are parsed) fails about 1 time in 8 when the computer is
  busy, on the code before step 6 too.
- Done: step 7 (scripts in sandbox mode were done in the fix round of
  steps 4 and 5; the report line `Sandbox: …; Copilot CLI …`, the
  `--share` move into the attempt folder, the copy of the session, policy
  and denial records with `WriteCopilotRecord`, and `RuntimeView.sandbox`
  and `RuntimeView.copilot_version`).
- Done: step 8 (the UI: "Sandbox on/off" in the toolbar, no script Run
  and no Scripts section of Settings in sandbox mode, the import warning
  by mode, the version read again after a run or a turn) and the build of
  step 9: `probe-sandbox.ps1` and `probe_sandbox.py` (Part A, tested with
  the fake), Step 6 of `.docs/copilot-connection.md` (Part A and Part B).
- The live run of `probe-sandbox.ps1` on the computer of the build
  (2026-11-10, approved by the user, 3 requests): every item GO on 1.0.107
  (design F33 to F35). Copilot reads a `.mcp.json` in the working folder
  when the folder is trusted, so the refusal of stop 2 stays.
- Open (step 9): Part B here, then Part A and Part B at work.
  `--available-tools` waits for the live check.
- Done before step 7 (security review of steps 4 and 5, H1): in sandbox mode
  `start_script` refuses with `sandbox_mode`, the turn has twelve tools, and
  both prompts have the lines of sandbox mode.
- The user's decisions of 2026-11-10 (from the reviews of steps 4 and 5),
  done: the two refusals of SPEC §8 are approved; the outputs of earlier
  stages and the copies of a stage run are read-only; stop 2 refuses a
  file that Copilot reads as its own settings (`.git`, `.github`,
  `.copilot`, `.claude`, `.vscode`, `.mcp.json`, `AGENTS.md`) in the
  working folder or above it in the project; the prompt of the current
  attempt is read-only, and SPEC §11 names the rename of a stage folder
  (F28). Open for step 9: test in `probe-sandbox.ps1` which of these
  files Copilot reads in a workspace (also with a fake `.git`), and
  whether `--secret-env-vars=HTTP_PROXY,HTTPS_PROXY` works as one flag
  (the user gave no preference; it waits for the probe).
- From the re-review of the fix round (2026-11-09), for step 9 and the
  user: a hard link inside a listed folder is not checked (only the files
  of the lists are): scan for it in stop 2, or write it in SPEC §11 and
  test it in `probe-sandbox.ps1`; the shape check of the sign-in keys
  allows any key name (keep only `host`, `login` and `kind` after the
  probe shows what the sign-in needs); the policy names a path as the
  caller spells it: test a case variant through `apply_patch` with the 8.3
  item of the probe.
- For step 6: run `check_lists` again at stops 4 and 6 (a junction swap
  keeps the name). For step 7: write the temporary file of each record in
  a folder that is on no list. For step 9: check whether the host and the
  sandbox share a temporary file in `tmp\`.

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

#### TASK-094 — Remove mode off and the script runs — **Low** (after TASK-092)

From the review of the sandbox design (2026-11-07). The key `defaults.sandbox`
is temporary. When it goes, delete `copilot/open_mode.py`, `Open`, the `match`
in `copilot_args` and the `isinstance` in `run_with_grant`. Then the whole
script-run feature is dead code, and the rule "no dead code" applies:
`start_script`, `_drive_script`, `LocalScriptExecutor.run`, `ScriptRecord`,
`kind="script"`, `script_section`, `script_header`, the `/script-runs` route,
`RunScriptDialog`, `ScriptDetail`, the script rails, and about 80 test
references in 12 files. `start_contained` and `kill_tree` stay: the Copilot
runner uses them. The user decides when.

#### TASK-095 — A button for the sign-in to Copilot — **Medium**

The user's request of 2026-12-07: make the connection to Copilot easier, with
a button that starts the sign-in. The design is in `Wocai/SPEC.md` §8, "The
sign-in to Copilot" (approved 2026-12-07), with §11 and §14. Facts:

- At work the sign-in was `copilot login --device-code`, with the full
  username (`<name>_VNE`) and the code typed in the browser by hand.
- Measured here with Copilot CLI 1.0.107 (2026-12-07): with no terminal and
  standard input closed, `copilot login --device-code` prints "To
  authenticate, visit https://github.com/login/device and enter code
  XXXX-XXXX", then "Waiting for authorization...", and waits. The trial was
  stopped before a code was entered.
- Not known until a real sign-in through the button: what Copilot prints at
  the end and its exit code at success (the design takes 0 as success), and
  the flow with the managed account at work.

Built on 2026-12-07 by an Opus subagent, with reviews by `code-reviewer` and
`security-expert` and one fix round: `backend/wocai/copilot/login.py`, the
three routes, `account` in the check, the panel in Settings → Copilot and
on the Copilot check page, the step "Sign in to Copilot" of the first run,
the `login` mode of the fake Copilot, the tests and the docs.

Open, from the reviews (the user decides):

- A user who signs in only with a token variable (`COPILOT_GITHUB_TOKEN`)
  has no stored account, so the first-run page opens at each load, and
  "Skip setup" is not remembered (SPEC §14). In sandbox mode such a sign-in
  does not work at all (SPEC §5).
- The UI has no frame protection (`Content-Security-Policy:
  frame-ancestors 'none'`, `X-Frame-Options: DENY` on `index.html`,
  `backend/wocai/api/static.py`). It did not have it before this task. A
  page of another site could put Wocai in a frame and make the user click
  a button. Not tested in a browser.
- The Origin guard accepts every loopback origin (`api/guard.py`), so a
  page of another local web server can start and cancel a sign-in (it
  cannot read the code). SPEC §11 says so now.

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
  the docs of the main line.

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

*Tally: 95 total (16 open, 79 done)*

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

### BUG-051 — WebSocket cancellation tracebacks after a stop — **Low**

`copilot-local`, seen on a work computer on 2026-10-29. The server stopped on
Ctrl+C, but it logged WebSocket cancellation tracebacks after the graceful
shutdown wait. Repeat the Ctrl+C check with the fix of BUG-049, and then find
the cause if the tracebacks stay. Shutdown handling did not change at work.

Also seen here on 2026-11-06, after the fix of BUG-049, at the end of `npm run
e2e`: `backend/wocai/api/ws.py` `event_socket`, at `await queue.get()`, gives
`CancelledError: Task cancelled, timeout graceful shutdown exceeded`. So the
tracebacks stay, and the socket's wait is where they start.

### BUG-054 — The file commands accept another spelling of an agent — **Medium**

`copilot-local`, from the fix round of BUG-053 (2026-11-07), found by reading
the code and not run. `WriteFile`, `DeleteFile`, `AppendFile` and `SaveCopy` have
no exact-name check. `PUT /file?path=agents/EXTRACTOR/workspace/x.md` writes in
the real folder, and the history entry holds that spelling. The undo guard
(`_agents_touched`) folds only the first folder and compares the agent as text,
so a revert of that entry passes during a live run. Decide whether these
commands use `require_exact_path` (the file surface also takes the user's own
paths), or whether the guard folds the agent name. Also open, smaller:

- A hand-edited node on `files` with `delete_backing` takes the whole folder.
  Only `.` and `agents` are refused.
- `GET .../runs/{id}` under another spelling reports a live run as `interrupted`.
  It writes nothing.
- The redo route shares `_guard` with undo, and only undo has a test.
- `list_projects` lists the projects root two times for each project (about 1 s
  at 500 projects, 120 ms at 100). Pass the root that `project_ids` has.

*Tally: 55 total (4 open, 51 done)*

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
