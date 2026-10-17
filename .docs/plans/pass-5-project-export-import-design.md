# Pass 5 — Export and import a project: design

Status: approved by the user on 2026-10-17. Next: the security-expert's
review of this design, then its SPEC deltas as a CR for the user's
approval, then a plan, then the build (TASK-083). This pass comes before
Phase 10 (the user's decision).

## Intent

The user wants to **share** a project: give one file to another person, who
imports it into their own Wocai and gets a project that is ready to run.
The same function also **moves** a project to another computer. A move
loses the history and the Assistant chat, the same as a share; the user
accepts this. (Git support for projects can come later; it is not part of
this pass.)

Today a project can leave the app only through `docker cp` (USER-GUIDE,
"Back up and move projects"), and the Files panel's "Import from another
project" copies files only, not agents, the canvas or the history.

## Goals

- **Export project** gives one `.zip` file that holds what another person
  needs to run the project, and nothing private.
- **Import project…** makes a new project from such a file, in one step.
- One kind of export, with no options. It is the same for a share and for a
  move (the user's decision).

## Non-goals

- No history, no Assistant chat, no runs in the export (the user's
  decision).
- No backup of the whole app (the `tar` of the volume in the USER-GUIDE
  stays the backup).
- No merge into an existing project, no update of a project that was
  imported before: an import always makes a new project.
- No Git integration.
- No export of model entries, prices, keys or any part of `config/`.

## Anti-goals (a failure even if it works)

- An export that carries a secret: an API key, a key file, the user's
  app-wide memory, or a key that a script or the Assistant wrote into a
  project file and that the app can recognize.
- An import that writes outside the new project folder, follows a link,
  or leaves a half-made project after it fails.
- An import that the other person cannot run without hand edits other than
  "choose a model".

## What an export holds

| Holds (the user's decision) | Does not hold |
|---|---|
| `canvas.json` | `history/` (the undo log and its blobs) |
| `files/` (the input files) | `assistant/` — the transcript, the loop log **and** `memory.md` (the user confirmed: the project memory stays out) |
| for each agent: `soul.md`, `agent.json`, `workflow/` (stages, `rules.md`, `scripts/`) | each agent's `runs/` |
| for each agent: `workspace/` (the user confirmed: it can hold scripts that an agent wrote and that the project needs) | `environment/logs/` |
| `environment/requirements.in` | the venv (it is not in the project; Sync builds it) |
| `environment/requirements.txt` (my call: the pins make the other person's Sync give the same versions; it holds no secret) | temp files, store-owned names, names the app cannot use (SPEC §12) |

**Only the app's parts go out** (the user's decision, 2026-10-17). The
export takes the parts in the left column and nothing else: a file at the
project root other than `canvas.json`, an extra file in `agents/<a>/` next
to `soul.md`, an extra file in `environment/`, and every other path stay
in the project. Inside the parts that go out, the export also leaves out
every name that starts with a dot (`.git`, `.env`, `.venv`, `.vscode`)
and every `__pycache__` folder. A file that the app does not show does not
go out. The import uses the same list: it refuses any entry that an export
cannot hold.

Changed on the way out:

- **Output pins.** An `agent.json` output entry can pin a run
  (`outputs[].pin`). The runs do not go out, so the export writes every
  `pin` as `null`. After the import, an Output shows "not produced yet"
  until the other person runs the agent (SPEC §2's rule for no successful
  run). The export never changes the source project.
- **Model labels** stay as they are. The other person needs a model with
  the same label, or chooses a model in the agent settings (see Import).

## The file

- A standard `.zip`. The name of the download is `<project id>.zip`.
- At the root: one folder `<project id>/` that holds the project files,
  plus one manifest, `wocai-export.json`, outside that folder:
  `{"format": "wocai-project", "version": 1, "project": "<id>",
  "exported_at": "<UTC ISO>", "app": "<app version>"}`. My call: the
  manifest is how an import knows that the file is a Wocai export, and its
  `version` lets a later format refuse cleanly. (Pre-production: no reader
  for an older version is kept when the format changes.)
- No other file at the root. Paths in the zip use `/`, are relative, and
  are the project's own relative paths.

## Export

- From the project picker (each project's row, next to Rename and Delete)
  and from the canvas toolbar of the open project. The browser downloads
  the file; nothing is written into any project or into `config/`.
- The store reads the files (the store is the only component that reads a
  project).
- Refused (409) while a run of that project is live or its environment
  syncs (my call: a live run writes into `workspace/`, so the copy could
  hold a half-written file). The message names what to wait for. Allowed
  during an Assistant turn? **My call: refused too** (`turn_in_progress`),
  for the same reason: a turn can write files.
- **One snapshot** (my call, after the builder check). The check is made
  once, at the start. Then the export writes the whole zip into a
  temporary file outside every project (a copy of at most a few hundred
  MiB from local disk takes seconds) and streams that file to the browser;
  the temporary file is removed when the download ends or fails. Nothing
  is blocked while a slow browser downloads, and an edit made after the
  snapshot does not change the file. A run, a turn or a sync that starts
  during those seconds is not refused; the snapshot is taken under the
  same project lock that every write takes, so it never holds half of one
  write.
- **A check before the download** (my call): the UI first asks the server
  for the size, the number of hidden names and any file that holds a key,
  and shows the warning or the refusal before the browser starts the
  download.
- A name the app cannot use is left out, and the export says how many
  (SPEC §12 wording). A file that holds a configured API key (the same
  check the Assistant's memory uses) refuses the export and names the file
  (anti-goal 1).
- **Size.** If the zip would be larger than what an import accepts (below),
  the export still works, but the UI shows a warning first: "This project
  is larger than 256 MiB. Another Wocai cannot import it." (My call, said to
  the user: export does not refuse.)

## Import

- From the project picker: **Import project…** opens the browser's file
  dialog for one `.zip`. Also a drop of a `.zip` onto the picker? **My
  call: no** in this pass (one way in).
- The upload goes to its own route (`POST /api/projects/import`). The
  request size guard (CR-015) gives that route the same body limit as the
  file upload: 256 MiB + 1 MiB.
- The new project's id is the slug of the manifest's `project`. If that
  project exists, it gets a number: `report-tool-2` (the same rule as
  `(n)` for files, applied to a slug). A toast names the new project.
- **Checks before anything is written** (fail closed, one error that names
  the first problem):
  - the file is a zip, and `wocai-export.json` is present, valid and
    `version` 1;
  - every entry is under `<project id>/`; no absolute path, no `..`, no
    backslash, no drive letter, no entry type other than a file or a
    folder (no link, no device); every name passes the store's name rule
    (255 characters and 255 bytes, a name the app can use);
  - no entry is store-owned or excluded (`history/`, `assistant/`, `runs/`,
    `environment/logs/`, temp names) — an export never holds them, so their
    presence means the file was not made by Wocai or was changed;
  - limits on the **uncompressed** sizes, read from the zip's directory
    and enforced again while the bytes are written (a zip can lie): at most
    100 MiB a file, 256 MiB in all, and 5,000 files (my call: a project
    with workspaces can hold more than the 1,000 of a file import);
  - `canvas.json` and each `agent.json` parse with the app's own models;
    a pin that is not `null` is refused.
- **One step.** The store writes the project into a hidden staging folder
  in the projects root that the project list, the watcher and the picker
  never show, then renames it to the project id in one step. A failure
  removes the staging folder. A leftover staging folder (a crash) is
  removed at startup.
- **After the import** the project is like a new one: an empty history
  (no entry for the import — a project create has none either), no
  Assistant chat, no runs. Like a project create (ruling R2 of Phase 8C),
  the import starts the first Sync in the background (my call, after the
  builder check), so the project is ready to run when it ends; the
  Environment panel shows the sync, and a failed sync shows there as for a
  new project.
- **Models.** An agent keeps its model label. If the other person has no
  model with that label, the agent shows "Model '<label>' is not
  configured" and the Run button says to choose a model; the import never
  stops because of a model. The import's answer lists the labels that are
  missing, and the toast names them.

## Safety (SPEC §11)

The security-expert reviews the design before the plan and the build after
it. Points it must check: zip slip (paths), links and special entries,
zip bombs (ratio and size, a lying directory), name rules, the staging
folder (no other request can see or use it; two imports at the same time),
the request size guard, and that an export can never read `config/`,
`history/` or `assistant/`.

## Phase 10

Phase 10 gives each user a projects folder. The import must then write into
the current user's folder, and the export may read only the current user's
projects. Build the two routes so that the projects root comes from the one
place that Phase 10 changes (`current_author()` and the store's projects
root), not from a second path.

## SPEC sections to amend (a CR for the user's approval)

- §3 (a project on disk): what an export holds and does not hold.
- §4 (the project picker and the canvas toolbar): Export project, Import
  project….
- §11: the import checks, the limits, the staging folder.
- §12: the error cases (not a Wocai export, a missing model label, a live
  run).
- §16: remove "file import/export becomes the portability path" from the
  database item, or reword it: export and import exist before the database.
- USER-GUIDE: a section "Share or move a project".

## Left to the builder

- The zip library (the standard `zipfile` is enough) and how the export
  streams.
- The exact route names and the response shape, typed in `openapi.json`.
- The name and place of the staging folder, as long as it is in the
  projects root (for one rename on the same file system) and hidden.
- The exact wording of messages, in the style of the existing ones.
- The placement and icons of the two buttons, from the design system.

## Calls I made (for the user to check)

1. `environment/requirements.txt` goes into the export.
2. A manifest `wocai-export.json` marks the file and its format version.
3. Export is refused during a live run, a sync or an Assistant turn.
4. A file that holds a configured API key refuses the export.
5. Export does not refuse a large project; it warns.
6. An import accepts 5,000 files (not 1,000), 100 MiB a file, 256 MiB in
   all.
7. No drop of a `.zip` onto the picker in this pass.
8. An import writes no history entry.
9. One snapshot: the busy check is made once; the zip is written to a
   temporary file under the project lock, then streamed.
10. A check before the download shows the size warning, the hidden names
    and a key refusal first.
11. An import starts the first Sync, like a project create.
