# Copilot sandbox: design (TASK-092)

**Status:** approved by the user on 2026-11-09, with option A (§5.1) and the
build before the probe at work (§14 step 1 moves to the end).
Draft 1 was reviewed by `architect` and `security-expert`. Their findings and a
further live run are in this draft.
**Branch:** `copilot-local` (the user's decision of 2026-11-06: no new branch).
**Governs:** `Wocai/SPEC.md` §5, §6, §6a, §8, §10, §11, §12 and
`.claude/rules/rules.md`. After approval, the changes of §13 go into those
files before the code.

## 1. Purpose

IT will check Wocai, so each stage attempt and each Assistant turn must run in
the strongest isolation that Copilot CLI gives. The aim: a person can read one
record and see what Copilot could reach during one attempt.

Today Wocai gives no isolation (`--allow-all-tools` lets Copilot do what the
user can), and SPEC §11 says so.

With this design:

- **The operating system enforces the limits for shell commands**, and so for
  every script that they start.
- **Copilot's own file tools are not OS-sandboxed.** They run in Copilot's host
  process and follow the same lists on what the manual calls a "best-effort
  basis". The live runs show that they keep to the lists (F9, F24), but that is
  a behavior of Copilot, not a limit of the operating system.
- **Copilot's host process is not sandboxed.** It uses the network for model
  calls.

## 2. What was measured

All results are from 2026-11-07, on this computer: Windows 11 Pro 25H2, build
26200.9711, Copilot CLI 1.0.103 and then 1.0.107, a Copilot Free account. Ten
requests were used, one of them wasted by an error in the test harness. None of
this was run on the work computer (24H2, Copilot CLI 1.0.88): §11 gives the
check for that computer.

| # | Fact | Evidence |
|---|---|---|
| F1 | Copilot writes each session's policy to `<COPILOT_HOME>\session-state\<id>\policies\*.json`, two or three files. A person can read them. | Runs a to i |
| F2 | `COPILOT_HOME` with its own `settings.json` sets the policy of one process. It does not touch `~/.copilot`. | Runs d to i |
| F3 | The sign-in works from a `COPILOT_HOME` whose `config.json` holds only `loggedInUsers` and `lastLoggedInUser`. | Runs h, i |
| F4 | `allowDevToolAccess: false` removes all `PATH` folders and all tool folders from the policy. Copilot still adds: `session-state\<id>\files` (read-write), `events.jsonl`, `home\logs` and its `builtin` folder (read-only), and Temp unless `--disallow-temp-dir`. | Runs d, e, i |
| F5 | With F4: no read and no write outside the lists, for `.ssh`, `Documents`, `.gitconfig`, `~/.copilot`, the repo and a sibling folder. | Runs e, f |
| F6 | `readonlyPaths` works for a folder and for one file, also inside a read-write folder: read works; write, delete and rename fail. | Runs g, h |
| F7 | `deniedPaths` works inside a read-write folder: also no read. | Run g |
| F8 | **Side effect:** a denied path that does not exist becomes an **empty folder**, and it stays. So Wocai does not use `deniedPaths`. | Run g |
| F9 | The file tools follow the lists: `apply_patch`, `view` and `web_fetch` give "Outside the sandbox's writable paths", "readable paths" and "Sandbox blocks outbound network access". | Runs f, h, i |
| F10 | `allowLocalNetwork: true` opens `127.0.0.1`. Internet and a LAN address stay blocked. | Run e |
| F11 | `allowLocalNetwork: false` and `allowOutbound: false`: no outgoing socket works, also not loopback. Copilot's model calls still work: they come from the host process. | Runs f, g, i |
| F12 | The default `--sandbox` policy blocked loopback, and it had a local proxy for git and `gh`. | Run c |
| F13 | With `addCurrentWorkingDirectory: true`, the git root of the working folder and `.git` are read-write (1.0.107). | Runs b, c, h |
| F14 | **Copilot updated itself** from 1.0.103 to 1.0.107 between two runs, and the policy changed. `--no-auto-update` did not go back to 1.0.103. | Runs a, b, d |
| F15 | The `.venv` needs its base Python on the read list. `wocai.exe` also needs `<repo>\backend\wocai` (editable install). | Runs a, c, e, f |
| F16 | Wocai's Job Object ends a sandboxed process at the time limit. No process stayed. | Run g, the real `CopilotRunner` |
| F17 | Two sandboxed Copilots at one time, each with its own lists: the end of one does not break the other. No ACL mark and no `Packages\sandbox.*` folder stay after a run. The two runs shared only read-only paths. | Run g |
| F18 | `--secret-env-vars=NAME` removes a variable from the sandbox. Other variables are inherited. | Runs c, e, f |
| F19 | `--disallow-temp-dir` with `TEMP` set to a folder of the attempt closes the real `%TEMP%`. Python works. | Runs f, g, i |
| F20 | Each `tool.execution_complete` of a shell has `toolTelemetry.properties.sandboxApplied: "true"`. A file tool event does not have it. | Runs a, h, i |
| F21 | With `allowBypass: false` and `--no-ask-user`, the shell tool showed no opt-out, and the write outside failed. | Run f |
| F22 | **Names and sizes stay visible:** `enumeratePaths` lists `C:\` and `D:\`, so sandboxed code can list file names and read file sizes on the disks. It cannot read the files. | Runs c, e, f, i |
| F23 | PowerShell prints "InitializeDefaultDrives ... failed" at each sandboxed shell start. The command still runs. | All runs |
| F24 | With `--allow-all-paths`, `view` and `apply_patch` still refuse a path that is on no list, and also the same path through a junction that exists. The planted text did not reach the model. | Run i |
| F25 | `addCurrentWorkingDirectory: false` in a git repo: the git root is on no list, and a write there fails. Copilot starts with a project root that is not read-write. | Run i |
| F26 | The app replaces a read-only file during a live session, with the temporary file in a read-only folder or beside the target. The file stays read-only for the sandbox after each replace. | Run i |
| F27 | The exchange works in both directions: the sandbox writes a request, the app moves it to its own folder and answers, and the sandbox reads and removes the answer. | Run i |
| F28 | **Limit:** a folder that holds a read-only file can be renamed when its parent is read-write. Run i renamed `agents\a`, which held the read-only `agent.json`. | Run i |
| F29 | In the sandbox: `mklink /J` failed and a directory symlink failed (privilege). `CredEnumerateW` gave access denied. DNS failed. A UNC path gave "Network access is denied". HKCU read and write failed. `OpenClipboard` failed. | Run i |
| F30 | In the sandbox: `bind` and `listen` on `127.0.0.1` worked, although the policy has `ingress: deny`. Nobody tried to connect. The names of 528 named pipes can be listed. | Run i |
| F31 | The sign-in and the model calls work with a short list of environment variables. | Run i (no proxy on this computer) |
| F32 | `--share` works with a path in a folder that no list names, because the host process writes it. It prints "Session exported to" on standard error. | Run i |
| F33 | `probe-sandbox.ps1` with the built Wocai (policy, flags, short environment, stops): every item GO on 1.0.107, 25H2. The shell was refused a write outside the lists, a read on no list, a read through a junction, a write by the 8.3 short name, Credential Manager, DNS, a socket, a UNC path and a mapped drive; the file tools (`view`, `create`) were refused the same paths; three policy files passed stop 4. No SSH agent ran. | Probe of 2026-11-10 |
| F34 | Copilot reads a `.mcp.json` in its working folder. It skipped it only because the folder was "not trusted", and it named `trustedFolders` in the `config.json` of its home (Wocai copies only the two sign-in keys). The planted instruction files and a fake `.git` had no effect. | Probe of 2026-11-10 |
| F35 | The tool names that Copilot used: `view`, `create` (file tools) and `powershell` (the shell). Standard error held only "Session exported to" and the `.mcp.json` warning: no line about the sandbox. | Probe of 2026-11-10 |

## 3. The user's decisions

- `app.json` `defaults.sandbox`, boolean. **A missing key means sandbox on.**
  Any other value is `invalid_config`. It is not in Settings, and a change
  needs a restart. The key is temporary: delete it and the mode without a
  sandbox later.
- On: `--sandbox`. Off: `--no-sandbox`.
- In sandbox mode, Wocai's script executor does not run: the Assistant's
  `run_script` and the UI's run of one script go. A script runs in the
  sandboxed shell of Copilot.
- MXC around the script executor is parked.
- The SDK is not used to turn on the sandbox.
- If the sandbox cannot start, the attempt stops. Copilot never runs without
  it on purpose. The UI shows the mode. `run-report.md` records the mode.

## 4. The policy of one attempt

### 4.1 One folder for each attempt and each turn

A policy is per `COPILOT_HOME` (F2), and each attempt needs its own lists. So
the store makes this folder before Copilot starts, with a short random name:

```
<config root>\attempts\<random>\
  home\settings.json   the policy
  home\config.json     the two login keys only (F3)
  calls\               the exchange (§5): read-write for the sandbox
  taken\               the exchange: the app's own, on no list
  tmp\                 TEMP and TMP of the attempt (F19)
  session.md           --share: the host writes it (F32), the store copies it
```

- `settings.json`, `config.json` and `taken\` are on no list, so sandboxed code
  cannot change its policy. Copilot adds the items of F4 by itself.
- The store reads the login keys from `$env:COPILOT_HOME` of the app, else
  `~/.copilot`. It keeps the two keys only, so a token cannot come across.
- The folder goes at the end. `rmtree` retries, and a failure is a log line.
  At start, the app removes old folders and skips a folder that is held, so a
  second app does not break the attempts of a first app.
- Mode off makes `calls\` too, and no policy.

The fixed part of `settings.json`:

```json
{
  "autoUpdate": false,
  "sandbox": {
    "enabled": true,
    "addCurrentWorkingDirectory": false,
    "allowDevToolAccess": false,
    "allowBypass": false,
    "auth": { "git": false, "gh": false },
    "sandboxMcpServers": true,
    "sandboxLspServers": true,
    "sandboxExtensions": true,
    "userPolicy": {
      "network": { "allowOutbound": false, "allowLocalNetwork": false },
      "filesystem": { "readonlyPaths": [], "readwritePaths": [], "deniedPaths": [] }
    }
  }
}
```

### 4.2 The flags and the environment in sandbox mode

`copilot_args` stays the only place of the flags.

- Added: `--sandbox`, `--no-auto-update`, `--disallow-temp-dir`,
  `--allow-all-paths`, `--disable-builtin-mcps`, `--no-custom-instructions`,
  `--available-tools <list>`.
- Removed: `--add-dir` and `--deny-tool write(...)`. The policy holds the
  lists, because an `--add-dir` folder is always read-write.
- `--share` names `session.md` of §4.1.
- `--allow-all-paths` turns off Copilot's text-based path check, so the policy
  is the one limit (F24). **If §11 shows that a file tool leaves the lists,
  Wocai takes the file tools out of `--available-tools`**, and the shell is the
  only way to read and write.
- `--available-tools` is an exact list, so IT can read what Copilot can use.
  The names come from the live check.

**The environment of the host is a short list** (F31): the Windows variables,
`PATH` (the `Scripts` folder of `.venv` and the Windows folders),
`COPILOT_HOME`, `TEMP`, `TMP`, `PYTHONUTF8`, `PYTHONDONTWRITEBYTECODE`,
`VIRTUAL_ENV`, `COPILOT_AUTO_UPDATE=false`, and the proxy and certificate
variables of the app (`HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY`,
`NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE`), which a work computer can need. So
`GIT_DIR`, the `GITHUB_COPILOT_*` and other `COPILOT_*` switches, and tokens do
not come across. Copilot gets its sign-in from its own store. A sign-in by
environment token (`GH_TOKEN`) does not work in sandbox mode.

In mode off, flags and environment stay as they are today, with `--no-sandbox`
added.

### 4.3 A stage attempt

The working folder is the workspace.

| List | Paths |
|---|---|
| `readwritePaths` | The workspace; the run folder; `calls\`; `tmp\` |
| `readonlyPaths` | `<repo>\.venv`; `<repo>\backend\wocai`; the base Python (`sys.base_prefix`); the stage's `workflow/<stage>/scripts`, when it exists; **each input file and each upstream output file** (not their folders); each output of an earlier stage and each copy of a stage run (the user's decision of 2026-11-10); the run's `run.json`, `run-report.md` and `run.log`; the folder of each finished stage; the prompt of this attempt and the files of older attempts of this stage |
| On no list: no access | `canvas.json`, `history`, the agent's `agent.json`, other agents, other projects, everything else |

### 4.4 An Assistant turn

The working folder is the project folder, and it is **not** read-write (F25).
So `.git`, `AGENTS.md`, `.github` and the temporary name of `canvas.json` are
closed in the project root.

| List | Paths |
|---|---|
| `readwritePaths` | `files`; `agents`; `calls\`; `tmp\` |
| `readonlyPaths` | `<repo>\.venv`; `<repo>\backend\wocai`; the base Python; `canvas.json`; the `assistant` folder; each `agents\*\agent.json`; each `agents\*\runs` |
| On no list: no access | `history`, other projects, everything else |

- Each entry must exist when the turn starts (`readonlyPaths` of a missing path
  is not proved). `CreateAgent` makes `runs`, and a turn's start makes it for an
  agent that has none.
- This closes an old gap: today, `_deny_writes` of `assistant/service.py` says
  that "the rules and the instructions are the only guard" for `history`.
- **Limits that stay (§12):** an agent that the turn makes has no entries until
  the turn ends. A rename of `agents\<a>` opens that agent's `agent.json` and
  `runs` to the shell (F28). The watcher records `agent.json`, not `runs`.
  Both stay inside the project.

### 4.5 The check of the lists

Each path must be in the project (`resolve_in_project` and its link check), or
be one of the fixed roots: `<repo>\.venv`, `<repo>\backend\wocai`, the base
Python, or the attempt's own folder. Any other path fails closed.

## 5. How `wocai` reaches the app

The sandbox can run with no socket (F11). So `wocai` needs another way to reach
the app, or the sandbox needs the local network. **The user decides this.**

### 5.1 Option A, the exchange folder (recommended)

`wocai` writes `calls\<128 random bits>.request.json` (a temporary name, then
a rename) and waits for `<same>.response.json`. One small task for each attempt
and turn checks `calls\` each 100 ms. It starts and ends in `run_with_grant`.

The rules, all required:

1. **No token.** The attempt's task holds its `Grant`, so the folder names the
   author. `WOCAI_TOKEN`, `tokens.py` and the token error codes go. "Tokens are
   in memory only" stops being a rule, because no token exists.
2. **Move first.** The task renames a request into `taken\` and reads it only
   from there. If the rename fails, it does not dispatch. So a request runs one
   time, and a held file cannot run again. A request that stays held for about
   5 s is given up with an error answer, so `wocai` does not wait until the
   time limit. (Added in fix round 2 of step 3.)
3. **One task for each request.** The check never waits for `dispatch`, so a
   `wait_for_run` of 600 s does not stop other calls. In-flight calls are
   capped for each attempt.
4. **Regular files only.** The check uses `lstat`, a `fullmatch` of the name,
   and no reparse point. It caps the files read in one check.
5. **Size and shape.** Read to 32 MiB plus one byte. Validate with a typed
   model. JSON that does not parse, a wrong shape and each exception of
   `dispatch` give an error answer. `wocai` never waits with no answer.
6. **Answers.** Write in `taken\`, then rename into `calls\`, in a worker
   thread, never on the event loop. A refused write or rename (a virus
   scanner holds the file) is tried 3 times, 100 ms apart, with no sleep on
   the event loop. Accept a folder that is gone. (Changed in fix round 1 of
   step 3: one try lost an answer, and `wocai` then waited until the time
   limit.)
7. **The end.** When the attempt ends, the task stops, and calls in flight are
   not cancelled, so `_RecordFirst.settled` stays as it is. A request found
   after the end gets the error answer of a dead attempt, as a dead token does
   today. If `calls\` is gone, `wocai` exits 3.

The app writes `calls\tools.json` one time, so `wocai tools` and each call need
no extra exchange.

The exchange replaces HTTP in **both** modes. `api/copilot.py`, `WOCAI_URL` and
`Settings.base_url` go, so there is one path, and nothing remains to delete
when mode off goes. `wocai` still needs no third-party package. The file names
are in `cli.py` and in the store, with a "keep equal" note and one round-trip
test, because `cli.py` must not import the store.

Sandboxed code sees only the `calls\` of its own attempt. A forged answer can
only mislead the `wocai` of the same attempt, and it records nothing in the
app.

Cost: 18 test and helper files change, with about 12 to 15 test bodies to
rewrite. The suite gets simpler: most tests no longer need a uvicorn thread.

### 5.2 Option B, the local network

`allowLocalNetwork: true`, and `wocai` stays on HTTP. This is a very small
change, but a sandboxed process can then reach **every** service on
`127.0.0.1`. The policy has no port list. Wocai's normal API routes have no
token, and `OriginGuard` passes a request with no `Origin`. So a sandboxed
script can do what the UI can, for example change the path of Copilot in
Settings, so that the next attempt starts its program with no sandbox. All
routes would need a sign-in, which is a non-goal of this branch.

(Read in the code. Nobody ran such a call.)

### 5.3 Recommendation

**Option A.** IT gets one true sentence: "A sandboxed process has no outgoing
socket. Copilot's host process and its model calls do use the network."

## 6. Scripts in sandbox mode

- `run_script` and its spec are not in the toolset, so `wocai tools` shows
  twelve tools. The prompt says to run a script in the shell, with `tmp\` for
  temporary files. In mode off, it stays thirteen.
- `RunManager.start_script` refuses with `sandbox_mode`. The route and the tool
  both reach it. The UI hides the two entry points (`ObjectNode.tsx`,
  `FileWindow.tsx`) and the Scripts rails, which would lie.
- A script in the shell uses the Python of `.venv`, and no internet, no local
  network, no `git` and no `node` (F4). A script that needs one of these fails,
  and that is a result for Copilot. The prompts say so, and they say to ignore
  the PowerShell line of F23.
- A script cannot change `.venv` (F5), so `pip install` fails.
- Stage runs stay: they go through Copilot.

## 7. Stops

These checks **detect and limit**. Only 1 and 2 come before Copilot starts. The
others can come after a first command ran, so they cannot prevent that command.
§12 says so.

Each stop ends the attempt or the turn with `copilot_error` and a reason. No
new `ended_by` value is needed.

1. **The version.** Before each start, `copilot --version` must be on the list
   of versions that passed `probe-sandbox.ps1` (a constant in
   `copilot/sandbox.py`). This also stops a silent update (F14), and a version
   where `--sandbox` is off behind a feature flag.
2. **The lists** (§4.5).
3. **Standard error, live.** A line that says that the sandbox is unavailable
   or ignored stops the attempt at once.
4. **The policy, at the first tool start.** `policies\*.json` must exist, and
   each effective list must equal Wocai's lists plus the items of F4. An extra
   path stops the attempt. This catches F13 and a change of behavior.
5. **The shell.** `events.py` matches `tool.execution_start` and
   `tool.execution_complete` by `toolCallId`, and it knows the shell tool names.
   A shell complete without `sandboxApplied: "true"` stops the attempt. A shell
   start with no complete counts as a failure at the end. So does a dropped
   line.
6. **The end.** Before `_outcome`, the app compares all policy files again. A
   sandbox stop comes **first** in `_outcome` of a stage and of a turn, so a
   recorded `finish-stage` cannot hide it.

The runner needs a new stop path: a flag that races `ended_in_time` and calls
`kill_tree` at once, and a `CopilotRun` field for it. Today an `on_event`
failure waits for the end of the run.

## 8. Show the mode, and keep the trail

- `create_app` reads the mode one time and puts it on the runner. So a change
  needs a restart.
- `Defaults.sandbox` is a `StrictBool`. **No save adds or removes the key:**
  `PUT /api/config/app` and `sharedSettings.ts` do not carry it, and
  `save_app_settings` keeps what the file holds. After the key is deleted
  later, an old file gives `invalid_config`, as the rules say.
- `GET /api/runtime` (`RuntimeView`) gives `sandbox: boolean`, and the
  observed Copilot version.
- The UI shows "Sandbox on" or "Sandbox off" in the status of the app, with a
  warning color for off.
- Each stage section of `run-report.md` has `Sandbox: on` or `off` and the
  Copilot version. `on` comes from what stop 6 observed, not from the config.
- At the end, the store copies `policies\*.json`, `denials.json` and
  `session.md` to the attempt's records: `<run>\<stage>\sandbox-*` (`-<n>` for
  attempt 2 and later), and `assistant\turns\<turn>-*` for a turn. They go
  through the store (`store.apply`), and "Undo this turn" does not revert them.
  They are written after the attempt ended, in folders that later attempts can
  only read (§4.3, §4.4).

## 9. One shape for the temporary mode

```python
@dataclass(frozen=True)
class Sandboxed:
    readwrite: tuple[Path, ...]
    readonly: tuple[Path, ...]

@dataclass(frozen=True)
class Open:            # delete with defaults.sandbox
    add_dirs: list[Path]
    deny_writes: list[str]
```

- `CopilotRunner.sandbox` is the one holder of the mode.
- `_add_dirs` and the two `_deny_writes` move, unchanged, to
  `copilot/open_mode.py`. Each caller has one line that picks `Sandboxed` or
  `Open`.
- One `match` in `copilot_args`, one `isinstance` in `run_with_grant`, one
  refusal in `start_script`, one filter in `specs()`, one text choice in
  `prompt.py`, one selector in the frontend.
- Tests run with mode on. Only the script tests set it off.

**To remove mode off:** delete `open_mode.py`, `Open`, the `match` and the
`isinstance`. **That also makes the whole script-run feature dead code:**
`start_script`, `_drive_script`, `LocalScriptExecutor.run`, `ScriptRecord`,
`kind="script"`, the route, `RunScriptDialog`, `ScriptDetail`, the rails, and
about 80 test references. `start_contained` and `kill_tree` stay. TASK-094
records this.

## 10. Changes by file

| File | Change |
|---|---|
| `store/config.py`, `api/config.py`, `frontend/.../sharedSettings.ts` | The key (§8) |
| `store/attempts.py` (new) | The attempt folder; the policy file; the login read; the sweep; the file side of the exchange (`pending`, `take`, `answer`); the copy of the records |
| `copilot/sandbox.py` (new) | The lists, the checks of §4.5, the tested versions, the compare of §7 |
| `copilot/exchange.py` (new) | The task of §5.1, with no file call of its own |
| `copilot/open_mode.py` (new) | §9 |
| `copilot/runner.py` | `copilot_args`; the stop path; live standard error; `run_with_grant` (home, environment, exchange) |
| `copilot/events.py` | Tool start and complete, `toolCallId`, `sandboxApplied`, shell tool names |
| `copilot/check.py`, `store/runstate.py`, `runtime/runs.py`, `runtime/report.py` | The version; the report lines; `base_url` goes |
| `copilot/stage.py`, `assistant/service.py` | Build the lists; `_outcome` order; `base_url` goes. (`_output_path`: BUG-055, done) |
| `cli.py` | The exchange replaces `_app` |
| `api/copilot.py`, `copilot/tokens.py`, `api/deps.py` (`get_tokens`), `api/__init__.py` | Deleted or reduced |
| `settings.py`, `main.py` | `base_url` goes; `sandbox_mode` in `_STATUS_FOR_CODE`; the sweep |
| `api/runtime.py` | `sandbox`, the version |
| `assistant/tools.py`, `assistant/prompt.py`, the stage's `WORKING_AGREEMENT` | Twelve tools; the lines of §6 |
| `store/commands/agents.py`, `store/commands/files.py` | `runs` in the scaffold; the records of a turn |
| `backend/tests/` | `fake_copilot.py`, `conftest.py`, `copilot_helpers.py`, `local_runs.py`, `phase_harness.py`, `e2e_backend.py`; the 15 modules of §5.1; `COPILOT_HOME` of a temporary folder in `conftest.py` |
| `probe_copilot.py`, `test_scripts_ps1.py` | The new signature of `copilot_args` |
| Frontend | `RuntimeView`, the label, the hidden entry points and rails; `openapi.json` first, then `gen:api` |
| `probe-sandbox.ps1`, `probe_sandbox.py` (new), `.gitignore` | §11 |
| Docs, with each step | §13 |

`start.ps1`, `setup.ps1` and `start.cmd` do not change.

## 11. The check on the work computer

`.\probe-sandbox.ps1` runs in two parts, and it writes
`copilot-sandbox-report.md`. It asks before it uses a request. The user types or
pastes the results here, because nothing can leave that computer. The steps go
into `.docs/copilot-connection.md`, so a GitHub Copilot CLI session can follow
them.

**Part A needs no new Wocai code** (about 3 requests): the flags of §4.2 and the
keys of §4.1 work on 1.0.88 on 24H2, in `~\Wocai\projects`.

Go or no-go items:

- the lists hold for the shell and for the file tools, together, with
  `--allow-all-paths`;
- a planted file through a junction, and a read-only file by its 8.3 short name
  (`CANVAS~1.JSO`: run i did not finish this case);
- `sandboxApplied` and `toolCallId` are in the events;
- `policies\*.json` exist, and a sign-in works from a new `COPILOT_HOME`;
- the proxy of the work computer works with the short environment;
- planted `AGENTS.md`, `.github\copilot-instructions.md` and
  `.github\copilot\settings.json` have no effect;
- the IT items of §12: Credential Manager, DNS, UNC, a mapped drive, the pipe of
  the SSH agent.

**Part B, after the build:** one demo workflow, and one Assistant turn with
`wait-for-run` (two live sandboxes with different lists on one project), a
check of the lists after a Job kill, and a host that cannot run the sandbox, if
there is one.

Tests with the fake Copilot prove Wocai's half: the lists, the flags, the
exchange and its seven rules, each stop of §7, and twelve tools. They do not
prove the sandbox. No automated test uses a request.

## 12. What the sandbox does not do (for IT)

- It is not a virtual machine. The manual says "limiting the blast radius".
- **The host process is the main way out for data.** It is not sandboxed. It
  talks to GitHub, and what Copilot reads goes to the model. Injected text in a
  project file can make the model put project data in a prompt.
- **Copilot's file tools are not OS-sandboxed** (§1).
- **The stops of §7 detect and limit.** A first command can run before stops 3
  to 6.
- **Prompt injection still works inside the limits.** A turn can read and
  change its `files` and `agents`, and it can call its twelve tools. A stage can
  read its inputs and change its own workspace and run folder.
- **Names and sizes are visible** on `C:\` and `D:\` (F22), and the names of
  named pipes (F30).
- A sandboxed process can open a window (`ui.allowWindows: true`, in the policy
  that Copilot makes, with no documented key), so it can show a fake prompt to
  the user.
- A sandboxed process can listen on `127.0.0.1` (F30). Whether something can
  connect to it is not tested.
- **No limits on memory, CPU, disk or processes.** Sandboxed code can fill the
  disk.
- **Inside the project:** the limits of §4.4 (F28). The link checks of the store
  have a known race (known limit U8), which is more than theoretical if
  sandboxed code can make a link. `mklink /J` failed in the sandbox, and other
  ways to make a junction are not tested.
- **The Copilot version is not pinned by Copilot** (F14). Stop 1 refuses an
  untested version, and IT should install a fixed one.
- **Company MCP tools (TASK-093):** the manual says that `allowLocalNetwork`
  governs `web_fetch` and remote MCP connections, and that remote MCP servers
  are never sandboxed. A company server needs its own design.
- **Measured on this computer only** (F29): Credential Manager, DNS, UNC, HKCU
  and the clipboard were blocked. Not tested: COM, printing, a mapped drive.
- Mode off gives no isolation at all. The key exists for tests only.

## 13. Changes to the governing files, for approval

**SPEC:** §5 "The Copilot command line" (§4.2, §7); §5 "Every object that can
run has a Run action" and "Script runs"; §6 (twelve tools, the lists); §6a (the
exchange, no token); §8 (the key); §10 (`attempts\`, the variables); §11 (a new
"Sandbox" section; the sentence "Not a sandbox" changes); §12 (`sandbox_mode`).

**Rules** (`.claude/rules/rules.md` and the copy in `AGENTS.md`): the
`POST /api/copilot/call` text; "The call tokens are the one thing in memory
only"; the `wocai` command's exception (it now writes in `calls\`); "Every
add-dir and deny path resolves inside the project" (the fixed roots of §4.5);
"Wocai does not enforce Copilot's own limits"; "Not a sandbox"; "One write
path" (the meaning stays).

**Docs, with each step:** `.claude/CLAUDE.md`, `AGENTS.md`,
`.claude/agents/agent-runtime-specialist.md`,
`.claude/agents/backend-developer.md`, `.docs/architecture.md`,
`.docs/copilot-connection.md` (items 19.10 to 19.16 do not apply in sandbox
mode), `Wocai/USER-GUIDE.md`, `README.md`.

## 14. The order of the work

Each step ends with its tests and its docs.

0. **BUG-055** (`_output_path`), as its own fix. It applies in both modes.
   Done on 2026-11-09.
1. Probe part A, at work: the user chose to build first (2026-11-09), so it
   runs with part B at the end.
2. SPEC and rule changes.
3. The attempt folder and the exchange, replacing HTTP, with no sandbox yet.
   A pure refactor that the whole suite proves. Reviews: code-reviewer,
   security-expert.
4. The mode holder, `Sandboxed`, `Open`, `open_mode.py`. No change of behavior.
5. The lists, the flags, the environment, the policy file. Reviews:
   code-reviewer, security-expert.
6. The stops of §7 and the runner's stop path. Review: code-reviewer.
7. Scripts in sandbox mode, the report, the records, `RuntimeView`.
8. The UI.
9. Probe part B, one live check here, then at work.
