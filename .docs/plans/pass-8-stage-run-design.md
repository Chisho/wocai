# Pass 8 — Stage run (TASK-069), Output pins removed, Save a copy, and BUG-045: design

Status: approved by the user on 2026-10-25 (with Q1: the copy name uses the browser's local time — C26 changed: the browser sends its local `stamp`, and the server checks only its form). Revised 2026-10-25. The user's decisions of 2026-10-25 are D1–D9. D7 (pins are removed), D8 (Save a copy) and D9 (the answer to the earlier Q2) are new in this revision. The coordinator already gave the calls C1–C5 to the user. The architect made all the other calls (C6 and higher). The calls are numbered again in this revision. "Calls made" gives the old numbers. Next steps: the user reviews the design and the SPEC deltas as CR-019. Then a plan, then the build (TASK-069, BUG-045).

Governing SPEC sections: §2 "Outputs" and "Stage outputs"; §3 `agent.json`, `run.json`, `run-report.md`, `run.log` and the export; §4 the agent node, the inspector, the file windows, the Files panel, the Runs panel and the Console; §5 "Run lifecycle", "The agent loop (per stage)", "Every object that can run has a Run action" and "Script runs"; §6 the run tools; §7 (a run's files are records; an output template edit is a file edit); §11 the scope gate, the rails and the project import rails; §12 (the canvas never lies); §16 "Stage run and chain run".

## Intent

Today the only way to run a stage again is a full run, or a Resume of a run that failed at that stage. A full run spends tokens on every earlier stage. A Resume continues into the later stages.

A **Stage run** runs one stage of an agent's workflow, and only that stage. It has three uses: after the user changes that stage's `rules.md`; after a run failed at that stage; when the user tests a workflow. The earlier stages' results come from an earlier run. The user does not choose that run.

**Output pins go.** An Output always shows the file of one run, and the app chooses that run with one rule (§5). The user cannot choose the run.

**Save a copy** replaces what a pin gave. A pin kept one version of a file in view. Now the user opens the file (an Output, a run file, any document) and presses **Save a copy**. The app copies the file into `files/` with the date and time in its name. The copy is an ordinary project file. The user can open it, drag it onto the canvas as an Input, and wire it into an agent. A new run does not change it.

## The user's decisions (2026-10-25)

- **D1** A button runs one stage alone. The stages after it do not run.
- **D2** The earlier stages' outputs come from "the last run in which those stages finished". The user does not choose the source run.
- **D3** If no run has the outputs that the stage needs, the stage does not run. The message names the stage that must run first.
- **D4** When a Stage run succeeds, the Outputs that this stage makes show its new files. The Outputs of the other stages do not change.
- **D5** (the coordinator's calls, accepted) The button and the inspector entry. A new run folder with copies, and a report that names the source. The agent's model, budgets and rails. A run kind `stage`. Refused while a run of the agent is live. An Output resolves to the newest successful run whose stage made the file. Copies do not count. ("A pin wins" was part of D5. D7 removes it.)
- **D6** "We can mark downstream output as stale." After a successful Stage run of stage N, the Outputs that later stages made from the old results of N show as stale. They stay stale until a run makes them again.
- **D7** "I don't like this pinned stuff, we remove it." Output pinning goes away completely. An unpinned Output is the only kind. Every Output follows the newest successful run whose stage made the file.
- **D8** "Instead we can add a save button to any document … we can do files and timestamps with filename for now so we don't overly complicate." Each file window gets **Save a copy**. It copies the file as it is now into `files/` as `<stem>-<YYYY-MM-DD-HHMM><ext>`.
- **D9** (the answer to the earlier Q2) Only a successful **Stage run** makes the Outputs of later stages stale. For example, a full run finishes stage 20 again and then fails at stage 30. That run does not make Outputs stale.

## Goals

1. One stage runs in a new run folder. It reads the earlier stages' results as it reads them in a full run.
2. The inputs of a Stage run are consistent. All the earlier results come from one line of work, never from a mix that no run saw together.
3. No fabricated input. A missing prerequisite stops the start and names what must run first.
4. The app derives Outputs and staleness from the `run.json` files when it reads the canvas. No marker is stored.
5. One write path. The run's copy is a project-store command, authored by the run, and it cannot be undone. Save a copy is a project-store command, authored by the user, and it can be undone.
6. The same engine: `_drive`, `_run_stage`, the loop, the scope gate, masking, compaction, budgets, Resume, Cancel and Delete as they are.
7. The human and the Assistant start a Stage run through the same path.
8. No Output pin stays: no field, no route, no tool argument, no control, no sentence in the docs.
9. The user can keep each file that a file window shows as a dated copy in `files/`.
10. Tests use the fake LLM only. No test spends tokens.

## Non-goals

- The user does not choose the source run (D2), or the run that an Output shows (D7).
- No "run from this stage to the end". No chain run (TASK-070).
- No copy of files that the earlier stages did not declare through `finish_stage`. No copy of the workspace: it is shared and it stays, so the stage sees it as it is now.
- No stale mark on stage rows, on chain edges or on downstream agent nodes (C12).
- No new WebSocket event type.
- No change to full runs, script runs, masking, compaction or the loop.
- No change to the order of Outputs for agent runs (C11).
- No migration or compatibility code for pins: no rewrite of the `agent.json` files on disk, and no import of a version 1 export (C21, C22).
- Save a copy: no record file beside the copy (the history entry names the source), no Input node made automatically, no "Save a copy" in the Files panel menu in this pass, no new Assistant tool (C27, C28).
- The pinned projects (`/me/pins`, the picker, the switcher) and the environment's pins (`requirements.txt`) do not change. They are different features with the same word.

## Anti-goals (a failure even if it works)

- A Stage run that starts with an upstream file that does not exist, or that it invented.
- Inputs mixed from two lines of work with no warning (stage 10 from one run and stage 20 from an older run made from a different stage 10).
- A Stage run that moves an Output that its stage did not make.
- A copy that follows a link, or that reads outside its source.
- A second disk writer (the runtime copies files itself, not through the store).
- A stale mark stored in a file, where it can become false.
- A refused start that leaves a run folder.
- A pin that stays in one place: a dead field, a dead route, a tool argument that does nothing, a sentence in the docs.
- A Save a copy that overwrites a file, that writes a store-owned file, or that writes outside `files/`.

## Constraints

- The project store is the only disk writer. The runtime and the API ask it for each copy.
- A run's files are records, authored `agent_run`, and they cannot be undone (SPEC §7). A user's edit can be undone wherever it is.
- The scope gate does not change. The copies of a Stage run are in the run folder, which the stage can read and write.
- The system message stays fixed for one agent and one stage (8D R1). The facts particular to a Stage run go in the first user message.
- `run.json` holds numbers, short codes and paths only, never a key.
- "Name what must run first" (rules.md, SPEC §5).
- No legacy (rules.md): `RunKind` gets a third value and every consumer changes; the pin field goes, and every consumer changes.
- The name limit: at most 255 characters and 255 UTF-8 bytes for each name that the app writes (CR-015).

## What exists today (read in the code)

- **How a normal run gives earlier results to a later stage.** `_drive` keeps `produced`, the paths that each finished stage declared through `finish_stage` (`StageState.outputs`, project-relative, inside the run folder). Each stage gets `produced` as `Manifest.prior_outputs` ("Produced by earlier stages of this run"). The stage can also read the whole run folder (`run_files`, at most 50 entries). Resume starts from the first unfinished stage and builds `produced` again from the stages before it.
- **Output resolution** (`store/store.py`, `_output_view`). With a pin: the file `runs/<pin>/<name>` (`ok`, or `missing` when the run or its file is gone). With no pin: the newest run with `kind == "agent"` and `status == "finished"`, by `created_at`. The status is `ok` when that run holds `<name>` at its folder root, else `placeholder`. It never falls back to an older run. An Output can be `missing` only through a pin.
- **The pin, in every place it exists:**
  - `agent.json`: `outputs[].pin` (`OutputEntry.pin` and its validator in `store/commands/agents.py`).
  - `UpdateAgentSettings.pin` (a `PinEdit`) and its branch in `_update_agent_settings`. The branch refuses a run that does not hold the file, or that is not `kind == "agent"`. `PinEdit` is exported from `store/commands/__init__.py`.
  - `ProjectStore.pin_command` and `NodeView.pin` (`store/store.py`).
  - `POST /projects/{p}/outputs/pin` with `PinRequest` (`api/graph.py`).
  - `_delete_run` unpins each entry pinned to the deleted run (`store/commands/runs.py`).
  - `_require_produced` has a pin refusal (`runtime/wiring.py`).
  - The Assistant: `update_node`'s `pinned_run`, a `pin` field on each `outputs` item, `"pin"` in `get_canvas`, and three lines of the prompt (`assistant/tools.py`, `assistant/prompt.py`).
  - The export writes each pin as null (`store/export.py`, `_settings_bytes`). The project import refuses a pin that is not null (`store/project_import.py`, `plan_import`). Its `forbid_unknown` refuses each field that the model does not know.
  - The frontend: `inspector/OutputPin.tsx` (the run list with "Pin to this run" and "Unpin"); the Output branch of `inspector/Inspector.tsx` ("The pinned run — or its file — is gone"); the pin column and "Clear pin" of `inspector/OutputsEditor.tsx`; the 📌 and the pin title of `OutputRow` in `canvas/nodes/AgentNode.tsx`; `pin: null` in `append_output` (`AgentNode.tsx`, `files/FileMenu.tsx`); `api.pinOutput` (`api/client.ts`); the generated types; the `.output-pin` style in `app.css`; the tests and fixtures.
  - The docs: SPEC (§2 "Outputs", the CR-005 list at the top, §3 export, §5 steps 1 and 5 and "Script runs", §7 item 7, §11 import rails, §12), `architecture.md`, `USER-GUIDE.md`, `.claude/CLAUDE.md` (the Phase 5 status).
- **One live agent run per agent**: `active_run_for` and `_starting`. Script runs run beside it.
- **The copy code that exists.** `ImportFiles` (`store/commands/files.py`) writes the files of one import in one undoable entry. `unique_name` gives `stem (2).ext` for a name that is taken; `_numbered` shortens the stem to keep 255 characters and bytes. `ImportCaps` counts against the import caps: 100 MiB a file (`IMPORT_FILE_MAX_BYTES`). `ProjectStore.import_from_project` reads through `confined` with a cap (`_read_capped`). It refuses a copy from the project into itself. `assert_import_source` (`store/paths.py`) allows `files/`, `workspace/` and the run folders (not `run.json`). `MoveFile` renames. `PlaceFile` puts a file of `files/` on the canvas. `MutationResponse` (`api/objects.py`) has no field for a new path.
- **The file window** (`windows/FileWindow.tsx`): the title bar has the name, "Run" (for a script), "VS Code", the Markdown toggle, Minimize, Maximize and Close. `win.dirty` tells about unsaved text. Files under `runs/` open read-only.
- **The frontend runs.** The `runStore` filters default to `kind: 'agent'`. The agent card, the stage rows (`stageOutputsOf(stage, latestRun)`), the run list and the edge animation use that filter. The Run button is in `inspector/AgentSettings.tsx`. The agent node has no Run button today.
- **The Assistant** has `start_run(agent)`, `resume_run`, `wait_for_run`, `get_run_status` and `run_script` (18 tools in all).

## The design

### 1. Terms

- **Workflow run**: a run of kind `agent` or `stage` (it uses the model). A script run is not a workflow run.
- **Needed stages** of stage N: the stage folders before N in the **current** workflow (`ProjectStore.stage_folders`, by number prefix), matched by their full folder name.
- **The stage results of stage k in run R**: the paths that k declared through `finish_stage` (what `prior_outputs` carries today). **Only these are copied (C6).** Undeclared files have no stage. Also, in a finished run the folder holds the files of stage N and later. A copy of those would show the stage its own old work.
- **R holds stage k**: R is an agent run and its stage k is `finished`. Or R is a stage run and k is one of its copied stages (and its copy ended), or k is its own stage and that stage finished. A live run holds nothing. A run of each terminal status counts (`finished`, `failed`, `cancelled`, `interrupted`), so a run that failed at stage N is a good source for N.
- **made_at(R, k)**: the `finished_at` of stage k in R. For a copied stage, the `finished_at` that the copy record carries (when the stage finished in the run that made it).

### 2. The source rule: one run, the newest

**Rule (C7).** The source of a Stage run of stage N is **one** run: the workflow run of this agent that holds **every** needed stage and has the greatest `made_at(R, last needed stage)`. A tie goes to the newest `(created_at, run_id)`. The first stage has no needed stage and no source (§6).

**Why one run.** Each stage's results were made from the stages before it in the same run. Results taken stage by stage can put stage 10 from run A beside a stage 20 made from a different stage 10 in run B. No run ever saw those inputs together. One run keeps the inputs consistent.

**Why the finish time.** The user said "the last run in which those stages finished". A resumed old run can finish a stage after a newer run started. In one run, a later stage always finishes after an earlier one. So the time of the last needed stage is the newest of all needed stages.

**Script runs are never a source** (they have no stages). **Stage runs are sources**: a stage run of N holds the stages before N (copied) and N (made).

**Stage N+1 after a Stage run T of N.** A Stage run of N+1 needs 1..N. T holds them and T's N is the newest, so T is the source. Stage N+1 uses T's new N files and T's copies, the same files that N used. A Stage run of N+2 needs 1..N+1. T does not hold N+1, so the source is the newest run that holds 1..N+1 (for example the old full run R). That source is consistent, but its N+1 was made from the old N, so the start **warns** (§2.2). To carry T's change forward, the user runs stage N+1 (source T) and then N+2. A full run also does it.

**2.1 The refusal when no run holds the needed stages.** Code `upstream_not_produced` (409). The app finds the longest first part of the needed stages that one run holds. The first stage after it must run first.

- No run holds the first needed stage: "Stage 30-report needs the results of 10-extract and 20-classify. No run has finished 10-extract. Run the agent, or run stage 10-extract first."
- Otherwise: "Stage 30-report needs the results of 10-extract to 20-classify. No run has finished all of them. Run stage 20-classify first (it uses run <S> for 10-extract), or run the agent."
- A stage renamed or moved since the last run has a new folder name, so no run holds it. The message adds: "A stage that was renamed or moved counts as a new stage."

**2.2 The warnings (C8: warn, do not refuse).** For each needed stage k: another run can hold k with a greater made_at than the source has for k. Then the start continues, and the report, the plan view (§9) and `run.log` get one line that names the newest such run: "Run <U> has newer results of 10-extract (finished <time>). This stage run does not use them: no run has the stages after them, up to 20-classify. To use them, run stage 20-classify first, then this stage."

**2.2a The empty-stage warning (C20).** A needed stage can declare no file in the source run. Then the start continues with one more warning line: "Stage 10-extract declared no result in run <S>, so nothing of it was copied. If this stage needs a file of it, run stage 10-extract again and declare the file in finish_stage."

**2.3 The source files** (checked at the start, and again by the copy):

- Each declared path must be a regular file in the source run folder. A link or a special file is refused.
- A missing file stops the start with `upstream_not_produced`: "Run <S> declared <path> for stage 10-extract, but the file is gone or is not a regular file. Run stage 10-extract again, or delete run <S>." No silent fallback to an older run, no repair.
- **Limits (C9):** at most 256 MiB a file and 1 GiB in all (the export limits, CR-017). Above them: the new code `copy_too_large` (413), "The results to copy are <size>, more than 1 GiB. Run the agent instead." A path declared by two stages is copied one time.

### 3. The copy (C2, C10)

- A new store command, `CopyRunFiles {project, agent, run_id, source_run, paths}`, in `store/commands/runs.py`. It is in `NEVER_UNDOABLE` and its author is `agent_run/<run-id>`.
- The handler validates the two run ids. For each path, it:
  - checks that the path is under the source run folder (`resolve_in_project`, then the prefix check);
  - opens the file with no link followed, and checks that it is a regular file;
  - applies the limits;
  - writes the same relative path under the new run folder.

  The builder adds a streaming copy primitive on `Tx`. It must not read 256 MiB into memory at one time.
- A copy, not a link: the scope gate refuses links, and a hard link would let the stage change the source run's record.
- **When it happens:** the copy is the first step of the run's task, after `start` returns, so a large copy does not hold the HTTP request. `run.log` gets `[copy] 3 files, 12.4 MB from run <S> (10-extract, 20-classify)`.
- **A failed copy** (the disk is full, or a file is gone in the meantime) ends the run `failed`. The stage stays `pending`. The reason names the file. `stage_run.copy_done` stays false.
- **Resume does a copy again when it did not end**, with the same recorded source, checked again. When the source is gone, Resume refuses: "Run <S> is gone. Start a new stage run."
- **History:** one logged entry that cannot be undone, as for `CreateRunFolder`. A Delete of the Stage run removes the copies with it.
- **Known limit:** the copy takes each file as it is **now** in the source folder. A later stage of the source run can change an earlier stage's declared file. Then the copy holds the changed content. The report lists each copied path.

### 4. The record

`store/runstate.py`:

```python
RunKind = Literal["agent", "script", "stage"]

class CopiedStage(BaseModel):
    folder: str          # "10-extract"
    made_in: str         # the run in which this stage really ran
    finished_at: str     # when it finished there (made_at)
    outputs: list[str]   # project-relative paths in THIS run's folder

class StageRunRecord(BaseModel):
    stage: str           # the one stage that runs, e.g. "20-classify"
    position: int        # 1-based, in the workflow at the start
    total: int           # stages in the workflow at the start
    source: str | None   # the source run id; None for the first stage
    copied: list[CopiedStage] = []
    copy_done: bool = False
    copied_files: int = 0
    copied_bytes: int = 0
    warnings: list[str] = []   # the lines of §2.2 and §2.2a, redacted
```

- `RunState.stage_run: StageRunRecord | None` is set on a stage run only. A validator: `kind == "stage"` exactly when `stage_run` is set.
- `RunState.stages` holds **one** `StageState` (the stage that runs). The code that iterates stages (the spend, the timeline, the resume index, `interrupted`, `_finish`) works with no change. `_drive` stops after that one stage with no new branch. The copied stages are not stage states (no attempts, no spend).
- **made_in through a chain:** the source S can be a stage run. Then a stage that S copied keeps S's `made_in` and `finished_at`. Thus the record always names the run in which the work was really done, also after S is deleted.

**`run-report.md`** header of a stage run:

```
# Stage run <run-id>

Agent: <agent>. Model: <label> (<name>). Started: <time>.
Stage: 20-classify (2 of 3). Only this stage runs. The later stages do not run.
Source run: <S>, the newest run in which 10-extract finished.
  10-extract: made in run <S>; 2 files copied.
Copied into this folder (3 files, 12.4 MB):
  agents/a/runs/<T>/pages.json (from agents/a/runs/<S>/pages.json)
  …
Warning: <the lines of §2.2 and §2.2a, if any>
```

The copied list names at most 50 paths and says when it is cut. For the first stage: "No earlier stage: no source run. Only the wired inputs." Then the stage's usual `## Stage 20 — <date>` sections follow.

**The stage context** (`runtime/context.py`):
- The system message does not change. It says "stage 2 of 3", from `position` and `total`. That is the same text as stage 20 of a full run, so the two share their cache prefix.
- The first user message gets one line after the run folder line: "This is a stage run: only this stage runs, and the later stages do not run in this run. The results of the earlier stages were copied from run <S> into your run folder."
- The prior-outputs section has the title "Produced by earlier stages (copied from run <S>)" and lists the copied paths.
- `Manifest` gets `prior_source: str | None` and `stage_run: bool`.
- `_drive` builds `produced` from `stage_run.copied` and the stages before `from_index`, with the position from the record.

### 5. Output resolution, exactly (D4, D7, C5)

There is no pin (D7). For each template entry `name` of agent A:

1. **The candidates** are each run of A with `status == "finished"` that is:
   - an **agent run**, or
   - a **stage run that made `name`**: its own stage declared `runs/<T>/<name>` through `finish_stage`.

   C19: "made" means declared by the stage itself. Thus a stage that overwrites a copied file and declares it made that file. A copied path that the stage did not declare was not made by it.
2. **R** is the candidate with the newest `(created_at, run_id)` (C11).
3. The status is `ok` when R holds `<name>`, else `placeholder`, as today. No fallback to an older run.

An Output has only these two states (C23). The `missing` state stays for the other node types (an Input, a Script, an agent or a stage whose backing file is gone). An Output can no longer be `missing`.

Thus:
- A successful Stage run of N moves only the Outputs whose files N wrote.
- A failed Stage run moves nothing.
- A newer successful full run moves every Output, as today.
- **A failed run's file never shows on an Output.** The user opens it from the Runs panel or the Files panel, and can keep it with Save a copy.

### 6. The first stage

No needed stage, no source, no copy, no warning: `source = None`, and `copy_done` is true at the start. The stage reads the wired inputs, the upstream Outputs and the workspace. This is like a full run that stops after stage 10, but the kind is `stage`. Thus the later stages' Outputs do not move, and they become stale (§7).

### 7. Stale Outputs (D6, D9)

**Definition (computed when the canvas is read, never stored).** An Output is stale when all of these are true:
- its status is `ok` and it resolves to run R;
- a **successful Stage run** T of stage N exists;
- N is before M in R's own stage order;
- T's `finished_at` for N is after `made_at(R, N)`.

The terms in the definition:

- **M** is the stage that made the file in R. In a stage run, M is its stage. In an agent run, M is the last stage of R whose declared outputs hold `runs/<R>/<name>`. When no stage declared it, M is R's last finished stage (C13, the cautious choice).
- **R's own stage order** is the copied stages, then `R.stages`. A Stage run whose stage is not in R's order (renamed) does not make the Output stale.
- **Only a Stage run** makes an Output stale (D9). A full run that finished N again and then failed later does not, because no Output moved.

In words: the file was made from a version of stage N that is older than the version that a Stage run made later.

**Staleness ends, with no record:**
- a newer successful full run (R becomes it);
- a Resume that finishes a run;
- a Stage run of M whose source holds T's N;
- a Delete of T.

**The view.** `NodeView` gets `stale: StaleNote | None` with `stage_run` (T), `stage` (N), `made_by` (M), `run` (R) and `since` (T's finish time). The note names the newest such T.

**What the user sees:**

- The Output row of the agent node shows a "stale" badge (a word in the warning tone, not colour alone). Its title is: "Stale. Run <R> made this file in stage 30-report from the results of 20-classify of <date>. Stage run <T> made new results of 20-classify on <date>. To make this file again, run stage 30-report alone, or run the agent." The Output's inspector pane shows the same sentence (§11).
- **Downstream agents (C12):** an agent B wired from a stale Output is not marked. Its edge has the usual look, and B's runs are not refused. `resolve_wiring` returns the stale upstream paths with their note. The run writes one `[warn]` line to `run.log` and one line in the report header: "Upstream Output report.md of agent A is stale: …". The Assistant sees `stale` in `get_canvas`.
- **A stale result as input to a later Stage run of the same agent:** allowed, with the warning of §2.2.
- **A copy is never stale.** A Save a copy of a stale Output is an ordinary file in `files/` and has no stale mark.

### 8. The run lifecycle

**`RunManager.start_stage(project, agent, stage, requested_by)`.** It does the checks below, cheap ones first, then the environment. Then it does the checks again, with no await before the claim (as `start` does):

1. `backend_stopping`; a live sync (`environment_not_ready`).
2. The agent exists. The stage is a folder of the current workflow (`not_found`: "Agent 'a' has no stage '25-x'").
3. The agent's model is set (`model_not_configured`) and is in the registry.
4. The wiring (`resolve_wiring`), as for Run.
5. **A live workflow run of this agent** (`run_in_progress`). A live script run does not refuse it (C3).
6. The source rule (§2), the source files and the limits (§2.3).
7. `ensure_ready` (the environment).

Then the manager:
1. mints the id, and holds `_kinds[...] = "stage"` and `_starting`;
2. creates the run folder and writes the header;
3. writes `run.json` (`running`);
4. starts a task that does the copy (§3), then `_drive(state, wiring, author, 0)`.

**One live workflow run per agent (C3):** `active_run_for` and `_resumable` count `agent` and `stage` runs.

**Resume (C14): allowed** for a failed, cancelled or interrupted stage run (same folder, attempt 2, the resume facts). It does the copy again only when `copy_done` is false. "A finished run and a script run cannot be resumed" stays.

**Cancel, Delete and the backend stop** work as for each run. A Delete of a stage run removes its copies and ends the staleness that came from it. A Delete of a source run is allowed. The stage runs that name it keep its id as text. A Delete changes no `agent.json`, because there is no pin to clear (D7). A Delete does not touch a Save a copy of one of the run's files (§D8).

**The project status:** `run_kind` gets `"stage"`. For a stage run, `stage_index` and `stage_count` come from `position` and `total` ("Running · stage 20 (2 of 3)").

**Not declared** (`_not_declared`, `_latest_run_ids`): the latest run of each of the three kinds. The copied paths of a stage run are not listed.

### 9. The API and the events

- `POST /api/projects/{p}/agents/{a}/stage-runs`, body `{stage: str}` (the folder name, at most 255 characters). It returns a `RunView` with `kind: "stage"` and `stage_run` (the same shape as `script-runs`).
- `GET /api/projects/{p}/agents/{a}/stage-runs/plan?stage=<folder>` returns a `StageRunPlan`: `{stage, position, total, source, stages: [{folder, made_in, finished_at, files}], files, bytes, warnings, refusal: {code, message} | null}`. It does the same synchronous checks as the start (steps 1–6, no claim, no environment check, no write). One function serves the two routes (C15: a read-only preview for the inspector).
- `POST /api/projects/{p}/copy` for Save a copy (§D8).
- `POST /api/projects/{p}/outputs/pin` is removed (§D7).
- **Events:** no new type. `run.changed` carries the stage run. `canvas.changed` comes at the run's end and refreshes the Outputs and their stale notes. `file.changed` comes for each copy. `project.status` as today.
- `backend/openapi.json` and `npm run gen:api`. The new codes go into `_STATUS_FOR_CODE` in `main.py`: `copy_too_large` (413) and `copy_source` (400).

### 10. The Assistant (C16)

- `start_run` gets an optional `stage`: "The folder of one stage, for example 20-classify. With it, only that stage runs, in a new run folder, from the results of the earlier stages of the newest run that has them. The later stages do not run, and the Outputs that they made show as stale." It calls `RunManager.start_stage`. Refusals come back as tool errors with the same messages. No new tool (the toolset stays at 18).
- `run_summary` adds `kind` and, for a stage run, the stage, the source and the warnings.
- The prompt gets two sentences: when to use a stage run (after a change to the rules of one stage, or a failure at that stage), and that the Outputs of later stages are stale until a run makes them again.
- The pin text goes from the tools and the prompt (§D7). Save a copy gets no tool (C28).

### 11. The frontend

- **The stage row** (`canvas/nodes/AgentNode.tsx`):
  - a small Run icon (lucide `Play`), first in `wf-row-actions`, with the `aria-label` "Run stage 20-classify alone";
  - disabled, with the reason in its title, when the agent has no model or a workflow run of the agent is live;
  - a press calls `api.startStageRun`, and a refusal shows as a toast with the server's message;
  - the row does not call the plan route.
- **The stage inspector** (`inspector/Inspector.tsx`, a new `inspector/StageRun.tsx`):
  - a "Run this stage" button;
  - one line from the plan route: "Uses the results of 10-extract from run <S> (finished <when>)", or "First stage: uses only the wired inputs", or the refusal text;
  - the warnings;
  - it gets the plan again on a `run.changed` event for this agent.
- **`runStore`:** the default `RunFilter` becomes the workflow kinds (`agent` and `stage`).
- **`stageOutputsOf`:** a stage row shows the declared outputs of the newest workflow run whose `stages` include that folder.
- **The Output row:** the hint "run <R>" with the title "The newest successful run that made this file", and the stale badge with its title. No 📌, no `missing` state.
- **The Output's inspector pane:** a new `inspector/OutputInfo.tsx` replaces `OutputPin.tsx`. It shows one line:
  - with a file: "Shows the file of run <R> (<agent run | stage run of 20-classify>, finished <when>)";
  - for a placeholder: "Not produced yet. This Output shows the file of the newest successful agent run, or of a newer successful stage run that made it. That run has no file of this name.";
  - the stale sentence, when it applies.
- **The Runs panel** and the inspector run list:
  - a `stage 20-classify` badge beside the `script` badge;
  - a detail line "Source: run <S>" (or "No earlier stage");
  - the timeline shows one stage;
  - `canResume` accepts `agent` and `stage`.
- **The Console:** the picker label `<agent> · stage 20-classify · <when> · <status>`. The `[copy]` and `[warn]` lines show as events.
- **The file window:** the Save a copy button (§D8).

## Output pins removed (D7)

**Context.** SPEC §2 "Outputs" (and §3, §5, §7, §11, §12). The user removes pinning. After the change, the pin does not exist anywhere. rules.md "No legacy": no fallback and no migration code.

**Options for an `agent.json` on disk that still holds `"pin"`.** The user's projects hold such files today, as `"pin": null` and maybe a run id.

- **A — ignore on read, drop on the next write.** `AgentSettings` and `OutputEntry` keep pydantic's default (`extra` ignored), so the read does not see the key. The next write of that `agent.json` (each settings or template edit) writes the model again with no `pin`. No code is necessary. A run id that a user had pinned does nothing. The Output row shows the run that it really shows ("run <R>"), so the canvas does not lie.
- **B — refuse.** `extra="forbid"` on `OutputEntry`. Each agent that has an old file shows `template_error` and no Outputs until the user edits the file by hand. It is loud, but the user must repair each agent for a field that has no meaning now.
- **C — rewrite at startup.** This is migration code, and rules.md forbids it.

**Recommendation: A (C21).** It needs no code, the result is true, and the key goes away by itself.

**Options for an export made before this pass** (each one holds `"pin": null` in each Output entry):

- **A — change nothing.** `forbid_unknown` refuses the old `agent.json`: "agents/a/agent.json holds the field outputs[0].pin, which this Wocai does not know." The message is true, but it does not tell the cause.
- **B — `EXPORT_VERSION = 2`.** The manifest check refuses a version 1 export first, with the existing message: "This export has format version 1. This Wocai reads version 2 only." The format really changed (an `agent.json` entry lost a field), and the version says so.

**Recommendation: B (C22).** Before production this is acceptable. The projects stay in the `wocai-projects` volume across the upgrade, so the user can export them again with the new version. The USER-GUIDE gets one upgrade note.

**The removal, by component** (each item goes completely; no comment that tells about the old pin stays):

Backend:
- `store/commands/agents.py`: `OutputEntry.pin` and its validator `_run_id`; `PinEdit`; `UpdateAgentSettings.pin`, its branch in `_update_agent_settings` (with the check that the run holds the file and is an agent run), the words "or a pin" in the `append_output` refusal, and the docstrings that tell about the pin.
- `store/commands/__init__.py`: the `PinEdit` export.
- `store/store.py`: `NodeView.pin`; the `NodeView` docstring (an Output is `ok` or `placeholder`); the pin branch of `_output_view` (it becomes the rule of §5); `pin_command`; the comment "every unpinned Output".
- `store/commands/runs.py`: the unpin step of `_delete_run`, its docstring, the module docstring ("resolve through their pin"), and the imports that are then not used (`read_agent_settings`, `settings_text`).
- `api/graph.py`: `PinRequest` and `POST /projects/{p}/outputs/pin`.
- `api/config.py`: no code change. Its `OutputEntry` loses the field through the model.
- `runtime/wiring.py`: the pin refusal in `_require_produced` and the "through its pin" docstrings.
- `assistant/tools.py`: in `update_node`, the description ("{name, description, pin}", "'pinned_run' pins an Output …"), the `pin` property of each `outputs` item, the `pinned_run` property and its branch; the `"pin"` key in `get_canvas`; the `'outputs'` error text ("{name, description} objects").
- `assistant/prompt.py`: the Output paragraph. It becomes: "name, description … shows the file of that name from the newest successful run that made it".
- `store/export.py`: the unpin step in `_settings_bytes`. The export still writes each `agent.json` again from the parsed model, so an unknown key (also an old `pin`) never goes out. Also the module docstring ("with every pin null").
- `store/project_import.py`: the pin loop in `plan_import` and the docstring ("every pin null"). `forbid_unknown` stays and refuses a `pin` as an unknown field.
- `store/transfer_format.py`: `EXPORT_VERSION = 2`.
- `backend/openapi.json`: generated again.

Frontend:
- Remove `inspector/OutputPin.tsx` and the `.output-pin` rule in `app.css`. Add `inspector/OutputInfo.tsx` (§11).
- `inspector/Inspector.tsx`: the Output branch has no `missing` case and no `node.pin`. The placeholder text of §11.
- `inspector/OutputsEditor.tsx` (and `outputsForm.ts` when it carries the field): the pin column ("latest"/📌), `clearPin`, "Clear pin", and `pin` in the draft rows.
- `canvas/outputs.ts`: `pin` in the rebuilt template, and the comments on the pin route.
- `canvas/nodes/AgentNode.tsx`: `OutputRow` without 📌, without the pin title and without the `missing` branch. `append_output` sends `{name, description}`.
- `files/FileMenu.tsx`: `append_output` without `pin`.
- `api/client.ts`: `pinOutput`. `api/runTypes.ts`: the `OutputEntry` comment. `api/generated.ts`: generated again.
- The comments in `store/runStore.ts` and `inspector/displayPath.ts`.

Tests:
- Backend: remove `test_pin_output.py`. Builder check: a test in it of other `UpdateAgentSettings` behavior (`append_output`, the partial merge) moves to `test_object_commands.py`. Change the pin cases in `test_api.py`, `test_assistant_canvas_tools.py`, `test_export_snapshot.py`, `test_import_plan.py`, `test_object_commands.py`, `test_phase2_integration.py`, `test_project_import.py`, `test_read_model.py`, `test_wiring.py`, and the version constant in `test_export_plan.py`. `test_config_api.py`, `test_worker_env.py` and `wheels.py` use "pin" for packages and do not change.
- Frontend: `OutputsEditor.test.tsx` (the clear-pin tests go), `client.test.ts` (the `pinOutput` test goes), `outputs.test.ts`, `AgentNode.test.tsx`, `Inspector.test.tsx`. Also each fixture that sets `pin` on a `NodeView` or an `OutputEntry` (`PaletteCapsule`, `ObjectNode`, `stages`, `canvasStore`, `FileMenu`, `format`, `AssistantPanel` tests).

Docs: SPEC (CR-019, S1, S3, S5, S8, S9, S10, S13), `architecture.md` (the output template part, the Output resolution part, the route list, the test list, the Phase 5 summary line), `USER-GUIDE.md` (the sentence "The pin of each Output is cleared …" goes, and an upgrade note), `.claude/CLAUDE.md` (the Phase 5 status says "Output pinning"; add that Pass 8 removed it). The plans and exit records of earlier phases are records. They do not change.

**Old history entries.** An Undo of an old pin edit puts back an `agent.json` that holds a `pin` key. The read ignores it (C21). No code is necessary.

**Risks.** The user can no longer fix the version of a file that a downstream agent gets through a chain edge. The way now: Save a copy, drag the copy onto the canvas as an Input, and wire it with `data_in`. The USER-GUIDE says this in one sentence.

## Save a copy (D8)

**Context.** SPEC §4 (file windows, the Files panel), §7 (the user's edits can be undone), §11 (path confinement). This replaces the pin's use "keep this version": the user keeps a dated copy as an ordinary file.

**Options for the store command:**

- **A — reuse `ImportFiles`** (as `import_from_project` does): read the source, choose the dated name before the lock, and apply one `ImportFiles` into `files/`. A name that is taken at the write gets `name (2).ext` from `unique_name`, not `-2`. Two presses in the same minute can choose the same name before the lock.
- **B — a new command `SaveCopy`** that reads the source and chooses the name **in the handler, under the project lock**. It uses the same name-cut helper as the import. The numbering is the `-2` form that the user asked for, and no race is possible.
- **C — extend `MoveFile` with a copy flag.** `MoveFile` is a rename with node and live-run rules that do not apply to a copy. It mixes two meanings.

**Recommendation: B (C24).**

**The command.** `SaveCopy {project, path, stamp}` in `store/commands/files.py`, a file handler (no canvas change):

1. `path` is normalized. A new `assert_copy_source(path)` in `store/paths.py` allows a path whose first folder is `files`, `agents` or `environment`: the scopes of the Files panel. That includes each file of an agent: `soul.md`, `agent.json`, `workflow/**`, `workspace/**`, and `runs/**` with the records (`run.json`, `run-report.md`, `run.log`, `stdout.txt`), because they are documents the user can read. It refuses with the new code `copy_source` (400): the project root, `canvas.json`, `history/**`, `assistant/**` (also the memory file, which the export also keeps out), a temp name, and a name that the app cannot use (C25). `is_store_owned` is checked again, fail closed.
2. `resolve_in_project`. Then `confined.open_file` opens the file with no link at any component, and checks that it is a regular file. A file larger than `IMPORT_FILE_MAX_BYTES` (100 MiB, the limit for one imported file) is refused with `file_too_large` (413): "<path> is <size>. A copy can be at most 100 MiB. Copy it in VS Code." The read is capped at the limit plus one byte, as `read_bytes` does.
3. `files/` must be a folder. When it is not: `not_found`, "The folder files/ is missing." This is the import's rule: report, do not repair.
4. **The name.** `stem` and `suffix` come from `PurePosixPath(name)`, as in `unique_name`. The first try is `<stem>-<stamp><suffix>`. While that name is taken, the next tries are `<stem>-<stamp>-2<suffix>`, then `-3`, and so on. A name is taken when `files/` holds it (case-folded, and a link at the name counts) or when the earlier try chose it. A shared helper (the cut part of `_numbered`, made general) shortens the stem so that the name keeps 255 characters and 255 UTF-8 bytes. The stamp, the number and the extension stay whole. For example, `report.md` gives `report-2026-10-25-1432.md`, `report-2026-10-25-1432-2.md`; `archive.tar.gz` gives `archive.tar-2026-10-25-1432.gz`; `Makefile` gives `Makefile-2026-10-25-1432`.
5. `assert_writable`, then `tx.write_bytes("files/<name>", data)`. The result: `changed_paths=["files/<name>"]`, `canvas_changed=True` (the list "Not on canvas" changes).

- **The stamp** has the form `YYYY-MM-DD-HHMM`, checked by a validator (a regex, then `datetime.strptime`). The browser sends it in the request body, in its local time (C26, the user's answer Q1); the server checks only its form and never uses its own clock for it. It is a field of the command so that the tests are exact.
- **History:** one entry, authored by the user (`local`), that can be undone. It is not in `NEVER_UNDOABLE`. The summary in `history.describe` is "saved a copy of agents/a/runs/<id>/report.md as files/report-2026-10-25-1432.md". Undo removes the copy. Redo puts it back, with the history's usual rule for large files (the history cap for one file), the same as for an import. The write goes through `Tx`, so the mirror is up to date and the watcher records no second entry.
- **The source does not change.** A Delete of the source run, or an edit of the source file, does not touch the copy (C29). An Undo of the copy after the source run is gone still removes the copy.
- **A live run:** no live-run guard. The command only reads the source and writes in `files/`. A copy of a file that a live script writes at that moment can hold a part of it. The file window shows the same bytes.

**The route.** `POST /api/projects/{p}/copy`, body `{path: str}`, beside `/move`. It returns `SavedCopy {project: ProjectView, path: str}` (a new response model; `MutationResponse` has no field for a new path). The route sets `stamp` and applies `SaveCopy` through `run`.

**The button** (C27), in `windows/FileWindow.tsx`:
- It is an icon button (lucide `CopyPlus`, class `wc-icon-btn`) in the title bar, after "Run" and before "VS Code". Its `aria-label` is "Save a copy" and its title is "Save a copy of this file in files/, with the date and time in its name".
- It shows in each file window: text, Markdown, image and binary files, and also files under `runs/`.
- While the window has unsaved changes (`win.dirty`), it is disabled with the title "Save your changes first. A copy takes the file as it is on disk."
- It is disabled while its request runs.
- A press calls `api.saveCopy(projectId, path)`. A success shows the toast "Saved a copy as files/report-2026-10-25-1432.md." A refusal shows the server's message as an error toast.
- The window stays on the source file. The copy shows in the Files panel under `files/`, marked "Not on canvas". The user can drag it onto the canvas (`PlaceFile`).

**The Assistant (C28):** no new tool. It can make a text copy with `read_file` and `write_file`, and it sees the copy in `get_canvas` (`not_on_canvas`). It cannot copy a binary file. The user can.

**Not in this pass:** "Save a copy" in the Files panel menu (the same route, so it is easy later), a choice of the target folder, a record file beside the copy.

## BUG-045: Settings controls act before the user's settings have loaded

**Context.** `AppearanceSection` reads `settings?.appearance ?? DEFAULT_APPEARANCE`. `patch` sends the whole `appearance` object, and the server replaces it. While `userStore.load` has not ended, `settings` is `null`. So a choice made then is built on the defaults, and the user's earlier theme or text size goes back to the default on the server. The same thing occurs when the load **failed** (`loaded` true, `settings` null, the controls live and showing defaults). The `assistant_model` patches change one field (the server merges it), so nothing is lost. But before the load they show "Not chosen", which is not true.

**Recommendation: A (C17) — disable until loaded.**

1. `store/userStore.ts`: add `loadError: string | null` (set on a failed load, cleared on a success; `loaded` keeps its meaning). `patch` returns immediately when `settings === null`, with the toast "Your settings have not loaded yet." This is one guard behind each control.
2. A selector hook `useUserSettingsReady()` returns `{ready: settings !== null, loading: !loaded, error: loadError}`.
3. `settings/AppearanceSection.tsx`: while not ready, `SegmentedControl` (give it a `disabled` prop) and the swatches are disabled, with the note "Loading your settings…". On an error: "Your settings could not be loaded: <error>." and a "Try again" button that calls `load`.
4. `settings/AssistantSection.tsx`, `assistant/ModelPicker.tsx` and the setup screen's Assistant-model step: the `select` is disabled until ready.
5. `projects/ProjectPicker.tsx` already gates the project pins on `settings !== null`.

**Tests:**
- `userStore.test.ts`: a patch before the load sends nothing and shows the toast; a failed load sets `loadError`, and a later good load clears it.
- `AppearanceSection.test.tsx`: disabled before the load, and a click sends nothing; after the load, a choice sends the saved values plus the change; a failed load shows the error and Try again.
- A `ModelPicker` test: disabled before the load.

The e2e appearance spec can keep its wait.

**Spec deltas:** none. The loss of an appearance choice across two tabs (a server-side field merge) is a different defect, not in BUG-045.

## Tests (fake LLM and mock server only; no test spends tokens)

**Unit (pure):**
- The source planner (`runtime/stage_run.py`):
  - the newest run by the finish time of the last needed stage;
  - failed, cancelled and interrupted runs count; live runs and script runs never count;
  - a stage run holds its copied stages plus its own stage when that stage finished, and only the copied ones when it failed;
  - a resumed old run that finished later wins;
  - a renamed or moved stage gives the refusal that names it;
  - the "run first" stage; the first stage has no source;
  - the warning lines (§2.2 and §2.2a); ties.
- The `runstate.py` helpers `holds`, `made_at` and `made_files`.
- Staleness:
  - a newer successful Stage run of an earlier stage makes an Output stale;
  - a stage run in the source chain does not;
  - a newer full run does not, and a full run that failed later does not (D9);
  - a failed Stage run does not;
  - the fallback to the last finished stage;
  - a deleted T ends it; a renamed stage does not make it.
- Output resolution:
  - a stage run that made the file wins, and one that only copied it does not;
  - a newer agent run wins;
  - the placeholder rule as today;
  - an Output is never `missing`;
  - an `agent.json` that holds `"pin": "<run>"` reads with no error and does not change the resolution (C21), and the next settings write drops the key.
- `CopyRunFiles`:
  - the same relative paths;
  - a link, a special file and a path outside the source folder are refused;
  - the limits;
  - logged, not captured, not undoable;
  - the run index refreshed.
- `_not_declared`: three kinds, the copies not listed.
- The `RunState` validator.
- Save a copy:
  - the name helper: stamp, `-2`, `-3`, a stem cut to 255 characters and to 255 bytes with multibyte text, no suffix, two dots;
  - `assert_copy_source`: allowed are `files/**`, `agents/**` (with `runs/**` and the records) and `environment/**`; refused are `canvas.json`, `history/**`, `assistant/**` with the memory, a root file, a temp name and `..`;
  - the stamp validator.

**Store and command tests** (`test_save_copy.py`):
- the copy holds the same bytes (also for a binary file);
- the name; a second copy with the same stamp gets `-2`; a taken name with a different case counts;
- a link at the source and a link at a folder of the path are refused; a FIFO is refused;
- over 100 MiB is refused (with a patched limit); a missing `files/` is refused;
- the history entry has the user as author and the summary; Undo removes the copy and Redo puts it back;
- a Delete of the source run leaves the copy;
- `not_on_canvas` lists the copy;
- the watcher records no second entry.

**Removal tests (D7):**
- No `pin` in the `NodeView` and `OutputEntry` schemas (`openapi.json`).
- `POST /outputs/pin` answers 404 or 405.
- `_delete_run` writes no `agent.json`.
- `resolve_wiring` has one refusal for an Output with no file.
- The export writes `agent.json` with no `pin` key, also from a file that holds one.
- The import refuses a version 1 manifest with the version message, and refuses an `agent.json` that holds `pin` as an unknown field.
- The Assistant's `update_node` schema has no `pinned_run`, and `get_canvas` has no `pin`.

**Integration** (`test_stage_runs.py`; the real store, run manager, loop and scope gate):

1. **The main case.** A three-stage agent runs in full, then a Stage run of 20. Expected:
   - a new folder; only stage 20's model calls; the copies of 10's outputs;
   - the system message byte-equal to stage 20's in the full run;
   - the first message names the source and says "only this stage"; the header names the source;
   - `run.json` `kind: "stage"`;
   - the Output made by 20 resolves to the stage run;
   - the Output made by 30 stays on the full run and is stale, with the stage run in its note;
   - the Output made by 10 does not move and is not stale.
2. **The chain.** A Stage run of 30 takes the stage run of 20 as source, and the Output made by 30 is not stale any more. A Stage run of 40 (four stages) takes the full run and has the warning.
3. **A run that failed at 20** is the source of a Stage run of 20 when it is the newest.
4. **No source:** `upstream_not_produced` names the stage, and no run folder stays.
5. **Live runs:** `run_in_progress` in the two directions; a script run beside it is accepted.
6. **No model** and **an environment that is not ready** refuse as for Run.
7. **A deleted source file** gives a refusal that names it. Over the limit gives `copy_too_large`.
8. **Resume** of a failed stage run: the same folder, attempt 2, no new copy. A failed copy is done again on Resume.
9. **A Delete** of the stage run ends the staleness and writes no `agent.json`.
10. **The Assistant:** `start_run` with `stage`; a refusal is a tool error.
11. **Downstream:** agent B wired from a stale Output starts. Its header and `run.log` name the stale upstream.
12. **A crashing script** in a stage run is a tool result.
13. **Save a copy of an Output:** after a full run, `POST /copy` on the Output's run file. Then a second full run. The copy does not change, and the Output shows the new run.

**API:** the stage-run routes, the plan route's refusal shape, the copy route (its response `path`, 400 `copy_source`, 413 `file_too_large`), and `openapi.json` generated again.

**Frontend:**
- the stage-row Run icon (the disabled reasons, the call, the toast);
- `StageRun` (the source line, the refusal, the warnings);
- `OutputInfo` (the run line, the placeholder text, the stale sentence);
- the stale badge and its title; the Output row with no 📌;
- `OutputsEditor` with no pin column;
- the Runs panel badge and Resume on a stage run; the Console label;
- the `runStore` default filter; `stageOutputsOf`;
- `FileWindow`: the Save a copy button shows, is disabled when dirty, calls `api.saveCopy`, and shows the success toast with the path and the error toast.

**E2E (C18):** two steps added to the existing happy path:
1. after the run, press the Run icon of a stage row, then find the run with the `stage` badge in the Runs panel;
2. open the docked Output's file window, press Save a copy, find the toast, then find the copy in the Files panel under `files/`, marked "Not on canvas".

No new spec file.

## What is left to the builder

- The module split. The intent: the pure helpers in `store/runstate.py`, the pure planner in `runtime/stage_run.py`, `start_stage` and `_drive_stage` in `runtime/runs.py`, `CopyRunFiles` in `store/commands/runs.py`, `SaveCopy` and the name helper in `store/commands/files.py`, `assert_copy_source` in `store/paths.py`, the copy route in `api/files.py`.
- A streaming copy primitive on `Tx`. `SaveCopy` can use it too, but 100 MiB in memory is the import's rule today.
- The exact HTTP status of a successful start (follow `start_run`).
- The exact shape of `SavedCopy` (a new model that extends `MutationResponse` with `path`, or a field on `MutationResponse`).
- The wording beyond the examples, in ASD-STE100.
- The badge token (warning tone) from the design system.
- `openapi.json` and `npm run gen:api`.
- Housekeeping:
  - `architecture.md` (also every pin part, see §D7);
  - `.claude/CLAUDE.md` (the status, the removal of pins, Save a copy);
  - `USER-GUIDE.md`: a short "Run one stage" part; a short "Keep a version of a file" part (Save a copy, and how to wire a copy as an Input); the upgrade note "An export made before this version does not import; export the project again. An agent.json can still hold a pin key; it does nothing, and the next change of the agent's settings removes it.";
  - TASK-069 and BUG-045 moved to done.

## Risks

- A stage that needs an undeclared file of an earlier stage does not get it (C6). The context lists what was copied. The agent can `fail_stage` and name the file. The house style already says to declare each result.
- The copy takes the source file as it is now (§3).
- Disk use: each Stage run duplicates the earlier results, and the limits stop a very large copy. Each Save a copy adds a file to `files/`. The user deletes the copies that are no longer necessary, and Undo removes the newest.
- Two time keys: the source uses stage finish times, and the order of Outputs stays `created_at` (C11). They are different only for a resumed old run.
- Stale-mark noise: a Stage run of stage 10 marks each later Output stale. That is true, and the tooltip tells how to clear it.
- The cost of the read: one pass over the agent's run index for each Output. The index is already in memory.
- **Without pins**, a downstream agent always gets the newest Output through a chain edge. A user who wants a fixed version must save a copy and wire it as an Input. The USER-GUIDE says so. A failed run's file never shows on an Output.
- **A local stamp** comes from the browser's clock, so two browsers in different time zones give different names (C26, Q1); the form is checked, the value is trusted.
- **Save a copy reads and writes up to 100 MiB under the project lock**, as an import does today. The other commands of the project wait for that time.
- **An older export** does not import (C22). Before production, with one user who can export again, this is acceptable.

## SPEC sections to amend (CR-019)

- **S1 §2 "Outputs"**:
  - an Output follows the newest successful agent run, or the newest successful stage run whose stage made that file (a copy does not count);
  - there is no pin; a template entry has a name and a description;
  - a failed run's file never shows on an Output;
  - the stale state: the definition, derived at read time, never stored, only after a successful Stage run (D9), the badge and its sentence.
- **S2 §2 "Stage outputs"**: a stage row shows the declared outputs of the newest workflow run that ran that stage.
- **S3 §3**:
  - `run.json` `kind` is `agent`, `script` or `stage`; the `stage_run` record; the header of a stage run's report; the `[copy]` and `[warn]` lines in `run.log`;
  - `agent.json` Output entries `{name, description}`;
  - the export: "Every Output pin is `null` in an export …" goes.
- **S4 §4**:
  - the Run icon on each stage row; "Run this stage" and the source line in the stage inspector;
  - the stale badge on Output rows; the Output's inspector line;
  - the `stage` badge in the Runs panel, the inspector run list and the Console picker; Resume on agent and stage runs; the status line of a stage run;
  - **file windows: Save a copy** (the name form with the browser's local stamp and `-2`, the limit, disabled while unsaved, the toast, the copy in `files/` "Not on canvas", undoable).
- **S5 §5**:
  - a new part "Stage runs": only that stage runs; the source rule; the copy of the declared results; the refusals and the "run first" message; the warnings; the first stage; Resume, Cancel and Delete; one live workflow run per agent;
  - "Every object that can run has a Run action": three objects (agent, stage, script). Remove "A stage run … is future work" and keep the chain run;
  - "A finished run and a script run cannot be resumed" stays, and a failed stage run can be resumed;
  - Run lifecycle step 1 "(each Output resolved through its pin)" and step 5 "resolve through their pin policy" become "(resolved as §2 says)";
  - "Script runs": "Outputs follow the latest successful **agent** run, or their pin; a pin to a script run is refused" becomes "Outputs follow the rule of §2; a script run is never a candidate".
- **S6 §5 "The agent loop"**: the first user message of a stage run says that it is a stage run and names the source. The system message does not change.
- **S7 §6**: `start_run` takes an optional `stage`.
- **S8 §7**:
  - the copy of a stage run is a record of the run, and it cannot be undone;
  - item 7: "Adding, removing or pinning an Output" becomes "Adding or removing an Output";
  - a Save a copy is a user edit, one entry, and it can be undone.
- **S9 §11**:
  - the stage-run copy limits (256 MiB a file, 1 GiB in all); links and special files refused; only paths in the source run folder copied;
  - the Save a copy sources (`files/`, `agents/`, `environment/`; never store-owned, never `assistant/`, never a link) and its 100 MiB limit;
  - the project import: "A pin that is not null" goes; the manifest is version 2.
- **S10 §12**:
  - a stale Output is a state, not an error;
  - "an Output whose pinned run or file is gone renders as missing" goes: an Output is a file or a placeholder;
  - the new codes `copy_too_large` and `copy_source`.
- **S11 §13**: the stage-run tests with the fake LLM; the Save a copy tests; the two e2e steps.
- **S12 §16**: remove the Stage run from the "Stage run and chain run" item.
- **S13 the CR-005 list at the top of the SPEC**: "Output pinning (§2);" goes.

## Calls made (for the user to check)

The calls have new numbers in this revision. The old C1–C10 keep their numbers. The old C11 (a pin to a stage run) and C13 (a pinned Output is never stale) are removed by D7. The old C12, C14, C15, C16, C17, C18, C19, C20, C21 and C22 are now C11, C12, C13, C14, C15, C16, C17, C18, C19 and C20. C21–C29 are new.

The coordinator's calls (already told to the user):

- **C1** A Run icon on each stage row, and "Run this stage" in the stage inspector.
- **C2** A new run folder; the earlier results are copied into it; the report names the source run.
- **C3** The agent's model, budgets and rails; kind `stage` in the Runs panel and the Console; a script run beside it is accepted, as for Run.
- **C4** Refused while another workflow run of that agent is live.
- **C5** An Output follows the newest successful run whose stage made the file; copies do not count. (The words "a pin wins" go, D7.)

The architect's calls:

- **C6** "The outputs the stage needs" are the files that the earlier stages declared through `finish_stage`. Undeclared files and the workspace are not copied.
- **C7** One source run: the newest that holds each earlier stage, by the finish time of the last earlier stage. Failed, cancelled and interrupted runs count. Stage runs count. Script runs do not.
- **C8** A newer result of an earlier stage that no run carries forward gives a warning, not a refusal.
- **C9** The copy limits of a stage run are the export limits (256 MiB a file, 1 GiB in all), with the new code `copy_too_large`.
- **C10** The copy is the first step of the run's task. Resume does a copy again when it did not end.
- **C11** The order of the Output candidates stays `(created_at, run_id)`.
- **C12** No stale mark on downstream agents, edges or stage rows. A downstream run is not refused, and its report and `run.log` name the stale upstream.
- **C13** When no stage declared an Output's file, the stage that made it is the run's last finished stage.
- **C14** A failed stage run can be resumed.
- **C15** A read-only plan route for the inspector. The stage row does not call it.
- **C16** The Assistant gets an optional `stage` on `start_run`, not a new tool.
- **C17** BUG-045 is fixed with controls that are disabled until the settings load, with an error and Try again, and a store guard.
- **C18** Two steps added to the existing Playwright happy path: a stage run, and Save a copy.
- **C19** (after the builder check) A stage run "made" a file when its own stage declared it through `finish_stage`. This is the same rule as M in §7. It lets a stage that overwrites a copied file move that Output (D4).
- **C20** (after the builder check) A needed stage that declared no file in the source run gives a warning at the start, not a refusal.
- **C21** An `agent.json` that still holds a `pin` key: the read ignores it (pydantic's default), and the next write of that file drops it. No migration code, no refusal.
- **C22** The export format version becomes 2. A version 1 export is refused at the manifest with the existing message. The user exports again after the upgrade.
- **C23** An Output's status is `ok` or `placeholder` only. `missing` stays for the other node types.
- **C24** Save a copy is a new store command `SaveCopy`, not `ImportFiles`. The handler chooses the name under the project lock, in the `-2` form. One shared helper cuts names for the import and the copy.
- **C25** The sources of a copy: each regular file under `files/`, `agents/` (with `runs/` and its records) and `environment/`. Never a store-owned file, never `assistant/`, never a link or a special file. At most 100 MiB (the limit of one imported file). A refused source gives the new code `copy_source`.
- **C26** The stamp in the copy's name is the browser's local time (the user's answer Q1): the browser sends `stamp`, the server checks only its form.
- **C27** The button is an icon button in the file window's title bar, before "VS Code", in each file window. It is disabled while the window has unsaved changes. The route is `POST /projects/{p}/copy`, beside `/move`. No button in the Files panel menu in this pass.
- **C28** The Assistant gets no tool for Save a copy. It can make a text copy with `write_file`.
- **C29** The copy belongs to the user: one history entry that can be undone. A Delete of the source run, or a new run, does not change it.

## Open questions only the user can answer

- **Q1 (C26) — answered 2026-10-25: the browser's local time.** Which clock gives the time in a copy's name? UTC is the app's one clock, but at 14:32 in Bucharest it gives `report-2026-10-25-1232.md`. The other choice: the browser sends its local time, and the server checks only the form. This adds one field to the request.
