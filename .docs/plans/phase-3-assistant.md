# Wocai Phase 3 (Assistant) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A chat panel beside the canvas where "add an extractor agent wired
to this PDF and run it" and "look at what failed and fix it" each work
end-to-end in one conversation — with every Assistant mutation going through
the same write path the UI uses, authored by the turn that made it.

**Architecture:** One new package, `wocai.assistant`, behind the seams Phase
2 left marked. An Assistant turn runs on the **same** `run_loop` an agent
stage runs on, with a different `Toolset` (`AssistantToolset`: canvas,
authoring and run tools) and a different system prompt. Every mutation is a
`ProjectStore.apply(command, Author(kind="assistant", id=<turn-id>))` — the
same commands the HTTP routes apply, so the Assistant's edits and a user's
edits are indistinguishable except by author, and Phase 4 groups a turn's
writes into one transaction by `(kind, id)` without touching this phase's
code. Turn progress reaches the panel as `assistant.changed` events on the
existing `/ws` hub, one per model reply, tool call and result — the
`run.changed` discipline, whole view, replace not reconcile. The
conversation is persisted per project in a store-owned `assistant/` folder
(human `transcript.md`, machine `transcript.jsonl`, trail `assistant.log`).

**Tech Stack:** Python 3.12, FastAPI, pydantic v2, asyncio, pytest,
pytest-asyncio (`asyncio_mode = "auto"`) · React 19, TypeScript, Zustand 5,
vitest · Docker Compose (dev). No new dependencies.

**Spec:** [`Wocai/SPEC.md`](../../Wocai/SPEC.md) — authoritative. Sections
governing this phase: §6 (the Assistant), §2 (object model), §3 (files),
§5 (the engine it reuses), §7 (the transaction seam), §9 (API/WS), §11, §12,
§13, §14 (the greeting), §15. Supporting context:
[`.docs/architecture.md`](../architecture.md),
[`.docs/plans/phase-2-runtime.md`](phase-2-runtime.md) (its "Notes for the
executor" names exactly where Phase 3 hooks in),
[`.docs/plans/phase-2-exit-test.md`](phase-2-exit-test.md),
`.claude/rules/rules.md`. The design was worked out with the architect agent
on 2026-09-16 and the user ruled on its spec deltas the same day (CR-003 in
`.docs/todo_done.md`).

**Delivers:** TASK-027, TASK-028, TASK-029, TASK-030, TASK-031, TASK-032 and
DOCS-002 from [`.docs/todo.md`](../todo.md), plus the fix for BUG-008.

---

## Global Constraints

Carried over from the Phase 2 plan, unchanged unless marked.

- **No git in this repository, ever.** Tasks end with a *checkpoint* (run the
  full suite), never a commit. Do not run `git init`, `git add` or `git commit`.
- **The container is the source of truth for test results.**
  `docker compose -f docker-compose.dev.yml run --rm backend pytest`. Frontend:
  `cd frontend && npm test && npx tsc -b --noEmit`.
- **`wocai.store` and `wocai.runtime.executor` are the only modules that may
  call `open()`, `pathlib` write methods, `os.replace`, `shutil` or `os.mkdir`.**
  Nothing in `wocai/assistant/` touches disk. It reads through
  `ProjectStore` and writes through `ProjectStore.apply`.
- **Every mutating route takes `author: Author = Depends(current_author)`.**
  `backend/tests/test_api.py` pins the count in `MUTATING_ROUTE_COUNT` (29
  today) and lists the router modules — **this phase adds two mutating routes
  in `api/assistant.py`; Task 7 updates both the constant (31) and the module
  tuple in the same step it adds the routes.**
- **Assistant writes carry `Author(kind="assistant", id=<turn-id>)`** *(new)*.
  Runtime writes keep `agent_run` + run id; user-driven writes keep the
  default `Author()`. The person who typed the message is recorded on the
  turn (`TurnRecord.requested_by`), not on the writes. This is the Phase 4
  transaction seam: one turn's writes all share one `(kind, id)`.
- **The Assistant has no script executor and no `run_script` tool** *(new)*.
  It designs and repairs; agents execute. `wocai/assistant/` imports nothing
  from `wocai.runtime.executor`.
- **The Assistant never reaches `/data/config`** *(new)*. `AssistantToolset`
  holds a `ConfigStore` only to read `list_models()` labels and
  `app_settings()`; no tool reads or writes config, and no path outside the
  project resolves (`resolve_in_project` fails closed).
- **No secret ever leaves the backend, and none ever enters a project
  folder.** The system prompt lists model *labels and names* only — it is
  built from `ModelView`, which carries no key.
- **No automated test may spend a real token.** Every test in this plan runs
  against `backend/tests/fake_llm.ScriptedModel`. There is no live smoke in
  this plan; the Phase 3 exit test is fully automated (SPEC §15).
- **A text reply with no tool call ends an Assistant turn** *(new, CR-003
  delta 4)*. `run_loop(text_ends_loop=True)`. Agent stages keep the nudge —
  the flag defaults to `False` and Task 2 proves both.
- **One live Assistant turn per project** *(new, CR-003 delta 6)*. A second
  `POST .../assistant/turns` while one is live is `409 turn_in_progress`.
- **Stage folders keep gap numbering** (`10-`, `20-`, `30-`); the Assistant's
  system prompt teaches it and `CreateStage` enforces it.
- **`{{TODO: ...}}` is reserved project vocabulary.** Never write it into a
  generated file, a prompt or a plan artifact.
- **Paths in API calls travel as query parameters**; tool paths are
  project-relative, exactly as the agent's are.
- Error envelope unchanged: `{"error": {"code", "message", "detail"}}`. This
  phase adds one code, `turn_in_progress` (409), registered in
  `main.py`'s `_STATUS_FOR_CODE` in Task 7, the task that first raises it.
- **Every timestamp is UTC, ISO-8601, `Z`-suffixed.** Turn ids are
  `YYYYMMDD-HHMMSS` UTC with `-2`, `-3` … on a same-second collision, exactly
  like run ids, so they are valid path segments and sort chronologically.
- **`assistant/` is a store-owned top-level folder** *(new, CR-003 delta 1)*,
  beside `canvas.json` and `history/` in `_STORE_OWNED`. `WriteFile`,
  `CreateScript`, `RepointNode` and the Assistant's own `write_file` refuse
  it; only the two transcript commands of Task 3 write there.

---

## Design decisions (ruled 2026-09-16, CR-003)

**Engine reuse.** A turn is `run_loop(adapter, messages, AssistantToolset,
Budget, observer)` with two small, deliberate changes to `runtime/loop.py`
(Task 2): `text_ends_loop` and `LoopEvent.content`. Budget = the app
defaults (`Defaults.max_iterations`, `Defaults.stage_token_budget`) per turn;
no new knobs. The adapter is `models.adapter_for(app_settings().assistant_model)`,
resolved fresh per turn; `None` → `409 model_not_configured`.

**Toolset boundary.** Fourteen tools. Every mutation maps onto an existing
store `Command`; the route-layer guard `assert_no_live_run` is called before
the same commands the routes guard. `write_file` refuses five names (CR-003
delta 2): the three `RUNTIME_OWNED` files inside any run folder,
`agents/<a>/agent.json` (use `update_node(model=…)`, which validates the
label against the registry), and the store-owned `canvas.json`, `history/`,
`assistant/` (already refused by `assert_writable`). `add_node(type="input")`
is refused (delta 8, deferred to TASK-036).

**Streaming.** Event-level over `/ws` (delta 3): `assistant.changed` carries
the whole `TurnView` on turn start, on every loop event, and on turn end. No
token streaming; `ModelAdapter.stream()` stays an open seam.

**Transaction seam.** `Author(kind="assistant", id=<turn-id>)` on every apply
(delta 9). The changelog is built server-side from the turn's `Change` list
and delivered in `TurnView.changelog`.

**Persistence.** `projects/<p>/assistant/transcript.md` (one `## Turn <n>`
section per finished turn), `transcript.jsonl` (one `TurnRecord` per line),
`assistant.log` (loop trail, `log_line` format). Prior turns reach the model
as text only — user message and final reply, last 20 (delta 12).

**Frontend.** A dockable panel (right / bottom / hidden), `assistantStore` in
the `runStore` shape, a static client-side greeting on a project with no
turns (§14), and one fix to the built frontend: the inspector's `FilePane`
re-fetches an open file when a `file.changed` event names it and the draft
is clean (delta 11).

**Accepted risk, stated plainly.** The Assistant can delete before undo
exists (Phase 4). No code limit (SPEC §12 hands Assistant mistakes to undo,
not to restrictions); `remove_node` keeps backing files unless the user asks,
the prompt says so, and the changelog names every path touched (delta 10).

### Spec deltas — ruled by the user on 2026-09-16

`Wocai/SPEC.md` is amended in Task 10, after the behavior exists, for the
four rows marked "Yes".

| # | Point | Spec says | This plan does | Ruling | Amends SPEC.md |
|---|---|---|---|---|---|
| 1 | Transcript on disk | §3: two app-managed files | An app-managed, store-owned `assistant/` folder: `transcript.md`, `transcript.jsonl`, `assistant.log` | Approved (memory proper is TASK-048, later) | Yes (§3) |
| 2 | What the Assistant may write | §6: "any project file" | Any project file except the three runtime-owned run files, `agent.json`, and the store-owned `canvas.json`, `history/`, `assistant/` | Approved | Yes (§6) |
| 3 | "Streaming" | §9 "Assistant stream", §15 "streaming" | Event-level streaming over `/ws`; no token streaming in v1; `stream()` stays an open seam | Approved | Yes (§9, §15 wording) |
| 4 | How a turn ends | silent | A reply with no tool call ends the turn (`text_ends_loop=True`) | Accepted as a plan decision | No |
| 5 | Run tools | §6 table: `start_run`, `get_run_status`, read reports | Adds `resume_run` and `wait_for_run` | Approved | Yes (§6 table) |
| 6 | Concurrency | silent | One live turn per project; `409 turn_in_progress` | Accepted | No |
| 7 | Turn rails | §11: per-stage rails | The same app defaults per turn | Accepted | No |
| 8 | Input nodes from the Assistant | §6 `add_node` unqualified | `add_node(type="input")` refused; a file written under `files/` surfaces in the unplaced tray; placing it is TASK-036 | **Deferred** | No |
| 9 | Author of Assistant writes | §7: "user / Assistant / …" | `Author(kind="assistant", id=<turn-id>)` | Accepted | No |
| 10 | Deletes before undo exists | §12 | No code limit; `remove_node` keeps files by default; prompt says delete only when asked | Accepted as a risk | No |
| 11 | Inspector follows Assistant edits | §4 "animate in as they happen" | `FilePane` re-fetches on `file.changed` when the draft is clean | Accepted (a gap in the built UI) | No |
| 12 | Prior turns in context | silent | Text only, last 20 turns | Accepted | No |

---

## File Structure

**Backend — new files under `backend/wocai/`**

| File | Responsibility |
|---|---|
| `store/author.py` | `Author`, moved verbatim out of `commands.py` and re-exported there, so `transcript.py` can import it without a cycle. |
| `store/transcript.py` | `Change`, `Step`, `TurnRecord`, `TurnView`; the `assistant/` folder's file names; `assistant_dir()`, `turn_section()`. Data shapes only, no I/O. |
| `assistant/__init__.py` | empty package marker |
| `assistant/placement.py` | `next_position(view, kind, agent)`: where a node the Assistant adds without a position goes. Pure. |
| `assistant/tools.py` | `ASSISTANT_TOOL_SPECS`, `AssistantToolset` (fourteen tools), the `write_file` denylist. **Every mutation is a `store.apply`.** |
| `assistant/prompt.py` | `HOUSE_STYLE`, `WORKING_AGREEMENT`, `build_turn_context(...)`. Pure. |
| `assistant/changelog.py` | `summarize(changes) -> str`. Pure. |
| `assistant/service.py` | `AssistantService`: mints turn ids, runs a turn as a background task, observes the loop, writes the transcript, emits `assistant.changed`, cancels. |
| `api/assistant.py` | three routes: list turns, start a turn, cancel a turn. |

**Backend — modified**

| File | Change |
|---|---|
| `runtime/loop.py` | `run_loop(..., text_ends_loop: bool = False)`; `LoopEvent.content: str \| None` |
| `runtime/runs.py` | `RunManager.wait(project, agent, run_id, timeout_s) -> RunState`; `RunManager.assert_no_live_run(project, agent=None)` (the guard moves here from the route layer) |
| `api/objects.py` | its module-level `assert_no_live_run` delegates to the run manager's; routes unchanged |
| `store/commands.py` | BUG-008 in `_create_script`; `Author` imported from `store/author.py` and re-exported; two new file-table commands `AppendAssistantLog`, `RecordAssistantTurn` |
| `store/paths.py` | `"assistant"` in `_STORE_OWNED` |
| `store/store.py` | `list_turns(project) -> list[TurnRecord]` |
| `main.py` | build `AssistantService`, broadcast `assistant.changed`, register `turn_in_progress` |
| `api/deps.py` | `get_assistant` |
| `api/__init__.py` | include the new router |
| `tests/test_api.py` | `MUTATING_ROUTE_COUNT = 31`; module tuple gains `assistant` |
| `tests/fake_llm.py` | `from_last_result(fn)` helper |

**Backend — must NOT change:** `runtime/tools.py` (`AgentToolset`),
`runtime/scope.py`, `runtime/context.py`, `runtime/executor.py`,
`runtime/wiring.py`, `runtime/report.py`, `models/*`, `store/config.py`,
`store/canvas.py`, `store/runstate.py`.

**Frontend — new files under `frontend/src/`**

| File | Responsibility |
|---|---|
| `api/assistantTypes.ts` | `Change`, `Step`, `TurnView` wire types |
| `store/assistantStore.ts` (+ `.test.ts`) | turns by id, `seq` high-water mark, dock state, resync |
| `assistant/AssistantPanel.tsx` | the dock: header, turn list, composer |
| `assistant/TurnItem.tsx` (+ `.test.tsx`) | one turn: user text, steps, reply, changelog, spend |
| `assistant/Composer.tsx` | textarea + Send / Cancel |
| `assistant/Greeting.tsx` | the §14 greeting on a project with no turns |

**Frontend — modified:** `api/types.ts` (`WsEvent.type`), `api/client.ts`
(`listTurns`, `startTurn`, `cancelTurn`), `api/ws.ts` (route
`assistant.changed`; resync turns on open), `api/ws.test.ts`, `App.tsx`
(mount the panel), `app.css` (grid), `inspector/Inspector.tsx` (`FilePane`
refresh), `store/canvasStore.ts` (`lastFileChange`), `canvas/Canvas.tsx`
(Script drop onto an Agent → workspace, BUG-008).

**Docs — new:** `.docs/conventions.md` (DOCS-002). **Docs — modified:**
`Wocai/SPEC.md` (four approved deltas), `.docs/architecture.md`,
`.docs/todo.md`, `.docs/todo_done.md`, `.claude/CLAUDE.md`.

---

## Shared shapes (defined in Task 3, used everywhere after)

```python
# backend/wocai/store/transcript.py
class Change(BaseModel):
    command: str               # "CreateAgent", "WriteFile", "start_run", …
    summary: str               # "added Agent 'extractor'"
    paths: list[str] = []      # project-relative paths touched
    node_id: str | None = None

class Step(BaseModel):
    kind: Literal["reply", "tool_call", "tool_result", "end"]
    iteration: int
    text: str                  # capped at STEP_TEXT_CAP (200) characters
    tool: str | None = None
    is_error: bool = False

class TurnRecord(BaseModel):
    turn_id: str
    project: str
    status: Literal["running", "finished", "failed", "cancelled"] = "running"
    created_at: str
    finished_at: str | None = None
    requested_by: Author
    user_text: str
    reply_text: str | None = None
    changes: list[Change] = []
    changelog: str = ""
    usage: Usage = Usage()
    usage_known: bool = True
    iterations: int = 0
    reason: str | None = None

class TurnView(TurnRecord):
    steps: list[Step] = []     # live only; never persisted
```

Tool → command map (Task 4 and Task 5 implement it; Task 8 summarizes it):

| Tool | Store call | Guard before it |
|---|---|---|
| `get_canvas` | `store.get_project`, `store.agent_settings`, `store.stage_folders`, `store.list_runs(live=…)` | — |
| `add_node` | `CreateAgent` / `CreateStage` / `CreateScript` / `CreateOutput` | `CreateStage`: `assert_no_live_run(runs, p, agent)` |
| `update_node` | `RenameAgent` / `RenameStage` / `UpdateAgentSettings` / `ReorderStages` / `RepointNode` | rename, reorder: `assert_no_live_run` |
| `remove_node` | `RemoveNode` | `delete_backing` under `agents/`: `assert_no_live_run` |
| `connect` / `disconnect` / `move_node` | `Connect` / `Disconnect` / `MoveNode` | — |
| `read_file` / `list_files` | `store.read_file` / `store.list_dir` | — |
| `write_file` | `WriteFile` | the five-name denylist |
| `start_run` / `resume_run` | `runs.start` / `runs.resume` | inside the manager |
| `wait_for_run` / `get_run_status` | `runs.wait` / `store.read_run`, `store.list_runs` | — |

---
## Task 1: The conventions note (DOCS-002)

**Files:**
- Create: `.docs/conventions.md`
- Modify: `.claude/CLAUDE.md` (Context Files list), `.docs/todo.md`, `.docs/todo_done.md`

**Interfaces:**
- Consumes: `archive/extractor/pipeline.md`, `archive/extractor/stages/*/rules.md` (read-only reference)
- Produces: the twelve conventions Task 6 encodes as `HOUSE_STYLE` — the note and the constant must say the same things; Task 6's test checks key phrases from this note against the prompt.

- [ ] **Step 1: Read the source material**

Read `archive/extractor/pipeline.md` in full and the head (first 40 lines)
and the `## Amendments` tail of each of
`archive/extractor/stages/10-extract/rules.md`, `20-classify-type/rules.md`,
`50-report/rules.md`, `61-compare-essence/rules.md`. Do not modify anything
under `archive/`.

- [ ] **Step 2: Write `.docs/conventions.md`**

```markdown
# Wocai conventions — the house style

What Wocai's Assistant teaches, and what its scaffolds follow. Distilled from
the Req_Extractor pipeline in `archive/` (`extractor/pipeline.md` and
`extractor/stages/*/rules.md`), which is reference material only. Twelve
rules. `backend/wocai/assistant/prompt.py::HOUSE_STYLE` states the same
rules to the model; when one changes, change both.

1. **Stages are numbered with gaps.** `10-extract`, `20-classify`,
   `30-report`. A stage inserted later takes a number between its
   neighbours (`61-compare-essence` sits beside `60-compare` in the
   archive). Reordering renumbers folders; nothing else moves.
2. **One `rules.md` per stage.** Shape: a title `# Stage NN — <Title>`, a
   goal, the rules, and a "done when" line that names the output file. An
   optional `## Amendments` section at the end holds lessons learned and
   **overrides the body on conflict** — the body is not rewritten, the
   amendment is appended.
3. **A stage's rules name its output file and its schema.** The header
   row, the columns, the closed vocabulary of each column. A downstream
   stage reads that file by name; nothing is passed in memory.
4. **Outputs carry the stage number.** `10-items.csv`, `20-items.csv`. A
   stage reads the previous stage's numbered file and writes its own.
   File presence is the state: if the file exists, the stage is done.
5. **Stop and name what must run first.** A stage whose input is missing
   does not invent it, does not produce an empty output, and does not
   guess. It fails and names the stage that produces the missing file.
6. **No stage edits another stage's rules.** A lesson learned in stage 20
   goes into stage 20's Amendments, never into stage 10's rules.
7. **Two kinds of stage, one model.** A judgment stage reads and decides.
   A deterministic stage says "run this script, do not improvise". Both
   are a folder with a `rules.md`; the difference is what the rules say.
8. **Optional stages never block the main path.** They run only when
   their input is present, and the next stage reads the earlier file if
   the optional one did not run.
9. **Run-report discipline.** One `## Stage NN — <date>` section per stage
   attempt, appended, never rewritten. It records what was done and why:
   counts, scope decisions, judgment calls, anomalies, what went wrong on
   the way. Written to be true, never tuned to match expectations.
10. **Open judgment calls are recorded as questions.** A question a human
    can answer without the source document, with a suggested resolution
    and an action (decide / confirm). Not buried in prose.
11. **`soul.md` is identity; `rules.md` is the job.** The soul holds who
    the agent is, its style and standing constraints. A stage's rules hold
    one stage's job. The soul is not repeated in every stage.
12. **The trail stays on disk.** Failed attempts, intermediate files and
    scripts the agent wrote are not cleaned up. They are what a human
    reads to find out what happened.

What does not carry over from the archive: the Claude Code invocation
lines, the requirements-extraction domain (`REQ-`/`INF-` ids, the taxonomy),
and the `comparisons/` sets. Those were one pipeline's content, not the
house style.
```

- [ ] **Step 3: Register the note**

In `.claude/CLAUDE.md`, "Context Files (load on demand)", add after the
`.docs/todo_done.md` line:

```markdown
- `.docs/conventions.md` — the house style the Assistant teaches and the scaffolds follow (twelve rules distilled from `archive/`)
```

In `.docs/todo.md`, remove the DOCS-002 entry and set the DOCS tally to
`*Tally: 3 total (0 open, 3 done)*`. In `.docs/todo_done.md`, under
`## DOCS — Documentation`, add:

```markdown
### DOCS-002 — Extract the reusable conventions from `archive/` — *done <today's date>*

Delivered as `.docs/conventions.md`: twelve rules distilled from
`archive/extractor/pipeline.md` and the stage rules — numbered stages with
gaps, one `rules.md` per stage with an Amendments section that overrides the
body, outputs that carry the stage number, "stop and name what must run
first", no stage edits another's rules, judgment and deterministic stages
under one model, run-report discipline, judgment calls as questions, soul
versus rules, the trail stays on disk. Task 6 of the Phase 3 plan encodes
the same twelve in `wocai/assistant/prompt.py::HOUSE_STYLE`.
```

- [ ] **Step 4: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 467 passed, 1 skipped (nothing in code changed).

---

## Task 2: Deliberate Phase 2 changes — the loop, the run manager, BUG-008, the store-owned folder

Four small changes to Phase 2 code, each recorded here rather than made
opportunistically later. None changes what an agent stage does.

**Files:**
- Modify: `backend/wocai/runtime/loop.py`
- Modify: `backend/wocai/runtime/runs.py`
- Modify: `backend/wocai/store/commands.py:430-450` (`_create_script`)
- Modify: `backend/wocai/store/paths.py:49`
- Modify: `frontend/src/canvas/Canvas.tsx:286-296`
- Test: `backend/tests/test_agent_loop.py`, `backend/tests/test_run_manager.py`, `backend/tests/test_object_commands.py`, `backend/tests/test_paths.py`

**Interfaces:**
- Produces: `run_loop(..., text_ends_loop: bool = False)`; `LoopEvent.content: str | None`; `RunManager.wait(project: str, agent: str, run_id: str, timeout_s: float) -> RunState`; `_create_script` refusing owners outside `agents/<a>/workflow/<stage>/scripts` and `agents/<a>/workspace`; `"assistant"` in `_STORE_OWNED`.

- [ ] **Step 1: Write the failing loop tests**

Append to `backend/tests/test_agent_loop.py`:

```python
async def test_a_text_reply_ends_the_loop_when_the_caller_asks_for_that():
    """Phase 3. An Assistant turn has no finish_stage: the Assistant is done
    when it talks to the user. Agents keep the nudge — the flag is opt-in."""
    model = ScriptedModel([say("Built the extractor and wired it.")])
    tools = RecordingToolset({})
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        budget=plain_budget(),
        text_ends_loop=True,
    )
    assert outcome.status == "finished"
    assert outcome.report == "Built the extractor and wired it."
    assert outcome.iterations == 1
    assert tools.dispatched == []


async def test_the_flag_defaults_off_so_agents_are_still_nudged():
    model = ScriptedModel([say("thinking"), finish([], "Done.")])
    tools = RecordingToolset(
        {"finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="Done.")}
    )
    outcome = await run_loop(
        adapter=model, messages=list(START), toolset=tools, budget=plain_budget()
    )
    assert outcome.status == "finished"
    assert outcome.iterations == 2


async def test_the_replied_event_carries_the_reply_text():
    """The panel shows what the Assistant said between tool calls; the
    observer is the only thing that sees the loop live."""
    seen: list = []

    async def observer(event) -> None:
        seen.append(event)

    model = ScriptedModel([say("I will read the report first.")])
    await run_loop(
        adapter=model,
        messages=list(START),
        toolset=RecordingToolset({}),
        budget=plain_budget(),
        observer=observer,
        text_ends_loop=True,
    )
    replied = [e for e in seen if e.kind == "iteration" and "replied" in e.detail]
    assert len(replied) == 1
    assert replied[0].content == "I will read the report first."
    calling = [e for e in seen if e.kind == "iteration" and "calling" in e.detail]
    assert calling[0].content is None
```

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_agent_loop.py`
Expected: 3 failed — `TypeError: run_loop() got an unexpected keyword argument 'text_ends_loop'` for two, `AttributeError: 'LoopEvent' object has no attribute 'content'` for the third.

- [ ] **Step 3: Change `run_loop`**

In `backend/wocai/runtime/loop.py`, replace the `LoopEvent` class:

```python
class LoopEvent(BaseModel):
    kind: Literal["iteration", "tool_call", "tool_result", "nudge", "end"]
    iteration: int
    detail: str
    usage: Usage | None = None
    content: str | None = None
    """The model's own words, on the "replied" iteration event only.

    Phase 3's Assistant panel shows what the Assistant said between tool
    calls as it happens, and the observer is the only thing that sees the
    loop live. Agents' observers ignore it; run.log carries the usage
    figures, not the prose.
    """
```

Replace the `run_loop` signature and its docstring's last paragraph, and
the no-tool-call branch:

```python
async def run_loop(
    *,
    adapter: ModelAdapter,
    messages: list[Message],
    toolset: Toolset,
    budget: Budget,
    observer: Observer | None = None,
    text_ends_loop: bool = False,
) -> LoopOutcome:
    """The shared engine (SPEC §5, §6). One model call is one iteration.

    Knows nothing about runs, stores, reports or the canvas — it takes a
    conversation and a toolset and returns what happened. That is what lets
    Phase 3's Assistant run this same function with a completely different
    toolset, rather than forking a second engine that drifts.

    `messages` is mutated in place: the caller owns the conversation and may
    want it after a failure. A ModelError propagates untouched — infrastructure
    breakage is a run-level decision (SPEC §5), not this function's.

    `text_ends_loop` is the one place agents and the Assistant differ inside
    the engine. A stage ends through finish_stage or fail_stage, so a reply
    with no tool call is a mistake and is nudged. An Assistant turn has no
    terminal tool — it is done when it talks to the user — so with the flag
    set, a reply with no tool call ends the loop as `finished` with the
    reply text as the report (CR-003 delta 4).
    """
```

```python
    async def emit(
        kind: str, detail: str, spend: Usage | None = None, content: str | None = None
    ) -> None:
        if observer is not None:
            await observer(
                LoopEvent(
                    kind=kind, iteration=iterations, detail=detail, usage=spend, content=content
                )
            )
```

```python
        messages.append(response.message)
        await emit(
            "iteration",
            f"{adapter.label} replied",
            response.usage,
            content=response.message.content,
        )

        if not response.message.tool_calls:
            if text_ends_loop:
                await emit("end", "turn finished")
                return LoopOutcome(
                    status="finished",
                    report=response.message.content,
                    usage=usage,
                    usage_known=usage_known,
                    iterations=iterations,
                )
            await emit("nudge", "reply carried no tool call")
            messages.append(Message(role="user", content=NUDGE))
            continue
```

- [ ] **Step 4: Run the loop tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_agent_loop.py`
Expected: all pass (the original suite plus 3).

- [ ] **Step 5: Write the failing run-manager test for `wait`**

Append to `backend/tests/test_run_manager.py`:

```python
class SlowModel(ScriptedModel):
    """Answers after a pause, so a test can observe a run mid-flight."""

    def __init__(self, script, delay_s: float) -> None:
        super().__init__(script)
        self._delay_s = delay_s

    async def complete(self, messages, tools):
        await asyncio.sleep(self._delay_s)
        return await super().complete(messages, tools)


async def test_wait_returns_the_run_when_it_ends_or_when_the_timeout_passes(world):
    """Phase 3's wait_for_run tool. A timeout returns the run as it stands
    and does NOT cancel it — the Assistant asked to look, not to stop."""
    store, config, _ = world
    model = SlowModel([finish([], "first"), finish([], "second")], delay_s=0.3)
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)

    early = await runner.wait("demo", "extractor", state.run_id, timeout_s=0.05)
    assert early.status == "running"
    assert state.run_id in runner.live_run_ids("demo")

    done = await runner.wait("demo", "extractor", state.run_id, timeout_s=10)
    assert done.status == "finished"
    assert runner.live_run_ids("demo") == set()


async def test_wait_on_a_run_that_is_not_live_reads_it_from_disk(world):
    store, config, _ = world
    model = ScriptedModel([finish([], "a"), finish([], "b")])
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = await runner.wait("demo", "extractor", state.run_id, timeout_s=1)
    assert final.status == "finished"
```

- [ ] **Step 6: Run it to verify it fails**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_run_manager.py -k wait`
Expected: 2 failed — `AttributeError: 'RunManager' object has no attribute 'wait'`.

- [ ] **Step 7: Add `RunManager.wait`**

In `backend/wocai/runtime/runs.py`, after `cancel`:

```python
    async def wait(self, project: str, agent: str, run_id: str, timeout_s: float) -> RunState:
        """Block until this run's task ends or `timeout_s` passes, then read it.

        For the Assistant's wait_for_run tool: "start the run and report what
        came out" is one iteration this way instead of a polling loop that
        spends tokens. A timeout returns the run as it stands — running — and
        never cancels it; `asyncio.wait` leaves the awaited task alone. If the
        caller is itself cancelled, the wait ends and the run keeps going.
        """
        task = self._tasks.get(f"{project}/{agent}/{run_id}")
        if task is not None:
            await asyncio.wait([task], timeout=timeout_s)
        return self._store.read_run(project, agent, run_id, live=self.live_run_ids(project))
```

- [ ] **Step 8: Run the run-manager tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_run_manager.py`
Expected: all pass.

- [ ] **Step 9: Write the failing BUG-008 tests**

In `backend/tests/test_object_commands.py`, replace the parametrization of
`test_a_script_node_path_is_normalized_not_concatenated` so it keeps proving
normalization with a legal owner:

```python
@pytest.mark.parametrize(
    ("owner", "expected"),
    [
        ("agents/extractor/workspace/", "agents/extractor/workspace/root.py"),
        ("agents/extractor/./workspace", "agents/extractor/workspace/root.py"),
    ],
)
async def test_a_script_node_path_is_normalized_not_concatenated(store, owner, expected):
    """String concatenation kept whatever the caller sent, so owner "./x" wrote
    a node path no set comparison in _unplaced and no prefix match in
    _repath_nodes could ever line up with a real disk path."""
    await make_agent(store)
    await store.apply(
        CreateScript(project="demo", owner=owner, name="root", position=ORIGIN), USER
    )
    canvas = read_canvas(store.project_root("demo"))
    assert [n.path for n in canvas.nodes if n.type == "script"] == [expected]
    assert (store.project_root("demo") / expected).is_file()
```

Then append:

```python
@pytest.mark.parametrize(
    "owner",
    [
        "agents/extractor",                 # the old Agent drop target
        "agents/extractor/workflow/10-extract",  # beside rules.md, not in scripts/
        "files",
        ".",
    ],
)
async def test_a_script_can_only_be_created_where_an_agent_can_run_it(store, owner):
    """BUG-008. AgentScope.resolve_script permits the workspace, the run folder
    and workflow/<stage>/scripts. A script created anywhere else is readable
    and listed but refused by run_script — the Phase 2 live exit test lost
    eight iterations to exactly that. One rule, in the handler, so the route,
    the UI drop and the Assistant's add_node all get it."""
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(
            CreateScript(project="demo", owner=owner, name="count", position=ORIGIN), USER
        )
    assert exc.value.code == "invalid_name"
    assert "workspace" in exc.value.message and "scripts" in exc.value.message
    assert read_canvas(store.project_root("demo")).nodes == [
        n for n in read_canvas(store.project_root("demo")).nodes if n.type != "script"
    ]


async def test_a_script_in_a_stage_scripts_folder_and_in_a_workspace_are_both_legal(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    for owner in ("agents/extractor/workflow/10-extract/scripts", "agents/extractor/workspace"):
        result = await store.apply(
            CreateScript(project="demo", owner=owner, name="helper", position=ORIGIN), USER
        )
        assert result.node_id is not None
```

- [ ] **Step 10: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_object_commands.py -k script`
Expected: the four `can_only_be_created` cases fail (`DID NOT RAISE`); the rest pass.

- [ ] **Step 11: Fix `_create_script`**

In `backend/wocai/store/commands.py`, above `_create_script`:

```python
_SCRIPT_HOMES = (
    "a stage's scripts folder (agents/<agent>/workflow/<stage>/scripts) or an "
    "agent's workspace (agents/<agent>/workspace)"
)


def _assert_script_home(owner: PurePosixPath) -> None:
    """BUG-008. A designed script must live where AgentScope.resolve_script
    lets an agent run it: a stage's scripts/ folder or the agent's workspace.
    A run folder is a record, not a place to design in, so it is not a home
    for a Script node even though an agent may run scripts there.

    In the handler, not the route: the UI's drop targets, the API and the
    Assistant's add_node all arrive here, and one rule in one place cannot
    drift.
    """
    parts = owner.parts
    in_workspace = len(parts) == 3 and parts[0] == "agents" and parts[2] == "workspace"
    in_stage_scripts = (
        len(parts) == 5
        and parts[0] == "agents"
        and parts[2] == "workflow"
        and parts[4] == "scripts"
    )
    if not (in_workspace or in_stage_scripts):
        raise PathError(
            "invalid_name",
            f"A script cannot live at {owner.as_posix()!r}. Put it in {_SCRIPT_HOMES} — "
            "the places an agent can run it from.",
        )
```

Add `PurePosixPath` to the `pathlib` import at the top of the file
(`from pathlib import Path, PurePosixPath`). In `_create_script`, after
`slug = slugify(cmd.name)`, before `owner = resolve_in_project(...)`:

```python
    home = normalize_relpath(cmd.owner)
    _assert_script_home(home)
```

and build `relpath` from `home` instead of calling `normalize_relpath`
again:

```python
    relpath = (home / f"{slug}.py").as_posix()
```

Note `normalize_relpath("agents/extractor/./workspace")` — `PurePosixPath`
collapses `.` segments, so `parts` is three long. `validate_segment` refuses
`..`, so a traversal never reaches the home check.

- [ ] **Step 12: Run the object command tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_object_commands.py`
Expected: all pass.

- [ ] **Step 13: Write the failing store-owned test**

In `backend/tests/test_paths.py`, extend the `owned` parametrization of
`test_refuses_writes_to_store_owned_paths` with three entries:

```python
        "assistant",
        "assistant/transcript.md",
        "ASSISTANT/x",
```

- [ ] **Step 14: Run it to verify it fails**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_paths.py -k store_owned`
Expected: 3 failed (`DID NOT RAISE`).

- [ ] **Step 15: Add the folder to `_STORE_OWNED`**

In `backend/wocai/store/paths.py`, replace the set:

```python
# The Assistant's transcript folder (Phase 3, CR-003 delta 1) is owned for the
# same reason history/ is: the app writes it through two dedicated commands,
# and a WriteFile or CreateScript landing there would put arbitrary content
# into a record the app reads back as its own.
_STORE_OWNED = {CANVAS_FILE, CANVAS_TMP_FILE, "history", "assistant"}
```

Also update the docstring's first line of `assert_writable` to
`"""Refuse writes to store-owned paths (canvas.json, history/, assistant/).`

- [ ] **Step 16: Run the path tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_paths.py`
Expected: all pass.

- [ ] **Step 17: Move the Agent drop target to the workspace**

In `frontend/src/canvas/Canvas.tsx`, the `kind === 'script'` branch: replace
`submit(api.createScript(projectId, target.path, name, at))` with

```tsx
        // A script dropped on an Agent is a workspace script — the one place
        // outside a stage an agent can run it from (BUG-008).
        submit(api.createScript(projectId, `${target.path}/workspace`, name, at))
```

- [ ] **Step 18: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 467 + 13 = 480 passed, 1 skipped (3 loop, 2 run manager, 5 object commands, 3 paths).
Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: 62 passed; tsc clean.

Move BUG-008 from `.docs/todo.md` to `.docs/todo_done.md` (fixed, today's
date, "in `_create_script` and the Agent drop target; tests in
`test_object_commands.py`"); BUG tally becomes `12 total (6 open, 6 done)`.

---

## Task 3: The transcript on disk

**Files:**
- Create: `backend/wocai/store/author.py` (`Author`, moved verbatim out of `commands.py` so `transcript.py` can import it without a cycle; `commands.py` re-exports it, so every existing `from wocai.store.commands import Author` keeps working)
- Create: `backend/wocai/store/transcript.py`
- Modify: `backend/wocai/store/commands.py` (two file-table commands, registered in `FILE_HANDLERS`)
- Modify: `backend/wocai/store/store.py` (`list_turns`)
- Test: `backend/tests/test_transcript_store.py`

**Interfaces:**
- Consumes: `Author`, `Usage`, `FILE_HANDLERS`, `resolve_in_project`, `log_line` style from `runtime/report.py` (the format, not the import — `store` must not import `runtime`).
- Produces: `transcript.Change`, `Step`, `TurnRecord`, `TurnView`, `STEP_TEXT_CAP`, `ASSISTANT_DIR`, `TRANSCRIPT_MD`, `TRANSCRIPT_JSONL`, `ASSISTANT_LOG`, `assistant_dir()`, `turn_section(record, number) -> str`; commands `AppendAssistantLog(project, text)` and `RecordAssistantTurn(project, record)`; `ProjectStore.list_turns(project) -> list[TurnRecord]`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_transcript_store.py`:

```python
import json
from pathlib import Path

import pytest

from wocai.models.types import Usage
from wocai.store.commands import (
    AppendAssistantLog,
    Author,
    CreateProject,
    RecordAssistantTurn,
    WriteFile,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.store.transcript import Change, TurnRecord, turn_section

USER = Author()
ASSISTANT = Author(kind="assistant", id="20260916-100000")


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


def record(turn_id: str = "20260916-100000", **overrides) -> TurnRecord:
    fields = dict(
        turn_id=turn_id,
        project="demo",
        status="finished",
        created_at="2026-09-16T10:00:00Z",
        finished_at="2026-09-16T10:00:41Z",
        requested_by=USER,
        user_text="add an extractor agent",
        reply_text="Done: extractor with 2 stages.",
        changes=[
            Change(command="CreateAgent", summary="added Agent 'extractor'", paths=["agents/extractor"]),
            Change(command="CreateStage", summary="added stage 10-extract", paths=["agents/extractor/workflow/10-extract"]),
        ],
        changelog="added Agent 'extractor' + 1 stage",
        usage=Usage(prompt_tokens=900, completion_tokens=100),
        iterations=3,
    )
    fields.update(overrides)
    return TurnRecord(**fields)


async def test_recording_a_turn_writes_the_machine_and_the_human_copy(store):
    result = await store.apply(RecordAssistantTurn(project="demo", record=record()), ASSISTANT)
    root = store.project_root("demo")
    assert (root / "assistant" / "transcript.jsonl").is_file()
    assert (root / "assistant" / "transcript.md").is_file()
    line = (root / "assistant" / "transcript.jsonl").read_text(encoding="utf-8").strip()
    assert json.loads(line)["turn_id"] == "20260916-100000"
    md = (root / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert "## Turn 1 — 2026-09-16T10:00:00Z" in md
    assert "**You:** add an extractor agent" in md
    assert "**Assistant:** Done: extractor with 2 stages." in md
    assert "**Changes:** added Agent 'extractor' + 1 stage" in md
    assert result.canvas_changed is False
    assert result.changed_paths == ["assistant/transcript.jsonl", "assistant/transcript.md"]


async def test_turns_are_numbered_by_their_position_in_the_file(store):
    await store.apply(RecordAssistantTurn(project="demo", record=record("20260916-100000")), ASSISTANT)
    await store.apply(RecordAssistantTurn(project="demo", record=record("20260916-100100")), ASSISTANT)
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert md.count("## Turn 1 ") == 1 and md.count("## Turn 2 ") == 1
    assert [t.turn_id for t in store.list_turns("demo")] == ["20260916-100000", "20260916-100100"]


async def test_list_turns_is_empty_for_a_project_that_never_used_the_assistant(store):
    assert store.list_turns("demo") == []


async def test_a_failed_turn_records_its_reason_in_the_human_copy(store):
    failed = record(status="failed", reply_text=None, reason="Stopped after 40 iterations")
    await store.apply(RecordAssistantTurn(project="demo", record=failed), ASSISTANT)
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert "**Assistant:** (no reply — failed: Stopped after 40 iterations)" in md


async def test_the_log_is_appended_one_line_at_a_time(store):
    await store.apply(AppendAssistantLog(project="demo", text="2026-09-16T10:00:00Z [iteration] #1 calling zai\n"), ASSISTANT)
    await store.apply(AppendAssistantLog(project="demo", text="2026-09-16T10:00:03Z [tool_call] #1 get_canvas {}\n"), ASSISTANT)
    log = (store.project_root("demo") / "assistant" / "assistant.log").read_text(encoding="utf-8")
    assert log.count("\n") == 2


async def test_nothing_else_may_write_into_the_assistant_folder(store):
    with pytest.raises(PathError) as exc:
        await store.apply(
            WriteFile(project="demo", path="assistant/transcript.md", text="# forged"), USER
        )
    assert exc.value.code == "store_owned"


def test_turn_section_shape():
    section = turn_section(record(), number=7)
    assert section.startswith("## Turn 7 — 2026-09-16T10:00:00Z\n")
    assert "3 iterations; 900 prompt / 100 completion tokens" in section
```

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_transcript_store.py`
Expected: `ImportError: cannot import name 'AppendAssistantLog'`.

- [ ] **Step 3: Move `Author` to its own module, then write `store/transcript.py`**

Create `backend/wocai/store/author.py`:

```python
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Author(BaseModel):
    """Who made a change. The team-readiness seam: inert in v1, always present.

    Lives in its own module because both `commands.py` (every command's
    author) and `transcript.py` (a turn's requester) need it, and
    `commands.py` needs `transcript.py`'s `TurnRecord` — a cycle otherwise.
    """

    kind: Literal["user", "assistant", "agent_run", "disk_edit"] = "user"
    id: str = "local"
```

In `backend/wocai/store/commands.py`, delete the `Author` class and add
`from wocai.store.author import Author  # noqa: F401 — re-exported` with the
other imports. Nothing else imports differently: `Author` is still a name in
`wocai.store.commands`.

Then create `backend/wocai/store/transcript.py`:

```python
"""The Assistant's conversation on disk (CR-003 delta 1).

Shapes only — no I/O. `commands.py` writes these files and `store.py` reads
them, the same split `runstate.py` has with run.json.

Three files under `projects/<p>/assistant/`, a store-owned folder:

  transcript.md     the human copy: one `## Turn <n>` section per finished turn
  transcript.jsonl  the machine copy: one TurnRecord per line, what the
                    human copy cannot be parsed back into
  assistant.log     the loop trail, in run.log's format

The same precedent as run-report.md / run.json (SPEC §3, CR-002 delta A).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from wocai.models.types import Usage
from wocai.store.author import Author

ASSISTANT_DIR = "assistant"
TRANSCRIPT_MD = "transcript.md"
TRANSCRIPT_JSONL = "transcript.jsonl"
ASSISTANT_LOG = "assistant.log"

STEP_TEXT_CAP = 200
"""Characters of reply or tool text kept per step in a live TurnView.

A turn view is broadcast whole on every loop event; forty iterations of
uncapped tool results would put megabytes on the wire per turn. The full
text is in assistant.log and, for replies, in the transcript."""

TurnStatus = Literal["running", "finished", "failed", "cancelled"]


class Change(BaseModel):
    """One mutation a turn made, as the changelog and Phase 4 see it."""

    command: str
    summary: str
    paths: list[str] = Field(default_factory=list)
    node_id: str | None = None


class Step(BaseModel):
    """One loop event as the panel renders it. Live only, never persisted."""

    kind: Literal["reply", "tool_call", "tool_result", "end"]
    iteration: int
    text: str
    tool: str | None = None
    is_error: bool = False


class TurnRecord(BaseModel):
    turn_id: str
    project: str
    status: TurnStatus = "running"
    created_at: str
    finished_at: str | None = None
    requested_by: Author
    """The person who typed the message — the inert auth seam. The turn's
    own writes are authored `Author(kind="assistant", id=turn_id)`."""
    user_text: str
    reply_text: str | None = None
    changes: list[Change] = Field(default_factory=list)
    changelog: str = ""
    usage: Usage = Field(default_factory=Usage)
    usage_known: bool = True
    iterations: int = 0
    reason: str | None = None


class TurnView(TurnRecord):
    """A turn as the panel sees it: the record plus the live steps."""

    steps: list[Step] = Field(default_factory=list)


def assistant_dir() -> str:
    return ASSISTANT_DIR


def turn_section(record: TurnRecord, number: int) -> str:
    """One `## Turn <n>` section of transcript.md, in the run report's register."""
    if record.reply_text is not None:
        reply = record.reply_text.strip()
    else:
        reply = f"(no reply — {record.status}: {record.reason or 'no reason recorded'})"
    spend = (
        f"{record.usage.prompt_tokens} prompt / {record.usage.completion_tokens} completion tokens"
        if record.usage_known
        else "spend unknown (this provider does not report token usage)"
    )
    changes = record.changelog.strip() or "none"
    return (
        f"## Turn {number} — {record.created_at}\n\n"
        f"**You:** {record.user_text.strip()}\n\n"
        f"**Assistant:** {reply}\n\n"
        f"**Changes:** {changes}\n\n"
        f"{record.iterations} iterations; {spend}\n"
    )
```

- [ ] **Step 4: Add the two commands**

In `backend/wocai/store/commands.py`, after `class WriteRunState`:

```python
class AppendAssistantLog(Command):
    project: str
    text: str


class RecordAssistantTurn(Command):
    project: str
    record: TurnRecord
```

At the top of the file, with the other store imports:

```python
from wocai.store.transcript import (
    ASSISTANT_DIR,
    ASSISTANT_LOG,
    TRANSCRIPT_JSONL,
    TRANSCRIPT_MD,
    TurnRecord,
    turn_section,
)
```

and declare the field as `record: TurnRecord` (no quotes needed).

After `_update_agent_settings`, add the handlers:

```python
def _append_assistant_log(root: Path, cmd: "AppendAssistantLog") -> CommandResult:
    """The Assistant's loop trail. assistant/ is store-owned, so this does
    not go through assert_writable — it is one of the two commands that may
    write there, the way _write_run_state writes run.json."""
    relpath = f"{ASSISTANT_DIR}/{ASSISTANT_LOG}"
    target = resolve_in_project(root, relpath)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "a", encoding="utf-8", newline="") as handle:
        handle.write(cmd.text)
    return CommandResult(changed_paths=[relpath], canvas_changed=False)


def _record_assistant_turn(root: Path, cmd: "RecordAssistantTurn") -> CommandResult:
    """One finished turn: a JSONL line for the app and a Markdown section for
    the human. The section number is the line's position in the file, so the
    two copies cannot disagree about which turn is which."""
    folder = resolve_in_project(root, ASSISTANT_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    jsonl = folder / TRANSCRIPT_JSONL
    number = 1
    if jsonl.is_file():
        number += sum(1 for line in jsonl.read_text(encoding="utf-8").splitlines() if line.strip())
    with open(jsonl, "a", encoding="utf-8", newline="") as handle:
        handle.write(cmd.record.model_dump_json() + "\n")
    md = folder / TRANSCRIPT_MD
    header = "" if md.is_file() else f"# Assistant transcript — {cmd.project}\n\n"
    with open(md, "a", encoding="utf-8", newline="") as handle:
        handle.write(header + turn_section(cmd.record, number) + "\n")
    return CommandResult(
        changed_paths=[f"{ASSISTANT_DIR}/{TRANSCRIPT_JSONL}", f"{ASSISTANT_DIR}/{TRANSCRIPT_MD}"],
        canvas_changed=False,
    )
```

Register them with the other file handlers:

```python
FILE_HANDLERS[AppendAssistantLog] = _append_assistant_log
FILE_HANDLERS[RecordAssistantTurn] = _record_assistant_turn
```

- [ ] **Step 5: Add `list_turns` to the store**

In `backend/wocai/store/store.py`, import at the top:

```python
from wocai.store.transcript import ASSISTANT_DIR, TRANSCRIPT_JSONL, TurnRecord
```

After `list_runs`:

```python
    def list_turns(self, project_id: str) -> list[TurnRecord]:
        """Every finished Assistant turn, oldest first. A line that does not
        parse is skipped, not repaired — the file is the record."""
        root = self.project_root(project_id)
        path = resolve_in_project(root, f"{ASSISTANT_DIR}/{TRANSCRIPT_JSONL}")
        if not path.is_file():
            return []
        turns: list[TurnRecord] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                turns.append(TurnRecord.model_validate_json(line))
            except ValidationError:
                continue
        return turns
```

- [ ] **Step 6: Run the transcript tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_transcript_store.py`
Expected: 7 passed.

- [ ] **Step 7: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 487 passed, 1 skipped.

---
## Task 4: The canvas tools (TASK-028)

`get_canvas`, `add_node`, `update_node`, `remove_node`, `connect`,
`disconnect`, `move_node` — the `AssistantToolset` skeleton, its dispatch
discipline, default placement, and the `Change` list every mutating tool
appends to. Task 5 adds the other seven tools to the same class.

**Files:**
- Create: `backend/wocai/assistant/__init__.py` (empty)
- Create: `backend/wocai/assistant/placement.py`
- Create: `backend/wocai/assistant/tools.py`
- Modify: `backend/wocai/runtime/runs.py` (`RunManager.assert_no_live_run`), `backend/wocai/api/objects.py` (its module-level `assert_no_live_run` delegates)
- Test: `backend/tests/test_assistant_canvas_tools.py`, `backend/tests/test_assistant_placement.py`

**Interfaces:**
- Consumes: `ProjectStore`, `ConfigStore`, `RunManager`, the store `Command`s, `ToolResult` and `READ_CAP_CHARS` from `wocai.runtime.tools`, `Change` from `wocai.store.transcript`, `Author`.
- Produces: `AssistantToolset(store, config, runs, project, author)` with `.specs()`, `.dispatch(call)`, `.changes: list[Change]`, `.snapshot() -> dict`; `ASSISTANT_TOOL_SPECS`; `placement.next_position(view, kind, agent=None) -> Position`; `RunManager.assert_no_live_run(project, agent=None)`. Mutating tools return a JSON object as `content` (`{"ok": true, ...}`), so a scripted test reply can read ids back from the last tool result.

- [ ] **Step 1: Move the live-run guard onto the run manager**

The guard lives at the route layer today (`backend/wocai/api/objects.py:33-56`)
because "the store knows nothing about runs". The toolset needs the same
check and must not import from `wocai.api` (the API layer will import the
Assistant, and a cycle is a bug waiting). The run manager already knows
which runs are live, so the guard becomes its method; the route function
delegates and the routes are untouched.

In `backend/wocai/runtime/runs.py`, after `active_run_for`:

```python
    def assert_no_live_run(self, project: str, agent: str | None = None) -> None:
        """Refuse a structural edit while a run holds these folder names.

        A run resolves stage folders at start and writes into
        `agents/<a>/runs/<id>/` for minutes. Renaming the agent, renumbering
        its stages or deleting the project mid-run leaves a run whose report
        names paths that no longer exist. Called by the structural routes and
        by the Assistant's canvas tools — one check, two callers.
        """
        live = (
            self.active_run_for(project, agent)
            if agent is not None
            else next(iter(self.live_run_ids(project)), None)
        )
        if live:
            raise PathError(
                "run_in_progress",
                f"Run {live} is in progress. Wait for it to finish or cancel it before "
                "renaming, reordering or deleting anything it is using.",
            )
```

In `backend/wocai/api/objects.py`, replace the body of the module-level
`assert_no_live_run` with a delegate, keeping the signature so every route
call site stays as it is:

```python
def assert_no_live_run(runs: RunManager, project_id: str, agent: str | None = None) -> None:
    """The structural-edit guard, kept at this name for the routes. The check
    itself lives on the run manager so the Assistant's tools share it
    without importing the API layer."""
    runs.assert_no_live_run(project_id, agent)
```

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_live_run_guards.py`
Expected: all pass, unchanged.

- [ ] **Step 2: Write the failing placement test**

Create `backend/tests/test_assistant_placement.py`:

```python
from wocai.assistant.placement import AGENT_GAP, CHILD_OFFSET, CHILD_STACK, next_position
from wocai.store.canvas import Edge, Position
from wocai.store.store import CanvasView, NodeView, ProjectView


def node(id: str, type: str, path: str, x: float | None, y: float | None, parent=None) -> NodeView:
    return NodeView(
        id=id,
        type=type,
        path=path,
        position=None if x is None else Position(x=x, y=y),
        parent=parent,
        label=path.rsplit("/", 1)[-1],
        status="ok",
    )


def view(*nodes: NodeView) -> ProjectView:
    return ProjectView(id="demo", canvas=CanvasView(nodes=list(nodes), edges=[]), unplaced=[])


def test_the_first_agent_goes_at_the_origin():
    assert next_position(view(), "agent") == Position(x=0, y=0)


def test_a_new_agent_goes_right_of_the_rightmost_top_level_node():
    v = view(
        node("i", "input", "files/a.pdf", 0, 100),
        node("a", "agent", "agents/one", 300, 0),
        node("w", "workflow", "agents/one/workflow", 560, 0),
        node("s", "stage", "agents/one/workflow/10-x", None, None, parent="w"),
    )
    assert next_position(v, "agent") == Position(x=560 + AGENT_GAP, y=0)


def test_a_child_of_an_agent_uses_the_ui_offset_and_stacks_under_earlier_children():
    v = view(
        node("a", "agent", "agents/one", 300, 0),
        node("o1", "output", "agents/one/runs/report.md", 500, 60),
    )
    assert next_position(v, "output", agent="one") == Position(
        x=300 + CHILD_OFFSET.x, y=0 + CHILD_OFFSET.y + CHILD_STACK
    )
    assert next_position(v, "script", agent="one") == Position(
        x=300 + CHILD_OFFSET.x, y=0 + CHILD_OFFSET.y + CHILD_STACK
    )


def test_a_child_of_an_unknown_agent_goes_at_the_origin():
    assert next_position(view(), "script", agent="ghost") == Position(x=0, y=0)
```

- [ ] **Step 3: Run it to verify it fails**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_placement.py`
Expected: `ModuleNotFoundError: No module named 'wocai.assistant'`.

- [ ] **Step 4: Write `assistant/__init__.py` (empty) and `assistant/placement.py`**

```python
"""Where a node the Assistant adds without a position goes.

The model never computes pixels: add_node takes an optional position and
this fills it in. The rules mirror the UI's own drop behaviour
(frontend/src/canvas/Canvas.tsx: CHILD_OFFSET = {x: 200, y: 60}) so a node
the Assistant adds lands where a dropped one would, plus a stack offset so
two children of one agent do not land on each other.
"""

from __future__ import annotations

from wocai.store.canvas import Position
from wocai.store.store import ProjectView

AGENT_GAP = 360
"""Right of the rightmost top-level node: clears an agent's workflow node,
which the UI places 260px right of the agent."""
CHILD_OFFSET = Position(x=200, y=60)
CHILD_STACK = 90
"""The same vertical step ImportFiles and MaterializeOutputs use."""


def next_position(view: ProjectView, kind: str, agent: str | None = None) -> Position:
    if kind == "agent":
        placed = [n for n in view.canvas.nodes if n.position is not None and n.parent is None]
        if not placed:
            return Position(x=0, y=0)
        rightmost = max(placed, key=lambda n: n.position.x)  # type: ignore[union-attr]
        return Position(x=rightmost.position.x + AGENT_GAP, y=rightmost.position.y)  # type: ignore[union-attr]

    anchor = next(
        (n for n in view.canvas.nodes if n.type == "agent" and n.path == f"agents/{agent}"),
        None,
    )
    if anchor is None or anchor.position is None:
        return Position(x=0, y=0)
    prefix = f"agents/{agent}/"
    siblings = sum(
        1
        for n in view.canvas.nodes
        if n.type in ("script", "output") and n.path.startswith(prefix) and n.position is not None
    )
    return Position(
        x=anchor.position.x + CHILD_OFFSET.x,
        y=anchor.position.y + CHILD_OFFSET.y + CHILD_STACK * siblings,
    )
```

- [ ] **Step 5: Run the placement test**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_placement.py`
Expected: 4 passed.

- [ ] **Step 6: Write the failing canvas-tool tests**

Create `backend/tests/test_assistant_canvas_tools.py`:

```python
import json
from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, finish
from wocai.assistant.tools import ASSISTANT_TOOL_SPECS, AssistantToolset
from wocai.models.types import ToolCall
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.runs import RunManager
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    ImportedFile,
    ImportFiles,
    UpdateAgentSettings,
)
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.store import ProjectStore

USER = Author()
TURN = Author(kind="assistant", id="20260916-120000")


class OneModel:
    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(label="fake-agent", base_url="http://mock", model="fake-1", api_key="k")
    )
    await store.apply(CreateProject(name="demo"), USER)
    runs = RunManager(
        store=store,
        config=config,
        models=OneModel(ScriptedModel([finish([], "done")])),
        executor=ScriptExecutor(timeout_s=20, memory_cap_mb=1024, output_cap_bytes=16_384),
    )
    toolset = AssistantToolset(store=store, config=config, runs=runs, project="demo", author=TURN)
    return store, config, runs, toolset


async def call(toolset: AssistantToolset, name: str, **arguments):
    return await toolset.dispatch(
        ToolCall(id="c1", name=name, arguments=json.dumps(arguments))
    )


def payload(result) -> dict:
    assert not result.is_error, result.content
    return json.loads(result.content)


def test_the_tool_names_are_the_fourteen_the_design_names():
    assert sorted(spec.name for spec in ASSISTANT_TOOL_SPECS) == sorted(
        [
            "get_canvas", "add_node", "update_node", "remove_node", "connect", "disconnect",
            "move_node", "read_file", "write_file", "list_files", "start_run", "resume_run",
            "wait_for_run", "get_run_status",
        ]
    )
    assert "run_script" not in {spec.name for spec in ASSISTANT_TOOL_SPECS}


async def test_add_agent_places_it_and_records_the_change(world):
    store, _, _, toolset = world
    out = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    assert out["path"] == "agents/extractor"
    canvas = read_canvas(store.project_root("demo"))
    agent = canvas.node(out["node_id"])
    assert agent is not None and agent.position == Position(x=0, y=0)
    assert [c.command for c in toolset.changes] == ["CreateAgent"]
    assert toolset.changes[0].summary == "added Agent 'extractor'"
    assert toolset.changes[0].node_id == out["node_id"]


async def test_add_stage_numbers_with_gaps_and_add_input_is_refused(world):
    store, _, _, toolset = world
    payload(await call(toolset, "add_node", type="agent", name="extractor"))
    first = payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    second = payload(await call(toolset, "add_node", type="stage", agent="extractor", name="report"))
    assert first["path"].endswith("/10-extract") and second["path"].endswith("/20-report")
    refused = await call(toolset, "add_node", type="input", name="x.pdf")
    assert refused.is_error and "drop" in refused.content.lower()


async def test_add_script_goes_to_the_stage_or_the_workspace(world):
    store, _, _, toolset = world
    payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    attached = payload(
        await call(toolset, "add_node", type="script", agent="extractor", stage="10-extract", name="count")
    )
    assert attached["path"] == "agents/extractor/workflow/10-extract/scripts/count.py"
    helper = payload(await call(toolset, "add_node", type="script", agent="extractor", name="helper"))
    assert helper["path"] == "agents/extractor/workspace/helper.py"


async def test_add_output_creates_a_placeholder(world):
    store, _, _, toolset = world
    payload(await call(toolset, "add_node", type="agent", name="extractor"))
    out = payload(await call(toolset, "add_node", type="output", agent="extractor", filename="report.md"))
    view = store.get_project("demo")
    node = next(n for n in view.canvas.nodes if n.id == out["node_id"])
    assert node.status == "placeholder"


async def test_update_node_sets_a_model_that_exists_and_refuses_one_that_does_not(world):
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "update_node", node_id=agent["node_id"], model="fake-agent"))
    assert store.agent_settings("demo", "extractor").model == "fake-agent"
    refused = await call(toolset, "update_node", node_id=agent["node_id"], model="nope")
    assert refused.is_error and "nope" in refused.content


async def test_update_node_takes_exactly_one_change(world):
    _, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    both = await call(toolset, "update_node", node_id=agent["node_id"], name="x", model="fake-agent")
    assert both.is_error and "one" in both.content
    none = await call(toolset, "update_node", node_id=agent["node_id"])
    assert none.is_error


async def test_update_node_renames_and_reorders_stages(world):
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    a = payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    b = payload(await call(toolset, "add_node", type="stage", agent="extractor", name="report"))
    payload(await call(toolset, "update_node", node_id=b["node_id"], name="summarize"))
    assert store.stage_folders("demo", "extractor") == ["10-extract", "20-summarize"]
    payload(
        await call(toolset, "update_node", node_id=agent["node_id"], order=["20-summarize", "10-extract"])
    )
    assert store.stage_folders("demo", "extractor") == ["10-summarize", "20-extract"]


async def test_connect_disconnect_and_move(world):
    store, _, _, toolset = world
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(name="source.pdf", content=b"%PDF")],
            position=Position(x=0, y=200),
        ),
        USER,
    )
    input_id = next(n.id for n in store.get_project("demo").canvas.nodes if n.type == "input")
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    edge = payload(await call(toolset, "connect", source=input_id, target=agent["node_id"], type="data_in"))
    assert edge["edge_id"].startswith("e_")
    assert toolset.changes[-1].summary == "wired source.pdf → extractor"
    bad = await call(toolset, "connect", source=agent["node_id"], target=input_id, type="data_in")
    assert bad.is_error and "data_in" in bad.content
    payload(await call(toolset, "move_node", node_id=agent["node_id"], x=640, y=80))
    assert read_canvas(store.project_root("demo")).node(agent["node_id"]).position == Position(x=640, y=80)
    payload(await call(toolset, "disconnect", edge_id=edge["edge_id"]))
    assert read_canvas(store.project_root("demo")).edges == []


async def test_remove_node_keeps_the_backing_file_unless_asked(world):
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "remove_node", node_id=agent["node_id"]))
    assert (store.project_root("demo") / "agents" / "extractor").is_dir()
    assert read_canvas(store.project_root("demo")).nodes == []


async def test_structural_edits_are_refused_while_the_agent_is_running(world):
    store, config, runs, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake-agent", budgets={}), USER
    )
    # A run that never returns until we let it: hold the manager's task open
    # by making the scripted model wait on an event.
    import asyncio

    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    runs._models = OneModel(Held([finish([], "done")]))
    await runs.start("demo", "extractor", USER)
    refused = await call(toolset, "update_node", node_id=agent["node_id"], name="renamed")
    assert refused.is_error and "in progress" in refused.content
    gate.set()
    await asyncio.gather(*list(runs._tasks.values()), return_exceptions=True)


async def test_get_canvas_is_paths_and_settings_never_content(world):
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    payload(await call(toolset, "update_node", node_id=agent["node_id"], model="fake-agent"))
    snap = json.loads((await call(toolset, "get_canvas")).content)
    assert snap["project"] == "demo"
    assert snap["agents"]["extractor"]["model"] == "fake-agent"
    assert snap["agents"]["extractor"]["stages"] == ["10-extract"]
    assert snap["agents"]["extractor"]["latest_run"] is None
    assert {n["type"] for n in snap["nodes"]} == {"agent", "workflow", "stage"}
    assert "position" not in snap["nodes"][0]
    assert "soul" not in json.dumps(snap).lower()


async def test_every_mutation_is_authored_by_the_turn(world, monkeypatch):
    store, _, _, toolset = world
    seen: list[Author] = []
    original = store.apply

    async def spy(cmd, author):
        seen.append(author)
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    assert seen and all(a == TURN for a in seen)


async def test_unknown_tools_and_bad_json_are_tool_errors_not_exceptions(world):
    _, _, _, toolset = world
    unknown = await toolset.dispatch(ToolCall(id="c", name="run_script", arguments="{}"))
    assert unknown.is_error and "no tool called" in unknown.content
    bad = await toolset.dispatch(ToolCall(id="c", name="get_canvas", arguments="{not json"))
    assert bad.is_error and "JSON" in bad.content
```

- [ ] **Step 7: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_canvas_tools.py`
Expected: `ModuleNotFoundError: No module named 'wocai.assistant.tools'`.

- [ ] **Step 8: Write `assistant/tools.py` — the skeleton and the seven canvas tools**

```python
"""The Assistant's toolset (SPEC §6): a builder's tools on the same engine.

Fourteen tools in three groups — canvas, authoring, runs. Every mutation is
a `ProjectStore.apply(command, author)` with the SAME commands the HTTP
routes apply, so an Assistant edit and a drag on the canvas are the same
thing to the store, to the history log (Phase 4) and to every subscriber.
The author is the turn: `Author(kind="assistant", id=<turn-id>)`.

Differences from `AgentToolset`, on purpose:
- no scope object: the Assistant is unscoped inside the project (SPEC §6),
  and project confinement is the store's (`resolve_in_project` fails closed);
- no executor and no run_script: it designs and repairs, agents execute;
- mutating tools answer with a JSON object, so the model — and a scripted
  test — can read ids back from the result;
- every mutating tool appends a `Change`, which becomes the turn's changelog.

Every failure mode is a ToolResult with is_error=True. Nothing here raises
past dispatch except genuine infrastructure failure — the same discipline
that makes an agent's self-recovery possible makes the Assistant's.
"""

from __future__ import annotations

import json
from typing import Any

from wocai.assistant.placement import next_position
from wocai.models.types import ToolCall, ToolSpec
from wocai.runtime.runs import RunManager
from wocai.runtime.tools import READ_CAP_CHARS, ToolResult
from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import (
    Budgets,
    Connect,
    CreateAgent,
    CreateOutput,
    CreateScript,
    CreateStage,
    Disconnect,
    MoveNode,
    RemoveNode,
    RenameAgent,
    RenameStage,
    ReorderStages,
    RepointNode,
    UpdateAgentSettings,
    WriteFile,
)
from wocai.store.config import ConfigStore
from wocai.store.paths import PathError, normalize_relpath, slugify
from wocai.store.runstate import RUNTIME_OWNED, RunState
from wocai.store.store import NodeView, ProjectStore, ProjectView
from wocai.store.transcript import Change

EDGE_TYPES: tuple[str, ...] = ("data_in", "data_out", "chain", "attach")
WAIT_DEFAULT_S = 300
WAIT_CAP_S = 600

_POSITION = {
    "type": "object",
    "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
    "required": ["x", "y"],
}

ASSISTANT_TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        name="get_canvas",
        description=(
            "The whole project as structured JSON: every node (id, type, path, label, "
            "status), every edge, each agent's model, budgets, stage folders and latest "
            "run, and the files on disk that no node points at. Paths only, never file "
            "content — read a file with read_file."
        ),
        parameters={"type": "object", "properties": {}},
    ),
    ToolSpec(
        name="add_node",
        description=(
            "Add an object to the canvas. type 'agent' needs 'name' (creates the agent "
            "folder, soul.md, an empty workflow and a workspace). type 'stage' needs "
            "'agent' and 'name'; it is numbered after the last stage, or after 'after' "
            "(a stage number) when given — write its rules.md afterwards. type 'script' "
            "needs 'agent' and 'name' and lands in the agent's workspace, or in a "
            "stage's scripts folder when 'stage' (a stage folder like '10-extract') is "
            "given. type 'output' needs 'agent' and 'filename' and creates a placeholder "
            "the agent's run will fill. Inputs cannot be added here: ask the user to "
            "drop the file on the canvas. 'position' is optional; a sensible one is "
            "chosen when absent. Returns the new node's id and path."
        ),
        parameters={
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["agent", "stage", "script", "output"]},
                "name": {"type": "string"},
                "agent": {"type": "string"},
                "stage": {"type": "string"},
                "after": {"type": "integer"},
                "filename": {"type": "string"},
                "position": _POSITION,
            },
            "required": ["type"],
        },
    ),
    ToolSpec(
        name="update_node",
        description=(
            "Change one thing about a node, per call. 'name' renames an agent or a "
            "stage (the folder moves with it). 'model' (a configured model label) and/or "
            "'budgets' set an agent's settings — this is the only way to set the model, "
            "so the label is checked against the registry. 'order' (every stage folder "
            "of an agent, in the wanted order) renumbers the agent's stages. 'path' "
            "re-points a node at a different backing file. Refused while the agent has "
            "a run in progress."
        ),
        parameters={
            "type": "object",
            "properties": {
                "node_id": {"type": "string"},
                "name": {"type": "string"},
                "model": {"type": "string"},
                "budgets": {
                    "type": "object",
                    "properties": {
                        "stage_token_budget": {"type": ["integer", "null"]},
                        "max_iterations": {"type": ["integer", "null"]},
                    },
                },
                "order": {"type": "array", "items": {"type": "string"}},
                "path": {"type": "string"},
            },
            "required": ["node_id"],
        },
    ),
    ToolSpec(
        name="remove_node",
        description=(
            "Remove a node from the canvas. Its backing file or folder stays on disk "
            "unless 'delete_backing' is true — only do that when the user asked for the "
            "files to go; there is no undo yet. Removing an agent removes its workflow, "
            "stages, scripts and outputs from the canvas with it."
        ),
        parameters={
            "type": "object",
            "properties": {"node_id": {"type": "string"}, "delete_backing": {"type": "boolean"}},
            "required": ["node_id"],
        },
    ),
    ToolSpec(
        name="connect",
        description=(
            "Wire two nodes. 'data_in': an input into an agent. 'data_out': an agent to "
            "one of its own outputs. 'chain': one agent's output into another agent. "
            "'attach': a script onto a stage. Returns the edge id."
        ),
        parameters={
            "type": "object",
            "properties": {
                "source": {"type": "string"},
                "target": {"type": "string"},
                "type": {"type": "string", "enum": list(EDGE_TYPES)},
            },
            "required": ["source", "target", "type"],
        },
    ),
    ToolSpec(
        name="disconnect",
        description="Remove an edge by id (edge ids are in get_canvas).",
        parameters={
            "type": "object",
            "properties": {"edge_id": {"type": "string"}},
            "required": ["edge_id"],
        },
    ),
    ToolSpec(
        name="move_node",
        description="Move a top-level node to canvas coordinates x, y.",
        parameters={
            "type": "object",
            "properties": {
                "node_id": {"type": "string"},
                "x": {"type": "number"},
                "y": {"type": "number"},
            },
            "required": ["node_id", "x", "y"],
        },
    ),
    ToolSpec(
        name="read_file",
        description=(
            "Read any text file in the project: souls, rules, scripts, inputs, every "
            "agent's workspace and run folders, run reports and logs. Large files come "
            "back truncated to the first part; pass tail=true to get the last part "
            "instead (right for run.log). Binary files do not come back."
        ),
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}, "tail": {"type": "boolean"}},
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="write_file",
        description=(
            "Write a text file anywhere in the project, creating or replacing it: a "
            "soul.md, a stage's rules.md, a script, a file in an agent's workspace. Not "
            "run.json, run-report.md or run.log inside a run folder (the runtime owns "
            "them), and not agent.json (use update_node with 'model')."
        ),
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}, "text": {"type": "string"}},
            "required": ["path", "text"],
        },
    ),
    ToolSpec(
        name="list_files",
        description="List a folder's direct contents, project-relative, folders with a trailing slash.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="start_run",
        description=(
            "Start a run of an agent's whole workflow. Returns at once with the run id; "
            "the run continues in the background — call wait_for_run to see how it "
            "ends. Refused when the agent has no model, no stages, a wired input that "
            "is not on disk, or a run already in progress."
        ),
        parameters={
            "type": "object",
            "properties": {"agent": {"type": "string"}},
            "required": ["agent"],
        },
    ),
    ToolSpec(
        name="resume_run",
        description=(
            "Resume a failed, interrupted or cancelled run from its failed stage, "
            "after you fixed what made it fail. Re-reads the wiring, so a corrected "
            "input or connection is picked up. Returns at once; wait_for_run follows."
        ),
        parameters={
            "type": "object",
            "properties": {"agent": {"type": "string"}, "run_id": {"type": "string"}},
            "required": ["agent", "run_id"],
        },
    ),
    ToolSpec(
        name="wait_for_run",
        description=(
            "Wait until a run ends, or until timeout_s (default 300, at most 600) "
            "passes, then return its status, each stage's status and reason, the "
            "declared outputs and the report path. On timeout the run is still "
            "running and is NOT cancelled."
        ),
        parameters={
            "type": "object",
            "properties": {
                "agent": {"type": "string"},
                "run_id": {"type": "string"},
                "timeout_s": {"type": "integer"},
            },
            "required": ["agent", "run_id"],
        },
    ),
    ToolSpec(
        name="get_run_status",
        description=(
            "A run's status without waiting: the given run_id, or the agent's latest "
            "run when run_id is absent. Same shape as wait_for_run's answer."
        ),
        parameters={
            "type": "object",
            "properties": {"agent": {"type": "string"}, "run_id": {"type": "string"}},
            "required": ["agent"],
        },
    ),
]

_NAMES = ", ".join(sorted(spec.name for spec in ASSISTANT_TOOL_SPECS))


class _BadArguments(PathError):
    """A tool called with the wrong shape, carried as a PathError so dispatch
    turns it into a tool result through the same arm as a store refusal."""


class AssistantToolset:
    def __init__(
        self,
        *,
        store: ProjectStore,
        config: ConfigStore,
        runs: RunManager,
        project: str,
        author: Author,
    ) -> None:
        self._store = store
        self._config = config
        self._runs = runs
        self._project = project
        self._author = author
        self.changes: list[Change] = []

    def specs(self) -> list[ToolSpec]:
        return ASSISTANT_TOOL_SPECS

    async def dispatch(self, call: ToolCall) -> ToolResult:
        handler = getattr(self, f"_tool_{call.name}", None)
        if handler is None:
            return _error(f"There is no tool called {call.name!r}. The tools are: {_NAMES}.")
        try:
            arguments = json.loads(call.arguments or "{}")
        except json.JSONDecodeError as exc:
            return _error(
                f"The arguments for {call.name} were not valid JSON ({exc.msg}). "
                "Send them again as a JSON object."
            )
        if not isinstance(arguments, dict):
            return _error(f"The arguments for {call.name} must be a JSON object.")
        try:
            return await handler(arguments)
        except PathError as exc:
            return _error(exc.message)
        except OSError as exc:
            return _error(
                f"{call.name} could not touch {arguments.get('path', 'that path')!r}: "
                f"{exc.strerror or exc}. Check the path and try again."
            )

    # -- the snapshot (also the prompt's opening view) -----------------

    def snapshot(self) -> dict[str, Any]:
        """The project as get_canvas returns it. Paths and settings, no content.

        Positions are left out: the model never reasons in pixels, and the
        canvas view already carries them for the UI.
        """
        view = self._store.get_project(self._project)
        live = self._runs.live_run_ids(self._project)
        agents: dict[str, Any] = {}
        for node in view.canvas.nodes:
            if node.type != "agent":
                continue
            name = node.path.split("/")[1]
            try:
                settings = self._store.agent_settings(self._project, name)
                model, budgets = settings.model, settings.budgets.model_dump()
            except PathError:
                model, budgets = None, {}
            try:
                stages = self._store.stage_folders(self._project, name)
            except PathError:
                stages = []
            runs = self._store.list_runs(self._project, name, live=live)
            latest = runs[0] if runs else None
            agents[name] = {
                "node_id": node.id,
                "model": model,
                "budgets": budgets,
                "stages": stages,
                "latest_run": None
                if latest is None
                else {"run_id": latest.run_id, "status": latest.status, "reason": latest.reason},
            }
        return {
            "project": view.id,
            "nodes": [
                {
                    "id": n.id,
                    "type": n.type,
                    "path": n.path,
                    "label": n.label,
                    "status": n.status,
                    "parent": n.parent,
                }
                for n in view.canvas.nodes
            ],
            "edges": [e.model_dump() for e in view.canvas.edges],
            "agents": agents,
            "unplaced": view.unplaced,
        }

    # -- canvas tools --------------------------------------------------

    async def _tool_get_canvas(self, arguments: dict) -> ToolResult:
        return ToolResult(content=json.dumps(self.snapshot(), indent=1))

    async def _tool_add_node(self, arguments: dict) -> ToolResult:
        kind = _require(arguments, "type", "add_node")
        if kind == "input":
            return _error(
                "Inputs are files the user drops on the canvas — ask them to drop it. "
                "A file you write under files/ appears in the unplaced-files tray."
            )
        if kind not in ("agent", "stage", "script", "output"):
            return _error("add_node's 'type' must be one of agent, stage, script, output.")
        position = _position(arguments.get("position"))
        view = self._store.get_project(self._project)

        if kind == "agent":
            name = _require(arguments, "name", "add_node")
            result = await self._apply(
                CreateAgent(project=self._project, name=name, position=position or next_position(view, "agent"))
            )
            node = self._node(result.node_id)
            self._record("CreateAgent", f"added Agent '{node.label}'", [node.path], node.id)
            return _ok(
                node_id=node.id,
                path=node.path,
                note="The agent has an empty soul.md and no stages or model yet.",
            )

        agent = _require(arguments, "agent", "add_node")
        if kind == "stage":
            name = _require(arguments, "name", "add_node")
            after = arguments.get("after")
            if after is not None and not isinstance(after, int):
                return _error("add_node's 'after' must be a stage number, like 10.")
            self._runs.assert_no_live_run(self._project, agent)
            result = await self._apply(
                CreateStage(project=self._project, agent=agent, name=name, after=after)
            )
            node = self._node(result.node_id)
            self._record("CreateStage", f"added stage {node.label} to '{agent}'", [node.path], node.id)
            return _ok(node_id=node.id, path=node.path, rules=f"{node.path}/rules.md")

        if kind == "script":
            name = _require(arguments, "name", "add_node")
            stage = arguments.get("stage")
            owner = (
                f"agents/{agent}/workflow/{stage}/scripts"
                if isinstance(stage, str) and stage
                else f"agents/{agent}/workspace"
            )
            result = await self._apply(
                CreateScript(
                    project=self._project,
                    owner=owner,
                    name=name,
                    position=position or next_position(view, "script", agent),
                )
            )
            node = self._node(result.node_id)
            self._record("CreateScript", f"added script {node.label}", [node.path], node.id)
            return _ok(node_id=node.id, path=node.path, note="It holds a stub — write it.")

        filename = _require(arguments, "filename", "add_node")
        result = await self._apply(
            CreateOutput(
                project=self._project,
                agent=agent,
                filename=filename,
                position=position or next_position(view, "output", agent),
            )
        )
        node = self._node(result.node_id)
        self._record("CreateOutput", f"added Output placeholder {filename} for '{agent}'", [], node.id)
        return _ok(node_id=node.id, path=node.path, status="placeholder")

    async def _tool_update_node(self, arguments: dict) -> ToolResult:
        node_id = _require(arguments, "node_id", "update_node")
        node = self._node(node_id)
        wanted = [k for k in ("name", "model", "budgets", "order", "path") if k in arguments]
        settings_change = {"model", "budgets"} & set(wanted)
        distinct = (set(wanted) - settings_change) | ({"settings"} if settings_change else set())
        if len(distinct) != 1:
            return _error(
                "update_node changes one thing per call: 'name', 'model' and/or 'budgets', "
                "'order', or 'path'."
            )
        agent = node.path.split("/")[1] if node.path.startswith("agents/") else None

        if "name" in wanted:
            name = _require(arguments, "name", "update_node")
            if node.type == "agent":
                self._runs.assert_no_live_run(self._project, agent)
                await self._apply(RenameAgent(project=self._project, agent=agent, name=name))
                renamed = f"agents/{slugify(name)}"
                self._record("RenameAgent", f"renamed Agent '{agent}' to '{slugify(name)}'", [renamed], node_id)
                return _ok(node_id=node_id, path=renamed)
            if node.type == "stage":
                self._runs.assert_no_live_run(self._project, agent)
                await self._apply(
                    RenameStage(project=self._project, agent=agent, folder=node.label, name=name)
                )
                after = self._node(node_id)
                self._record("RenameStage", f"renamed stage {node.label} to {after.label}", [after.path], node_id)
                return _ok(node_id=node_id, path=after.path)
            return _error("Only agents and stages can be renamed.")

        if settings_change:
            if node.type != "agent":
                return _error("'model' and 'budgets' apply to an agent node.")
            current = self._store.agent_settings(self._project, agent)
            model = arguments.get("model", current.model)
            if model is not None:
                if not isinstance(model, str):
                    return _error("'model' must be a configured model label.")
                try:
                    self._config.entry(model)
                except PathError:
                    labels = ", ".join(m.label for m in self._config.list_models()) or "none"
                    return _error(
                        f"There is no configured model called {model!r}. The labels are: {labels}."
                    )
            budgets = current.budgets
            if "budgets" in arguments:
                if not isinstance(arguments["budgets"], dict):
                    return _error("'budgets' must be an object with stage_token_budget and/or max_iterations.")
                budgets = Budgets(**{**current.budgets.model_dump(), **arguments["budgets"]})
            await self._apply(
                UpdateAgentSettings(project=self._project, agent=agent, model=model, budgets=budgets)
            )
            self._record(
                "UpdateAgentSettings", f"set '{agent}' model to {model}", [f"agents/{agent}/agent.json"], node_id
            )
            return _ok(node_id=node_id, model=model, budgets=budgets.model_dump())

        if "order" in wanted:
            order = arguments["order"]
            if node.type != "agent" or not isinstance(order, list):
                return _error("'order' lists every stage folder of an agent node, in the wanted order.")
            self._runs.assert_no_live_run(self._project, agent)
            await self._apply(ReorderStages(project=self._project, agent=agent, order=order))
            folders = self._store.stage_folders(self._project, agent)
            self._record("ReorderStages", f"reordered '{agent}' stages: {', '.join(folders)}", [f"agents/{agent}/workflow"], node_id)
            return _ok(node_id=node_id, stages=folders)

        path = _require(arguments, "path", "update_node")
        await self._apply(RepointNode(project=self._project, node=node_id, path=path))
        self._record("RepointNode", f"re-pointed {node.label} at {path}", [path], node_id)
        return _ok(node_id=node_id, path=path)

    async def _tool_remove_node(self, arguments: dict) -> ToolResult:
        node_id = _require(arguments, "node_id", "remove_node")
        delete_backing = bool(arguments.get("delete_backing", False))
        node = self._node(node_id)
        if delete_backing and node.path.startswith("agents/"):
            self._runs.assert_no_live_run(self._project, node.path.split("/")[1])
        await self._apply(RemoveNode(project=self._project, node=node_id, delete_backing=delete_backing))
        what = f"removed {node.type} '{node.label}'" + (" and deleted its files" if delete_backing else "")
        self._record("RemoveNode", what, [node.path] if delete_backing else [], node_id)
        return _ok(node_id=node_id, deleted_files=delete_backing)

    async def _tool_connect(self, arguments: dict) -> ToolResult:
        source = _require(arguments, "source", "connect")
        target = _require(arguments, "target", "connect")
        edge_type = _require(arguments, "type", "connect")
        if edge_type not in EDGE_TYPES:
            return _error(f"connect's 'type' must be one of {', '.join(EDGE_TYPES)}.")
        before = {e.id for e in self._store.get_project(self._project).canvas.edges}
        await self._apply(
            Connect(project=self._project, source=source, target=target, type=edge_type)  # type: ignore[arg-type]
        )
        view = self._store.get_project(self._project)
        edge = next(e for e in view.canvas.edges if e.id not in before)
        labels = {n.id: n.label for n in view.canvas.nodes}
        self._record("Connect", f"wired {labels.get(source, source)} → {labels.get(target, target)}", [])
        return _ok(edge_id=edge.id, type=edge_type)

    async def _tool_disconnect(self, arguments: dict) -> ToolResult:
        edge_id = _require(arguments, "edge_id", "disconnect")
        await self._apply(Disconnect(project=self._project, edge=edge_id))
        self._record("Disconnect", f"removed connection {edge_id}", [])
        return _ok(edge_id=edge_id)

    async def _tool_move_node(self, arguments: dict) -> ToolResult:
        node_id = _require(arguments, "node_id", "move_node")
        position = _position({"x": arguments.get("x"), "y": arguments.get("y")})
        if position is None:
            return _error("move_node needs numeric 'x' and 'y'.")
        await self._apply(MoveNode(project=self._project, node=node_id, position=position))
        self._record("MoveNode", f"moved {self._node(node_id).label}", [], node_id)
        return _ok(node_id=node_id, x=position.x, y=position.y)

    # -- helpers ---------------------------------------------------------

    async def _apply(self, cmd):
        return await self._store.apply(cmd, self._author)

    def _node(self, node_id: str) -> NodeView:
        node = next(
            (n for n in self._store.get_project(self._project).canvas.nodes if n.id == node_id), None
        )
        if node is None:
            raise PathError("not_found", f"There is no node {node_id!r} — get_canvas lists the ids.")
        return node

    def _record(self, command: str, summary: str, paths: list[str], node_id: str | None = None) -> None:
        self.changes.append(Change(command=command, summary=summary, paths=paths, node_id=node_id))


def _require(arguments: dict, field: str, tool_name: str) -> str:
    value = arguments.get(field)
    if not isinstance(value, str) or not value:
        raise _BadArguments("invalid_name", f"{tool_name} needs a '{field}' argument (a string).")
    return value


def _position(raw: Any) -> Position | None:
    if not isinstance(raw, dict):
        return None
    x, y = raw.get("x"), raw.get("y")
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        return Position(x=float(x), y=float(y))
    return None


def _ok(**fields: Any) -> ToolResult:
    return ToolResult(content=json.dumps({"ok": True, **fields}))


def _error(message: str) -> ToolResult:
    return ToolResult(content=message, is_error=True)
```

The seven authoring and run tools (`_tool_read_file` … `_tool_get_run_status`)
are added in Task 5; until then those specs exist and dispatch answers
"no tool called" for them — which Task 4's test for unknown tools does not
exercise, so Task 4 stays green.

- [ ] **Step 9: Run the canvas-tool tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_canvas_tools.py`
Expected: 14 passed.

- [ ] **Step 10: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 487 + 18 = 505 passed, 1 skipped.

---

## Task 5: The authoring and run tools (TASK-029)

**Files:**
- Modify: `backend/wocai/assistant/tools.py`
- Test: `backend/tests/test_assistant_authoring_tools.py`

**Interfaces:**
- Consumes: Task 2's `RunManager.wait`, `RUNTIME_OWNED`, `READ_CAP_CHARS`.
- Produces: `_tool_read_file`, `_tool_write_file`, `_tool_list_files`, `_tool_start_run`, `_tool_resume_run`, `_tool_wait_for_run`, `_tool_get_run_status`; `run_summary(state) -> dict` (module-level, reused by the service for the changelog's run line).

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_assistant_authoring_tools.py`:

```python
import asyncio
import json
import re
from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, fail, finish, tool
from wocai.assistant.tools import AssistantToolset
from wocai.models.types import ToolCall
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.runs import RunManager
from wocai.runtime.tools import READ_CAP_CHARS
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateOutput,
    CreateProject,
    CreateStage,
    UpdateAgentSettings,
)
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.store import ProjectStore

USER = Author()
TURN = Author(kind="assistant", id="20260916-120000")


class OneModel:
    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


def with_run_folder(make_reply):
    def reply(messages):
        found = re.search(r"run folder for this run is (\S+)", messages[0].content or "")
        assert found
        return make_reply(found.group(1).rstrip("."))

    return reply


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(label="fake-agent", base_url="http://mock", model="fake-1", api_key="k")
    )
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake-agent", budgets={}), USER
    )
    await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=Position(x=400, y=0)),
        USER,
    )

    def make(model) -> tuple[RunManager, AssistantToolset]:
        runs = RunManager(
            store=store,
            config=config,
            models=OneModel(model),
            executor=ScriptExecutor(timeout_s=20, memory_cap_mb=1024, output_cap_bytes=16_384),
        )
        return runs, AssistantToolset(store=store, config=config, runs=runs, project="demo", author=TURN)

    return store, make


async def call(toolset, name, **arguments):
    return await toolset.dispatch(ToolCall(id="c1", name=name, arguments=json.dumps(arguments)))


def payload(result) -> dict:
    assert not result.is_error, result.content
    return json.loads(result.content)


async def test_write_and_read_anywhere_in_the_project(world):
    store, make = world
    _, toolset = make(ScriptedModel([]))
    payload(await call(toolset, "write_file", path="agents/extractor/soul.md", text="# extractor\n"))
    payload(await call(toolset, "write_file", path="agents/extractor/workflow/10-extract/rules.md", text="# Stage 10\n"))
    payload(await call(toolset, "write_file", path="agents/extractor/workspace/notes.md", text="scratch"))
    assert (await call(toolset, "read_file", path="agents/extractor/soul.md")).content == "# extractor\n"
    listing = (await call(toolset, "list_files", path="agents/extractor")).content
    assert "agents/extractor/workspace/" in listing
    assert [c.command for c in toolset.changes] == ["WriteFile"] * 3
    assert toolset.changes[0].paths == ["agents/extractor/soul.md"]


@pytest.mark.parametrize(
    ("path", "hint"),
    [
        ("agents/extractor/runs/r1/run-report.md", "runtime"),
        ("agents/extractor/runs/r1/run.json", "runtime"),
        ("agents/extractor/runs/r1/run.log", "runtime"),
        ("agents/extractor/agent.json", "update_node"),
        ("canvas.json", "project store"),
        ("history/x", "project store"),
        ("assistant/transcript.md", "project store"),
        ("../outside.txt", "Illegal path segment"),
    ],
)
async def test_the_five_names_and_the_project_boundary_are_refused(world, path, hint):
    store, make = world
    _, toolset = make(ScriptedModel([]))
    result = await call(toolset, "write_file", path=path, text="x")
    assert result.is_error and hint in result.content
    assert toolset.changes == []


async def test_a_file_inside_a_run_folder_that_is_not_runtime_owned_is_writable(world):
    """The repair layer patches an agent's scratch script in the run folder."""
    store, make = world
    _, toolset = make(ScriptedModel([]))
    payload(await call(toolset, "write_file", path="agents/extractor/runs/r1/fix.py", text="print(1)\n"))
    assert (store.project_root("demo") / "agents/extractor/runs/r1/fix.py").is_file()


async def test_read_file_caps_from_the_front_or_the_tail(world):
    store, make = world
    _, toolset = make(ScriptedModel([]))
    big = "".join(f"line {i}\n" for i in range(20_000))
    assert len(big) > READ_CAP_CHARS
    payload(await call(toolset, "write_file", path="agents/extractor/workspace/big.log", text=big))
    head = (await call(toolset, "read_file", path="agents/extractor/workspace/big.log")).content
    assert head.startswith("line 0\n") and "[truncated" in head
    tail = (await call(toolset, "read_file", path="agents/extractor/workspace/big.log", tail=True)).content
    assert tail.rstrip().endswith("line 19999") and "[truncated" in tail


async def test_start_wait_and_status_round_trip(world):
    store, make = world
    model = ScriptedModel(
        [
            with_run_folder(lambda run: tool("write_file", path=f"{run}/report.md", text="# r\n")),
            with_run_folder(lambda run: finish([f"{run}/report.md"], "Wrote the report.")),
        ]
    )
    runs, toolset = make(model)
    started = payload(await call(toolset, "start_run", agent="extractor"))
    assert started["status"] == "running"
    assert toolset.changes[-1].command == "start_run"
    done = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=30))
    assert done["status"] == "finished"
    assert done["stages"] == [
        {"folder": "10-extract", "status": "finished", "reason": None,
         "outputs": [f"agents/extractor/runs/{started['run_id']}/report.md"]}
    ]
    assert done["report"] == f"agents/extractor/runs/{started['run_id']}/run-report.md"
    latest = payload(await call(toolset, "get_run_status", agent="extractor"))
    assert latest["run_id"] == started["run_id"] and latest["status"] == "finished"


async def test_a_failed_run_is_resumed_from_its_failed_stage(world):
    store, make = world
    model = ScriptedModel(
        [
            fail("read the input", "the input is empty"),
            with_run_folder(lambda run: tool("write_file", path=f"{run}/report.md", text="ok")),
            with_run_folder(lambda run: finish([f"{run}/report.md"], "second try")),
        ]
    )
    runs, toolset = make(model)
    started = payload(await call(toolset, "start_run", agent="extractor"))
    failed = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=30))
    assert failed["status"] == "failed" and "the input is empty" in failed["stages"][0]["reason"]
    resumed = payload(await call(toolset, "resume_run", agent="extractor", run_id=started["run_id"]))
    assert resumed["run_id"] == started["run_id"]
    done = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=30))
    assert done["status"] == "finished"
    assert store.read_run("demo", "extractor", started["run_id"], live=set()).stages[0].attempts == 2


async def test_start_run_refusals_are_tool_errors(world):
    store, make = world
    _, toolset = make(ScriptedModel([]))
    missing = await call(toolset, "start_run", agent="ghost")
    assert missing.is_error and "ghost" in missing.content
    no_run = await call(toolset, "get_run_status", agent="extractor")
    assert no_run.is_error and "no runs" in no_run.content.lower()


async def test_wait_timeout_is_capped_and_returns_a_running_run(world):
    store, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    runs, toolset = make(Held([finish([], "done")]))
    started = payload(await call(toolset, "start_run", agent="extractor"))
    still = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=0))
    assert still["status"] == "running"
    gate.set()
    await asyncio.gather(*list(runs._tasks.values()), return_exceptions=True)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_authoring_tools.py`
Expected: every test fails with a tool error `There is no tool called 'write_file'` (the `assert not result.is_error` in `payload`), or an assertion on `is_error` content.

- [ ] **Step 3: Add the seven tools to `AssistantToolset`**

In `backend/wocai/assistant/tools.py`, after `_tool_move_node`:

```python
    # -- authoring tools -------------------------------------------------

    async def _tool_read_file(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "read_file")
        tail = bool(arguments.get("tail", False))
        content = self._store.read_file(self._project, path)
        if content.binary or content.text is None:
            return ToolResult(content=f"{path} is a binary file, so it cannot be read as text.")
        text = content.text
        if len(text) <= READ_CAP_CHARS:
            return ToolResult(content=text)
        if tail:
            return ToolResult(
                content=f"[truncated: {path} is {len(text)} characters, showing the last "
                f"{READ_CAP_CHARS}.]\n\n" + text[-READ_CAP_CHARS:]
            )
        return ToolResult(
            content=text[:READ_CAP_CHARS]
            + f"\n\n[truncated: {path} is {len(text)} characters, showing the first "
            f"{READ_CAP_CHARS}. Pass tail=true for the end.]"
        )

    async def _tool_write_file(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "write_file")
        text = _require_text(arguments, "text", "write_file")
        _assert_assistant_writable(path)
        await self._apply(WriteFile(project=self._project, path=path, text=text))
        self._record("WriteFile", f"wrote {path}", [path])
        return _ok(path=path, characters=len(text))

    async def _tool_list_files(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "list_files")
        entries = self._store.list_dir(self._project, path)
        return ToolResult(content="\n".join(entries) if entries else f"{path} is empty.")

    # -- run tools -------------------------------------------------------

    async def _tool_start_run(self, arguments: dict) -> ToolResult:
        agent = _require(arguments, "agent", "start_run")
        state = await self._runs.start(self._project, agent, self._author)
        self._record("start_run", f"started run {state.run_id} of '{agent}'", [], None)
        return _ok(**run_summary(state))

    async def _tool_resume_run(self, arguments: dict) -> ToolResult:
        agent = _require(arguments, "agent", "resume_run")
        run_id = _require(arguments, "run_id", "resume_run")
        state = await self._runs.resume(self._project, agent, run_id, self._author)
        self._record("resume_run", f"resumed run {run_id} of '{agent}'", [], None)
        return _ok(**run_summary(state))

    async def _tool_wait_for_run(self, arguments: dict) -> ToolResult:
        agent = _require(arguments, "agent", "wait_for_run")
        run_id = _require(arguments, "run_id", "wait_for_run")
        raw = arguments.get("timeout_s", WAIT_DEFAULT_S)
        if not isinstance(raw, (int, float)):
            return _error("wait_for_run's 'timeout_s' must be a number of seconds.")
        timeout = max(0.0, min(float(raw), WAIT_CAP_S))
        state = await self._runs.wait(self._project, agent, run_id, timeout_s=timeout)
        return _ok(**run_summary(state))

    async def _tool_get_run_status(self, arguments: dict) -> ToolResult:
        agent = _require(arguments, "agent", "get_run_status")
        live = self._runs.live_run_ids(self._project, agent)
        run_id = arguments.get("run_id")
        if isinstance(run_id, str) and run_id:
            return _ok(**run_summary(self._store.read_run(self._project, agent, run_id, live=live)))
        runs = self._store.list_runs(self._project, agent, live=live)
        if not runs:
            return _error(f"Agent {agent!r} has no runs yet.")
        return _ok(**run_summary(runs[0]))
```

Module-level, beside the other helpers:

```python
def run_summary(state: RunState) -> dict[str, Any]:
    """A run as the Assistant reads it: status, per-stage outcome, where the
    report is. No token figures — the panel shows spend; the model acts on
    outcomes."""
    folder = f"agents/{state.agent}/runs/{state.run_id}"
    return {
        "run_id": state.run_id,
        "agent": state.agent,
        "status": state.status,
        "reason": state.reason,
        "stages": [
            {"folder": s.folder, "status": s.status, "reason": s.reason, "outputs": list(s.outputs)}
            for s in state.stages
        ],
        "report": f"{folder}/run-report.md",
        "log": f"{folder}/run.log",
    }


def _require_text(arguments: dict, field: str, tool_name: str) -> str:
    value = arguments.get(field)
    if not isinstance(value, str):
        raise _BadArguments("invalid_name", f"{tool_name} needs a '{field}' argument (a string).")
    return value


def _assert_assistant_writable(path: str) -> None:
    """CR-003 delta 2: "any project file" minus five names.

    The store's own assert_writable refuses canvas.json, history/ and
    assistant/ (store-owned). This adds the runtime-owned three inside a run
    folder — a component that can rewrite run-report.md can edit the trail
    (the same reasoning as CR-002 delta C) — and agent.json, whose model
    label must pass the registry check that only update_node performs.
    """
    parts = normalize_relpath(path).parts
    if len(parts) >= 5 and parts[0] == "agents" and parts[2] == "runs" and parts[-1] in RUNTIME_OWNED:
        raise PathError(
            "store_owned",
            f"{path!r} is written by the runtime and records what the run did; the "
            "Assistant may not edit it. Fix the cause and resume the run instead.",
        )
    if len(parts) == 3 and parts[0] == "agents" and parts[2] == "agent.json":
        raise PathError(
            "store_owned",
            f"{path!r} holds the agent's model and budgets — set them with update_node "
            "so the model label is checked against the registry.",
        )
```

`_require_text` differs from `_require` in one way: an empty string is a
legal file body. The store's `assert_writable` message for `canvas.json`,
`history/` and `assistant/` says "managed by the project store", which is
the "project store" hint the test looks for; `normalize_relpath` refuses
`../outside.txt` first, with `validate_segment`'s "Illegal path segment".

- [ ] **Step 4: Run the authoring-tool tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_authoring_tools.py`
Expected: 15 passed (8 parametrized cases + 7).

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 520 passed, 1 skipped.

---
## Task 6: The system prompt and the turn context (TASK-027)

**Files:**
- Create: `backend/wocai/assistant/prompt.py`
- Test: `backend/tests/test_assistant_prompt.py`

**Interfaces:**
- Consumes: `.docs/conventions.md` (Task 1) as the source of `HOUSE_STYLE`; `ModelView`; `TurnRecord`; the `snapshot()` dict shape from Task 4.
- Produces: `HOUSE_STYLE`, `OBJECT_MODEL`, `WORKING_AGREEMENT`, `PRIOR_TURNS_CAP = 20`, `build_turn_context(*, project, user_text, snapshot, models, assistant_model, prior) -> list[Message]`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_assistant_prompt.py`:

```python
from wocai.assistant.prompt import PRIOR_TURNS_CAP, build_turn_context
from wocai.store.author import Author
from wocai.store.config import ModelView
from wocai.store.transcript import TurnRecord

SNAPSHOT = {
    "project": "demo",
    "nodes": [{"id": "n_1", "type": "input", "path": "files/source.pdf", "label": "source.pdf", "status": "ok", "parent": None}],
    "edges": [],
    "agents": {},
    "unplaced": [],
}
MODELS = [
    ModelView(label="zai", base_url="https://api.z.ai/api/coding/paas/v4", model="glm-5.3-flash", key_set=True, key_file="zai.key", temperature=0.2, max_tokens=4096),
]


def prior(n: int) -> list[TurnRecord]:
    return [
        TurnRecord(
            turn_id=f"20260916-1000{i:02d}",
            project="demo",
            status="finished",
            created_at=f"2026-09-16T10:00:{i:02d}Z",
            requested_by=Author(),
            user_text=f"question {i}",
            reply_text=f"answer {i}",
        )
        for i in range(n)
    ]


def context(**overrides):
    fields = dict(
        project="demo",
        user_text="add an extractor agent wired to source.pdf and run it",
        snapshot=SNAPSHOT,
        models=MODELS,
        assistant_model="zai",
        prior=[],
    )
    fields.update(overrides)
    return build_turn_context(**fields)


def test_shape_is_system_then_history_then_the_user():
    messages = context()
    assert messages[0].role == "system"
    assert messages[-1].role == "user"
    assert messages[-1].content == "add an extractor agent wired to source.pdf and run it"


def test_the_object_model_and_the_house_style_are_taught():
    system = context()[0].content
    for phrase in ("Input", "Agent", "Workflow", "Stage", "Script", "Output", "data_in", "data_out", "chain", "attach"):
        assert phrase in system
    for phrase in (
        "numbered with gaps",
        "one rules.md per stage",
        "Amendments",
        "Stop and name",
        "run report",
        "soul.md is identity",
        "trail stays on disk",
    ):
        assert phrase in system, phrase


def test_the_snapshot_and_the_model_labels_are_in_the_system_message_without_secrets():
    system = context()[0].content
    assert '"files/source.pdf"' in system
    assert "zai" in system and "glm-5.3-flash" in system
    assert "api_key" not in system and "zai.key" not in system


def test_the_assistant_is_told_which_model_it_is_and_what_undo_means_today():
    system = context()[0].content
    assert "You are running on zai" in system
    assert "no undo yet" in system.lower()


def test_prior_turns_are_text_only_and_capped():
    messages = context(prior=prior(PRIOR_TURNS_CAP + 5))
    users = [m for m in messages if m.role == "user"]
    assert len(users) == PRIOR_TURNS_CAP + 1
    assert "question 0" not in " ".join(m.content or "" for m in messages)
    assert "question 5" in users[0].content
    assistants = [m for m in messages if m.role == "assistant"]
    assert all(m.tool_calls == [] for m in assistants)
    assert assistants[0].content == "answer 5"


def test_a_failed_prior_turn_says_so_instead_of_inventing_a_reply():
    failed = prior(1)[0].model_copy(update={"status": "failed", "reply_text": None, "reason": "Stopped after 40 iterations"})
    messages = context(prior=[failed])
    assistant = next(m for m in messages if m.role == "assistant")
    assert "failed" in assistant.content and "40 iterations" in assistant.content


def test_the_todo_marker_never_appears():
    assert "{{TODO" not in context()[0].content
```

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_prompt.py`
Expected: `ModuleNotFoundError: No module named 'wocai.assistant.prompt'`.

- [ ] **Step 3: Write `assistant/prompt.py`**

```python
"""What the Assistant is told, and the conversation a turn starts from.

Pure, like runtime/context.py: takes data, returns messages, reads no file.
HOUSE_STYLE restates `.docs/conventions.md` for the model — when one of the
twelve rules changes, change both. The prompt does not read .docs/ at run
time: the note is for humans and this constant is for the model.
"""

from __future__ import annotations

import json

from wocai.models.types import Message
from wocai.store.config import ModelView
from wocai.store.transcript import TurnRecord

PRIOR_TURNS_CAP = 20
"""Earlier turns fed back, as text only. Tool trails stay in assistant.log —
replaying them would fill the context in three turns, and the Assistant can
get_canvas to see the present (CR-003 delta 12)."""

IDENTITY = """\
You are the Wocai Assistant: a builder that works beside the user on a
visual canvas. You act directly — objects appear and wiring changes as you
work, and the user watches. You build agents, write their souls and stage
rules, wire inputs and outputs, start runs, read what came out, and repair
what failed. You do not run scripts yourself; agents do, inside their runs.

There is no undo yet. Do not delete backing files unless the user asked
for the files to go. Every change you make is listed for the user at the
end of your turn.\
"""

OBJECT_MODEL = """\
The object model — six kinds of node, four kinds of edge:

- Input: a file the user dropped on the canvas, under files/. You cannot
  create one; ask the user to drop the file.
- Agent: a folder agents/<name>/ with soul.md (identity), agent.json (model
  and budgets — set them with update_node), workspace/ (its scratch space),
  runs/ (one folder per run) and workflow/.
- Workflow: the agent's ordered stages. Created with the agent.
- Stage: workflow/<nn>-<name>/rules.md plus an optional scripts/ folder.
- Script: a Python file, in a stage's scripts/ folder or the agent's
  workspace.
- Output: a placeholder agents/<name>/runs/<file> that a run fills. After a
  run it points at the file in the latest run's folder.

Edges: data_in (Input → Agent), data_out (Agent → its Output), chain (one
agent's Output → another Agent), attach (Script → Stage).

A run executes every stage in order. Each stage gets the wired inputs, the
outputs of earlier stages, its rules, and six tools (read_file, write_file,
list_files, run_script, finish_stage, fail_stage). It writes into its run
folder agents/<name>/runs/<run-id>/, and declares its outputs with
finish_stage. The run folder holds run-report.md (one section per stage,
written from the agent's own account), run.log (every tool call) and
run.json (status). A crashing script is not a failure — the agent gets the
traceback and fixes it. A run fails on fail_stage, an exhausted budget, or
a model error, and stops at that stage; resume_run continues from there
after you fixed the cause.\
"""

HOUSE_STYLE = """\
The house style (from the pipeline Wocai generalizes; keep to it):

1. Stages are numbered with gaps: 10-, 20-, 30-. A stage inserted later
   takes a number in between. Reordering renumbers folders.
2. Exactly one rules.md per stage: a title "# Stage NN — Title", a goal,
   the rules, and a "done when" line naming the output file. Lessons
   learned go in an "## Amendments" section at the end, which overrides
   the body on conflict — append, do not rewrite.
3. A stage's rules name its output file and its schema: header row,
   columns, the closed vocabulary of each column.
4. Outputs carry the stage number (10-items.csv, 20-items.csv). A stage
   reads the previous stage's file by name. If the file exists, the stage
   is done.
5. Stop and name what must run first. A stage whose input is missing does
   not invent it or write an empty output: it fails and names the stage
   that produces the missing file. The same for you: never fabricate a
   missing artifact; say what is missing and what produces it.
6. No stage edits another stage's rules.
7. Two kinds of stage, one model: a judgment stage reads and decides; a
   deterministic stage says "run this script, do not improvise".
8. Optional stages never block the main path.
9. Run-report discipline: the report records what was actually done and
   why, counts, judgment calls, anomalies, what went wrong on the way.
   Read the run report before you tell the user how a run went.
10. Open judgment calls are recorded as questions a human can answer
    without the source document.
11. soul.md is identity — who the agent is, its style, its standing
    constraints. rules.md is the job — one stage's. Do not repeat the soul
    in every stage.
12. The trail stays on disk. Failed attempts and scratch files are not
    cleaned up; they are what a human reads to see what happened.\
"""

WORKING_AGREEMENT = """\
How you work:

- Everything happens through tools; paths are project-relative.
- The project as it stands is below, in the shape get_canvas returns. Call
  get_canvas again after your own changes if you need ids you did not keep.
- To build an agent: add_node(agent), write its soul.md, add stages in
  order, write each rules.md, set its model with update_node, wire the
  inputs with connect, add an Output placeholder for what it will produce
  and wire it with data_out. Then start_run and wait_for_run.
- After a run, read its run-report.md before reporting. Say what the run
  actually produced, and where. If it failed, read the failed stage's
  section and the tail of run.log, find the cause at the level it lives —
  a script, a rules.md, the soul, a bad input or wiring — fix it there,
  then resume_run and wait again.
- Prefer small, checkable steps. Do not narrate what you are about to do
  without doing it.
- When you are done, answer the user in plain words: what you built or
  changed, what ran, what came out, what is left. A reply with no tool
  call ends your turn.\
"""


def _models_section(models: list[ModelView], assistant_model: str) -> str:
    listed = "\n".join(f"  {m.label} — {m.model}" for m in models) or "  (none configured)"
    return (
        f"You are running on {assistant_model}. Configured models (label — model "
        f"name), for update_node's 'model':\n{listed}"
    )


def _prior_messages(prior: list[TurnRecord]) -> list[Message]:
    messages: list[Message] = []
    for turn in prior[-PRIOR_TURNS_CAP:]:
        messages.append(Message(role="user", content=turn.user_text))
        if turn.reply_text is not None:
            reply = turn.reply_text
        else:
            reply = f"(that turn {turn.status}: {turn.reason or 'no reason was recorded'})"
        messages.append(Message(role="assistant", content=reply))
    return messages


def build_turn_context(
    *,
    project: str,
    user_text: str,
    snapshot: dict,
    models: list[ModelView],
    assistant_model: str,
    prior: list[TurnRecord],
) -> list[Message]:
    """One system message, the last PRIOR_TURNS_CAP turns as text, the user."""
    system = "\n\n".join(
        [
            IDENTITY,
            OBJECT_MODEL,
            HOUSE_STYLE,
            WORKING_AGREEMENT,
            _models_section(models, assistant_model),
            f"The project '{project}' as it stands:\n{json.dumps(snapshot, indent=1)}",
        ]
    )
    return [
        Message(role="system", content=system),
        *_prior_messages(prior),
        Message(role="user", content=user_text),
    ]
```

- [ ] **Step 4: Run the prompt tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_prompt.py`
Expected: 7 passed.

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 527 passed, 1 skipped.

---

## Task 7: The turn service, its routes and `assistant.changed`

**Files:**
- Create: `backend/wocai/assistant/service.py`
- Create: `backend/wocai/api/assistant.py`
- Modify: `backend/wocai/main.py`, `backend/wocai/api/deps.py`, `backend/wocai/api/__init__.py`
- Modify: `backend/tests/test_api.py` (`MUTATING_ROUTE_COUNT = 31`, module tuple)
- Test: `backend/tests/test_assistant_service.py`, `backend/tests/test_assistant_api.py`

**Interfaces:**
- Consumes: `run_loop(text_ends_loop=True)`, `LoopEvent.content`, `AssistantToolset`, `build_turn_context`, `AppendAssistantLog`, `RecordAssistantTurn`, `store.list_turns`, `summarize` (Task 8 — until then the service uses a one-line placeholder that Task 8 replaces; see Step 3).
- Produces: `AssistantService(store, config, runs, models, emit=None)` with `start(project, text, requested_by) -> TurnView`, `cancel(project, turn_id) -> TurnView`, `list_turns(project) -> list[TurnView]`, `live_turn(project) -> TurnView | None`, `_tasks: dict[str, asyncio.Task]` (tests `settle` on it); routes `GET /projects/{id}/assistant/turns`, `POST /projects/{id}/assistant/turns` `{text}`, `POST /projects/{id}/assistant/turns/{turn_id}/cancel`; the `assistant.changed` event; the `turn_in_progress` code.

- [ ] **Step 1: Write the failing service tests**

Create `backend/tests/test_assistant_service.py`:

```python
import asyncio
import json
from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, boom, finish, say, tool
from wocai.assistant.service import AssistantService
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.runs import RunManager
from wocai.store.commands import Author, CreateProject
from wocai.store.config import AppSettings, ConfigStore, Defaults, ModelEntry
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


class ManyModels:
    """label → adapter. The Assistant and an agent are two labels."""

    def __init__(self, adapters: dict) -> None:
        self.adapters = adapters

    def adapter_for(self, label: str):
        if label not in self.adapters:
            raise PathError("not_found", f"No model labelled {label!r}")
        return self.adapters[label]


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    for label in ("fake-assistant", "fake-agent"):
        config.save_model(ModelEntry(label=label, base_url="http://mock", model="fake-1", api_key="k"))
    config.save_app_settings(AppSettings(assistant_model="fake-assistant"))
    await store.apply(CreateProject(name="demo"), USER)

    def make(assistant_model, agent_model=None, events=None):
        models = ManyModels({"fake-assistant": assistant_model, "fake-agent": agent_model or ScriptedModel([])})
        runs = RunManager(
            store=store,
            config=config,
            models=models,
            executor=ScriptExecutor(timeout_s=20, memory_cap_mb=1024, output_cap_bytes=16_384),
        )

        async def emit(project, view):
            if events is not None:
                events.append(view.model_copy(deep=True))

        return AssistantService(store=store, config=config, runs=runs, models=models, emit=emit)

    return store, config, make


async def settle(service: AssistantService) -> None:
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)


async def test_a_turn_builds_something_and_is_recorded(world):
    store, config, make = world
    events = []
    model = ScriptedModel(
        [
            tool("add_node", type="agent", name="extractor"),
            tool("write_file", path="agents/extractor/soul.md", text="# extractor\n"),
            say("Added the extractor agent and wrote its soul."),
        ]
    )
    service = make(model, events=events)
    view = await service.start("demo", "add an extractor agent", USER)
    assert view.status == "running" and view.turn_id
    await settle(service)

    turns = service.list_turns("demo")
    assert len(turns) == 1
    done = turns[0]
    assert done.status == "finished"
    assert done.reply_text == "Added the extractor agent and wrote its soul."
    assert [c.command for c in done.changes] == ["CreateAgent", "WriteFile"]
    assert done.changelog
    assert done.iterations == 3 and done.usage.prompt_tokens == 30
    assert done.requested_by == USER

    root = store.project_root("demo")
    assert (root / "agents" / "extractor" / "soul.md").read_text(encoding="utf-8") == "# extractor\n"
    assert (root / "assistant" / "transcript.md").is_file()
    log = (root / "assistant" / "assistant.log").read_text(encoding="utf-8")
    assert "[tool_call]" in log and "add_node" in log

    statuses = [e.status for e in events]
    assert statuses[0] == "running" and statuses[-1] == "finished"
    kinds = [s.kind for s in events[-1].steps]
    assert kinds.count("tool_call") == 2 and kinds.count("tool_result") == 2
    assert kinds[-2] == "reply" and kinds[-1] == "end"
    assert events[-1].steps[-2].text == "Added the extractor agent and wrote its soul."


async def test_every_write_of_a_turn_is_authored_by_the_turn(world, monkeypatch):
    store, config, make = world
    seen = []
    original = store.apply

    async def spy(cmd, author):
        seen.append((type(cmd).__name__, author))
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    service = make(ScriptedModel([tool("add_node", type="agent", name="a"), say("ok")]))
    view = await service.start("demo", "x", USER)
    await settle(service)
    turn_author = Author(kind="assistant", id=view.turn_id)
    assert all(author == turn_author for _, author in seen)
    assert {name for name, _ in seen} >= {"CreateAgent", "AppendAssistantLog", "RecordAssistantTurn"}


async def test_one_live_turn_per_project(world):
    store, config, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    service = make(Held([say("done")]))
    await service.start("demo", "first", USER)
    with pytest.raises(PathError) as exc:
        await service.start("demo", "second", USER)
    assert exc.value.code == "turn_in_progress"
    gate.set()
    await settle(service)
    assert len(service.list_turns("demo")) == 1


async def test_no_assistant_model_is_a_clear_refusal(world):
    store, config, make = world
    config.save_app_settings(AppSettings(assistant_model=None))
    service = make(ScriptedModel([say("x")]))
    with pytest.raises(PathError) as exc:
        await service.start("demo", "x", USER)
    assert exc.value.code == "model_not_configured"
    assert service.list_turns("demo") == []


async def test_a_model_error_fails_the_turn_and_names_the_cause(world):
    store, config, make = world
    service = make(ScriptedModel([boom("auth", "the key was refused")]))
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.status == "failed"
    assert turn.reason == "auth: the key was refused"
    assert turn.reply_text is None


async def test_the_iteration_rail_applies_per_turn(world):
    store, config, make = world
    config.save_app_settings(
        AppSettings(assistant_model="fake-assistant", defaults=Defaults(max_iterations=1))
    )
    service = make(ScriptedModel([tool("get_canvas"), tool("get_canvas"), say("never")]))
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.status == "failed" and "1 iterations" in turn.reason


async def test_cancel_ends_the_turn_and_keeps_what_landed(world):
    store, config, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            if len(self.calls) == 1:
                await gate.wait()
            return await super().complete(messages, tools)

    service = make(Held([tool("add_node", type="agent", name="a"), say("never")]))
    view = await service.start("demo", "x", USER)
    await asyncio.sleep(0.05)
    cancelled = await service.cancel("demo", view.turn_id)
    assert cancelled.status == "cancelled"
    assert [c.command for c in cancelled.changes] == ["CreateAgent"]
    assert (store.project_root("demo") / "agents" / "a").is_dir()
    assert service.live_turn("demo") is None
    gate.set()


async def test_list_turns_shows_finished_ones_and_the_live_one(world):
    store, config, make = world
    service = make(ScriptedModel([say("one")]))
    await service.start("demo", "first", USER)
    await settle(service)
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    service2 = make(Held([say("two")]))
    live = await service2.start("demo", "second", USER)
    listed = service2.list_turns("demo")
    assert [t.status for t in listed] == ["finished", "running"]
    assert listed[1].turn_id == live.turn_id
    gate.set()
    await settle(service2)


async def test_turn_ids_do_not_collide_within_a_second(world):
    store, config, make = world
    service = make(ScriptedModel([say("a"), say("b")]))
    first = await service.start("demo", "x", USER)
    await settle(service)
    second = await service.start("demo", "y", USER)
    await settle(service)
    assert first.turn_id != second.turn_id
```

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_service.py`
Expected: `ModuleNotFoundError: No module named 'wocai.assistant.service'`.

- [ ] **Step 3: Write `assistant/service.py`**

```python
"""One Assistant turn, from the user's message to the transcript.

Mirrors RunManager: a turn is a background task, `start` returns as soon as
the turn exists, an observer records every loop event, and a supervisor
task makes the record say something true however the inner task ends.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from wocai.assistant.changelog import summarize
from wocai.assistant.prompt import build_turn_context
from wocai.assistant.tools import AssistantToolset
from wocai.models.types import ModelError
from wocai.runtime.loop import Budget, LoopEvent, run_loop
from wocai.runtime.runs import RunManager
from wocai.store.author import Author
from wocai.store.commands import AppendAssistantLog, RecordAssistantTurn
from wocai.store.config import ConfigStore
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.store.transcript import STEP_TEXT_CAP, Step, TurnRecord, TurnView


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _log_line(when: str, kind: str, detail: str) -> str:
    return f"{when} [{kind}] {' '.join(detail.split())}\n"


def _cap(text: str | None) -> str:
    text = text or ""
    return text if len(text) <= STEP_TEXT_CAP else text[:STEP_TEXT_CAP] + "…"


class AssistantService:
    def __init__(
        self,
        *,
        store: ProjectStore,
        config: ConfigStore,
        runs: RunManager,
        models,
        emit=None,
    ) -> None:
        self._store = store
        self._config = config
        self._runs = runs
        self._models = models
        self._emit = emit
        self._live: dict[str, TurnView] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._inner: dict[str, asyncio.Task] = {}

    # -- public -------------------------------------------------------

    def live_turn(self, project: str) -> TurnView | None:
        return self._live.get(project)

    def list_turns(self, project: str) -> list[TurnView]:
        """Finished turns from the transcript, then the live one if any."""
        finished = [TurnView(**t.model_dump()) for t in self._store.list_turns(project)]
        live = self._live.get(project)
        return finished + ([live] if live is not None else [])

    async def start(self, project: str, text: str, requested_by: Author) -> TurnView:
        self._store.project_root(project)  # 404 before anything else
        if project in self._live:
            raise PathError(
                "turn_in_progress",
                "The Assistant is still working on the previous message. Wait for it "
                "to finish, or cancel it.",
            )
        label = self._config.app_settings().assistant_model
        if not label:
            raise PathError(
                "model_not_configured",
                "No Assistant model is configured — choose one in Settings.",
            )
        adapter = self._models.adapter_for(label)
        turn_id = self._mint_turn_id(project)
        author = Author(kind="assistant", id=turn_id)
        view = TurnView(
            turn_id=turn_id,
            project=project,
            status="running",
            created_at=_now(),
            requested_by=requested_by,
            user_text=text,
        )
        self._live[project] = view
        toolset = AssistantToolset(
            store=self._store, config=self._config, runs=self._runs, project=project, author=author
        )
        messages = build_turn_context(
            project=project,
            user_text=text,
            snapshot=toolset.snapshot(),
            models=self._config.list_models(),
            assistant_model=label,
            prior=self._store.list_turns(project),
        )
        await self._notify(view)
        self._spawn(view, toolset, adapter, messages, author)
        return view

    async def cancel(self, project: str, turn_id: str) -> TurnView:
        key = f"{project}/{turn_id}"
        inner = self._inner.get(key)
        if inner is None:
            raise PathError("not_found", f"Turn {turn_id} is not running")
        inner.cancel()
        task = self._tasks.get(key)
        if task is not None:
            await asyncio.wait([task])
        finished = [t for t in self.list_turns(project) if t.turn_id == turn_id]
        if not finished:
            raise PathError("not_found", f"Turn {turn_id} left no record")
        return finished[0]

    # -- internals ----------------------------------------------------

    def _mint_turn_id(self, project: str) -> str:
        base = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        existing = {t.turn_id for t in self._store.list_turns(project)}
        if base not in existing:
            return base
        suffix = 2
        while f"{base}-{suffix}" in existing:
            suffix += 1
        return f"{base}-{suffix}"

    def _spawn(self, view: TurnView, toolset, adapter, messages, author: Author) -> None:
        key = f"{view.project}/{view.turn_id}"

        async def supervise() -> None:
            inner = asyncio.create_task(self._drive(view, toolset, adapter, messages, author))
            self._inner[key] = inner
            try:
                await inner
            except asyncio.CancelledError:
                await self._finish(view, toolset, "cancelled", "Cancelled by the user", author)
            except BaseException as exc:  # noqa: BLE001 — last line of defence, as in RunManager
                try:
                    await self._finish(
                        view, toolset, "failed", f"{type(exc).__name__}: {exc}", author
                    )
                except Exception:
                    pass
            finally:
                self._inner.pop(key, None)
                self._tasks.pop(key, None)
                self._live.pop(view.project, None)

        self._tasks[key] = asyncio.create_task(supervise())

    async def _drive(self, view: TurnView, toolset, adapter, messages, author: Author) -> None:
        defaults = self._config.app_settings().defaults
        budget = Budget(
            max_iterations=defaults.max_iterations,
            stage_token_budget=defaults.stage_token_budget,
        )

        async def observe(event: LoopEvent) -> None:
            await self._log(view.project, event, author)
            step = self._step_for(event)
            if step is not None:
                view.steps.append(step)
            view.iterations = max(view.iterations, event.iteration)
            if event.usage is not None:
                view.usage = view.usage + event.usage
            await self._notify(view)

        try:
            outcome = await run_loop(
                adapter=adapter,
                messages=messages,
                toolset=toolset,
                budget=budget,
                observer=observe,
                text_ends_loop=True,
            )
        except ModelError as exc:
            await self._finish(view, toolset, "failed", f"{exc.kind}: {exc.message}", author)
            return
        view.usage = outcome.usage
        view.usage_known = outcome.usage_known
        view.iterations = outcome.iterations
        if outcome.status == "finished":
            view.reply_text = outcome.report
            await self._finish(view, toolset, "finished", None, author)
        else:
            await self._finish(view, toolset, "failed", outcome.reason, author)

    @staticmethod
    def _step_for(event: LoopEvent) -> Step | None:
        if event.kind == "iteration":
            if event.content is None or "replied" not in event.detail:
                return None
            return Step(kind="reply", iteration=event.iteration, text=_cap(event.content))
        if event.kind == "tool_call":
            name = event.detail.split(" ", 1)[0]
            return Step(kind="tool_call", iteration=event.iteration, text=_cap(event.detail), tool=name)
        if event.kind == "tool_result":
            name = event.detail.split(":", 1)[0]
            return Step(
                kind="tool_result",
                iteration=event.iteration,
                text=_cap(event.detail),
                tool=name,
                is_error=": error" in event.detail,
            )
        if event.kind == "end":
            return Step(kind="end", iteration=event.iteration, text=_cap(event.detail))
        return None

    async def _finish(self, view: TurnView, toolset, status: str, reason: str | None, author: Author) -> None:
        view.status = status  # type: ignore[assignment]
        view.finished_at = _now()
        view.reason = reason
        view.changes = list(toolset.changes)
        view.changelog = summarize(view.changes)
        record = TurnRecord(**{k: v for k, v in view.model_dump().items() if k != "steps"})
        await self._store.apply(RecordAssistantTurn(project=view.project, record=record), author)
        await self._notify(view)

    async def _log(self, project: str, event: LoopEvent, author: Author) -> None:
        spend = (
            f" [{event.usage.prompt_tokens}p/{event.usage.completion_tokens}c]"
            if event.usage is not None
            else ""
        )
        await self._store.apply(
            AppendAssistantLog(
                project=project,
                text=_log_line(_now(), event.kind, f"#{event.iteration} {event.detail}{spend}"),
            ),
            author,
        )

    async def _notify(self, view: TurnView) -> None:
        if self._emit is not None:
            await self._emit(view.project, view)
```

Until Task 8 lands, create `backend/wocai/assistant/changelog.py` with the
minimal version Task 8 replaces:

```python
from __future__ import annotations

from wocai.store.transcript import Change


def summarize(changes: list[Change]) -> str:
    return ", ".join(c.summary for c in changes) or "no changes"
```

Note on `_finish`'s record: the same usage accounting caveat BUG-010 logged
for runs applies — a turn cancelled mid-call has the events' usage summed
in `view.usage` by the observer, so the cancelled record carries what was
spent. A turn that ends normally takes the outcome's figures.

- [ ] **Step 4: Run the service tests**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_service.py`
Expected: 9 passed.

- [ ] **Step 5: Write the failing API tests**

Create `backend/tests/test_assistant_api.py`:

```python
import asyncio
from pathlib import Path

import httpx
import pytest

from tests.fake_llm import ScriptedModel, say, tool
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import AppSettings, ConfigStore, ModelEntry
from wocai.store.paths import PathError


class ManyModels(ModelManager):
    def __init__(self, config, adapters: dict):
        super().__init__(config=config)
        self._adapters = adapters

    def adapter_for(self, label: str):
        if label not in self._adapters:
            raise PathError("not_found", f"No model labelled {label!r}")
        return self._adapters[label]


@pytest.fixture
async def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(ModelEntry(label="fake-assistant", base_url="http://mock", model="fake-1", api_key="k"))
    config.save_app_settings(AppSettings(assistant_model="fake-assistant"))
    assistant = ScriptedModel([tool("add_node", type="agent", name="extractor"), say("Added it.")])
    app = create_app(model_manager=ManyModels(config, {"fake-assistant": assistant}))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        yield http, app, config


async def settle(app) -> None:
    await asyncio.gather(*list(app.state.assistant._tasks.values()), return_exceptions=True)


async def test_a_turn_starts_returns_running_and_lists_finished(client):
    http, app, _ = client
    started = await http.post("/api/projects/demo/assistant/turns", json={"text": "add an extractor"})
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["status"] == "running" and body["user_text"] == "add an extractor"
    assert body["requested_by"] == {"kind": "user", "id": "local"}
    await settle(app)
    listed = (await http.get("/api/projects/demo/assistant/turns")).json()["turns"]
    assert [t["status"] for t in listed] == ["finished"]
    assert listed[0]["reply_text"] == "Added it."
    assert listed[0]["changes"][0]["command"] == "CreateAgent"
    assert (await http.get("/api/projects/demo")).json()["canvas"]["nodes"][0]["path"] == "agents/extractor"


async def test_a_second_turn_while_one_is_live_is_409(client, monkeypatch):
    http, app, _ = client
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    app.state.models._adapters["fake-assistant"] = Held([say("x")])
    first = await http.post("/api/projects/demo/assistant/turns", json={"text": "one"})
    assert first.status_code == 200
    second = await http.post("/api/projects/demo/assistant/turns", json={"text": "two"})
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "turn_in_progress"
    gate.set()
    await settle(app)


async def test_no_assistant_model_is_409_model_not_configured(client):
    http, app, config = client
    config.save_app_settings(AppSettings(assistant_model=None))
    response = await http.post("/api/projects/demo/assistant/turns", json={"text": "x"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "model_not_configured"


async def test_cancel_route(client):
    http, app, _ = client
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    app.state.models._adapters["fake-assistant"] = Held([say("x")])
    started = (await http.post("/api/projects/demo/assistant/turns", json={"text": "one"})).json()
    cancelled = await http.post(f"/api/projects/demo/assistant/turns/{started['turn_id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    gate.set()


async def test_an_unknown_project_is_404(client):
    http, _, _ = client
    response = await http.post("/api/projects/ghost/assistant/turns", json={"text": "x"})
    assert response.status_code == 404
```

- [ ] **Step 6: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_api.py`
Expected: 404s where 200 is expected (`AttributeError: 'State' object has no attribute 'assistant'` in `settle`, and route-not-found responses).

- [ ] **Step 7: Write `api/assistant.py`, wire `main.py`, `deps.py`, `__init__.py`**

`backend/wocai/api/assistant.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import current_author, get_assistant
from wocai.assistant.service import AssistantService
from wocai.store.author import Author
from wocai.store.transcript import TurnView

router = APIRouter()


class TurnRequest(BaseModel):
    text: str


@router.get("/projects/{project_id}/assistant/turns")
async def list_turns(
    project_id: str, assistant: AssistantService = Depends(get_assistant)
) -> dict:
    """Finished turns plus the live one. The resync read: a client whose socket
    dropped replaces its turn list with this, the way it replaces runs."""
    return {"turns": [turn.model_dump() for turn in assistant.list_turns(project_id)]}


@router.post("/projects/{project_id}/assistant/turns")
async def start_turn(
    project_id: str,
    body: TurnRequest,
    assistant: AssistantService = Depends(get_assistant),
    author: Author = Depends(current_author),
) -> TurnView:
    return await assistant.start(project_id, body.text, author)


@router.post("/projects/{project_id}/assistant/turns/{turn_id}/cancel")
async def cancel_turn(
    project_id: str,
    turn_id: str,
    assistant: AssistantService = Depends(get_assistant),
    author: Author = Depends(current_author),
) -> TurnView:
    return await assistant.cancel(project_id, turn_id)
```

`backend/wocai/api/deps.py` — add:

```python
from wocai.assistant.service import AssistantService


def get_assistant(request: Request) -> AssistantService:
    return request.app.state.assistant
```

`backend/wocai/api/__init__.py` — import `assistant` with the others and
`router.include_router(assistant.router)` after `runs`.

`backend/wocai/main.py` — three edits. In `_STATUS_FOR_CODE`, after
`"model_unreachable": 502,`:

```python
    # Phase 3.
    "turn_in_progress": 409,
```

After the `RunManager` is built:

```python
    async def on_turn_change(project_id: str, view) -> None:
        # Whole TurnView, replace-not-reconcile — the run.changed discipline.
        await hub.broadcast(
            project_id,
            "assistant.changed",
            view.model_dump(),
            {"kind": "assistant", "id": view.turn_id},
        )

    assistant = AssistantService(
        store=store, config=config, runs=runs, models=models, emit=on_turn_change
    )
```

and `app.state.assistant = assistant` beside the other state lines. Import
`from wocai.assistant.service import AssistantService`.

- [ ] **Step 8: Update the route-count test**

In `backend/tests/test_api.py`: `MUTATING_ROUTE_COUNT = 31`; the import
line becomes `from wocai.api import assistant, config, files, graph, objects, projects, runs`
and the tuple `for module in (projects, objects, files, graph, config, runs, assistant)`.

- [ ] **Step 9: Run the API tests and the route-count test**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_api.py tests/test_api.py`
Expected: all pass.

- [ ] **Step 10: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 541 passed, 1 skipped.

---

## Task 8: The changelog (TASK-031)

**Files:**
- Modify: `backend/wocai/assistant/changelog.py` (replace Task 7's placeholder)
- Test: `backend/tests/test_assistant_changelog.py`

**Interfaces:**
- Consumes: `Change` (command, summary, paths, node_id).
- Produces: `summarize(changes: list[Change]) -> str` — the SPEC §6 example shape: `added Agent 'extractor' + 3 stages, wired input.pdf → extractor`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_assistant_changelog.py`:

```python
from wocai.assistant.changelog import summarize
from wocai.store.transcript import Change


def change(command: str, summary: str, *paths: str) -> Change:
    return Change(command=command, summary=summary, paths=list(paths))


def test_the_spec_example():
    changes = [
        change("CreateAgent", "added Agent 'extractor'", "agents/extractor"),
        change("CreateStage", "added stage 10-extract to 'extractor'", "agents/extractor/workflow/10-extract"),
        change("CreateStage", "added stage 20-classify to 'extractor'", "agents/extractor/workflow/20-classify"),
        change("CreateStage", "added stage 30-report to 'extractor'", "agents/extractor/workflow/30-report"),
        change("Connect", "wired input.pdf → extractor"),
    ]
    assert summarize(changes) == "added Agent 'extractor' + 3 stages, wired input.pdf → extractor"


def test_stages_added_to_an_existing_agent_stand_alone():
    changes = [
        change("CreateStage", "added stage 40-verify to 'extractor'", "agents/extractor/workflow/40-verify"),
    ]
    assert summarize(changes) == "added 1 stage to 'extractor'"


def test_writes_are_folded_by_name_and_capped():
    changes = [change("WriteFile", f"wrote agents/x/workflow/{n}0-s/rules.md", f"agents/x/workflow/{n}0-s/rules.md") for n in range(1, 7)]
    assert summarize(changes) == "wrote rules.md ×6"
    mixed = [
        change("WriteFile", "wrote agents/x/soul.md", "agents/x/soul.md"),
        change("WriteFile", "wrote agents/x/workflow/10-a/rules.md", "agents/x/workflow/10-a/rules.md"),
    ]
    assert summarize(mixed) == "wrote soul.md, rules.md"


def test_runs_and_settings_keep_their_own_words():
    changes = [
        change("UpdateAgentSettings", "set 'extractor' model to zai", "agents/extractor/agent.json"),
        change("start_run", "started run 20260916-120000 of 'extractor'"),
    ]
    assert summarize(changes) == "set 'extractor' model to zai, started run 20260916-120000 of 'extractor'"


def test_no_changes():
    assert summarize([]) == "no changes"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_changelog.py`
Expected: 3 failed (the placeholder joins summaries verbatim), 2 pass.

- [ ] **Step 3: Write `assistant/changelog.py`**

```python
"""The one-line account of a turn (SPEC §6): "added Agent 'extractor' + 3
stages, wired to input.pdf". Pure. Phase 4 attaches undo to the same turn."""

from __future__ import annotations

from collections import Counter

from wocai.store.transcript import Change


def _agent_of(change: Change) -> str | None:
    if change.paths and change.paths[0].startswith("agents/"):
        return change.paths[0].split("/")[1]
    return None


def summarize(changes: list[Change]) -> str:
    if not changes:
        return "no changes"
    parts: list[str] = []
    created_agents: dict[str, int] = {}  # agent → index into parts
    pending_stages: Counter[str] = Counter()
    writes: list[str] = []

    def flush_stages() -> None:
        for agent, count in pending_stages.items():
            if agent in created_agents:
                parts[created_agents[agent]] += f" + {count} stage{'s' if count != 1 else ''}"
            else:
                parts.append(f"added {count} stage{'s' if count != 1 else ''} to '{agent}'")
        pending_stages.clear()

    def flush_writes() -> None:
        if not writes:
            return
        names = Counter(path.rsplit("/", 1)[-1] for path in writes)
        listed = ", ".join(f"{name} ×{n}" if n > 1 else name for name, n in names.items())
        parts.append(f"wrote {listed}")
        writes.clear()

    for change in changes:
        if change.command == "CreateAgent":
            flush_stages()
            flush_writes()
            agent = _agent_of(change)
            parts.append(change.summary)
            if agent is not None:
                created_agents[agent] = len(parts) - 1
        elif change.command == "CreateStage":
            flush_writes()
            agent = _agent_of(change)
            if agent is not None:
                pending_stages[agent] += 1
            else:
                parts.append(change.summary)
        elif change.command == "WriteFile":
            flush_stages()
            writes.extend(change.paths)
        else:
            flush_stages()
            flush_writes()
            parts.append(change.summary)
    flush_stages()
    flush_writes()
    return ", ".join(parts)
```

- [ ] **Step 4: Run the changelog tests, then the service test that asserts on it**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_changelog.py tests/test_assistant_service.py`
Expected: all pass.

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 546 passed, 1 skipped.

---
## Task 9: The chat panel (TASK-030)

The frontend has no component-render harness (no testing-library; tests are
store and pure-function tests under vitest + jsdom). This task keeps to
that: the store and the formatting helpers are tested, the components are
typechecked, and the two exit-test flows in Task 10 prove the backend end
to end. A browser walk of the panel is Phase 5's TASK-046.

**Files:**
- Create: `frontend/src/api/assistantTypes.ts`
- Create: `frontend/src/store/assistantStore.ts`, `frontend/src/store/assistantStore.test.ts`
- Create: `frontend/src/assistant/format.ts`, `frontend/src/assistant/format.test.ts`
- Create: `frontend/src/assistant/AssistantPanel.tsx`, `TurnItem.tsx`, `Composer.tsx`, `Greeting.tsx`
- Modify: `frontend/src/api/types.ts`, `frontend/src/api/client.ts`, `frontend/src/api/ws.ts`, `frontend/src/api/ws.test.ts`, `frontend/src/App.tsx`, `frontend/src/app.css`, `frontend/src/store/canvasStore.ts`, `frontend/src/store/canvasStore.test.ts`, `frontend/src/inspector/Inspector.tsx`, `frontend/src/inspector/FileEditor.tsx`

**Interfaces:**
- Consumes: the `TurnView` wire shape (Task 3 / Task 7), the three routes (Task 7), `assistant.changed` frames.
- Produces: `useAssistantStore` (`turns`, `seq`, `dock`, `resetTurns`, `resyncTurns`, `upsertTurn`, `applyAssistantEvent`, `setDock`), `orderedTurns(turns)`, `liveTurn(turns)`, `stepLabel(step)`, `turnStatusLabel(turn)`; `useCanvasStore.lastFileChange`.

- [ ] **Step 1: Wire types and client**

`frontend/src/api/assistantTypes.ts`:

```ts
import type { Usage } from './runTypes'

/** Phase 3 wire types. `TurnView` is what GET /assistant/turns returns and
 *  what every `assistant.changed` frame carries — one reader for both. */
export interface Change {
  command: string
  summary: string
  paths: string[]
  node_id: string | null
}

export type StepKind = 'reply' | 'tool_call' | 'tool_result' | 'end'

export interface Step {
  kind: StepKind
  iteration: number
  text: string
  tool: string | null
  is_error: boolean
}

export type TurnStatus = 'running' | 'finished' | 'failed' | 'cancelled'

export interface TurnView {
  turn_id: string
  project: string
  status: TurnStatus
  created_at: string
  finished_at: string | null
  requested_by: { kind: string; id: string }
  user_text: string
  reply_text: string | null
  changes: Change[]
  changelog: string
  usage: Usage
  usage_known: boolean
  iterations: number
  reason: string | null
  steps: Step[]
}
```

In `frontend/src/api/types.ts`, `WsEvent.type` becomes
`'canvas.changed' | 'file.changed' | 'project.deleted' | 'run.changed' | 'assistant.changed'`.

In `frontend/src/api/client.ts`, import `TurnView` from `./assistantTypes`
and add to `api`, after `deleteRun`:

```ts
  listTurns: (p: string) => request<{ turns: TurnView[] }>(`/api/projects/${p}/assistant/turns`),
  startTurn: (p: string, text: string) =>
    request<TurnView>(`/api/projects/${p}/assistant/turns`, json({ text })),
  cancelTurn: (p: string, turnId: string) =>
    request<TurnView>(`/api/projects/${p}/assistant/turns/${turnId}/cancel`, { method: 'POST' }),
```

- [ ] **Step 2: Write the failing store test**

`frontend/src/store/assistantStore.test.ts`:

```ts
import { beforeEach, describe, expect, it } from 'vitest'

import { liveTurn, orderedTurns, useAssistantStore } from './assistantStore'
import type { TurnView } from '../api/assistantTypes'
import type { WsEvent } from '../api/types'

const turn = (overrides: Partial<TurnView> & { turn_id: string }): TurnView => ({
  project: 'demo',
  status: 'finished',
  created_at: '2026-09-16T10:00:00Z',
  finished_at: '2026-09-16T10:00:30Z',
  requested_by: { kind: 'user', id: 'local' },
  user_text: 'add an agent',
  reply_text: 'done',
  changes: [],
  changelog: 'no changes',
  usage: { prompt_tokens: 100, completion_tokens: 10 },
  usage_known: true,
  iterations: 2,
  reason: null,
  steps: [],
  ...overrides,
})

const frame = (payload: TurnView, seq: number): WsEvent => ({
  type: 'assistant.changed',
  seq,
  payload,
  author: { kind: 'assistant', id: payload.turn_id },
})

beforeEach(() => useAssistantStore.getState().resetTurns())

describe('assistantStore', () => {
  it('takes the server turn list verbatim and orders by creation time', () => {
    useAssistantStore.getState().replaceTurns(
      [turn({ turn_id: 't2', created_at: '2026-09-16T10:05:00Z' }), turn({ turn_id: 't1' })],
      3,
    )
    expect(orderedTurns(useAssistantStore.getState().turns).map((t) => t.turn_id)).toEqual(['t1', 't2'])
    expect(useAssistantStore.getState().seq).toBe(3)
  })

  it('ignores a frame whose seq is not newer', () => {
    useAssistantStore.getState().replaceTurns([turn({ turn_id: 't1', status: 'running' })], 5)
    useAssistantStore.getState().applyAssistantEvent(frame(turn({ turn_id: 't1' }), 4))
    expect(useAssistantStore.getState().turns.t1.status).toBe('running')
  })

  it('applies a newer frame, replacing the whole turn', () => {
    useAssistantStore.getState().replaceTurns([turn({ turn_id: 't1', status: 'running' })], 5)
    const later = turn({ turn_id: 't1', steps: [{ kind: 'reply', iteration: 1, text: 'hi', tool: null, is_error: false }] })
    useAssistantStore.getState().applyAssistantEvent(frame(later, 6))
    expect(useAssistantStore.getState().turns.t1.status).toBe('finished')
    expect(useAssistantStore.getState().turns.t1.steps).toHaveLength(1)
  })

  it('a resync clears the high-water mark', () => {
    useAssistantStore.getState().replaceTurns([turn({ turn_id: 't1' })], 40)
    useAssistantStore.getState().resyncTurns([turn({ turn_id: 't1' })])
    expect(useAssistantStore.getState().seq).toBe(0)
    useAssistantStore.getState().applyAssistantEvent(frame(turn({ turn_id: 't2' }), 1))
    expect(Object.keys(useAssistantStore.getState().turns).sort()).toEqual(['t1', 't2'])
  })

  it('finds the live turn', () => {
    useAssistantStore.getState().replaceTurns(
      [turn({ turn_id: 't1' }), turn({ turn_id: 't2', status: 'running', finished_at: null })],
      1,
    )
    expect(liveTurn(useAssistantStore.getState().turns)?.turn_id).toBe('t2')
  })

  it('upserts an HTTP response without touching seq', () => {
    useAssistantStore.getState().replaceTurns([], 9)
    useAssistantStore.getState().upsertTurn(turn({ turn_id: 't1', status: 'running' }))
    expect(useAssistantStore.getState().turns.t1.status).toBe('running')
    expect(useAssistantStore.getState().seq).toBe(9)
  })

  it('remembers the dock', () => {
    useAssistantStore.getState().setDock('bottom')
    expect(useAssistantStore.getState().dock).toBe('bottom')
  })
})
```

- [ ] **Step 3: Run it to verify it fails**

Run: `cd frontend && npx vitest run src/store/assistantStore.test.ts`
Expected: FAIL — cannot resolve `./assistantStore`.

- [ ] **Step 4: Write `store/assistantStore.ts`**

```ts
import { create } from 'zustand'

import type { TurnView } from '../api/assistantTypes'
import type { WsEvent } from '../api/types'

export type TurnsById = Record<string, TurnView>
export type Dock = 'right' | 'bottom' | 'hidden'

const DOCK_KEY = 'wocai.assistant.dock'

function readDock(): Dock {
  try {
    const stored = window.localStorage.getItem(DOCK_KEY)
    return stored === 'right' || stored === 'bottom' || stored === 'hidden' ? stored : 'right'
  } catch {
    return 'right'
  }
}

function writeDock(dock: Dock): void {
  try {
    window.localStorage.setItem(DOCK_KEY, dock)
  } catch {
    // A per-viewer convenience only; nothing depends on it persisting.
  }
}

/** Oldest first — a conversation reads top to bottom. Same string-compare
 *  reasoning as runsForAgent: UTC ISO-8601 sorts as text. */
export function orderedTurns(turns: TurnsById): TurnView[] {
  return Object.values(turns).sort((a, b) =>
    a.created_at === b.created_at
      ? a.turn_id < b.turn_id ? -1 : 1
      : a.created_at < b.created_at ? -1 : 1,
  )
}

export function liveTurn(turns: TurnsById): TurnView | undefined {
  return Object.values(turns).find((turn) => turn.status === 'running')
}

interface AssistantStoreState {
  turns: TurnsById
  seq: number
  dock: Dock
  resetTurns: () => void
  replaceTurns: (turns: TurnView[], seq?: number) => void
  resyncTurns: (turns: TurnView[]) => void
  upsertTurn: (turn: TurnView) => void
  applyAssistantEvent: (event: WsEvent) => void
  setDock: (dock: Dock) => void
}

export const useAssistantStore = create<AssistantStoreState>((set, get) => ({
  turns: {},
  seq: 0,
  dock: readDock(),

  resetTurns: () => set({ turns: {}, seq: 0 }),

  // The server is authoritative: replace, never merge (runStore.replaceRuns).
  replaceTurns: (turns, seq) =>
    set((state) => ({
      turns: Object.fromEntries(turns.map((turn) => [turn.turn_id, turn])),
      seq: seq ?? state.seq,
    })),

  // Clears the high-water mark, for the reason runStore.resyncRuns states:
  // a restarted backend's hub counts from 1 again.
  resyncTurns: (turns) => get().replaceTurns(turns, 0),

  upsertTurn: (turn) => set((state) => ({ turns: { ...state.turns, [turn.turn_id]: turn } })),

  applyAssistantEvent: (event) => {
    if (event.type !== 'assistant.changed') return
    if (event.seq <= get().seq) return
    const turn = event.payload as TurnView
    set((state) => ({ seq: event.seq, turns: { ...state.turns, [turn.turn_id]: turn } }))
  },

  setDock: (dock) => {
    writeDock(dock)
    set({ dock })
  },
}))
```

- [ ] **Step 5: Run the store test**

Run: `cd frontend && npx vitest run src/store/assistantStore.test.ts`
Expected: 7 passed.

- [ ] **Step 6: Route the frame and resync turns on every open**

In `frontend/src/api/ws.ts`, import `useAssistantStore`; in `onopen`, after
the runs resync, add:

```ts
      api
        .listTurns(projectId)
        .then((result) => useAssistantStore.getState().resyncTurns(result.turns))
        .catch(() => {
          // Same reasoning as the runs resync above.
        })
```

and in `onmessage`, before the `run.changed` branch:

```ts
      if (frame.type === 'assistant.changed') {
        useAssistantStore.getState().applyAssistantEvent(frame)
        return
      }
```

In `frontend/src/api/ws.test.ts`, add after the existing tests (the
`FakeSocket` is already there):

```ts
it('routes assistant frames to the assistant store, not the canvas store', async () => {
  const { useAssistantStore } = await import('../store/assistantStore')
  useAssistantStore.getState().resetTurns()
  connectCanvasSocket('demo', vi.fn())
  const socket = FakeSocket.instances[0]
  socket.onopen?.()
  socket.onmessage?.({
    data: JSON.stringify({
      type: 'assistant.changed',
      seq: 1,
      payload: {
        turn_id: 't1', project: 'demo', status: 'running', created_at: '2026-09-16T10:00:00Z',
        finished_at: null, requested_by: { kind: 'user', id: 'local' }, user_text: 'x',
        reply_text: null, changes: [], changelog: '', usage: { prompt_tokens: 0, completion_tokens: 0 },
        usage_known: true, iterations: 0, reason: null, steps: [],
      },
      author: { kind: 'assistant', id: 't1' },
    }),
  })
  expect(useAssistantStore.getState().turns.t1.status).toBe('running')
  expect(useCanvasStore.getState().seq).toBe(0)
})
```

The existing `ws.test.ts` stubs `WebSocket` but not `fetch`; the resync
calls in `onopen` reject through `api`'s own transport-failure path and are
caught. If vitest reports an unhandled rejection from `listTurns`, stub
`fetch` in `beforeEach`: `vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))))`.

Run: `cd frontend && npx vitest run src/api/ws.test.ts`
Expected: 4 passed.

- [ ] **Step 7: Write the failing format test**

`frontend/src/assistant/format.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import { stepLabel, turnStatusLabel } from './format'
import type { Step, TurnView } from '../api/assistantTypes'

const step = (overrides: Partial<Step>): Step => ({
  kind: 'tool_call', iteration: 1, text: '', tool: null, is_error: false, ...overrides,
})

describe('stepLabel', () => {
  it('names a tool call by its tool and the first argument line', () => {
    expect(stepLabel(step({ kind: 'tool_call', tool: 'add_node', text: 'add_node {"type": "agent", "name": "extractor"}' })))
      .toBe('add_node {"type": "agent", "name": "extractor"}')
  })
  it('marks a failed result', () => {
    expect(stepLabel(step({ kind: 'tool_result', tool: 'write_file', text: 'write_file: error — nope', is_error: true })))
      .toBe('✗ write_file: error — nope')
    expect(stepLabel(step({ kind: 'tool_result', tool: 'write_file', text: 'write_file: ok — Wrote 12', is_error: false })))
      .toBe('✓ write_file: ok — Wrote 12')
  })
  it('passes a reply through', () => {
    expect(stepLabel(step({ kind: 'reply', text: 'I will read the report first.' }))).toBe('I will read the report first.')
  })
})

describe('turnStatusLabel', () => {
  const base = { reason: null, iterations: 3, usage: { prompt_tokens: 900, completion_tokens: 100 }, usage_known: true } as TurnView
  it('says how a turn stands', () => {
    expect(turnStatusLabel({ ...base, status: 'running' })).toBe('working · 3 iterations · 1,000 tok')
    expect(turnStatusLabel({ ...base, status: 'finished' })).toBe('done · 3 iterations · 1,000 tok')
    expect(turnStatusLabel({ ...base, status: 'failed', reason: 'auth: refused' })).toBe('failed: auth: refused · 3 iterations · 1,000 tok')
    expect(turnStatusLabel({ ...base, status: 'cancelled' })).toBe('cancelled · 3 iterations · 1,000 tok')
    expect(turnStatusLabel({ ...base, status: 'finished', usage_known: false })).toBe('done · 3 iterations · unknown')
  })
})
```

- [ ] **Step 8: Write `assistant/format.ts`**

```ts
import type { Step, TurnView } from '../api/assistantTypes'
import { spendLabel } from '../store/runStore'

/** One line per step, as the panel lists them while a turn works. */
export function stepLabel(step: Step): string {
  if (step.kind === 'tool_result') return `${step.is_error ? '✗' : '✓'} ${step.text}`
  return step.text
}

export function turnStatusLabel(turn: TurnView): string {
  const head =
    turn.status === 'running' ? 'working'
    : turn.status === 'finished' ? 'done'
    : turn.status === 'failed' ? `failed: ${turn.reason ?? 'no reason recorded'}`
    : 'cancelled'
  return `${head} · ${turn.iterations} iterations · ${spendLabel(turn.usage, turn.usage_known)}`
}
```

Run: `cd frontend && npx vitest run src/assistant/format.test.ts`
Expected: 4 passed.

- [ ] **Step 9: The components**

`frontend/src/assistant/Greeting.tsx` — SPEC §14, static, no tokens:

```tsx
export function Greeting({ modelConfigured, onOpenSettings }: {
  modelConfigured: boolean
  onOpenSettings: () => void
}) {
  return (
    <div className="assistant-greeting">
      <p>
        I am the Wocai Assistant. Drop a file on the canvas, or tell me what to
        build — for example: <em>“Add an extractor agent wired to this PDF and run it.”</em>
      </p>
      {!modelConfigured && (
        <p className="assistant-greeting-hint">
          No Assistant model is configured yet.{' '}
          <button type="button" className="link" onClick={onOpenSettings}>Choose one in Settings</button>
        </p>
      )}
    </div>
  )
}
```

`frontend/src/assistant/Composer.tsx`:

```tsx
import { useState } from 'react'

export function Composer({ disabled, busy, onSend, onCancel }: {
  disabled: boolean
  busy: boolean
  onSend: (text: string) => void
  onCancel: () => void
}) {
  const [text, setText] = useState('')
  const send = () => {
    const trimmed = text.trim()
    if (!trimmed || disabled || busy) return
    onSend(trimmed)
    setText('')
  }
  return (
    <form
      className="assistant-composer"
      onSubmit={(event) => {
        event.preventDefault()
        send()
      }}
    >
      <textarea
        value={text}
        placeholder={disabled ? 'Choose an Assistant model in Settings first' : 'Tell the Assistant what to build…'}
        disabled={disabled}
        rows={3}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) send()
        }}
      />
      <div className="assistant-composer-actions">
        {busy ? (
          <button type="button" onClick={onCancel}>Cancel</button>
        ) : (
          <button type="submit" disabled={disabled || !text.trim()}>Send</button>
        )}
      </div>
    </form>
  )
}
```

`frontend/src/assistant/TurnItem.tsx`:

```tsx
import { useState } from 'react'

import type { TurnView } from '../api/assistantTypes'
import { stepLabel, turnStatusLabel } from './format'

export function TurnItem({ turn }: { turn: TurnView }) {
  const live = turn.status === 'running'
  const [showSteps, setShowSteps] = useState(live)
  const open = live || showSteps

  return (
    <li className={`turn turn-${turn.status}`}>
      <div className="turn-user">{turn.user_text}</div>

      {turn.steps.length > 0 && (
        <div className="turn-steps">
          <button type="button" className="link" onClick={() => setShowSteps(!showSteps)}>
            {open ? '▾' : '▸'} {turn.steps.length} steps
          </button>
          {open && (
            <ol>
              {turn.steps.map((step, index) => (
                <li key={index} className={`turn-step turn-step-${step.kind}${step.is_error ? ' turn-step-error' : ''}`}>
                  {stepLabel(step)}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}

      {turn.reply_text && <div className="turn-reply">{turn.reply_text}</div>}

      {turn.status !== 'running' && (
        <div className="turn-changelog" title={turn.changes.map((c) => c.paths.join(', ')).filter(Boolean).join('\n')}>
          {turn.changelog}
        </div>
      )}

      <div className="turn-status">{turnStatusLabel(turn)}</div>
    </li>
  )
}
```

`frontend/src/assistant/AssistantPanel.tsx`:

```tsx
import { useEffect, useMemo, useState } from 'react'

import { api, ApiFailure } from '../api/client'
import type { AppSettings } from '../api/runTypes'
import { liveTurn, orderedTurns, useAssistantStore, type Dock } from '../store/assistantStore'
import { Composer } from './Composer'
import { Greeting } from './Greeting'
import { TurnItem } from './TurnItem'

const DOCKS: Dock[] = ['right', 'bottom', 'hidden']

/**
 * The chat beside the canvas (SPEC §6, §4). Reads `assistant.changed` state
 * out of the store; sends through the same routes anything else would.
 * Canvas changes the Assistant makes arrive through `canvas.changed` like
 * any other mutation — this component never touches the canvas store.
 */
export function AssistantPanel({ projectId, onOpenSettings }: {
  projectId: string
  onOpenSettings: () => void
}) {
  const turns = useAssistantStore((s) => s.turns)
  const dock = useAssistantStore((s) => s.dock)
  const setDock = useAssistantStore((s) => s.setDock)
  const upsertTurn = useAssistantStore((s) => s.upsertTurn)
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.getAppSettings().then(setSettings).catch(() => setSettings(null))
  }, [])

  const ordered = useMemo(() => orderedTurns(turns), [turns])
  const live = liveTurn(turns)
  const modelConfigured = settings?.assistant_model != null

  const send = (text: string) => {
    setError(null)
    api
      .startTurn(projectId, text)
      .then(upsertTurn)
      .catch((failure: ApiFailure) => setError(failure.message))
  }
  const cancel = () => {
    if (!live) return
    api.cancelTurn(projectId, live.turn_id).then(upsertTurn).catch(() => {})
  }

  if (dock === 'hidden') {
    return (
      <button type="button" className="assistant-show" onClick={() => setDock('right')}>
        Assistant{live ? ' · working' : ''}
      </button>
    )
  }

  return (
    <section className={`assistant assistant-${dock}`} aria-label="Assistant">
      <header className="assistant-bar">
        <span>Assistant</span>
        <span className="assistant-dock">
          {DOCKS.map((d) => (
            <button key={d} type="button" className={d === dock ? 'active' : ''} onClick={() => setDock(d)}>
              {d}
            </button>
          ))}
        </span>
      </header>
      {ordered.length === 0 ? (
        <Greeting modelConfigured={modelConfigured} onOpenSettings={onOpenSettings} />
      ) : (
        <ol className="assistant-turns">
          {ordered.map((turn) => <TurnItem key={turn.turn_id} turn={turn} />)}
        </ol>
      )}
      {error && <div className="assistant-error">{error}</div>}
      <Composer disabled={!modelConfigured} busy={live !== undefined} onSend={send} onCancel={cancel} />
    </section>
  )
}
```

- [ ] **Step 10: Mount it**

In `frontend/src/App.tsx`: import `AssistantPanel` and `useAssistantStore`;
select `const dock = useAssistantStore((s) => s.dock)` and
`const resetTurns = useAssistantStore((s) => s.resetTurns)`; call
`resetTurns()` beside `resetRuns()` in the project effect (and add it to
the dependency array); render the shell as
`<div className={`app app-dock-${dock}`}>` and add
`<AssistantPanel projectId={projectId} onOpenSettings={() => setShowSettings(true)} />`
after `<Inspector … />`. When the dock is `hidden`, the panel renders only
its show button, which the header hosts: place `<AssistantPanel>` inside
`<header>` instead when `dock === 'hidden'` — simplest is to render it in
both places conditionally:

```tsx
      <header>
        …
        {dock === 'hidden' && (
          <AssistantPanel projectId={projectId} onOpenSettings={() => setShowSettings(true)} />
        )}
        <button type="button" onClick={() => setShowSettings(true)}>Settings</button>
      </header>
      <Palette />
      <Canvas projectId={projectId} />
      <Inspector projectId={projectId} onOpenSettings={() => setShowSettings(true)} />
      {dock !== 'hidden' && (
        <AssistantPanel projectId={projectId} onOpenSettings={() => setShowSettings(true)} />
      )}
      <RunMonitor projectId={projectId} />
```

In `frontend/src/app.css`, replace the `.app` grid block with three
variants and add the panel styles:

```css
.app {
  display: grid;
  height: 100vh;
  width: 100vw;
  grid-template-rows: 48px 1fr auto;
}

.app-dock-hidden {
  grid-template-columns: 220px 1fr 340px;
  grid-template-areas:
    'header header header'
    'palette canvas inspector'
    'runs runs runs';
}

.app-dock-right {
  grid-template-columns: 220px 1fr 340px 380px;
  grid-template-areas:
    'header header header header'
    'palette canvas inspector assistant'
    'runs runs runs runs';
}

.app-dock-bottom {
  grid-template-columns: 220px 1fr 340px;
  grid-template-rows: 48px 1fr 280px auto;
  grid-template-areas:
    'header header header'
    'palette canvas inspector'
    'assistant assistant assistant'
    'runs runs runs';
}

.assistant {
  grid-area: assistant;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  border-left: 1px solid #e5e4e7;
  border-top: 1px solid #e5e4e7;
}

.assistant-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 10px;
  font-size: 13px;
  border-bottom: 1px solid #e5e4e7;
}

.assistant-dock button { font-size: 12px; margin-left: 4px; }
.assistant-dock button.active { font-weight: 600; }

.assistant-turns {
  list-style: none;
  margin: 0;
  padding: 8px 10px;
  overflow-y: auto;
  flex: 1;
  min-height: 0;
}

.turn { margin-bottom: 14px; font-size: 13px; }
.turn-user { font-weight: 600; white-space: pre-wrap; }
.turn-steps ol { margin: 4px 0 0 0; padding-left: 18px; color: #6b6d76; font-family: ui-monospace, monospace; font-size: 12px; }
.turn-step-error { color: #b42318; }
.turn-reply { margin-top: 6px; white-space: pre-wrap; }
.turn-changelog { margin-top: 6px; font-size: 12px; color: #3b3d47; border-left: 3px solid #d7d6db; padding-left: 8px; }
.turn-status { margin-top: 4px; font-size: 11px; color: #6b6d76; }
.turn-failed .turn-status { color: #b42318; }

.assistant-greeting { padding: 12px; font-size: 13px; flex: 1; }
.assistant-greeting-hint { color: #6b6d76; }
.assistant-error { padding: 6px 10px; color: #b42318; font-size: 12px; }

.assistant-composer { border-top: 1px solid #e5e4e7; padding: 8px 10px; display: flex; flex-direction: column; gap: 6px; }
.assistant-composer textarea { width: 100%; box-sizing: border-box; font: inherit; resize: vertical; }
.assistant-composer-actions { display: flex; justify-content: flex-end; }
.assistant-show { font-size: 13px; }
```

- [ ] **Step 11: The inspector follows an Assistant edit (delta 11)**

`frontend/src/store/canvasStore.ts`: add to `CanvasState` and `EMPTY`

```ts
  lastFileChange: { path: string; seq: number } | null
```
(`null` in `EMPTY`), and in `applyEvent`'s `else` branch:

```ts
    } else if (event.type === 'file.changed') {
      set({ seq: event.seq, lastFileChange: { path: (event.payload as { path: string }).path, seq: event.seq } })
    } else {
      set({ seq: event.seq })
    }
```

Add to `frontend/src/store/canvasStore.test.ts`:

```ts
  it('records the last file.changed path so an open editor can refresh', () => {
    useCanvasStore.getState().applyEvent({
      type: 'file.changed', seq: 7, payload: { path: 'agents/x/soul.md' }, author: { kind: 'assistant', id: 't1' },
    })
    expect(useCanvasStore.getState().lastFileChange).toEqual({ path: 'agents/x/soul.md', seq: 7 })
    expect(useCanvasStore.getState().seq).toBe(7)
  })
```

`frontend/src/inspector/Inspector.tsx`, in `FilePane`: select
`const lastFileChange = useCanvasStore((s) => s.lastFileChange)` and add a
second effect after the fetch effect:

```tsx
  // SPEC §4: Assistant edits "animate in as they happen". A file.changed
  // for THIS path re-fetches; FileEditor decides whether to adopt the new
  // text (clean draft) or to offer a reload (dirty draft). Never clobbers.
  useEffect(() => {
    if (!lastFileChange || lastFileChange.path !== path) return
    api.readFile(projectId, path).then(setContent).catch(() => {})
  }, [lastFileChange, projectId, path])
```

`frontend/src/inspector/FileEditor.tsx`: replace the draft handling:

```tsx
  const [draft, setDraft] = useState(initial)
  const [stale, setStale] = useState(false)
  const baseRef = useRef(initial)
  useEffect(() => {
    setDraft(initial)
    baseRef.current = initial
    setStale(false)
  }, [path])
  // A new `initial` for the SAME path means the server's copy changed —
  // the user's own save (FilePane mirrors the saved text) or someone else's
  // write (the Assistant, a run). Adopt it when the draft is untouched;
  // otherwise keep the draft and say so.
  useEffect(() => {
    if (initial === baseRef.current) return
    if (draft === baseRef.current) {
      setDraft(initial)
      setStale(false)
    } else {
      setStale(true)
    }
    baseRef.current = initial
  }, [initial])
```

(`useRef` joins the react import.) In the editor's toolbar, beside the
Save button:

```tsx
      {stale && (
        <span className="editor-stale">
          changed on the server —{' '}
          <button type="button" className="link" onClick={() => { setDraft(initial); setStale(false) }}>
            reload
          </button>
        </span>
      )}
```

and in `app.css`: `.editor-stale { font-size: 12px; color: #b54708; }`.

- [ ] **Step 12: Checkpoint**

Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: 62 + 7 + 4 + 1 + 1 = 75 passed; tsc clean.
Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 546 passed, 1 skipped (unchanged).

Then a manual look, not a test: `docker compose -f docker-compose.dev.yml up -d`,
`cd frontend && npm run dev`, open a project, confirm the panel docks
right / bottom / hidden and the greeting shows. Do not send a message
against a real model in this step — that is a live call and is not part
of any task in this plan.

---

## Task 10: The Phase 3 exit tests and housekeeping (TASK-032)

**Files:**
- Modify: `backend/tests/fake_llm.py` (`from_last_result`)
- Create: `backend/tests/test_phase3_integration.py`
- Modify: `Wocai/SPEC.md` (four approved deltas), `.docs/architecture.md`, `.docs/todo.md`, `.docs/todo_done.md`, `.claude/CLAUDE.md`

**Interfaces:**
- Consumes: everything above, through the real HTTP API and the hub.
- Produces: the two SPEC §15 exit flows as automated tests; the docs as they must read once Phase 3 is complete.

- [ ] **Step 1: Add `from_last_result` to the harness**

Append to `backend/tests/fake_llm.py`:

```python
def from_last_result(make_reply: Callable[[dict], "Reply"]) -> Callable[[list[Message]], "Reply"]:
    """A scripted reply built from the LAST tool result, parsed as JSON.

    The Assistant's mutating tools answer with a JSON object and the store
    mints the ids, so a script cannot know a node id or a run id ahead of
    time — it reads them back the way the model would.
    """

    def reply(messages: list[Message]) -> "Reply":
        last = next(m for m in reversed(messages) if m.role == "tool")
        return make_reply(json.loads(last.content or "{}"))

    return reply
```

- [ ] **Step 2: Write the two exit tests**

Create `backend/tests/test_phase3_integration.py`:

```python
"""Phase 3's exit criterion (SPEC §15), under the fake LLM.

Two flows, both through the real HTTP API with the real store, run manager,
loop, both toolsets, the scope gate, the script executor, real subprocesses
and real files. Two scripted models: one plays the Assistant, one plays the
agent. No token is spent.
"""

import asyncio
import re
from pathlib import Path

import httpx
import pytest

from tests.fake_llm import ScriptedModel, fail, finish, from_last_result, say, tool
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import AppSettings, ConfigStore, ModelEntry
from wocai.store.paths import PathError

BROKEN = "rows = ['a', 'b']\nopen('10-items.csv', 'w').write(rows)\n"
FIXED = "rows = ['a', 'b']\nopen('10-items.csv', 'w').write('\\n'.join(rows) + '\\n')\n"

SOUL = "# extractor\n\nYou pull the items out of whatever you are handed.\n"
RULES_10 = "# Stage 10 — extract\n\nWrite 10-items.csv, one item per line.\n\nDone when 10-items.csv exists in the run folder.\n"


def with_run_folder(make_reply):
    def reply(messages):
        found = re.search(r"run folder for this run is (\S+)", messages[0].content or "")
        assert found, "the stage context no longer names the run folder"
        return make_reply(found.group(1).rstrip("."))

    return reply


class ManyModels(ModelManager):
    def __init__(self, config, adapters: dict):
        super().__init__(config=config)
        self._adapters = adapters

    def adapter_for(self, label: str):
        if label not in self._adapters:
            raise PathError("not_found", f"No model labelled {label!r}")
        return self._adapters[label]


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    for label in ("fake-assistant", "fake-agent"):
        config.save_model(ModelEntry(label=label, base_url="http://mock", model="fake-1", api_key="k"))
    config.save_app_settings(AppSettings(assistant_model="fake-assistant"))
    adapters: dict = {}
    app = create_app(model_manager=ManyModels(config, adapters))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        await http.post("/api/projects", json={"name": "phase3"})
        await http.post(
            "/api/projects/phase3/files",
            data={"x": "0", "y": "200"},
            files={"uploads": ("source.pdf", b"%PDF-1.4 not really", "application/pdf")},
        )
        yield http, app, adapters, tmp_path


async def settle(app) -> None:
    await asyncio.gather(*list(app.state.assistant._tasks.values()), return_exceptions=True)
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


def drain(queue: asyncio.Queue) -> list[dict]:
    frames = []
    while not queue.empty():
        frames.append(queue.get_nowait())
    return frames


async def test_add_an_extractor_agent_wired_to_this_pdf_and_run_it(world):
    http, app, adapters, tmp_path = world
    ids: dict[str, str] = {}

    def remember_agent(snapshot: dict):
        ids["agent"] = snapshot["agents"]["extractor"]["node_id"]
        ids["input"] = next(n["id"] for n in snapshot["nodes"] if n["type"] == "input")
        return tool("update_node", node_id=ids["agent"], model="fake-agent")

    assistant = ScriptedModel(
        [
            tool("add_node", type="agent", name="extractor"),
            tool("add_node", type="stage", agent="extractor", name="extract"),
            tool("add_node", type="stage", agent="extractor", name="classify"),
            tool("add_node", type="stage", agent="extractor", name="report"),
            tool("write_file", path="agents/extractor/soul.md", text=SOUL),
            tool("write_file", path="agents/extractor/workflow/10-extract/rules.md", text=RULES_10),
            tool("get_canvas"),
            from_last_result(remember_agent),
            lambda messages: tool("connect", source=ids["input"], target=ids["agent"], type="data_in"),
            tool("add_node", type="output", agent="extractor", filename="report.md"),
            from_last_result(lambda out: tool("connect", source=ids["agent"], target=out["node_id"], type="data_out")),
            tool("start_run", agent="extractor"),
            from_last_result(lambda run: tool("wait_for_run", agent="extractor", run_id=run["run_id"], timeout_s=60)),
            from_last_result(lambda run: tool("read_file", path=run["report"])),
            say("Built extractor with 3 stages, wired source.pdf, ran it: report.md is on the canvas."),
        ]
    )
    agent = ScriptedModel(
        [
            with_run_folder(lambda run: tool("write_file", path=f"{run}/10-items.csv", text="a\nb\n")),
            with_run_folder(lambda run: finish([f"{run}/10-items.csv"], "Two items.")),
            finish([], "Nothing to classify in this fixture."),
            with_run_folder(lambda run: tool("write_file", path=f"{run}/report.md", text="# Report\n\n2 items.\n")),
            with_run_folder(lambda run: finish([f"{run}/report.md"], "Reported on 2 items.")),
        ]
    )
    adapters.update({"fake-assistant": assistant, "fake-agent": agent})
    queue = app.state.hub.subscribe("phase3")

    started = await http.post(
        "/api/projects/phase3/assistant/turns",
        json={"text": "add an extractor agent wired to this PDF and run it"},
    )
    assert started.status_code == 200, started.text
    turn_id = started.json()["turn_id"]
    await settle(app)

    # 1. The turn finished with the reply the script ended on.
    turns = (await http.get("/api/projects/phase3/assistant/turns")).json()["turns"]
    turn = next(t for t in turns if t["turn_id"] == turn_id)
    assert turn["status"] == "finished", turn["reason"]
    assert turn["reply_text"].startswith("Built extractor with 3 stages")

    # 2. The changes and the changelog say what happened.
    commands = [c["command"] for c in turn["changes"]]
    assert commands.count("CreateAgent") == 1 and commands.count("CreateStage") == 3
    assert commands.count("WriteFile") == 2 and commands.count("Connect") == 2
    assert "UpdateAgentSettings" in commands and "CreateOutput" in commands and "start_run" in commands
    assert "added Agent 'extractor' + 3 stages" in turn["changelog"]
    assert "wired source.pdf → extractor" in turn["changelog"]

    # 3. The run really ran, with the fake AGENT, and its output landed.
    runs = (await http.get("/api/projects/phase3/agents/extractor/runs")).json()["runs"]
    assert len(runs) == 1 and runs[0]["status"] == "finished"
    view = (await http.get("/api/projects/phase3")).json()
    outputs = {n["path"]: n["status"] for n in view["canvas"]["nodes"] if n["type"] == "output"}
    assert outputs[f"agents/extractor/runs/{runs[0]['run_id']}/report.md"] == "ok"
    workflow = tmp_path / "projects/phase3/agents/extractor/workflow"
    assert sorted(p.name for p in workflow.iterdir()) == ["10-extract", "20-classify", "30-report"]

    # 4. The transcript is on disk, the human copy and the machine copy.
    assistant_dir = tmp_path / "projects/phase3/assistant"
    assert "## Turn 1" in (assistant_dir / "transcript.md").read_text(encoding="utf-8")
    assert len((assistant_dir / "transcript.jsonl").read_text(encoding="utf-8").strip().splitlines()) == 1

    # 5. Every canvas change the Assistant made is authored by THIS turn; the
    #    run's own writes are authored by the run. Phase 4 groups on exactly this.
    frames = drain(queue)
    app.state.hub.unsubscribe("phase3", queue)
    canvas_authors = {(f["author"]["kind"], f["author"]["id"]) for f in frames if f["type"] == "canvas.changed"}
    assert ("assistant", turn_id) in canvas_authors
    assert any(kind == "agent_run" for kind, _ in canvas_authors)
    assert not any(kind == "user" for kind, _ in canvas_authors)
    assistant_frames = [f for f in frames if f["type"] == "assistant.changed"]
    assert assistant_frames[0]["payload"]["status"] == "running"
    assert assistant_frames[-1]["payload"]["status"] == "finished"
    assert any(s["kind"] == "tool_call" for s in assistant_frames[-1]["payload"]["steps"])

    # 6. The Assistant was never offered run_script; the agent never saw add_node.
    assert all("run_script" not in {t.name for t in offered} for offered in assistant.tools_offered)
    assert all("add_node" not in {t.name for t in offered} for offered in agent.tools_offered)

    # 7. No secret anywhere in the project folder.
    for path in (tmp_path / "projects").rglob("*"):
        if path.is_file():
            assert "api_key" not in path.read_text(errors="ignore")


async def test_look_at_what_failed_and_fix_it(world):
    http, app, adapters, tmp_path = world

    # Build the agent through the API, with a defective script attached to
    # stage 10 — the Phase 2 live exit test's count.py, in miniature.
    agent_node = (await http.post("/api/projects/phase3/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}})).json()["node_id"]
    await http.post("/api/projects/phase3/agents/extractor/stages", json={"name": "extract"})
    await http.post("/api/projects/phase3/agents/extractor/stages", json={"name": "report"})
    await http.post("/api/projects/phase3/scripts", json={"owner": "agents/extractor/workflow/10-extract/scripts", "name": "count", "position": {"x": 0, "y": 100}})
    script_path = "agents/extractor/workflow/10-extract/scripts/count.py"
    await http.put(f"/api/projects/phase3/file?path={script_path}", json={"text": BROKEN})
    await http.patch("/api/projects/phase3/agents/extractor/settings", json={"model": "fake-agent", "budgets": {}})
    input_id = next(n["id"] for n in (await http.get("/api/projects/phase3")).json()["canvas"]["nodes"] if n["type"] == "input")
    await http.post("/api/projects/phase3/edges", json={"source": input_id, "target": agent_node, "type": "data_in"})

    agent = ScriptedModel(
        [
            # attempt 1: run the attached script as-is, it crashes, give up
            tool("run_script", path=script_path),
            fail("ran count.py as attached; TypeError on write(rows)", "a count.py that joins the rows"),
            # attempt 2, after the Assistant fixed the attached script
            tool("run_script", path=script_path),
            with_run_folder(lambda run: finish([f"{run}/10-items.csv"], "count.py wrote two rows.")),
            with_run_folder(lambda run: tool("write_file", path=f"{run}/report.md", text="# Report\n\n2 items.\n")),
            with_run_folder(lambda run: finish([f"{run}/report.md"], "Reported.")),
        ]
    )
    adapters["fake-agent"] = agent
    started = await http.post("/api/projects/phase3/agents/extractor/runs")
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]
    await settle(app)
    failed = (await http.get(f"/api/projects/phase3/agents/extractor/runs/{run_id}")).json()
    assert failed["status"] == "failed"
    assert agent.saw_tool_result_containing("TypeError"), "the planted crash did not happen"

    run_folder = f"agents/extractor/runs/{run_id}"
    assistant = ScriptedModel(
        [
            tool("get_run_status", agent="extractor"),
            tool("read_file", path=f"{run_folder}/run-report.md"),
            tool("read_file", path=f"{run_folder}/run.log", tail=True),
            tool("read_file", path=script_path),
            tool("write_file", path=script_path, text=FIXED),
            tool("resume_run", agent="extractor", run_id=run_id),
            tool("wait_for_run", agent="extractor", run_id=run_id, timeout_s=60),
            say("Stage 10 failed because count.py passed a list to write(). I fixed the attached script and re-ran from stage 10; the run finished."),
        ]
    )
    adapters["fake-assistant"] = assistant

    turn = await http.post("/api/projects/phase3/assistant/turns", json={"text": "look at what failed and fix it"})
    assert turn.status_code == 200, turn.text
    await settle(app)

    turns = (await http.get("/api/projects/phase3/assistant/turns")).json()["turns"]
    done = turns[-1]
    assert done["status"] == "finished", done["reason"]
    writes = [c for c in done["changes"] if c["command"] == "WriteFile"]
    assert [c["paths"] for c in writes] == [[script_path]]
    assert "resumed run" in done["changelog"]

    final = (await http.get(f"/api/projects/phase3/agents/extractor/runs/{run_id}")).json()
    assert final["status"] == "finished"
    assert final["stages"][0]["attempts"] == 2
    assert agent.saw_tool_result_containing("exit code 0")

    report = (tmp_path / "projects/phase3" / run_folder / "run-report.md").read_text(encoding="utf-8")
    assert report.count("## Stage 10 —") == 2 and "(FAILED)" in report
    log = (tmp_path / "projects/phase3" / run_folder / "run.log").read_text(encoding="utf-8")
    assert "run scope" not in log, "the attached script must be runnable in place (BUG-008)"
    assert (tmp_path / "projects/phase3" / script_path).read_text(encoding="utf-8") == FIXED
```

- [ ] **Step 3: Run them**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_phase3_integration.py -v`
Expected: 2 passed. If one fails, that is a finding about the work above,
not about the test — fix the cause in the task that owns it and re-run.

- [ ] **Step 4: Amend `Wocai/SPEC.md` for the four approved deltas (CR-003)**

Make these edits and no others; keep the spec's register.

- **§3** (the project-on-disk contract), where it names the app-managed
  files: add the `assistant/` folder — `transcript.md` (the conversation,
  human-readable), `transcript.jsonl` (the same turns for the app: status,
  changes, spend) and `assistant.log` (the Assistant's tool trail) — as
  store-owned, beside `canvas.json` and `run.json`. (delta 1)
- **§6**, the Authoring row: "read/write any project file … **except** the
  runtime's own `run.json`, `run-report.md` and `run.log`, and `agent.json`,
  whose model reference is set through `update_node` so it is checked
  against the model manager." (delta 2)
- **§6**, the Runs row: add `resume_run` and `wait_for_run`. (delta 5)
- **§9** "Assistant stream" and **§15** Phase 3 "streaming": say the stream
  is per event — each reply, tool call and result reaches the panel as it
  happens over the same WebSocket as canvas and run events; token-level
  streaming is not in v1. (delta 3)
- The spec's preamble, where it lists the amendments of 2026-09-03: add a
  line naming these four, with today's date.

- [ ] **Step 5: Update `.docs/architecture.md`**

The status paragraph: Phase 3 built and exit-tested (today's date). The
component map gains `wocai/assistant/` (tools, prompt, service, changelog,
placement) and `store/transcript.py`, `store/author.py`, `api/assistant.py`,
each with one line. The on-disk contract gains the `assistant/` folder and
its three files, store-owned. The event vocabulary gains
`assistant.changed`. The error vocabulary gains `turn_in_progress`. The
invariants: Assistant writes are `Author(kind="assistant", id=<turn-id>)`;
one turn's writes share one id — Phase 4's transaction key. The "Not built
yet" paragraph loses the Assistant and keeps history/undo, the watcher, the
production image and Playwright. Record the two Phase 2 changes this phase
made deliberately (`text_ends_loop`, `RunManager.wait`) and the guard's
move onto `RunManager`. Do not describe anything a test found broken as if
it works.

- [ ] **Step 6: Move the tasks and update the status**

In `.docs/todo.md`: remove TASK-026 to TASK-032; the Phase 3 heading
becomes `— **complete**` with one paragraph like Phase 2's (exit test run
today, both flows, under the fake LLM, discrepancies logged as BUG entries
if any were found). TASK tally: `48 total (16 open, 32 done)`. In
`.docs/todo_done.md`, add TASK-026 to TASK-032 under a
`### Phase 3 — Assistant (complete, exit-tested <date>)` heading, each with
a one-paragraph record of what was delivered and where it lives, in the
Phase 2 entries' style. CR-003 already sits there; add one line to it: "the
four amendments landed in SPEC.md on <date>".

In `.claude/CLAUDE.md`: the Status paragraph says Phase 3 is built and
exit-tested and **Phase 4 (History) is next**; "How to Run" gains one line
after the model-configuration paragraph: "Choose the Assistant's model in
Settings (`assistant_model`), or the chat panel says so and offers the
Settings button." The Context Files line about plans gains
`phase-3-assistant.md`. The Stack line gains `wocai/assistant/`.

- [ ] **Step 7: Final checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
Expected: 548 passed, 1 skipped.
Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: 75 passed; tsc clean.

Phase 3 is complete. Phase 4 begins with TASK-033.

---

## Notes for the executor

**What this plan deliberately does not build.** No undo, no redo, no
`history/` writes, no file watcher (Phase 4). No token streaming and no
`stream()` on the adapter. No `run_script` for the Assistant and no script
executor in `wocai/assistant/`. No `PlaceFile` command and no tray drag
(TASK-036). No Output pinning (TASK-045), no Markdown renderer, no first-run
wizard (TASK-042), no production image, no Playwright, no Assistant memory
(TASK-048). If a task seems to need one of these, it does not — re-read the
task.

**Where Phase 4 hooks in.** Every write of a turn carries
`Author(kind="assistant", id=<turn-id>)` into `ProjectStore.apply`, the one
insertion point for the history entry. Grouping a turn's entries into one
transaction is a filter on `(kind, id)`. `TurnView.turn_id` is what the
panel's undo button will send. Nothing in this phase needs to change for
that.

**The one thing not to compromise.** No automated test spends a token, and
no key reaches the frontend, a project folder, a prompt, a log line or a
transcript. The system prompt is built from `ModelView`, which has no key
field; keep it that way.

**Counts.** The expected test counts in each checkpoint assume the suite
stands at 467 passed / 1 skipped when Task 1 starts (the state after
BUG-009's fix on 2026-09-15). If the suite has moved, adjust the arithmetic
and say so in the task's report; the direction and the per-task delta are
what matter.

**If the spec turns out to be wrong.** Stop and raise it with the user; log
it under CR-001. Twelve points are already ruled in this plan's spec-delta
table — read it before assuming a thirteenth is new.
