# Wocai — Work Canvas AI

**Design specification of the `copilot-local` branch — 2026-09-02, amended up to 2026-10-26 on the main line, amended 2026-10-27 for this branch, and amended 2026-11-09 for the sandbox**

Status: approved design. This document defines vision, architecture, and
behavior. It intentionally contains no code; each build phase (§15) gets its
own implementation plan.

The amendments of the main line up to 2026-10-26 (CR-002 to CR-019) are
recorded in `.docs/todo_done.md`. The text below includes the points of
those amendments that are true for this branch. This document describes the
`copilot-local` branch only.

**Amended 2026-10-27 for the `copilot-local` branch**, approved by the user
with its design, `.docs/plans/copilot-local-design.md`. The user approved
that the approval of the design is also the approval of these SPEC changes
(design §14). The branch runs Wocai on native Windows, and GitHub Copilot
CLI is its only AI. The changes:

- These parts of the main line are not in this branch: the containers
  (Docker, the script worker, the egress proxy), the per-project Python
  environments, the model manager with its keys, Wocai's own tool loop,
  token budgets and spend, masking, compaction and prompt caching, the
  context meter, and the Assistant's memory files (§1, §3, §4, §5, §6, §8,
  §9, §10, §11, §13, §14).
- An agent stage is one `copilot -p` process. It reads a prompt file, works
  in the agent's workspace, and ends with `wocai finish-stage` or
  `wocai fail-stage` (§5).
- An Assistant turn is one `copilot -p` process in the project folder (§6).
- The `wocai` command is the only way for Copilot to change the structure
  of a project. A call token for each stage attempt and each turn names the
  author of each call (§6a, new). The amendment of 2026-11-09 (below)
  replaced the token with the exchange folder.
- The Copilot settings replace the model settings (§8). The start on
  Windows replaces the containers (§10). Safety is simplified for a demo
  (§11). The tests use a fake Copilot (§13).
- Two decisions of the user, of 2026-10-27, after the design: the Host and
  Origin guards stay (§11; the design said that they go), and the
  arguments of a script have at most 32,000 characters in total (§11).

**Amended 2026-11-09 for the sandbox (TASK-092)**, approved by the user
with its design, `.docs/plans/copilot-sandbox-design.md` (option A, the
exchange folder). The changes:

- Each stage attempt and each Assistant turn runs in the sandbox of
  Copilot CLI (`--sandbox`), with a policy of its own that lists what it
  can read and write (§5, §6). The sandbox mode is the key
  `defaults.sandbox` of `app.json`; a missing key means on (§8). Mode off
  is temporary (§8).
- The `wocai` command reaches the app through an exchange folder of each
  attempt and each turn, in both modes. The call token, `WOCAI_URL`,
  `WOCAI_TOKEN` and the two HTTP routes of the command are gone (§6a).
- In sandbox mode, Wocai's script executor does not run: a script runs in
  the sandboxed shell of Copilot. The Assistant has twelve tools (§5, §6).
- Stops detect a sandbox that is off or wider than its lists, and end the
  attempt with `copilot_error` (§5). The run report records the mode
  (§5). SPEC §11 has a new part, "Sandbox", with the limits for IT.

**Amended 2026-12-07 for the sign-in to Copilot (TASK-095)**, approved by
the user: a "Sign in to Copilot" button starts Copilot's own device code
sign-in and shows its URL and code, the check gives the stored account, and
the first-run page has a sign-in step (§8, §11, §14).

---

## 1. Vision

Wocai is a portable reasoning workbench. You describe work visually: drop
files onto a canvas, wire them into agents whose jobs are written in plain
markdown, and watch them execute staged workflows that produce scripts,
files, and images — every artifact landing back on the canvas as a real,
inspectable file. An embedded Assistant builds alongside you: it can write
an agent's soul, add stages, rewire the graph, and kick off runs, all
through conversation, with undo/redo protecting every step.

Wocai generalizes the Req_Extractor pipeline (kept as read-only reference
in `archive/`): what was one hand-run, file-based staged pipeline driven by
Claude Code becomes something you can build, run, and evolve visually for any
document/file-processing job — with the same core ethos:

- **State is files.** A project is a folder of human-readable files. If a
  file exists, the work it represents is done. Nothing hides in a database.
- **Rules are markdown.** An agent's identity and every stage's behavior
  live in `.md` files a human can read, diff, and edit directly.
- **Reports are the trail.** Every run leaves a written record of what was
  done and why.
- **Agents have real workspaces.** Inside its workspace an agent has
  Claude-Code-level freedom: write files, write scripts, run them, read
  errors, fix them, iterate.

On this branch, the AI work is done by **GitHub Copilot CLI**. Wocai starts
Copilot as a subprocess for each agent stage and for each Assistant turn
(§5, §6). Wocai itself calls no AI provider and holds no API key. The app
runs natively on Windows from its own folder, with one Python venv in that
folder (§10). The purpose of the branch is a demo and a test of document
workflows in a work setting where the computers are Windows, Docker is not
available, and Copilot CLI is the only AI tool that is allowed.

### Non-goals (this branch)

- Not a multi-user collaboration platform. Wocai has one user and no
  sign-in. There is no sharing and no concurrent editing of one project.
  Remote access is not a goal: the app listens on `127.0.0.1` only (§10).
- Not a full sandbox. Each stage attempt and each turn runs in the sandbox
  of Copilot CLI. The operating system limits Copilot's shell and every
  program that it starts. Copilot's file tools and its host process are
  not sandboxed by the operating system, and the host process uses the
  network for model calls (§11, "Sandbox"). Mode off (temporary, for
  tests) gives no isolation: Copilot and the scripts run as the user who
  started Wocai.
- Not a marketplace/plugin system. Six object types, one script language
  (Python).
- One AI provider: Copilot CLI. No other provider, and no MCP server: the
  `wocai` command (§6a) is the only integration.
- No token budgets, costs, cache rates, masking, compaction or prompt
  caching.
- Windows only. Not Linux, not macOS.

---

## 2. Concepts and object model

The canvas holds six object types. Every object is backed by real files.
Five of them are canvas nodes; the sixth, the Workflow, is rendered inside
its agent's node rather than as a node of its own. Stages render as rows of
that node, and Outputs are docked to it.

| Object | What it is | Backing files |
|---|---|---|
| **Input** | One file the user provides (PDF, image, CSV, …) | one file under the project's `files/`, at any depth |
| **Agent** | An AI agent that Copilot CLI runs: a soul, a workspace, a Copilot model, a time limit, an output template | `agents/<name>/soul.md` + `agent.json` + `workspace/` |
| **Workflow** | The agent's staged plan; belongs to exactly one agent; rendered inside the agent node, never a node of its own | `agents/<name>/workflow/` |
| **Stage** | One step in a workflow: rules + optional attached scripts; a row inside the agent node | `workflow/<nn>-<name>/rules.md` (+ `scripts/`) |
| **Script** | A Python file — user-written or agent-generated | a `.py` file in an agent's `workspace/` or in a stage's `scripts/` |
| **Output** | A file the agent declares in its output template; docked to the agent; materialized by runs | an entry in `agent.json`'s `outputs`, resolving to a file in the agent's `runs/<run-id>/` |

### Edges are typed and meaningful

| Edge | Meaning |
|---|---|
| Input → Agent | data in: the agent's run receives these files |
| Output → Agent | chaining: one agent's output feeds the next agent (this is how multi-agent pipelines form) |
| Script ⟂ Stage | attachment: the script is available to (or mandated by) that stage |

An Output is **docked** to its agent — declared in the agent's output
template — not wired to it: ownership, not an edge. The wiring is
executable, not decorative: pressing Run resolves edges to determine what
files a run receives.

### Object details

**Agent.** `soul.md` is the agent's identity: who it is, its job, its
style, its standing constraints. The agent also has two settings in
`agent.json`: the **Copilot model** of its stages (free text, at most 100
characters, for example `claude-sonnet-4.5`, `gpt-5` or `auto`; with no
value, the default of Settings, §8) and the **time limit** of one stage
attempt in minutes (1 to 600; with no value, the default of Settings).
Its `workspace/` is free scratch space it fully controls. Its `runs/`
folder accumulates one subfolder per run.

**Workflow and stages.** A workflow is an ordered list of stages, numbered
with gaps (`10-extract`, `20-classify`, …) in Req_Extractor style so
stages can be inserted later. Each stage has exactly one `rules.md` (v1
keeps one md per object, deliberately). A stage may have attached scripts.
A "deterministic" stage is simply a stage whose rules say "run this
script, do not improvise" — one stage model covers judgment and
deterministic work alike.

**Scripts.** Python only. Scripts attached to stages are part of the
design (versioned by history); scripts an agent writes mid-run live in its
workspace or run folder and are part of the execution record. In
sandbox mode, a script runs in the sandboxed shell of Copilot, in a stage
or in an Assistant turn. In mode off (temporary, §8), a script under an
agent's folder can also run alone, with no Copilot, as a script run (§5).
Every script runs with the Python of the app's one venv, which holds the
document packages (§10).

**Outputs.** An agent declares what it delivers in its **output
template**: an ordered list in `agent.json` of entries, each with a file
name and a one-line description. The template is the only source of Outputs:
every entry is one Output node, docked to the agent node in template order,
derived from `agent.json` when the canvas is read — `canvas.json` stores no
Output node. An Output exists *before* any run and renders as a placeholder
until a run produces a file of that name. The user cannot choose the run
that an Output shows; the app chooses it with one rule:

1. The **candidates** are the runs of the agent with the status `finished`
   that are an **agent run**, or a **stage run** (§5) whose own stage
   declared that file through `finish_stage`. A file that a stage run only
   copied from its source does not count; a stage that overwrites a copied
   file and declares it made that file.
2. The Output follows the newest candidate, by its creation time, then its
   run id.
3. It shows a file when that run holds a file of that name at its folder
   root, else a placeholder. It never falls back to an older run.

A script run is never a candidate. A failed run's file never shows on an
Output: the user opens it from the Runs panel or the Files panel, and can
keep it with Save a copy (§4). An Output is a file or a placeholder; it is
never "missing" (§12). A chain edge from an entry that is later removed
from the template renders as broken until the user deletes it (§12).

**Stale Outputs.** After a successful stage run of stage N, the Outputs
that later stages made from the old results of N are **stale**. They stay
stale until a run makes them again. An Output is stale when all of these
are true:

- it shows the file of run R;
- a successful stage run T of stage N exists;
- N is before M in R's own stage order;
- T finished N after R's stage N was made.

M is the stage that made the file in R: in a stage run, its own stage; in
an agent run, the last stage of R whose declared outputs hold the file, or
R's last finished stage when no stage declared it. R's own stage order is
its copied stages, then its stages; a stage run of a stage that is not in
that order (a renamed stage) does not make the Output stale. The time at
which R's stage N was made is the time when N finished in R; for a copied
stage, the finish time that the copy record carries (§3). Only a
successful **stage run** makes an Output stale: a full run that finishes N
again and then fails at a later stage does not, because no Output moved.
The app derives the stale state from the `run.json` files when it reads
the canvas; nothing stores it. It ends with no record, when a newer
successful full run, a resume that finishes a run, a stage run of M whose
source holds T's stage N, or a delete of T changes the facts. The Output
row shows a "stale" badge (§4) with this sentence, and the Output's
inspector shows the same sentence: "Stale. Run <R> made this file in stage
30-report from the results of 20-classify of <date>. Stage run <T> made new
results of 20-classify on <date>. To make this file again, run stage
30-report alone, or run the agent." The note names the newest such T. In
the UI, each date of the sentence is the local day and time, for example
"24 Oct 09:15", with the year when it is not this year. The report,
`run.log` and `get_canvas` give the times as `run.json` records them. A
stale Output is a state, not an error (§12). An agent wired from a stale
Output is not marked, its chain edge has the usual look, and its runs are
not refused: their report header and their `run.log` name the stale
upstream (§5). A copy made with Save a copy is never stale.

**Stage outputs.** What a stage declares through `finish_stage` is shown on
its stage row inside the agent node — the declared outputs of the newest
workflow run (an agent run or a stage run) that ran that stage — openable,
and promotable to the output template — and is never a node of its own.

**A stage folder with no node.** A run finds its stages from the workflow
folders, so a numbered folder with no stage node still runs. The agent node
shows it: a row in stage order with the text "Not on canvas", "Add to
canvas" (it gives the folder a node, as one undoable canvas change) and
delete. "no stages yet" shows only when the agent has no row of either kind.
A reorder sends every numbered folder that exists, those with no node too, so
a stage node whose folder is gone has no reorder action. When a folder with
no stage number, or with a name that the app cannot use, stops every run, the
agent node says so.

---

## 3. A project on disk (the file-first contract)

A project is one folder of the projects root: `<projects root>/<project>/`.
The projects root is `<user home>/Wocai/projects/` by default
(`WOCAI_PROJECTS_ROOT` changes it, §10). The app owns `canvas.json`, `history/`, the `assistant/`
folder and each run's `run.json` (see the contract below). Everything else
is plain, human-editable content.

```
projects/<project>/
  canvas.json              # node positions, wiring, object registry — no workflow or output nodes
  files/                   # user-dropped input files
  agents/<agent>/
    soul.md                # who the agent is, its job, its style
    agent.json             # Copilot model, time limit, output template (small, stable, documented)
    workflow/
      10-extract/
        rules.md
        scripts/           # scripts attached to this stage
      20-classify/
        rules.md
    workspace/             # agent's free scratch space (persists across runs); Copilot's working folder
    runs/<run-id>/         # per-run (an agent run, a stage run or a script run): outputs, run.json,
                           #   run-report.md, run.log, agent-written files; per stage attempt, the
                           #   folder <stage>/ with prompt.md, copilot-session.md and, in sandbox
                           #   mode, the sandbox-* records (§5); a stage run also has the copies of
                           #   the earlier stages' results; a script run (mode off) also has
                           #   stdout.txt, stderr.txt
  assistant/              # the Assistant's own conversation (store-owned)
    transcript.md         # every turn, human-readable
    transcript.jsonl      # every turn, machine-readable: status, messages, changes
    assistant.log         # the trail of Copilot's events in each turn, one line per event
    turns/<turn id>.md    # the prompt file of each turn; <turn id>-session.md is Copilot's own record;
                          #   in sandbox mode, <turn id>-sandbox-* are the sandbox records (§6)
  history/                 # undo/redo log + before-content blobs (app-managed)
```

Wocai has one user, whose author id is `local` (§9). The projects are
directly in `<projects root>/<project>/`, and the user's config is in
`<config root>/users/local/` (§8).

**The contract:**

- The canvas is a *view* of the folder, never a competing copy. Edits made
  directly on disk (e.g. editing a `rules.md` in VS Code while the app
  runs, or an edit that Copilot makes with its own file tools) are picked
  up by a file watcher, reflected on the canvas, and recorded as history
  entries (§7).
- `canvas.json` holds only what files cannot: node positions, edge wiring,
  and the registry mapping node ids to backing paths. It holds no Workflow
  node and no Output node: the workflow is read from the agent's folder,
  and Outputs are derived from the output template in `agent.json`. If `canvas.json`
  references a file that vanished, the node renders in a
  "missing backing file" state (§12) — the app never silently
  self-repairs or crashes.
- `agent.json` holds the agent's Copilot model (`model`), its time limit
  (`time_limit_minutes`) and its output template (`outputs`). Each template
  entry is `{name, description}`. A key that the app does not know is
  ignored when `agent.json` is read, and the next write of the file does
  not write it again.
- `canvas.json`, `history/`, `runs/<run-id>/run.json` and the `assistant/`
  folder are store-owned; everything else in a project is plain, human-editable
  content. `run.json` holds a run's status and its resume point — neither
  can be derived from which files exist. It also records the run's Copilot
  model (the model of its first stage, when the run started or resumed),
  and for each stage: its status, its attempts, when its latest attempt
  started and ended, the time limit of that attempt, how the stage ended
  (`ended_by`: `finish_stage`, `fail_stage`, `no_result`, `copilot_error`,
  `time_limit`, `internal_error` or `cancelled`, §5), its reason, its
  declared outputs and the Copilot session file of its latest attempt.
  Everything a human needs to read is in `run-report.md`; `run.json`
  is the machine copy. `run.json` also records the run's `kind`: `agent`
  (a run of the workflow), `stage` (a run of one stage of the workflow,
  §5) or `script` (one script, §5). The field is required: a `run.json`
  with no `kind` is not read as a run. A run of kind `stage`, and only such
  a run, has a `stage_run` record: the stage that runs, its position and
  the number of stages in the workflow at the start, the source run (none
  for the first stage), each copied stage (its folder, the run in which it
  really ran, the time it finished there, and the copied paths in this
  run's folder), whether the copy ended, the number of files and bytes
  copied, and the warnings of the start. When the source is
  itself a stage run, a stage that it copied keeps the run in which it
  really ran and that finish time, so the record names the run that did
  the work, also after the source is deleted. A stage run's `stages` hold
  one stage, the stage that runs; the copied stages have no attempts.
  A script run records its script and its script limits (§5).
- A stage run's `run-report.md` starts with this header, then the stage's
  usual `## Stage <nn> — <date>` sections (§5):

  ```
  # Stage run <run-id>

  Agent: <agent>. Copilot model: <model>. Started: <time>.
  Stage: 20-classify (2 of 3). Only this stage runs. The later stages do not run.
  Source run: <S>, the newest run in which 10-extract finished.
    10-extract: made in run <S>; 2 files copied.
  Copied into this folder (3 files, 12 MB):
    agents/a/runs/<T>/pages.json (from agents/a/runs/<S>/pages.json)
    …
  Warning: <the warnings of the start, if any>
  ```

  With no Copilot model set, the model text is "the default of Copilot".
  The copied list names at most 50 paths and says when it is cut. A size
  has one decimal below 10 and a whole number from 10, in KB, MB or GB of
  1024, as the Files panel shows it. For one file, the texts say "1 file"
  ("1 file copied", "(1 file, …)"); with no file, the stage line says "no
  files copied", and the header says "Copied into this folder: no files."
  and gives no list. For the
  first stage, the header says "No earlier stage: no source run. Only the
  wired inputs." in place of the source and the copies. The header of an
  agent run is `# Run Report — <agent> / <run-id>`, `Started: <time>` and
  `Copilot model: <model>`. The header of a run (of each workflow kind)
  also has one line for each stale upstream
  Output: "Warning: Upstream Output report.md of agent A is stale: <the
  stale sentence>" (§2). A stage run that ends before its stage started (a
  failed copy, a refusal at resume) gets the report line "Stage <stage> did
  not run. <reason>." after its header, and an `[end]` line in `run.log`.
- `assistant/transcript.md` is the Assistant's conversation,
  human-readable; `transcript.jsonl` is the same turns for the app (status,
  messages, changes) and `assistant.log` is the trail of Copilot's events
  in each turn — the Assistant's equivalent of a run's `run-report.md` and
  `run.log`. `assistant/turns/<turn id>.md` is the prompt file of a turn:
  what Copilot was told (§6). The whole `assistant/` folder is store-owned.
- `run.log` has one line for each event of a run:
  `<time> [<kind>] <text>`. A stage attempt writes a `[stage]` line when
  it starts and when it ends, and one line for each Copilot event (§5).
  When a script run ends, `run.log` has the stdout and stderr of the
  script as continuation lines. Each starts with four spaces and
  `stdout | ` or `stderr | `. The log keeps the last 4,000 characters
  of each stream; when it cut the start, the first line says how many
  characters are not shown. The `stdout.txt` and
  `stderr.txt` of a script run do not change. The Console shows
  the continuation lines under the event above them. A stage
  run writes `[copy] 3 files, 12 MB from run <S> (10-extract,
  20-classify)` when its copy ends (with no file to copy: `[copy] no file
  to copy from run <S> (10-extract)`), and one `[warn]` line for each
  warning of its start (§5), one time: a resume does not write them again.
  A run of each workflow kind writes one `[warn]` line for each stale
  upstream Output (§2), at each start and at each resume, from the wiring
  as it is resolved then.
- A user's own settings are **config**, not project state, and are not in a
  project. `<config root>/users/<author id>/` holds `settings.json` (the
  appearance and the pins) and `layouts/<project>.json`
  (the panel layout and the Palette mode of one project, at most 65,536
  bytes). They have no history entry and no undo. A renamed project keeps
  its pin and its layout; a deleted project loses them. A corrupt
  `settings.json` gives the error `invalid_config`; a corrupt layout is
  ignored and the default layout opens.
- A project folder is self-contained and portable: zip it, copy it,
  git it, move it between computers. Wocai writes **no secret** into it:
  Wocai holds no API key, and Copilot signs in by itself (§8). A file that
  Copilot or a script writes can hold a secret all the same (§11).
- **An export** (§4) is a `.zip` with one manifest, `wocai-export.json`
  (`format` "wocai-project", `version` 3, `project`, `exported_at`, the app
  version; no author), and one folder `<project id>/` that holds **only the
  app's parts**: `canvas.json`, `files/`, and for each agent `soul.md`,
  `agent.json`, `workflow/` and `workspace/`. Inside those parts
  it leaves out every name that starts with "." (`.git`, `.env`, `.venv`),
  every `__pycache__` folder, temp names, names the app cannot use (§12),
  and every link or special file. It never holds `history/`, `assistant/`,
  `runs/`, or anything of the config root. One kind of export serves a
  share and a move: a move loses the history, the chat and the runs. Format
  version 3 is the format of this branch (its `agent.json` has a Copilot
  model and a time limit, and no budgets). An export of another version
  does not import (§11), so this branch and the main line refuse the
  exports of each other with a clear message.
- A project id never starts with ".": the app keeps such names in the
  projects root for itself (an import's staging folder, §11).
- The branch does not open or import a project of the main line, and has
  no conversion.
- The **project store** component (§9) is the only code that touches
  disk. This is the seam for the planned future migration to a
  database-backed store (§16): the storage interface is defined by what
  the rest of the app asks of it, not by folder layout.

---

## 4. Canvas and UI

Single-page web app, opened at `localhost:8700`. There is no sign-in (§1):
the app opens on the project picker, or on the Copilot check page when
Copilot CLI is not found or has no stored account (§14).

**Look:** a compact pro-app style. Panels are rounded cards on the window
surface, with small gaps between them; only floating parts (file windows,
menus, dialogs, toasts) have a shadow. The user chooses in Settings →
Appearance:

- **Appearance:** Light, Dark or Automatic (follows the operating system).
- **Accent color:** Blue (default), Purple, Pink, Orange, Green or Graphite.
  The accent marks focus, selection, the running stage, the primary action,
  links and the active label; nothing else. Folder icons, the tool lines of
  the Console and the check boxes of a task list use the secondary text
  color.
- **Text size:** Small, Default, Large or Larger. All text changes
  together, also the canvas nodes and the code editors.

These are the user's settings, kept on the server. Every color is a design
token; no color value is written outside the tokens. Every text meets WCAG
AA (4.5:1) on every surface it sits on, in both themes and with every
accent; focus rings and the selected or running border meet 3:1. Every
control shows a visible keyboard focus. The fonts are the system fonts;
the icons are Lucide, each with a label or a tooltip. Motion answers a user
action, except the pulse of the running stage and the Assistant's working
spark (§6); with the system's reduce motion, neither moves, and with reduce
transparency the floating parts are solid. The tokens, the components and
their states are in `.docs/design-system/`.

**Layout:** a dockable panel shell around a React Flow canvas. The default
layout: the toolbar on top; the **Inspector** on the left; the canvas in
the center; the **Assistant** on the right at full height; under the
Inspector and the canvas, the **Files** panel on the left and one group on
the right with the **Console**, **Runs** and **History** panels. Every
panel can be resized, moved to another dock position, closed
and reopened from the View menu, and "Reset layout" returns to the
default. The layout is kept for each project, in the user's config (§3). A
saved layout that names a panel that this build does not have (the
Environment panel of the main line) opens the default layout. A panel group with one
panel shows its title; a group with more shows its tabs as a segmented
control.

**Toolbar:** "Projects" (back to the project picker) and the project name,
which opens the **project switcher**: the user's pinned projects, each with
a live status line ("Running · stage 20 (2 of 3) · 1 min", "Failed at stage
30", "Finished · Yesterday", "No runs yet", "Assistant is working…"), and
"All projects…" (no keyboard shortcut). A run that is live comes first in the
line, then the Assistant, then the last run that ended. For a stage run,
the stage numbers are its position in the workflow at its start. On the right: the connection state (a dot; a word only
when it is not normal), Open in VS Code, Undo and Redo (their tooltips name
the action), History, View and Settings.

**Project picker:** create a project; **Import project…**; **Pinned**
projects with their status and an unpin button; **All projects** with a
pin button, newest change first. Each project row has Rename, Delete and
**Export project**, and the canvas toolbar has Export project for the open
project. Pins are the user's settings, never in a project. Settings and the
account slot are in the top right; the account slot is empty, because there
is no sign-in (§1). The status of each project
changes live, with a `project.status` event on the user's topic of the
WebSocket.

- **Export project** first shows what will go out: the size, how many
  names are left out (§3) and any refusal (a live run or Assistant turn,
  §5). **Every export can be imported:** an export refuses what an import
  refuses because of content (a `canvas.json` or `agent.json` that is not
  valid, two names equal after NFC and case folding, a path too deep or
  too long, §11) and because of size: a project whose files
  total more than 1 GiB, a file larger than 256 MiB, or an export file
  larger than the body limit of the import route (1,032 MiB, §11).
  It writes `canvas.json` and each `agent.json` again from the parsed data,
  so an unknown field never goes out. Only the count limits warn: a project
  with more than 5,000 files, or more than 10,000 files and folders, exports
  with a warning that another Wocai cannot import it. An
  export refuses more than 50,000 files and folders in the parts that go
  out, and a project whose name has no letter or digit from which a
  project id can be made ("Rename the project with letters or digits, then
  export."). Then the browser downloads `<project id>.zip`.
- **Import project…** opens the file dialog for one `.zip`. Before the
  import writes, the dialog says in one sentence that an imported project
  is code from its sender, and what its scripts can do when it runs: in
  sandbox mode they stay inside the lists of each stage and turn, but what
  Copilot reads goes to the model; in mode off they can read and change
  the other projects and reach the internet (§11; the user's decision of
  2026-11-10). It also says how many scripts it holds. The import makes a **new** project in one step: its id is the slug of the
  manifest's `project`, with `-2`, `-3`… when that project exists; it has
  an empty history (no entry for the import), no Assistant chat and no
  runs. The answer names, for each agent, the Copilot model that its
  `agent.json` names ("<agent> uses gpt-5."), or that it uses the default
  Copilot model. After the import the app opens the new project, as after
  Create.

**Palette:** collapsed by default: a small capsule of icons in the
canvas's top-left corner — "Expand palette", then Input, Agent, Stage and
Script in their type colors, each with its name and hint as a tooltip —
dragged onto the canvas as from the panel. Expanded, it is a panel of rows
with an icon, a name and a one-line hint, left of the canvas and right of
the Inspector. The choice is kept with the layout. The capsule cannot be
hidden: the View menu switches the Palette between collapsed and expanded.
Enter on Stage or Script adds it to the selected agent; with no agent
selected, the item is disabled and its tooltip says why. A click on Input
opens the file picker and imports the files with an Input node at the
canvas center.

**Files panel:** the project's file manager. On the left, a folder tree in
two scopes, with a separator: **Inputs** (`files/` and its sub-folders: the
files the user brought in) and **Workflow** (`agents/` with each agent's
`workflow`, `workspace` and `runs`). Store-owned files
(`canvas.json`, `history/`, `assistant/`) do not show,
and neither do files outside the two scopes (the project root, a folder
that is not listed here): the user sees them in VS Code. A folder shows at
most 5,000 entries, and a note says when it shows fewer than it holds. On
the right, the current folder as large tiles (a thumbnail, the name, the
size) or as a list, with search and a filter that stay inside the scope; the filter goes back
to "All" when the scope changes.
A thumbnail of an image comes from the file itself (only for a file up to
5 MiB; a larger one shows a glyph); a `.py`, `.md`, `.csv`, `.txt` or
`.json` file shows its first 2 KiB; any other file shows a glyph and its
extension. Marks:

- An Input file with no node on the canvas has a small dot, "Not on
  canvas"; the filter of that name lists them. Drag a tile onto the canvas
  to make an Input node.
- A file in an agent's latest run of each kind (agent, stage and script)
  that neither the output template nor any stage declared has a dot, "Not
  declared", and "Promote to output template" in its menu. The files that
  a stage run copied from its source are not listed.
- An agent folder with no agent node has the same dot, "Not on canvas", on
  its tile or list row in the Workflow scope. A run can still start for that
  agent by name.
- A Save a copy (below) lands under `files/` as an ordinary file, marked
  "Not on canvas".

Double-click opens a file in a file window. The menu also has Open in VS
Code, Show on canvas, Rename and Delete; a user's rename and delete are
undoable. Rename works only where an import can go (below), and not for a
stage's `rules.md`; the move is refused when another node already shows
the new path. Delete is off for `agent.json`, `soul.md` and a stage's
`rules.md`, because they keep an agent working; the tooltip says why.
Deleting a file that a node shows (an Input or a Script) asks first, and
removes the node and the file in one history entry. A folder cannot be
renamed or deleted from the panel. Files under `runs/` are records: they
open read-only, and a run is deleted as a whole from the Runs panel.

**Import:** the Files panel's Import menu, and a drop of files onto the
panel or the canvas:

- **From this computer:** a file picker or a drop of files or a folder. The
  files go into the current folder (into `files/` from the canvas, where
  each file also gets an Input node; an import from the Files panel makes no
  node). A dropped folder keeps its structure.
- **From another project:** a sheet of the user's other projects and their
  files, with check marks, and the target folder. Only files under a
  project's `files/`, an agent's `workspace/` and the run folders of an
  agent (not a `run.json`) can be imported. They land flat in the target
  folder.

An import goes only into `files/` and its sub-folders, and into the
`workspace/` or the `workflow/` of an agent and their sub-folders; any other
folder refuses it, and Import is disabled there. A folder dropped straight
into `agents/<agent>/workflow` is refused. The caps are 100 MiB for a file,
and 256 MiB and 1,000 files for one import; a file name has at most 255
characters and 255 bytes in UTF-8 (the file system counts bytes), the same
limit as for every file the app writes, checked before the first write. An import
copies; the source does not change. A name that
exists gets a number (`notes (2).md`; for a dropped folder, only its
top-level name), and a toast names the renamed files. One import is one
history entry, so Undo removes the copies. The server checks every name and
path before it writes the first file.

**Console:** the live log of a run — the `[stage]` lines of each attempt,
Copilot's messages, its tool calls with their arguments, the output of each
tool, script output, and the end of the run — with a run
picker (the running run, else the last one), an "All / Errors" filter,
Follow (stay at the end) and "Open run.log". The picker names a stage run
`<agent> · stage 20-classify · <when> · <status>`, and its `[copy]` and
`[warn]` lines show as events. It reads the run's `run.log`
and offers buttons that open `stdout.txt` and `stderr.txt` in file windows;
it adds no state. It shows the last 256 KiB
of a log first, and follows the `file.changed` events of the run's files
(each event starts a read from the last offset, at most one in 250 ms).
A `[stage] … ended: <ended_by>` line is an error line unless the stage
ended with `finish_stage`, and every end of a run other than "finished" (a
failure, a cancel, an interrupted run) shows as an error line, so the
"Errors" filter keeps it. A run that is deleted while the Console shows it
stays on screen with a note that its log is gone; a new live run replaces
it.

**Runs panel:** the runs of the project, newest first, each with its
state, its Copilot model (or "Copilot default model") and its time, and
the stage timeline of the selected run: for each stage its attempt, how it
ended ("Ended without finish-stage", "Copilot error", "Time limit",
"Ended with fail-stage", "Internal error", "Stopped"), its time with the
time limit as the title, its reason, a "Copilot session" button that opens
the session file of the attempt (§5), and for a time limit the hard-stop
message ("Hard stop — this stage passed its time limit of 20 min. Raise the
time limit in the agent's settings, then resume."). Delete on each run,
Resume on agent runs and stage runs. There is no token count and no cost.
A stage run has a `stage 20-classify` badge and a detail line "Source: run
<S>" (or "No earlier stage"), and its timeline shows its one stage.

**Settings:** a sheet with a sidebar of sections: Appearance, Copilot
(§8), Scripts (the script time limit and the output cap; mode off only,
because in sandbox mode no script run exists) and History (the four
history caps, §7). The sandbox mode is not in Settings (§8). The bottom of the sidebar has a place for an
account; it is empty, because there is no sign-in (§1). Until the user's
settings have loaded, the Appearance controls are disabled and a note says
"Loading your settings…". When the load fails, the note gives the error
("Your settings could not be loaded: <error>.") and Try again. A change
before the load is refused: "Your settings have not loaded yet."

**Inspector and file windows:** the inspector is a summary of the selected
object — its name, path and status, its settings (an agent's Copilot
model, its time limit and its output template; each field saves when it
loses the focus or on Enter, and a link "Change the defaults in Settings"
opens Settings → Copilot), an Open button and an "Open in VS Code" button.

- **A stage** has a "Run this stage" button (a stage run, §5), one line
  from the stage run's plan ("Uses the results of 10-extract from run <S>
  (finished <when>)", "First stage: uses only the wired inputs", or the
  refusal text), and the plan's warnings. <when> is the time when the last
  needed stage finished, in the run that made it: when S is a stage run
  that copied that stage from run U, the line names S and gives U's time.
  It gets the plan again when a run of the agent changes.
- **An Output** has one line: with a file, "Shows the file of run <R>
  (<agent run | stage run of 20-classify>, finished <when>)"; for a
  placeholder, "Not produced yet. This Output shows the file of the newest
  successful agent run, or of a newer successful stage run that made it.
  That run has no file of this name."; and the stale sentence (§2) when it
  applies.

Content opens in **file windows**: floating windows over the whole shell,
movable, resizable, brought to the front on focus, minimizable to a chip
bar. Text files open in a code editor; files under `runs/` open read-only;
raster images show as images. A Markdown file opens **rendered**, with one
small toggle in the title bar for the raw text (Cmd/Ctrl+E); edits happen in
the raw view. A line above the text names who wrote the file (the author of
the newest history entry that touches the path, "A run" for a file under
`runs/`; with no such entry, nobody), its size and when, and says "Read-only"
for a record. The window keeps the last view of each file for the browser
session only, not on the server. HTML inside
Markdown shows as text and never runs; a link to a project file opens it in
a file window. A save carries the version the editor loaded;
if the file changed since (the Assistant, a run or VS Code wrote it), the
save is refused and the window offers to reload, to overwrite, or to show
the difference. In a maximized window, Escape first restores it, then
closes it.

**Save a copy:** each file window (a text, Markdown, image or other file,
also a file under `runs/`) has a Save a copy icon button in its title bar,
after Run and before VS Code, with the label "Save a copy" and the title
"Save a copy of this file in files/, with the date and time in its name".
It copies the file as it is on disk into `files/` as
`<stem>-<YYYY-MM-DD-HHMM><ext>`, with the date and time of the browser's
own clock (local time): the browser sends this stamp, and the server checks
only its form. For example, `report.md` gives `report-2026-10-25-1432.md`;
`archive.tar.gz` gives `archive.tar-2026-10-25-1432.gz`; `Makefile` gives
`Makefile-2026-10-25-1432`. While that name is taken in `files/` (case
folded; a link at the name counts), the next tries are `-2`, `-3`… after the
stamp (`report-2026-10-25-1432-2.md`). The stem is cut so that the name
keeps 255 characters and 255 bytes in UTF-8; the stamp, the number and the
extension stay whole. The button is disabled while the window has unsaved
changes ("Save your changes first. A copy takes the file as it is on
disk.") and while its request runs. A success shows the toast "Saved a copy
as files/report-2026-10-25-1432.md."; a refusal shows the server's message
as an error. The window stays on the source file. The copy is an ordinary
project file: it shows in the Files panel under `files/`, marked "Not on
canvas", and the user can drag it onto the canvas as an Input and wire it
into an agent. A new run, an edit of the source or a delete of the source
run does not change it. One copy is one undoable entry (§7); the sources it
accepts and its limit of 100 MiB are in §11. To give a downstream agent one
fixed version of an Output, the user saves a copy and wires the copy as an
Input.

**Keyboard shortcuts:** the Markdown toggle is Cmd/Ctrl+E. The app catches
it while a Markdown window is the active file window, also when the keyboard
focus is outside that window, so the browser does not get it (checked in
Chrome on Windows on 2026-10-02: without this, Chrome opens its address bar).
"All projects…" has no shortcut: Shift+Ctrl+O is taken by other software on
the user's machine, and its Alt form was not wanted. Esc stops an Assistant turn only when the focus is in the Assistant panel.

**The sandbox mode:** the status of the app shows "Sandbox on" or
"Sandbox off", from `GET /api/runtime` (§8). "Sandbox off" has the warning
color.

**Run on a script** (mode off only; in sandbox mode the button is not
there, §5): a Script node, and a file window of a `.py` file under
`agents/<agent>/`, has a **Run** button. It is disabled while the window has
unsaved changes ("Save the file first"): a run uses the file on disk. A
modal dialog asks for the arguments (one line, split like a shell command
line), says that the script runs on this computer with the Python of
Wocai, and says when the run starts. The run shows in the Runs panel and the
Console. A
script run has a `script` badge, and a stage run a `stage 20-classify`
badge, in every run list. The inspector's run list of an agent shows the
three kinds: Delete on each run, Resume on agent runs and stage runs, never
on a script run.

**Run on a stage:** each stage row of an agent node has a small Run icon,
first among the row's actions, with the label "Run stage 20-classify
alone". It starts a stage run (§5). It is disabled, with the reason in its
title, when a workflow run of the agent is live. A run needs no Copilot
model: with none, the default of Settings or of Copilot applies.
A refusal shows as a toast with the server's message. The row does not ask
for the plan; the stage inspector shows it (above).

**Canvas interactions (all manual, no AI involved):**

- Drag from palette to create; drag to move; click to select/inspect;
  connect ports to wire; delete with confirmation.
- Creating a project scaffolds `canvas.json`, `files/`, `agents/` and
  `history/`.
- Creating an agent scaffolds its folder: a `soul.md` stub, an
  `agent.json` with no model, no time limit and an empty output template, and
  empty `workflow/`, `workspace/` and `runs/` folders. Creating a stage
  scaffolds its numbered folder, its `scripts/` folder and a `rules.md`
  stub whose "Done when" names the files of the output template. Dropping OS files onto the canvas copies them into `files/` and
  creates an Input node. A folder copied into `files/` on disk yields one
  Input per file, placeable from the Files panel or by the Assistant (§6).
- Agent nodes render their stages as an ordered list of rows and their
  outputs docked below; stages can be reordered (renumbering the folders),
  inserted, removed. Outputs are added, removed and reordered by editing the
  output template. An Output row shows the hint "run <R>", with the title
  "The newest successful run that made this file", and a stale Output (§2)
  has a "stale" badge: a word in the warning tone, not a color alone, with
  the stale sentence as its title. The agent header shows the agent's
  Copilot model, or "default model".
- Edit any `.md` or `.py` in a file window; saves go through the same API
  as every other mutation (one write path — see §7).

**Live rendering:** WebSocket events drive the canvas — a running stage
glows, a docked Output resolves to its file when a run finishes (and shows
or loses its stale badge), the files
a stage declares appear on its stage row,
Assistant edits animate in as they happen, watcher-detected disk edits
refresh the affected node.

**Open in VS Code:** the buttons open the item on this computer with a
`vscode://file/` link. The backend gives the absolute path of the projects
root (`GET /api/runtime`). The link keeps the drive (`vscode://file/D:/…`),
uses forward slashes and percent-encodes every other segment; a UNC root
keeps its two leading slashes (`vscode://file//server/share/…`). A file and
a folder use the same form. Until `GET /api/runtime` has loaded, each
button is disabled with the title "Open in VS Code is not ready: the app
has not read where the projects are". The buttons are in the header, the
inspector, the agent node, stage rows, file windows, the Files panel and
run rows.

---

## 5. Execution model

### Run lifecycle

Pressing Run on an agent (human button or Assistant tool):

1. Resolve wiring: collect connected Input files and upstream Output
   files (each Output resolved as §2 says). If a wired Input is not
   on disk, a chain edge is broken, or a required upstream Output has no
   file yet, the run refuses to start and names what must run first
   (Req_Extractor's "stop and name the stage" rule, generalized). A run
   also refuses when the agent has no stage, when its `agent.json` does
   not read, or when a workflow run of the agent (an agent run or a stage
   run) is live. A run needs no Copilot model. A stale upstream Output
   (§2) does not stop the run: the run writes one `[warn]` line to
   `run.log` and one line in the report header that names it.
2. Create `runs/<run-id>/` (timestamp-based id).
3. Execute the workflow **stage by stage, in order**. Each stage runs one
   Copilot process (below) until the stage finishes, fails, or passes its
   time limit.
4. Every stage appends a `## Stage <nn> — <date>` section to
   `runs/<run-id>/run-report.md` — one section per **attempt**, never
   rewritten, so a resumed stage shows what actually happened rather than
   only how it ended. A heading carries `(FAILED)`, `(CANCELLED)` or
   `(INTERRUPTED)` when it did, and ` — attempt <n>` from the second
   attempt on. The body is the agent's report (the `--report` of
   `wocai finish-stage`, or the "Tried:" and "Needed:" of `wocai
   fail-stage`). Each section ends with one line: `outputs: <names>;
   ended: <how>; time: <time> (limit <limit>)`, then `Copilot session:
   <file>` when Copilot wrote one, then `Sandbox: <on or off>; Copilot CLI
   <version>`. `on` comes from what the sandbox stops observed during the
   attempt (below), not from the config. A value the attempt did not get is
   said to be missing ("not measured", "none"), never shown as a zero.
5. Runs do not change the canvas. The agent's template Outputs already
   exist and resolve as §2 says once the run succeeds. Other
   files a stage **declared** through `finish_stage` are stage outputs,
   shown on that stage's row. Files the run produced and nobody declared
   stay in the run folder and show in the Files panel as "Not declared"
   (§4, §12) rather than becoming nodes: a stage that leaves scratch scripts and
   intermediate CSVs would otherwise put a box on the canvas for each one,
   and the canvas is the thing being read. Nothing is hidden — the files are
   on disk, the run report names them, and the Files panel marks them.

Running a chain (A's output → B) is sequential runs with wiring carrying
files forward. Re-running after a failure resumes from the failed stage:
prior stages' outputs are files that already exist. A live run can be
cancelled: it ends `cancelled`, keeps its files, and resumes from its stage
like a failed one. A finished run and a script run cannot be resumed. A
failed, cancelled or interrupted stage run resumes like an agent run
("Stage runs", below).

### A stage through Copilot CLI

Each attempt of a stage is one `copilot -p` process (copilot-local design
§8.2). The run manager does these steps for each attempt:

1. It reads the time limit and the Copilot model at the start of the
   attempt, so an edit in Settings or in `agent.json` applies to the next
   stage of a run in flight. The time limit is the agent's
   `time_limit_minutes`, else the default of Settings (§8). The model is
   the agent's `model`, else the default of Settings; with neither, Wocai
   gives no `--model` flag, and Copilot uses its own default. `run.json`
   records the time limit of the attempt, and `run.log` gets the line
   `[stage] <folder> attempt <n> started; Copilot model <model or "the
   default of Copilot">; time limit <20 min>`.
2. It writes the **prompt file** through the project store, in the run
   folder: `<stage>/prompt.md` (`prompt-<n>.md` from the second attempt
   on). It is the record of what the stage was told. It holds, as
   Markdown, in this order: the title `# Stage <folder> of agent <agent>`
   and one line that names the stage position ("stage 2 of 3") and how to
   end; the soul (`## Who you are`); the stage's rules (`## The rules of
   this stage`; "These rules are the job."); the run folder and the
   workspace (`## Your folders`); in a stage run, one line that says so
   (below); the manifest (`## What you can reach`): the wired inputs, the
   outputs of upstream runs, the results of the earlier stages, what the
   run folder already holds (at most 50 entries, breadth first, saying when
   the list is cut), the files in the agent's workspace and the stage's
   attached scripts; the deliverables (`## What you deliver`): each entry of
   the output template as its path in the run folder, with its description;
   the working agreement (`## How to work`); on a resumed stage, the facts
   of the attempt before (`## The attempt before this one`); and
   `## How to finish`. Every path is absolute, as Copilot's file tools and
   its shell take it. The prompt holds no file content other than the soul
   and the rules: Copilot reads what it needs. Each list says how many
   names it leaves out because the app cannot use them (§12).
3. It starts Copilot with the flags of §5, "The Copilot command line"
   (below), in an attempt folder of its own. The working folder is the
   agent's workspace. **In sandbox mode**, the policy of the attempt holds
   two lists (`<repo>` is the folder of Wocai):

   | List | Paths |
   |---|---|
   | read and write | the workspace; the run folder; the attempt's `calls\` and `tmp\` |
   | read only | `<repo>\.venv`; `<repo>\backend\wocai`; the base Python of the venv; the stage's `workflow/<stage>/scripts` folder, when it exists; each wired input file and each upstream output file (the files, not their folders); each output of an earlier stage of the run and each file that a stage run copied (the user's decision of 2026-11-10); the run's `run.json`, `run-report.md` and `run.log`; the folder of each finished stage of the run; the prompt file of this attempt and the files of the older attempts of this stage |
   | no access | every other path: `canvas.json`, `history`, the agent's `agent.json`, the other agents, the other projects, everything else |

   A read-only path inside a read-write folder stays read-only. The
   attached scripts are read-only to the agent, and the runtime writes the
   run's records. Wocai lists no denied path: Copilot makes an empty
   folder for a denied path that does not exist. Each path of the lists
   is checked before Copilot starts (§5, "The sandbox stops", stop 2).
   **In mode off** (temporary, §8), the allowed folders (`--add-dir`) are
   the workspace, the run folder, the stage's `workflow/<stage>/scripts`
   folder when it exists, and the folder of each wired input and upstream
   output (a folder that is in the workspace, the run folder or the
   scripts folder is not given again). Each folder resolves inside the
   project, or the attempt fails closed. `--add-dir` cannot tell read from
   write per folder (§11). The deny rules (`--deny-tool write(<path>)`)
   name, as absolute paths: `canvas.json`, `history`, the agent's
   `agent.json`, the stage's scripts folder, the run's `run.json`,
   `run-report.md` and `run.log`, and the folder of each wired input and
   upstream output (the agent only reads them).
   Before Copilot starts, the stage checks that the workspace exists: when
   it does not, the attempt fails (`copilot_error`) with "The workspace
   folder of agent <agent> is missing: <path>. Copilot cannot start
   without its working folder. Make the folder again (an empty folder is
   enough), then resume the run."
4. It reads Copilot's events while they arrive (below) and writes one
   `run.log` line for each event.
5. It ends the attempt (below), writes the attempt's report section, and
   `run.json`. `run.log` gets the line `[stage] <folder> attempt <n>
   ended: <ended_by>`, with `: <reason>` when the stage failed.

**The working agreement** of the prompt tells the agent: the workspace
stays between runs, and the run folder is the record of this run; read the
files under "What you can reach"; write only in the workspace and the run
folder, and never `canvas.json`, `agent.json` or `history/`; write each
file with the file tool of Copilot, in UTF-8, never with PowerShell `>` or
`Out-File` (Windows PowerShell 5.1 writes UTF-16 with them); run Python as
`python`, the Python of Wocai, and fix a script that crashes and run it
again; never run pip or install, upgrade or remove a package (Wocai itself
runs in that Python), but end the stage with `wocai fail-stage` and name a
missing package; in sandbox mode, put temporary files in `$env:TEMP` (the
attempt's `tmp\`), know that a script has no internet, no local network,
no `git` and no `node`, so a script that needs one of them fails and that
is a result to report, and ignore the PowerShell line
"InitializeDefaultDrives … failed" at the start of each shell command;
copy an attached script into the workspace to change it; keep the
files of failed attempts; never make up a missing file, but name the
missing file and the stage or agent that makes it, with `wocai
fail-stage`; give a JSON value or a long text to `wocai` through a file
(`--option "@file"`, with double quotes, because PowerShell reads `@` at
the start of a word as its own operator); and end the stage at once when
everything under the rules' "Done when" is true, with no check done
again.

**How to finish** tells the agent to end the stage with one of two
commands, in its shell:

- `wocai finish-stage --outputs "<path>" --outputs "<path>" --report
  "@<run folder>\<stage>\report.md"`: one `--outputs` for each file that
  the stage made (none when it made no file); each file must be in the
  run folder. The agent writes its report to that file first; attempt 2
  and later use `report-<attempt>.md`, as the prompt and the session file
  do, so the draft of an earlier attempt stays. The report becomes the
  stage's section of the run report.
- `wocai fail-stage --tried "<what you tried>" --needed "<what would let
  the stage succeed>"`.

A command that succeeds prints a short confirmation and exits with code 0.
A command that refuses prints why and exits with code 1. The agent corrects
the cause and runs it again. The checks of `finish_stage`: `outputs` is a
list of paths, and a missing value is no file (a stage can declare no
file); `report` is a text that is not empty; each output, absolute or
project-relative, resolves inside this run's folder (as it resolves, not
only as it is spelled; `..` is refused), and is on disk. The first correct
call of either tool records the stage's result; a later call is refused
("The stage already has a result."). The tools write nothing: the run
manager writes the result when the attempt ends.

**A resumed stage** (attempt 2 and later) gets the facts of the attempt
before: its number, how it ended (its `ended_by`, or "none, interrupted"
when the backend stopped during it) and its message. The prompt tells the
agent that every file of the earlier attempts is still on disk, that the
run report tells what each attempt did, to look at what exists before it
does work again, to keep a result that is there and correct, and, when
the "Done when" is already true, to check it one time and run `wocai
finish-stage`.

**The live view.** Each Copilot event becomes one `run.log` line,
`<time> [<kind>] <stage folder> <text>` (§9, "The event format"). The kinds
are `message` (a message of Copilot, also its final message), `tool` (a
tool call: the tool name and its arguments), `output` (the output of a
tool: `<tool>: <text>`), `error` and `raw` (a line that Wocai does not
know, kept as it is). One line keeps at most 4,000 characters of each text,
with "… (N more characters)" after a cut. The Console shows the lines as
they arrive.

**The trail.** `--share` makes Copilot write its whole session as
Markdown. The stage's record of it is `<stage>/copilot-session.md`
(`copilot-session-<n>.md` from the second attempt on) in the run folder.
In mode off, Copilot writes that file directly. In sandbox mode, Copilot
writes `session.md` in the attempt folder (Copilot's host process writes
it, outside the lists), and when the attempt has ended, the project store
copies it to that name. In sandbox mode, the store also copies the policy
files of the session (`policies\*.json`) and Copilot's `denials.json` to
the stage folder, each with the name prefix `sandbox-` (and `-<n>` from
the second attempt on, as for the session file). These copies go through
the store (`store.apply`) and are records of the run. Later attempts can
only read them (step 3, above). When the session file is there at the end of
the attempt, `run.json` records it as the stage's `session_file`, the
report section names it, and the Runs panel links it.

**The end of an attempt.** A sandbox stop comes first: an attempt that a
stop of §5, "The sandbox stops", ended is `copilot_error` with the stop's
reason, also when `wocai finish-stage` recorded a result. Then the
toolset's result: a result that `wocai finish-stage` or `wocai fail-stage`
recorded ends the attempt as that result, also when Copilot then exits
with an error or passes the time limit. With no result:

| `ended_by` | When | Reason |
|---|---|---|
| `finish_stage` | `wocai finish-stage` was accepted | the stage finishes with its outputs and its report |
| `fail_stage` | `wocai fail-stage` was accepted | "Tried: … Needed: …" |
| `no_result` | Copilot ended with exit code 0, and with neither command | "Copilot ended without `wocai finish-stage`. Its last message: «…»" (the final message, else the last message, at most 300 characters), or "… It gave no message." |
| `copilot_error` | Copilot did not start, a sandbox stop ended it, or it exited with a code that is not 0 | why it did not start (for example "Copilot CLI was not found (copilot). Install it, or set its path in Settings."), else the reason of the sandbox stop, else the last line of its standard error, else "Copilot CLI exited with code <n>." |
| `time_limit` | the attempt passed its time limit | "The stage passed its time limit of <20 min>." Wocai stops Copilot's process tree. |
| `internal_error` | a fault in Wocai itself | the exception; the run fails loudly |
| `cancelled` | the user cancelled the run | "Cancelled by the user" |

A stage that is not finished fails the run at that stage, with its reason.
The stage is never "finished" without `wocai finish-stage`.

**The exchange.** Each attempt has its own exchange folder, `calls\` in
the attempt folder (§6a). A `wocai` call in that folder reaches the
stage's two tools, and its author is the run. When the attempt ends, also
at a cancel and at the time limit, the app stops its check of the folder,
so a late call records nothing.

### The Copilot command line

One module starts Copilot for a stage and for a turn (copilot-local design
§8.1). The prompt never goes on the command line: the caller writes it to
a file, and `-p` carries one fixed text: "Read the file <path> and do the
job it describes. Follow it exactly." So the 8,191-character limit and the
quoting of `cmd.exe` do not apply. The flags are in one place
(`copilot_args`), so that a flag that a company blocks can change in one
line. In sandbox mode (§8):

```
-p <the pointer text> --output-format json --no-ask-user --no-color
--allow-all-tools --sandbox --no-auto-update --disallow-temp-dir
--allow-all-paths --disable-builtin-mcps --no-custom-instructions
--available-tools <list> --share <attempt folder>\session.md [--model <model>]
```

In mode off (temporary, §8):

```
-p <the pointer text> --output-format json --no-ask-user --no-color
--allow-all-tools --no-sandbox [--add-dir <folder>]...
[--deny-tool write(<path>)]... --share <session file> [--model <model>]
```

- **The attempt folder.** Before Copilot starts, the project store makes a
  folder for the stage attempt or the turn, with a short random name:
  `<config root>\attempts\<random>\` (§10). It holds `home\settings.json`
  (the policy), `home\config.json` (the two sign-in keys
  `loggedInUsers` and `lastLoggedInUser`, read from the `config.json` of
  the app's `COPILOT_HOME`, else of `~/.copilot`; no other key, so no
  token comes across), `calls\` (the exchange, §6a), `taken\` (the app's
  side of the exchange), `tmp\` (`TEMP` and `TMP` of the attempt) and
  `session.md` (the `--share` file). `home\`, `taken\` and `session.md` are
  on no list, so sandboxed code cannot change its policy or the
  exchange's taken requests. In mode off, the folder holds `calls\`,
  `taken\` and no policy. The folder is removed at the end of the attempt
  or the turn, after the store copied the records (§5, "The trail"); a
  removal that fails, after its retries, gives a log line. When the app
  starts, it removes the old attempt folders and skips a folder that is
  held, so a second app does not break the attempts of a first app.
- **The policy** (sandbox mode). `home\settings.json` sets `autoUpdate`
  false and turns the sandbox on with: no working folder added to the
  lists (`addCurrentWorkingDirectory: false`), no `PATH` folders and no
  tool folders (`allowDevToolAccess: false`), no opt-out of the sandbox
  (`allowBypass: false`), no git and no `gh` sign-in, the MCP servers, the
  language servers and the extensions in the sandbox, no outgoing network
  and no local network, and the two lists of the stage (§5, step 3) or of
  the turn (§6). Copilot adds some paths by itself: its session folder
  (read and write), its event file, its logs and its own program folder
  (read only). `--disallow-temp-dir` with `TEMP` set to the attempt's
  `tmp\` keeps the real `%TEMP%` closed. Each path of the lists must be in
  the project (with the link check of the store), or be one of the fixed
  roots: `<repo>\.venv`, `<repo>\backend\wocai`, the base Python of the
  venv, or the attempt folder. Any other path fails closed (stop 2).
- **The tools** (sandbox mode). `--allow-all-paths` turns off Copilot's
  path check by text, so the policy is the one limit.
  `--available-tools` is an exact list of the tools that Copilot can use,
  so a person can read it. If the check on a work computer
  (`probe-sandbox.ps1`, §10) shows that a file tool of Copilot goes
  outside the lists, the file tools come out of that list, and the shell
  is the only way to read and write.
- **The program.** The command that starts Copilot is, in this order,
  `WOCAI_COPILOT_COMMAND` (a JSON array of strings, §10), the path to
  Copilot CLI of Settings (§8), or `copilot` on `PATH`. It is read at each
  start of Copilot, so a change in Settings applies to the next stage or
  turn. When the program is an npm `.cmd` or `.bat` shim, Wocai reads the
  shim and runs the `.js` file that it names with `node` (the `node.exe`
  next to the shim, else `node` on `PATH`): a shim is never run, because
  `cmd.exe` would change the quotes of the arguments. A shim that Wocai
  cannot read or use gives a message that says to set the path in
  Settings. Both install forms work: the npm shim and the `winget`
  executable.
- **The environment in sandbox mode** is a short list, not the
  environment of the app: the Windows variables, `PATH` (the venv's
  `Scripts` folder first, so `python` and `wocai` are the venv's, then the
  Windows folders), `COPILOT_HOME` (the attempt's `home\`), `TEMP` and
  `TMP` (the attempt's `tmp\`), `WOCAI_CALLS` (the attempt's `calls\`,
  §6a), `WOCAI_PROJECT`, `PYTHONUTF8=1`, `PYTHONDONTWRITEBYTECODE=1`,
  `PIP_NO_INDEX=1`, `VIRTUAL_ENV`,
  `COPILOT_AUTO_UPDATE=false`, and the proxy and certificate variables of
  the app (`HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY`, `NODE_EXTRA_CA_CERTS`,
  `SSL_CERT_FILE`), which a work computer can need. So `GIT_DIR`, the
  `GITHUB_COPILOT_*` and other `COPILOT_*` switches, and the GitHub sign-in
  tokens do not come across. Copilot gets its sign-in from its own store
  (`home\config.json`). A sign-in by an environment token (`GH_TOKEN`,
  `COPILOT_GITHUB_TOKEN`) does not work in sandbox mode.
- **The environment in mode off** is the environment of the app, with
  `WOCAI_CALLS` and `WOCAI_PROJECT`, the venv's `Scripts` folder first on
  `PATH`, `VIRTUAL_ENV`, `PYTHONUTF8=1`, `PYTHONDONTWRITEBYTECODE=1` and
  `PIP_NO_INDEX=1` (pip cannot download a package into the venv that Wocai
  runs in), as a script gets them (§11). The GitHub sign-in tokens of the
  app's environment stay (§11).
- In both modes, standard input is closed, so Copilot cannot wait for a
  person.
- **The version** (sandbox mode). Before each start, the runner runs
  `copilot --version`. The version must be on the list of the versions
  that passed `probe-sandbox.ps1` (a constant in `copilot/sandbox.py`),
  else the attempt does not start (stop 1). Copilot can update itself, and
  a new version can change the sandbox, so `--no-auto-update` and
  `COPILOT_AUTO_UPDATE=false` are given, and this check stops a version
  that changed all the same.
- **The events.** Copilot prints one JSON object on each line of its
  standard output. One module (`events.py`) turns each line into one of
  Wocai's events (§9). A line longer than 16 MiB is dropped, and a `raw`
  event says so. Standard error is kept up to 64 KiB, and in sandbox mode
  the runner reads it while it arrives (stop 3).
- **The process tree.** Copilot starts in a Windows Job Object of its own,
  and every process that it starts is in that job (§11). At the end of the
  run, at the time limit, at a cancel and when the app stops, Wocai ends
  the whole job. No process of Copilot outlives its attempt or its turn.
- **How it ended.** The runner records the exit code (none at the time
  limit), the final message (the text of the last non-empty final event),
  the last message (the text of the last non-empty message event), the
  standard error, whether the time limit stopped it, and whether a sandbox
  stop ended it, with the stop's reason.

The event format, the exit codes of `-p` and the effect of the deny rules
(mode off) are not defined in Copilot's documentation. They are known only
after the probe (`probe-copilot.ps1`, §10, §13) runs on a work machine.
The facts of the sandbox were measured on one computer only (Windows 11
25H2, Copilot CLI 1.0.103 and 1.0.107), not on the work computer (Windows
11 24H2, Copilot CLI 1.0.88). `probe-sandbox.ps1` (§10) checks them there.

### The sandbox stops

In sandbox mode, Copilot never runs without its sandbox on purpose. These
checks **detect and limit**. Only stops 1 and 2 come before Copilot
starts. The other stops can come after a first command ran, so they
cannot prevent that command (§11, "Sandbox"). Each stop ends the attempt
or the turn with `copilot_error` and a reason that names the stop. There
is no other `ended_by` value for a stop.

1. **The version.** The Copilot version is not on the list of the tested
   versions (§5, "The Copilot command line").
2. **The lists.** A path of the lists is not in the project and is not a
   fixed root, or it does not exist when the attempt starts, or a link or
   a junction is on its way. A read-write path must be a folder. An input
   or upstream output, a record of the run and a record of an older
   attempt must be a regular file with one name (no hard link), and an
   input must not be a file that Wocai owns (`canvas.json`, `history`,
   `assistant`, an `agent.json`), also by another spelling of its name. A
   fixed root must not be a drive root, or a folder that holds the user's
   home folder, the project or the attempt folders. The reason starts with "Sandbox stop (the
   lists): ". The working folder of Copilot (the workspace of a stage, the
   project folder of a turn) and, for a stage, the folders above it up to
   the project folder must hold no file or folder that Copilot can read as
   its own settings: `.git`, `.github`, `.copilot`, `.claude`, `.vscode`,
   `.mcp.json` or `AGENTS.md`, in any case (the user's decision of
   2026-11-10). Code in the sandbox can write the workspace, so such a file
   could change how Copilot starts there later.
3. **Standard error, live.** A line that says that the sandbox is not
   available or is ignored stops the attempt at once.
4. **The policy.** At each tool start and each shell complete, the app
   reads the policy files of the session (`policies\*.json`) that are new.
   Each list must be equal to Wocai's lists plus the paths that Copilot
   adds by itself, in their measured form only (design F4): read-write
   `home\session-state\<id>\files`; read-only
   `home\session-state\<id>\events.jsonl`, `home\logs` and the
   `builtin` folder of a checked version
   (`%LOCALAPPDATA%\copilot\pkg\<platform>\<version>\builtin`). Never the
   home itself, its `settings.json` or `config.json`, or a `policies`
   folder. An extra path, a missing path or a denied path stops the
   attempt. A file that is not JSON is read again at the next check (Copilot
   can be writing it), and stop 6 refuses it. A shell complete when no
   policy file exists stops the attempt too. A fault of the check itself
   is a stop ("the watch").
5. **The shell.** The event module matches each tool start to its tool
   complete by `toolCallId`, and it knows the names of the shell tools. A
   shell complete without `sandboxApplied: "true"` stops the attempt. A
   shell start with no complete, and a dropped event line, count as a
   failure at the end when Copilot ended by itself (not at the time limit,
   where a command can be in flight).
6. **The end.** Before the end of the attempt is decided, the app compares
   all policy files again. A sandbox stop comes first in the end of a
   stage and of a turn, so a recorded `finish-stage` cannot hide it.

A stop after Copilot started ends Copilot's process tree at once; it does
not wait for the end of the run.

### Self-recovery: free reign in the workspace

A script crash is **not** a run failure. Copilot runs the script in its
shell, reads the traceback, and reacts freely: read the error, edit the
script, rerun it, take a different approach, inspect intermediate files.
The same applies to any recoverable snag (malformed input page, unexpected
CSV shape). Inside its workspace and run folder the agent has
Claude-Code-level freedom — unrestricted read/write/execute, no approval
gates, until its time limit. In sandbox mode, that freedom stays inside
the lists of the attempt (§5, step 3), with no network. Stage-attached scripts
are read-only to the agent (they are design, not scratch): to fix one
mid-run it works on a copy in its workspace; making the fix permanent in
the stage is the Assistant's or the user's call (§6).

### The run fails loudly only when the stage cannot continue

- the agent runs `wocai fail-stage` (it must state what it tried and what
  it needs);
- Copilot ends without `wocai finish-stage` (`no_result`);
- Copilot does not start, a sandbox stop ends it, or it exits with an
  error (`copilot_error`);
- the attempt passes its time limit (`time_limit`);
- Wocai itself fails (`internal_error`).

A run can also end without failing: the backend stopped while it was in
progress. Such a run is reported as **interrupted** rather than left claiming
to be running, and is resumable like a failed one. That status is derived when
the run is read, never written over the record on disk. When the backend
stops, it cancels every run in progress and waits at most 5 s for them; the
cancel ends each Copilot process tree.
Each such run appends a `run.log` line saying the backend stopped it, and
records what was written into the agent's workspace as the run's own,
as every run does when it ends; its `run.json` and `run-report.md` are not
written. No run starts or resumes while the backend is stopping. A stage that was
running when the backend stopped reads as `interrupted`, derived like the
run. When an interrupted run is resumed, the runtime first appends an
`(INTERRUPTED)` section for the attempt the stop ended ("The backend
stopped during this attempt.", with its time limit and its session file),
and a `run.log` line marking the resume. A stage with no
attempt (the stop came during the copy of a stage run, or between two
stages) gets no section. A run that is never resumed keeps its derived
status and gets no section.

A failed run halts at its stage, marks the node red with the cause, and
keeps every file produced so far — including failed script attempts, so
the agent's debugging trail is inspectable in the workspace, the run
folder, the run report and the Copilot session.

### Every object that can run has a Run action

Every object that can run has a Run action, for the human and for the
Assistant, through the same path, and the result is a real run folder.
In sandbox mode, two objects can run: an agent (an agent run) and a stage
(a stage run, below). A script runs in the sandboxed shell of Copilot, as
part of a stage or of an Assistant turn. In mode off (temporary, §8), a
script can also run alone (a script run). A chain run is future work.

### Script runs

Script runs exist in mode off only. In sandbox mode, Wocai's script
executor does not run: the start of a script run (the route of the UI and
the Assistant's `run-script`) is refused with `sandbox_mode` (409, §12),
`run-script` is not in the Assistant's toolset (§6), and the UI does not
show the Run button of a script or the Scripts section of Settings (§4).
TASK-094 removes mode off and script runs together.

A script run runs one `.py` file under `agents/<agent>/` (a stage script or
a workspace script) with no Copilot. The file must resolve under the folder
of that agent; a link to the script of a different agent is refused.

- Its folder is `agents/<agent>/runs/<run-id>/`, the same shape as an agent
  run. `run.json` has `kind: "script"` and records the script path, the
  arguments, the exit code, how it ended (`exit`, `timeout`, `killed`,
  `cancelled` or `infrastructure`), the duration, the script limits and the
  files the script made in the run folder (at most 200 names; the record
  says when the list is cut).
- `run-report.md` holds the header `# Script run <run-id> — <agent>` and
  one `## Script — <date>` section: the command line, the exit code, how it
  ended, the duration and the files the script made. `stdout.txt` and
  `stderr.txt` hold the full streams, within the output cap.
- cwd is the run folder. The interpreter is the Python of the app's venv
  (`<venv>\Scripts\python.exe`). The limits are the app's script limits
  (§11), read when the run starts.
- The status: exit code 0 → `finished`; a different exit code, a timeout
  or a kill → `failed`; a Python that does not start → `failed`, ended by
  `infrastructure` ("Python did not start" in the UI); a cancel →
  `cancelled`. A script run cannot be resumed: start a new one.
- `killed`: the script exited, and a process that it started still ran
  after it; Wocai killed that process and adds a note to `stderr.txt`. The
  run fails.
- A script run can run while a workflow run (an agent run or a stage run)
  of the same agent runs; the "one live workflow run per agent" rule
  applies to agent runs and stage runs only. Two script runs of one agent
  can run at the same time.
- **A script run never changes an Output.** Outputs follow the rule of §2;
  a script run is never a candidate. The files a script run made show in
  the Files panel as "Not declared" (§12).
- The arguments have caps, and a NUL character in an argument is refused
  (§11). A refusal comes before the run folder is made.
- It is deleted like any run. It is not undoable.

A script that an agent stage runs in Copilot's shell is not a script run:
it is part of the stage. In sandbox mode, the sandbox of the attempt
applies to it (§11, "Sandbox"): it uses the Python of the venv, has no
internet, no local network, no `git` and no `node`, and cannot change the
venv. In mode off, only Copilot's own limits apply to it (§11).

### Stage runs

A **stage run** runs one stage of an agent's workflow, and only that stage,
in a new run folder (`kind: "stage"`, §3). The later stages do not run. It
serves after a change to the rules of one stage, after a run failed at that
stage, and to test a workflow. The human starts it with the Run icon of a
stage row or "Run this stage" in the stage inspector (§4); the Assistant
with `start_run` and its `stage` (§6); both through the same path. It uses
the agent's Copilot model and time limit, and the same Copilot stage (above) as
a stage of a full run. A **workflow run** is a
run of kind `agent` or `stage`; a script run is not a workflow run.

- **The needed stages** of stage N are the stage folders before N in the
  **current** workflow, by number prefix, matched by their full folder
  name. A stage that was renamed or moved has a new folder name, so no run
  holds it.
- **What is copied.** Only the stage results: the paths that each needed
  stage declared through `finish_stage`. Undeclared files are not copied,
  and neither is the workspace: it is shared, and the stage sees it as it
  is now.
- **A run holds stage k** when it is an agent run whose stage k finished,
  or a stage run that copied k (and its copy ended) or whose own stage k
  finished. A live run holds nothing. A run of each end status counts
  (`finished`, `failed`, `cancelled`, `interrupted`), so a run that failed
  at stage N is a good source for N. A script run never holds a stage.
- **The source rule.** The source is **one** run: the workflow run of this
  agent that holds every needed stage and has the latest finish time of the
  last needed stage (for a copied stage, the finish time that the copy
  record carries, §3). A tie goes to the newest run by creation time, then
  run id. The user does not choose the source. One run keeps the inputs
  consistent: each stage's results were made from the stages before it in
  the same run, so the inputs are never a mix that no run saw together.
  After a stage run T of N, a stage run of N+1 takes T as its source. A
  stage run of N+2 takes the newest run that holds 1 to N+1, and warns
  (below); to carry the change of N further, the user runs N+1, then N+2,
  or runs the agent.
- **The first stage** has no needed stage: no source, no copy and no
  warning. It reads the wired inputs, the upstream Outputs and the
  workspace. The Outputs of the later stages do not move, and they become
  stale (§2).
- **No source.** When no run holds the needed stages, the start refuses
  with `upstream_not_produced` (409) and names the stage that must run
  first: the first stage after the longest first part of the needed stages
  that one run holds. Two stages are named "10-extract and 20-classify";
  three or more "10-extract to 30-report".
  - No run holds the first needed stage: "Stage 30-report needs the
    results of 10-extract and 20-classify. No run has finished 10-extract.
    Run the agent, or run stage 10-extract first."
  - Otherwise: "Stage 40-summary needs the results of 10-extract to
    30-report. No run has finished all of them. Run stage 30-report first
    (it uses run <S> for 10-extract and 20-classify), or run the agent."
  - The message adds "A stage that was renamed or moved counts as a new
    stage." when the agent has workflow runs and none of them had a stage
    of that folder name.
- **The source files** are checked at the start and again by the copy.
  Each declared path must be a regular file in the source run folder; a
  link or a special file is refused. A missing file stops the start with
  `upstream_not_produced`: "Run <S> declared <path> for stage 10-extract,
  but the file is gone or is not a regular file. Run stage 10-extract
  again, or delete run <S>." There is no fallback to an older run and no
  repair. The copy limits are in §11 (`copy_too_large`). A path that two
  stages declared is copied one time. A declared path that the app cannot
  use, that is not in the source run folder, or that is a record of the
  source run (`run.json`, `run-report.md`, `run.log`) is not copied, and a
  warning names it: "Run <S> declared <path> for stage <k>. The app cannot
  use this path, so it was not copied." / "… It is not a file in the
  folder of that run, so it was not copied." / "… It is a record of that
  run, so it was not copied."
- **The warnings** do not stop the start. When another run holds a needed
  stage k with a later finish time than the source has for k, one line
  names the newest such run: "Run <U> has newer results of 10-extract
  (finished <time>). This stage run does not use them: no run has the
  stages after them, up to 20-classify. To use them, run stage 20-classify
  first, then this stage." When more than one stage is between them, the
  end is "To use them, run the stages 20-classify to 30-report one at a
  time first, then this stage." When the newer result is of the last
  needed stage: "Run <U> has newer results of <k> (finished <time>). This
  stage run does not use them: run <U> does not have the results of all
  the stages before <k>." When run U holds every needed stage but its last
  needed stage finished earlier: "… This stage run does not use them: the
  <last> of run <U> finished before the <last> of run <S>." When a needed
  stage declared no file in the
  source run: "Stage 10-extract declared no result in run <S>, so nothing
  of it was copied. If this stage needs a file of it, run stage 10-extract
  again and declare the file in finish_stage." Each warning goes to the
  report header (§3), the plan in the stage inspector (§4) and `run.log`;
  `run.log` gets them one time, at the first start (§3).
- **The start** checks, the cheap checks first: the backend is not
  stopping (`backend_stopping`); the agent exists, and the stage is a
  folder of the current workflow (`not_found`: "Agent 'a' has no stage
  '25-x'"); the agent's `agent.json` reads; the wiring, as for Run; no
  workflow run of the agent is live (`run_in_progress`; a live script run
  does not refuse it); then the source rule, the source files and the
  limits. A refused start leaves no run folder. The stage inspector
  gets a read-only **plan** from the same checks (the source, the copied
  stages and files, the size, the warnings or the refusal), with no
  write.
- **The copy** is the first step of the run, after the start answers, so a
  large copy does not hold the request. The project store copies each
  declared file to the same relative path under the new run folder: a
  copy, never a link, of a regular file in the source run folder, with no
  link followed. The copies are records of the run (§7). `run.log` gets
  the `[copy]` line (§3). A failed copy (a full disk, a file that went in
  the meantime) ends the run `failed`; the stage stays `pending`, and the
  reason names the file: "The copy from run <S> failed: <detail>." The
  report gets "Stage <stage> did not run. <reason>." and `run.log` an
  `[end]` line (§3). When the backend stops during the copy, `run.log`
  gets `[stop] backend stopped during the copy; run interrupted`. The copy
  takes each file as it is **now** in the
  source folder: when a later stage of the source run changed an earlier
  stage's declared file, the copy holds the changed content. The report
  lists each copied path.
- **The prompt of a stage run** is the prompt of that stage in a full run,
  with one more line after the folders: "This is a stage run: only this
  stage runs, and the later stages do not run in this run. The results of
  the earlier stages were copied from run <S> into your run folder." For
  the first stage, the second sentence is "This is the first stage, so
  there are no earlier results." The section of the earlier stages'
  results has the title "Made by the earlier stages (copied from run
  <S>)" and lists the copied paths. The stage position is the one of the
  workflow at the start ("stage 2 of 3").
- **Resume** of a failed, cancelled or interrupted stage run uses the same
  folder and the next attempt, with the resume facts (above). It copies
  again only when the copy did not end, from the same recorded source,
  checked again. When the source is gone, Resume refuses with `not_found`
  (404): "Run <S> is gone. Start a new stage run." A record whose copy did
  not end and that names no source run (a `run.json` edited by hand) is
  refused with `name_conflict` (409): "Run <id> is a stage run whose copy
  did not end, but its run.json names no source run. Start a new stage
  run." A record whose copied paths are not in its run folder is refused
  with `name_conflict` (409): "Run <T> records <path> as a copied file, but
  the path is not in the folder of the run, <folder>/. This can occur when
  the agent got a new name after the run. Start a new stage run."
- **Cancel, Delete and the backend stop** work as for every run. A delete
  of a stage run removes its copies with it, and ends the staleness that
  came from it (§2). A source run can be deleted: the stage runs that name
  it keep its id as text. A delete of a run does not touch a Save a copy of
  one of its files (§4).
- **One live workflow run per agent.** An agent run and a stage run of the
  same agent never run at the same time (`run_in_progress`, in the two
  directions). A script run can run beside either.
- **Outputs.** A successful stage run moves only the Outputs whose files
  its own stage declared (§2). A failed stage run moves no Output. A newer
  successful full run moves every Output, as before.
- **The project status** of a live stage run gives its position in the
  workflow at the start ("Running · stage 20 (2 of 3)").

### Busy projects

**Export** of a project is refused (409) while a run of the project is
live (`run_in_progress`) or its Assistant turn runs (`turn_in_progress`);
the message names what to wait for. One export of a project at a time, and
two for the app. A project **rename** or **delete** is refused while a run
of the project is live (`run_in_progress`) and while the project's
Assistant turn runs (`turn_in_progress`): the user stops the turn or waits
for it.

---

## 6. The Assistant

A chat panel docked beside the canvas. Each turn is one `copilot -p`
process (copilot-local design §8.3). The Assistant's Copilot model is the
"Model for the Assistant" of Settings (§8); with none, Copilot uses its own
default. A turn has a time limit, the "Turn time limit" of Settings
(default 15 minutes). The Assistant needs no other setup: when Copilot is
not found or does not start, the turn fails, and its reason says why (the
same text as a stage's `copilot_error`, §5).

**What it can do.** The Assistant is a builder. It changes the structure
of the project and starts runs with the `wocai` command (§6a). It reads and
changes text files (souls, rules, scripts, the files under `files/`) with
Copilot's own file tools. The `wocai` commands of a turn:

| Group | Commands |
|---|---|
| Canvas | `get-canvas` (the whole project as JSON: every node with id, type, path, label and status, every edge, each agent's Copilot model, time limit and latest run, each agent's `stages` (every stage folder that a run executes, in order) with `stages_not_on_canvas` (the ones of them that have no node) and `stages_error` (why no run of the agent can start, or null), the agent folders that have no node, `agents_not_on_canvas`, the files under `files/` that no node shows, `not_on_canvas`, and the run files that nobody declared, `not_declared`; paths only, never file content), `add-node` (input — a file already in the project, see below; agent, stage, script — not Outputs), `update-node` (an agent's or a stage's name, an agent's Copilot model and time limit, its output template, the order of its stages, a node's path), `remove-node`, `delete-stage`, `connect` (`data_in`, `chain`, `attach`), `disconnect`, `move-node` |
| Runs | `start-run` (with an optional `stage`, below), `resume-run`, `wait-for-run`, `get-run-status`, and in mode off `run-script` |

- `add-node --type input --path <path>` puts a file that is already in the
  project on the canvas, as the user's drag of a tile from the Files panel
  does: it is the same command (one history entry of the turn, undone with
  the turn), the node type follows the place of the
  file as for the drag, an optional `position` is used or a free one is
  chosen, and a path that a node already shows is refused with the id of
  that node. It never makes, copies or uploads a file. A file the Assistant
  needs on the canvas and that is not in the project yet, it first writes
  under `files/` with its file tool or asks the user to import. The files
  on the user's own computer outside the project are not its work.
- `update-node` changes one thing for each call. It is the only way to set
  an agent's Copilot model and time limit (`null`: the default of
  Settings) and its output template, so these values are checked. It is
  refused while the agent has a run in progress. A node's path has limits:
  an agent node can point only at an agent folder path (`agents/<name>`), and
  a stage node only at a stage folder path of its parent agent. The folder
  can be missing, because this is the reconcile action (§12). An input or
  script node must fit the rule of a new node of that type, and it cannot
  stand on a folder. When an agent node moves, its stage nodes and the other
  nodes under its old path move with it. A path changes only the canvas, so
  a run in progress does not stop it.
- `remove-node` takes a node off the canvas. With no `delete_backing`, the
  backing file or folder stays. An input or script node never deletes a
  folder that now stands on its path: that call is refused. A run finds its stages from the workflow
  folders, not from the nodes, so the folder of a removed stage node still
  runs. The result (`stage_still_runs`, a note) and the changelog say this.
- `delete-stage --agent <a> --folder <folder>` deletes one stage: its folder
  under `workflow/` and its node, when it has one. It is the same command as
  the delete of a stage row, so it is one history entry of the turn, and it is
  undone with the turn. It works for a folder with no node. The agent must be
  the exact name of an agent folder, and the folder the exact name of a real
  numbered stage folder of that agent; another name, also one that differs
  only in case, is refused and deletes nothing. Run folders and the history stay, and the
  other stages keep their numbers. It is refused while the agent has a run
  in progress. It is also refused, and deletes nothing, when a file in the
  folder is above the history cap for one file, because undo could not restore
  that file. The refusal names the file and its size, and says that the user
  can delete the folder by hand. The delete of a stage row has no such refusal:
  it goes through, and its entry cannot be undone.
- `start-run --agent <a> [--stage <folder>]` starts a run and returns at
  once with its id. With `stage`, it starts a stage run (§5) through the
  same path as the human's button: "The folder of one stage, for example
  20-classify. With it, only that stage runs, in a new run folder, from the
  results of the earlier stages of the newest run that has them. The later
  stages do not run, and the Outputs that they made show as stale." A
  refusal comes back with the same message as for the human. The run
  summary gives the run's `kind` and, for a stage run, the stage, the
  source and the warnings; `get-canvas` gives the stale note of a stale
  Output (§2), and its `latest_run` of each agent is the newest workflow
  run, with its `kind`.
- `wait-for-run` waits until a run ends, or until `timeout_s` (default 300,
  at most 600) passes, and gives the run's status, each stage's status and
  reason, the declared outputs and the report path. On a timeout the run
  continues. `get-run-status` gives the same without a wait.
- `run-script --path <script> [--args <arg>]...` (mode off only; in
  sandbox mode the tool is not in the toolset, §5) starts a script run (§5)
  and waits for it (the script's time limit plus 30 s). It returns the run
  id, the exit code, how the script ended, the **last 4,000 characters** of
  stdout and of stderr, and the paths of `stdout.txt`, `stderr.txt` and the
  files the script made. When the wait ends first, it says that the script
  still runs.

**It acts directly.** Objects appear and wiring changes live as it works.
What a person can do on the canvas, the Assistant can do with its commands:
put files on it, add and remove objects, wire, move and run them. Every
mutation flows through the exact same API the UI's drag-and-drop
uses — one write path, so Assistant edits and manual edits are
indistinguishable to the history system, and undo/redo (§7) is the safety
net rather than an approval gate.

**Its prompt file.** The service writes the prompt of each turn as
`assistant/turns/<turn id>.md` and gives Copilot only the pointer to it
(§5, "The Copilot command line"). It holds, as Markdown, in this order:

1. `## Your instructions`: the identity (a builder that works beside the
   user; every change of a turn is one undoable step), the object model
   (the six objects, the three edges, the output template, how a run
   works and how it fails), the house style (the twelve rules of
   `.docs/conventions.md`: numbered stages with gaps, one `rules.md` per
   stage, run-report discipline, "stop and name what must run first", and
   the others), and the working agreement (below).
2. `## Your time limit`: the time limit of the turn (Settings, §8), and
   what to do with it: end each wait before the limit (a `--timeout-s` of
   `wait-for-run` that ends well before it), start no new wait near it,
   and when a run is still running near the limit, stop waiting and tell
   the user that the run goes on and that a new message can ask for its
   result. The run does not stop when the turn ends.
3. `## The project now`: what `wocai get-canvas` gives now, as JSON.
4. `## The conversation before this message`: the last 10 turns of the
   project, as plain text (each user message with its attachments, and
   the reply; a turn with no reply says how it ended), or "(This is the
   first turn of this project.)".
5. `## The user's message`.
6. `## Attached files`: the paths of the attachments, or "(none)".

**The working agreement** tells the Assistant: the working folder is the
project folder; read and change text files with Copilot's own file tools,
in UTF-8, never with PowerShell `>` or `Out-File`; change the structure and
start runs only with `wocai` (a dash for each underscore; `wocai tools`
lists the commands and `wocai help <command>` shows the options of one);
give a JSON value or a long text through a UTF-8 file in `$env:TEMP`, as
`--option "@<file>"`; never edit `canvas.json`, an `agent.json`,
`history/`, `assistant/` or a run folder with the file tools; never run
pip or install, upgrade or remove a package, and tell the user which
package a script needs; never edit the workspace of an agent while that
agent runs; how to build an agent
(add the agent, write its soul, add and write the stages, set its model,
wire the inputs, declare its outputs, then run and wait); when to use a
stage run; how to test a script, then one full agent run: in sandbox mode,
run it in the shell with `python`, with temporary files in `$env:TEMP`
(the turn's `tmp\`), and know that it has no internet, no local network,
no `git` and no `node`, and ignore the PowerShell line
"InitializeDefaultDrives … failed"; in mode off, with `run-script`;
keep each stage's "Done when" and the output template in sync; leave an
agent's time limit unset unless the user asks; when the user wants a stage
gone, use `delete-stage`, check both the nodes and the agent's `stages`
before it reports success, and say clearly when a removal is on the canvas
only; after a run, read its
`run-report.md` before it reports, and when a run failed, find the cause
at the level where it is, fix it there, then resume and wait again; read an
attachment with the file tool when the job needs it; and answer the user
in the last message, in plain words.

**Its Copilot.** The working folder is the project folder. A turn has an
attempt folder of its own, as a stage attempt has (§5, "The Copilot
command line").

**In sandbox mode**, the project folder is **not** read-write, so the
files in the project root (`.git`, `AGENTS.md`, `.github`, the temporary
name of `canvas.json`) are closed. The policy of the turn holds two lists:

| List | Paths |
|---|---|
| read and write | `files`; `agents`; the turn's `calls\` and `tmp\` |
| read only | `<repo>\.venv`; `<repo>\backend\wocai`; the base Python of the venv; `canvas.json`; the `assistant` folder; each `agents\*\agent.json`; each `agents\*\runs` |
| no access | every other path: `history`, the other projects, everything else |

Each path of the lists must exist when the turn starts: an agent folder
gets `runs` when it is made, and the start of a turn makes `runs` for an
agent that has none. Copilot writes its session to `session.md` in the
turn's attempt folder. When the turn has ended, the project store copies
it to `assistant/turns/<turn id>-session.md`, and the policy files and
`denials.json` to `assistant/turns/<turn id>-sandbox-<name>`, through the
store (`store.apply`). "Undo this turn" does not revert these records.
Some limits stay (§11, "Sandbox"): an agent that the turn makes has no
entries in the lists until the turn ends. A rename of `agents\<a>` opens
the `agent.json` and the `runs` of that agent to the shell, because a
folder that holds a read-only file can be renamed when its parent is
read-write. The watcher records `agent.json`, not `runs`. Both stay inside
the project.

**In mode off** (temporary, §8), the allowed folder (`--add-dir`) is the
project folder. The deny rules (`--deny-tool write(<path>)`, absolute
paths) name `canvas.json`, `history`, `assistant\transcript.jsonl`,
`assistant\transcript.md`, `assistant\assistant.log`,
`agents\*\agent.json` and `agents\*\runs`. `assistant/turns/` stays
writable: Copilot writes its session there (`--share
assistant/turns/<turn id>-session.md`).

In both modes, if Copilot writes a file that it must not write, nothing
breaks: an edit of `canvas.json` or an `agent.json` is on the watcher's
surface, it is recorded as part of the turn, and "Undo this turn" removes
it. The watcher records only its surface: `canvas.json`, `files/`, and
each agent's `soul.md`, `agent.json`, `workflow/` and `workspace/`. An
edit outside it (under `history/`, `assistant/` or a run folder, or a new
file in the project root) is not recorded (§7), and "Undo this turn" does
not remove it. In sandbox mode, the lists close these paths to the shell;
in mode off, the deny rules and the instructions are the only guard
there.

**Its writes and their author.** Every `wocai` command of a turn comes
through the turn's exchange folder (§6a), so its author is the turn,
`Author(kind="assistant", id=<turn id>)`. An edit that Copilot makes with
its own file tools is recorded by the file watcher: while the turn is
live, the watcher gives every disk edit in the project the turn as its
author, except a write in the workspace of an agent whose run is live,
which belongs to that run. The project is reconciled before the turn is
live (an older edit stays the watcher's), before each `wocai` call of the
turn (so the history is in the order in which Copilot worked), and before
the turn ends (so every edit of the turn is in its history entries). The
end of a turn first waits, at most 10 s, for the `wocai` calls of the turn
that are still in flight when Copilot ends, so what such a call records is
in the turn's history and changes.

**Transactions.** All mutations of one Assistant turn share the turn's
author, and the history groups them by that author (§7). The chat shows a
compact changelog of the turn ("added Agent 'extractor' + 3 stages, wired
to input.pdf", and "wrote <path>" or "deleted <path>" for each edit of the
file tools), in history order. "Undo this turn" reverses the whole turn —
and every undoable change made after it, so history stays linear; the chat
says how many.

**The live view.** Each Copilot event becomes one `assistant.log` line,
`<time> [<kind>] <turn id> <text>` (the kinds of §5), and a step of the
live turn: a message is a reply step, a tool call a tool-call step, a
tool's output a tool-result step, an error an error step; a raw line goes
to `assistant.log` only. Each step keeps at most 200 characters; the live
view keeps the newest 50 steps. The full text of each message is in the
live view and in `assistant.log` at once. The reply of the turn is
Copilot's final message, else its last message. A turn that ended with no
message has no reply and the reason "Copilot ended and gave no message."

**How a turn ends.** A sandbox stop (§5) comes first: it fails
the turn with the stop's reason. Else `finished` when Copilot ended with
exit code 0; `failed` when Copilot did not start, exited with an error or
passed the time limit, with the same texts as a stage ("The turn passed
its time limit of 15 min."); `cancelled` when the user pressed Stop ("Cancelled by
<who>"): Wocai ends Copilot's process tree. When the app stops during a
turn, Wocai ends Copilot's process tree, reconciles the project and writes
`[end] <turn id> interrupted: the backend stopped` to `assistant.log`; it
writes no terminal record, so the turn reads as `interrupted`, not as
cancelled. No turn starts while the app stops (`backend_stopping`). When
the turn ends, the app stops its check of the turn's exchange folder.

**The record.** A turn writes two lines to `transcript.jsonl`: a `running`
line when it starts (so a reload or a restart during the turn sees it) and
the terminal line when it ends, with its messages, its reply, its changes
and its changelog. `transcript.md` gets the human copy of each turn. A
turn that the backend stopped reads as `interrupted`; its messages are
only in `assistant.log`.

**One turn at a time.** A project has at most one live turn. A second
message is refused with `turn_in_progress` (409). While a turn is live,
the user's undo, redo, project rename, project delete and export are
refused (§5, §7); the turn's own `wocai` calls are not.

**It knows the house style.** Its instructions teach Wocai's object
model, the file conventions of §3, and the working style inherited from
Req_Extractor: numbered stages with gaps, one `rules.md` per stage,
run-report discipline, "stop and name what must run first".

**It takes attachments.** A message may carry at most 20 attachments:
paths of project files, or files uploaded from the chat, which are
imported into `files/` first and become Inputs. Each one must be a file in
the project, or the message is refused before any record of the turn. The
prompt names them by path, and Copilot reads one with its file tool when
the job needs it. Whether Copilot reads an image that the prompt names is
not known until the probe; the panel says "the Assistant gets the file's
path". The transcript keeps the attachments. The chat shows the newest
turns (at most 50 for each page) and loads older ones on demand.

**Its chat panel.** The user's messages are bubbles in the accent tint; the
Assistant's replies are full-width text, rendered as Markdown with the same
styles as the Markdown viewer (§4); each tool call is a compact row with its
state that opens to show the arguments and the result. The message box at
the bottom holds:

- the attachments as small capsules, each with a remove button;
- the text field (Enter sends, Shift+Enter adds a line); typing `@` lists
  the project files, and the chosen one becomes an attachment; files
  dropped on the box are uploaded as attachments;
- a **+** menu: attach a project file, upload from this computer;
- **Send**, which becomes **Stop** while a turn runs (Esc stops too, when
  the focus is in the Assistant panel). The user can type the next message
  during a turn, but not send it.

**It shows that it works.** From Send to the end of a turn, a small
**working spark** wiggles at the end of the conversation, with one line
that names the current step ("Thinking…", or "Calling `<tool>`…" with the
name of Copilot's tool) and the elapsed time ("· Esc to stop"). The
indicator has three states: Waiting (Copilot thinks), Working (a tool call
runs) and Done. The turn ends with a footer: the time, Copy, and "Undo this
turn". A turn that fails or is stopped says so in the footer ("Failed after
30 s: <reason>", "Stopped after 30 s").

**It can run things.** "Set up an extractor agent on this PDF and run it"
is one conversation: build the graph, start the run, report what came
out. Run progress shows on the canvas either way.

**It is the repair layer.** Agents keep to their own workspace and run
folder; the Assistant works in the whole project. When a run fails, "look
at what failed and fix it" is a first-class flow: the Assistant reads the
run report, the log, the Copilot session and the agent's debugging trail in
its workspace, diagnoses, and fixes at
whatever level the problem actually lives — patch a script, amend the
agent's `soul.md` or a stage's `rules.md`, or correct a bad input or
wiring earlier in the chain — then re-runs from the failed stage and
reports back. (Rule-file amendments it makes are ordinary undoable edits,
visible in the changelog, so the human stays in control of rule
evolution.)

---

## 6a. The `wocai` command and the exchange

The `wocai` command (copilot-local design §7) is how Copilot changes a
Wocai project. It is a console script of the backend package, installed
in `.venv\Scripts\wocai.exe`. The runner puts that folder first on
Copilot's `PATH` (§5). The command reaches the app through files, not
through the network, because a sandboxed process has no socket (§11,
"Sandbox"). This is the same in both modes.

**The environment.** Wocai starts Copilot with `WOCAI_CALLS`, the absolute
path of the `calls\` folder of the stage attempt or the turn (§5, "The
Copilot command line"). Without `WOCAI_CALLS`, the command stops with
"WOCAI_CALLS is not set. Run wocai only in a session that Wocai started."

**The commands.**

- `wocai tools` lists the tools of the attempt or the turn, one line each.
- `wocai help <tool>` shows the description and the options of one tool.
- `wocai <tool> [--option value ...] [--args-file file.json]` runs one tool.

The tools come from the app, so a new tool needs no change of the command.
A tool name uses dashes (`finish-stage`); the underscore form is also
accepted. Each parameter of the tool's JSON schema is one option
(`--node-id` for `node_id`). A list of plain values is a repeated option
(`--outputs a --outputs b`). An object, or a list of objects, is a JSON
value. A value that starts with `@` is the name of a UTF-8 file to read the
value from (a byte order mark is ignored: PowerShell 5.1 writes one). A
JSON value comes from a file too, because PowerShell 5.1 removes the double
quotes inside an argument that it gives to a program. `--args-file` gives
all the arguments as one JSON object; an option on the command line wins. A
value that starts with `-` is written as `--option=value`.

**The tools of an attempt and of a turn.**

- A **stage attempt** gives `finish-stage` and `fail-stage` (§5).
- A **turn** gives the twelve tools of the Assistant (§6): `get-canvas`,
  `add-node`, `update-node`, `remove-node`, `delete-stage`, `connect`,
  `disconnect`, `move-node`, `start-run`, `resume-run`, `wait-for-run` and
  `get-run-status`. In mode off (temporary, §8), a turn also gives
  `run-script`: thirteen tools. Each tool calls the same store command or
  run-manager method as the matching route of the UI.

**The output and the exit codes.** The command prints the tool's answer
(a mutating tool answers with a JSON object, so ids can be read back) and
exits with:

| Code | Meaning |
|---|---|
| 0 | the tool did its work |
| 1 | the tool said no; the message says why and how to correct it |
| 2 | a usage error (an unknown tool, a missing or wrong option) |
| 3 | the app refused the call or gave an error answer (for example a stage or turn that has ended), or the `calls\` folder is gone |

**How it calls the app: the exchange.** The app writes `calls\tools.json`
one time, when the attempt or the turn starts, so `wocai tools` and
`wocai help` read the tools from it. For each call, the command writes
`calls\<128 random bits>.request.json` (`{name, arguments}`) under a
temporary name, then renames it to its final name, and waits for
`<same>.response.json` (`{outcome, content}`, where `outcome` is
`done`, `said_no` or `refused`: exit 0, 1 or 3). It reads the answer and
removes it. A call has no time limit of its own: the stage or the turn
that runs the command has one. The file names are in `cli.py` and in the
project store, with a note to keep them equal, because `cli.py` must not
import the store.

On the app's side, one small task for each attempt and each turn checks
`calls\` each 100 ms. It starts and ends with the attempt or the turn.
It has these rules, all required:

1. **No token.** The task holds the grant of its attempt or turn: the
   project, the author of everything that a call records (the run for a
   stage, the turn for a turn), and the toolset. So the folder names the
   author.
2. **Move first.** The task renames a request into `taken\` and reads it
   only from there. If the rename fails, the task does not run the call.
   So a request runs one time, and a held file cannot run again. A request
   that another program holds for about 5 s is given up, with the error
   answer "Another program held this request, so Wocai did not run it. Run
   the command again."
3. **One task for each request.** The check never waits for a call to end,
   so a `wait-for-run` of 600 s does not stop other calls. The number of
   calls in flight for each attempt or turn has a cap.
4. **Regular files only.** The check uses `lstat`, an exact match of the
   whole name, and refuses a reparse point. It reads a capped number of
   files in one check.
5. **Size and shape.** The task reads at most 32 MiB plus one byte of a
   request, and validates it with a typed model. JSON that does not parse,
   a wrong shape and each exception of the call give an error answer.
   `wocai` never waits with no answer.
6. **Answers.** The task writes an answer in `taken\`, then renames it
   into `calls\`, in a worker thread. A refused write or rename is tried 3
   times, 100 ms apart, with no sleep on the event loop. A folder that is
   gone is accepted.
7. **The end.** When the attempt or the turn ends, the task stops. Calls
   in flight are not cancelled, so the recorded result of a stage stays as
   it is. A request that is found after the end gets the error answer "This
   wocai call belongs to a stage or turn that has ended." If `calls\` is
   gone, `wocai` exits with code 3.

Sandboxed code sees only the `calls\` of its own attempt or turn. A forged
answer can only mislead the `wocai` of the same attempt, and it records
nothing in the app. The app has no HTTP route for the command. A restart
of the app ends every attempt and every turn, so no exchange needs to
survive it.

---

## 7. History — undo/redo

Every mutation of project content is recorded in an append-only
per-project history log (`history/`): what changed, who did it (user /
Assistant / agent-run / disk-edit), a timestamp, and the information
needed to reverse it. For file edits, the entry references the file's
before-content (stored as content blobs under `history/`). The runtime's
own run files (`run.json`, `run.log`, `run-report.md`) and the Assistant's
transcript, its log and its prompt files are records of something that
happened, not entries; project
creation, rename and deletion are outside the log. Undo/redo walks the
log; redo is invalidated by a new mutation after an undo (linear history,
v1 — no branching).

**One write path.** UI actions, the `wocai` commands, and inspector saves all
mutate through the same API, so every change is captured uniformly.
Direct disk edits detected by the file watcher are recorded as history
entries too (before-content from the watcher's last-known state) — undo
works even on edits made in VS Code, and on the edits that Copilot makes
with its own file tools during a turn (§6). The watcher uses the native
file events of Windows; `WOCAI_WATCH_FORCE_POLLING` makes it poll (§10).

**Deliberate boundaries:**

1. **Undoability follows the author, not the location.** Edits made by
   the user or the Assistant are undoable wherever they land — including
   an Assistant fix inside an agent's workspace. Files
   written *by agent runs* are not undoable: they are records of
   something that happened; runs are deleted explicitly instead.
2. **Assistant turns are transactions** (§6) — one undo reverses the
   whole turn.
3. History is app-managed and capped (size/entry limits with pruning of
   oldest entries); it is not a git replacement. Users who want durable
   versioning can git the project folder — file-first makes that natural.
   The four caps are in Settings → History: at most 2,000 entries, at most
   256 MiB of before-content for each project, 8 MiB for one captured file
   (a larger file is written, and its entry is not reversible), and 1 MiB
   for one file that the watcher keeps a copy of (a larger file's disk edit
   is recorded with a hash only, not reversible).
4. **An undo whose target has since been changed** — by a run, by a disk
   edit, by anything after it — is refused, and the refusal names the
   change. The user may choose to skip those parts and undo the rest.
5. **Direct edits under an agent's `runs/` folder are not recorded.** A
   change in an agent's workspace while that agent's run is live belongs
   to the run, not to whoever else may have made it. Any other disk edit
   during a live Assistant turn belongs to the turn (§6). A disk edit
   recorded while a run was live in the project notes that run, so a
   write of a stage outside its workspace can be told from an editor's.
6. The before-content blobs also hold the watcher's last-known copy of
   each file it records, up to a per-file cap — that copy is what an undo
   of a disk edit restores.
7. **An output template edit is a file edit.** Adding or removing an
   Output edits `agent.json` and is undoable like any other edit,
   including when it is made in VS Code; a removal made through the API
   also removes that Output's chain edges in the same entry. Runs never
   change the canvas.
8. **A formatting-only hand edit of `canvas.json`** (whitespace, key
   order, the order of the node or edge lists — no node or edge changed) is skipped on undo with a note, not
   refused as a conflict, as long as the graph on disk is still the one
   that edit left.
9. **A command that fails after it has written** records the writes it
   made as an entry marked as a failed command, so the log never lags
   disk; undoing it is the rollback.
10. **The copies of a stage run** (§5) are records of the run, authored by
    the run: one logged entry that cannot be undone, as for the run folder.
    A delete of the stage run removes them.
11. **Save a copy is a user edit** (§4): one entry, authored by the user,
    that can be undone. Its summary names the source and the copy ("saved a
    copy of agents/a/runs/<id>/report.md as
    files/report-2026-10-25-1432.md"). Undo removes the copy; Redo puts it
    back, with the history's usual rule for a large file (the cap for one
    file), as for an import. The copy belongs to the user: a delete of the
    source run, an edit of the source or a new run does not change it, and
    an Undo of the copy after the source run is gone still removes it. The
    write goes through the store, so the watcher records no second entry.
12. **An undo that waited for the project lock** (behind a copy, for
    example) is checked again when it gets the lock. When an undoable entry
    or another undo came first, it is refused with `history_out_of_date`
    (409, "History moved since this button was drawn — look again"), also
    when the request names no expected entry; the user looks again and
    presses again. This is the same for a redo and an "Undo this turn".
    The checks for an Assistant turn and a live run are also made
    again, under the lock, with the same codes and texts as before it.
13. **Undo during a turn or a run.** An undo, a redo or an "Undo this turn"
    is refused with `turn_in_progress` while the project's Assistant turn
    is live, and with `run_in_progress` when it touches an agent whose
    workflow run is live.

**A known limit:** an edit that the user makes in VS Code during an
Assistant turn is recorded as part of the turn (the watcher cannot tell
which program wrote a file), and "Undo this turn" removes it too.

---

## 8. Copilot settings

Wocai holds no API key and no model registry. Copilot CLI signs in by
itself: the user starts `copilot` one time and types `/login`, or, in mode
off only, sets a token in `COPILOT_GITHUB_TOKEN` (§10). The settings of
Copilot are shared
settings, in `<config root>/app.json` (`defaults`), and the user edits them
in Settings → Copilot:

| Field | What it is | Default and range |
|---|---|---|
| `copilot_path` | "Path to Copilot CLI": the program that starts Copilot | none: `copilot` on `PATH` |
| `agent_model` | "Model for agents": the Copilot model of a stage whose agent names none | none: Copilot's own default; at most 100 characters |
| `assistant_model` | "Model for the Assistant": the Copilot model of a turn | none: Copilot's own default; at most 100 characters |
| `stage_time_limit_minutes` | "Stage time limit": one stage attempt, when the agent names none | 20; 1 to 600 |
| `turn_time_limit_minutes` | "Turn time limit": one Assistant turn | 15; 1 to 120 |

A model is free text, sent to Copilot as `--model <model>` (for example
`claude-sonnet-4.5`, `gpt-5` or `auto`); Wocai does not check it against a
list. A model text that starts with "-" or holds a space (or another
whitespace character) is refused (422, with the field named), in Settings
and in `agent.json`: Copilot would read it as a flag of its own. A blank text field saves no value. An agent can name its own model
and time limit in `agent.json` (§2). The same file holds the script limits
(Settings → Scripts, §11) and the history caps (Settings → History, §7).

**The program.** `WOCAI_COPILOT_COMMAND` comes before `copilot_path`, and
`copilot_path` comes before `copilot` on `PATH` (§5). A change of
`copilot_path` applies at the next start of Copilot, with no restart.

**Check Copilot.** Settings → Copilot has a "Check Copilot" button, and
the first-run check page (§14) runs the same check. `POST
/api/copilot/check` runs `<copilot> --version` and nothing else, so it
never spends a Copilot request. It is a POST because it starts a process:
the Origin guard (§11) refuses it from another site. It runs one check at a time: a call that
comes while a check runs waits for that check and gets its result. The
process is contained in a job, and its tree ends after the answer or after
20 s. The answer has `found` (true when Copilot answered `--version` with
exit code 0), `path` (the program file that the check started), `version`
and `message`: "Copilot CLI <version> is at <path>. This check does not
examine the sign-in.", or what is wrong and what to do (for a missing
Copilot: the install commands `winget install GitHub.Copilot` and `npm
install -g @github/copilot`, or the path in Settings). The panel shows
"Found Copilot CLI <version>", or "Copilot CLI is not ready" and the
message. The check also gives the stored account (below); it does not
examine the sign-in with a request.

**The sign-in to Copilot** (approved by the user on 2026-12-07). Copilot
CLI keeps its own sign-in; Wocai starts Copilot's sign-in command for the
user and shows what it prints. Wocai holds no password, no code after the
flow and no token: Copilot puts the token in the credential store of
Windows.

- **The account.** The answer of `POST /api/copilot/check` has `account`:
  the `login` of `lastLoggedInUser` in the `config.json` of Copilot's home
  (`COPILOT_HOME` of the app, else `~/.copilot`), or null when the file or
  the key is not there. The read spends no request. It says that an
  account is stored. It does not say that the token still works: only a
  stage or an Assistant message proves that. The panel shows "Signed in as
  <login>" or "Not signed in".
- **The start.** "Sign in to Copilot" calls `POST /api/copilot/login`. The
  app starts `<copilot> login --device-code` (the program of "The
  program", above) with the environment of the app and with standard input
  closed, in a job of its own. The device code flow is the one flow: it
  works for an account on GitHub.com and for a managed account. There is
  one sign-in at a time: a POST while one waits gives the state of that
  one and starts nothing.
- **What Copilot prints.** Copilot prints one line, "To authenticate, visit
  <URL> and enter code <code>", and then waits. `wocai/copilot/login.py`
  is the only code that reads the output of `copilot login`. It takes the
  URL and the code from that line. It accepts only a URL of GitHub.com
  (`https://github.com/…`, with no user part and no port, at most 200
  characters) and a code of the form `XXXX-XXXX` (capital letters and
  digits); for any other URL or code the sign-in fails with a fixed
  message, and Wocai shows neither. When Copilot ends, closes its output or
  lets 30 seconds pass before such a line came, the app ends the process
  tree and the sign-in fails with the last line that Copilot printed.
  A message never holds the code: a text of the form of a code in a line
  of Copilot is replaced.
- **The state.** `GET /api/copilot/login` gives `status` (`idle`,
  `waiting`, `signed_in` or `failed`), `url` and `code` (only while
  `waiting`), `message` (what to tell the user, for `signed_in` and
  `failed`) and `account` (as in the check). The state is in the memory of
  the app only. The code is never written to a log or a file. The three
  answers and the answer of the check have `Cache-Control: no-store`. The
  POST answers when Copilot showed the code or the sign-in ended; a Cancel
  during the start answers it with `idle`. A start and a Cancel never run
  at the same time: a start that comes during a Cancel waits for its end,
  and then starts a new sign-in.
- **The end.** When Copilot ends with exit code 0, the state is
  `signed_in` and `account` is read again. When it ends with another code,
  the state is `failed`: "Copilot CLI stopped with exit code <n>. Its last
  line: <line>" (the line at most 300 characters). After 15 minutes with no end, the app ends the process tree,
  and the state is `failed`: "The code was not used in 15 minutes. Start
  the sign-in again." `DELETE /api/copilot/login` (Cancel) ends the process
  tree, and the state is `idle`. The process tree also ends when the app
  stops.
- **The panel** (Settings → Copilot, and the Copilot check page, §14). It
  shows the account line and the button "Sign in to Copilot" ("Sign in
  again" when an account is stored). While the state is `waiting`, it
  shows: the code in large letters with **Copy code**; the link **Open the
  sign-in page** (in a new tab) with the URL as text beside it; the hint
  "On the sign-in page, type your full username. A managed account has a
  short code at its end, for example name_VNE. Then enter the code."; the
  line "Do not show this code to another person."; "Waiting for you to
  finish in the browser…"; and **Cancel**. The panel reads the state every
  2 seconds while it is `waiting`, and an answer that is older than the
  last request of the panel changes nothing. For `signed_in` it shows
  "Signed in as <login>. Make sure that this is your account." and runs
  the check again; when Copilot ended with no error but no account is
  stored, it shows the message as a problem, not as a success. For
  `failed` it shows the message and the button.
- **What it is not.** Wocai never types the username or the code: that
  part stays in the browser of the user. There is no sign-out in Wocai
  (Copilot CLI has no such command) and no field for `--host`: for a
  `*.ghe.com` account, sign in in a terminal with `copilot login --host
  HOSTNAME`. A new sign-in applies to the next stage and the next turn,
  with no restart: each start copies the two sign-in keys again (§5).

**The sandbox mode.** `app.json` has one more key in `defaults`:
`sandbox`, a boolean (true or false only).

- A missing key means **sandbox on**. Any value other than a boolean is an
  `invalid_config` error.
- On: each stage attempt and each turn runs in the sandbox of Copilot CLI
  (`--sandbox`, §5, §6, §11 "Sandbox"). Off: `--no-sandbox`, with the
  allowed folders and the deny rules of mode off, and the script runs
  (§5).
- The key is not in Settings. The app reads it one time when it starts, so
  a change needs a restart. No save adds or removes the key:
  `GET /api/config/app` does not give it, a `PUT /api/config/app` that
  carries it is refused (`sandbox_setting`, 400), and a save of the shared
  settings keeps what the file holds. A save over an `app.json` that is
  not valid is refused (`invalid_config`): the key that the file holds is
  not known.
- `GET /api/runtime` gives `sandbox` (a boolean) and the Copilot version
  that the app observed. The status of the app shows "Sandbox on" or
  "Sandbox off" (§4).
- The key and mode off are temporary. They exist for tests only: mode off
  gives no isolation. TASK-094 deletes the key, mode off and the script
  runs. After that, an `app.json` that still holds the key gives
  `invalid_config`, as for every unknown key.

**`app.json` is read strictly.** A file that does not parse, or that holds
a key or a value that the app does not accept, is an `invalid_config`
error (409) that names the file and the field: "app.json is not valid app
settings (<field>: <problem>). Correct the file or delete it." It is never
read as the defaults, because a save over it would lose what the user set.
The app reads `app.json` when it starts, so such a file stops the start. A
`config/app.json` of the main line holds keys that this branch refuses;
that is why the config root of this branch is a separate folder,
`<repo>/config-copilot/` (§10).

---

## 9. Architecture and tech stack

One app process on Windows, with clear components inside it. It starts
Copilot CLI and the scripts as child processes. Chosen stack: **Python
backend + React canvas frontend.** Rationale: the document and image work
lives where Python is strongest (and the scripts agents write are Python,
same interpreter ecosystem); React Flow solves the hardest UI problem off
the shelf.

| Component | Responsibility | Tech |
|---|---|---|
| **Frontend** | project picker, Copilot check page, canvas editor, inspector, Assistant chat, Files, Console, Runs, History, settings | React + TypeScript, React Flow (canvas), dockview (panel shell), react-rnd (file windows), CodeMirror 6 (editor), react-markdown + remark-gfm (Assistant replies and the Markdown viewer), lucide-react (icons), Zustand (state), Vite (build); design tokens from `.docs/design-system/`; API types generated from the backend's OpenAPI schema |
| **API layer** | REST endpoints for all mutations/queries + WebSocket hub for live events (canvas changes, run progress, Assistant events, watcher updates). The `wocai` command has no route: it uses the exchange folder (§6a). The Assistant stream is per event — each message, tool call and result reaches the panel as it happens, over the same WebSocket as canvas and run events. | FastAPI, uvicorn |
| **Project store** | the file-first layer: project folders, `canvas.json`, path-safety validation, file watcher, history log; the attempt folders (the policy file, the sign-in keys, the file side of the exchange, the copy of the sandbox records, the removal of old folders). *The only component that touches disk.* Serving the built frontend from `frontend/dist` is a read of the app's own files, not of project or config state, and is not covered by this rule. The seam for the future database swap. | Python, watchfiles |
| **Run manager** | run folders, stage sequencing, the prompt of each stage, the end of each attempt, reports, resume, stage runs, script runs (mode off), cancel and stop | Python (async) |
| **Copilot runner** | starts `copilot -p` as a contained process with its flags and its environment, reads its events, ends its process tree; the event format; the sandbox mode, the lists and the sandbox stops (`copilot/sandbox.py`); the exchange task (`copilot/exchange.py`); the Copilot check | Python (async) |
| **Assistant service** | one turn as one Copilot process: the prompt file, the turn's toolset, the live view, the record, the changelog | Python (async) |
| **`wocai` command** | the command that Copilot runs in its shell; one request file in the exchange folder per call | Python standard library only |
| **Script executor** | runs one script with the venv's Python in a Windows Job Object: cwd, time limit, output cap (mode off only) | Python (async, ctypes) |

**The event format.** One module turns Copilot's JSON lines into Wocai's
events, and no other part of Wocai reads a raw Copilot line. Each line is
one JSON object, `{"type": <name>, "data": {...}}`. The map, written from
public examples, is an assumption until the probe:

| Copilot type | Wocai event | Text |
|---|---|---|
| `assistant.message` | `message` | `data.content` |
| `tool.execution_start` | `tool` | `data.toolName`, with `data.arguments` as the detail |
| `tool.execution_complete` | `output` | `data.result.content`, with `data.toolName` as the detail |
| `result` | `final` | `data.content` |
| `error`, `session.error` | `error` | `data.message` |

A line that is not JSON, JSON that is not an object, and an object of an
unknown type each give a `raw` event with the line as its text. An unknown
event is never an error.

For the sandbox stops (§5), the event module also matches each
`tool.execution_start` to its `tool.execution_complete` by
`data.toolCallId`, knows the names of the shell tools, and reads
`toolTelemetry.properties.sandboxApplied` of a shell complete. A file tool
event does not have that field.

**One user, an inert auth seam.** v1 has no sign-in and no session. Every
API route carries an author identity, and it is always the one user,
`local` (§3). The auth seam is built but inert. The app settings
(`<config root>/app.json`) and the user's own settings
(`<config root>/users/local/`, §3) are separate.

**Data flow in one line:** UI (a REST mutation) or `wocai` command (a
request file in the exchange folder) → the same store command → project
store writes files + history entry → WebSocket event → canvas
updates. Runs: run request → run manager → prompt file + Copilot runner
(Copilot works in the workspace, runs `wocai finish-stage`) → project store
(files, `run.log`, `run.json`) → WebSocket progress → canvas.

---

## 10. Deployment

### Using Wocai on Windows

- **Prerequisites:** Windows; Python 3.12 or later (`py -3`, which chooses
  the newest Python 3, for example from
  `winget install --id Python.Python.3.12 --scope user`, or an existing
  `.venv` with Python 3.12 or later); Node.js 20.19+ or 22.12+ (only to
  build the UI: a portable Node in `.libs/node-v<version>-win-x64/`, or a
  Node on `PATH`); GitHub Copilot CLI (`winget install GitHub.Copilot` or `npm install
  -g @github/copilot`), signed in (`copilot` one time, then `/login`; a
  token in `COPILOT_GITHUB_TOKEN` works in mode off only, §8), in a version
  that passed `probe-sandbox.ps1` (§5); Git, when the tester gets the folder
  by clone. No admin rights, no Docker, no API key. Python 3.14.3 and
  Node 24.22.1 were tested at work, and the pinned packages needed no
  change.
- **`setup.ps1`** (in the repo root): it checks the prerequisites before it
  changes a file; makes `.venv` with `py -3 -m venv` when `.venv` is not
  there (it stops when `py -3` gives a version before 3.12; an existing
  `.venv` must have Python 3.12 or later, else the script stops and says
  how to remove it); installs the backend and the document
  packages (`backend/requirements.txt`, `requirements-docs.txt`: at least
  `pypdf`, `python-docx`, `openpyxl` and `pandas`) and then the backend
  itself, editable, which installs the `wocai` command into
  `.venv\Scripts`; runs `npm ci` and `npm run build` in `frontend/`; and
  shows `copilot --version`, or the install commands and the sign-in hint.
  Each step stops the script with its name when it fails. Running it again
  updates everything. It installs from PyPI and npm, with the proxy
  settings of the machine. It never copies or changes `config/` or
  `config-copilot/`.
- **A portable Node.** A folder `.libs/node-v<version>-win-x64/` that has
  `node.exe` and `npm.cmd` comes before a Node on `PATH`. Of more than one,
  `setup.ps1` uses the highest version (compared as numbers), and the
  version check applies to the Node that it uses: an unsupported version
  stops the script. The script adds the folder to the `PATH` of its process
  only while npm runs, and restores `PATH` after a good or a failed step.
  The user and system `PATH` do not change. For npm commands that a person
  types, one line in that window, in the repo root:
  `$env:PATH = "$PWD\.libs\node-v<version>-win-x64;$env:PATH"`.
- **`start.cmd`** (in the repo root) is the normal start: a double-click in
  File Explorer opens a console of its own, which stays open when a VS Code
  window changes project. It runs `start.ps1` through the full path of
  `powershell.exe` with `-NoProfile -ExecutionPolicy Bypass -File`, keeps the
  final output on the screen and gives the exit code of `start.ps1`. Ctrl+C
  stops the app. It has CRLF line endings (`.gitattributes`).
- **`start.ps1`:** it refuses with "Run setup.ps1 first." when the built UI
  or the venv is not there. It prints `Open http://localhost:<port>` and
  runs `.venv\Scripts\python -m wocai` in the foreground. One process
  serves the API and the built UI (`frontend/dist`). Ctrl+C stops it; the
  stop waits at most 3 s for the open connections, also with a browser tab
  open.
- **A managed account on GitHub.com:** `copilot login --device-code`, then
  open the URL and enter the code in the browser only, type the full username
  with its `_SHORTCODE` part, select "Sign in with your identity provider",
  finish the company SSO and MFA, and approve Copilot CLI access if company
  policy allows it. The tested account needed no `--host`. A `*.ghe.com`
  account uses `copilot login --host HOSTNAME`. Copilot CLI keeps its sign-in;
  Wocai needs no token copy and no `gh`. A good `copilot --version` does not
  prove the sign-in or the right to make model requests: only an Assistant
  message proves them, and it uses a request.
- **The server.** `python -m wocai` (or `wocai-server`) starts one uvicorn
  process on `127.0.0.1:<port>` with the Proactor event loop, which can
  start subprocesses. It never uses `--reload` or `--workers`: on Windows
  those choose the selector event loop, which cannot start subprocesses.
  The app refuses to start on another event loop, with a message that
  names the right command.
- **The folders:** the projects root is `<user home>/Wocai/projects/`,
  outside the repo, and the app makes it when it starts. It is not in a
  git work tree on purpose: Copilot CLI reads `AGENTS.md` at the root of
  the git work tree of its working folder, and the `AGENTS.md` of the repo
  is for the developers of Wocai. The other folders are under the repo
  root, git-ignored: `config-copilot/` (the config root: `app.json`,
  `users/`, and `attempts/`, the attempt folders of the live stage
  attempts and turns, §5), `.tmp/exports/` (the export area), `.venv/` and
  `.libs/` (the portable Node, when it is there). The config root is not
  `config/`, the folder of the main line. When the app starts, it removes
  the old folders in `attempts/` and skips a folder that is held. The app
  resolves the projects root one time when it starts (a junction, a `subst`
  drive or a mapped drive gives the real path), so the working folders, the
  prompt paths, the lists of the sandbox and the deny rules of Copilot have
  one spelling.
- **The environment variables:**

  | Variable | Default | What it changes |
  |---|---|---|
  | `WOCAI_PORT` | 8700 | the port on 127.0.0.1 (1 to 65535) |
  | `WOCAI_PROJECTS_ROOT` | `<user home>/Wocai/projects` | the projects root (keep it out of a git work tree) |
  | `WOCAI_CONFIG_ROOT` | `<repo>/config-copilot` | the config root |
  | `WOCAI_EXPORTS_ROOT` | `<repo>/.tmp/exports` | the export area |
  | `WOCAI_STATIC_ROOT` | `<repo>/frontend/dist`, when it exists | the built UI; empty: no UI (Vite serves it) |
  | `WOCAI_VENV_SCRIPTS` | `<repo>/.venv/Scripts` | the Python of the scripts, and the folder first on Copilot's `PATH` |
  | `WOCAI_COPILOT_COMMAND` | none | the command that starts Copilot, as a JSON array of strings (§5); the tests use it for the fake Copilot |
  | `WOCAI_ALLOWED_HOSTS` | none | more host names that the Host guard accepts, as a comma list (§11) |
  | `WOCAI_WATCH_FORCE_POLLING`, `WOCAI_WATCH_POLL_MS` | off, 2000 | the watcher polls, every N ms |

  A value that the app cannot use (a port that is not a number,
  `WOCAI_COPILOT_COMMAND` that is not a JSON array of strings) stops the
  start with the name of the variable. `WOCAI_CALLS` is not a setting of
  the app: the runner gives it to each Copilot process (§6a). The app reads
  `COPILOT_HOME` (else `~/.copilot`) to find Copilot's sign-in (§5).
- **One person, one app.** Each person runs their own Wocai on their own
  computer, and reaches their projects through the app and through VS Code
  ("Open in VS Code", §4). The app has one user and no sign-in (§1, §9).
- **First run:** the app checks Copilot CLI (§14).
- **The probe.** `probe-copilot.ps1` runs one time on a work machine after
  `setup.ps1`. It asks first ("This uses a few Copilot requests. Continue?
  (y/n)"), starts Copilot about 23 times with the flags of Wocai, at most
  5 minutes each, in a temporary folder, and writes one report,
  `copilot-probe-report.md`, in the repo root (git-ignored). The report
  has numbered sections and a checklist that maps each result to the file
  of Wocai to change. Its temporary folder holds raw files with no
  redaction: do not send it. `.docs/copilot-connection.md` tells how to
  use the report.
- **The sandbox probe.** `probe-sandbox.ps1` checks the sandbox on a work
  computer and writes `copilot-sandbox-report.md`. It asks before it uses
  a request. Part A needs no Wocai code (about 3 requests): the flags and
  the policy keys of §5 work with the Copilot version and the Windows
  version of that computer, in the projects root. Its go or no-go items:
  the lists hold for the shell and the file tools together, with
  `--allow-all-paths`; a planted file through a junction, and a read-only
  file by its 8.3 short name; `sandboxApplied` and `toolCallId` are in the
  events; the policy files exist, and the sign-in works from a new
  `COPILOT_HOME`; the proxy of the computer works with the short
  environment; a planted `AGENTS.md`, `.github\copilot-instructions.md`
  and `.github\copilot\settings.json` have no effect; Credential Manager,
  DNS, UNC, a mapped drive and the pipe of the SSH agent are closed. Part
  B: one demo workflow, one Assistant turn with `wait-for-run` (two live
  sandboxes with different lists on one project), a check of the lists
  after a Job kill, and a computer that cannot run the sandbox, if there
  is one. A version that passes goes on the list of tested versions (§5).
  Nothing can leave the work computer: the user types or pastes the
  results. `.docs/copilot-connection.md` gives the steps.

### Development (building Wocai)

- **`dev.ps1`** starts the backend only (no UI on its port), with the
  same server recipe. Vite runs in a second window (`cd frontend; npm run
  dev`, port 5173) and proxies `/api` and `/ws` to the backend
  (`WOCAI_BACKEND` names another backend address). There is no auto-reload:
  restart `dev.ps1` after a backend change.
- The watcher uses the native file events of NTFS. The backend logs `file
  watcher: native events` or `file watcher: polling every 2000 ms` at
  startup.
- The backend's Python dependencies are pinned in `backend/requirements.txt`
  (made by `uv pip compile` for Windows and Python 3.12; its header gives
  the command). It is refreshed on purpose, not on every setup.

### Reaching project files

The projects are plain folders on this computer, in the projects root. The
"Open in VS Code" buttons open them (§4). A backup is a copy of the
projects folder (`<user home>/Wocai/projects`); Export and Import move one
project (§4).

---

## 11. Security and safety rails (this branch)

Safety is simplified, because the branch is a demo with one local user
(design U7, U8). Each stage attempt and each turn runs in the sandbox of
Copilot CLI: the part "Sandbox" at the end of this section tells what it
does and what it does not do. The rails below are what the branch has.

- **The sandbox protects agent work in sandbox mode** (§5, §6, "Sandbox"
  below). Wocai starts Copilot with `--allow-all-tools` and `--sandbox`,
  with a policy of its own for each attempt and each turn. The operating
  system limits Copilot's shell, and every program that it starts, to the
  lists of the policy. Copilot's file tools follow the same lists, but as
  a behavior of Copilot, not as a limit of the operating system.
- **Copilot's own limits only, in mode off (U7).** In mode off
  (temporary, §8), Copilot can run any shell command and read and write
  files as the user who started Wocai. The only limits are Copilot's own:
  the allowed folders (`--add-dir`) and the deny rules
  (`--deny-tool write(<path>)`) of §5 and §6. `--add-dir` cannot tell read
  from write per folder, so a stage gets a deny rule for each folder that
  it only reads (its inputs, the upstream runs) and for the records of its
  run. Whether Copilot keeps to a deny rule, with an absolute Windows
  path, a folder, a `*` pattern or a path with a space and parentheses, is
  known only after the probe. A deny rule applies only to Copilot's file
  tool: a shell command of Copilot can write any file, also `canvas.json`
  and `history/`. Mode off exists for tests only.
- **Prompt injection.** Copilot reads the files that the user wires in or
  attaches. Text in such a file can make Copilot run commands, and a reply
  of the Assistant goes into the prompts of later turns. In sandbox mode,
  such commands stay inside the lists of the attempt, but what Copilot
  reads goes to the model, so injected text can make the model put
  project data in a prompt. In mode off, such commands run as the user
  (read files, use the GitHub sign-in, reach the network). The user
  documents say: use only documents that you trust.
- **The Python of Wocai.** The scripts and Copilot's shell use the venv
  that Wocai itself runs in. The stage and turn prompts say never to run
  pip or to install, upgrade or remove a package. In sandbox mode, the
  venv is read-only to the sandbox and there is no network, so `pip
  install` fails. In mode off, `PIP_NO_INDEX=1` in Copilot's environment
  and in a script's stops a download; nothing stops a command that
  changes the venv. The repair: delete `.venv` and run `setup.ps1` again
  (a second `setup.ps1` alone does not remove a package that was added).
- **Path confinement applies to Wocai's API.** Every path in every API
  call and every `wocai` call is validated to resolve inside the owning
  project. No `..` traversal, no absolute path, no drive letter, no name
  that Windows cannot use. A project path is at most 4096 bytes in UTF-8; a
  longer path is refused with `invalid_name` before it is read ("… is <n>
  bytes in UTF-8; the limit for a path is 4096 bytes"). It does not apply
  to Copilot's own file tools and shell: in sandbox mode, the lists of the
  policy apply to them (§5, §6), and each path of the lists is checked to
  be in the project or a fixed root, fail closed.
- **Exact names.** NTFS finds a folder in any case and by its 8.3 name, but
  the live-run guards and the project locks compare text. So a project id,
  an agent name, a stage folder and a run id in a structural call must be
  the exact name on disk, and so must each existing component of a node's
  path and of a move. Another spelling is refused before the guard, and the
  message names the spelling on disk when only the case differs. The checks
  of a move, a project rename, a project delete and a run delete run again
  under the project lock, because a run or a turn can start during the wait.
  The file commands (write, delete, append, Save a copy) do not have this
  check yet (BUG-054).
- **No link escapes, by name.** The store checks each path by name. It
  refuses a path when the project folder, or a component of the path that
  exists, is a link: a symbolic link, or a reparse point whose tag is a
  name surrogate (a junction, a mount point), with `path_outside_project`.
  Other reparse points (a OneDrive placeholder, a deduplicated file, an
  app execution alias) are ordinary files and folders. A path through a
  link loop is refused with `path_outside_project`. The open by name comes
  after the check, so another program can put a link at the path between
  the two; there is no guard against that race (U8).
- **Atomic writes.** A write goes into a temp file beside the target, and
  then a rename puts it on the name, so a reader never sees half a file.
  Windows refuses the rename for a short time while another program (an
  editor, a virus scanner, the search indexer) holds the file open, so
  the store tries it again: 10 tries, 50 ms apart. The retry waits on the
  event loop of the app (about 0.45 s at worst). A write that still fails
  gives an error.
- **The Host and Origin guards stay** (the user's decision of 2026-10-27;
  the design said that they go). The backend refuses a request whose
  `Host` is not loopback or in `WOCAI_ALLOWED_HOSTS` (a comma list, added
  to loopback), and refuses a state-changing request or a WebSocket
  upgrade whose `Origin` is foreign (`forbidden_origin`, 403). A request
  with no `Origin` passes. The reason: without the guards, a web page in
  the browser can start an Assistant turn or set the path to Copilot CLI
  on `127.0.0.1`, and Copilot runs shell commands.
- **Network:** the app listens on `127.0.0.1` only. There is no
  authentication and no HTTPS. Any program on this computer that is not
  sandboxed can call every route of the app as the user. In sandbox mode,
  Copilot's shell and the scripts that it starts have no outgoing socket,
  also not to `127.0.0.1`, so they cannot reach the app. In mode off, they
  can.
- **The sign-in to Copilot** (§8): `POST /api/copilot/login` starts
  Copilot's own `login --device-code`, not sandboxed, with the environment
  of the app, in the temporary folder. Wocai shows the URL and the code
  that the configured program prints (it does not check that the program
  is Copilot; it accepts only a `https://github.com/` URL). Wocai never
  holds a password or a token: the device secret and the token stay in
  Copilot's process and in the credential store of Windows. What stays
  true, and no more:
  - The code is in the memory of the app while the sign-in waits, in the
    page of the browser, and on the clipboard of Windows after "Copy
    code". It is in no log, no file of Wocai and no message.
  - **A person who sees the code can enter it with that person's own
    GitHub account.** Copilot on this computer is then signed in to that
    account, and the next stages and turns use it. The only control is the
    line "Signed in as <login>": the user must check it. Do not show the
    code in a screen share.
  - The classic attack on a device code (the user approves a code that an
    attacker started, and the attacker gets a token) is not possible
    through a web page: the code that Wocai shows comes from its own child
    process. It is possible only for someone who controls the configured
    program.
  - A page of another site cannot start or cancel a sign-in (the Origin
    guard) and cannot read the code (the app sends no CORS header, and the
    Host guard refuses another host name). A page of another loopback
    origin (another local web server) can start and cancel a sign-in; it
    cannot read the code. A program on this computer can call the routes
    and read the code; a program of the same Windows user can also start
    `copilot login` itself.
- **The exchange** (§6a): one `calls\` folder for each stage attempt and
  each turn, in the attempt folder, with its own grant, checked only while
  its attempt or turn is live. A stage attempt reaches only `finish-stage`
  and `fail-stage`. A sandboxed process sees only the `calls\` of its own
  attempt. The folder only says who made a change; it is not an access
  control for a program outside the sandbox (also Copilot's shell in mode
  off): such a program can write a request in a live `calls\` folder, and
  it can call the routes of the app. A call to a route is not part of
  "Undo this turn".
- **Script rails** (mode off only: a script run, and the `run-script` of
  the Assistant):
  a time limit (`script_timeout_s`, default 120 s) and an output cap
  (`script_output_cap_bytes`, default 65,536 bytes for each stream, with a
  note when it cut a stream), in Settings → Scripts; cwd is the run
  folder; the interpreter is the venv's Python; standard input is closed.
  The limits are read when the run starts; an edit needs no restart. There
  is no memory cap: Windows has no `setrlimit`. The script runs in a
  Windows Job Object of its own, with every process that it starts, also a
  grandchild whose parent has ended: at the time limit, at a cancel and
  after the script ends, Wocai ends the whole job; a process that is left
  after the script ended is killed, and the run fails (`killed`). The
  script's environment is the app's, with the venv first on `PATH`,
  `VIRTUAL_ENV`, `PYTHONUNBUFFERED=1`, `PYTHONUTF8=1`,
  `PYTHONDONTWRITEBYTECODE=1` and `PIP_NO_INDEX=1`, and without
  `COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN`,
  `GH_ENTERPRISE_TOKEN` and `GITHUB_ENTERPRISE_TOKEN`. A script run is
  not sandboxed: it runs as the user, it can read and change
  every file the user can (also the stored GitHub sign-in, for example
  with `gh auth token`), and it can reach the network.
- **Script arguments:** at most 256, each at most 4,096 characters, and
  32,000 characters in total (`arguments_too_large`; the script-run route
  answers 422). The cap is below the Windows command-line limit of 32,767
  characters (the user's decision of 2026-10-27). It counts the characters
  of the arguments only: the command line also holds the paths of Python
  and of the script, the spaces and the quotes. So a run near the cap can
  still pass 32,767; then Windows does not start the process, and the run
  fails as `infrastructure` with the error of Windows. An argument that
  holds a NUL character is refused (`invalid_name`): Windows cannot put
  one on a command line. Large data goes into a file, and the argument
  gives its path.
- **Copilot processes:** each one is in a Windows Job Object of its own,
  with every process that it starts. Wocai ends the job after the run, at
  the time limit, at a cancel and when the app stops (§5).
- **Secrets:** Wocai holds no API key and has no redaction. There is no
  call token. In sandbox mode, Copilot's environment is a short list with
  no GitHub sign-in token (§5), the attempt's `home\config.json` holds
  only the two sign-in keys, and the sandbox cannot read `~/.copilot`. In
  mode off, Copilot's environment holds the user's GitHub sign-in tokens
  (`COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN`,
  `GH_ENTERPRISE_TOKEN`, `GITHUB_ENTERPRISE_TOKEN`, when they are set):
  Copilot can use them. Script runs do not get them (above). A script that
  Copilot starts from its shell in mode off gets them all.
- **Import, move and request rails:** an import writes only into the
  targets of §4, reads another project only through the sources of §4, and
  refuses a link in a source. The caps (§4) are checked while the upload is
  read. A 422 answer carries only `loc`, `msg` and `type` of each error,
  never the input; a position must be a finite number.
- **Copy rails (stage runs and Save a copy):** the project store makes
  every copy (one write path); it follows no link and copies only a
  regular file, never a link or a special file.
  - *A stage run* (§5) copies only the declared paths that are in its source
    run folder, to the same relative paths in its own run folder. The copy
    is a copy, not a link, and never writes over a record of the run. It is
    streamed, so a large file is not read into memory
    at one time. The limits are the project export limits: at most 256 MiB
    a file and 1 GiB in all. Above them, the start refuses with
    `copy_too_large` (413): "The results to copy are <size>, more than
    1 GiB. Run the agent instead." For one file: "<path> is <size>, more
    than 256 MiB, the limit for one copied file. Run the agent instead."
  - *Save a copy* (§4) accepts a source whose first folder is `files` or
    `agents` (the scopes of the Files panel), with each
    file of an agent: `soul.md`, `agent.json`, `workflow/`, `workspace/`,
    and `runs/` with its records (`run.json`, `run-report.md`, `run.log`,
    `stdout.txt`). It refuses with `copy_source` (400): the project root,
    `canvas.json`, `history/`, `assistant/`, a temp name, a name the app
    cannot use (§12) and `..`; every store-owned file is checked again,
    fail closed. A link at any component of the source path is refused
    with `path_outside_project`, and a folder, a special file or a missing
    file with `not_found`. A file
    larger than 100 MiB (the limit of one imported file) is refused with
    `file_too_large` (413): "<path> is <size>. A copy can be at most
    100 MiB. Copy it in VS Code." The copy goes only into `files/`. Its
    last step is a rename that never replaces a file: when a file appears
    at the name, the copy takes the next name. It never writes a
    store-owned file. When `files/` is not a folder, the copy
    refuses with `not_found`, "The folder files/ is missing.", and does not
    repair it. The stamp in the name must have the form `YYYY-MM-DD-HHMM`
    and be a valid date and time; the server checks only its form, because
    the browser sends its local time (§4).
  - Each copy stops its read at its limit plus one byte, so a file that
    grows during the copy is refused, not read without end.
  - Known limits: each copy runs in a separate thread while it holds the
    project lock. The app and the other projects do not wait, but the
    other commands of the project wait for it: up to 100 MiB for Save a
    copy and up to 1 GiB for a stage run. A cancel of a stage run waits
    until its copy ends. A copy of a file that a live script writes at
    that moment can hold a part of it, as the file window does.
- **Request size:** the app refuses a request body that is too large
  before it stores any of it: for the upload route, the import cap of
  256 MiB plus 1 MiB for the form encoding; for the project import route,
  its own limit (the project export and import rails, below); for every
  other route, 32 MiB
  (the editor cannot save a larger file; such a file is edited in VS
  Code). A `Content-Length` over the limit gets 413 at once; a body with no
  length is counted while it arrives and is refused at the limit. Known
  limits:
  - A move checks the target and then renames. A script or Copilot that
    writes at that moment can take the path between the two steps.
  - An import reads and writes on the event loop of the app, so a large
    import stops other requests for its duration.
  - The browser walks a dropped folder fully before it checks the caps.
- **Project export and import rails:**
  - An export reads each file through the store and follows no link; it
    writes each zip entry from the bytes it read, never from a path. It
    never reads the config root, `history/`, `assistant/` or `runs/`, or
    another project.
  - An export has no key scan: Wocai has no key to look for. A file that
    Copilot or a script wrote can hold a secret (below).
  - An export is two steps: a POST (the Origin guard; the busy check; the
    snapshot under the project lock; the facts) gives a single-use token
    of 128 bits, valid for 10 minutes and bound to its author; one GET
    with that token downloads the file, which is then deleted. A
    cross-site GET is refused. The temporary file is in the export area
    (`<repo>/.tmp/exports/` by default), deleted after the
    download, on a disconnect, at the end of the token and at startup; an
    export is refused when the free space is too small.
  - An import reads the zip directory before it opens the zip, and refuses
    more than 10,000 entries, a directory larger than 8 MiB, or a spanned
    archive. It accepts at most 5,000 files, 256 MiB a file and 1 GiB in
    all (the files under `<id>/`, before compression), checked in the
    directory and again while it writes. These are the limits of a project
    import only; the Files panel's import keeps its own caps (§4). Its
    upload route has its own body limit: 1,032 MiB (1 GiB plus 8 MiB) for the zip and
    the form encoding; the body goes to a temporary file, not
    memory.
  - An export refuses a project that an import refuses because of its size
    (§4): files that total more than 1 GiB, a file larger than 256 MiB, or
    an export file larger than the body limit of the import route.
  - An import refuses a name that is absolute, holds `..`, a backslash, a
    drive letter, NUL or a control character; that is not UTF-8 (UTF-8 only
    with the zip's flag, else pure ASCII); that fails the name rule (§4);
    that starts with "."; `__pycache__`; a temp name; a path deeper than 32
    levels or longer than 1,024 bytes; two names equal after NFC and case
    folding; a path that is a file in one entry and a folder in another.
    It accepts only the entries that an export can hold, with exact names,
    and a manifest that is valid, version 3, and names the one root folder.
    An export of another version is refused at the manifest: "This export
    has format version 2. This Wocai reads version 3 only."
    The root folder name is not a path inside the project: the import
    checks only that it is a valid project id from which a project id can
    be made (the temp and `__pycache__` rules do not apply to it).
  - An import refuses a link, a device or any other special entry, an
    encrypted entry, and a method other than stored or deflate; it reads
    each entry to its end (the CRC); it never extracts a nested archive.
    The zip's modes and times are not used. An unknown field in
    `agent.json`, `canvas.json` or the manifest is refused.
  - An import writes through the store into a staging folder with a random
    name in `<projects root>/.wocai-staging/`, which the project list, the
    API and the watcher never see, then moves it to the new id in one step
    under the store lock. A failure removes the folder; startup removes a
    folder that a crash left. One import at a time.
  - **An imported project is code from its sender.** When it runs in
    sandbox mode, its agents' Copilot and the scripts that it starts stay
    inside the lists of each attempt, but what Copilot reads goes to the
    model (§11, "Sandbox"). In mode off, they can read and change every
    project and reach the internet. Import a project only from a person
    you trust.
  - Known limits: the snapshot lock does not stop a script, Copilot or an
    edit in VS Code; an export
    reads and packs the project on the event loop of the app, under the
    project lock, so a large export stops other requests for its duration
    (about 5–10 s for a project of 1 GiB, the largest that an export
    accepts; the user accepted this cost on 2026-10-18); an import has no
    free-space check, so a full disk ends it with an error and removes the
    staging folder; an empty
    folder that another program makes at the new id in the moment of the
    final move is replaced (as for a project rename).
- **Known limits of the branch:**
  - In mode off, a shell command of Copilot (`set`, for example) can print
    a GitHub sign-in token into `run.log`, `assistant.log`, a session file
    or a workspace file. There is no redaction. Do not export or share a
    project whose files hold such output.
  - An edit that the user makes in VS Code during an Assistant turn is
    recorded as part of the turn (§7). The project is reconciled before
    each `wocai` call of a turn: one scan of the project for each call.
  - A store write that Windows keeps refusing with `PermissionError` after
    10 tries 50 ms apart (an antivirus or an indexer that holds the file)
    gives an error. The tries wait on the event loop (about 0.45 s at
    worst).
  - Windows long paths: a path longer than 260 characters needs
    `LongPathsEnabled` in Windows (or shorter names); else the write gives
    an error.
  - A live turn sends at most its last 50 steps to the panel. The messages
    of a turn that the backend stopped are only in `assistant.log`.
  - In mode off, when an agent run and a script run of the same agent are
    live at the same time, a write in the workspace can be given to the
    other of the two runs. Both are records; neither is undoable.
  - When an Assistant turn and a run are live at the same time, the
    watcher gives a write by place, not by program: a write in the
    workspace of an agent with a live run belongs to the run, and any other
    write in the project belongs to the turn.

### Sandbox

The aim: a person can read one record and see what Copilot could reach
during one attempt or one turn. The records are the policy files of the
session, `denials.json` and the session file (§5, "The trail"; §6), and
the line `Sandbox: on` of the run report (§5).

**What the sandbox does.**

- **The operating system enforces the lists for shell commands**, and so
  for every script and program that a shell command starts. A sandboxed
  process can read and write only the read-write list, and read only the
  read-only list. It has no outgoing socket: no internet, no local
  network, no `127.0.0.1`.
- `~/.copilot` (with Copilot's sign-in), the user's documents, `.ssh`,
  `.gitconfig`, the repo of Wocai (except `.venv` and `backend\wocai`,
  which are read-only) and the other projects are on no list.
- On the computer where it was measured, the sandbox blocked Credential
  Manager, DNS, a UNC path, a read and a write of HKCU and the clipboard,
  and it could not make a junction (`mklink /J`) or a directory link.

**What the sandbox does not do** (for IT):

- It is not a virtual machine. The manual of Copilot CLI says that it
  limits the blast radius.
- **Copilot's host process is not sandboxed.** It talks to GitHub for the
  model calls, and what Copilot reads goes to the model. It is the main
  way out for data: injected text in a project file can make the model
  put project data in a prompt. Remote MCP servers are never sandboxed;
  company MCP tools need their own design (TASK-093).
- **Copilot's file tools are not sandboxed by the operating system.** They
  run in the host process and follow the lists as a behavior of Copilot,
  on what the manual calls a "best-effort basis". The measured runs show
  that they keep to the lists, also through a junction.
- **The stops of §5 detect and limit.** Only the version check and the
  check of the lists come before Copilot starts. A first command can run
  before the other stops.
- **Prompt injection still works inside the limits.** A turn can read and
  change its `files` and `agents`, and it can call its twelve tools. A
  stage can read its inputs and change its own workspace and run folder.
- **Names and sizes stay visible.** Sandboxed code can list the file names
  and read the file sizes on the disks (`C:\`, `D:\`), but it cannot read
  the files. It can list the names of the named pipes.
- A sandboxed process can open a window (the policy that Copilot makes
  allows windows, with no documented key), so it can show a fake prompt
  to the user.
- A sandboxed process can listen on `127.0.0.1`. Whether another process
  can connect to it is not tested.
- **No limits on memory, CPU, disk or processes.** Sandboxed code can fill
  the disk.
- **Inside the project:** the limits of a turn (§6): an agent that a turn
  makes is on no list until the turn ends, and a rename of `agents\<a>`
  opens that agent's `agent.json` and `runs` to the shell. In the same way,
  a stage can rename its stage folder, which is in its read-write run
  folder: that opens the prompt and the records of its older attempts. The link checks
  of the store have a known race (U8, above). This race matters more if
  sandboxed code can make a link: `mklink /J` failed in the sandbox, and
  other ways to make a junction are not tested.
- **Copilot does not pin its own version.** Copilot updated itself during
  the measured runs, and the policy changed. The version check (§5, stop
  1) refuses a version that `probe-sandbox.ps1` did not pass. IT should
  install a fixed version.
- **Measured on one computer only.** The facts above come from Windows 11
  25H2 with Copilot CLI 1.0.103 and 1.0.107. The work computer (Windows 11
  24H2, Copilot CLI 1.0.88) is checked with `probe-sandbox.ps1` (§10). Not
  tested: COM, printing, a mapped drive.
- **Mode off gives no isolation at all.** The key `defaults.sandbox`
  exists for tests only (§8), and TASK-094 removes it.

**Why the exchange folder.** A sandbox with the local network open would
let a sandboxed process reach every service on `127.0.0.1`, also every
route of Wocai, which has no sign-in. For example, it could change the
path of Copilot in Settings, so that the next attempt starts a program
with no sandbox. So the sandbox has no socket, and `wocai` uses the
exchange folder (§6a). IT gets one true sentence: "A sandboxed process has
no outgoing socket. Copilot's host process and its model calls do use the
network."

---

## 12. Error handling

- **Runs fail loudly and locally** — but only after the agent's own
  recovery fails (§5): the run halts at its stage, the node turns red
  with the cause (the agent's `wocai fail-stage` message, Copilot that
  ended without `wocai finish-stage`, a Copilot error, the time limit, or
  an internal error), all files produced so far are kept, and re-run
  resumes from the failed stage.
- **Copilot CLI:** Wocai does not retry a Copilot process. Copilot that is
  not found or does not start gives `copilot_error` with a message that
  names what to do (install Copilot CLI, or set its path in Settings);
  Copilot that exits with an error gives `copilot_error` with the last
  line of its standard error. A sandbox stop (§5) gives `copilot_error`
  with the reason of the stop: an untested Copilot version, a path of the
  lists that the check refuses, a sandbox that is not available, a policy
  with an extra path, or a shell command that ran without the sandbox. The
  first-run check page and Settings → Copilot show the same check (§8,
  §14).
- **The canvas never lies:** if `canvas.json` references files that
  vanished (deleted on disk), affected nodes render in a
  "missing backing file" state rather than crashing or silently
  self-repairing; a one-click reconcile offers to drop the node or
  re-point it. A node is also "missing" when an existing component of
  its path differs from the disk in spelling, because the structural
  commands refuse that name. "Add to canvas" on the folder repairs a stage
  node of that kind: the node keeps its id and edges. Docked Outputs follow the output template instead: an
  Output shows a file or a placeholder (§2) and never renders as missing,
  and a chain
  edge whose Output was removed from the template renders as broken until
  the user deletes it; a chain edge with neither end left to draw is
  listed in a canvas banner with a delete action. An agent whose
  `agent.json` is missing or not valid shows no Outputs, and its node says
  what is wrong with the file. The Files panel (§4) marks files under
  `files/` with no node ("Not on canvas"), and files in an agent's latest
  run of each kind (agent, stage and script) that neither the output template nor
  any stage declared ("Not declared"); the first can be dragged onto the
  canvas, the second promoted to the template. A file or folder whose name
  the app cannot use (not UTF-8, or a name that Windows does not allow,
  such as `report 12:30.txt`, `CON.txt`, or a name that ends
  with a dot) is not listed,
  and the app never fails a whole listing because of it: the folder in the
  Files panel, a script run's list of made files and its report, and the
  lists of a stage's prompt say how many names are hidden, and
  that they can be renamed in VS Code. A delete, a rename or a move of a
  folder inside a project that holds such a name is refused before it
  changes anything, and the refusal names the file. (A whole project is
  deleted or renamed in one step, so it is not refused.)
- **Stale Outputs:** a stale Output (§2) is a state, not an error. It
  shows its file with the stale badge and its sentence, and it does not
  stop a run that reads it (§5).
- **Copies:** a stage run whose results to copy are over the limits is
  refused with `copy_too_large` (413); a Save a copy of a source that it
  does not accept is refused with `copy_source` (400), and of a file over
  100 MiB with `file_too_large` (413) (§11). Each refusal names the file or
  the size.
- **Save conflicts:** a save over a file that changed since the editor
  loaded it is refused, never merged silently (§4).
- **Config:** an `app.json` that is not valid stops the start with
  `invalid_config` (409), which names the file and the field (§8). A
  `defaults.sandbox` that is not a boolean is such an error. A save of the
  shared settings over an `app.json` that is not valid is refused with
  `invalid_config`, and a `PUT /api/config/app` that carries
  `defaults.sandbox` is refused with `sandbox_setting` (400) (§8).
- **Sandbox mode:** in sandbox mode, the start of a script run (the route
  and the Assistant's `run-script`) is refused with `sandbox_mode` (409):
  scripts run in the sandboxed shell of Copilot (§5).
- **The `wocai` command:** a request that is found after the end of its
  attempt or turn, a request that does not parse or has a wrong shape, and
  an exception of the tool give an error answer, and the command exits
  with code 3; when `calls\` is gone, the command exits with code 3; a
  tool that says no answers `ok: false` with a message that tells how to
  correct the call, and the command exits with code 1 (§6a).
- **Project import:** a file that is not a Wocai export, a format version
  the app does not know, a refused entry (named, through the same printable
  form as other refused names), or a limit stops the import before it
  writes anything, with one error that names the first problem.
  **Project export:** a refusal names the file that is larger than
  256 MiB, the size limit that the project or the export file passes, or
  what is live (§5).
- **Assistant mistakes** are handled by the undo system, not by
  restricting the Assistant.
- **Recovery escalation ladder:** the agent self-recovers inside its
  workspace (§5); if it fails, the Assistant diagnoses and fixes across
  the whole project (§6) and re-runs from the failed stage; if that
  fails, the human has the full file trail — the run report, `run.log` and
  the Copilot session — and nothing is hidden in app state.
- **WebSocket drops** reconnect and resync canvas state from the server
  (the server is always authoritative).

---

## 13. Testing strategy

No automated test spends a Copilot request. The tests use a **fake
Copilot**, `backend/tests/fake_copilot.py`: a small Python program that the
runner starts in place of `copilot` (through `WOCAI_COPILOT_COMMAND`). It
prints events in the format of the event module (§9), answers `--version`
with `1.2.3`, writes the `--share` file when it stops, and checks that `-p`
names a prompt file that exists. The backend suite sets
`WOCAI_COPILOT_COMMAND` to a program that does not exist before it imports
Wocai (`backend/tests/conftest.py`), so a test that does not give the fake
gets "Copilot CLI was not found" and never starts a real, signed-in
Copilot. The fake has two modes:

- **The script mode** (`FAKE_COPILOT_SCRIPT`, the backend tests): a test
  gives it a list of actions — print an event, write a file, run a shell
  command (for example the real `wocai finish-stage`), sleep, wait for a
  file, start a child that sleeps, write to stderr, exit with a code. A
  file can hold one list for each start, so a run of two stages or a
  resume gets a different list each time.
- **The policy mode** (`FAKE_COPILOT_POLICY=prompt`, the browser tests):
  it reads the prompt file and decides. For a stage prompt, it writes
  `out.md` in the run folder, writes the report, and runs `wocai
  finish-stage`. For a turn whose message is "Add a stage <name> to
  <agent>", it runs `wocai add-node`; for each other message, it answers
  "Hello from the fake Copilot.".

The suites:

- **Backend** (`cd backend; ..\.venv\Scripts\python -m pytest -q`, about
  10 minutes, on Windows): the project store (path safety on Windows,
  junctions, reparse points, the held-file retry, the history log, the
  watcher, `canvas.json` integrity), undo and redo, the run manager and
  the reports, stage runs and Save a copy, export and import, the API and
  its guards, the event module, the runner (flags in both modes, the
  short environment, the shim, the Job Object, the time limit, a cancel),
  the attempt folder and its policy, the lists and their checks, each
  sandbox stop, the exchange and its seven rules, every `wocai` command
  through the exchange folder, the twelve tools of a turn, the script
  executor (mode off: time limit, output cap, cwd, the environment without
  the tokens, a left-over process, the argument caps),
  the Copilot check, the settings, and the PowerShell scripts (they parse,
  they refuse without the venv or the build, and the probe runs end to
  end with the fake). The integration tests drive a real stage and a real
  turn with the fake Copilot: a stage that finishes, fails, ends with no
  result, exits with an error, and passes its time limit (a hang that the
  limit stops); a crashing script that the "agent" then fixes; a turn that
  edits files with its "file tools" and runs `wocai` commands, and "Undo
  this turn" that removes both; the author of each history entry. The
  tests run in sandbox mode; only the tests of script runs set mode off.
  The fake Copilot proves Wocai's half (the lists, the flags, the
  exchange, the stops, the tools). It does not prove the sandbox of
  Copilot: only `probe-sandbox.ps1` does.
- **Frontend** (`cd frontend; npm test`, `npx tsc -b`, `npm run lint`):
  component tests for the canvas store, the panels, Settings and the
  Copilot check page. The contrast test checks every text and surface pair
  that `.docs/design-system/brand.md` names, in both themes and with every
  accent, and the color-literal test keeps every color in the tokens.
  `src/api/generated.test.ts` and `backend/tests/test_openapi_dump.py`
  fail when `src/api/generated.ts` or `backend/openapi.json` is not the
  current schema.
- **Browser** (`cd frontend; npm run e2e`): five Playwright specs, against
  a separate backend on 127.0.0.1:8701 (`backend/tests/e2e_backend.py`)
  with temporary roots under `%TEMP%` and the fake Copilot in its policy
  mode, and Vite on 5174. `run.mjs` starts and stops that backend;
  `npx playwright test` alone finds no backend. The backend refuses the
  real `config/`, `config-copilot/` and `projects/` of the repo. The
  happy path: the first-run check finds the fake Copilot and the picker
  shows; drop an input, create an agent and declare `out.md` in its
  template, wire, run, and the docked Output resolves and opens in a file
  window, with the Console showing the run; a stage run from the stage
  row's Run icon; Save a copy of the Output's file; an Assistant reply
  that survives a reload; and an Assistant turn that adds a stage and
  "Undo this turn" that removes it. The other specs: the appearance; an
  import from another project that is placed, run, followed in the Console
  and read in the report; a pinned project's status; export and import of
  a project (the agent's Copilot model goes with it); the focus rings and
  the layout at the four text sizes.
- **Live check:** manual and explicit only. The user runs
  `probe-copilot.ps1`, `probe-sandbox.ps1` and one demo workflow on a work
  machine (§10).

---

## 14. First-run experience

1. Run `setup.ps1`, then `start.ps1`, then open `localhost:8700`.
2. The app checks Copilot CLI (`POST /api/copilot/check`). When the first
   check finds Copilot and a stored account (§8), the project picker shows
   at once. When it does
   not, the **Copilot check page** shows: step 1, "Install Copilot CLI",
   with the message of the check, the two install commands (`winget
   install GitHub.Copilot`, `npm install -g @github/copilot`) and "Check
   again"; when a check finds Copilot, step 2, "Sign in to Copilot", with
   the sign-in panel of §8; when an account is stored, step 3,
   "Create your first project" ("Create and open", "Open an existing
   project"). "Skip setup" is always there, and the page has a link to
   Settings → Copilot.
3. Create the first project and land on its empty canvas with the
   Assistant greeting; either drag from the palette or tell the Assistant
   what to build.

---

## 15. Build order (phased roadmap)

Each phase is a separate spec→plan→implement cycle with its own
implementation plan. The main line built Phases 1 to 9 and the passes
after Phase 9 (the records are in `.docs/plans/` and `.docs/todo_done.md`):

1. **Skeleton** — project store, `canvas.json`, FastAPI + React Flow canvas
   with manual create/drag/wire/edit and the inspector editor.
2. **Runtime** — runs, reports, resume and the run monitor.
3. **Assistant** — chat panel, its tools, per-event streaming, changelog
   grouping.
4. **History** — undo/redo log, file-watcher integration, Assistant
   transactions, disk-edit capture.
5. **Polish & hardening** — run monitor UX, "Open in VS Code" buttons,
   first-run setup flow, the Host and Origin guards.
6. **UI overhaul** — the agent as a compound node that owns its workflow
   and its output template, a dockable panel shell with floating file
   windows, the Assistant chat fixed and polished.
7. **Stabilization** — the bugs open at the end of Phase 6, and an
   interface pass on file windows and readability.
8. **Containers, environment, token economy** — built on the main line;
   not in this branch.
9. **Interface redesign** — the look of §4 (light, dark and automatic, six
   accents, four text sizes, design tokens, AA contrast), the default
   layout with the collapsed Palette, the Files panel, the Console, the
   Markdown viewer, the Assistant's message box and working spark, pinned
   projects and the project switcher. After it: export and import of a
   project, stage runs, Save a copy.
10. **Users** — deferred on the main line; not in this branch.

**The `copilot-local` branch** (design §16, plan `.docs/plans/copilot-local.md`):

1. **A working version on Windows** — the native start, the store on
   Windows, the deletions, the Copilot runner and the event module, stages
   and Assistant turns through Copilot, the `wocai` command, the interface
   changes, `setup.ps1`, `start.ps1`, `probe-copilot.ps1`, and the backend
   and frontend tests with the fake Copilot, all green on Windows. Built
   on 2026-10-27.
2. **The docs and the e2e path** — this SPEC, the user guide, the
   architecture, the instructions for a Copilot CLI session, and the
   Playwright path on Windows. Built on 2026-10-27.
3. **The connection at work** (the user) — `probe-copilot.ps1` on a work
   machine, the changes to the event module and the flags that its report
   shows (`.docs/copilot-connection.md`), and one demo workflow. Open.

---

## 16. Future (explicitly out of this branch)

- **Database phase:** swap the project store's file backend for a
  database with application-only access, once the app matures. The
  project store interface (§9) is the migration seam. Export and import of
  a project (§3, §4) already exist and stay the portability path.
- **The connection at work:** the event map, the flags and the deny rules
  as the probe shows them; a login check that spends no Copilot request,
  if the probe finds one; what the panel says about an attached image,
  when the probe shows whether Copilot reads one.
- **Users and sign-in, team mode:** the design of the main line (its
  SPEC §16, TASK-075). Not in this branch.
- **More isolation than the sandbox of Copilot CLI:** a sandbox around the
  script executor (MXC, parked), limits on memory, CPU, disk and
  processes, and a sandbox of Copilot's host process. Not in this branch.
- **Company MCP tools (TASK-093):** remote MCP servers are never
  sandboxed, so a company server needs its own design.
- **Chain run (TASK-070):** run an agent, then each agent downstream.
- **Richer canvas objects** (notes, groups/frames), branching history,
  scheduled runs — only if real use demands them.
