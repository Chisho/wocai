# Set up Wocai on a computer — the procedure for an AI agent

This file tells an AI agent session (GitHub Copilot CLI or Claude Code) how
to put Wocai, branch `copilot-local`, on a Windows computer, and how to
update a computer that has it. Do the steps in their order. Each step gives
the command and the result that shows that the step is good.

The details of each step are in `Wocai/USER-GUIDE.md`. This file gives the
order, the checks and the points where you must stop.

Every command starts in the repo root (the folder with `setup.ps1`) and
ends there. Run the commands in PowerShell.

## What you do, and what the user does

You (the agent) do the checks, run `setup.ps1`, read the outputs and the
files, and tell the user the result of each part.

Only the user does these things:

- **The sign-in to Copilot.** The user types the username and the code in
  the browser. You never type them, and you never write the code or a token
  into a file, a log or a reply.
- **Each step that uses a Copilot request:** `probe-copilot.ps1`,
  `probe-sandbox.ps1`, an Assistant message, a run. Do such a step only
  after the user says yes to it.
- **The start of Wocai.** `start.ps1` runs in the foreground until Ctrl+C.
  If you start it in your own shell, your session waits and does not
  continue. Ask the user to start it (Part 4).
- **A commit and a push.** Do them only when the user asks.

Do not do these things:

- Do not put `"sandbox": false` in `config-copilot\app.json` to go around
  a sandbox stop. Mode off is for tests only. Only the user can decide it.
- Do not add a version to `TESTED_VERSIONS` without a sandbox report that
  is all GO for that version on that computer (Part 6).
- Do not copy the folder `config\` into `config-copilot\`.
- Do not send a probe report, a project or a log to a place outside the
  computer, and do not commit them.

## What git does not bring

A clone or a pull brings the code and the docs only. These things are not
in git:

| Thing | Where | How it comes to the computer |
|---|---|---|
| The Python environment | `<repo>\.venv` | `setup.ps1` makes it |
| The built interface | `<repo>\frontend\dist` | `setup.ps1` builds it |
| The npm packages | `<repo>\frontend\node_modules` | `setup.ps1` installs them |
| The settings | `<repo>\config-copilot` | Wocai makes it at the first start; set Settings → Copilot again |
| A portable Node.js | `<repo>\.libs` | The user puts it there, if necessary |
| The projects | `<user home>\Wocai\projects` | Wocai makes the folder; see "Move the projects" |
| The sign-in of Copilot | The store of Copilot CLI | The user signs in on each computer |
| The probe reports | `<repo>\copilot-*-report.md` | A probe writes them on that computer |

## Part 1 — Get the code

**A computer that does not have Wocai:**

1. Ask the user for the URL of the repository and for the folder to use.
2. `git clone --branch copilot-local <URL> <folder>`
3. Go into the folder. `git status --short --branch` must show
   `## copilot-local...origin/copilot-local`.

**A computer that has Wocai (an update):**

1. `git status --short --branch`. The branch must be `copilot-local`.
2. If the output lists changed files (lines that start with ` M`, `M ` or
   `A `), stop. Tell the user the files. Do not remove a change and do not
   use `git stash` or `git reset` without the user's decision.
3. If Wocai runs, ask the user to stop it (Ctrl+C in its console).
4. `git pull origin copilot-local`
5. Always do Part 3 after a pull: the built interface is not in git, so an
   old build stays until `setup.ps1` runs again.

The file `config-copilot\app.json` of the computer stays. Wocai reads it
strictly. If the start stops with `invalid_config`, see "Problems".

## Part 2 — Check what the computer has

Run each command. A command that is not found is a result: write it down
and continue.

| Command | Necessary result |
|---|---|
| `py -3 --version` | Python 3.12 or later. Not necessary if `.venv` exists with such a Python |
| `node --version` | 20.19 or later, or 22.12 or later. Not necessary if `.libs\node-v<version>-win-x64` holds `node.exe` and `npm.cmd` |
| `npm --version` | A version number |
| `git --version` | A version number |
| `copilot --version` | A version number. Write it down: Part 6 uses it |

If one is missing, tell the user what to install (`Wocai/USER-GUIDE.md`,
"What you need" and "Install Copilot CLI and sign in"). Do not install a
program without the user's yes. No step needs admin rights.

Copilot CLI can update itself. Read its version at each setup: do not use
a version from an earlier day.

## Part 3 — Run the setup

1. `.\setup.ps1`
2. If PowerShell refuses the script:
   `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1`
3. The last line must be `Setup is complete. Start Wocai with:  .\start.ps1`.
   When a step fails, the script stops and names the step and what to do.
   Tell the user that text. Do not change the script to make it pass.

The script needs network access to PyPI and npm. It takes some minutes.

## Part 4 — Start Wocai and check it

1. Make sure that port 8700 is free:
   `Get-NetTCPConnection -LocalPort 8700 -State Listen -ErrorAction SilentlyContinue`
   No output means that the port is free. If a program has the port, see
   "Problems", "Port 8700 is in use".
2. Ask the user to open the repo folder in File Explorer and to
   double-click `start.cmd`. A separate console opens and shows
   `Wocai starts. Open http://localhost:8700`.
3. Check the health route:
   `(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8700/api/health).Content`
   The result must be `{"status":"ok"}`.
4. Check that this is the branch `copilot-local` and that the sandbox is on:
   `(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8700/api/runtime).Content`
   The result must hold `"sandbox":true` and `"projects_root"` with a path
   in the user's home folder. `"copilot_version"` can be `null` before the
   first check. A result with `"container_name"` comes from the main line
   of Wocai in Docker: that is a different program (see "Problems").
5. Ask the user to open http://localhost:8700. The toolbar of an open
   project shows "Sandbox on".

These two routes use no Copilot request.

## Part 5 — The Copilot check and the sign-in (the user)

1. The user opens Settings (the gear icon, top right) → **Copilot**.
2. The user pushes **Check Copilot**. It must show the Copilot CLI version.
   This runs `copilot --version` only, and uses no request.
3. The block **Sign-in**, at the bottom of that page, shows "Signed in as
   <login>" when Copilot has a stored account. If it does not, or if the
   login is not the user's, the user pushes **Sign in to Copilot** ("Sign in
   again") and does the steps of `Wocai/USER-GUIDE.md`, "Sign in with the
   button". A managed account needs the full username with its
   `_SHORTCODE` part.
4. At a first start with no stored account, the page "Set up Wocai" opens
   by itself and has the same button as its step 2.

"Signed in as <login>" does not prove that the token works. Only an
Assistant message proves it, and it uses a request (Part 7).

## Part 6 — The Copilot version and the sandbox

In sandbox mode (the default), Wocai starts only a Copilot CLI version
whose sandbox was checked. This is stop 1 of SPEC §5.

1. Read the checked versions:
   `Select-String -Path backend\wocai\copilot\sandbox.py -Pattern '^TESTED_VERSIONS'`
2. Compare them with the version of Part 2.
3. **The version is in the list:** go to Part 7.
4. **The version is not in the list:** each stage and each Assistant turn
   ends with a Copilot error and this reason:
   `Sandbox stop (the version): Copilot CLI <version> is not a version
   whose sandbox was checked (checked: ...)`. Tell the user this before
   they try a run. Then, with the user's yes (about 3 Copilot requests):
   1. Run `.\probe-sandbox.ps1` and answer `y`.
   2. Read `copilot-sandbox-report.md`, the section "## 5. Go or no-go".
   3. Follow `.docs/copilot-connection.md`, Step 6: when every item is GO
      or NOT RUN, add the version to `TESTED_VERSIONS`; when an item is
      NO-GO, do not add it, and tell the user.
   4. After a change of `TESTED_VERSIONS`, ask the user to stop Wocai and
      to start it again. The backend has no auto-reload.

The state on 2026-12-07: `TESTED_VERSIONS` holds `1.0.107` (the computer of
the build). The work computer had Copilot CLI 1.0.88 on 2026-10-29, and no
sandbox probe has run there (TASK-092, step 9, in `.docs/todo.md`).

## Part 7 — Prove that it works

1. The tests (no Copilot request; about 10 minutes for the backend):
   `Push-Location backend; ..\.venv\Scripts\python -m pytest -q; Pop-Location`
   then `npm --prefix frontend test`.
   All tests must pass. One test is known as unstable under load,
   `test_a_flood_of_large_requests_does_not_hold_another_attempt`: if only
   that test fails, run it again alone. The browser suite
   (`npm --prefix frontend run e2e`) is not part of a setup, and it has
   known unstable cases (TASK-090).
2. With the user's yes (one Copilot request): the user types a short
   message in the Assistant panel of a project, for example "Say hello".
   A reply proves the sign-in, the right to make model requests and the
   sandbox start. If the turn ends with a `Sandbox stop`, go to Part 6 or
   to `.docs/copilot-connection.md`, Step 6.
3. Tell the user the result of each part: what is good, what failed with
   its exact text, and what is open.

## Part 8 — What comes after the setup

The connection at work is open (TASK-085 in `.docs/todo.md`). Its
procedure is `.docs/copilot-connection.md`: the probe `probe-copilot.ps1`
(Step 1), the changes that its report shows (Step 2), the tests (Step 3),
one demo workflow (Step 4), the version record (Step 5) and the sandbox
check (Step 6). Start it only when the user asks: it uses Copilot requests.

Write each result of a probe or a demo in "Results at work" of that file,
with the date and the Copilot CLI version.

## Move the projects

The projects are not in git. There are two ways to move one
(`Wocai/USER-GUIDE.md`, "Back up your projects" and "Share or move a
project"):

- **Export and Import**, in the app: **Export project** makes a `.zip`
  file, and **Import project…** on the project picker makes a new project
  from it. The history, the Assistant chat and the runs do not move.
- **A copy of the folder:** stop Wocai, copy
  `<user home>\Wocai\projects\<project>` to the same place on the other
  computer, start Wocai. The history, the chat and the runs move too.

An earlier version of this branch kept the projects in `<repo>\projects`.
Wocai does not move them: stop Wocai, move the project folders to
`<user home>\Wocai\projects`, and start Wocai again.

Read the files of a project before it goes to another computer: Wocai
does not examine them for secrets (`Wocai/USER-GUIDE.md`, "Known limits").

## Problems

| What you see | What to do |
|---|---|
| PowerShell refuses a script | `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\<script>.ps1` |
| `Run setup.ps1 first.` | The Python environment or the built interface is not there. Do Part 3 |
| `error while attempting to bind on address ('127.0.0.1', 8700)` and `Wocai stopped with exit code 3.` | Port 8700 is in use. See below |
| The page at port 8700 has no "Sandbox on" in the toolbar and no Copilot page in Settings, or `/api/runtime` holds `"container_name"` | The main line of Wocai runs in Docker on that port. See below |
| The start ends with `invalid_config` | Correct the field that the message names in `config-copilot\app.json`, or delete the file (the settings go back to the defaults). Tell the user first |
| The interface is old after a pull | Do Part 3 again, start Wocai again, and reload the page |
| A stage or a turn ends with `Sandbox stop (the version)` | Part 6 |
| A stage or a turn ends with a different `Sandbox stop (...)` | The text names the stop and the path. Do not go around it. Tell the user, and read SPEC §5, "The sandbox stops" |
| `setup.ps1` cannot get packages | The computer has no way to PyPI or npm. Tell the user: this is a network or proxy question for IT |
| Node.js cannot be installed | A portable Node.js in `.libs\` (`Wocai/USER-GUIDE.md`, "Use a portable Node.js") |

**Port 8700 is in use.** Find the program:

```
Get-NetTCPConnection -LocalPort 8700 -State Listen | ForEach-Object { Get-Process -Id $_.OwningProcess }
```

Do not stop a program of the user without the user's yes. If the program
is `com.docker.backend`, containers of the main line (`wocai` and
`wocai-worker`) have the port: the user can stop them with
`docker stop wocai wocai-worker`. The other way is a different port for
this branch. In PowerShell, in the repo root:

```
$env:WOCAI_PORT = "8710"; .\start.ps1
```

Then use `http://localhost:8710` and `http://127.0.0.1:8710` in each step
of this file. A double-click on `start.cmd` does not get a value that was
set in a PowerShell window.
