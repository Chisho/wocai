# Phase 8D — Token Economy (Caching and Masking): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The tool loop (agents and the Assistant) spends fewer tokens with no loss of quality: the provider's automatic prompt cache hits as often as possible and its hit rate is shown, and old, large, read-only tool results are masked in the request.

**Architecture:** Fixed content goes first in every request and volatile content moves out of the system message (the agent's run folder and manifest go to the first user message; the Assistant's canvas snapshot goes to the current user message, and its earlier-turn window slides in batches). `Usage` carries `cached_tokens`, and the one accumulator records it. A new pure module `runtime/masking.py` builds the request **view** from the unchanged message list: once the estimated size passes a trigger, it replaces every eligible old read-only tool result with a fixed stub in one batch, and a cleared result stays cleared with the same text. Each clearing is recorded in `run.json`, the report and `assistant.log`.

**Tech Stack:** Python 3.12, pydantic, httpx (the OpenAI-compatible adapter); pytest with the fake LLM (`tests/fake_llm.py`) and the mock server (`tests/mock_openai.py`) — no test spends tokens; React/TypeScript, Zustand, vitest, Playwright.

**Spec:** [`.docs/plans/phase-8d-token-economy-design.md`](phase-8d-token-economy-design.md) (approved 2026-09-25), with the rulings below (2026-09-27), which change it where the code moved on in 8B and 8C.

## Rulings of 2026-09-27 (the user, on the architect's gap report)

They are CR-009 items D6–D21 (one per ruling, R1 = D6 … R16 = D21); D1–D5 are the design's.

| # | Ruling |
|---|---|
| R1 | **Stage context order.** The system message holds only fixed text: the identity line, the soul, the stage position, the rules, and the working agreement with **no run folder in it** ("your run folder is named in the first message"). The first user message holds `Run stage X.`, then `Your run folder for this run is …`, the manifest (both path forms, as today), the deliverables, and the resume facts last. The BUG-009 teaching about the two path forms stays. |
| R2 | **The Assistant.** The system message holds IDENTITY, OBJECT_MODEL, HOUSE_STYLE, WORKING_AGREEMENT, the models list, the app memory, the project memory — no id, no time. The canvas snapshot moves to the **start of the current turn's user message**. The earlier-turn window slides **in batches**: keep between 20 and 30 earlier turns; when there are more than 30, drop the oldest down to 20. |
| R3 | **Tool order stays fixed** (not sorted). A test pins that the serialized tool list is byte-identical on every call. |
| R4 | **Clearable set.** Each toolset gives a map `tool name → stub kind`. A tool not in the map is never cleared. Agent: `read_file`, `list_files` → `refetch`; `run_script` → `rerun_agent`. Assistant: `get_canvas`, `read_file`, `list_files`, `get_run_status`, `wait_for_run` → `refetch`; `run_script`, `sync_environment` → `saved_output`. Every other tool (all that change things) is never cleared. |
| R5 | **Size estimate.** When the last response reported `prompt_tokens > 0`: that value plus characters ÷ 4 of every message added since. Otherwise: characters ÷ 4 over the whole view plus the JSON of the tool specs. Always the view that was sent, never the full list. |
| R6 | **Trigger.** `trigger_ratio × context_window` when the model entry sets `context_window`; a flat **100,000** tokens (no ratio) when it does not. |
| R7 | **Head.** Every message that was seeded (`len(messages)` when `run_loop` starts) is never cleared: for an agent the system and first user messages; for the Assistant the system message, the earlier turns and the current user message. One helper. |
| R8 | **Masking after redaction.** The view reads only `messages`, which the loop already redacted. The stub's `<N>` is the length of the redacted text. |
| R9 | **Per attempt / per turn.** Masking state starts empty at each stage attempt and each Assistant turn. The resume facts are in the head and are never cleared. The clearings of an attempt go into `run.json` (with the attempt number) and into that attempt's report section, including the `(INTERRUPTED)` section written at resume. The message list lives in memory for one attempt only; it is not stored on disk (corrects the design). |
| R10 | **The Assistant** uses the same engine and the same settings, read at the start of each turn; each turn has its own state; a clearing writes a line to `assistant.log`, not a step in the panel. Its trigger uses the Assistant model's `context_window`. |
| R11 | **Budgets unchanged.** The stage token budget stays `prompt + completion`, cached tokens included; the hit rate is shown beside it. |
| R12 | **Settings.** Nested `Defaults.masking` (`app.json` key `masking`): `enabled: bool = True`; `trigger_ratio: float = 0.6` (`gt=0`, `le=0.95`); `keep_recent: int = 5` (`ge=1`); `min_clear_tokens: int = 20000` (`ge=0`). An `app.json` without `masking` loads the defaults (a pydantic default, not a legacy path). `ModelEntry.context_window: int | None` (`ge=1024`); a PATCH with an explicit `null` clears it. |
| R13 | **Cache reported.** `ChatResponse.cache_reported: bool` (true when the provider sent either cache field). `StageState`, `RunState` and `TurnRecord` keep `cache_reported`, true once any call reported it. The hit rate and "N cached" are shown only when usage is known AND the cache was reported; otherwise nothing (never 0%). |
| R14 | **No Coding Plan cost figures** in code or SPEC; the exit check records the real `cached_tokens` and hit rate only. |
| R15 | **SPEC §16** gets: "Context compaction (TASK-071): an LLM summary step in the request-view function, when masking is not enough." |
| R16 | **Prefix test = message-wise.** Between clearings, every earlier message's wire form (canonical JSON) is equal in the next request, and the `tools` bytes are equal. At a clearing, the first changed message is after the head. The mock server also keeps the raw body. |

## Global Constraints

- Language of every doc, comment, prompt text and message you write: ASD-STE100.
- No backward compatibility, no alias, no dead code (`.claude/rules/rules.md`).
- No test spends real tokens or uses the network: the fake LLM and the mock OpenAI-compatible server only. Live checks are manual and explicit (Task 9).
- The loop keeps the full `messages` list unchanged; masking is a view built from it. A cleared result stays cleared, with the same text, for the rest of the attempt or turn.
- The stub texts, exactly:
  - `refetch`: `[Old tool result cleared: <N> chars. Call <tool> again with the same arguments if you need it.]`
  - `rerun_agent`: `[Old tool result cleared: <N> chars. Running the script again repeats what it does. To keep output, have the script write it to a file.]`
  - `saved_output`: `[Old tool result cleared: <N> chars. The full output is in the file named in the call's result; read it with read_file.]`
- Nothing in the system message of an agent stage or of the Assistant holds a run id, a date, a time or a counter.
- Masking defaults: `enabled` true, `trigger_ratio` 0.6, `keep_recent` 5, `min_clear_tokens` 20000; the flat trigger without `context_window` is 100,000 tokens.
- The adapter reads `usage.prompt_tokens_details.cached_tokens`, else `usage.prompt_cache_hit_tokens`, else 0 (with type checks).
- `ModelAdapter` (`models/types.py`) keeps its one method; the loop does not learn about the model registry — the caller gives it `trigger_tokens`.
- The one accumulator rule (BUG-012) holds: usage is summed once per call, in the observer.
- Tests: backend `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest`; frontend `cd frontend && npm test`, `npm run lint`, `npm run build`, `npm run e2e`.
- A commit after each task.

## Review Focus

1. **A provider that sends no usage, or `prompt_tokens: 0`** — the estimate falls back to characters ÷ 4 over the view and tools (R5); masking still triggers; the hit rate shows nothing. Pinned in Task 6 and Task 7.
2. **A resumed stage** — the new attempt's system message is byte-identical to the first attempt's; the resume facts are the last part of the first user message; masking state starts empty; the interrupted attempt's clearings appear in its `(INTERRUPTED)` section. Pinned in Task 3 and Task 7.
3. **A cleared result that held a configured key** — no form of the key reaches the adapter (the view reads redacted messages). Pinned in Task 7.
4. **An Assistant turn after the canvas changed** — the system message and the kept earlier turns are byte-identical to the previous turn's; only the current user message differs. Pinned in Task 4.
5. **Masking on a turn with only mutating tool calls** (`add_node`, `write_file` …) — nothing is cleared, whatever the size. Pinned in Task 6.

---

## File Structure

| File | Change | Responsibility |
|---|---|---|
| `backend/wocai/models/types.py` | modify | `Usage.cached_tokens`; `ChatResponse.cache_reported` |
| `backend/wocai/models/openai_compat.py` | modify | parse the two cache fields |
| `backend/tests/fake_llm.py`, `backend/tests/mock_openai.py` | modify | `cached=`; cached, DeepSeek and no-cache variants; raw body |
| `backend/wocai/store/runstate.py`, `backend/wocai/store/transcript.py` | modify | `cache_reported`; masking record per attempt; masking settings per stage |
| `backend/wocai/runtime/report.py` | modify | "N cached" and masking lines in the stage section and turn section |
| `backend/wocai/runtime/context.py` | modify | system message fixed; run folder, manifest, deliverables, resume facts in the first user message |
| `backend/wocai/assistant/prompt.py` | modify | new order; snapshot in the user message; batch window |
| `backend/wocai/store/config.py`, `backend/wocai/api/config.py`, `backend/openapi.json` | modify | `Defaults.masking`; `ModelEntry.context_window` |
| `backend/wocai/runtime/masking.py` | create | `MaskingSettings`, `MaskState`, `estimate`, `build_request_view`, stubs |
| `backend/wocai/runtime/loop.py` | modify | send the view; `mask` events |
| `backend/wocai/runtime/runs.py`, `backend/wocai/assistant/service.py`, `backend/wocai/runtime/tools.py`, `backend/wocai/assistant/tools.py` | modify | settings per stage/turn; `trigger_tokens`; clearable maps; records |
| `backend/tests/*` | create / modify | see each task |
| `frontend/src/…` | modify | hit rate; Masking block in Settings; context window in the model form |
| `Wocai/SPEC.md`, `.docs/architecture.md`, `.claude/CLAUDE.md`, `.docs/todo.md`, `.docs/todo_done.md` | modify | docs |
| `.docs/plans/phase-8d-exit-test.md` | create | exit record |

---

### Task 1: `cached_tokens` in `Usage` and in the adapter

**Agent:** agent-runtime-specialist.

**Files:**
- Modify: `backend/wocai/models/types.py:49-74`, `backend/wocai/models/openai_compat.py:204-214`
- Modify: `backend/tests/fake_llm.py`, `backend/tests/mock_openai.py`
- Test: `backend/tests/test_model_adapter.py`, `backend/tests/test_mock_openai.py`

**Interfaces:**
- Produces: `Usage(prompt_tokens=0, completion_tokens=0, cached_tokens=0)` with `__add__` summing all three; `ChatResponse.cache_reported: bool = False`; `fake_llm` helpers accept `cached=` (and `cache_reported` follows: true when `cached` is given); `mock_openai` gains `ok_text_cached(text, cached)`, `ok_text_deepseek(text, hit)` (field `prompt_cache_hit_tokens`), and records `raw_bodies: list[bytes]`.

- [ ] **Step 1: Write the failing tests**

`test_model_adapter.py`:

```python
@pytest.mark.parametrize("usage, cached, reported", [
    ({"prompt_tokens": 100, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 80}}, 80, True),
    ({"prompt_tokens": 100, "completion_tokens": 5, "prompt_cache_hit_tokens": 60}, 60, True),
    ({"prompt_tokens": 100, "completion_tokens": 5,
      "prompt_tokens_details": {"cached_tokens": 70}, "prompt_cache_hit_tokens": 60}, 70, True),
    ({"prompt_tokens": 100, "completion_tokens": 5}, 0, False),
    ({"prompt_tokens": 100, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": "x"}}, 0, False),
    ({"prompt_tokens": 100, "completion_tokens": 5, "prompt_tokens_details": None}, 0, False),
])
async def test_the_adapter_reads_cached_tokens(mock_server, usage, cached, reported):
    mock_server.reply({"choices": [{"message": {"role": "assistant", "content": "hi"}, "finish_reason": "stop"}],
                       "usage": usage})
    response = await adapter_for(mock_server).complete([Message(role="user", content="x")], [])
    assert response.usage.cached_tokens == cached
    assert response.cache_reported is reported


def test_usage_addition_keeps_cached_tokens():
    total = Usage(prompt_tokens=10, completion_tokens=1, cached_tokens=4) + Usage(prompt_tokens=5, cached_tokens=2)
    assert (total.prompt_tokens, total.completion_tokens, total.cached_tokens) == (15, 1, 6)
```

Use the fixture names `test_model_adapter.py` already uses for the mock server and the adapter. A bool is not a count: `True` must not read as 1 (`isinstance(value, bool)` is refused before `isinstance(value, int)`).

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_model_adapter.py -q`
Expected: FAIL (`Usage` has no `cached_tokens`).

- [ ] **Step 3: Implement**

`types.py`:

```python
class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    """The part of `prompt_tokens` the provider served from its prompt
    cache (Phase 8D). Inside `prompt_tokens`, never added to it."""

    @property
    def total(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            cached_tokens=self.cached_tokens + other.cached_tokens,
        )
```

`ChatResponse` gains `cache_reported: bool = False` with the docstring: "True when the provider sent a cache field. A provider with no cache field is not a 0% hit rate; the display says nothing then (R13)."

`openai_compat.py`, in `_parse`:

```python
def _count(value) -> int | None:
    """A token count the provider sent, or None. A bool is not a count."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _cached(usage_body: dict) -> int | None:
    details = usage_body.get("prompt_tokens_details")
    if isinstance(details, dict):
        cached = _count(details.get("cached_tokens"))
        if cached is not None:
            return cached
    return _count(usage_body.get("prompt_cache_hit_tokens"))
```

and `usage=Usage(..., cached_tokens=cached or 0)`, `cache_reported=cached is not None`.

`fake_llm.py`: `say`/`tool`/`batch`/`commentary` take `cached: int | None = None`; the scripted response sets `usage.cached_tokens = cached or 0` and `cache_reported = cached is not None`. `mock_openai.py`: the two variants above; the request handler appends `await request.body()` to `raw_bodies` before it parses.

- [ ] **Step 4: Run the tests** — `pytest tests/test_model_adapter.py tests/test_mock_openai.py -q` → PASS; then the whole backend suite → PASS.

- [ ] **Step 5: Commit** — `git commit -m "8D: cached_tokens in Usage, read from either provider field; cache_reported"` (with the Co-Authored-By line).

---

### Task 2: Record cached tokens (run.json, report, transcript)

**Agent:** backend-developer.

**Files:**
- Modify: `backend/wocai/store/runstate.py` (`StageState`, `RunState`), `backend/wocai/store/transcript.py` (`TurnRecord`, `turn_section`), `backend/wocai/runtime/report.py` (`stage_section`, `_figures`), `backend/wocai/runtime/runs.py` (the observer at :887-917, `_write_section`, the interrupted section at :439-458), `backend/wocai/runtime/loop.py` (`LoopEvent.cache_reported`), `backend/wocai/assistant/service.py` (observer :341-358)
- Test: `test_run_report.py`, `test_run_manager.py`, `test_transcript_store.py`, `test_assistant_service.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `StageState.cache_reported: bool = False`, `RunState.cache_reported: bool = False`, `TurnRecord.cache_reported: bool = False` (true once any call reported it); `LoopEvent.cache_reported: bool = False` on "iteration" events; `stage_section(..., cache_reported: bool)` and the turn section print ", N cached (P%)" after the prompt/completion figures only when `usage_known and cache_reported`, where `P = round(100 × cached ÷ prompt)` (no percent when `prompt == 0`).

- [ ] **Step 1: Write the failing tests**

```python
async def test_cached_tokens_reach_run_json_and_the_report(runs, store, project, fake_llm):
    fake_llm.script([tool("read_file", {"path": "..."}, prompt=1000, completion=10, cached=800),
                     tool("finish_stage", {...}, prompt=1200, completion=10, cached=1000)])
    state = await run_to_end(runs, project, "a")
    stage = state.stages[0]
    assert stage.usage.cached_tokens == 1800 and stage.attempt_usage.cached_tokens == 1800
    assert state.usage.cached_tokens == 1800 and stage.cache_reported and state.cache_reported
    assert "1800 cached (82%)" in report_text(store, project, state)


async def test_no_cache_field_shows_no_cached_figure(...):
    ...  # the same with cached=None → cache_reported False; the report has no "cached"


async def test_a_resumed_stage_does_not_count_cached_tokens_twice(...):
    ...  # extend the BUG-012 equality test: stage.usage == sum of attempts, cached included


async def test_an_assistant_turn_records_cached_tokens(...):
    ...  # TurnRecord.usage.cached_tokens and cache_reported; transcript.md line shows "N cached"
```

Write the three `...` tests in full, copying the set-up of their neighbours in the same files (the BUG-012 test in `test_run_manager.py`; the turn tests in `test_assistant_service.py`).

- [ ] **Step 2: Run to see them fail.**
- [ ] **Step 3: Implement.** The observer ORs `event.cache_reported` into `stage.cache_reported` and `state.cache_reported`; the Assistant's observer does the same for its turn, and the turn keeps the one-accumulator rule (`service.py:358` replaces the observer's sum with `outcome.usage`: keep ONE of the two sums — the observer's — and delete the replacement, or make `LoopOutcome` carry `cache_reported`; say which in the report). `_write_section` and the interrupted section pass `cache_reported`. `RunView` extends `RunState`, so the API carries the fields; regenerate `backend/openapi.json` (`python -m wocai.api.schema > backend/openapi.json`).
- [ ] **Step 4: Run the whole backend suite** → PASS.
- [ ] **Step 5: Commit** — "8D: cached tokens and cache_reported in run.json, the report and the transcript".

---

### Task 3: Stage context — fixed system message, volatile first user message (R1)

**Agent:** agent-runtime-specialist.

**Files:**
- Modify: `backend/wocai/runtime/context.py:63-209`
- Modify: the harnesses and tests that read the run folder or manifest from the system message: `tests/e2e_backend.py:54`, `tests/phase_harness.py:32`, `tests/test_phase2_integration.py:31`, `tests/test_run_manager.py:56, :276, :611, :790, :798, :810, :982, :998`, `tests/test_assistant_authoring_tools.py:40`, `tests/test_e2e_backend.py:25-32`, all of `tests/test_stage_context.py`
- Test: `tests/test_stage_context.py`

**Interfaces:**
- Produces: `build_stage_context(...)` returns `[system, user]` where `system` holds only fixed text and `user` starts with `Run stage {stage_folder}.` then `Your run folder for this run is {run_folder}`, the manifest, the deliverables, and the resume facts last. The phrase `Your run folder for this run is` is kept verbatim (harnesses find the folder by it).

- [ ] **Step 1: Write the failing tests** (`test_stage_context.py`):

```python
RUN_ID = re.compile(r"\d{8}-\d{6}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def test_the_system_message_is_the_same_for_two_runs_and_a_resume():
    first = context(run_folder="agents/a/runs/20260927-101500", previous=None)
    second = context(run_folder="agents/a/runs/20260927-111500", previous=None)
    resumed = context(run_folder="agents/a/runs/20260927-101500",
                      previous=PreviousAttempt(attempt=1, ended_by="budget", reason="x"))
    assert first[0].content == second[0].content == resumed[0].content
    assert not RUN_ID.search(first[0].content) and not DATE.search(first[0].content)


def test_the_first_user_message_holds_the_run_facts_in_order():
    msgs = context(run_folder="agents/a/runs/20260927-101500",
                   previous=PreviousAttempt(attempt=1, ended_by="budget", reason="x"))
    user = msgs[1].content
    assert user.startswith("Run stage 10-extract.")
    assert "Your run folder for this run is agents/a/runs/20260927-101500" in user
    for part in ("Inputs", "Deliverables"):      # the section titles context.py uses
        assert part in user
    assert user.rstrip().endswith(resume_text_tail)   # the resume facts are last
    assert "run folder is named in the first message" in msgs[0].content


def test_both_path_forms_are_still_taught_and_listed():
    ...  # the BUG-009 assertions of the old file, now on msgs[1] for the listing and msgs[0] for the teaching
```

Port every existing assertion of `test_stage_context.py` to the right message; do not delete a fact check.

- [ ] **Step 2: Run to see them fail.**
- [ ] **Step 3: Implement.** Split `build_stage_context`: `system` = identity line + soul + position + rules + `WORKING_AGREEMENT` (reworded: ":67 exactly as written above" → "exactly as written in the first message"; ":72 every path listed above" → "every path listed in the first message"; the example `'{run_folder}/data.csv'` → `'<your run folder>/data.csv'`; no `.format(run_folder=…)`). `user` = `Run stage {stage_folder}.` + blank line + the run folder line + the manifest sections + the deliverables + the resume facts. `_resume`'s "the run folder list above" stays true (the list is above it in the same message). Then update every harness and test listed in **Files** to read the run folder and manifest from `messages[1]` (the first user message).
- [ ] **Step 4: Run the whole backend suite and `cd frontend && npm run e2e`** → PASS.
- [ ] **Step 5: Commit** — "8D: the stage system message is fixed text; the run folder, manifest, deliverables and resume facts open the first user message".

---

### Task 4: Assistant prompt order, snapshot in the user message, batch window (R2)

**Agent:** agent-runtime-specialist.

**Files:**
- Modify: `backend/wocai/assistant/prompt.py:17-20, :201-242`
- Test: `tests/test_assistant_prompt.py`, `tests/test_phase3_integration.py`

**Interfaces:**
- Produces: `PRIOR_TURNS_MAX = 30`, `PRIOR_TURNS_KEEP = 20` (replacing `PRIOR_TURNS_CAP`); `build_turn_context(...)` returns `[system, *prior, user]` with `system` = IDENTITY, OBJECT_MODEL, HOUSE_STYLE, WORKING_AGREEMENT, the models list, the app memory, the project memory; `prior` = the window rule; `user` = the snapshot block first (`Canvas now:` + `json.dumps(snapshot, indent=1)`), then the user's text and attachments.
- Window rule, a pure function `kept_prior_turns(count: int) -> int` (how many of the newest earlier turns are kept): `count` when `count <= 30`, else `20 + (count - 20) % 10`. So the window grows from 20 to 29 and drops back to 20 every 10 turns; the kept turns change only at a drop. `build_turn_context` keeps the newest `kept_prior_turns(len(prior))` turns.

- [ ] **Step 1: Write the failing tests:**

```python
def test_the_system_message_has_no_snapshot_no_id_and_no_time():
    msgs = build(snapshot={"latest_run": {"run_id": "20260927-101500", "status": "finished"}})
    assert "20260927-101500" not in msgs[0].content and not DATE.search(msgs[0].content)
    assert msgs[-1].content.startswith("Canvas now:") and "20260927-101500" in msgs[-1].content


def test_two_turns_with_a_changed_canvas_share_every_message_but_the_last():
    a = build(snapshot={"nodes": 1}, prior=turns(12))
    b = build(snapshot={"nodes": 2}, prior=turns(12))
    assert [m.model_dump() for m in a[:-1]] == [m.model_dump() for m in b[:-1]]


@pytest.mark.parametrize("count, kept", [(0, 0), (20, 20), (30, 30), (31, 21), (39, 29), (40, 20), (41, 21)])
def test_the_window_slides_in_batches(count, kept):
    assert kept_prior_turns(count) == kept
    assert count_prior_turns_in(build(prior=turns(count))) == kept   # a helper that counts the turn messages


def test_memories_and_models_are_still_in_the_system_message(): ...
```

- [ ] **Step 2: Run to see them fail.** - [ ] **Step 3: Implement** (update the existing assertions in the two test files that look for the snapshot in the system message). - [ ] **Step 4: Whole backend suite** → PASS. - [ ] **Step 5: Commit** — "8D: the Assistant's system message is fixed; the snapshot opens the user message; earlier turns slide in batches".

---

### Task 5: Masking settings and `context_window` (R12)

**Agent:** backend-developer.

**Files:**
- Modify: `backend/wocai/store/config.py:53-122, :326-405`, `backend/wocai/api/config.py:18-112, :173-182`, `backend/openapi.json`
- Test: `tests/test_config_store.py`, `tests/test_config_api.py`, `tests/test_openapi_dump.py`

**Interfaces:**
- Produces:

```python
class Masking(BaseModel):
    enabled: bool = True
    trigger_ratio: float = Field(0.6, gt=0, le=0.95)
    keep_recent: int = Field(5, ge=1)
    min_clear_tokens: int = Field(20000, ge=0)

class Defaults(BaseModel):
    ...                       # the existing rails
    masking: Masking = Field(default_factory=Masking)

class ModelEntry(BaseModel):
    ...
    context_window: int | None = Field(None, ge=1024)
```

`ModelView.context_window`; `ModelRequest.context_window: int | None`; on PATCH, a field that is present with `null` clears it (use `model_fields_set`, the way the key field is handled at `api/config.py:105-110`).

- [ ] **Step 1: Tests:** each range edge (`trigger_ratio` 0 and 0.96 → 422 naming the field; 0.95 ok; `keep_recent` 0 → 422; `min_clear_tokens` −1 → 422, 0 ok; `context_window` 1023 → 422); an `app.json` without `masking` loads the defaults; PATCH `{"context_window": null}` clears it and PATCH without the field keeps it; the model view carries it.
- [ ] **Step 2: RED.** - [ ] **Step 3: Implement; regenerate `backend/openapi.json`.** - [ ] **Step 4: Whole suite** → PASS. - [ ] **Step 5: Commit** — "8D: masking settings under app defaults; context_window on a model entry".

---

### Task 6: The masking view — a pure module

**Agent:** agent-runtime-specialist.

**Files:**
- Create: `backend/wocai/runtime/masking.py`, `backend/tests/test_masking.py`

**Interfaces:**
- Consumes: `Message`, `ToolSpec` (models/types.py); `Masking` (Task 5) — converted to `MaskingSettings` by the callers.
- Produces:

```python
StubKind = Literal["refetch", "rerun_agent", "saved_output"]
FLAT_TRIGGER_TOKENS = 100_000

class MaskingSettings(BaseModel):
    enabled: bool
    trigger_ratio: float
    keep_recent: int
    min_clear_tokens: int

def trigger_tokens(settings: MaskingSettings, context_window: int | None) -> int
def estimate(view: list[Message], tools: list[ToolSpec], *, last_prompt_tokens: int, sent_upto: int) -> int
def stub(kind: StubKind, tool: str, length: int) -> str

class MaskState(BaseModel):
    cleared: dict[int, str] = Field(default_factory=dict)   # message index → stub text; only grows

class Clearing(BaseModel):
    count: int
    estimated_tokens: int      # the estimate of what was removed (chars ÷ 4 of the originals minus the stubs)

def build_request_view(
    messages: list[Message], state: MaskState, settings: MaskingSettings, *,
    head: int, tools: list[ToolSpec], last_prompt_tokens: int, sent_upto: int,
    trigger: int, clearable: Mapping[str, StubKind],
) -> tuple[list[Message], MaskState, Clearing | None]
```

Rules, each one a test:
1. `settings.enabled` false → `messages` unchanged (a copy), state unchanged, `None`.
2. The view is `messages` with every index in `state.cleared` replaced by a copy whose `content` is the stored stub. Same input → same output.
3. The estimate (R5): if `last_prompt_tokens > 0`: `last_prompt_tokens + chars(messages[sent_upto:]) // 4` over the current view; else `(chars(view) + len(json.dumps([t.model_dump() for t in tools]))) // 4`.
4. If `estimate ≤ trigger` → no new clearing.
5. Eligible = tool messages at index `≥ head`, not already cleared, whose call's tool name (found through `tool_call_id` in the preceding assistant message) is in `clearable`, and not among the last `keep_recent` **tool messages** of the list. A tool message whose call cannot be found is not eligible.
6. Saving = Σ `(len(content) - len(stub)) // 4` over eligible; if `saving < min_clear_tokens` → no clearing; else clear **every** eligible one in one step, add to `state.cleared`, return `Clearing(count, saving)`.
7. Never touched: messages before `head`; assistant messages; tool-call arguments; a pair is never separated (only the tool result's content changes; the message stays).

- [ ] **Step 1: Write `test_masking.py`** with at least these tests (write each in full):

```python
def test_disabled_sends_the_full_list(): ...
def test_same_input_same_bytes(): ...
def test_a_cleared_result_stays_cleared_with_the_same_text_on_every_later_call(): ...
def test_nothing_clears_below_the_trigger(): ...
def test_nothing_clears_below_the_batch_minimum_and_everything_eligible_clears_above_it(): ...
def test_the_last_keep_recent_results_are_never_cleared(): ...
def test_the_head_is_never_cleared(): ...
def test_a_tool_not_in_the_clearable_map_is_never_cleared(): ...   # Review Focus 5: add_node, write_file
def test_each_stub_kind_has_the_exact_text(): ...                  # the three texts of the Global Constraints
def test_pairs_are_never_separated_and_arguments_never_change(): ...
def test_the_trigger_uses_the_window_or_the_flat_100k(): ...        # trigger_tokens(settings, 50_000) == 30_000; (settings, None) == 100_000
def test_the_estimate_falls_back_to_chars_when_no_prompt_count(): ... # Review Focus 1
def test_the_estimate_uses_the_last_prompt_count_plus_the_new_messages(): ...
def test_the_stub_length_is_the_length_of_the_text_given(): ...     # R8: the redacted text
```

- [ ] **Step 2: RED.** - [ ] **Step 3: Implement `masking.py`** (pure; no I/O; no time; the helper `_call_name(messages, index) -> str | None` walks back to the assistant message that holds the `tool_call_id`). - [ ] **Step 4: `pytest tests/test_masking.py -q`** → PASS (3 runs). - [ ] **Step 5: Commit** — "8D: the masking view — a pure function over the unchanged message list".

---

### Task 7: The loop sends the view; records for agents and the Assistant

**Agent:** agent-runtime-specialist.

**Files:**
- Modify: `backend/wocai/runtime/loop.py` (signature, the call at :164, `LoopEvent.kind` + `"mask"`), `backend/wocai/runtime/runs.py` (`_drive` rails at :716-728, `_run_stage` :830-926, `_write_section` :1042-1063, the interrupted section :439-458), `backend/wocai/runtime/report.py`, `backend/wocai/store/runstate.py`, `backend/wocai/assistant/service.py` (`_drive` :319-366), `backend/wocai/runtime/tools.py` (`CLEARABLE`), `backend/wocai/assistant/tools.py` (`ASSISTANT_CLEARABLE`)
- Test: new `tests/test_masking_integration.py`; `test_agent_loop.py`, `test_run_manager.py`, `test_assistant_service.py`

**Interfaces:**
- Consumes: Tasks 1, 2, 5, 6.
- Produces:
  - `run_loop(..., masking: MaskingSettings | None = None, trigger_tokens: int = FLAT_TRIGGER_TOKENS, clearable: Mapping[str, StubKind] = {})` — `head = len(messages)` at start; each iteration builds the view with `build_request_view` and calls `adapter.complete(view, toolset.specs())`; a clearing emits `LoopEvent(kind="mask", detail="cleared N tool results, about T tokens", mask=Clearing)`; `messages` itself is never changed by masking.
  - `CLEARABLE = {"read_file": "refetch", "list_files": "refetch", "run_script": "rerun_agent"}` in `runtime/tools.py`; `ASSISTANT_CLEARABLE = {"get_canvas": "refetch", "read_file": "refetch", "list_files": "refetch", "get_run_status": "refetch", "wait_for_run": "refetch", "run_script": "saved_output", "sync_environment": "saved_output"}` in `assistant/tools.py`.
  - `StageState.masking: list[MaskRecord]` where `MaskRecord(attempt: int, iteration: int, count: int, estimated_tokens: int)`; `RunState.masking_settings: MaskingSettings | None` (what the latest stage ran under, like `budget`).
  - `stage_section(..., clearings: Sequence[MaskRecord])` adds one line per clearing: `Context masking: cleared N tool results, about T tokens (iteration I).`
  - The caller computes `trigger_tokens(settings, entry.context_window)` from the model entry (agents: the stage's model; the Assistant: the Assistant model).

- [ ] **Step 1: Write the failing tests** (`test_masking_integration.py`, fake LLM; write each in full):

```python
async def test_a_50_iteration_stage_keeps_the_message_wise_prefix_between_clearings(...):
    # 50 iterations of read_file / run_script with ~6,000-char results; settings trigger low
    # (context_window small, min_clear_tokens small) so two clearings happen.
    # For each consecutive pair of requests (fake_llm.calls): if no clearing between them,
    # every earlier message's canonical JSON is equal; at a clearing, the first changed index >= head.
    # The tools list bytes are equal on every call.

async def test_the_messages_list_in_memory_is_unchanged_after_the_loop(...): ...
async def test_disabled_masking_sends_the_full_list(...): ...
async def test_a_cleared_result_that_held_a_key_never_reaches_the_adapter(...):    # Review Focus 3
async def test_each_clearing_is_in_run_json_and_in_the_stage_section(...): ...
async def test_a_stop_and_resume_puts_the_clearings_in_the_interrupted_section(...): # Review Focus 2
async def test_masking_state_starts_empty_on_a_resume(...): ...
async def test_an_assistant_turn_masks_inside_the_turn_and_logs_the_line(...): ...
async def test_a_provider_with_no_usage_still_masks(...): ...                       # Review Focus 1
```

Plus `test_agent_loop.py`: the serialized `tools` are byte-identical on every call (R3); the assistant message's tool-call arguments are sent back as the raw string the model gave (after redaction), not re-serialized (G2) — both with the mock server's `raw_bodies`.

- [ ] **Step 2: RED.**
- [ ] **Step 3: Implement.** In `_drive`, read `defaults.masking` per stage (with the other rails) and keep it in `state.masking_settings`; in `_run_stage` pass `masking`, `trigger_tokens`, `CLEARABLE`; the observer appends a `MaskRecord` on a `mask` event (attempt = `stage.attempts`) and persists; `_write_section` and the interrupted section pass the records of that attempt. In the Assistant `_drive`, read `defaults.masking` per turn, pass `ASSISTANT_CLEARABLE` and the Assistant model's trigger; `_log` already writes every event to `assistant.log`; `_step_for` ignores `mask`.
- [ ] **Step 4: Whole backend suite, `pytest tests/test_masking_integration.py -q` 3 times** → PASS.
- [ ] **Step 5: Commit** — "8D: the loop sends the masking view; clearings recorded in run.json, the report and assistant.log".

---

### Task 8: Frontend — hit rate, Masking settings, context window

**Agent:** frontend-developer.

**Files:**
- Regenerate: `frontend/src/api/generated.ts` (`npm run gen:api`); aliases in `frontend/src/api/runTypes.ts`
- Modify: `frontend/src/store/runStore.ts` (`hitRateLabel` beside `spendLabel`), `runs/StageTimelineView.tsx:31-33`, `runs/RunMonitor.tsx:89`, `assistant/format.ts:19-27`, `settings/Settings.tsx:21-41, :308-329`, `settings/modelForm.ts`, `settings/ModelForm.tsx`
- Test: vitest files beside each

**Interfaces:**
- Produces: `hitRateLabel(usage, usageKnown, cacheReported): string | null` → `"82% cached"` (rounded) when `usageKnown && cacheReported && usage.prompt_tokens > 0`, else `null` (nothing shown; never "0%" for an unknown). A **Masking** block in Settings: an on/off switch, "Clear when the context is this full" (number, step 0.05, 0.05–0.95), "Keep the last N results" (≥ 1), "Clear only when at least this many tokens can go" (≥ 0, a hint about the cache cost). A **Context window (tokens)** field in the model form: blank means none (sends `null` on edit to clear), minimum 1024, hint: "Set this for a model with a small window, or masking starts too late."

- [ ] **Step 1: Tests:** `hitRateLabel` cases (known+reported, unknown, not reported, prompt 0); the timeline, monitor and turn footer show it only then; the Settings masking draft round-trips and refuses out-of-range values; `modelForm` sends `context_window: null` when cleared on edit and omits it on create when blank.
- [ ] **Step 2: RED.** - [ ] **Step 3: Implement.** - [ ] **Step 4:** `npm test`, `npm run lint`, `npm run build`, `npm run e2e` → PASS. - [ ] **Step 5: Commit** — "8D: cache hit rate, Masking settings and the model's context window in the UI".

---

### Task 9: SPEC D1–D21, docs, exit check

**Agent:** the controller, with the backend-developer for the docs.

**Files:** `Wocai/SPEC.md` (§5, §6, §8, §11, §16), `.docs/architecture.md`, `.claude/CLAUDE.md`, `.docs/todo.md`, `.docs/todo_done.md`, `Wocai/USER-GUIDE.md` (the Masking settings and the context window), create `.docs/plans/phase-8d-exit-test.md`.

- [ ] **Step 1: SPEC.** Apply D1–D5 as the design lists them, changed by R1–R16 where they differ, and D6–D21 (one per ruling). D2 says the list is kept in memory for one attempt, not on disk, and that tool-call arguments (for example `write_file`'s `text`) are never cleared — a known limit for compaction. D5 says the budget stays `prompt + completion`, cached included (R11). §16: the compaction bullet (R15). Close CR-009 when D is applied (all of A, B, C, D are then applied).
- [ ] **Step 2: Docs.** architecture.md (the context order, `masking.py`, the records); CLAUDE.md (status, stack line); the user guide.
- [ ] **Step 3: Automated suites** (backend, npm test, lint, build, e2e, both compose `config -q`), counts recorded.
- [ ] **Step 4: Production upgrade (the user runs `docker compose up -d --build`) and manual live checks** (with the user's approval for the token spend):
  1. A long agent stage against z.ai: the stage timeline shows a hit rate; `run.json` has `cached_tokens` and `cache_reported: true`.
  2. With `masking.trigger_ratio` and the model's `context_window` set low for the check, one clearing appears in the report and `run.json`, and the stage still finishes.
  3. A BUG-033-style resume repeat: a stage that fails, then resumes; the resumed attempt reads its run folder and resume facts from the first message; compare iterations with `phase-7-exit-test.md`.
  4. Two Assistant turns with a canvas change between them: the second turn's `cached_tokens` is high (the system message and earlier turns are cached).
- [ ] **Step 5: Exit record and housekeeping.** `phase-8d-exit-test.md`; TASK-068 to `todo_done.md`; CR-009 closed; tallies; CLAUDE.md status.
- [ ] **Step 6: Commit** — "8D: SPEC deltas D1–D21, docs, exit record".
