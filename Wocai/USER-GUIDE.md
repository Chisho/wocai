# Wocai — User Guide (the `copilot-local` branch)

This guide tells you how to install Wocai on Windows, how to start it, and
where your projects are. On this branch, GitHub Copilot CLI does the work
of the agents and of the Assistant. Wocai uses no Docker and no API key.
The design spec is `Wocai/SPEC.md`.

In this guide, `<repo>` is the folder that holds Wocai (the folder with
`setup.ps1`). Type each command in PowerShell, in `<repo>`, unless the step
says something different.

## What you need

- Windows 10 or Windows 11. You do not need admin rights.
- Python 3.12 or later. Use one of these:
  - `py -3`. This command chooses the newest Python 3 on the computer.
    (Install Python with
    `winget install --id Python.Python.3.12 --scope user`, or from
    python.org with "Install for me only".)
  - A folder `<repo>\.venv` that has Python 3.12 or later already.

  Python 3.14.3 was tested at work. The pinned packages needed no change.
- Node.js 20.19 or later, or 22.12 or later (Node.js 22 LTS is correct).
  Wocai needs Node.js only to build the user interface. If you cannot
  install it, see "Use a portable Node.js". Node.js 24.22.1 was tested at
  work.
- GitHub Copilot CLI, with a sign-in (see "Install Copilot CLI and sign
  in").
- Git, if you get Wocai with `git clone`.
- Network access to PyPI and npm for `setup.ps1`. The script uses the proxy
  settings of the computer.
- VS Code, for the "Open in VS Code" buttons (not necessary for Wocai).

## Install Copilot CLI and sign in

1. Open PowerShell.
2. Install Copilot CLI with one of these commands:
   - `winget install GitHub.Copilot`
   - `npm install -g @github/copilot`
3. Sign in with the button of Wocai (below), or in a terminal (see "Sign
   in in a terminal").

Copilot CLI keeps its sign-in. Wocai does not keep a password, a code or a
token: Copilot puts the token in the credential store of Windows. Wocai
needs no copy of a token and no `gh` command. You can also set a token in
the environment variable `COPILOT_GITHUB_TOKEN` before you start Wocai.

### Sign in with the button

The button **Sign in to Copilot** is in Settings → Copilot, and in step 2
of the page "Set up Wocai". It starts Copilot's own `copilot login
--device-code`. The same steps apply to an account on GitHub.com and to an
account that your company manages.

1. Push **Sign in to Copilot** ("Sign in again" when an account is
   stored). Wocai shows a code in large letters.
2. Push **Copy code**, then push **Open the sign-in page**. The sign-in
   page of GitHub opens in a new tab. Wocai shows its address beside the
   link: it always starts with `https://github.com/`.
3. On the sign-in page, type your full username. A managed account has a
   short code at its end, for example `name_VNE`.
4. If your company manages your account, select **Sign in with your
   identity provider**, and finish the company SSO and MFA.
5. Enter the code in the browser. Type only a code that you asked for in
   Wocai.
6. Approve Copilot CLI access, if company policy allows it.
7. Go back to Wocai. It shows "Signed in as <login>. Make sure that this
   is your account." and checks Copilot again. Make sure that `<login>` is
   your own account. If it is not, push **Sign in again**.

Do not show the code to another person, and do not show it in a screen
share. A person who sees the code can enter it with that person's own
GitHub account: then Copilot on this computer works with that account, and
the next stages and turns use it. The only sign of this is the line
"Signed in as <login>". After **Copy code**, the code is also on the
clipboard of Windows.

While Wocai waits, it shows "Waiting for you to finish in the browser…".
Push **Cancel** to stop the sign-in. If the code is not used in 15
minutes, Wocai stops the sign-in: push the button again. If the sign-in
fails, Wocai shows the exit code and the last line of Copilot. A message
never shows the code: Wocai shows `[code]` in its place.

Wocai never types the username or the code. There is no sign-out in Wocai.
A new sign-in applies to the next stage and the next Assistant turn: you do
not have to restart Wocai.

### Sign in in a terminal

This is the other way. Use it for an account on a `*.ghe.com` host: the
button has no field for the host.

1. Type `copilot login --device-code` and push Enter. Copilot shows a URL
   and a code. (For a `*.ghe.com` host, type `copilot login --host
   HOSTNAME`.)
2. Open the URL in your browser. Enter the code in the browser only.
3. Type your full username, with its `_SHORTCODE` part.
4. Select **Sign in with your identity provider**, if your company manages
   your account.
5. Finish the company SSO and MFA.
6. Approve Copilot CLI access, if company policy allows it.

You can also type `copilot`, then `/login`, and do the steps that it
shows. The tested managed account did not need `--host`.

### Prove the sign-in

A good version check does not prove the sign-in or the right to make model
requests. "Signed in as <login>" says that Copilot stored an account. It
does not say that its token still works. Only an Assistant message proves
the sign-in, and it uses a request.

## Install Wocai (`setup.ps1`)

1. Open PowerShell in `<repo>`.
2. Type `.\setup.ps1` and push Enter.
3. Read the output. Each step starts with `==`. When a step fails, the
   script stops and gives the name of that step and what to do.
4. When the script says "Setup is complete", go to "Start Wocai".

The script does these steps:

1. It checks Python 3.12 or later, Node.js and npm before it changes a
   file.
   - If `<repo>\.venv` exists, its Python must be 3.12 or later. If it is
     not, the script stops and gives the `Remove-Item` command that removes
     the folder. Then run `.\setup.ps1` again.
   - If `<repo>\.venv` does not exist, the script looks for `py -3`. If
     `py -3` gives a version before 3.12, the script stops and tells you
     what to install.
   - The script looks for a portable Node.js, and then for `node` and `npm`
     on `PATH`.
2. It makes `<repo>\.venv` with `py -3 -m venv`, if the folder does not
   exist.
3. It installs the packages of `backend\requirements.txt` and
   `requirements-docs.txt` (`pypdf`, `python-docx`, `openpyxl` and
   `pandas`). Then it installs the backend itself. This also installs the
   `wocai` command into `.venv\Scripts`.
4. It runs `npm ci` and `npm run build` in `frontend`.
5. It shows `copilot --version`. If Copilot CLI is not there, it shows the
   two install commands and the sign-in hint.

You can run `setup.ps1` again at any time, for example after an update of
Wocai. Run it again after each change in `frontend`, because `start.ps1`
serves the built interface. The script never copies or changes `config\`
or `config-copilot\`.

**If PowerShell refuses to run a script:** some computers refuse unsigned
scripts. Type
`powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1`. This
changes the policy for that PowerShell process only. The option also sets the
variable `PSExecutionPolicyPreference`, and each child process gets that
variable. So each script removes the variable while Wocai, the probe, pip or
npm runs, and then puts it back. Use the same form for the other scripts. If
the files came from a zip file, you can also use `Unblock-File` on each
`.ps1` file.

### Use a portable Node.js

Use a portable Node.js if you cannot install Node.js on the computer.

1. Get the Windows x64 zip file of Node.js.
2. Extract it into `<repo>\.libs`. The folder
   `<repo>\.libs\node-v<version>-win-x64` must hold `node.exe` and
   `npm.cmd`.
3. Run `.\setup.ps1`.

The script uses this folder before a Node.js on `PATH`. If there are two or
more such folders, it uses the highest version. If that version is not
supported, the script stops: remove or replace the folder. If a folder has
no `node.exe` or no `npm.cmd`, or if its name has a different form, the
script does not use it and tells you.

The script adds the folder to `PATH` only while npm runs, and only for its
own process. Then it puts `PATH` back, also when a step fails. The `PATH` of
your user and of the system do not change.

If you type npm commands, type this line one time in that PowerShell
window, in `<repo>`. Use the version of your folder:

```
$env:PATH = "$PWD\.libs\node-v<version>-win-x64;$env:PATH"
```

This line changes that window only. The folder `.libs` is not in git.

## Start Wocai (`start.cmd` or `start.ps1`)

The normal start is a double-click:

1. Open `<repo>` in File Explorer.
2. Double-click `start.cmd`. A separate console opens and shows
   `Wocai starts. Open http://localhost:8700`.
3. Open http://localhost:8700 in your browser.
4. To stop Wocai, push Ctrl+C in that console. Wocai stops in about 3
   seconds, also when a browser tab is open. If Windows asks to end the
   batch job, answer `Y`.

You can also start Wocai in PowerShell. Open PowerShell in `<repo>`, then
type `.\start.ps1` and push Enter. Ctrl+C in that window stops Wocai.

Wocai runs in the foreground. Keep its console open while you use Wocai.

`start.cmd` runs `start.ps1` with the policy `Bypass`. This changes the
policy for that PowerShell process only: `start.ps1` removes the variable
`PSExecutionPolicyPreference` while Wocai runs, so Wocai, Copilot and scripts
do not get `Bypass`. When Wocai stops by itself, for example after
an error, the console stays open, so you can read the output. Push a key to
close it. `start.cmd` gives the exit code of `start.ps1`.

A change of VS Code project window does not close the console of
`start.cmd`, because it is a separate console. Do not run `start.cmd` in the
integrated terminal of VS Code if you need the separate console.

- If the script says "Run setup.ps1 first.", the built interface or the
  Python environment is not there. Run `.\setup.ps1`.
- To use a different port, set the port before you start:
  `$env:WOCAI_PORT = "8710"`, then `.\start.ps1`. The script shows the
  correct address. A double-click does not get a value that you set in a
  PowerShell window: it gets only the environment values of your Windows
  user.
- Wocai listens on 127.0.0.1 only. Other computers cannot connect to it.
  Each person runs their own Wocai on their own computer. Wocai has one
  user and no sign-in.

### The first start

1. Wocai checks Copilot CLI. It runs `copilot --version` only and reads
   the stored account, so it does not use a Copilot request.
2. If Wocai finds Copilot and a stored account, the project picker opens.
3. If not, the page "Set up Wocai" opens:
   - Step 1, "Install Copilot CLI", gives the two install commands.
     Install Copilot, then push "Check again".
   - Step 2, "Sign in to Copilot", shows when Wocai finds Copilot. Do the
     steps of "Sign in with the button".
   - Step 3, "Create your first project", shows when an account is stored.
4. "Skip setup" opens the project picker at any time. "Open Settings →
   Copilot" opens the Copilot settings.

### If Wocai does not start: `invalid_config`

Wocai reads `<repo>\config-copilot\app.json` when it starts. If the file
is not valid, Wocai stops. Its console then shows an error that ends
with "app.json is not valid app settings (<field>: <problem>). Correct
the file or delete it."

1. Open `<repo>\config-copilot\app.json` in a text editor.
2. Correct the field that the message names, or delete the file.
3. Start Wocai again.

If you delete the file, Wocai uses the default settings. You must then set
your Copilot settings again in Settings → Copilot.

Do not copy `<repo>\config\app.json` into `config-copilot`. The `config`
folder belongs to the main line of Wocai. Its `app.json` holds keys that
this branch does not accept.

## Where your projects are

| Folder | What it holds |
|---|---|
| `<user home>\Wocai\projects` | Your projects. Each project is one folder. Wocai makes this folder when it starts. |
| `<repo>\config-copilot` | The settings: `app.json` (the shared settings) and `users\local\` (your appearance, pins, panel layouts). |
| `<repo>\.tmp\exports` | The temporary files of an export. |
| `<repo>\.venv` | The Python of Wocai and of the scripts. |

`<user home>` is your Windows user folder, for example
`C:\Users\<your name>`. The projects folder is not in `<repo>`: Copilot
CLI reads the `AGENTS.md` file of a git folder, and the `AGENTS.md` of
`<repo>` is for the developers of Wocai, not for your agents. Git ignores
the other folders. A project folder holds no secret that Wocai wrote. A
file that Copilot or a script wrote can hold a secret all the same (see
"Known limits").

You can change the folders with environment variables before you start
Wocai: `WOCAI_PROJECTS_ROOT`, `WOCAI_CONFIG_ROOT` and
`WOCAI_EXPORTS_ROOT`. `Wocai/SPEC.md` §10 lists all the variables.

- **Keep the projects folder out of a git folder.** If you set
  `WOCAI_PROJECTS_ROOT`, do not use a folder in a git repository: Copilot
  can then follow the `AGENTS.md` of that repository in each stage and
  each turn.
- **Use a folder on a local drive.** A junction, a `subst` drive or a
  network drive gives a second name for the same folder. Wocai uses the
  real path of the projects folder everywhere. The probe (section 8 of its
  report) shows if the deny rules of Copilot work on your computer. If
  they do not work through a junction or a network drive, use a folder on
  a local drive.
- **Projects of an earlier version.** An earlier version of this branch
  kept the projects in `<repo>\projects`. Wocai does not move or copy
  them. Stop Wocai, move the project folders to
  `<user home>\Wocai\projects`, and start Wocai again.

## Open in VS Code

The "Open in VS Code" buttons open an item on this computer with a
`vscode://file/` link. The buttons are in the toolbar, the inspector, the
agent node, the stage rows, the file windows, the Files panel and the run
rows.

1. Install VS Code on this computer.
2. Push an "Open in VS Code" button.
3. The first time, the browser asks if it can open VS Code. Allow it.

Until Wocai knows where the projects are, each button is disabled. The
title then says "Open in VS Code is not ready".

## Settings

Open Settings with the button on the project picker or on the canvas
toolbar. The sections are Appearance, Copilot, Scripts and History.

### Appearance

A change applies at once. There is no Save button.

- **Appearance:** Light, Dark, or Automatic (the setting of Windows).
- **Accent color:** Blue, Purple, Pink, Orange, Green or Graphite.
- **Text size:** Small, Default, Large or Larger. All text changes, also
  the canvas and the code editors.

Wocai keeps these settings in `config-copilot\users\local\`. With "reduce
motion" on in Windows, the running stage and the Assistant's spark do not
move. Wocai keeps the panel layout for each project. **View → Reset
layout** gives the default layout again.

### Copilot

| Field | What it does |
|---|---|
| Path to Copilot CLI | The program that starts Copilot. Blank: `copilot` on the `PATH`. |
| Model for agents | The Copilot model of a stage whose agent names no model, for example `claude-sonnet-4.5`. Blank: the default of Copilot. |
| Model for the Assistant | The Copilot model of each Assistant turn. Blank: the default of Copilot. |
| Stage time limit (minutes) | The time limit of one stage attempt when the agent names none. Default 20, 1 to 600. |
| Turn time limit (minutes) | The time limit of one Assistant turn. Default 15, 1 to 120. |

A model is free text. Wocai gives it to Copilot as `--model <model>` and
does not check it. An agent can name its own model and time limit in the
inspector. A change of the path applies at the next start of Copilot. You
do not have to restart Wocai.

**Check Copilot** runs `copilot --version` and reads the stored account.
It shows "Found Copilot CLI <version>", or "Copilot CLI is not ready" and
what to do. The check does not examine the sign-in. It can take up to 20 seconds. A good version check
does not prove the sign-in or the right to make model requests. Only an
Assistant message proves them, and it uses a request.

**Sign-in** shows "Signed in as <login>" or "Not signed in", and the
button **Sign in to Copilot** (see "Sign in with the button").

### Scripts and History

- **Scripts:** the time limit of one script run and the output cap.
- **History:** the four caps of the history of a project.

These settings, and the Copilot settings, are in `config-copilot\app.json`.

## How a run works

An agent runs its stages in order. Each stage attempt starts Copilot CLI
one time, in the `workspace` folder of the agent. Copilot reads a prompt
file that Wocai writes, does the job of the stage, and then runs
`wocai finish-stage` or `wocai fail-stage`.

- Each stage attempt uses Copilot requests of your account.
- A stage attempt that passes its time limit stops. The Runs panel then
  shows "Time limit" and how to raise the limit.
- A failed run keeps all its files. **Resume** starts again from the stage
  that failed.
- The Runs panel shows, for each stage, how it ended and a "Copilot
  session" button. That button opens the record of the Copilot session of
  the attempt.
- Wocai shows no token count and no cost. Copilot does not report them.

## The Assistant

The Assistant is Copilot CLI in the project folder. Write a message and
push Enter. Shift+Enter adds a line. Type `@` to attach a project file. The
**+** button attaches a project file or uploads a file from this computer.
A turn can have at most 20 attachments.

- During a turn, the line under the conversation tells what Copilot does
  now. Push Esc (with the focus in the Assistant panel), or the Stop
  button, to stop the turn.
- At the end of a turn, **Undo this turn** removes the changes of the turn
  as one step.
- The capsule of an attached image says "the Assistant gets the file's
  path". Copilot gets the path of the file, not the image itself. If
  Copilot can see an image, this text changes after the probe (see "The
  probe").
- Each turn uses Copilot requests of your account.

## The Files panel and import

The Files panel shows the files of the project in two scopes: **Inputs**
(the folder `files/`) and **Workflow** (the folder `agents/`). Use the
folder tree on the left, the search, the filter ("Not on canvas" for
Inputs, "Not declared" for Workflow), and the grid or the list. A small dot
marks a file with no node on the canvas, a file of a run that no stage
declared, or an agent folder with no node. Double-click opens a file. Drag a file of `files/` onto the
canvas to make an Input node.

**Files that do not show.** The panel shows only the two scopes. A file in
the project folder itself, or in another top-level folder, does not show.
Use **Open in VS Code** to see it. A folder shows at most 5,000 entries,
and a note tells you when it holds more.

**Import** (the button in the Files panel, or a drop on the panel or on
the canvas):

- **From this computer:** choose files, or drop files or a folder. A
  folder keeps its structure. A drop on the canvas also makes an Input node
  for each file. An import in the Files panel makes no node.
- **From another project:** choose a project, its files and the target
  folder. You can take files from `files/`, from the `workspace/` of an
  agent and from its run folders (not `run.json`). The files go into the
  target folder, one level, with no sub-folders.

An import goes into `files/`, and into the `workspace/` and the
`workflow/` folders of an agent, and into their sub-folders. In another
folder, Import is disabled. A file is at most 100 MiB. One import is at
most 256 MiB and 1,000 files. A file name is at most 255 characters (fewer
with letters outside ASCII, because the limit is also 255 bytes). When a
name exists, the copy gets a number (`notes (2).md`), and a message tells
you which. One import is one entry in the history, so **Undo** removes all
the copies. The source project does not change.

**Rename** works in the same folders. **Delete** is not possible for
`agent.json`, `soul.md` and the `rules.md` of a stage, because they keep an
agent working. If you delete a file that has a node on the canvas, Wocai
removes the node too.

## The Console

The Console panel shows the live log of a run: the `[stage]` lines of each
attempt, the messages of Copilot, its tool calls and their output, the
output of scripts, and the end of the run. Choose the run at the top (a
running run first, else the last one). The filter "Errors" shows only the
problems. **Follow** keeps the view at the end. **Open run.log** opens the
file. When you delete a run while the Console shows it, the text stays and
a note says that the log is gone.

## Run one stage

Each stage row of an agent has a small **Run** icon ("Run stage
20-classify alone"). The stage inspector has **Run this stage**. Use it
after you change the `rules.md` of one stage, or after a run failed at that
stage. Only that stage runs, in a new run folder.

- Wocai copies the results of the earlier stages into the new run folder.
  It takes them from one run: the newest run that has all of them. The
  stage inspector shows which run it uses, and the warnings, before you
  push Run.
- If no run has the results of the earlier stages, the stage run does not
  start. The message names the stage that must run first.
- The first stage has no earlier stage. It uses only the wired inputs.
- The Run icon is disabled while a run of all the stages of the agent is
  in progress.

After a stage run, the Outputs that later stages made from the old results
show a **stale** badge. Point to the badge to read why. To make such a file
again, run its stage alone, or run the agent.

## Run a script

A Script node, and the file window of a `.py` file under `agents/<agent>/`,
has a **Run** button. Save the file first: a run uses the file on disk.

1. Push **Run**. The dialog "Run script" opens.
2. Type the arguments on one line, as in a command line.
3. Push **Run** in the dialog.

The script runs on this computer with the Python of `<repo>\.venv`, in a
new run folder. The arguments have at most 32,000 characters in total. The
script has a time limit and an output cap (Settings → Scripts). The run
shows in the Runs panel and in the Console.

## Keep a version of a file

An Output always shows the file of the newest successful run that made it.
To keep one version of a file, use **Save a copy**. It is the icon button
in the title bar of each file window, also for a file of a run.

- Wocai copies the file, as it is on disk, into `files/`. The name gets
  the date and the time of your computer: `report.md` becomes
  `report-2026-10-25-1432.md`. When that name is taken, the next copy gets
  `-2`, `-3` and so on.
- Save your changes first. The button is disabled while the window has
  changes that are not saved.
- To give an agent this fixed version, drag the copy from the Files panel
  onto the canvas. This makes an Input node. Then wire the Input into the
  agent.
- A new run does not change the copy. **Undo** removes the copy.
- A copy is at most 100 MiB. For a larger file, copy it in VS Code.

## Back up your projects

A backup is a copy of the `projects` folder.

1. Stop Wocai (Ctrl+C in its console).
2. Copy the folder `<user home>\Wocai\projects` to the backup location.
3. To keep your settings too, copy the folder `<repo>\config-copilot`.
4. Start Wocai again.

To restore a backup:

1. Stop Wocai.
2. Copy the project folders from the backup into `<user home>\Wocai\projects`.
3. Start Wocai again.

The copy holds the history of each project, the Assistant chat and the
runs. When Wocai starts, it finds the changes that were made while it was
stopped, and it records them in the history.

## Share or move a project

Use **Export project** to make one `.zip` file of a project. Use **Import
project…** to make a new project from such a file. Both work inside the app.

### Export a project

Export project is a button on each project in the project picker, and in
the toolbar of the open project. Wocai builds the file first. The dialog
then shows the size of the file, the number of files, and how many names
Wocai left out. When you push **Download**, the browser saves
`<project>.zip`. The project does not change.

An export holds only the parts of a project that the app owns:

- `canvas.json` and the `files/` folder,
- for each agent: `soul.md`, `agent.json`, `workflow/` and `workspace/`.

An export does **not** hold:

- the history (so the undo list) and the Assistant chat of the project,
- the runs,
- the settings of `config-copilot`,
- names that start with a dot (`.git`, `.env`, `.venv`), `__pycache__`
  folders, temporary files, links, and names that the app cannot use.

A **move** with Export and Import loses the history, the chat and the
runs. If you need them, copy the project folder (see "Back up your
projects").

Wocai warns you in the dialog when another Wocai could not import the
file: the project has more than 5,000 files, or more than 10,000 files and
folders. You can still download the file.

Wocai refuses an export in these cases, and the dialog says why:

- A run or an Assistant turn works in the project. Wait until it ends.
- A file is not valid, for example a damaged `canvas.json`.
- The files of the project are over 1 GiB in all, or one file is over
  256 MiB, or the zip file is over 1,032 MiB. Remove files, then export
  again.
- The parts of the project that go out have more than 50,000 files and
  folders.
- Two names are the same when Wocai ignores the case and the accents, for
  example `Report.md` and `report.md`. Rename one, then export again.
- A path is too deep or too long. Rename or remove it, then export again.
- The name of the project has no letter or digit. Rename the project with
  letters or digits, then export again.

**Wocai does not examine the files for secrets.** Before you share an
export, read the `workspace/` folders of the agents (see "Known limits").

The export file stays in `<repo>\.tmp\exports` for 10 minutes at most.
Wocai deletes it after the download.

### Import a project

1. Push **Import project…** on the project picker.
2. Choose a `.zip` file that an export made.
3. Read the dialog. It says that an imported project is code from its
   sender, and how many scripts the file holds.
4. Push **Import**. During the upload, **Stop** ends it.

An import makes a **new** project. It never changes a project that
exists. The name comes from the file. When that name is in use, Wocai adds
`-2`, `-3` and so on. The new project has an empty history, no Assistant
chat and no runs. Wocai opens it when the import ends. A message names the
Copilot model of each agent ("extractor uses gpt-5."), or says that the
agent uses the default Copilot model.

**An imported project is code from its sender.** In sandbox mode, its
scripts stay in the sandbox of each stage and turn, but what Copilot reads
goes to the model. In mode off, its scripts can read and change your other
projects and reach the internet. The import dialog gives the words of the
mode of the app. Read the scripts and the `rules.md` files of the agents
before you run anything. Import a project only from a person you trust.

Wocai refuses a file that is not a Wocai export, a file of another format
version, and a file over the limits (5,000 files, 10,000 files and folders,
256 MiB for one file, 1 GiB in all, 1,032 MiB for the zip file). This
branch makes exports of format version 3. It does not import an export of
the main line of Wocai, and the main line does not import an export of this
branch.

An export is not a backup. For a backup of all projects, copy the
`projects` folder.

## The sandbox probe (`probe-sandbox.ps1`)

The sandbox probe checks the sandbox of Copilot CLI on your computer, with
the policy and the stops of Wocai. In sandbox mode, Wocai starts only a
Copilot CLI version whose sandbox was checked. Run the probe one time for
each new version, after `setup.ps1` and the sign-in.

1. Open PowerShell in `<repo>`.
2. Type `.\probe-sandbox.ps1` and push Enter.
3. The script asks "This uses a few Copilot requests (about 3). Continue?
   (y/n)". Type `y` and push Enter. Any other answer stops the script, and
   nothing is done.
4. Wait. The probe starts Copilot three times (at most 5 minutes each). It
   makes a test project in the projects root and a folder in `%TEMP%`, and
   removes both at the end.
5. Open the report, `<repo>\copilot-sandbox-report.md`. Its last section
   gives GO or NO-GO for each item. Read the report before you type or
   paste it anywhere.
6. Follow `.docs/copilot-connection.md`, Step 6, or give the results to the
   developers.

## The probe (`probe-copilot.ps1`)

The probe finds out how Copilot CLI works on your computer. Run it one
time on a work computer, after `setup.ps1`. The developers use its report
to make Wocai read Copilot correctly.

1. Sign in to Copilot CLI (see "Install Copilot CLI and sign in").
2. Open PowerShell in `<repo>`.
3. Type `.\probe-copilot.ps1` and push Enter.
4. The script asks "This uses a few Copilot requests. Continue? (y/n)".
   Type `y` and push Enter. Any other answer stops the script, and nothing
   is done.
5. Wait. The probe starts Copilot about 23 times. Each start has a limit
   of 5 minutes. All the starts take about 5 to 15 minutes.
6. Open the report, `<repo>\copilot-probe-report.md`.
7. Read the report before you send it. It holds paths of your computer.
   The probe removes the token forms that it knows (`gh*_` and
   `github_pat_` values, and `NAME=value` and `NAME: value` lines of the
   token variables). It does not catch every form. Look for a token in
   the report, and remove each one that you find.
8. Follow `.docs/copilot-connection.md`, or send the report to the
   developers.

- Each start can use one or more Copilot requests (more with a model that
  costs more requests).
- Ctrl+C stops the probe. The report is still written. The parts that did
  not run say so.
- The probe works in a temporary folder, `%TEMP%\wocai-probe-<time>`. The
  report names it. **Do not send this folder.** It holds the raw files of
  Copilot, and the probe does not remove tokens from them. You can delete
  the folder.
- Git ignores the report.

## Known limits

- **Copilot runs in its sandbox, and the sandbox has limits.** Wocai
  starts Copilot with `--allow-all-tools` and `--sandbox`. Each stage and
  each Assistant turn gets a list of the paths that it can read and a list
  of the paths that it can write. Windows enforces these lists for
  Copilot's shell and for each program that the shell starts, and they
  have no network. Copilot's own file tools keep to the lists, but Windows
  does not enforce that. Copilot itself is not sandboxed: it talks to
  GitHub for the model. Names and sizes of files on the disks stay
  visible. SPEC §11, "Sandbox", lists all the limits.
- **Mode off has no sandbox.** `"sandbox": false` in `defaults` of
  `config-copilot\app.json` turns the sandbox off, after a restart. It is
  for tests only. In mode off, Copilot can do what you can do: run any
  command and read and write files as your Windows user. Its only limits
  are the allowed folders and the deny rules that Wocai gives it.
- **Text in a document can control Copilot (prompt injection).** Copilot
  reads the files that you wire into an agent or attach to a message. Text
  in such a file can tell Copilot to run commands. In sandbox mode the
  commands stay inside the lists of the stage or the turn. In mode off they
  run as you: they can read your files, use your GitHub sign-in, or send
  data over the network. A reply of the
  Assistant also goes into the prompts of the later turns. Use only
  documents that you trust.
- **In sandbox mode, Copilot gets no GitHub token in its environment.** It
  signs in from its own store (the sign-in of `copilot login`). A sign-in
  only through `GH_TOKEN` or `COPILOT_GITHUB_TOKEN` does not work in
  sandbox mode.
- **In mode off, your GitHub sign-in tokens are in the environment of
  Copilot.** This is true for `COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN`,
  `GH_ENTERPRISE_TOKEN` and `GITHUB_ENTERPRISE_TOKEN` when they are set. A
  shell command of Copilot (for example `set`) can write a token into
  `run.log`, `assistant.log`, a session file or a workspace file. Wocai
  does not remove tokens from these files. Do not export or share a
  project whose files hold such output.
- **Scripts.** In sandbox mode, Wocai starts no script: a script runs in
  the sandboxed shell of Copilot, and the Run script command is refused. In
  mode off, a script that Wocai starts (a script run, or Run script of the
  Assistant) does not get the token variables. A script that
  Copilot starts from its shell gets them all. Every script runs as you,
  so every script can also read the stored GitHub sign-in (for example
  with `gh auth token`).
- **In mode off, the deny rules apply only to the file tool of
  Copilot.** A shell
  command of Copilot can write any file, also `canvas.json` and the
  `history` folder.
- **Wocai has no sign-in.** Any program on this computer can call each
  route of Wocai as you: also the shell of Copilot and each script. The
  `wocai` command uses no route: it writes its calls as files in a folder
  of the stage or the turn (`attempts` in the config folder), and that
  folder only says who made a change. A change that a program makes
  through a route of Wocai is not part of **Undo this turn**.
- **The sign-in code.** While a sign-in waits, the code is in the memory
  of Wocai, in the page of your browser, and on the clipboard after **Copy
  code**. It is in no log and no file of Wocai. A person who sees the code
  can sign this Copilot in to that person's own account: check the line
  "Signed in as <login>", and do not show the code in a screen share. A
  program on this computer that calls the routes of Wocai can read the
  code, as it can start `copilot login` itself. A page of another web
  server on this computer can start or cancel a sign-in, but it cannot
  read the code. Enter only a code that you asked for.
- **Do not let Copilot change the Python of Wocai.** The scripts and
  Copilot's shell use `<repo>\.venv`, which is also the Python that Wocai
  runs in. Wocai tells Copilot not to install packages, and pip has no
  package index in Copilot's shell and in scripts, but a command can still
  change the folder. If Wocai does not start after a run, delete the
  folder `<repo>\.venv` and run `.\setup.ps1` again. A second
  `setup.ps1` alone does not remove a package that was added.
- **An edit in VS Code during an Assistant turn belongs to the turn.** If
  you edit a project file in VS Code while a turn runs, the history records
  the edit as part of the turn. **Undo this turn** then also removes your
  edit. Do not edit the project while a turn runs.
- **Undo this turn does not see every edit of Copilot.** The history
  records the edits of `canvas.json`, of `files/`, and of the `soul.md`,
  `agent.json`, `workflow/` and `workspace/` of each agent. An edit of
  Copilot outside these places is not recorded, and Undo does not remove
  it. Examples: a new file in the project folder itself, or a file under
  `assistant/`, `history/` or a run folder.
- **The sandbox was measured on one computer only.** The check on a work
  computer is open. In sandbox mode, Wocai starts only a Copilot CLI
  version whose sandbox was checked (now 1.0.107). Another version stops
  each stage and each turn with "Sandbox stop (the version)". A version is
  added to the list (`TESTED_VERSIONS` in `backend\wocai\copilot\sandbox.py`)
  after the probe of the sandbox (not built yet) passed with it. Whether Copilot keeps to the deny rules of mode off is
  not known yet either. The probes find this out.
- **A file that another program holds open.** An antivirus program or the
  search indexer can hold a file. Wocai tries a write 10 times in about
  0.5 seconds. If the file is still held, the write gives an error. Try
  again.
- **Long paths.** A path longer than 260 characters needs the Windows
  setting `LongPathsEnabled`. Without it, use shorter names.
- **Links.** Wocai refuses a symbolic link or a junction in a project.
- **A live turn shows the last 50 steps.** The turn's `assistant.log` has
  all of them. If Wocai stops during a turn, the messages of that turn are
  only in `assistant.log`.
