"""Context compaction in a stage run (Pass 7, Task 7) and in an Assistant
turn (Task 8), under the fake LLM and the mock OpenAI-compatible server. No
test here spends a token.

The run manager reads the compaction settings at each stage start, records
them and the trigger in run.json, and records each compaction three times:
a `StageCompaction` in run.json (numbers and codes only), one line in the
attempt's section of run-report.md, and a `[compact]` line in run.log with
the summary text under it as `    summary | ` continuation lines.

The world: a 4,096-token context window, so the compaction trigger is
round(0.8 × 4096) = 3,277 tokens; masking off; `keep_recent` 1; three
workspace parts of about 6,000 characters. Each read is one step of about
1,500 tokens. The replies are metered (each reports chars ÷ 4 of the request
it got), so at iteration 3 the estimate is the head, two steps and more:
above the trigger. The span is the first step (2 messages); the second step
stays.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from tests.env_helpers import ready_env, run_manager, run_managers
from tests.fake_llm import (
    ScriptedModel,
    boom,
    cut,
    finish,
    reasoned,
    say,
    stopped,
    summary,
    tool,
)
from tests.mock_openai import MockOpenAI, ok_text, ok_tool_call, stopped_reply, with_reasoning
from tests.user_helpers import set_assistant_model
from tests.worker_harness import worker_client
from wocai.assistant.service import AssistantService
from wocai.models.manager import ModelManager
from wocai.models.types import ChatResponse, Message, Usage
from wocai.runtime.compaction import SUMMARY_FRAME, SUMMARY_PROMPT
from wocai.runtime.masking import message_chars
from wocai.runtime.report import compaction_report_line
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    UpdateAgentSettings,
    WriteFile,
)
from wocai.store.config import AppSettings, Compaction, ConfigStore, Defaults, Masking, ModelEntry
from wocai.store.runstate import RunState
from wocai.store.store import ProjectStore
from wocai.store.transcript import TurnView
from wocai.store.user_config import UserConfigStore

USER = Author()
KEY = "fake-api-key-1234567890"
TEXT = "## Task state\nTwo parts were read.\n## Open steps\nFinish the stage."
MARK = "REASONING-MARK-c0mp"
COMPACTION = Compaction(enabled=True, trigger_ratio=0.8, keep_recent=1, max_per_attempt=3)
NO_MASKING = Masking(enabled=False, trigger_ratio=0.6, keep_recent=5, min_clear_tokens=0)


async def make_world(tmp_path: Path, **entry_fields):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    fields = dict(
        label="fake", base_url="http://mock", model="fake-1", api_key=KEY, context_window=4_096
    )
    fields.update(entry_fields)
    config.save_model(ModelEntry(**fields))
    config.save_app_settings(
        AppSettings(defaults=Defaults(masking=NO_MASKING, compaction=COMPACTION))
    )
    set_assistant_model(config, "fake")
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(
        CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER
    )
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake", budgets={}), USER
    )
    for n in range(3):
        await store.apply(
            WriteFile(
                project="demo",
                path=f"agents/extractor/workspace/part{n}.txt",
                text=f"part {n}\n" + ("y" * 99 + "\n") * 60,
            ),
            USER,
        )
    await ready_env(store, "demo")
    return store, config


@pytest.fixture
async def world(tmp_path: Path):
    return await make_world(tmp_path)


class OneModel:
    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


def runner(store, config, model):
    return run_manager(store=store, config=config, models=OneModel(model), executor=worker_client())


async def settle(run) -> None:
    await asyncio.gather(*list(run._tasks.values()), return_exceptions=True)


class Meter:
    """Metered replies that also keep each usage they report, so a test can
    sum every scripted usage."""

    def __init__(self) -> None:
        self.usages: list[Usage] = []

    def __call__(self, make: ChatResponse):
        def reply(messages: list[Message]) -> ChatResponse:
            usage = Usage(prompt_tokens=message_chars(messages, False) // 4, completion_tokens=5)
            self.usages.append(usage)
            return make.model_copy(update={"usage": usage})

        return reply


def reads(meter, count: int = 2) -> list:
    return [
        meter(tool("read_file", path=f"agents/extractor/workspace/part{n}.txt"))
        for n in range(count)
    ]


def section_lines(report: str, marker: str, prefix: str) -> list[str]:
    """The lines that start with `prefix` in the one stage section whose
    heading holds `marker`."""
    sections = report.split("\n## ")
    found = [s for s in sections if s.startswith("Stage") and marker in s.split("\n", 1)[0]]
    assert len(found) == 1, (marker, report)
    return [line for line in found[0].splitlines() if line.startswith(prefix)]


def files_of(store, run_id: str) -> tuple[str, str, str]:
    folder = f"agents/extractor/runs/{run_id}"
    return tuple(  # type: ignore[return-value]
        store.read_file("demo", f"{folder}/{name}").text
        for name in ("run.json", "run-report.md", "run.log")
    )


def files_holding(root: Path, needle: str) -> list[str]:
    return [
        str(path.relative_to(root))
        for path in root.rglob("*")
        if path.is_file() and needle.encode() in path.read_bytes()
    ]


async def one_compaction(world, *, summaries=None):
    store, config = world
    meter = Meter()
    model = ScriptedModel(
        [*reads(meter), meter(finish([], "Read two parts."))],
        summaries=summaries if summaries is not None else [summary(TEXT, prompt=700, completion=40)],
    )
    run = runner(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    return final, model, meter, state.run_id


# -- one compaction in a stage ----------------------------------------


async def test_a_compaction_is_in_run_json_the_report_and_run_log_with_its_summary_lines(world):
    store, _ = world
    final, model, _, run_id = await one_compaction(world)

    assert final.status == "finished", final.reason
    (record,) = final.stages[0].compactions
    assert (record.attempt, record.trigger, record.outcome) == (1, "estimate", "done")
    assert (record.iteration, record.messages) == (3, 2)
    assert record.usage == Usage(prompt_tokens=700, completion_tokens=40)
    assert record.summary_tokens == len(TEXT) // 4
    # The request of iteration 3 is the head, the summary message, the tail.
    assert model.calls[2][2].content == f"{SUMMARY_FRAME}\n\n{TEXT}"

    run_json, report, log = files_of(store, run_id)
    assert section_lines(report, "Stage 10", "Context compaction") == [
        compaction_report_line(record)
    ]
    assert compaction_report_line(record) == (
        f"Context compaction: 2 messages replaced by a summary of about {len(TEXT) // 4} tokens "
        "(iteration 3; the summary call: 700 prompt / 40 completion tokens)."
    )
    lines = log.splitlines()
    (at,) = [i for i, line in enumerate(lines) if "[compact]" in line]
    assert lines[at].endswith(
        f"[compact] 10-extract #3 2 messages → summary of about {len(TEXT) // 4} tokens [700p/40c]"
    )
    assert lines[at + 1 : at + 5] == [f"    summary | {line}" for line in TEXT.splitlines()]
    assert "    summary | ## Task state" in log
    # The summary text is in run.log only.
    assert "Two parts were read." not in run_json and "Two parts were read." not in report


async def test_the_stage_spend_includes_the_summary_call_and_iterations_do_not(world):
    final, model, meter, _ = await one_compaction(world)

    assert final.status == "finished", final.reason
    every = Usage(prompt_tokens=700, completion_tokens=40)
    for usage in meter.usages:
        every = every + usage
    stage = final.stages[0]
    assert stage.usage == every and stage.attempt_usage == every
    assert final.usage == stage.usage
    assert stage.iterations == len(model.calls) == 3
    assert stage.attempt_iterations == 3
    assert stage.usage_known and final.usage_known


async def test_run_json_records_the_compaction_settings_and_trigger(world):
    final, _, _, _ = await one_compaction(world)

    assert final.compaction_settings == COMPACTION
    assert final.compaction_trigger_tokens == 3_277  # round(0.8 × 4096)


async def test_a_model_with_no_context_window_records_no_trigger(tmp_path: Path):
    world = await make_world(tmp_path, context_window=None)
    store, config = world
    meter = Meter()
    model = ScriptedModel([*reads(meter), meter(finish([], "Read two parts."))])
    run = runner(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished", final.reason
    assert final.compaction_settings == COMPACTION
    assert final.compaction_trigger_tokens is None
    assert final.stages[0].compactions == [] and model.summary_calls == []


async def test_a_failed_summary_call_with_no_spend_keeps_the_spend_known(world):
    """Ruling R6: a ModelError of the summary call reports no spend. The
    stage goes on, and its spend stays known."""
    store, _ = world
    final, _, meter, run_id = await one_compaction(world, summaries=[boom("rate_limited")])

    assert final.status == "finished", final.reason
    (record,) = final.stages[0].compactions
    assert (record.outcome, record.failure, record.usage_reported) == (
        "failed", "model_error:rate_limited", False,
    )
    stage = final.stages[0]
    assert stage.usage_known and final.usage_known
    every = Usage()
    for usage in meter.usages:
        every = every + usage
    assert stage.usage == every
    _, report, log = files_of(store, run_id)
    assert section_lines(report, "Stage 10", "Context compaction") == [
        "Context compaction failed at iteration 3: the summary call failed (rate_limited). "
        "The stage continued without it."
    ]
    (line,) = [l for l in log.splitlines() if "[compact]" in l]
    assert line.endswith(
        "[compact] 10-extract #3 2 messages → compaction failed: the summary call failed "
        "(rate_limited)"
    )
    assert "    summary | " not in log


# -- the reactive path ------------------------------------------------


async def test_a_failed_forced_compaction_report_line_says_the_stage_ended(world):
    """Review Focus 3: on the reactive path a failed summary ends the stage,
    so the report line must not say that the stage continued."""
    store, config = world
    model = ScriptedModel(
        [
            tool("read_file", path="agents/extractor/workspace/part0.txt"),
            tool("read_file", path="agents/extractor/workspace/part1.txt"),
            stopped("model_context_window_exceeded", prompt=4_000),
        ],
        summaries=[cut(summary(TEXT))],
    )
    run = runner(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    stage = final.stages[0]
    assert (final.status, stage.ended_by) == ("failed", "model_error")
    (record,) = stage.compactions
    assert (record.trigger, record.outcome, record.failure, record.iteration) == (
        "provider", "failed", "cut", 3,
    )
    _, report, log = files_of(store, state.run_id)
    assert section_lines(report, "(FAILED)", "Context compaction") == [
        "Context compaction failed at iteration 3: the summary was cut at the output limit. "
        "The stage ended."
    ]
    assert "continued" not in report
    assert "Compaction could not help: the summary was cut at the output limit." in stage.reason


# -- a backend stop, a resume and a cancel ----------------------------


def is_summary(messages: list[Message], tools) -> bool:
    return bool(messages) and messages[0].content == SUMMARY_PROMPT and not tools


class ThenHang:
    """Plays `script` and `summaries`; the main call after the script hangs,
    so a backend stop lands during it."""

    label = "fake"
    max_tokens = None
    send_reasoning = False

    def __init__(self, script: list, summaries: list) -> None:
        self.inner = ScriptedModel(script, summaries=summaries)
        self.hanging = asyncio.Event()

    @property
    def calls(self):
        return self.inner.calls

    async def complete(self, messages, tools):
        if is_summary(messages, tools) or self.inner._script:
            return await self.inner.complete(messages, tools)
        self.hanging.set()
        await asyncio.sleep(3600)


async def test_a_stop_and_resume_lists_the_compactions_in_the_interrupted_section_and_the_state_starts_empty(world):
    store, config = world
    meter = Meter()
    first = ThenHang(reads(meter), [summary(TEXT)])
    run = runner(store, config, first)
    state = await run.start("demo", "extractor", USER)
    await asyncio.wait_for(first.hanging.wait(), timeout=10)
    await run.stop(timeout_s=5)

    folder = f"agents/extractor/runs/{state.run_id}"
    on_disk = RunState.model_validate_json(store.read_file("demo", f"{folder}/run.json").text)
    # The compaction came before the hanging main call of iteration 3.
    assert [(r.attempt, r.iteration) for r in on_disk.stages[0].compactions] == [(1, 3)]

    second = ScriptedModel(
        [*reads(meter), meter(finish([], "Read two parts again."))],
        summaries=[summary(TEXT)],
    )
    again = runner(store, config, second)
    await again.resume("demo", "extractor", state.run_id, USER)
    await settle(again)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished", final.reason
    records = final.stages[0].compactions
    assert [(r.attempt, r.iteration) for r in records] == [(1, 3), (2, 3)]
    report = store.read_file("demo", f"{folder}/run-report.md").text
    assert section_lines(report, "(INTERRUPTED)", "Context compaction") == [
        compaction_report_line(records[0])
    ]
    assert section_lines(report, "attempt 2", "Context compaction") == [
        compaction_report_line(records[1])
    ]
    # The state starts empty (C16): the resumed attempt's first requests
    # have no summary message, and its summary request has no earlier one.
    assert not any(SUMMARY_FRAME in (m.content or "") for m in second.calls[0])
    assert not any(SUMMARY_FRAME in (m.content or "") for m in second.calls[1])
    (request,) = second.summary_calls
    assert "Earlier summary:" not in (request[1].content or "")


class HangOnSecondSummary:
    """Plays `script` and the first summary; the second summary call never
    returns, so a cancel lands during it."""

    label = "fake"
    max_tokens = None
    send_reasoning = False

    def __init__(self, script: list) -> None:
        self.inner = ScriptedModel(script, summaries=[summary(TEXT, prompt=700, completion=40)])
        self.hanging = asyncio.Event()

    async def complete(self, messages, tools):
        if is_summary(messages, tools) and self.inner.summary_calls:
            self.hanging.set()
            await asyncio.sleep(3600)
        return await self.inner.complete(messages, tools)


async def test_a_cancel_during_the_summary_call_cancels_the_stage_and_keeps_the_earlier_records(world):
    """Review Focus 4: a cancel during a summary call is a cancel. The
    compaction recorded before it stays in run.json and in the section, and
    its spend stays counted."""
    store, config = world
    meter = Meter()
    model = HangOnSecondSummary([*reads(meter, 3), meter(finish([], "Read three parts."))])
    run = runner(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await asyncio.wait_for(model.hanging.wait(), timeout=10)
    cancelled = await run.cancel("demo", "extractor", state.run_id)

    assert cancelled.status == "cancelled"
    stage = cancelled.stages[0]
    assert (stage.status, stage.ended_by) == ("cancelled", "cancelled")
    (record,) = stage.compactions
    assert (record.iteration, record.outcome) == (3, "done")
    every = Usage(prompt_tokens=700, completion_tokens=40)
    for usage in meter.usages:
        every = every + usage
    assert stage.usage == every and cancelled.usage == every
    assert stage.iterations == 3

    _, report, log = files_of(store, state.run_id)
    assert section_lines(report, "(CANCELLED)", "Context compaction") == [
        compaction_report_line(record)
    ]
    assert len([l for l in log.splitlines() if "[compact]" in l]) == 1


# -- keys and reasoning -----------------------------------------------


async def test_a_key_in_the_summary_is_redacted_in_run_log_and_never_in_run_json_or_the_report(world):
    store, _ = world
    leaked = f"## Task state\nThe key is {KEY} in part0.\n## Open steps\nFinish."
    final, _, _, run_id = await one_compaction(world, summaries=[summary(leaked)])

    assert final.status == "finished", final.reason
    assert final.stages[0].compactions[0].outcome == "done"
    run_json, report, log = files_of(store, run_id)
    assert "    summary | The key is [redacted] in part0." in log
    for text in (run_json, report, log):
        assert KEY not in text
    assert "The key is" not in run_json and "The key is" not in report
    assert files_holding(store.project_root("demo"), KEY) == []


async def test_the_summary_reasoning_reaches_no_file(world):
    store, _ = world
    final, _, _, _ = await one_compaction(world, summaries=[reasoned(summary(TEXT), MARK)])

    assert final.status == "finished", final.reason
    assert final.stages[0].compactions[0].outcome == "done"
    assert files_holding(store.project_root("demo"), MARK) == []


# -- the wire ---------------------------------------------------------


def summary_body(requests: list[dict]) -> dict:
    (body,) = [
        r["body"] for r in requests if r["body"]["messages"][0].get("content") == SUMMARY_PROMPT
    ]
    return body


async def test_the_summary_request_on_the_wire_has_no_tools_field_and_no_reasoning_content(
    tmp_path: Path,
):
    """A real adapter against the mock server, with `send_reasoning` on: the
    main requests send the reasoning back; the summary request has no
    assistant message, so it has none, and it offers no tool."""
    world = await make_world(tmp_path, send_reasoning=True, reasoning_effort="high")
    store, config = world
    mock = MockOpenAI()
    mock.push(
        with_reasoning(
            ok_tool_call(
                "read_file", '{"path": "agents/extractor/workspace/part0.txt"}', call_id="c1"
            ),
            f"{MARK} one",
        ),
        with_reasoning(
            ok_tool_call(
                "read_file", '{"path": "agents/extractor/workspace/part1.txt"}', call_id="c2"
            ),
            f"{MARK} two",
        ),
        # The provider refuses the third request: one forced compaction.
        stopped_reply("model_context_window_exceeded"),
        with_reasoning(ok_text(TEXT), f"{MARK} summary"),
        ok_tool_call(
            "finish_stage", json.dumps({"outputs": [], "report": "Done."}), call_id="c3"
        ),
    )
    adapter = ModelManager(config=config, client=mock.client()).adapter_for("fake")
    run = runner(store, config, adapter)
    state = await run.start("demo", "extractor", USER)
    await settle(run)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished", final.reason
    (record,) = final.stages[0].compactions
    assert (record.trigger, record.outcome) == ("provider", "done")
    assert len(mock.requests) == 5

    body = summary_body(mock.requests)
    assert "tools" not in body and body["reasoning_effort"] == "high"
    assert all("reasoning_content" not in m for m in body["messages"])
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    # The main request after it does send the tail's reasoning back.
    after = mock.requests[4]["body"]
    assert [m.get("reasoning_content") for m in after["messages"] if m["role"] == "assistant"] == [
        f"{MARK} two"
    ]
    assert files_holding(store.project_root("demo"), MARK) == []


# -- the Assistant (Task 8) -------------------------------------------
#
# The same world. A turn reads part0 ten times: each read is one step of
# about 1,500 tokens. The first nine calls report a prompt of 10 tokens and
# the tenth reports 3,500, so the estimate goes above the 3,277-token
# trigger only at call 11. The span is then the first nine steps (18
# messages); the tenth stays (keep_recent 1). The summary is 38 characters:
# about 9 tokens.

SHORT = "## Task state\nPart 0 was read 9 times."
PART0 = "agents/extractor/workspace/part0.txt"


def turn_script(*, last_prompt: int = 1_234) -> list[ChatResponse]:
    return [
        *[tool("read_file", path=PART0, prompt=10) for _ in range(9)],
        tool("read_file", path=PART0, prompt=3_500),
        say("I read part 0 ten times.", prompt=last_prompt),
    ]


class Turns:
    """An Assistant service on the world. It keeps each view that it sent,
    so a test can read the live steps of a turn."""

    def __init__(self, world, model) -> None:
        store, config = world
        self.store = store
        self.views: list[TurnView] = []
        runs, environments = run_managers(
            store=store, config=config, models=OneModel(model), executor=worker_client()
        )

        async def emit(project: str, view: TurnView) -> None:
            self.views.append(view)

        self.service = AssistantService(
            store=store, config=config, user_config=UserConfigStore(config), runs=runs,
            environments=environments, models=OneModel(model), emit=emit,
        )

    async def turn(self, text: str = "read part 0 ten times"):
        started = await self.service.start("demo", text, USER)
        await asyncio.gather(*list(self.service._tasks.values()), return_exceptions=True)
        (turn,) = [t for t in self.service.list_turns("demo") if t.turn_id == started.turn_id]
        return turn

    def live_steps(self):
        return self.views[-1].steps

    def assistant_file(self, name: str) -> str:
        return (self.store.project_root("demo") / "assistant" / name).read_text(encoding="utf-8")


async def test_an_assistant_turn_compacts_and_shows_a_compact_step(world):
    model = ScriptedModel(turn_script(), summaries=[summary(SHORT, prompt=700, completion=40)])
    turns = Turns(world, model)
    turn = await turns.turn()

    assert turn.status == "finished", turn.reason
    assert len(SHORT) // 4 == 9
    live_steps = turns.live_steps()
    assert [s.text for s in live_steps if s.kind == "compact"] == [
        "Context compacted: 18 messages → summary of about 9 tokens"
    ]
    (step,) = [s for s in live_steps if s.kind == "compact"]
    assert (step.iteration, step.is_error, step.tool) == (11, False, None)

    assistant_log = turns.assistant_file("assistant.log")
    assert "[compact]" in assistant_log and "    summary | " in assistant_log
    lines = assistant_log.splitlines()
    (at,) = [i for i, line in enumerate(lines) if "[compact]" in line]
    assert lines[at].endswith("[compact] #11 18 messages → summary of about 9 tokens [700p/40c]")
    assert lines[at + 1 : at + 3] == [f"    summary | {line}" for line in SHORT.splitlines()]

    (record,) = turn.compactions
    assert "attempt" not in record.model_dump()
    assert (record.iteration, record.trigger, record.outcome) == (11, "estimate", "done")
    assert (record.messages, record.summary_tokens) == (18, 9)
    assert record.usage == Usage(prompt_tokens=700, completion_tokens=40)
    # The request of call 11 is the head, the summary message and the tail.
    head = len(model.calls[0])
    assert model.calls[10][head].content == f"{SUMMARY_FRAME}\n\n{SHORT}"
    assert len(model.calls[10]) == head + 1 + 2
    # The summary text is in assistant.log only. The transcript gives the
    # compaction as numbers.
    for name in ("transcript.jsonl", "transcript.md"):
        assert "Part 0 was read 9 times." not in turns.assistant_file(name), name
    assert "Context compacted: 1 time (18 messages)." in turns.assistant_file("transcript.md")
    assert all("Part 0 was read" not in s.text for s in live_steps)


async def test_a_key_in_a_turn_summary_is_redacted_in_assistant_log_and_never_in_the_transcript(world):
    leaked = f"## Task state\nThe key is {KEY} in part0."
    model = ScriptedModel(turn_script(), summaries=[summary(leaked)])
    turns = Turns(world, model)
    turn = await turns.turn()

    assert turn.status == "finished", turn.reason
    assert turn.compactions[0].outcome == "done"
    assistant_log = turns.assistant_file("assistant.log")
    assert "    summary | The key is [redacted] in part0." in assistant_log
    assert KEY not in assistant_log
    for name in ("transcript.jsonl", "transcript.md"):
        assert KEY not in turns.assistant_file(name), name
    (step,) = [s for s in turns.live_steps() if s.kind == "compact"]
    assert KEY not in step.text
    assert files_holding(turns.store.project_root("demo"), KEY) == []


async def test_the_summary_call_never_sets_the_context_meter(world):
    model = ScriptedModel(
        turn_script(last_prompt=1_234), summaries=[summary(SHORT, prompt=99_999, completion=40)]
    )
    turn = await Turns(world, model).turn()

    assert turn.status == "finished", turn.reason
    assert turn.compactions[0].outcome == "done"
    model_last_main_prompt = 1_234
    assert turn.context_tokens != 99_999 and turn.context_tokens == model_last_main_prompt


async def test_the_turn_usage_includes_the_summary_call(world):
    script = turn_script()
    replies = [summary(SHORT, prompt=700, completion=40)]
    every = Usage()
    for reply in [*script, *replies]:
        every = every + reply.usage
    model = ScriptedModel(script, summaries=replies)
    turn = await Turns(world, model).turn()

    assert turn.status == "finished", turn.reason
    assert turn.usage == every and turn.usage_known
    # A summary call is not an iteration.
    assert turn.iterations == len(model.calls) == 11


async def test_the_earlier_turns_stay_in_the_head_of_every_request(world):
    model = ScriptedModel(
        [say("Hello, I am ready.", prompt=10), *turn_script()],
        summaries=[summary(SHORT, prompt=700, completion=40)],
    )
    turns = Turns(world, model)
    first = await turns.turn("hello there")
    assert first.status == "finished" and first.compactions == []
    second = await turns.turn()
    assert second.status == "finished", second.reason
    assert len(second.compactions) == 1

    calls = model.calls[1:]
    head = len(calls[0])
    # The earlier turn is in the head of turn 2.
    assert any("Hello, I am ready." in (m.content or "") for m in calls[0])
    assert any("hello there" in (m.content or "") for m in calls[0])
    for request in calls:
        assert request[:head] == calls[0]
    # The compaction changes the request first at index `head`.
    assert calls[-1][head].content == f"{SUMMARY_FRAME}\n\n{SHORT}"
    # The span is after the head: the earlier turn is not summarized.
    (request,) = model.summary_calls
    rendered = request[1].content or ""
    assert "Hello, I am ready." not in rendered and "hello there" not in rendered


async def test_a_failed_compaction_step_names_the_failure_and_is_an_error(world):
    model = ScriptedModel(turn_script(), summaries=[cut(summary(SHORT))])
    turns = Turns(world, model)
    turn = await turns.turn()

    # A failed summary on the proactive path does not end the turn.
    assert turn.status == "finished", turn.reason
    (step,) = [s for s in turns.live_steps() if s.kind == "compact"]
    assert step.text == "Context compaction failed: the summary was cut at the output limit"
    assert step.is_error is True
    (record,) = turn.compactions
    assert (record.outcome, record.failure) == ("failed", "cut")
    assert not any(SUMMARY_FRAME in (m.content or "") for m in model.calls[-1])

    assistant_log = turns.assistant_file("assistant.log")
    (line,) = [l for l in assistant_log.splitlines() if "[compact]" in l]
    assert line.endswith(
        "[compact] #11 18 messages → compaction failed: the summary was cut at the output limit "
        "[10p/5c]"
    )
    assert "    summary | " not in assistant_log
    assert (
        "Context compaction failed 1 time: the summary was cut at the output limit."
        in turns.assistant_file("transcript.md")
    )


async def test_a_failed_summary_call_with_no_spend_keeps_the_turn_spend_known(world):
    """Ruling R6, for a turn: a ModelError of the summary call adds no spend
    and keeps the spend known."""
    script = turn_script()
    every = Usage()
    for reply in script:
        every = every + reply.usage
    model = ScriptedModel(script, summaries=[boom("rate_limited")])
    turns = Turns(world, model)
    turn = await turns.turn()

    assert turn.status == "finished", turn.reason
    assert turn.usage == every and turn.usage_known
    (step,) = [s for s in turns.live_steps() if s.kind == "compact"]
    assert (step.text, step.is_error) == (
        "Context compaction failed: the summary call failed (rate_limited)", True,
    )
