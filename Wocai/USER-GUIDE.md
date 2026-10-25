# Wocai — User Guide

This guide tells you what you need to use Wocai, and how to find your
projects. The design spec is `Wocai/SPEC.md`.

## What you need

- **Docker** (Docker Desktop on Windows and macOS).
- **VS Code** and its **Dev Containers** extension
  (`ms-vscode-remote.remote-containers`), on the **same machine** as your
  browser and Docker. The "Open in VS Code" buttons use them.

## Start Wocai

```
docker compose up -d
```

Open http://localhost:8700. With no model configured, the setup screen
opens: add one model, test the connection, choose the Assistant's model,
create the first project.

Wocai has one user and no sign-in. Each person runs their own Wocai (their
own set of containers) on their own computer, and reaches their projects
through the app and through VS Code. Do not share one Wocai between
persons: each person who reaches the app uses your configured keys.

## Where your projects are

Your projects are **inside Docker**, in the volume `wocai-projects`. They
are not in a folder on your disk. To see them:

- Press **Open in VS Code** on a project, an agent, a stage, a file or a
  run. VS Code opens that item inside the container `wocai-worker`.
- In Docker Desktop, open **Volumes → wocai-projects**.

Wocai runs as three containers: `wocai` (the app, and the only one with
your keys), `wocai-worker` (runs scripts; VS Code attaches here) and
`wocai-egress` (the scripts' only way to the internet).

**Do not run `docker compose down -v`, and do not delete the volume
`wocai-projects`:** that removes all your projects. Make a backup first
(below).

### The first time you open a link

VS Code asks for permission to open a remote file. Select **Allow**. To
stop this question, set `security.promptForRemoteFileProtocolHandling` to
`false` in the VS Code settings.

The first attach also installs the VS Code server in the container. This
takes about one minute. The server stays in the volume `wocai-home`.

### When the button does nothing

- Make sure that VS Code and the Dev Containers extension are installed.
- Make sure that the container runs: `docker ps` shows `wocai-worker`.
- If you changed the container name in `docker-compose.yml`, change
  `WOCAI_CONTAINER_NAME` to the same name.
- A disabled button with the hint "needs the app to run in Docker" means
  that the app does not run in Docker.
- Known limit: a folder or a file whose name ends with a colon and a
  number (for example `data:2` or `log:3`) does not open correctly: VS
  Code reads the number as a line. Rename it.

## Upgrading to three containers (one time)

Wocai now runs as three containers instead of one. The compose file also
now sets a fixed project name, so `docker compose down` cannot find the old
container. Run these commands once, in order:

```
docker rm -f wocai
docker volume rm wocai-home
docker compose up -d --build
```

- `docker rm -f wocai` removes the old app container. Your projects stay
  safe in the `wocai-projects` volume.
- `docker volume rm wocai-home` deletes the old VS Code server data. VS
  Code installs it again, in the worker, on your next attach.
- `docker compose up -d --build` builds the new images and starts all
  three containers.

## Upgrading to the project environment (one time)

This version adds one Python environment to each project. The packages for
scripts (pandas and the others) are no longer in the image. Run once:

```
docker compose up -d --build
```

- This builds the new image and creates the volume `wocai-envs`. The
  volume holds the environments, on the worker only.
- An older project has no `environment/` folder yet. Its runs do not
  start until it has an environment. Open the project and press **Sync**
  in the Environment panel: Sync writes the default
  `environment/requirements.in`, then builds the environment. A project
  that already has `requirements.txt` but no built environment (for
  example after you deleted `wocai-envs`) gets it at its next run start,
  or when you press Sync.
- A `run.json` file of an older version has no `kind` field, and this
  version does not read it: such a run does not show. To keep an old run,
  add `"kind": "agent"` to its `run.json` (in VS Code, through "Open in VS
  Code"). Or delete the old run.

## Upgrading to the new interface (one time)

This version has a new interface (Phase 9): light and dark themes, a Files
panel, a Console and a message box for the Assistant. Two things change in
your settings.

**1. Move the Assistant's app-wide memory.** Your settings now belong to
you, in `config/users/local/`. The file `config/assistant-memory.md` is not
read any more. Move it **before** you start the new version. In PowerShell:

```
New-Item -ItemType Directory -Force config/users/local
Move-Item config/assistant-memory.md config/users/local/assistant-memory.md
```

In a POSIX shell (bash, zsh):

```
mkdir -p config/users/local
mv config/assistant-memory.md config/users/local/assistant-memory.md
```

If you have no `config/assistant-memory.md`, skip this step. If you start
the new version first, move the file afterward: the memory shows in
Settings → Assistant at once.

**2. Choose the Assistant's model again.** The Assistant's model is now a
setting of each user. Open Settings → Assistant (or the model button in the
message box) and choose it once more. Until you do, the chat panel says so.

Then run once:

```
docker compose up -d --build
```

## Upgrading to stage runs (one time)

This version can run one stage alone, and an Output always shows the file
of the newest successful run that made it. You cannot choose that run any
more. Two things change:

- An export made before this version does not import. Export the project
  again with this version.
- An `agent.json` can still hold a `pin` key. It does nothing, and the next
  change of the agent's settings removes it.

## Appearance

Open Settings → Appearance. A change applies at once; there is no Save
button.

- **Appearance:** Light, Dark, or Automatic (follows your operating
  system).
- **Accent color:** Blue, Purple, Pink, Orange, Green or Graphite.
- **Text size:** Small, Default, Large or Larger. All text changes,
  also the canvas and the code editors.

Wocai keeps these settings on the server, in `config/users/local/`, so they
also apply in a different browser. With "reduce motion" on in your
operating system, the running stage and the Assistant's spark do not move.
The panel layout is kept for each project, on the server too. **View →
Reset layout** returns to the default layout.

## The Files panel and import

The Files panel shows the files of the project: **Inputs** (the folder
`files/`) and **Workflow** (`agents/` and `environment/`). Use the folder
tree on the left, the search, the filter ("Not on canvas" for Inputs, "Not
declared" for Workflow), and the grid or the list. A small dot marks a file
with no node on the canvas, or a file of a run that no stage declared.
Double-click opens a file. Drag a file of `files/` onto the canvas to make
an Input node.

**Files that do not show.** The panel shows only the two scopes above. A
file in the project folder itself, or in another top-level folder, does
not show. Use **Open in VS Code** to see it. A folder shows at most 5,000
entries, and a note tells you when it holds more.

**Import** (the button in the Files panel, or a drop on the panel or on
the canvas):

- **From this computer:** choose files, or drop files or a folder. A
  folder keeps its structure. A drop on the canvas also makes an Input node
  for each file; an import in the Files panel makes none.
- **From another project:** choose a project and its files, and the target
  folder. You can take files from `files/`, from the `workspace/` of an
  agent and from its run folders (not `run.json`). The files are copied
  into the target folder, one level, with no sub-folders.

An import goes into `files/`, and into the `workspace/` and the `workflow/`
folders of an agent, and into their sub-folders. In another folder, Import
is disabled. A file is at most 100 MiB; one import is at most 256 MiB and
1,000 files; a file name is at most 255 characters (fewer with letters
outside ASCII, because the limit is also 255 bytes). When a name exists, the
copy is named `notes (2).md`, and a message tells you which. One import is
one entry in the history, so **Undo** removes all the copies. The source
project does not change.

**Rename** works in the same folders. **Delete** is not possible for
`agent.json`, `soul.md`, the `rules.md` of a stage and the files of
`environment/`: these keep an agent or the environment working. Delete a
file that has a node on the canvas, and Wocai removes the node too.

## The Console

The Console panel shows the live log of a run: the stages, the tool calls,
the output of scripts, the tracebacks and the results. Choose the run at
the top (a running run first, else the last one). The filter "Errors"
shows only the problems; every end of a run that is not "finished" is
one. **Follow** keeps the view at the end; **Open run.log** opens the file.
When a run is deleted while the Console shows it, the text stays and a
note says the log is gone.

## Run one stage

Each stage row of an agent has a small **Run** icon ("Run stage
20-classify alone"). The stage inspector has **Run this stage**. Use it
after you change the `rules.md` of one stage, or after a run failed at that
stage. Only that stage runs, in a new run folder. The later stages do not
run.

- Wocai copies the results of the earlier stages into the new run folder.
  It takes them from one run: the newest run that has all of them. You do
  not choose that run. The stage inspector shows which run it uses, and the
  warnings, before you press Run.
- When no run has the results of the earlier stages, the stage run does not
  start. The message names the stage that must run first.
- The first stage has no earlier stage. It uses only the wired inputs.
- The Runs panel and the Console show the run with a `stage 20-classify`
  badge. Resume works on a stage run that failed or was stopped.
- The Run icon is off when the agent has no model, or when a run of the
  agent is in progress.

After a stage run, the Outputs that later stages made from the old results
show a **stale** badge. Point to the badge to read why. To make such a file
again, run its stage alone, or run the agent. A stale Output does not stop
a run that reads it: the run report and `run.log` of that run name it.

## Keep a version of a file

An Output always shows the file of the newest successful run that made it.
To keep one version of a file, use **Save a copy**. It is the icon button
in the title bar of each file window, also for a file of a run.

- Wocai copies the file, as it is on disk, into `files/`. The name gets
  the date and the time of your computer (your local time):
  `report.md` becomes `report-2026-10-25-1432.md`. When that name is taken,
  the next copy gets `-2`, `-3` and so on.
- Save your changes first: the button is off while the window has changes
  that are not saved.
- A message shows the name of the copy. The copy shows in the Files panel
  under `files/`, with the mark "Not on canvas".
- To give an agent this fixed version, drag the copy from the Files panel
  onto the canvas. This makes an Input node. Then wire the Input into the
  agent.
- A new run, a change of the source file or a delete of the run does not
  change the copy. **Undo** removes the copy.
- A copy is at most 100 MiB. For a larger file, copy it in VS Code.
- A copy of a run's file goes out with an export of the project, because it
  is in `files/`.

## The project environment

Each project has one Python environment. Every agent of the project, and
the Assistant, run their scripts in it. You and the Assistant change it.
Agents do not.

Open it with **View → Environment**. The panel shows the state, the two
files, the **Sync** and **Update** buttons, the log of the sync that runs
now, and the logs of past syncs.

### The files

The files are in the project folder, in `environment/`:

- `requirements.in` — the packages the project wants, one per line. You
  edit it (or the Assistant does). Edits are undoable.
- `requirements.txt` — the exact versions (the pins). Sync writes it. Do
  not edit it by hand. Its first line names the `requirements.in` it came
  from.
- `logs/` — one log per sync. A log is a record: undo does not remove it.
  You can delete a log in the panel.

A new project starts with numpy, pandas, openpyxl, pillow and pypdf. It
starts its first Sync at once: the panel shows `Syncing…`, then `Ready`.

### Sync and Update

- **Sync** applies `requirements.in`. Pins that are already there stay
  where they can; only a package that you added or changed gets a new pin.
  Then Sync installs the pins.
- **Update** moves every pin to the newest version that `requirements.in`
  allows, and builds the environment again from nothing.

You cannot sync while a run is live in the project, and you cannot start a
run while a sync runs. While a sync runs, an undo or a redo of an edit in
`environment/` waits until the sync ends, and so does an undo of the
Assistant turn that started the sync; other undos work. A run
that finds `Not synced` or `Failed` does not start: press Sync first. When
the last sync failed, open its log: it tells why.

### Wheels only

The image has no C compiler. A package must come as a wheel (a ready
build). Most common packages have wheels for Python 3.12 on Linux. A
package that needs a compiler fails, and the log says so.

### Disk space and backup

- The environments are in the volume `wocai-envs`, not in the project.
  `wocai-envs` is **not** in the backup below, and you do not need it:
  Sync builds each environment again from `requirements.txt`.
- Each project has its own copy of each package. A project with the
  default list uses about 120 MB (measured on 2026-09-27). The download cache in `wocai-envs`
  also grows with time. To get the space back, delete the volume while
  Wocai is stopped (`docker compose down`, then
  `docker volume rm wocai-envs`, then `docker compose up -d`), and press
  Sync in each project.
- A script can change files in the environment. Such a change stays until
  the next **Update**. If an environment acts strangely, press Update.

### Do not put a token in `requirements.in`

`requirements.in` can name a different package index (`--index-url`). Do
not put a token or a password in that URL: the project folder is portable,
and the file goes with it.

### Run a script

A Script node, and a `.py` file window under an agent, has a **Run**
button. It asks for the arguments and runs the script alone, with no
model, in the project environment. The run shows in the Runs panel and the Console with a
`script` badge. Its folder has `stdout.txt`, `stderr.txt` and a report.
Save the file first: Run is disabled while the file has unsaved changes.
Do not put a key in the arguments: Wocai refuses it.

## Scripts and the network

A script an agent runs, and a sync, can reach public internet addresses,
through a proxy. They cannot reach your computer, your local network, or
the app itself.

## Back up and move projects

To share one project with another person, or to move it to another
computer, use Export project and Import project… in the app. See
[Share or move a project](#share-or-move-a-project).

The commands below work on the volume. Run them in PowerShell or in a POSIX
shell (bash, zsh). cmd.exe does not know `${PWD}`.

Copy one project out of the container (this copies every file of the
project, the history included):

```
docker cp wocai:/data/projects/<project> ./<project>
```

Back up all projects into one file:

```
docker run --rm -v wocai-projects:/data:ro -v "${PWD}:/backup" alpine tar czf /backup/wocai-projects.tgz -C /data .
```

Restore that file into the volume (as uid 1000, the app's user). Run
`docker compose up -d` one time before, so that the volume exists and
belongs to that user, then `docker compose stop` until the restore is
done:

```
docker run --rm -u 1000:1000 -v wocai-projects:/data -v "${PWD}:/backup" alpine tar xzf /backup/wocai-projects.tgz -C /data
docker compose start
```

## Share or move a project

Use **Export project** to make one `.zip` file of a project. Use **Import
project…** to make a new project from such a file. Both work inside the app.
You do not need Docker commands.

### Export a project

Export project is a button on each project in the project picker, and in the
toolbar of the open project. Wocai builds the file first. The dialog then
shows the size of the file, the number of files, and how many names Wocai
left out. When you press **Download**, the browser saves `<project>.zip`. The
project does not change.

An export holds only the parts of a project that the app owns:

- `canvas.json` and the `files/` folder,
- for each agent: `soul.md`, `agent.json`, `workflow/` and `workspace/`,
- `environment/requirements.in` and `environment/requirements.txt`.

An export does **not** hold:

- the history (so the undo list), the Assistant chat and the Assistant memory
  of the project,
- the runs and the sync logs,
- the models and the keys (they are in `config/`, never in a project),
- names that start with a dot (`.git`, `.env`, `.venv`), `__pycache__`
  folders, temporary files, links, and names that the app cannot use.

The same file serves to share a project and to move it. A **move** loses the
history, the chat and the runs. If you need them, copy the whole project with
`docker cp` (see the section above) or make the backup.

Wocai warns you in the dialog when another Wocai could not import the file:

- the project has more than 5,000 files,
- the project has more than 10,000 files and folders.

You can still download the file.

Wocai refuses an export in these cases, and the dialog says why:

- A run, a Sync or an Assistant turn works in the project. Wait until it ends.
- A file holds one of your configured API keys. The dialog names the file,
  never the key. Remove the key from the file, then export again. A URL with
  a user name or a password in a requirements file is refused in the same way.
- A file that the app cannot read as valid, for example a damaged
  `canvas.json`.
- The files of the project are over 1 GiB in all. Remove files, then export
  again.
- One file is over 256 MiB. The dialog names the file. Make it smaller or
  remove it, then export again.
- The export file (the zip) is over 1,032 MiB (1 GiB plus 8 MiB), the most
  that an import takes. Remove files, then export again.
- The parts of the project that go out have more than 50,000 files and
  folders. Remove files, then export again.
- Two names are the same when Wocai ignores the case and the accents, for
  example `Report.md` and `report.md`. Rename one, then export again.
- A path is deeper than 32 levels or longer than 1,024 bytes. Rename or
  remove it, then export again.
- A requirements file is larger than 256 KiB, or it is not UTF-8 text.
- The name of the project has no letter or digit, for example a folder that
  you renamed to `日本語`. Rename the project with letters or digits, then
  export again.

The export file stays in the app container for 10 minutes at most. Wocai
deletes it after the download.

Wocai builds the file in one step. For a large project (near 1 GiB) this
step takes about 5 to 10 seconds, and during that time the app does not
answer other requests.

### Import a project

Press **Import project…** on the project picker and choose a `.zip` file that
an export made. A dialog opens before anything is written. It tells you that
an imported project is code from its sender, and how many scripts the file
holds. Press **Import** to go on. During the upload, **Stop** ends it.

An import makes a **new** project. It never changes a project that exists. The
name comes from the file. When that name is in use, Wocai adds `-2`, `-3` and
so on. The new project has an empty history, no Assistant chat and no runs.
Wocai opens it when the import ends. A message names, for each agent, the
model it uses, or says that the model of the sender is not configured on your
computer. In that case, choose a model for that agent.

An import starts **no Sync**. The environment of the new project shows "Not
synced".

**An imported project is code from its sender.** When its scripts run, and
when you press Sync, they can read and change all your other projects, and
they can reach the internet (see "Scripts and the network"). Before you run
anything:

1. Read `environment/requirements.in` and `environment/requirements.txt`.
2. Read the scripts of the agents.
3. Then press Sync.

Import a project only from a person you trust.

Wocai refuses a file that is not a Wocai export, a file with a format that
this version does not know, and a file over the limits: 5,000 files, 10,000
entries (files and folders), 256 MiB for one file, 1 GiB in all (the files
before compression), 1,032 MiB for the zip file. These limits are larger than
the limits of an import in the Files panel. The message names the first problem. Nothing is
written in that case. If you press Stop and the new project is in the list
after all, the import had already ended. An export of a Wocai before
2026-10-25 has format version 1, and this version does not import it:
export the project again with this version.

### The backup of all projects

An export is not a backup. The backup of all projects is still the `tar` of
the volume (see "Back up and move projects").

## Move an old `./projects` folder into the volume

Before this version, projects were in a `./projects` folder next to
`docker-compose.yml`. To move them:

```
docker compose up -d
docker compose stop
docker run --rm -u 1000:1000 -v wocai-projects:/data -v "${PWD}/projects:/src:ro" alpine sh -c "cp -R /src/. /data/"
docker compose start
```

The first command makes the volume and gives it to the app's user
(uid 1000). Stop the app before the copy: the file watcher must not see
a project that is only partly copied. Then make sure that the projects
show in the picker, and delete the old folder.

## Models and keys

Keys stay in `./config` on your disk. They never go into a project. You can
give a key inline in Settings, or put it in a file in `./config` and name
that file (`api_key_file`).

Note for z.ai: a GLM Coding Plan key works only on
`https://api.z.ai/api/coding/paas/v4`.

### Prices of a model

In Settings, each model has optional **prices**: US dollars per million
tokens for input, for cached input (leave it blank to use the input price)
and for output. Get them from the provider. When a model has prices, the
Runs panel and the turn footer show the cost of a run and of a turn. Wocai
calculates the cost when it shows it, and does not store it. With no
prices, the cost shows "—". A budget is always in tokens.

## Token use: the prompt cache and masking

### The context window of a model

In Settings, each model has an optional field **Context window (tokens)**:
the largest request the model accepts, from the provider's documentation
(at least 1,024). Masking and compaction (below) use it. Leave it blank if
you do not know it; masking then starts at a flat 100,000 tokens, and
compaction starts only when the provider refuses a request that is too
large. To remove a value, clear the field and save.

### The cache hit rate

z.ai, OpenAI, DeepSeek and OpenRouter keep a prompt cache: when a
request starts with the same text as an earlier one, they read that part
from the cache. Cached tokens cost less on providers that price them
lower. Wocai puts the text that does not change first in each request, so
the cache can hit.

The Runs panel, the stage timeline and the Assistant's turn footer show
the **cache hit rate**, for example "82% cached": the cached tokens as a
share of the prompt tokens, rounded down. The run report adds "N cached
(P%)" to each spend.

The hit rate is not shown when:

- the provider does not report token usage (for example Ollama or LM
  Studio), or
- the provider does not report cached tokens.

Wocai then shows nothing, not 0%. A model call that does not report cached
tokens counts as not cached. So if you change the model of an agent to one
that does not report the cache, the percent of that stage is lower than
the real rate.

The stage token budget counts all prompt and completion tokens, cached
tokens included. The hit rate does not change the budget.

### Masking

In a long stage or Assistant turn, old tool results (files read, folder
lists, script output) fill the context, and each model call sends them
again. **Masking** replaces old results with a short note in the request,
for example `[Old tool result cleared: 48210 chars. Call read_file again
with the same arguments if you need it.]`. The agent can read the file
again if it needs it. The stored messages, the run folder and the run
report do not change.

Masking clears only the results of tools that read (`read_file`,
`list_files`, the Assistant's `get_canvas` and run status, and the output
of `run_script` and `sync_environment`). The note for the Assistant's
`run_script` and `sync_environment` names the saved output files, so the
Assistant can read them. It never clears the results of tools that change
something, a result the model has not received yet, the start of the
conversation (the rules, the run folder, the files to deliver, the resume
facts), or what the model wrote itself, such as the text of a file it
wrote.

It clears many results at once, and only when it removes enough tokens.
Each clearing changes the start of the request, so the provider's cache
must fill again for one call; many small clearings would cost more than
they save.

Settings, block **Masking**:

| Setting | Default | What it does |
|---|---|---|
| Clear old tool results | on | Off: every request sends the full list. |
| Clear when the context is this full | 0.6 | A share of the model's context window (above 0, at most 0.95). A model with no context window set clears at 100,000 tokens. |
| Keep the last N results | 5 | The newest tool results always stay in full (at least 1). |
| Clear only when at least this many tokens can go | 20,000 | The smallest clearing that is worth the cache cost (0 or more). |

A change applies from the next stage or the next Assistant turn; no
restart is necessary.

Each clearing is recorded: a line in the run report ("Context masking:
cleared 12 tool results, about 45000 tokens (iteration 31)."), a line in
`run.log`, an entry in `run.json`, and "Masking: N clearings" on the stage
timeline. For the Assistant, the line goes to `assistant/assistant.log`.

### Compaction

Masking cannot clear everything. The text that the model wrote itself
(for example the text of a file that it wrote), the results of tools that
change something and the newest results stay in the request. In a very long
stage or Assistant turn, these fill the context too.

**Compaction** is the next step. It replaces the older part of the stage
attempt or the turn, in the request only, with a **summary** that the same
model writes. The summary keeps the task state, the files, the scripts that
ran, the errors and their fixes, the decisions and the next steps. The
newest steps, and the start of the conversation (the rules, the run folder,
the files to deliver), stay as they are. The stored messages, the run folder
and the run report do not change. The files on disk are the record, and
the summary tells the model to read a file again before it depends on a
detail of it.

Masking goes first. Compaction starts only when the request is still too
large after masking.

**A summary costs tokens.** Each summary is one more model call, and it
counts in the spend of the stage, the run and the turn, in the cost and in
the stage token budget. The call is not an iteration: it does not count
toward the iteration limit. The call after a compaction pays the full price
for the summary and the newest steps, because the cache must fill again
for them. The start of the request stays in the cache.

**When it starts.** Compaction starts in one of two ways:

- Before a call, when the request is above the **compaction trigger**. The
  trigger is a share of the model's **context window** (Settings, the model
  entry), and it leaves room for the model's output limit. A model with no
  context window set has no trigger. This is the reason to set the context
  window.
- After the provider refuses a request because it is too large. Compaction
  then makes one summary at once and calls the model again. This works also
  when no context window is set.

**The limit.** At most 3 summaries (the default) can run for each stage
attempt or Assistant turn. A summary that fails also counts. At the limit,
no more summaries run, and the stage or the turn stops at the next refusal
of the provider. The reason says "Compaction was tried 3 times in this
attempt, the limit". Then split the stage into smaller stages, or raise the
limit in Settings. A resumed stage starts with no summary: its resume facts
are in the start of the conversation.

**If a summary fails.** A summary can fail when the model call fails, the
summary is cut at the output limit, the provider stops the call, the summary
is empty, or the summary is longer than half of the messages that it
replaces. Wocai does not use a failed summary. Before a call, the stage
continues with no compaction, because the request can still fit. After a
refusal, the stage or the turn stops, and the reason gives the failure.

Settings, block **Masking**, has a part **Compaction** below the masking
fields:

| Setting | Default | What it does |
|---|---|---|
| Summarize older messages when masking is not enough | on | Off: no summary request is sent. A refusal for a request that is too large then stops the stage or the turn at once. |
| Summarize when the context is this full | 0.8 | A share of the model's context window (above 0, at most 0.95). It must be at least the value of "Clear when the context is this full". |
| Keep the last N steps | 4 | The newest steps always stay in full (at least 1). A step is one reply of the model and the results of its tool calls. |
| At most N summaries per stage attempt or turn | 3 | The limit (1 to 20). |

**The two triggers.** Masking must start before compaction. So Settings
refuses to save when the compaction value is below the masking value, and it
names the field. This rule is checked only when you save. If you edit
`config/app.json` by hand and break it, Wocai still starts and the file still
loads. Settings then opens on it, shows the problem and does not save until
you fix one of the two values. An `app.json` with no `compaction` entry uses
the defaults above.

A change applies from the next stage or the next Assistant turn; no
restart is necessary.

**Where to see it.** Each compaction is recorded, so it is never silent:

- The run report has one line for each compaction: "Context compaction: 42
  messages replaced by a summary of about 1800 tokens (iteration 37; the
  summary call: …)." or "Context compaction failed at iteration 37: …". It
  does not hold the summary text.
- `run.log` has a `[compact]` line, and under it the summary text as lines
  that start with `summary |` (at most 16,000 characters). The Console shows
  them. For the Assistant, the line and the summary are in
  `assistant/assistant.log`. This is the only place that holds the summary
  text.
- `run.json` has the numbers of each summary call (not the text).
- The stage timeline shows **Compacted N×** on the row of the stage (N is
  the number of summaries that were made), or **Compaction failed** when
  every summary call of the stage failed. Its tooltip gives the messages,
  the summary tokens and the failures.
- In the Assistant chat, a step shows "Context compacted: 42 messages →
  summary of about 1,800 tokens", or the failure. The tooltip of the context
  meter says "Compacted N× in this turn". The size on the meter is the size of
  the last main request, not of the summary call. The turn in `transcript.md`
  has one line for the compactions.
