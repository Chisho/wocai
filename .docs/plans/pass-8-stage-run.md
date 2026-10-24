# Pass 8 — Stage run, Output pins removed, Save a copy, BUG-045: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A **Stage run** runs one stage of an agent's workflow in a new run folder. It reads the earlier stages' results from copies of the newest run that has all of them (C7). The Outputs that this stage made move to it. The Outputs of later stages show as **stale** until a run makes them again (D6, D9). **Output pins go** from every place (D7): an Output always follows the newest successful run that made its file. **Save a copy** in each file window copies the file into `files/` as `<stem>-<YYYY-MM-DD-HHMM><ext>`, in the **browser's local time** (Q1). **BUG-045:** the Settings controls are disabled until the user's settings have loaded.

**Architecture:** A new pure planner, `runtime/stage_run.py`, chooses the source run, makes the refusals and the warnings, and checks the files and the limits. It does no I/O; the store gives it the run index and the file sizes. The records (`RunKind` `"stage"`, `StageRunRecord`, `CopiedStage`) and the pure helpers (`holds`, `made_at`, `made_files`, `stage_order`, `maker_of`, `declared_paths`, `stage_position`) live in `store/runstate.py`. A new pure module, `store/outputs.py`, resolves each Output and computes its `StaleNote` when the canvas is read; nothing is stored. A new store command, `CopyRunFiles`, copies the declared results into the new run folder with a streaming primitive on `Tx`, in a worker thread inside `apply` (P3), authored by the run, never undoable. `RunManager.start_stage` uses the same checks as `start`, then a task copies and calls `_drive` with no new branch: `state.stages` holds one stage. A second new command, `SaveCopy`, chooses the dated name under the project lock and writes into `files/`, authored by the user, undoable. The frontend gets a Run icon on each stage row, a stage inspector pane, a stale badge, an Output info pane, the `stage` badge in the Runs panel and the Console, and the Save a copy button. BUG-045 adds a load guard to `userStore`.

**Tech Stack:** Python 3.12, FastAPI, pydantic v2, pytest with the fake LLM (`backend/tests/fake_llm.py`, `phase_harness.py`) and the mock server (`mock_openai.py`); React + TypeScript, Zustand, Vitest, Playwright, `openapi-typescript` (`npm run gen:api`), lucide-react.

**Spec:** `.docs/plans/pass-8-stage-run-design.md`, approved 2026-10-25 with Q1: the copy name uses the **browser's local time**. The browser sends `stamp`; the server checks only its form and never uses its own clock for it. The design body still says "UTC, set by the server" in §D8 "The stamp", the route paragraph, C26, Risks and S4. **Q1 overrides those sentences; this plan follows Q1.** `Wocai/SPEC.md` as CR-019 amends it (S1–S13). Another agent writes the CR-019 text at the same time. This plan follows the approved design, not that text's exact words. Task 13 checks that the two agree.

---

## Global Constraints

These are invariants for every task. If a task seems to need a change here, stop and ask.

- **The store is the only disk writer.** The runtime asks the store for each copy (`CopyRunFiles`). The API asks it for each Save a copy (`SaveCopy`). No `open()` or `pathlib` write outside `wocai/store/` and `wocai/worker/`.
- **One write path.** The human, the Assistant and the Run icon start a stage run through `RunManager.start_stage` only. Save a copy goes through `POST /copy` → `store.apply(SaveCopy)` only.
- **Nothing derived is stored.** Output resolution and staleness are computed in `get_project` from the run index. No `stale` field in a file.
- **A refused start leaves no run folder and holds no claim.**
- **A copy follows no link and reads nothing outside the source run folder.** `confined.open_file` at every read.
- **A run's records are never copied over.** A declared path whose name, at the run folder root, is `run.json`, `run-report.md` or `run.log` (case-folded) is not copied (P4).
- **The system message of a stage does not change** (8D R1). The stage-run facts go in the first user message only.
- **No pin stays:** no field, no route, no tool argument, no control, no test fixture, no comment, no doc sentence (the project pins `/me/pins` and the environment pins `requirements.txt` are different features and do not change).
- **No migration code.** An `agent.json` with a `pin` key reads with the key ignored (pydantic default) and loses it at the next write (C21). An export of version 1 is refused (C22).
- **No test spends tokens.** Fake LLM and mock server only.
- **No backward compatibility, no dead code** (rules.md). When a signature changes (`stageOutputsOf`, `OutputsEditor`, `report_header`, `_run_stage`, `build_stage_context`, `resolve_wiring`, `run_summary`), update every caller and test.
- **Texts are in ASD-STE100.** The texts below are exact.

Exact values (do not change them without the user):

| Rule | Value |
|---|---|
| Stage-run copy limits | `STAGE_COPY_FILE_MAX_BYTES = transfer_format.PROJECT_IMPORT_FILE_MAX_BYTES` (256 MiB); `STAGE_COPY_TOTAL_MAX_BYTES = transfer_format.PROJECT_IMPORT_TOTAL_MAX_BYTES` (1 GiB); a path declared by two stages is counted and copied one time |
| Save a copy limit | `commands.files.IMPORT_FILE_MAX_BYTES` (100 MiB); the read is capped at the limit + 1 byte |
| Save a copy sources | first folder exactly `files`, `agents` or `environment`, at least two parts; never store-owned (`is_store_owned`), never a temp name (`mirror.is_temp_path`), never a link at any component, never a special file |
| Stamp | `^\d{4}-\d{2}-\d{2}-\d{4}$`, then `datetime.strptime(stamp, "%Y-%m-%d-%H%M")` must parse. The browser makes it from its **local** time. The server never makes one |
| Copy name | `stem`, `suffix` from `PurePosixPath(name)`. Try `<stem>-<stamp><suffix>`, then `<stem>-<stamp>-2<suffix>`, `-3`, … A name is taken when `files/` holds it (case-folded, a link counts) or an earlier try chose it. The stem is cut so that the name keeps 255 characters and 255 UTF-8 bytes; the stamp, the number and the suffix stay whole |
| Codes (new) | `copy_too_large` → 413; `copy_source` → 400 (in `_STATUS_FOR_CODE`) |
| Codes (used) | `upstream_not_produced` 409, `run_in_progress` 409, `model_not_configured` 409, `environment_not_ready` 409, `backend_stopping` 503, `not_found` 404, `file_too_large` 413 |
| `EXPORT_VERSION` | `2` |
| `RunKind` | `Literal["agent", "script", "stage"]`; `WORKFLOW_KINDS = frozenset({"agent", "stage"})` |
| Stage name in the body | `stage: str = Field(min_length=1, max_length=255)` |
| Report copied list | at most 50 paths (`COPIED_SHOWN = 50`), then `  … and <n> more` |
| Sizes in text | `size_text(n)`: the rule of the frontend's `formatSize`: `< 1024` → `"<n> B"`; else divide by 1024 into KB, MB, GB; one decimal below 10, else rounded: `"812 B"`, `"2.0 KB"`, `"12.4 MB"`, `"14 MB"` |

`needed_text(folders)`: one → `a`; two → `a and b`; three or more → `a to z` (P12).

**Messages** (`{S}`, `{U}`, `{R}`, `{T}` are run ids; `{N}` the stage that runs; `{k}` a needed stage; `{last}` the last needed stage):

| Id | Code | Text |
|---|---|---|
| R-none | `upstream_not_produced` | `Stage {N} needs the results of {needed_text(needed)}. No run has finished {needed[0]}. Run the agent, or run stage {needed[0]} first.` |
| R-part | `upstream_not_produced` | `Stage {N} needs the results of {needed_text(needed)}. No run has finished all of them. Run stage {next} first (it uses run {S} for {needed_text(held)}), or run the agent.` |
| R-renamed (added to R-none or R-part) | — | ` A stage that was renamed or moved counts as a new stage.` Added when no workflow run of the agent has a stage state or a copied stage named `{needed[0]}` (R-none) or `{next}` (R-part) (P15) |
| R-gone | `upstream_not_produced` | `Run {S} declared {path} for stage {k}, but the file is gone or is not a regular file. Run stage {k} again, or delete run {S}.` |
| R-file | `copy_too_large` | `{path} is {size_text}, more than 256 MiB, the limit for one copied file. Run the agent instead.` (P14) |
| R-total | `copy_too_large` | `The results to copy are {size_text}, more than 1 GiB. Run the agent instead.` |
| R-stage | `not_found` | `Agent '{agent}' has no stage '{stage}'` |
| R-live | `run_in_progress` | `Agent '{agent}' already has a run in progress` (today's text) |
| R-resume-gone | `not_found` | `Run {S} is gone. Start a new stage run.` |
| W-newer | — | `Run {U} has newer results of {k} (finished {time}). This stage run does not use them: no run has the stages after them, up to {last}. To use them, run stage {k+1} first, then this stage.` When `k+1` is not `{last}`: `… To use them, run the stages {k+1} to {last} one at a time first, then this stage.` |
| W-empty | — | `Stage {k} declared no result in run {S}, so nothing of it was copied. If this stage needs a file of it, run stage {k} again and declare the file in finish_stage.` |
| W-record | — | `Run {S} declared {path} for stage {k}. It is a record of that run, so it was not copied.` (P4) |
| W-upstream | — | `Upstream Output {name} of agent {A} is stale: {stale_sentence}` |
| Context line | — | `This is a stage run: only this stage runs, and the later stages do not run in this run. The results of the earlier stages were copied from run {S} into your run folder.` First stage: `This is a stage run: only this stage runs, and the later stages do not run in this run. This is the first stage, so there are no earlier results.` |
| Prior title | — | `Produced by earlier stages (copied from run {S})`; a full run keeps `Produced by earlier stages of this run` |
| Stale sentence | — | `Stale. Run {R} made this file in stage {M} from the results of {N} of {based_on}. Stage run {T} made new results of {N} on {since}. To make this file again, run stage {M} alone, or run the agent.` |
| SaveCopy source | `copy_source` | `{path} cannot be copied. Save a copy of a file under files/, agents/ or environment/.` |
| SaveCopy size | `file_too_large` | `{path} is {size_text}. A copy can be at most 100 MiB. Copy it in VS Code.` |
| SaveCopy no folder | `not_found` | `The folder files/ is missing.` |
| SaveCopy stamp | (422, pydantic) | `stamp must be the local date and time as YYYY-MM-DD-HHMM` |

**`run.log` lines** (`log_line`): `[copy] {n} files, {size_text} from run {S} ({folders joined by ", "})`; with nothing to copy: `[copy] no file to copy from run {S} ({folders})`; the first stage writes no `[copy]` line. Each warning: `[warn] {line}`. A failed copy: `[end] failed: {reason}` through `_finish`.

**`run-report.md` header of a stage run** (`stage_run_header`):

```
# Stage run {run_id}

Agent: {agent}. Model: {label} ({name}). Started: {created_at}.
Stage: {stage} ({position} of {total}). Only this stage runs. The later stages do not run.
Source run: {S}, the newest run in which {last} finished.
  {k}: made in run {made_in}; {n} files copied.
Copied into this folder ({files} files, {size_text}):
  {target} (from {source})
  … and {n} more
Warning: {line}
```

First stage: the two source lines and the copied block are replaced by `No earlier stage: no source run. Only the wired inputs.` A `Warning:` line for each warning, then a `Warning:` line for each W-upstream line. A full run's `report_header` gets the W-upstream lines too, as `Warning: …` lines after `Model:`.

**History summaries** (`history.describe`): `CopyRunFiles` → `copied {n} files of run {source_run} into run {run_id} of {agent}`; `SaveCopy` → `saved a copy of {path} as {result.changed_paths[0]}`.

**UI texts:**

| Where | Text |
|---|---|
| Stage row icon `aria-label` | `Run stage {folder} alone` |
| Its title (enabled) | `Run this stage alone, from the results of the newest run that has the earlier stages` |
| Its title (no model) | `Choose a model for this agent first.` |
| Its title (live workflow run) | `A run of this agent is in progress.` |
| Stage inspector button | `Run this stage` |
| Stage inspector line | `Uses the results of {needed_text} from run {S} (finished {when})` / `First stage: uses only the wired inputs` / the refusal message |
| Output row hint | `run {R}`, title `The newest successful run that made this file` |
| Stale badge | `stale`, title = the stale sentence |
| OutputInfo with a file | `Shows the file of run {R} ({agent run \| stage run of {stage}}, finished {when})` |
| OutputInfo placeholder | `Not produced yet. This Output shows the file of the newest successful agent run, or of a newer successful stage run that made it. That run has no file of this name.` |
| Runs panel badge / detail | `stage {folder}` / `Source: run {S}` or `No earlier stage` |
| Console picker | `{agent} · stage {folder} · {when} · {status}` |
| `stageSummary` of a stage run | `{folder} · stage run` |
| Status line (running) | `Running · stage {nn} ({position} of {total})` |
| Save a copy button | `aria-label="Save a copy"`, title `Save a copy of this file in files/, with the date and time in its name`; disabled title `Save your changes first. A copy takes the file as it is on disk.` |
| Save a copy toast | `Saved a copy as {path}.` |
| BUG-045 | toast `Your settings have not loaded yet.`; note `Loading your settings…`; error `Your settings could not be loaded: {error}.`; button `Try again` |

---

## Decisions (plan-level)

- **P1 — Pins out first, in two back-to-back tasks.** Task 1 changes the backend schema; `generated.test.ts` and `npx tsc -b` stay red until Task 2 regenerates `generated.ts`. Do Tasks 1 and 2 in one sitting. Pins must be gone before Task 6 changes Output resolution.
- **P2 — OpenAPI in each schema task** (3, 6, 8, 9), as Pass 7 P7: regenerate `backend/openapi.json` and `frontend/src/api/generated.ts`, and add the new fields to the fixtures that `npx tsc -b` names.
- **P3 — `CopyRunFiles` runs in a worker thread inside `apply`.** `apply` calls file handlers synchronously on the event loop today. A 1 GiB copy would stop every WebSocket and every other project for seconds. `Command` gets `in_thread: ClassVar[bool] = False`; `CopyRunFiles` sets it. For such a command `apply` runs the handler through `asyncio.to_thread`, under the project lock. A cancel that comes during the thread does not release the lock early: `apply` waits for the thread (a `shield` loop), records the entry as usual, then raises `CancelledError` again. Only `CopyRunFiles` uses it (no blob capture, no mirror path under `runs/`). `SaveCopy` stays on the loop with 100 MiB in memory, as the import does today (design).
- **P4 — Records are never copied.** `finish_stage` accepts any path in the run folder, also `run.json`. The planner leaves a declared runtime record out with W-record. `CopyRunFiles` refuses a target whose name at the run root is runtime-owned (fail closed).
- **P5 — Two pure planner steps.** `choose_source` (runs → source or refusal, warnings) and `check_files` (sizes → refusal or totals). The store gives the sizes through one new read, `ProjectStore.regular_file_sizes`.
- **P6 — `store/outputs.py`.** The store never imports the runtime, so resolution and staleness are pure functions in the store package. `store.py` calls them.
- **P7 — `StaleNote.based_on`.** The sentence needs `made_at(R, N)` ("from the results of N of <date>"); the design's note has no field for it.
- **P8 — The plan route.** One function, `RunManager.plan_stage`, serves both routes. The plan route answers 200 with `refusal` set for every `PathError` of the checks; only a missing project is 404. `start_stage` raises the same refusal.
- **P9 — Source paths are derived.** `CopiedStage.outputs` holds this run's paths. The source path is the same relative path in the source run folder: `source_path(agent, source, run_id, path)`. Resume needs no second list.
- **P10 — `stage_position(state, index)`.** `(record.position, record.total)` for a stage run, else `(index + 1, len(state.stages))`. `_run_stage`, `_project_status` and the report use it.
- **P11 — Workflow kinds in the manager.** `active_run_for`, `_preflight`, `_release`, `_resumable` and `_spawn`'s release use `WORKFLOW_KINDS`. `resume` holds `_kinds[...] = state.kind`, never `"agent"`.
- **P12 — `needed_text`** gives one wording for both refusals (the two design examples use "and" and "to" for two stages).
- **P13 — `size_text` mirrors `formatSize`** so the backend and the UI say "12.4 MB" alike. The limits keep their own words ("256 MiB", "1 GiB").
- **P14 — A per-file limit message** (R-file); the design gives only the total.
- **P15 — When the "renamed" sentence is added:** when no workflow run of the agent ever had a stage of that folder name.
- **P16 — Resume checks the source files again before it claims** (`regular_file_sizes`), so a gone file refuses the resume and leaves the run as it was. A gone source folder gives R-resume-gone.
- **P17 — `get_canvas`'s `latest_run`** becomes the newest workflow run, with `kind`, and each node gets `stale`.
- **P18 — No `(INTERRUPTED)` section for a stage with no attempt.** A backend stop during the copy leaves a stage run `interrupted` with its stage `pending` and `attempts == 0`. `_prepare_resume` writes the interrupted section only when `stage.attempts > 0`.

---

## Review Focus

The design's tests cover the source rule, the stale rules, the copy refusals, Resume and Save a copy. These five failure modes are not covered yet. Each gets a test in its owning task.

1. **A declared run record overwrites the new run's own records.** A stage of run S declared `runs/S/run.json` or `run.log` (finish_stage accepts it). The copy then writes over T's `run.json` or report. Tests: `test_a_declared_run_record_is_left_out_with_a_warning` (Task 4), `test_a_target_that_is_a_run_record_is_refused` (Task 5).
2. **The agent can never run again after a stage run.** `_release` discards `_starting` only for kind `agent`, and `resume` holds the id as `"agent"`. Tests: `test_after_a_stage_run_ends_the_agent_runs_again`, `test_a_refused_stage_run_start_releases_the_claim`, `test_a_resumed_stage_run_is_held_as_a_stage_run` (Task 7).
3. **The copy freezes the backend, or a cancel releases the lock while the copy still writes.** Tests: `test_a_large_copy_does_not_block_the_event_loop`, `test_a_cancel_during_the_copy_waits_for_the_thread_and_logs_the_entry` (Task 5).
4. **A backend stop during the copy gives a false trail at Resume.** The stage is `pending` with 0 attempts, and `_prepare_resume` would write "The backend stopped during this attempt after 0 iterations" for an attempt that never started. Test: `test_resume_after_a_stop_during_the_copy_copies_again_and_writes_no_interrupted_section` (Task 7, P18).
5. **The agent card reads a stage run as the whole workflow.** `stageSummary` gives `20-classify · 0/1`, and the stage rows of the other stages go empty. Tests: `stageSummary names a stage run as one stage`, `stageOutputsOf takes the newest workflow run that ran the stage` (Task 10).

---

## File Structure

Create:

| File | Responsibility |
|---|---|
| `backend/wocai/runtime/stage_run.py` | The pure planner: `StageRunPlan`, `PlannedStage`, `Refusal`, `SourceChoice`, `needed_text`, `choose_source`, `check_files`, `stage_run_header` data |
| `backend/wocai/store/outputs.py` | Pure: `StaleNote`, `output_run`, `stale_note`, `stale_sentence` |
| `backend/wocai/store/sizes.py` | `size_text(n)` |
| `backend/tests/test_stage_run_records.py` | Records, validator, helpers |
| `backend/tests/test_stage_run_planner.py` | The planner |
| `backend/tests/test_copy_run_files.py` | `CopyRunFiles`, `Tx.copy_from`, the thread path |
| `backend/tests/test_output_resolution.py` | Resolution, staleness, `not_declared`, project status |
| `backend/tests/test_stage_runs.py` | Integration (design 1–13) |
| `backend/tests/test_save_copy.py` | The name helper, `assert_copy_source`, `SaveCopy`, the route |
| `backend/tests/test_pin_removal.py` | The removal tests (D7) |
| `frontend/src/inspector/StageRun.tsx` (+ `.test.tsx`) | The stage inspector pane |
| `frontend/src/inspector/OutputInfo.tsx` (+ `.test.tsx`) | The Output inspector line |
| `frontend/src/canvas/stale.ts` (+ `.test.ts`) | `staleSentence(note, name)` |
| `frontend/src/windows/copyStamp.ts` (+ `.test.ts`) | `localStamp(date)` |

Delete: `backend/tests/test_pin_output.py` (after its move), `frontend/src/inspector/OutputPin.tsx`.

Modify (by task): see each task.

---

## Task 1 — Remove Output pins in the backend (D7, C21, C22)

**Files**
- `backend/wocai/store/commands/agents.py`: `OutputEntry` 386–416 (remove `pin` and `_run_id`); `PinEdit` 475–482 (delete); `UpdateAgentSettings` 485–514 (remove `pin` and the pin sentences of the docstring); `_update_agent_settings` 527–569 (the append refusal text loses "or a pin"; delete the pin branch 539–569); the import of `read_run_state`, `run_dir` (line 33) when unused.
- `backend/wocai/store/commands/__init__.py` 35, 88: the `PinEdit` export.
- `backend/wocai/store/store.py`: `NodeView` 252–273 (remove `pin`; docstring: an Output is `ok` or `placeholder`); comment 860–862; `_output_view` 925–927 and 946 (the pin branch and `pin=`; keep today's unpinned rule until Task 6); `pin_command` 1090–1115 (delete) and its imports.
- `backend/wocai/store/commands/runs.py`: module docstring 1–4; import line 9; `_delete_run` 73–108 (no settings read, no `agent.json` write; docstring keeps the CR-002 delta G part).
- `backend/wocai/api/graph.py` 126–145: delete `PinRequest` and `pin_output`.
- `backend/wocai/runtime/wiring.py` 14–26 (docstring), 72–87 (`_require_produced`: one refusal).
- `backend/wocai/assistant/tools.py`: `update_node` spec 142–189 (description without pin text, no `pin` item property, no `pinned_run`); `"pin"` in the snapshot 558; `_tool_update_node` 664–674 (the key list and the error), 728 (`{name, description} objects`), 752–760 (delete).
- `backend/wocai/assistant/prompt.py` 85–91: the Output paragraph: `Output: an entry of the agent's output template (agent.json "outputs": name, description) — docked below the agent node in template order. It shows the file of that name from the newest successful run that made it, and is a placeholder until a run made it.`
- `backend/wocai/store/export.py` 11–15 (docstring), 280–290 (`_settings_bytes` writes `settings_text(settings)`).
- `backend/wocai/store/project_import.py` 20–35 (docstring), 533–539 (delete the pin loop).
- `backend/wocai/store/transfer_format.py` 25: `EXPORT_VERSION = 2`.
- `backend/openapi.json` (regenerated).
- Tests: create `backend/tests/test_pin_removal.py`. Move `test_append_output_adds_one_entry_and_keeps_the_pins` (rename `…_adds_one_entry`), `test_append_output_refuses_a_name_the_template_holds` and `test_append_output_never_comes_with_outputs_or_a_pin` (rename `…_never_comes_with_outputs`) from `test_pin_output.py` into `test_object_commands.py`, then delete `test_pin_output.py`. Change the pin cases in `test_api.py`, `test_assistant_canvas_tools.py`, `test_export_snapshot.py`, `test_import_plan.py`, `test_object_commands.py`, `test_phase2_integration.py`, `test_project_import.py`, `test_read_model.py`, `test_wiring.py` (delete `test_an_output_pinned_to_a_run_that_lost_it_refuses_the_run_and_names_the_pin`), and `test_export_plan.py` (lines 334 and 355: version 2). Also the fixtures in `transfer_fixtures.py` and `zip_helpers.py` when they write `"pin"` or version 1.

**Interfaces**
- `OutputEntry(name: str, description: str = "")`, `extra` ignored (pydantic default; do not set `extra="forbid"`).
- `UpdateAgentSettings(project, agent, model, budgets, outputs, append_output)`.
- `NodeView` without `pin`.
- `_require_produced(node) -> str`: `ok` with `resolved_path` gives it; else `f"{node.label} has not been produced yet — run {producer!r} first."`.

- [ ] Write the failing tests in `test_pin_removal.py`:
```python
def test_no_pin_in_the_node_view_and_output_entry_schemas():
    schema = json.loads(Path("openapi.json").read_text())["components"]["schemas"]
    assert "pin" not in schema["NodeView"]["properties"] and "pin" not in schema["OutputEntry"]["properties"]
async def test_the_pin_route_is_gone(app_client):        # POST /api/projects/p/outputs/pin -> 404 or 405
async def test_deleting_a_run_writes_no_agent_json(store):  # the entry's paths == [run folder]
def test_wiring_has_one_refusal_for_an_output_with_no_file()
async def test_an_agent_json_with_a_pin_key_reads_and_the_next_write_drops_it(store):
    # agent.json holds {"name": "report.md", "pin": "20261001-000000"}
    assert read_agent_settings(root, "a").outputs[0].model_dump() == {"name": "report.md", "description": ""}
    await store.apply(UpdateAgentSettings(project=..., agent="a", model="m"), USER)
    assert '"pin"' not in (root / "agents/a/agent.json").read_text()
async def test_the_export_writes_agent_json_with_no_pin_key_also_from_a_file_that_holds_one()
def test_the_import_refuses_a_version_1_manifest_with_the_version_message():
    assert exc.message == "This export has format version 1. This Wocai reads version 2 only."
def test_the_import_refuses_an_agent_json_that_holds_pin_as_an_unknown_field()   # forbid_unknown's message
def test_update_node_has_no_pinned_run_and_get_canvas_has_no_pin()
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_pin_removal.py -q`. Expect: fail.
- [ ] Implement. Regenerate: `docker compose -f docker-compose.dev.yml run --rm backend python -m wocai.api.schema > backend/openapi.json`.
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`. Expect: pass. `grep -rn -E "\.pin\b|pin=|PinEdit|pin_command|pinned_run|outputs/pin" backend/wocai backend/tests` gives nothing (the project pins and `requirements` pins are out of this grep).
- [ ] Commit: `git add backend/wocai/store/commands/agents.py backend/wocai/store/commands/__init__.py backend/wocai/store/store.py backend/wocai/store/commands/runs.py backend/wocai/api/graph.py backend/wocai/runtime/wiring.py backend/wocai/assistant/tools.py backend/wocai/assistant/prompt.py backend/wocai/store/export.py backend/wocai/store/project_import.py backend/wocai/store/transfer_format.py backend/openapi.json backend/tests/test_pin_removal.py backend/tests/test_object_commands.py` plus each changed test file, and `git rm backend/tests/test_pin_output.py`. Message: `Pass 8 T1: Output pins removed in the backend; export format version 2`.

## Task 2 — Remove Output pins in the frontend (D7)

**Files**
- Delete `frontend/src/inspector/OutputPin.tsx`; delete `.output-pin` in `frontend/src/app.css` (~3270).
- `frontend/src/inspector/Inspector.tsx` 13, 179–196: the Output branch shows only the placeholder text of Global Constraints when `!node.resolved_path` (Task 10 adds `OutputInfo`). No `missing` case, no `node.pin`.
- `frontend/src/inspector/OutputsEditor.tsx`: 11–33 (`DraftEntry` loses `originalName`), 37–69 (docstring, the `agentId` prop goes), 123 (no `pin`), 155–177 (delete `clearPin`), 224–231 (delete the pin column and the button); the `outputId` import.
- `frontend/src/inspector/AgentSettings.tsx` 174 (no `agentId` prop).
- `frontend/src/canvas/outputs.ts` 50, 73; `frontend/src/canvas/nodes/AgentNode.tsx` 41–87 (`OutputRow`: no 📌, no pin title, no `missing` branch; the hint title is `The newest successful run that made this file`), 192 and 369 (comment); `frontend/src/files/FileMenu.tsx` 140; `frontend/src/api/client.ts` 376–380 (delete `pinOutput`); `frontend/src/api/runTypes.ts` 72–74 (comment); the comments in `frontend/src/store/runStore.ts` 8–13 and `frontend/src/inspector/displayPath.ts`.
- Regenerate `frontend/src/api/generated.ts` (`cd frontend && npm run gen:api`).
- Tests and fixtures: `OutputsEditor.test.tsx` (delete the four clear-pin tests: lines 114–194; change 272), `client.test.ts` (delete the `pinOutput` test at 80), `outputs.test.ts`, `AgentNode.test.tsx`, `Inspector.test.tsx`, and the `pin: null` fixtures in `PaletteCapsule.test.tsx`, `ObjectNode.test.tsx`, `stages.test.ts`, `canvasStore.test.ts`, `FileMenu.test.tsx`, `format.test.ts`, `AssistantPanel.test.tsx`.

**Interfaces**
- `OutputsEditor({ projectId, slug, outputs }: { projectId: string; slug: string; outputs: OutputEntry[] })`.
- `append_output: { name, description: '' }`.

- [ ] Write the failing tests:
```ts
it('shows no pin column and no Clear pin')                      // OutputsEditor
it('renders an Output row with "run r1" and no pin mark')        // AgentNode: no '📌', title 'The newest successful run that made this file'
it('promotes a stage output with name and description only')      // AgentNode: append_output === { name: 'report.md', description: '' }
```
- [ ] Run: `cd frontend && npx vitest run src/inspector/OutputsEditor.test.tsx src/canvas/nodes/AgentNode.test.tsx`. Expect: fail.
- [ ] Implement; `npm run gen:api`.
- [ ] Run: `cd frontend && npm test` and `cd frontend && npx tsc -b`. Expect: pass. `grep -rn -E "pinOutput|OutputPin|clearPin|📌|\.pin\b|pin: null" frontend/src` gives nothing outside the project pins.
- [ ] Commit: `git add frontend/src/inspector/Inspector.tsx frontend/src/inspector/OutputsEditor.tsx frontend/src/inspector/AgentSettings.tsx frontend/src/canvas/outputs.ts frontend/src/canvas/nodes/AgentNode.tsx frontend/src/files/FileMenu.tsx frontend/src/api/client.ts frontend/src/api/runTypes.ts frontend/src/store/runStore.ts frontend/src/inspector/displayPath.ts frontend/src/app.css frontend/src/api/generated.ts` plus the test files, and `git rm frontend/src/inspector/OutputPin.tsx`. Message: `Pass 8 T2: Output pins removed in the frontend`.

## Task 3 — The records and the helpers

**Files**
- `backend/wocai/store/runstate.py`: `RunKind` (48), `WORKFLOW_KINDS`; `CopiedStage`, `StageRunRecord` before `RunState` (186); `RunState.stage_run` and its validator (docstring 190–193); the helpers after `run_dir` (236–237).
- `backend/wocai/store/sizes.py` (new).
- `backend/wocai/store/store.py` 196: `ProjectStatus.run_kind: Literal["agent", "script", "stage"] | None` (the value comes in Task 6).
- Regenerate `backend/openapi.json`, `frontend/src/api/generated.ts`; add `stage_run: null` to the RunView fixtures (`npx tsc -b` names them: `runStore.test.ts`, `RunsPanel.test.tsx`, `AgentNode.test.tsx`, `stageTimeline.test.ts`, `StageTimelineView.test.tsx`, `canvas/stages.test.ts`, `Console` tests).
- Test `backend/tests/test_stage_run_records.py`.

**Interfaces**
- `class CopiedStage(BaseModel)`: `folder: str`, `made_in: str`, `finished_at: str`, `outputs: list[str]` (this run's paths).
- `class StageRunRecord(BaseModel)`: `stage: str`, `position: int`, `total: int`, `source: str | None`, `copied: list[CopiedStage] = []`, `copy_done: bool = False`, `copied_files: int = 0`, `copied_bytes: int = 0`, `warnings: list[str] = []`.
- `RunState.stage_run: StageRunRecord | None = None`; `@model_validator(mode="after") _stage_run_matches_kind`: `(self.kind == "stage") != (self.stage_run is not None)` → `ValueError("stage_run is set exactly when kind is 'stage'")`.
- `holds(state: RunState, folder: str) -> bool`: not live (`status not in ("running", "pending")`); agent run: a stage of that folder is `finished`; stage run: a copied stage of that folder and `copy_done`, or its own stage of that folder `finished`; script run: False.
- `made_at(state, folder) -> str | None`: the stage's `finished_at`, or the copied stage's `finished_at`; None when not held.
- `results_of(state, folder) -> list[str] | None`: the declared paths of that stage in this run (copied `outputs` or `StageState.outputs`); None when not held.
- `stage_order(state) -> list[str]`: copied folders, then `[s.folder for s in state.stages]`.
- `made_files(state) -> set[str]`: agent run: every stage's outputs; stage run: its own stage's outputs when it finished, else empty; script run: empty.
- `maker_of(state, path) -> str | None`: stage run: its stage; agent run: the last stage whose outputs hold `path`, else the last `finished` stage (C13).
- `declared_paths(state) -> set[str]`: every stage's outputs plus every copied stage's outputs.
- `stage_position(state, index) -> tuple[int, int]` (P10).
- `source_path(agent, source, run_id, path) -> str`: `run_dir(agent, source) + path[len(run_dir(agent, run_id)):]` (P9).
- `size_text(n: int) -> str` (Global Constraints).

- [ ] Write the failing tests:
```python
def test_a_stage_run_needs_its_record_and_only_a_stage_run_has_one()   # both directions -> ValidationError
def test_an_agent_run_holds_a_finished_stage_and_a_live_run_holds_nothing()
def test_a_stage_run_holds_its_copies_after_the_copy_and_its_stage_only_when_it_finished()
def test_a_script_run_holds_nothing()
def test_made_at_of_a_copied_stage_is_the_time_it_finished_where_it_was_made()
def test_made_files_of_a_failed_stage_run_is_empty_and_of_a_finished_one_is_its_stage_outputs()
def test_maker_is_the_last_declaring_stage_else_the_last_finished_stage()
def test_declared_paths_include_the_copies()
def test_stage_position_of_a_stage_run_comes_from_its_record()
def test_source_path_swaps_the_run_folder_only()
@pytest.mark.parametrize(("n", "text"), [(812, "812 B"), (2048, "2.0 KB"), (13_002_342, "12.4 MB"), (14 * 2**20, "14 MB")])
def test_size_text_mirrors_the_frontend(n, text)
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_stage_run_records.py -q`. Expect: fail.
- [ ] Implement. Regenerate the schema and `npm run gen:api`; update the fixtures.
- [ ] Run again, then `tests/test_openapi_dump.py tests/test_run_store.py`, `cd frontend && npx vitest run src/api/generated.test.ts`, `cd frontend && npx tsc -b`. Expect: pass.
- [ ] Commit: `git add backend/wocai/store/runstate.py backend/wocai/store/sizes.py backend/wocai/store/store.py backend/tests/test_stage_run_records.py backend/openapi.json frontend/src/api/generated.ts` plus the fixture files. Message: `Pass 8 T3: run kind stage, the stage-run record and its helpers`.

## Task 4 — The pure source planner `runtime/stage_run.py`

**Files**
- Create `backend/wocai/runtime/stage_run.py`. Test `backend/tests/test_stage_run_planner.py`.

**Interfaces** (pure: no I/O, no clock)
- `class Refusal(BaseModel)`: `code: str`, `message: str`.
- `class PlannedStage(BaseModel)`: `folder: str`, `made_in: str`, `finished_at: str`, `files: int`.
- `class StageRunPlan(BaseModel)`: `stage: str`, `position: int`, `total: int`, `source: str | None`, `stages: list[PlannedStage]`, `files: int`, `bytes: int`, `warnings: list[str]`, `refusal: Refusal | None`. (The API shape of the plan route.)
- `class SourceChoice(NamedTuple)`: `source: RunState | None`, `copied: list[CopiedStage]` (target paths for `run_id`; `made_in` and `finished_at` follow a chain: a stage that S copied keeps S's copied values), `sources: list[str]` (the unique source paths), `warnings: list[str]`.
- `needed_text(folders: Sequence[str]) -> str`.
- `choose_source(*, agent: str, stage: str, workflow: list[str], runs: list[RunState], run_id: str) -> SourceChoice | Refusal`. `runs` as read (live ones excluded by `holds`). Needed = `workflow[:workflow.index(stage)]`. The source: the run that holds every needed stage with the greatest `made_at(R, last)`, tie → greatest `(created_at, run_id)`. W-newer for each needed `k` with the newest other `U` where `made_at(U, k) > made_at(S, k)`; W-empty; W-record (P4). R-none / R-part / R-renamed (P15).
- `check_files(choice: SourceChoice, sizes: Mapping[str, int | None], *, source_id: str, owner: Callable[[str], str]) -> tuple[int, int] | Refusal`. `None` size → R-gone (with `k = owner(path)`); a size over 256 MiB → R-file; the total over 1 GiB → R-total. Returns `(files, bytes)`.
- `plan_view(stage, position, total, choice_or_refusal, totals) -> StageRunPlan`.

- [ ] Write the failing tests (`run(...)` builds a `RunState` with stage states and times):
```python
def test_the_source_is_the_newest_run_by_the_finish_time_of_the_last_needed_stage()
@pytest.mark.parametrize("status", ["failed", "cancelled", "interrupted"])
def test_an_ended_run_that_finished_the_needed_stages_counts(status)
def test_live_runs_and_script_runs_are_never_a_source()
def test_a_stage_run_is_a_source_for_its_copies_and_its_finished_stage_only()
def test_a_resumed_old_run_that_finished_later_wins()
def test_a_tie_goes_to_the_newest_created_at_then_run_id()
def test_the_first_stage_has_no_source_and_no_warning()
def test_no_run_with_the_first_needed_stage_gives_r_none():
    assert refusal == Refusal(code="upstream_not_produced", message="Stage 30-report needs the results of 10-extract and 20-classify. No run has finished 10-extract. Run the agent, or run stage 10-extract first.")
def test_a_partial_line_names_the_stage_to_run_first_and_its_source():   # R-part with "(it uses run S for 10-extract)"
def test_a_renamed_stage_adds_the_renamed_sentence()
def test_a_newer_result_that_no_run_carries_forward_warns()              # W-newer, both wordings
def test_a_needed_stage_with_no_declared_file_warns()                    # W-empty
def test_a_declared_run_record_is_left_out_with_a_warning()              # Review Focus 1: run.json, RUN.LOG
def test_a_chain_keeps_the_run_where_the_work_was_made()                  # S is a stage run: made_in of a copy = S's made_in
def test_a_path_declared_by_two_stages_is_copied_once()
def test_a_gone_file_gives_r_gone_and_the_limits_give_copy_too_large()   # patched limits, R-file and R-total
def test_same_inputs_give_the_same_plan()
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_stage_run_planner.py -q`. Expect: fail.
- [ ] Implement. The limits are module constants that read `transfer_format` (tests patch them).
- [ ] Run again. Expect: pass.
- [ ] Commit: `git add backend/wocai/runtime/stage_run.py backend/tests/test_stage_run_planner.py`. Message: `Pass 8 T4: the pure stage-run planner: source, refusals, warnings, limits`.

## Task 5 — `CopyRunFiles`, the streaming copy and the thread path

**Files**
- `backend/wocai/store/confined.py`: add `write_stream` after `write_bytes` (421–439).
- `backend/wocai/store/tx.py`: add `copy_from` after `write_bytes` (91–97).
- `backend/wocai/store/commands/base.py` 24–36: `Command.in_thread: ClassVar[bool] = False`.
- `backend/wocai/store/commands/runs.py`: `CopyRunFiles` and `_copy_run_files`; `STAGE_COPY_FILE_MAX_BYTES`, `STAGE_COPY_TOTAL_MAX_BYTES`; register.
- `backend/wocai/store/commands/__init__.py`: export `CopyRunFiles`.
- `backend/wocai/store/store.py`: `NEVER_UNDOABLE` (137–139) gets `CopyRunFiles`; `apply` 2052–2056 (the thread path, P3); `regular_file_sizes` near `file_exists` (1530).
- `backend/wocai/store/history.py` 479–506: the `CopyRunFiles` summary.
- Test `backend/tests/test_copy_run_files.py`.

**Interfaces**
- `confined.write_stream(root, relpath, source: BinaryIO, *, max_bytes: int, block: int = 1_048_576) -> tuple[int, str]`: temp + fsync + rename like `write_bytes`, blocks of 1 MiB, refuses a link at the name; raises `PathError("copy_too_large", …)` above `max_bytes` (the temp file is removed); returns `(bytes, sha256)`.
- `Tx.copy_from(relpath: str, source_relpath: str, *, max_bytes: int) -> int`: `_snapshot`, `_ensure_parents`, `confined.open_file(self.root, source_relpath)` (no link at any component, regular file only), `write_stream`; one `FileOp(op="write")` with `after` = the stream sha when `capture`.
- `class CopyRunFiles(Command)`: `project: str`, `agent: str`, `run_id: str`, `source_run: str`, `paths: list[str]` (this run's paths); `in_thread: ClassVar[bool] = True`.
- `_copy_run_files(tx, cmd) -> CommandResult`: `validate_segment` of agent, run_id and source_run; both run folders must be folders; each target must start with `run_dir(agent, run_id) + "/"`, must not be a runtime-owned name at the run root (case-folded, Review Focus 1), and must not exist yet as a folder; the source is `source_path(...)`, checked with `resolve_in_project` and the prefix of the source run folder; the running total against `STAGE_COPY_TOTAL_MAX_BYTES`; `tx.copy_from(..., max_bytes=STAGE_COPY_FILE_MAX_BYTES)`. Result: `changed_paths=paths`, `canvas_changed=True`.
- `ProjectStore.regular_file_sizes(project_id: str, relpaths: list[str]) -> dict[str, int | None]`: `lstat` through `confined`; None for a missing path, a link at any component, a folder or a special file.
- `apply`: `if file_handler is not None and type(cmd).in_thread: result = await _run_to_end(asyncio.to_thread(file_handler, tx, cmd))`, where `_run_to_end` shields the thread, waits for it on each cancel, and reports `cancelled=True`; after the entry and the notify, `apply` raises `CancelledError` again.

- [ ] Write the failing tests:
```python
async def test_the_copies_have_the_same_relative_paths_and_bytes(store)
async def test_a_link_at_the_source_or_at_a_folder_of_it_is_refused(store)
async def test_a_fifo_is_refused(store)
async def test_a_path_outside_the_source_run_folder_is_refused(store)
async def test_a_target_that_is_a_run_record_is_refused(store)           # Review Focus 1
async def test_the_file_and_the_total_limits_refuse(store, monkeypatch)    # copy_too_large; no temp file stays
async def test_the_copy_is_logged_not_captured_and_not_undoable(store):
    entry = store.history(P).entries[-1]
    assert entry.author.kind == "agent_run" and not entry.reversible and entry.summary == "copied 2 files of run S into run T of a"
async def test_the_run_index_still_names_the_run_after_the_copy(store)
def test_write_stream_reads_in_blocks_and_never_whole(monkeypatch)       # a 3 MiB source, read() calls <= 1 MiB each
async def test_a_large_copy_does_not_block_the_event_loop(store, monkeypatch):   # Review Focus 3
    # a slow patched source; a ticker coroutine runs at least 3 times during apply
async def test_a_cancel_during_the_copy_waits_for_the_thread_and_logs_the_entry(store):  # Review Focus 3
    # cancel the task that awaits apply; the entry is logged, the lock was held to the end, CancelledError is raised
async def test_regular_file_sizes_is_none_for_a_link_a_folder_and_a_missing_path(store)
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_copy_run_files.py -q`. Expect: fail.
- [ ] Implement.
- [ ] Run again, then `tests/test_tx.py tests/test_partial_entries.py tests/test_store_symlink_race.py tests/test_history_log.py`. Expect: pass.
- [ ] Commit: `git add backend/wocai/store/confined.py backend/wocai/store/tx.py backend/wocai/store/commands/base.py backend/wocai/store/commands/runs.py backend/wocai/store/commands/__init__.py backend/wocai/store/store.py backend/wocai/store/history.py backend/tests/test_copy_run_files.py`. Message: `Pass 8 T5: CopyRunFiles with a streaming copy, off the event loop`.

## Task 6 — Output resolution, staleness, the read model and the wiring

**Files**
- Create `backend/wocai/store/outputs.py`.
- `backend/wocai/store/store.py`: `NodeView` (252–277) gets `stale`; `_output_view` (917–948) uses `output_run` and `stale_note`; `_not_declared` (1006) uses `declared_paths`; `_project_status` (230–249) gives `run_kind` and the position (P10); `_latest_run_ids` docstring (739–760: three kinds).
- `backend/wocai/runtime/wiring.py`: `Wiring.stale`; `resolve_wiring` collects it.
- `backend/wocai/assistant/tools.py` 518–566: `latest_run` is the newest workflow run, with `kind`; each node gets `"stale"` (P17).
- Regenerate `backend/openapi.json`, `frontend/src/api/generated.ts`; add `stale: null` to the NodeView fixtures.
- Test `backend/tests/test_output_resolution.py`; update `test_read_model.py`, `test_project_status.py`, `test_wiring.py`, `test_assistant_canvas_tools.py`.

**Interfaces**
- `class StaleNote(BaseModel)`: `stage_run: str` (T), `stage: str` (N), `made_by: str` (M), `run: str` (R), `since: str` (T's finish time of N), `based_on: str` (`made_at(R, N)`, P7).
- `output_run(runs: Mapping[str, RunState], slug: str, name: str) -> str | None`: the candidates are `finished` agent runs, and `finished` stage runs with `f"{run_dir(slug, id)}/{name}" in made_files(state)` (C19); the greatest `(created_at, run_id)` (C11).
- `stale_note(runs, slug, run_id, name) -> StaleNote | None`: the definition of design §7, with M = `maker_of`, the order = `stage_order(R)`, only `finished` stage runs T ≠ R of a stage before M with `T.stages[0].finished_at > made_at(R, N)`; the newest T by `(created_at, run_id)`.
- `stale_sentence(note: StaleNote, name: str) -> str` (Global Constraints).
- `NodeView.stale: StaleNote | None = None` (Outputs with status `ok` only).
- `class StaleUpstream(BaseModel)`: `name: str`, `agent: str`, `path: str`, `note: StaleNote`. `Wiring.stale: tuple[StaleUpstream, ...] = ()`; it is never written into `run.json`.

- [ ] Write the failing tests:
```python
async def test_a_stage_run_that_made_the_file_moves_the_output_and_one_that_only_copied_it_does_not()
async def test_a_newer_agent_run_wins_and_the_placeholder_rule_stays()
async def test_an_output_is_never_missing()                     # its run folder deleted -> placeholder
async def test_a_newer_successful_stage_run_of_an_earlier_stage_makes_an_output_stale():
    assert view.stale == StaleNote(stage_run=T, stage="20-classify", made_by="30-report", run=R, since=..., based_on=...)
async def test_a_stage_run_in_the_source_chain_does_not_make_it_stale()
async def test_a_newer_full_run_and_a_full_run_that_failed_later_do_not()   # D9
async def test_a_failed_stage_run_does_not()
async def test_the_maker_falls_back_to_the_last_finished_stage()
async def test_deleting_t_ends_it_and_a_renamed_stage_does_not_make_it()
def test_the_stale_sentence_is_exact()
async def test_not_declared_covers_three_kinds_and_never_lists_the_copies()
async def test_the_status_of_a_running_stage_run_gives_its_position():
    assert (status.run_kind, status.stage_index, status.stage_count) == ("stage", 2, 3)
def test_resolve_wiring_returns_the_stale_upstream_with_its_note()
async def test_get_canvas_has_stale_and_the_latest_workflow_run_with_its_kind()
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_output_resolution.py -q`. Expect: fail.
- [ ] Implement. Regenerate the schema and `npm run gen:api`; update the fixtures.
- [ ] Run again, then `tests/test_read_model.py tests/test_project_status.py tests/test_wiring.py tests/test_assistant_canvas_tools.py tests/test_openapi_dump.py`, `cd frontend && npx tsc -b`. Expect: pass.
- [ ] Commit: `git add backend/wocai/store/outputs.py backend/wocai/store/store.py backend/wocai/runtime/wiring.py backend/wocai/assistant/tools.py backend/tests/test_output_resolution.py backend/tests/test_read_model.py backend/tests/test_project_status.py backend/tests/test_wiring.py backend/tests/test_assistant_canvas_tools.py backend/openapi.json frontend/src/api/generated.ts` plus the fixture files. Message: `Pass 8 T6: Outputs follow the newest run that made the file; stale notes derived on read`.

## Task 7 — The run manager

**Files**
- `backend/wocai/runtime/runs.py`: `active_run_for` (199–201); `start` (258–312: the W-upstream lines); `resume` (370–398, line 389); `_resumable` (400–427); `_prepare_resume` (429–520, P16, P18); `_preflight` (627–651); `_release` (670–676); `_spawn` (744); new `plan_stage`, `start_stage`, `_drive_stage`, `_copy_step`; `_drive` (757–759 `produced`, the position); `_run_stage` (899–946: `position`, `prior_source`, `stage_run`).
- `backend/wocai/runtime/context.py`: `Manifest` (19–43), `build_stage_context` (207–219).
- `backend/wocai/runtime/report.py`: `report_header` (19–24) gets `warnings`; new `stage_run_header`.
- Test `backend/tests/test_stage_runs.py` (cases 1–9, 11, 12 of the design), `test_stage_context.py`, `test_run_report.py`, `test_run_manager.py`.

**Interfaces**
- `RunManager.plan_stage(project: str, agent: str, stage: str) -> StageRunPlan`: steps 1–6 of design §8 (no claim, no environment check, no write); a `PathError` of a check becomes `refusal` (P8). It reads `regular_file_sizes` for the source paths.
- `async RunManager.start_stage(project, agent, stage, requested_by: Author) -> RunState`: `plan_stage`; a refusal raises `PathError(code, message)`; `await ensure_ready`; `plan_stage` again with the claim (no await from there to `_starting.add`); `_mint_run_id(..., "stage")`; `CreateRunFolder`; the header; `WriteRunState` (`kind="stage"`, `stages=[StageState(folder=stage)]`, `stage_run=StageRunRecord(..., copy_done=source is None, warnings=redacted)`); `_spawn(..., lambda: self._drive_stage(state, wiring, author))`. Any failure after the mint calls `_release(project, agent, "stage", run_id)`.
- `_drive_stage(state, wiring, author) -> None`: the `[warn]` lines; when `not copy_done`: `_copy_step`; a `PathError` or `OSError` there ends the run `failed` with a reason that names the file, the stage stays `pending`; then `await self._drive(state, wiring, author, 0)`.
- `_copy_step(state, author)`: `store.apply(CopyRunFiles(...))`, then `copy_done=True`, `copied_files`, `copied_bytes`, `_persist`, the `[copy]` line.
- `_drive`: `produced = [p for c in state.stage_run.copied for p in c.outputs]` for a stage run, plus the stages before `from_index`.
- `Manifest.prior_source: str | None = None`, `Manifest.stage_run: bool = False`. `build_stage_context(..., position=stage_position(state, index))`: the system message does not change; the user message gets the context line after `Your run folder for this run is …`, and the prior title of Global Constraints.
- `report_header(*, run_id, agent, model, created_at, warnings: Sequence[str] = ())`; `stage_run_header(*, run_id, agent, model, created_at, record: StageRunRecord, sources: Mapping[str, str], sizes_total: int, warnings: Sequence[str]) -> str`.
- `_resumable`: accepts `agent` and `stage` runs; refuses a script run as today. `resume` holds `_kinds[key] = state.kind` (P11). For a stage run with `copy_done` false: the source folder must exist (R-resume-gone), and each source file must be regular (R-gone), before the claim (P16). `_spawn` then calls `_drive_stage`.
- `_prepare_resume`: the `(INTERRUPTED)` section only when `stage.attempts > 0` (P18).

- [ ] Write the failing tests in `test_stage_runs.py` (the fake LLM, a three-stage agent, `phase_harness`):
```python
async def test_a_stage_run_of_20_after_a_full_run():                   # design 1
    assert [c.stage for c in model.calls] == ["20-classify"]           # only stage 20's calls
    assert first_system(stage_run) == first_system(full_run, "20-classify")   # byte-equal
    assert "This is a stage run: only this stage runs" in first_user and f"copied from run {R}" in first_user
    assert state.kind == "stage" and copies_exist and header.startswith(f"# Stage run {T}")
    assert out20.resolved_path.startswith(run_dir("a", T)) and out30.stale.stage_run == T and out10.stale is None
async def test_a_chain_of_stage_runs_and_a_four_stage_warning()        # design 2
async def test_a_run_that_failed_at_20_is_the_source_of_a_stage_run_of_20()   # design 3
async def test_no_source_refuses_and_leaves_no_run_folder()            # design 4
async def test_live_runs_refuse_both_ways_and_a_script_run_beside_it_is_accepted()   # design 5
async def test_no_model_and_an_environment_that_is_not_ready_refuse()  # design 6
async def test_a_deleted_source_file_and_the_limit_refuse()            # design 7
async def test_resume_of_a_failed_stage_run_uses_the_same_folder_and_copies_nothing_again()   # design 8
async def test_a_failed_copy_ends_the_run_failed_and_resume_copies_again()   # design 8
async def test_resume_after_a_stop_during_the_copy_copies_again_and_writes_no_interrupted_section()  # Review Focus 4
async def test_deleting_the_stage_run_ends_the_staleness_and_writes_no_agent_json()   # design 9
async def test_a_downstream_agent_of_a_stale_output_starts_and_names_it()   # design 11: header and [warn]
async def test_a_crashing_script_in_a_stage_run_is_a_tool_result()     # design 12
async def test_after_a_stage_run_ends_the_agent_runs_again()           # Review Focus 2
async def test_a_refused_stage_run_start_releases_the_claim()          # Review Focus 2
async def test_a_resumed_stage_run_is_held_as_a_stage_run()            # Review Focus 2
async def test_the_first_stage_runs_with_no_source_and_no_copy_line()
```
Also in `test_stage_context.py`: `test_the_stage_run_line_comes_after_the_run_folder_line_and_the_system_message_does_not_change`; in `test_run_report.py`: `test_the_stage_run_header_is_exact` (also cut at 50 paths) and `test_the_first_stage_header_says_no_earlier_stage`.
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_stage_runs.py tests/test_stage_context.py tests/test_run_report.py -q`. Expect: fail.
- [ ] Implement.
- [ ] Run again, then `tests/test_run_manager.py tests/test_script_runs.py tests/test_phase2_integration.py tests/test_live_run_guards.py tests/test_compaction_runs.py`. Expect: pass.
- [ ] Commit: `git add backend/wocai/runtime/runs.py backend/wocai/runtime/context.py backend/wocai/runtime/report.py backend/tests/test_stage_runs.py backend/tests/test_stage_context.py backend/tests/test_run_report.py backend/tests/test_run_manager.py`. Message: `Pass 8 T7: the run manager starts, copies, drives and resumes a stage run`.

## Task 8 — The API routes and the Assistant

**Files**
- `backend/wocai/api/runs.py` after 78: `StageRunBody`, `POST /projects/{p}/agents/{a}/stage-runs`, `GET /projects/{p}/agents/{a}/stage-runs/plan`.
- `backend/wocai/main.py` 54–110: `copy_too_large: 413`, `copy_source: 400`.
- `backend/wocai/assistant/tools.py`: the `start_run` spec (317–330: optional `stage`, the design §10 text), `_tool_start_run` (890–894), `run_summary` (1068–1084).
- `backend/wocai/assistant/prompt.py` ~168: two sentences.
- Regenerate `backend/openapi.json`, `frontend/src/api/generated.ts`.
- Tests: `test_run_api.py`, `test_stage_runs.py` (design 10), `test_assistant_prompt.py`, `test_phase3_integration.py` (the tool count stays 18).

**Interfaces**
- `class StageRunBody(BaseModel)`: `stage: str = Field(min_length=1, max_length=255)`.
- `start_stage_run(...) -> RunView` (the same status as `start_run`); `stage_run_plan(project_id, agent, stage: str = Query(..., min_length=1, max_length=255)) -> StageRunPlan`.
- `_tool_start_run`: with `stage` (a string) it calls `start_stage`; else `start`. A non-string `stage` → `_error("start_run's 'stage' must be a stage folder, like 20-classify.")`. The record line: `started stage run {id} of '{agent}' ({stage})`.
- `run_summary(state)` adds `"kind"`, and for a stage run `"stage_run": {"stage", "source", "warnings"}`.
- Prompt sentences: `Use start_run with 'stage' to run one stage alone: after you changed the rules of that stage, or after a run failed at that stage. It uses the results of the earlier stages from the newest run that has them; the Outputs that later stages made show as stale until a run makes them again.`

- [ ] Write the failing tests:
```python
async def test_the_stage_run_route_returns_a_stage_run_view(app_client)       # kind "stage", stage_run set
async def test_the_plan_route_gives_the_source_and_a_refusal_in_the_body(app_client):  # 200 with refusal.code "upstream_not_produced"; 404 for a missing project
async def test_a_stage_name_over_255_characters_is_422(app_client)
async def test_the_assistant_starts_a_stage_run_and_a_refusal_is_a_tool_error()  # design 10
def test_the_prompt_has_the_stage_run_sentences_and_no_pin()
def test_run_summary_has_the_kind_and_the_stage_run()
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_run_api.py tests/test_stage_runs.py tests/test_assistant_prompt.py -q`. Expect: fail.
- [ ] Implement. Regenerate the schema and `npm run gen:api`.
- [ ] Run again, then `tests/test_openapi_dump.py tests/test_phase3_integration.py tests/test_assistant_service.py`, `cd frontend && npx tsc -b`. Expect: pass.
- [ ] Commit: `git add backend/wocai/api/runs.py backend/wocai/main.py backend/wocai/assistant/tools.py backend/wocai/assistant/prompt.py backend/tests/test_run_api.py backend/tests/test_stage_runs.py backend/tests/test_assistant_prompt.py backend/openapi.json frontend/src/api/generated.ts`. Message: `Pass 8 T8: the stage-run routes, the plan route and start_run(stage)`.

## Task 9 — Save a copy in the backend (D8, C24–C26 as Q1 changed, C29)

**Files**
- `backend/wocai/store/commands/files.py`: `fit_name` (from the cut of `_numbered`, 390–400); `_numbered` uses it; `copy_name`; `SaveCopy` and `_save_copy` (registered at 596–602); `check_stamp`.
- `backend/wocai/store/paths.py` after `assert_import_source` (256–278): `assert_copy_source`.
- `backend/wocai/store/history.py` 479–506: the `SaveCopy` summary.
- `backend/wocai/store/commands/__init__.py`: export `SaveCopy`.
- `backend/wocai/api/files.py` after 267: `CopyBody`, `SavedCopy`, `POST /projects/{p}/copy`.
- Regenerate `backend/openapi.json`, `frontend/src/api/generated.ts`.
- Test `backend/tests/test_save_copy.py`; `test_name_limit.py` (the shared cut).

**Interfaces**
- `fit_name(stem: str, tail: str) -> str`: cut `stem` so `stem + tail` keeps `MAX_SEGMENT_LENGTH` characters and `MAX_SEGMENT_BYTES` bytes; at least one character of the stem stays.
- `copy_name(name: str, stamp: str, number: int) -> str`: `fit_name(stem, f"-{stamp}" + (f"-{number}" if number > 1 else "") + suffix)`.
- `check_stamp(value: str) -> str`: the regex, then `strptime`; else `ValueError("stamp must be the local date and time as YYYY-MM-DD-HHMM")`.
- `class SaveCopy(Command)`: `project: str`, `path: str`, `stamp: str` (`field_validator` → `check_stamp`). Not in `NEVER_UNDOABLE`.
- `_save_copy(tx, cmd) -> CommandResult`: `normalize_relpath`; `assert_copy_source`; `is_temp_path` → `copy_source`; `resolve_in_project`; `confined.open_file` with an fstat check and a read of at most limit + 1 bytes (`file_too_large`); `files/` must be a folder; the name (taken = case-folded names of `confined.listdir(root, "files")` plus earlier tries); `assert_writable`; `tx.write_bytes`. Returns `changed_paths=["files/<name>"]`, `canvas_changed=True`.
- `assert_copy_source(relpath: str) -> None`: Global Constraints (exact first folder names; `is_store_owned` checked again). Raises `PathError("copy_source", …)`.
- `class CopyBody(BaseModel)`: `path: str`, `stamp: str` (validated by `check_stamp`). `class SavedCopy(MutationResponse)`: `path: str`.
- Route: `run(store, SaveCopy(project=project_id, path=body.path, stamp=body.stamp), author, project_id)`, then `SavedCopy(**response.model_dump(), path=result path)`. The route reads no clock.

- [ ] Write the failing tests:
```python
@pytest.mark.parametrize(("name", "n", "expected"), [("report.md", 1, "report-2026-10-25-1432.md"),
    ("report.md", 2, "report-2026-10-25-1432-2.md"), ("report.md", 3, "report-2026-10-25-1432-3.md"),
    ("archive.tar.gz", 1, "archive.tar-2026-10-25-1432.gz"), ("Makefile", 1, "Makefile-2026-10-25-1432")])
def test_copy_name(name, n, expected)
def test_a_long_stem_is_cut_to_255_characters_and_to_255_bytes_with_multibyte_text()
def test_the_import_numbering_still_uses_the_shared_cut()
@pytest.mark.parametrize("path", ["files/a.md", "agents/a/runs/r/run.json", "agents/a/runs/r/stdout.txt", "environment/requirements.in", "agents/a/soul.md"])
def test_allowed_copy_sources(path)
@pytest.mark.parametrize("path", ["canvas.json", "history/log.jsonl", "assistant/memory.md", "assistant/transcript.jsonl", "notes.md", "Files/a.md", "../x", "files"])
def test_refused_copy_sources(path)
@pytest.mark.parametrize("stamp", ["2026-10-25-1432", "2026-02-28-0000"]) / ["2026-13-01-1200", "2026-10-25 14:32", "20261025-1432", ""]
def test_the_stamp_form_is_checked_only(stamp)
async def test_the_copy_holds_the_same_bytes_also_for_a_binary_file(store)
async def test_a_second_copy_with_the_same_stamp_gets_minus_2_and_a_name_in_another_case_counts(store)
async def test_a_link_at_the_source_or_at_a_folder_and_a_fifo_are_refused(store)
async def test_over_100_mib_and_a_missing_files_folder_are_refused(store, monkeypatch)
async def test_the_entry_is_the_users_and_undo_and_redo_work(store):
    assert entry.author.id == "local" and entry.summary == "saved a copy of agents/a/runs/r/report.md as files/report-2026-10-25-1432.md"
async def test_deleting_the_source_run_leaves_the_copy(store)
async def test_the_copy_is_not_on_canvas(store)
async def test_the_watcher_records_no_second_entry(store_with_watcher)
async def test_the_route_returns_the_path_and_the_codes(app_client):   # path; 400 copy_source; 413 file_too_large; 422 bad stamp
async def test_the_route_uses_the_stamp_of_the_request(app_client, monkeypatch):
    # freeze the server clock at 2026-10-25T12:32Z; the body stamp 2026-10-25-1432 gives report-2026-10-25-1432.md
async def test_save_a_copy_of_an_output_survives_a_new_run()            # design 13
```
- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_save_copy.py -q`. Expect: fail.
- [ ] Implement. Regenerate the schema and `npm run gen:api`.
- [ ] Run again, then `tests/test_name_limit.py tests/test_import.py tests/test_file_routes.py tests/test_openapi_dump.py tests/test_undo_redo.py`. Expect: pass.
- [ ] Commit: `git add backend/wocai/store/commands/files.py backend/wocai/store/paths.py backend/wocai/store/history.py backend/wocai/store/commands/__init__.py backend/wocai/api/files.py backend/tests/test_save_copy.py backend/tests/test_name_limit.py backend/openapi.json frontend/src/api/generated.ts`. Message: `Pass 8 T9: Save a copy: a dated copy in files/ with the browser's local stamp`.

## Task 10 — The frontend for stage runs and stale Outputs

**Files**
- `frontend/src/api/client.ts` 310–331: `startStageRun`, `getStageRunPlan`. `frontend/src/api/runTypes.ts`: `StageRunRecord`, `StageRunPlan`, `StaleNote`.
- `frontend/src/store/runStore.ts` 14–21 (`RunFilter.kind` gets `'workflow'`, the default), 104–111 (`stageSummary`).
- `frontend/src/canvas/stages.ts` 33–43: `stageOutputsOf(stage, runs)`.
- `frontend/src/canvas/stale.ts` (new).
- `frontend/src/canvas/nodes/AgentNode.tsx`: `OutputRow` (49–87, the stale badge), `AgentStages` (153–363: the Run icon first in `wf-row-actions` 291; the rows use `runsForAgent(...)`), `AgentNode` (396–475: pass `model` and the live workflow run).
- `frontend/src/inspector/StageRun.tsx`, `OutputInfo.tsx` (new); `Inspector.tsx` (179–211: the Output branch uses `OutputInfo`; a `stage` branch uses `StageRun`).
- `frontend/src/inspector/AgentSettings.tsx` 87 (`live` counts workflow runs), 205 (the `stage` badge).
- `frontend/src/runs/runActions.ts` 17–18 (`canResume`: `agent` or `stage`); `frontend/src/runs/RunsPanel.tsx` 82 (badge, detail line); `frontend/src/console/Console.tsx` 48–51; `frontend/src/projects/status.ts` 13–22 (no change of text; a test that a stage run gives `Running · stage 20 (2 of 3)`).
- `frontend/src/app.css`: `.wocai-node-stale` with the warning tone token of `tokens.json` (a word, not colour alone).
- Tests: `runStore.test.ts`, `stages.test.ts`, `stale.test.ts`, `AgentNode.test.tsx`, `StageRun.test.tsx`, `OutputInfo.test.tsx`, `Inspector.test.tsx`, `RunsPanel.test.tsx`, `Console.test.tsx` (or the existing Console test), `projects/status.test.ts`, `parseRunLog.test.ts`.

**Interfaces**
- `api.startStageRun(p: string, agent: string, stage: string): Promise<RunView>`; `api.getStageRunPlan(p: string, agent: string, stage: string): Promise<StageRunPlan>`.
- `RunFilter { kind?: RunView['kind'] | 'workflow' | 'any' }`; default `'workflow'` (`agent` and `stage`).
- `stageSummary(run)`: a stage run → `${run.stage_run.stage} · stage run`.
- `stageOutputsOf(stage: NodeView, runs: RunView[]): string[]`: the newest run (in the given newest-first list) whose `stages` hold that folder.
- `staleSentence(note: StaleNote, name: string): string` (the backend's text; times through `formatWhen`).
- `StageRun({ projectId, stage }: { projectId: string; stage: NodeView })`: fetches the plan on mount and when the key `runsForAgent(runs, agentPath, { kind: 'any' }).map(r => r.run_id + r.status).join()` changes.
- `OutputInfo({ projectId, node }: { projectId: string; node: NodeView })`: fetches the agent's runs on mount (as `OutputPin` did).

- [ ] Write the failing tests:
```ts
it('defaults the run filter to agent and stage runs')                       // runStore
it('stageSummary names a stage run as one stage')                           // Review Focus 5: '20-classify · stage run'
it('stageOutputsOf takes the newest workflow run that ran the stage')       // Review Focus 5
it('builds the stale sentence')                                             // stale.ts
it('shows a Run icon first on each stage row and starts a stage run')       // AgentNode: aria-label 'Run stage 20-classify alone'
it('disables the Run icon with the reason: no model, or a live workflow run')
it('shows the server refusal as a toast')
it('shows the stale badge with its sentence and no missing state on an Output row')
it('StageRun shows the source line, the first-stage line, the refusal and the warnings, and fetches again on run.changed')
it('OutputInfo shows the run line, the placeholder text and the stale sentence')
it('the Runs panel shows the stage badge, the source line and Resume for a failed stage run')
it('the Console label names the stage run')
it('the status line of a running stage run gives its position')
it('parseRunLog keeps copy and warn lines as events under no stage')
```
- [ ] Run: `cd frontend && npx vitest run src/store/runStore.test.ts src/canvas/stages.test.ts src/canvas/stale.test.ts src/canvas/nodes/AgentNode.test.tsx src/inspector/StageRun.test.tsx src/inspector/OutputInfo.test.tsx src/runs/RunsPanel.test.tsx src/console/parseRunLog.test.ts`. Expect: fail.
- [ ] Implement.
- [ ] Run again, then `cd frontend && npm test` and `cd frontend && npx tsc -b`. Expect: pass.
- [ ] Commit: `git add frontend/src/api/client.ts frontend/src/api/runTypes.ts frontend/src/store/runStore.ts frontend/src/canvas/stages.ts frontend/src/canvas/stale.ts frontend/src/canvas/nodes/AgentNode.tsx frontend/src/inspector/StageRun.tsx frontend/src/inspector/OutputInfo.tsx frontend/src/inspector/Inspector.tsx frontend/src/inspector/AgentSettings.tsx frontend/src/runs/runActions.ts frontend/src/runs/RunsPanel.tsx frontend/src/console/Console.tsx frontend/src/app.css` plus the test files. Message: `Pass 8 T10: the stage-row Run icon, the stage pane, stale Outputs and the stage badge`.

## Task 11 — Save a copy in the frontend (C27, Q1)

**Files**
- `frontend/src/windows/copyStamp.ts` (new); `frontend/src/api/client.ts` (`saveCopy`); `frontend/src/windows/FileWindow.tsx` 1 (import `CopyPlus`), 495–506 (the button after Run, before VS Code). Tests `copyStamp.test.ts`, `FileWindow.test.tsx`.

**Interfaces**
- `localStamp(date: Date): string`: `YYYY-MM-DD-HHMM` from `getFullYear`, `getMonth() + 1`, `getDate`, `getHours`, `getMinutes`, each zero-padded. **Local time, never UTC.**
- `api.saveCopy(p: string, path: string, stamp: string): Promise<SavedCopy>` → `POST /api/projects/{p}/copy` with `{ path, stamp }`.
- The button: `className="wc-icon-btn"`, `aria-label="Save a copy"`, the titles of Global Constraints; disabled while `win.dirty` or while its request runs; on success `replaceFromServer(res.project)` and the toast `Saved a copy as ${res.path}.`; on a refusal the error toast with `errorMessage`. It shows in every file window (text, Markdown, image, binary, `runs/`). The window stays on its file.

- [ ] Write the failing tests:
```ts
it('makes the stamp from the local time')     // vi.setSystemTime with TZ=Europe/Bucharest in the test env, or a Date built from local parts: new Date(2026, 9, 25, 14, 32) -> '2026-10-25-1432'
it('pads month, day, hour and minute')         // new Date(2026, 0, 5, 3, 7) -> '2026-01-05-0307'
it('shows Save a copy in each file window, also for a run file and a binary file')
it('disables Save a copy while the window has unsaved text, with the reason')
it('sends the path and the local stamp, and shows the success toast with the path')
it('shows the server refusal as an error toast and is enabled again after it')
```
- [ ] Run: `cd frontend && npx vitest run src/windows/copyStamp.test.ts src/windows/FileWindow.test.tsx`. Expect: fail.
- [ ] Implement.
- [ ] Run again, then `cd frontend && npm test` and `cd frontend && npx tsc -b`. Expect: pass.
- [ ] Commit: `git add frontend/src/windows/copyStamp.ts frontend/src/windows/copyStamp.test.ts frontend/src/windows/FileWindow.tsx frontend/src/windows/FileWindow.test.tsx frontend/src/api/client.ts`. Message: `Pass 8 T11: Save a copy in each file window, with the browser's local time`.

## Task 12 — BUG-045: the settings controls wait for the load (C17)

**Files**
- `frontend/src/store/userStore.ts` 15–27 (`loadError`), 61–71 (`load` sets and clears it), 73–85 (the `patch` guard); `useUserSettingsReady` (exported from the same file).
- `frontend/src/design/SegmentedControl.tsx`: a `disabled` prop.
- `frontend/src/settings/AppearanceSection.tsx` 48–117; `frontend/src/settings/AssistantSection.tsx`; `frontend/src/assistant/ModelPicker.tsx`; `frontend/src/setup/Setup.tsx` (the Assistant-model step).
- Tests: `userStore.test.ts`, `AppearanceSection.test.tsx`, `ModelPicker.test.tsx`, `AssistantSection` test (new or existing in `SettingsSheet.test.tsx`).

**Interfaces**
- `UserState.loadError: string | null` (set from `errorMessage(failure)` on a failed load, null on a good one; `loaded` keeps its meaning).
- `patch`: `if (get().settings === null) { push toast 'Your settings have not loaded yet.'; return }` before any request.
- `useUserSettingsReady(): { ready: boolean; loading: boolean; error: string | null }` (`ready = settings !== null`, `loading = !loaded`).
- `SegmentedControl` prop `disabled?: boolean` (every segment disabled).
- AppearanceSection: not ready → controls and swatches disabled with the note `Loading your settings…`; error → `Your settings could not be loaded: {error}.` and a `Try again` button that calls `load`.

- [ ] Write the failing tests:
```ts
it('a patch before the load sends nothing and says why')          // userStore: patchMySettings not called; the toast
it('a failed load sets loadError and a later good load clears it')
it('the appearance controls are disabled before the load and a click sends nothing')
it('after the load a choice sends the saved values plus the change')
it('a failed load shows the error and Try again loads again')
it('the model picker is disabled before the load')                 // ModelPicker, AssistantSection, Setup step
```
- [ ] Run: `cd frontend && npx vitest run src/store/userStore.test.ts src/settings/AppearanceSection.test.tsx src/assistant/ModelPicker.test.tsx`. Expect: fail.
- [ ] Implement.
- [ ] Run again, then `cd frontend && npm test` and `cd frontend && npx tsc -b`. Expect: pass.
- [ ] Commit: `git add frontend/src/store/userStore.ts frontend/src/design/SegmentedControl.tsx frontend/src/settings/AppearanceSection.tsx frontend/src/settings/AssistantSection.tsx frontend/src/assistant/ModelPicker.tsx frontend/src/setup/Setup.tsx` plus the test files. Message: `Pass 8 T12: BUG-045: the settings controls wait for the user's settings`.

## Task 13 — The e2e steps, the docs, the full suites

**Files**
- `frontend/e2e/happy-path.spec.ts` after 149–161 (C18). The mock (`backend/tests/e2e_backend.py` 51–65) needs no change: it finds the run folder line, and a stage run of `10-extract` (the only stage) has no source.
- `.docs/architecture.md`: every pin part (lines ~25, 36, 231–232, 374, 425, 591, 612, 759–774, 989, 1109–1114, 1225, 2203, 2291–2298, 2326, 2070); the run part (`kind` stage, `stage_run`); the Output resolution part (the rule, stale); the repo layout (`stage_run.py`, `outputs.py`, `sizes.py`, `StageRun.tsx`, `OutputInfo.tsx`, `copyStamp.ts`; no `OutputPin.tsx`); the routes (`stage-runs`, `stage-runs/plan`, `copy`; no `outputs/pin`); the test list.
- `Wocai/USER-GUIDE.md`: a short "Run one stage" part; a short "Keep a version of a file" part (Save a copy, the name in your local time, and how to drag the copy onto the canvas and wire it as an Input); delete the sentence at ~353 ("The pin of each Output is cleared …"); the upgrade note of the design ("An export made before this version does not import; export the project again. An agent.json can still hold a pin key; it does nothing, and the next change of the agent's settings removes it.").
- `.claude/CLAUDE.md`: the Phase 5 status ("Output pinning", ~60) and a Pass 8 sentence (stage runs, pins removed, Save a copy, BUG-045, CR-019).
- `.docs/todo.md` → `.docs/todo_done.md`: TASK-069, BUG-045; give CR-019 its state.

- [ ] Add the two e2e steps:
```ts
// 10. A stage run: the Run icon of the stage row, then the run with the stage badge.
await page.getByRole('button', { name: 'Run stage 10-extract alone' }).click()
await expect(page.getByTestId('runs-panel').getByText('stage 10-extract')).toBeVisible({ timeout: 30_000 })
// 11. Save a copy of the docked Output's file.
await output.dblclick()
await win.getByRole('button', { name: 'Save a copy' }).click()
await expect(page.getByText(/Saved a copy as files\/report-\d{4}-\d{2}-\d{2}-\d{4}\.md\./)).toBeVisible()
// the copy is in the Files panel under files/, marked "Not on canvas"
```
- [ ] Compare the docs and `Wocai/SPEC.md` (CR-019, as the other agent wrote it) with what was built: S1–S13, and Q1 (the browser's local stamp; S4 must not say UTC). Name each difference to the user. Do not edit SPEC in this task.
- [ ] Run `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`, `cd frontend && npm test`, `cd frontend && npx tsc -b`, `cd frontend && npm run e2e`. Expect: pass.
- [ ] Commit: `git add frontend/e2e/happy-path.spec.ts .docs/architecture.md Wocai/USER-GUIDE.md .claude/CLAUDE.md .docs/todo.md .docs/todo_done.md`. Message: `Pass 8 T13: e2e steps and docs for stage runs, pins removed and Save a copy; TASK-069 and BUG-045 done`.

---

## Self-review

**Design coverage**

| Design part | Task |
|---|---|
| Intent, Goals 1–3 (one stage, one line of work, no invented input) | 4, 7 |
| Goal 4 (derived, not stored) | 6 |
| Goal 5 (one write path, authors) | 5 (`CopyRunFiles`, agent_run), 9 (`SaveCopy`, user) |
| Goal 6 (same engine) | 7: `_drive` with one stage, no new loop branch |
| Goal 7 (human and Assistant) | 7, 8 |
| Goal 8 (no pin) | 1, 2, 13 |
| Goal 9 (Save a copy) | 9, 11 |
| Goal 10 (no tokens) | every task |
| Non-goals | no chain run, no workspace copy (4), no stale mark on rows/edges/downstream nodes (10 shows it on Output rows only), no new event (8), no migration (1), no Files-panel menu item, no Assistant tool (9, 8) |
| Anti-goals | invented file 4, 7; mixed lines 4 (one source); a moved Output that the stage did not make 6; a link 5, 9; second writer 5 (store command); stored stale 6; a refused start leaves a folder 7; a dead pin 1, 2, 13; an overwrite or a store-owned target 9 |
| §1 Terms, §2 source rule, §2.1–2.3 | 3, 4 |
| §3 the copy | 5, 7 |
| §4 the record, header, context | 3, 7 |
| §5 Output resolution | 6 |
| §6 first stage | 4, 7 |
| §7 stale | 6, 7 (downstream), 10 |
| §8 lifecycle, Resume, Cancel, Delete, status, not declared | 6, 7 |
| §9 API and events | 8, 9 |
| §10 Assistant | 1, 6, 8 |
| §11 frontend | 2, 10, 11 |
| §D7 removal | 1, 2, 13 |
| §D8 Save a copy (with Q1) | 9, 11 |
| BUG-045 | 12 |
| Unit tests | 3, 4, 5, 6, 9 |
| Store and command tests | 5, 9 |
| Removal tests | 1, 2 |
| Integration 1–13 | 1–9, 11, 12: 7 · 10: 8 · 13: 9 |
| API tests | 8, 9 |
| Frontend tests | 2, 10, 11, 12 |
| E2E (C18) | 13 |
| Left to the builder | module split as the design says; streaming primitive 5; status code 8; `SavedCopy` 9; wording: Global Constraints; badge token 10; openapi 1, 3, 6, 8, 9; housekeeping 13 |
| SPEC S1–S13 | written by the other agent; checked in 13 |

| Call | Task | Call | Task | Call | Task |
|---|---|---|---|---|---|
| C1 | 10 | C11 | 6 | C21 | 1 |
| C2 | 5, 7 | C12 | 6, 7, 10 | C22 | 1 |
| C3 | 7 | C13 | 3, 6 | C23 | 1, 6 |
| C4 | 7 | C14 | 7 | C24 | 9 |
| C5 | 6 | C15 | 8, 10 | C25 | 9 |
| C6 | 4 | C16 | 8 | C26 (as Q1 changed it) | 9, 11 |
| C7 | 4 | C17 | 12 | C27 | 11 |
| C8 | 4 | C18 | 13 | C28 | 8 (no tool) |
| C9 | 4, 5 | C19 | 3, 6 | C29 | 9 |
| C10 | 7 | C20 | 4 | | |

**Type consistency.** `RunKind` and `WORKFLOW_KINDS` live in `store/runstate.py`; the manager, the store, `outputs.py` and the planner import them. `CopiedStage` and `StageRunRecord` are records in the store; the planner makes them, the manager writes them through `WriteRunState`, the frontend reads them through `RunView` (`generated.ts`). `StageRunPlan`, `PlannedStage` and `Refusal` are the planner's and also the plan route's response model. `StaleNote` is a store type (`store/outputs.py`), on `NodeView.stale`, in `Wiring.stale`, and in the frontend through `generated.ts`; `stale_sentence` and `staleSentence` give the same text. `CopyRunFiles.paths` are this run's paths; `source_path` derives the source (P9), the same rule in the planner, the copy and Resume. `SaveCopy.stamp` and `CopyBody.stamp` share `check_stamp`. `size_text` and `formatSize` follow one rule.

**Proportion.** Thirteen tasks. The pin removal comes first and is split into a backend and a frontend task that go together (P1). The records and the pure planner come before any behavior. The copy has its own task because of its thread path and its refusals. The read side (resolution, stale) comes before the run manager, because the integration tests of Task 7 assert on Outputs. The two frontend features are separate tasks, and BUG-045 is separate because it is a different defect. Function bodies are not written out; only the texts, the limits and the name rules are exact.

---

## Design points that are wrong or under-specified (for the user)

1. **The stamp (Q1).** The design body still says "UTC, set by the server" in §D8 "The stamp", the route paragraph, C26, Risks and S4. The approved answer to Q1 overrides it: the browser sends `stamp`, and the server checks only its form. This plan follows Q1; CR-019 S4 must say "local time" too.
2. **A declared run record would overwrite the new run's records.** `finish_stage` accepts any path in the run folder, also `run.json`, `run-report.md` and `run.log`. The plan leaves them out with a warning (W-record) and the copy refuses such a target (P4). The design does not name the case.
3. **The copy blocks the backend.** `apply` runs file handlers on the event loop. A 1 GiB copy would stop every WebSocket and every other project for seconds. The plan runs `CopyRunFiles` in a thread inside `apply`, with a cancel that waits for the thread (P3). The other choice is lower limits.
4. **The stale sentence needs a date that the note does not hold.** "From the results of 20-classify of <date>" needs `made_at(R, N)`. The plan adds `StaleNote.based_on` (P7).
5. **The two refusal examples word two stages differently** ("10-extract and 20-classify", "10-extract to 20-classify"). The plan uses one rule: "and" for two, "to" for three or more (P12).
6. **W-newer's advice is right only when the next stage is the last needed one.** With more stages between, "run stage 20-classify first" is not enough. The plan uses "run the stages {k+1} to {last} one at a time first" for that case.
7. **No per-file limit message.** The design gives the 1 GiB message only. The plan adds R-file (P14).
8. **The first stage's context line** is not given. The plan uses "This is the first stage, so there are no earlier results."
9. **"The run index refreshed" in the `CopyRunFiles` tests.** The copies are not `run.json` files, so nothing in the index changes. The plan tests that the index still names the run correctly.
10. **A false `(INTERRUPTED)` section at Resume.** A backend stop during the copy (or between two stages of a full run) leaves a stage with 0 attempts, and `_prepare_resume` writes an interrupted section for it. The plan writes it only when `attempts > 0` (P18). This also changes full runs a little.
11. **The plan route's error shape.** The design says the route returns `refusal`; it does not say which errors are a refusal in the body and which are an HTTP error. The plan: every check's refusal in the body (200); a missing project 404 (P8).
12. **"Renamed or moved" sentence.** The design does not say when it is added. The plan adds it when no workflow run of the agent ever had a stage of that folder name (P15).
13. **The size unit.** The design's "12.4 MB" and "1 GiB" mix units. The plan mirrors the frontend's `formatSize` (binary, labelled KB/MB/GB) for sizes and keeps "256 MiB" and "1 GiB" for the limits (P13).
14. **The Run button in `AgentSettings.tsx` counts agent runs only** (`kind === 'agent'`, line 87). With C3 it must count stage runs too, or it offers a Run that the server refuses. The plan changes it (Task 10).
15. **`get_canvas`'s `latest_run`** takes agent runs only today. The plan takes the newest workflow run and adds `kind` (P17).

Relevant files (read for this plan):
- D:\Projects\Wocai_Opus_5_0\.docs\plans\pass-8-stage-run-design.md
- D:\Projects\Wocai_Opus_5_0\.docs\plans\pass-7-context-compaction.md (the format)
- D:\Projects\Wocai_Opus_5_0\backend\wocai\store\runstate.py, store.py, tx.py, confined.py, paths.py, mirror.py, history.py, export.py, project_import.py, transfer_format.py
- D:\Projects\Wocai_Opus_5_0\backend\wocai\store\commands\agents.py, runs.py, files.py, base.py, __init__.py
- D:\Projects\Wocai_Opus_5_0\backend\wocai\runtime\runs.py, context.py, report.py, wiring.py, scope.py, tools.py
- D:\Projects\Wocai_Opus_5_0\backend\wocai\api\runs.py, files.py, graph.py, objects.py; backend\wocai\main.py
- D:\Projects\Wocai_Opus_5_0\backend\wocai\assistant\tools.py, prompt.py
- D:\Projects\Wocai_Opus_5_0\backend\tests\e2e_backend.py
- D:\Projects\Wocai_Opus_5_0\frontend\src\canvas\nodes\AgentNode.tsx, canvas\stages.ts, store\runStore.ts, store\userStore.ts, inspector\Inspector.tsx, inspector\OutputPin.tsx, inspector\OutputsEditor.tsx, windows\FileWindow.tsx, settings\AppearanceSection.tsx, api\client.ts, console\Console.tsx, console\parseRunLog.ts, projects\status.ts, files\format.ts
