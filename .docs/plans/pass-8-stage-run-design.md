# Pass 8 — Stage run (TASK-069) and BUG-045: design

Status: draft for the user's review, 2026-10-25. The user's decisions of
2026-10-25 are D1–D6. The calls that the coordinator already gave to the
user are C1–C5. All other choices are the architect's calls (C6 and
higher). Next steps: the user reviews the design and the SPEC deltas as
CR-019, then a plan, then the build (TASK-069, BUG-045).

Governing SPEC sections: §2 "Outputs" and "Stage outputs"; §3 `run.json`,
`run-report.md` and `run.log`; §4 the agent node, the inspector, the Runs
panel and the Console; §5 "Run lifecycle", "The agent loop (per stage)",
"Every object that can run has a Run action" and "Script runs"; §6 the run
tools; §7 (a run's files are records); §11 the scope gate and the rails;
§12 (the canvas never lies); §16 "Stage run and chain run".

## Intent

Today the only way to run a stage again is a full run, or a Resume of a
run that failed at that stage. A full run spends tokens on every earlier
stage. A Resume continues into the later stages.

A **Stage run** runs one stage of an agent's workflow, and only that
stage. It is for three uses: after the user changes that stage's
`rules.md`; after a run failed at that stage; when the user tests a
workflow. The earlier stages' results come from an earlier run. The user
does not choose that run.

## The user's decisions (2026-10-25)

- **D1** A button runs one stage alone. The stages after it do not run.
- **D2** The earlier stages' outputs come from "the last run in which
  those stages finished". The user does not choose the source run.
- **D3** If no run has the outputs that the stage needs, the stage does
  not run. The message names the stage that must run first.
- **D4** When a Stage run succeeds, the Outputs that this stage makes show
  its new files. The Outputs of the other stages do not change.
- **D5** (the coordinator's calls, accepted) The button and the inspector
  entry. A new run folder with copies, and a report that names the source.
  The agent's model, budgets and rails. A run kind `stage`. Refused while a
  run of the agent is live. An Output resolves to the newest successful run
  whose stage made the file. Copies do not count. A pin wins.
- **D6** "We can mark downstream output as stale." After a successful
  Stage run of stage N, the Outputs that later stages made from the old
  results of N show as stale. They stay stale until a run makes them again.

## Goals

1. One stage runs in a new run folder. It reads the earlier stages'
   results as it reads them in a full run.
2. The inputs of a Stage run are consistent: all the earlier results come
   from one line of work, never from a mix that no run saw together.
3. No fabricated input. A missing prerequisite stops the start and names
   what must run first.
4. Outputs and staleness are derived when the canvas is read, from the
   `run.json` files. No marker is stored.
5. One write path. The copy is a project-store command, authored by the
   run, and it cannot be undone.
6. The same engine: `_drive`, `_run_stage`, the loop, the scope gate,
   masking, compaction, budgets, Resume, Cancel and Delete as they are.
7. The human and the Assistant start a Stage run through the same path.
8. Tests use the fake LLM only. No test spends tokens.

## Non-goals

- The user does not choose the source run (D2).
- No "run from this stage to the end". No chain run (TASK-070).
- No copy of files that the earlier stages did not declare through
  `finish_stage`. No copy of the workspace: it is shared and persists, so
  the stage sees it as it is now.
- No stale mark on stage rows, on chain edges or on downstream agent nodes
  (C14).
- No new WebSocket event type.
- No change to full runs, script runs, masking, compaction or the loop.
- No change to the order of unpinned Outputs for agent runs (C12).

## Anti-goals (a failure even if it works)

- A Stage run that starts with an upstream file that does not exist, or
  that it invented.
- Inputs mixed from two lines of work without a word about it (stage 10
  from one run and stage 20 from an older run made from a different
  stage 10).
- A Stage run that moves an Output that its stage did not make.
- A copy that follows a link, or reads outside the source run folder.
- A second disk writer (the runtime copies files itself, not through the
  store).
- A stale mark stored in a file, where it can become false.
- A refused start that leaves a run folder.

## Constraints

- The project store is the only disk writer; the runtime asks it for a
  copy.
- A run's files are records, authored `agent_run`, and they cannot be
  undone (SPEC §7).
- The scope gate does not change. The copies are in the run folder, which
  the stage can read and write.
- The system message stays fixed for one agent and one stage (8D R1). The
  facts particular to a Stage run go in the first user message.
- `run.json` holds numbers, short codes and paths only; never a key.
- "Name what must run first" (rules.md, SPEC §5).
- No legacy: `RunKind` gets a third value, and every consumer is updated.

## What exists today (read in the code)

- **How a normal run gives earlier results to a later stage.** `_drive`
  keeps `produced`, the paths that each finished stage declared through
  `finish_stage` (`StageState.outputs`, project-relative, inside the run
  folder). Each stage gets `produced` as `Manifest.prior_outputs` ("Produced
  by earlier stages of this run"). The stage can also read the whole run
  folder (`run_files`, at most 50 entries). Resume starts from the first
  unfinished stage and rebuilds `produced` from the stages before it.
- **Output resolution** (`store.py` `_output_view`). With a pin: the file
  `runs/<pin>/<name>` (`ok` or `missing`). Without a pin: the newest
  `kind == "agent"`, `status == "finished"` run by `created_at`; `ok` when
  that run holds `<name>` at its folder root, else `placeholder`. It never
  falls back to an older run.
- **The pin** (`commands/agents.py`): it must name a file in the run, and
  the run must be `kind == "agent"`.
- **One live agent run per agent**: `active_run_for` and `_starting`.
  Script runs run beside it.
- **The frontend.** `runStore` filters default to `kind: 'agent'`; the
  agent card, the stage rows (`stageOutputsOf(stage, latestRun)`), the run
  list, the pin candidates and the edge animation use that filter. The Run
  button is in `inspector/AgentSettings.tsx`; the agent node has no Run
  button today.
- **The Assistant** has `start_run(agent)`, `resume_run`, `wait_for_run`,
  `get_run_status` and `run_script`.

## The design

### 1. Terms

- **Workflow run**: a run of kind `agent` or `stage` (it uses the model). A
  script run is not a workflow run.
- **Needed stages** of stage N: the stage folders before N in the
  **current** workflow (`ProjectStore.stage_folders`, by number prefix),
  matched by their full folder name.
- **The stage results of stage k in run R**: the paths that k declared
  through `finish_stage` (what `prior_outputs` carries today). **Only these
  are copied (C6).** Undeclared files have no stage; in a finished run the
  folder also holds the files of stage N and later, and a copy of those
  would show the stage its own old work.
- **R holds stage k**: R is an agent run and its stage k is `finished`; or
  R is a stage run and k is one of its copied stages (and its copy ended),
  or k is its own stage and that stage finished. A live run holds nothing.
  A run of any terminal status counts (`finished`, `failed`, `cancelled`,
  `interrupted`), so a run that failed at stage N is a good source for N.
- **made_at(R, k)**: the `finished_at` of stage k in R; for a copied stage,
  the `finished_at` that the copy record carries (when it finished in the
  run that made it).

### 2. The source rule: one run, the newest

**Rule (C7).** The source of a Stage run of stage N is **one** run: the
workflow run of this agent that holds **every** needed stage and has the
greatest `made_at(R, last needed stage)`; a tie goes to the newest
`(created_at, run_id)`. The first stage has no needed stage and no source
(§6).

**Why one run.** Each stage's results were made from the stages before it
in the same run. Results taken stage by stage can put stage 10 from run A
beside a stage 20 made from a different stage 10 in run B; no run ever saw
those inputs together. One run keeps the inputs consistent.

**Why the finish time.** The user said "the last run in which those stages
finished". A resumed old run can finish a stage after a newer run started.
Inside one run, a later stage always finishes after an earlier one, so the
last needed stage's time is the newest of all needed stages.

**Script runs are never a source** (no stages). **Stage runs are sources**:
a stage run of N holds the stages before N (copied) and N (made).

**Stage N+1 after a Stage run T of N.** A Stage run of N+1 needs 1..N; T
holds them and T's N is the newest, so T is the source: stage N+1 uses T's
new N files and T's copies, the same files N used. A Stage run of N+2 needs
1..N+1; T does not hold N+1, so the source is the newest run that holds
1..N+1 (for example the old full run R) — consistent, but its N+1 was made
from the old N, so the start **warns** (§2.2). To carry T's change forward,
the user runs stage N+1 (source T) and then N+2; a full run also does it.

**2.1 The refusal when no run holds the needed stages.** Code
`upstream_not_produced` (409). Find the longest first part of the needed
stages that one run holds; the first stage after it must run first.

- No run holds the first needed stage: "Stage 30-report needs the results
  of 10-extract and 20-classify. No run has finished 10-extract. Run the
  agent, or run stage 10-extract first."
- Otherwise: "Stage 30-report needs the results of 10-extract to
  20-classify. No run has finished all of them. Run stage 20-classify first
  (it uses run <S> for 10-extract), or run the agent."
- A stage renamed or reordered since the last run has a new folder name, so
  no run holds it; the message adds: "A stage that was renamed or moved
  counts as a new stage."

**2.2 The warnings (C8: warn, do not refuse).** For each needed stage k: if
another run holds k with a greater made_at than the source has for k, the
start goes on, and the report, the plan view (§9) and `run.log` get one
line, naming the newest such run: "Run <U> has newer results of 10-extract
(finished <time>). This stage run does not use them: no run has the stages
after them, up to 20-classify. To use them, run stage 20-classify first,
then this stage."

**2.2a The empty-stage warning (C22).** When a needed stage declared no
file in the source run, the start goes on with one more warning line:
"Stage 10-extract declared no result in run <S>, so nothing of it was
copied. If this stage needs a file of it, run stage 10-extract again and
declare the file in finish_stage."

**2.3 The source files** (checked at the start, and again by the copy):

- Each declared path must be a regular file inside the source run folder; a
  link or a special file is refused.
- A missing file stops the start with `upstream_not_produced`: "Run <S>
  declared <path> for stage 10-extract, but the file is gone or is not a
  regular file. Run stage 10-extract again, or delete run <S>." No silent
  fallback to an older run, no repair.
- **Limits (C9):** at most 256 MiB a file and 1 GiB in all (the export
  limits, CR-017). Above them: new code `copy_too_large` (413), "The
  results to copy are <size>, more than 1 GiB. Run the agent instead." A
  path declared by two stages is copied once.

### 3. The copy (C2, C10)

- A new store command, `CopyRunFiles {project, agent, run_id, source_run,
  paths}`, in `store/commands/runs.py`, in `NEVER_UNDOABLE`, authored
  `agent_run/<run-id>`.
- The handler validates both run ids; for each path it checks that the path
  is under the source run folder (`resolve_in_project`, then the prefix
  check), opens the file without following links, checks it is a regular
  file, applies the limits, and writes the same relative path under the new
  run folder. A streaming copy primitive on `Tx` is left to the builder (it
  must not read 256 MiB into memory at once).
- A copy, not a link: the scope gate refuses links, and a hard link would
  let the stage change the source run's record.
- **Where it happens:** the first step of the run's task, after `start`
  returns, so a large copy does not hold the HTTP request. `run.log` gets
  `[copy] 3 files, 12.4 MB from run <S> (10-extract, 20-classify)`.
- **A failed copy** (disk full, a file gone in the meantime) ends the run
  `failed`; the stage stays `pending`; the reason names the file;
  `stage_run.copy_done` stays false.
- **Resume repeats a copy that did not end**, with the same recorded
  source, checked again. When the source is gone, Resume refuses: "Run <S>
  is gone. Start a new stage run."
- **History:** one logged entry that cannot be undone, as for
  `CreateRunFolder`. A Delete of the Stage run removes the copies with it.
- **Known limit:** the copy takes the file as it is **now** in the source
  folder; if a later stage of the source run changed an earlier stage's
  declared file, the copy holds the changed content. The report lists each
  copied path.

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
    warnings: list[str] = []   # the lines of §2.2, redacted
```

- `RunState.stage_run: StageRunRecord | None`, set on a stage run only; a
  validator: `kind == "stage"` exactly when `stage_run` is set.
- `RunState.stages` holds **one** `StageState` (the stage that runs), so
  the code that iterates stages (the spend, the timeline, the resume index,
  `interrupted`, `_finish`) works unchanged; `_drive` stops after that one
  stage with no new branch. The copied stages are not stage states (no
  attempts, no spend).
- **made_in through a chain:** when the source S is itself a stage run, a
  stage that S copied keeps S's `made_in` and `finished_at`, so the record
  always names the run in which the work was really done, also after S is
  deleted.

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
Warning: <the lines of §2.2, if any>
```

The copied list names at most 50 paths and says when it is cut. For the
first stage: "No earlier stage: no source run. Only the wired inputs."
Then the stage's normal `## Stage 20 — <date>` sections follow.

**The stage context** (`runtime/context.py`): the system message does not
change (it says "stage 2 of 3", from `position` and `total`, the same text
as stage 20 of a full run, sharing its cache prefix). The first user
message gets one line after the run folder line: "This is a stage run: only
this stage runs, and the later stages do not run in this run. The results
of the earlier stages were copied from run <S> into your run folder." The
prior-outputs section is titled "Produced by earlier stages (copied from run
<S>)" and lists the copied paths. `Manifest` gets `prior_source: str | None`
and `stage_run: bool`. `_drive` builds `produced` from `stage_run.copied`
and the stages before `from_index`, with the position from the record.

### 5. Output resolution, exactly (D4, C5)

For each template entry `name` of agent A:

1. **Pinned** (`pin = P`): as today; a pin wins.
2. **Not pinned:** the candidates are every run of A with `status ==
   "finished"` that is an **agent run**, or a **stage run that made
   `name`** (its own stage declared `runs/<T>/<name>` through
   `finish_stage` — C21: "made" means declared by the stage itself, so a
   stage that overwrites a copied file and declares it made that file; a
   copied path that the stage did not declare was not made by it).
   **R** is the candidate with the newest `(created_at, run_id)` (C12). The
   status is `ok` when R holds `<name>`, else `placeholder`, as today.
3. **A pin to a stage run (C11)** is allowed only when that run made the
   file; a pin to a copy is refused (`invalid_name`): "Run <T> only copied
   <name> from run <S>. Pin run <S>, or the run that made it." A pin to a
   script run stays refused.

So a successful Stage run of N moves only the Outputs whose files N wrote;
a failed Stage run moves nothing; a newer successful full run moves every
Output, as today.

### 6. The first stage

No needed stage, no source, no copy, no warning: `source = None`,
`copy_done` true at the start. The stage reads the wired inputs, the
upstream Outputs and the workspace — like a full run that stops after
stage 10, but the kind is `stage`, so the later stages' Outputs do not move
and become stale (§7).

### 7. Stale Outputs (D6)

**Definition (computed when the canvas is read, never stored).** An Output
is stale when it is not pinned (C13), its status is `ok`, it resolves to
run R, and a **successful Stage run** T of stage N exists with N before M in
R's own stage order and `T's finished_at for N > made_at(R, N)`.

- **M** is the stage that made the file in R: in a stage run, its stage; in
  an agent run, the last stage of R whose declared outputs hold
  `runs/<R>/<name>`; when no stage declared it, R's last finished stage
  (C15, the cautious choice).
- **R's own stage order** is the copied stages, then `R.stages`. A Stage run
  whose stage is not in R's order (renamed) does not make the Output stale.

In words: the file was made from a version of stage N that is older than
the version that a Stage run made later.

**Staleness ends, with no record:** a newer successful full run (R becomes
it); a Resume that finishes a run; a Stage run of M whose source holds T's N;
a Delete of T.

**The view.** `NodeView` gets `stale: StaleNote | None` with `stage_run`
(T), `stage` (N), `made_by` (M), `run` (R) and `since` (T's finish time); the
newest such T is named.

**What the user sees:**

- The Output row of the agent node shows a "stale" badge (a word in the
  warning tone, not colour alone), titled: "Stale. Run <R> made this file in
  stage 30-report from the results of 20-classify of <date>. Stage run <T>
  made new results of 20-classify on <date>. To make this file again, run
  stage 30-report alone, or run the agent." The inspector's `OutputPin`
  shows the same sentence.
- **Downstream agents (C14):** an agent B wired from a stale Output is not
  marked, its edge is drawn as usual, and B's runs are not refused.
  `resolve_wiring` returns the stale upstream paths with their note; the run
  writes one `[warn]` line to `run.log` and one line in the report header:
  "Upstream Output report.md of agent A is stale: …". The Assistant sees
  `stale` in `get_canvas`.
- **A stale result as input to a later Stage run of the same agent:**
  allowed, with the warning of §2.2.

### 8. The run lifecycle

**`RunManager.start_stage(project, agent, stage, requested_by)`.** Checks,
cheap first, then the environment, then the checks again with no await
before the claim (as `start` does):

1. `backend_stopping`; a live sync (`environment_not_ready`).
2. The agent exists; the stage is a folder of the current workflow
   (`not_found`: "Agent 'a' has no stage '25-x'").
3. The agent's model is set (`model_not_configured`) and in the registry.
4. The wiring (`resolve_wiring`), as for Run.
5. **A live workflow run of this agent** (`run_in_progress`). A live script
   run does not refuse it (C3).
6. The source rule (§2), the source files and the limits (§2.3).
7. `ensure_ready` (the environment).

Then the manager mints the id, holds `_kinds[...] = "stage"` and
`_starting`, creates the run folder, writes the header, persists `run.json`
(`running`), and spawns a task that does the copy (§3), then `_drive(state,
wiring, author, 0)`.

**One live workflow run per agent (C3):** `active_run_for` and `_resumable`
count `agent` and `stage` runs.

**Resume (C16): allowed** for a failed, cancelled or interrupted stage run
(same folder, attempt 2, the resume facts); it repeats the copy only when
`copy_done` is false. "A finished run and a script run cannot be resumed"
stays.

**Cancel, Delete and the backend stop** work as for any run. A Delete of a
stage run removes its copies, unpins every pin to it, and ends the
staleness that came from it. A Delete of a source run is allowed; the stage
runs that name it keep its id as text.

**The project status:** `run_kind` gets `"stage"`; for a stage run,
`stage_index` and `stage_count` come from `position` and `total` ("Running ·
stage 20 (2 of 3)").

**Not declared** (`_not_declared`, `_latest_run_ids`): the latest run of each
of the three kinds; the copied paths of a stage run are left out.

### 9. The API and the events

- `POST /api/projects/{p}/agents/{a}/stage-runs`, body `{stage: str}` (the
  folder name, at most 255 characters), returns a `RunView` with `kind:
  "stage"` and `stage_run` (the same shape as `script-runs`).
- `GET /api/projects/{p}/agents/{a}/stage-runs/plan?stage=<folder>` returns
  a `StageRunPlan`: `{stage, position, total, source, stages: [{folder,
  made_in, finished_at, files}], files, bytes, warnings, refusal: {code,
  message} | null}`. It runs the same synchronous checks as the start
  (steps 1–6, no claim, no environment check, no write). One function
  serves both (C17: a read-only preview for the inspector).
- **Events:** no new type. `run.changed` carries the stage run;
  `canvas.changed` comes at the run's end and refreshes the Outputs and
  their stale notes; `file.changed` for each copy; `project.status` as
  today.
- `backend/openapi.json` and `npm run gen:api`. The new code
  `copy_too_large` (413) in `main.py`'s `_STATUS_FOR_CODE`.

### 10. The Assistant (C18)

- `start_run` gets an optional `stage`: "The folder of one stage, for
  example 20-classify. With it, only that stage runs, in a new run folder,
  from the results of the earlier stages of the newest run that has them.
  The later stages do not run, and the Outputs that they made show as
  stale." It calls `RunManager.start_stage`; refusals come back as tool
  errors with the same messages. No new tool (the toolset stays at 18).
- `run_summary` adds `kind` and, for a stage run, the stage, the source and
  the warnings.
- The prompt gets two sentences: when to use a stage run (after a change to
  one stage's rules, or a failure at that stage), and that the Outputs of
  later stages are stale until a run makes them again.

### 11. The frontend

- **The stage row** (`canvas/nodes/AgentNode.tsx`): a small Run icon
  (lucide `Play`), first in `wf-row-actions`, `aria-label` "Run stage
  20-classify alone"; disabled, with the reason in its title, when the agent
  has no model or a workflow run of the agent is live. A press calls
  `api.startStageRun`; a refusal shows as a toast with the server's message.
  The row does not call the plan route.
- **The stage inspector** (`inspector/Inspector.tsx`, a new
  `inspector/StageRun.tsx`): a "Run this stage" button and one line from the
  plan route ("Uses the results of 10-extract from run <S> (finished
  <when>)", "First stage: uses only the wired inputs", or the refusal text),
  plus the warnings; it fetches the plan again on a `run.changed` event for
  this agent.
- **`runStore`:** the default `RunFilter` becomes the workflow kinds
  (`agent` and `stage`).
- **`stageOutputsOf`:** a stage row shows the declared outputs of the newest
  workflow run whose `stages` include that folder.
- **The Output row:** the stale badge and its title.
- **The Runs panel** and the inspector run list: a `stage 20-classify`
  badge beside the `script` badge; a detail line "Source: run <S>" (or "No
  earlier stage"); the timeline shows one stage; `canResume` accepts `agent`
  and `stage`.
- **The Console:** the picker label `<agent> · stage 20-classify · <when> ·
  <status>`; the `[copy]` and `[warn]` lines show as events.

## BUG-045: Settings controls act before the user's settings have loaded

**Context.** `AppearanceSection` reads `settings?.appearance ??
DEFAULT_APPEARANCE`; `patch` sends the whole `appearance` object, and the
server replaces it. While `userStore.load` has not ended, `settings` is
`null`, so a choice made then is built on the defaults, and the user's
earlier theme or text size goes back to the default on the server. The same
happens when the load **failed** (`loaded` true, `settings` null, the
controls live and showing defaults). The `assistant_model` patches change
one field (merged by the server), so nothing is lost, but before the load
they show "Not chosen", which is not true.

**Recommendation: A (C19) — disable until loaded.**

1. `store/userStore.ts`: add `loadError: string | null` (set on a failed
   load, cleared on a success; `loaded` keeps its meaning). `patch` returns
   at once when `settings === null`, with a toast "Your settings have not
   loaded yet." — one guard behind every control.
2. A selector hook `useUserSettingsReady()` returns `{ready: settings !==
   null, loading: !loaded, error: loadError}`.
3. `settings/AppearanceSection.tsx`: while not ready, `SegmentedControl`
   (give it a `disabled` prop) and the swatches are disabled, with the note
   "Loading your settings…"; on an error, "Your settings could not be
   loaded: <error>." and a "Try again" button that calls `load`.
4. `settings/AssistantSection.tsx`, `assistant/ModelPicker.tsx` and the
   setup screen's Assistant-model step: the `select` is disabled until
   ready.
5. `projects/ProjectPicker.tsx` already gates the pins on `settings !==
   null`.

**Tests:** `userStore.test.ts` (a patch before the load sends nothing and
shows the toast; a failed load sets `loadError`, a later good load clears
it); `AppearanceSection.test.tsx` (disabled before the load, a click sends
nothing; after the load a choice sends the saved values plus the change; a
failed load shows the error and Try again); a `ModelPicker` test (disabled
before the load). The e2e appearance spec can keep its wait.

**Spec deltas:** none. The loss of an appearance choice across two tabs (a
server-side field merge) is a different defect, not in BUG-045.

## Tests (fake LLM and mock server only; no test spends tokens)

**Unit (pure):** the source planner (`runtime/stage_run.py`): the newest run
by the last needed stage's finish time; failed, cancelled, interrupted runs
count; live and script runs never count; a stage run holds its copied
stages plus its own when it finished, only the copied ones when it failed; a
resumed old run that finished later wins; a renamed or reordered stage gives
the refusal that names it; the "run first" stage; the first stage has no
source; the warning lines; ties. The `runstate.py` helpers `holds`,
`made_at`, `made_files`. Staleness (a newer successful Stage run of an
earlier stage makes it stale; a stage run in the source chain does not; a
newer full run does not; a pinned Output never; a failed Stage run does
not; the fallback to the last finished stage; a deleted T ends it; a
renamed stage does not). Output resolution (a stage run that made the file
wins; one that only copied it does not; a newer agent run wins; the
placeholder rule unchanged). The pin rule. `CopyRunFiles` (same relative
paths; a link, a special file and a path outside the source folder refused;
the limits; logged, not captured, not undoable; the run index refreshed).
`_not_declared` (three kinds, copies left out). The `RunState` validator.

**Integration** (`test_stage_runs.py`; the real store, run manager, loop
and scope gate):

1. **The main case.** A three-stage agent runs in full, then a Stage run of
   20: a new folder; only stage 20's model calls; the copies of 10's
   outputs; the system message byte-equal to stage 20's in the full run; the
   first message names the source and says "only this stage"; the header
   names the source; `run.json` `kind: "stage"`; the Output made by 20
   resolves to the stage run; the Output made by 30 stays on the full run,
   stale, `stale_by` the stage run; the Output made by 10 does not move and
   is not stale.
2. **The chain.** A Stage run of 30 takes the stage run of 20 as source, and
   the Output made by 30 is not stale any more. A Stage run of 40 (four
   stages) takes the full run and has the warning.
3. **A run that failed at 20** is the source of a Stage run of 20 when it is
   the newest.
4. **No source:** `upstream_not_produced` names the stage; no run folder is
   left.
5. **Live runs:** `run_in_progress` both ways; a script run beside it is
   accepted.
6. **No model** and **an environment not ready** refuse as for Run.
7. **A deleted source file** gives a refusal that names it; over the limit
   gives `copy_too_large`.
8. **Resume** of a failed stage run: same folder, attempt 2, no new copy; a
   failed copy is done again on Resume.
9. **A Delete** of the stage run ends the staleness and clears a pin to it.
10. **The Assistant:** `start_run` with `stage`; a refusal is a tool error.
11. **Downstream:** agent B wired from a stale Output starts; its header and
    `run.log` name the stale upstream.
12. **A crashing script** inside a stage run is a tool result.

**API:** the two routes and the plan route's refusal shape; `openapi.json`
regenerated.

**Frontend:** the stage-row Run icon (disabled reasons, the call, the
toast); `StageRun` (the source line, the refusal, the warnings); the stale
badge and its title; the Runs panel badge and Resume on a stage run; the
Console label; the `runStore` default filter; `stageOutputsOf`.

**E2E (C20):** one step added to the existing happy path: after the run,
press the Run icon of a stage row, then see the run with the `stage` badge
in the Runs panel. No new spec file.

## What is left to the builder

- The module split. Intent: the pure helpers in `store/runstate.py`, the
  pure planner in `runtime/stage_run.py`, `start_stage` and `_drive_stage`
  in `runtime/runs.py`, `CopyRunFiles` in `store/commands/runs.py`.
- A streaming copy primitive on `Tx`.
- The exact HTTP status of a successful start (follow `start_run`).
- The wording beyond the examples, in ASD-STE100.
- The badge token (warning tone) from the design system.
- `openapi.json` and `npm run gen:api`.
- Housekeeping: `architecture.md`, `.claude/CLAUDE.md`, `USER-GUIDE.md` (a
  short "Run one stage" part), TASK-069 and BUG-045 moved to done.

## Risks

- A stage that depends on an undeclared file of an earlier stage does not
  get it (C6). The context lists what was copied; the agent can
  `fail_stage` and name the file; the house style already says to declare
  every result.
- The copy takes the source file as it is now (§3).
- Disk use: each Stage run duplicates the earlier results; the limits stop
  a very large copy.
- Two time keys: the source uses stage finish times; the order of unpinned
  Outputs stays `created_at` (C12). They differ only for a resumed old run.
- Stale-mark noise: a Stage run of stage 10 marks every later Output stale.
  That is true, and the tooltip says how to clear it.
- The cost of the read: one pass over the agent's run index for each
  Output; the index is already in memory.

## SPEC sections to amend (CR-019)

- **S1 §2 "Outputs"** — an unpinned Output follows the newest successful
  agent run, or the newest successful stage run whose stage made that file
  (a copy does not count); a pin wins; a pin to a stage run must name a file
  that it made; the stale state (definition, derived at read time, never
  stored, the badge and its sentence, a pinned Output not marked).
- **S2 §2 "Stage outputs"** — a stage row shows the declared outputs of the
  newest workflow run that ran that stage.
- **S3 §3** — `run.json` `kind` is `agent`, `script` or `stage`; the
  `stage_run` record; the header of a stage run's report; the `[copy]` and
  `[warn]` lines in `run.log`.
- **S4 §4** — the Run icon on each stage row; "Run this stage" and the
  source line in the stage inspector; the stale badge on Output rows; the
  `stage` badge in the Runs panel, the inspector run list and the Console
  picker; Resume on stage runs; the status line of a stage run.
- **S5 §5** — a new part "Stage runs" (only that stage runs; the source
  rule; the copy of the declared results; the refusals and the "run first"
  message; the warnings; the first stage; Resume, Cancel and Delete; one
  live workflow run per agent). "Every object that can run has a Run
  action": three objects (agent, stage, script); remove "A stage run … is
  future work" and keep the chain run. "A finished run and a script run
  cannot be resumed" stays, and a failed stage run can be resumed. "Script
  runs": "Outputs follow the latest successful agent run" becomes "… agent
  or stage run (§2)".
- **S6 §5 "The agent loop"** — a stage run's first user message says that
  it is a stage run and names the source; the system message does not
  change.
- **S7 §6** — `start_run` takes an optional `stage`.
- **S8 §7** — the copy is a record of the run; it cannot be undone.
- **S9 §11** — the copy limits (256 MiB a file, 1 GiB in all); links and
  special files refused; only paths inside the source run folder copied.
- **S10 §12** — a stale Output is a state, not an error; the new code
  `copy_too_large`.
- **S11 §13** — the stage-run tests with the fake LLM.
- **S12 §16** — remove the Stage run from the "Stage run and chain run"
  bullet.

## Calls made (for the user to check)

The coordinator's calls (already told to the user):

- **C1** A Run icon on each stage row, and "Run this stage" in the stage
  inspector.
- **C2** A new run folder; the earlier results are copied into it; the
  report names the source run.
- **C3** The agent's model, budgets and rails; kind `stage` in the Runs
  panel and the Console; a script run beside it is accepted, as for Run.
- **C4** Refused while another workflow run of that agent is live.
- **C5** An Output follows the newest successful run whose stage made the
  file; copies do not count; a pin wins.

The architect's calls:

- **C6** "The outputs the stage needs" are the files that the earlier
  stages declared through `finish_stage`; undeclared files and the
  workspace are not copied.
- **C7** One source run: the newest that holds every earlier stage, by the
  finish time of the last earlier stage; failed, cancelled and interrupted
  runs count; stage runs count; script runs do not.
- **C8** A newer result of an earlier stage that no run carries forward
  gives a warning, not a refusal.
- **C9** The copy limits are the export limits (256 MiB a file, 1 GiB in
  all), with the new code `copy_too_large`.
- **C10** The copy is the first step of the run's task; Resume repeats a
  copy that did not end.
- **C11** A pin to a stage run must name a file that it made.
- **C12** The order of unpinned Outputs stays `(created_at, run_id)`.
- **C13** A pinned Output is never marked stale.
- **C14** No stale mark on downstream agents, edges or stage rows; a
  downstream run is not refused, and its report and `run.log` name the
  stale upstream.
- **C15** When no stage declared an Output's file, the stage that made it
  counts as the run's last finished stage.
- **C16** A failed stage run can be resumed.
- **C17** A read-only plan route for the inspector; the stage row does not
  call it.
- **C18** The Assistant gets an optional `stage` on `start_run`, not a new
  tool.
- **C19** BUG-045 is fixed by disabling the controls until the settings
  load, with an error and Try again, and a store guard.
- **C20** One step added to the existing Playwright happy path.
- **C21** (after the builder check) A stage run "made" a file when its own
  stage declared it through `finish_stage`; this is the same rule as M in
  §7, and it lets a stage that overwrites a copied file move that Output
  (D4).
- **C22** (after the builder check) A needed stage that declared no file
  in the source run gives a warning at the start, not a refusal.

## Open questions only the user can answer

- **Q1 (C13)** Must a pinned Output be marked stale too? A pin is the
  user's choice of a version, so the design does not mark it.
- **Q2 (D6, C7)** Only a successful **Stage run** makes Outputs stale. A
  full run that finished stage 20 again and then failed at stage 30 does
  not make them stale, though its stage 20 results are newer, because no
  Output moved. Is that what the user wants, or must "a newer finished
  result of an earlier stage in any run" also mark them?
