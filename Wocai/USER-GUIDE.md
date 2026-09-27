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
model, in the project environment. The run shows in the run monitor with a
`script` badge. Its folder has `stdout.txt`, `stderr.txt` and a report.
Save the file first: Run is disabled while the file has unsaved changes.
Do not put a key in the arguments: Wocai refuses it.

## Scripts and the network

A script an agent runs, and a sync, can reach public internet addresses,
through a proxy. They cannot reach your computer, your local network, or
the app itself.

## Back up and move projects

Run the commands below in PowerShell or in a POSIX shell (bash, zsh).
cmd.exe does not know `${PWD}`.

Copy one project out of the container:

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

## Token use: the prompt cache and masking

### The context window of a model

In Settings, each model has an optional field **Context window (tokens)**:
the largest request the model accepts, from the provider's documentation
(at least 1,024). Masking (below) uses it. Leave it blank if you do not
know it; masking then starts at a flat 100,000 tokens. To remove a value,
clear the field and save.

### The cache hit rate

z.ai, OpenAI, DeepSeek and OpenRouter keep a prompt cache: when a
request starts with the same text as an earlier one, they read that part
from the cache. Cached tokens cost less on providers that price them
lower. Wocai puts the text that does not change first in each request, so
the cache can hit.

The run monitor, the stage timeline and the Assistant's turn footer show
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
