"""The model's reasoning in the tool loop, and the provider's other stop
reasons (SPEC §5, §8; TASK-082, CR-014).

Two kinds of test, both without a token spent. The adapter and the wire are
tested against the mock OpenAI-compatible server (the raw request bytes are
what is asserted). The loop, the run manager and the Assistant are tested
with the fake LLM.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from tests.env_helpers import ready_env, run_managers
from tests.fake_llm import ScriptedModel, cut, finish, reasoned, say, stopped, tool
from tests.mock_openai import (
    MockOpenAI,
    ok_text,
    ok_tool_call,
    stopped_reply,
    with_reasoning,
)
from tests.user_helpers import set_assistant_model
from tests.worker_harness import worker_client
from wocai.assistant.service import AssistantService
from wocai.models.manager import ModelManager
from wocai.models.openai_compat import OpenAICompatAdapter
from wocai.models.types import ChatResponse, Message, ModelError, ToolCall, ToolSpec, Usage
from wocai.runtime.loop import Budget, LoopEvent, run_loop
from wocai.runtime.masking import MaskingSettings, estimate
from wocai.runtime.tools import CLEARABLE, ToolResult
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateStage, UpdateAgentSettings
from wocai.store.config import AppSettings, Compaction, ConfigStore, Defaults, ModelEntry
from wocai.store.store import ProjectStore

USER = Author()
KEY = "fake-api-key-1234567890"
MARK = "REASONING-MARK-7731"  # text that must never reach a log, a report or a record

SENSITIVE = "The provider stopped the model's reply because of its content rules (model 'fake')."
TOO_LARGE_SET = (
    "The request is larger than the context of model 'fake' (context_window 64000). "
    "Lower the Masking trigger in Settings, or check the model's context_window."
)
TOO_LARGE_UNSET = (
    "The request is larger than the context of model 'fake' (no context_window is set). "
    "Lower the Masking trigger in Settings, or set the model's context_window."
)
ALONE = (
    "The start of the stage and its last step are too large alone: shorten `soul.md` or "
    "the rules, or make the step smaller."
)
TOO_LARGE_NOTHING_SET = (
    "The request is larger than the context of model 'fake' (context_window 64000). "
    f"Compaction could not help: there is no earlier step to summarize. {ALONE}"
)
TOO_LARGE_NOTHING_UNSET = (
    "The request is larger than the context of model 'fake' (no context_window is set). "
    f"Compaction could not help: there is no earlier step to summarize. {ALONE}"
)
ALONE_TURN = (
    "The start of the turn and its last step are too large alone: shorten the memory files "
    "or your message, or ask for a smaller step."
)
TOO_LARGE_NOTHING_TURN_SET = (
    "The request is larger than the context of model 'fake' (context_window 64000). "
    f"Compaction could not help: there is no earlier step to summarize. {ALONE_TURN}"
)
TOO_LARGE_NOTHING_TURN_UNSET = (
    "The request is larger than the context of model 'fake' (no context_window is set). "
    f"Compaction could not help: there is no earlier step to summarize. {ALONE_TURN}"
)
TOO_LARGE_OFF_SET = (
    "The request is larger than the context of model 'fake' (context_window 64000). "
    "Lower the Masking trigger in Settings, or check the model's context_window, "
    "or turn on Compaction in Settings."
)
TOO_LARGE_OFF_UNSET = (
    "The request is larger than the context of model 'fake' (no context_window is set). "
    "Lower the Masking trigger in Settings, or set the model's context_window, "
    "or turn on Compaction in Settings."
)

TOOLS = [
    ToolSpec(name="read_file", description="Read a file", parameters={"type": "object"}),
]
ASK = [Message(role="user", content="go")]


# -- the adapter against the mock server --------------------------------------


def adapter(mock: MockOpenAI, **overrides) -> OpenAICompatAdapter:
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    fields = dict(
        label="fake", base_url="http://mock", model="glm-test", api_key=KEY,
        temperature=0.2, max_tokens=256, client=mock.client(), sleep=sleep,
    )
    fields.update(overrides)
    made = OpenAICompatAdapter(**fields)
    made.slept = slept  # type: ignore[attr-defined]
    return made


async def test_the_parser_keeps_reasoning_content():
    mock = MockOpenAI()
    mock.push(with_reasoning(ok_text("hello"), "first I think"))
    response = await adapter(mock).complete(ASK, TOOLS)
    assert response.message.content == "hello"
    assert response.message.reasoning == "first I think"


async def test_a_reply_with_no_reasoning_field_has_none():
    mock = MockOpenAI()
    mock.push(ok_text("hello"))
    assert (await adapter(mock).complete(ASK, TOOLS)).message.reasoning is None


async def test_a_reasoning_field_that_is_not_a_string_is_none():
    mock = MockOpenAI()
    mock.push(with_reasoning(ok_text("hello"), ["a", "list"]))  # type: ignore[arg-type]
    assert (await adapter(mock).complete(ASK, TOOLS)).message.reasoning is None


async def test_a_tool_call_reply_keeps_its_reasoning():
    mock = MockOpenAI()
    mock.push(with_reasoning(ok_tool_call("read_file", "{}"), "I need the file"))
    response = await adapter(mock).complete(ASK, TOOLS)
    assert response.message.reasoning == "I need the file"
    assert response.message.tool_calls[0].name == "read_file"


async def test_reasoning_alone_is_still_a_bad_response():
    """Reasoning is not an answer: no words and no tool call is refused."""
    mock = MockOpenAI()
    mock.push(with_reasoning(stopped_reply("stop"), "thinking, thinking"))
    with pytest.raises(ModelError) as exc:
        await adapter(mock).complete(ASK, TOOLS)
    assert exc.value.kind == "bad_response"


@pytest.mark.parametrize("reason", ["length", "sensitive", "model_context_window_exceeded"])
async def test_a_reply_ended_for_a_named_cause_may_be_empty(reason):
    mock = MockOpenAI()
    mock.push(with_reasoning(stopped_reply(reason), "thinking"))
    response = await adapter(mock).complete(ASK, TOOLS)
    assert response.finish_reason == reason
    assert response.message.content is None and response.message.reasoning == "thinking"


def conversation() -> list[Message]:
    return [
        Message(role="system", content="system"),
        Message(role="user", content="go"),
        Message(
            role="assistant",
            reasoning="reasoning one",
            tool_calls=[ToolCall(id="c1", name="read_file", arguments="{}")],
        ),
        Message(role="tool", tool_call_id="c1", content="result"),
        Message(role="assistant", content="between", reasoning="reasoning two"),
        Message(role="assistant", content="no reasoning here"),
        Message(role="user", content="more"),
    ]


async def test_reasoning_is_never_sent_when_the_entry_does_not_say_so():
    mock = MockOpenAI()
    mock.push(ok_text("ok"))
    await adapter(mock).complete(conversation(), TOOLS)
    assert b"reasoning_content" not in mock.raw_bodies[0]


async def test_reasoning_is_sent_on_assistant_messages_when_the_entry_says_so():
    mock = MockOpenAI()
    mock.push(ok_text("ok"))
    await adapter(mock, send_reasoning=True).complete(conversation(), TOOLS)
    sent = mock.requests[0]["body"]["messages"]
    # A message whose reasoning is None has no key at all, not a null.
    assert [m["reasoning_content"] if "reasoning_content" in m else "-" for m in sent] == [
        "-", "-", "reasoning one", "-", "reasoning two", "-", "-",
    ]
    assert {m["role"] for m in sent if "reasoning_content" in m} == {"assistant"}


async def test_every_earlier_reply_is_sent_back_unchanged_and_in_order_through_the_loop():
    """The loop and the real adapter together: each request carries the
    reasoning of every reply before it, exactly as the model gave it."""
    mock = MockOpenAI()
    thoughts = ["First thought\nwith a newline.", "  second, with spaces  ", "Third: \"quoted\" é"]
    mock.push(
        with_reasoning(ok_tool_call("read_file", "{}", call_id="c1"), thoughts[0]),
        with_reasoning(ok_tool_call("read_file", "{}", call_id="c2"), thoughts[1]),
        with_reasoning(ok_tool_call("finish_stage", "{}", call_id="c3"), thoughts[2]),
    )
    outcome = await run_loop(
        adapter=adapter(mock, send_reasoning=True),
        messages=[Message(role="system", content="s"), Message(role="user", content="go")],
        toolset=PlainToolset(),
        redact=lambda text: text,
        budget=Budget(max_iterations=None, stage_token_budget=None),
    )
    assert outcome.status == "finished"
    assert len(mock.requests) == 3
    for index, request in enumerate(mock.requests):
        sent = [
            m["reasoning_content"]
            for m in request["body"]["messages"]
            if m["role"] == "assistant"
        ]
        assert sent == thoughts[:index]


async def test_reasoning_is_sent_only_when_asked_through_the_loop():
    mock = MockOpenAI()
    mock.push(
        with_reasoning(ok_tool_call("read_file", "{}", call_id="c1"), "private thought"),
        with_reasoning(ok_tool_call("finish_stage", "{}", call_id="c2"), "another"),
    )
    await run_loop(
        adapter=adapter(mock),
        messages=[Message(role="user", content="go")],
        toolset=PlainToolset(),
        redact=lambda text: text,
        budget=Budget(max_iterations=None, stage_token_budget=None),
    )
    assert all(b"reasoning_content" not in body for body in mock.raw_bodies)


async def test_a_key_in_the_reasoning_is_redacted_in_the_request():
    mock = MockOpenAI()
    mock.push(
        with_reasoning(ok_tool_call("read_file", "{}", call_id="c1"), f"the key is {KEY} ok"),
        ok_tool_call("finish_stage", "{}", call_id="c2"),
    )
    await run_loop(
        adapter=adapter(mock, send_reasoning=True),
        messages=[Message(role="user", content="go")],
        toolset=PlainToolset(),
        redact=lambda text: text.replace(KEY, "[redacted]"),
        budget=Budget(max_iterations=None, stage_token_budget=None),
    )
    second = mock.raw_bodies[1].decode()
    # The key reaches the wire in the Authorization header only, never in a body.
    assert KEY not in second
    assert mock.requests[1]["body"]["messages"][1]["reasoning_content"] == "the key is [redacted] ok"


async def test_reasoning_effort_is_sent_only_when_set():
    mock = MockOpenAI()
    mock.push(ok_text("a"), ok_text("b"))
    await adapter(mock).complete(ASK, TOOLS)
    await adapter(mock, reasoning_effort="high").complete(ASK, TOOLS)
    assert "reasoning_effort" not in mock.requests[0]["body"]
    assert mock.requests[1]["body"]["reasoning_effort"] == "high"


async def test_a_network_error_is_asked_again_and_a_later_good_reply_goes_on():
    mock = MockOpenAI()
    mock.push(stopped_reply("network_error"), stopped_reply("network_error"), ok_text("back"))
    made = adapter(mock)
    response = await made.complete(ASK, TOOLS)
    assert response.message.content == "back"
    assert len(mock.requests) == 3
    assert made.slept == [0.5, 1.0]


async def test_a_network_error_that_never_clears_is_a_server_error_after_the_attempts():
    mock = MockOpenAI()
    mock.push(*[stopped_reply("network_error")] * 4)
    made = adapter(mock)
    with pytest.raises(ModelError) as exc:
        await made.complete(ASK, TOOLS)
    assert exc.value.kind == "server" and exc.value.attempts == 4
    assert "network error" in exc.value.message and "gave up after 4 attempts" in exc.value.message
    assert len(mock.requests) == 4


async def test_test_connection_works_with_a_reasoning_reply(tmp_path: Path):
    config = ConfigStore(config_root=tmp_path)
    config.save_model(
        ModelEntry(
            label="glm", base_url="http://mock", model="glm-test", api_key=KEY,
            send_reasoning=True, reasoning_effort="low",
        )
    )
    mock = MockOpenAI()
    mock.push(with_reasoning(ok_text("ok"), "The user wants one word."))
    result = await ModelManager(config=config, client=mock.client()).test_connection("glm")
    assert result.ok is True and result.sample == "ok"
    assert mock.requests[0]["body"]["reasoning_effort"] == "low"


async def test_the_manager_hands_the_entry_flags_to_the_adapter(tmp_path: Path):
    config = ConfigStore(config_root=tmp_path)
    config.save_model(
        ModelEntry(
            label="glm", base_url="http://mock", model="glm-test", api_key=KEY,
            send_reasoning=True, reasoning_effort="max",
        )
    )
    mock = MockOpenAI()
    mock.push(ok_text("ok"))
    manager = ModelManager(config=config, client=mock.client())
    await manager.adapter_for("glm").complete(conversation(), TOOLS)
    body = mock.requests[0]["body"]
    assert body["reasoning_effort"] == "max"
    assert body["messages"][2]["reasoning_content"] == "reasoning one"


# -- the masking estimate -----------------------------------------------------


def test_the_estimate_counts_reasoning_only_when_it_is_sent():
    messages = [
        Message(role="user", content="x" * 400),
        Message(role="assistant", content="y" * 400, reasoning="r" * 4000),
    ]
    off = estimate(messages, [], last_prompt_tokens=0, sent_upto=0, send_reasoning=False)
    on = estimate(messages, [], last_prompt_tokens=0, sent_upto=0, send_reasoning=True)
    assert on - off == 1000
    # With a reported count, the messages added since the last call are counted.
    added_off = estimate(messages, [], last_prompt_tokens=500, sent_upto=1, send_reasoning=False)
    added_on = estimate(messages, [], last_prompt_tokens=500, sent_upto=1, send_reasoning=True)
    assert (added_off, added_on) == (600, 1600)


class PlainToolset:
    def specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(name=name, description=name, parameters={"type": "object"})
            for name in ("read_file", "finish_stage")
        ]

    async def dispatch(self, call: ToolCall) -> ToolResult:
        if call.name == "finish_stage":
            return ToolResult(content="Stage finished.", terminal="finish", report="Done.")
        return ToolResult(content="x" * 6000)


async def masked_run(*, send_reasoning: bool):
    """Ten tool replies, each with 20,000 characters of reasoning (about 5,000
    tokens), no usage block: the estimate is the whole view. Without the
    reasoning the view stays below the trigger."""
    replies = [
        reasoned(tool("read_file", path=f"f{n}.txt"), "t" * 20_000).model_copy(
            update={"usage": Usage(), "usage_reported": False}
        )
        for n in range(10)
    ]
    replies.append(finish([], "Done.").model_copy(update={"usage": Usage(), "usage_reported": False}))
    model = ScriptedModel(replies, send_reasoning=send_reasoning)
    events: list[LoopEvent] = []

    async def observe(event: LoopEvent) -> None:
        events.append(event)

    messages = [Message(role="system", content="s"), Message(role="user", content="go")]
    await run_loop(
        adapter=model,
        messages=messages,
        toolset=PlainToolset(),
        redact=lambda text: text,
        budget=Budget(max_iterations=None, stage_token_budget=None),
        observer=observe,
        masking=MaskingSettings(
            enabled=True, trigger_ratio=0.5, keep_recent=1, min_clear_tokens=1000
        ),
        trigger_tokens=30_000,
        clearable=CLEARABLE,
    )
    return model, events, messages


async def test_masking_triggers_on_the_reasoning_the_request_carries():
    _, events, _ = await masked_run(send_reasoning=True)
    assert any(event.kind == "mask" for event in events)


async def test_masking_ignores_reasoning_that_the_request_does_not_carry():
    _, events, _ = await masked_run(send_reasoning=False)
    assert not any(event.kind == "mask" for event in events)


async def test_masking_never_clears_or_edits_a_replys_reasoning():
    model, events, messages = await masked_run(send_reasoning=True)
    assert any(event.kind == "mask" for event in events)
    for request in model.calls:
        for message in request:
            if message.role == "assistant":
                assert message.reasoning == "t" * 20_000
    assert [m.reasoning for m in messages if m.role == "assistant"] == ["t" * 20_000] * 10 + [None]


# -- a stage and a turn under the fake LLM ------------------------------------


class OneModel:
    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


@pytest.fixture
async def world(tmp_path: Path):
    return await make_world(tmp_path)


async def make_world(tmp_path: Path, **entry_fields):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(
            label="fake", base_url="http://mock", model="fake-1", api_key=KEY, **entry_fields
        )
    )
    user_config = set_assistant_model(config, "fake")
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake", budgets={}), USER
    )
    await ready_env(store, "demo")
    return store, config, user_config


async def run_stage(world, model):
    store, config, _ = world
    runner, _ = run_managers(
        store=store, config=config, models=OneModel(model), executor=worker_client()
    )
    state = await runner.start("demo", "extractor", USER)
    await asyncio.gather(*list(runner._tasks.values()), return_exceptions=True)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    root = store.project_root("demo") / "agents" / "extractor" / "runs" / state.run_id
    return final, root


def assistant_service(world, model) -> AssistantService:
    store, config, user_config = world
    models = OneModel(model)
    runs, environments = run_managers(
        store=store, config=config, models=models, executor=worker_client()
    )
    return AssistantService(
        store=store, config=config, user_config=user_config, runs=runs,
        environments=environments, models=models, emit=None,
    )


async def run_turn(world, model):
    service = assistant_service(world, model)
    await service.start("demo", "do the work", USER)
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)
    return service.list_turns("demo")[0]


def files_holding(root: Path, needle: str) -> list[str]:
    """Every file under `root` whose bytes hold `needle`."""
    return [
        str(path.relative_to(root))
        for path in root.rglob("*")
        if path.is_file() and needle.encode() in path.read_bytes()
    ]


async def test_reasoning_stays_in_the_conversation_and_is_redacted(world):
    model = ScriptedModel(
        [
            reasoned(tool("list_files", path="."), f"{MARK} the key is {KEY}"),
            reasoned(finish([], "Done."), f"{MARK} second"),
        ]
    )
    final, root = await run_stage(world, model)
    assert final.stages[0].ended_by == "finish_stage"

    kept = [m for m in model.calls[1] if m.role == "assistant"]
    assert [m.reasoning for m in kept] == [f"{MARK} the key is [redacted]"]

    project = world[0].project_root("demo")
    assert files_holding(project, MARK) == [], "the reasoning reached a file"
    assert files_holding(project, KEY) == []
    for name in ("run.log", "run-report.md", "run.json"):
        assert (root / name).is_file(), name


async def test_a_key_in_the_reasoning_is_redacted_in_the_request_of_a_real_adapter(tmp_path: Path):
    world = await make_world(tmp_path, send_reasoning=True, reasoning_effort="high")
    mock = MockOpenAI()
    mock.push(
        with_reasoning(ok_tool_call("list_files", '{"path": "."}'), f"{MARK} key {KEY} end"),
        ok_tool_call("finish_stage", json.dumps({"outputs": [], "report": "Done."}), call_id="c2"),
    )
    made = ModelManager(config=world[1], client=mock.client()).adapter_for("fake")
    final, _ = await run_stage(world, made)
    assert final.stages[0].ended_by == "finish_stage"

    assert len(mock.raw_bodies) == 2
    assert KEY not in mock.raw_bodies[1].decode()
    sent = mock.requests[1]["body"]
    assert sent["reasoning_effort"] == "high"
    assert [m["reasoning_content"] for m in sent["messages"] if m["role"] == "assistant"] == [
        f"{MARK} key [redacted] end"
    ]
    assert files_holding(world[0].project_root("demo"), MARK) == []


async def test_a_network_error_in_a_stage_is_retried_and_the_stage_goes_on(tmp_path: Path):
    world = await make_world(tmp_path)
    mock = MockOpenAI()
    mock.push(
        stopped_reply("network_error"),
        ok_tool_call("finish_stage", json.dumps({"outputs": [], "report": "Done."})),
    )

    async def no_sleep(seconds: float) -> None:
        return None

    made = adapter(mock, sleep=no_sleep)
    final, _ = await run_stage(world, made)
    assert final.status == "finished" and final.stages[0].ended_by == "finish_stage"
    assert len(mock.requests) == 2


async def test_a_sensitive_reply_fails_the_stage_at_once(world):
    reason = SENSITIVE
    model = ScriptedModel([stopped("sensitive", prompt=100, completion=40)])
    final, root = await run_stage(world, model)

    stage = final.stages[0]
    assert final.status == "failed"
    assert (stage.status, stage.ended_by, stage.reason) == ("failed", "model_error", reason)
    assert len(model.calls) == 1
    assert stage.usage == Usage(prompt_tokens=100, completion_tokens=40) and stage.iterations == 1
    assert reason in (root / "run.log").read_text(encoding="utf-8")
    assert reason in (root / "run-report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("compaction_on", [True, False])
@pytest.mark.parametrize("entry", [{"context_window": 64_000}, {}])
async def test_a_request_larger_than_the_context_fails_the_stage_and_names_the_window(
    tmp_path: Path, entry, compaction_on
):
    """Compaction is on by default (Pass 7). The first request has no
    earlier step, so a refusal of it is the `nothing` reason; with
    compaction off, the reason also advises to turn it on."""
    world = await make_world(tmp_path, **entry)
    if not compaction_on:
        off = Defaults(compaction=Compaction(enabled=False))
        world[1].save_app_settings(AppSettings(defaults=off))
    model = ScriptedModel([stopped("model_context_window_exceeded", prompt=900, completion=0)])
    final, root = await run_stage(world, model)

    stage = final.stages[0]
    if compaction_on:
        reason = TOO_LARGE_NOTHING_SET if entry else TOO_LARGE_NOTHING_UNSET
    else:
        reason = TOO_LARGE_OFF_SET if entry else TOO_LARGE_OFF_UNSET
    assert stage.compactions == [] and model.summary_calls == []
    assert final.status == "failed"
    assert (stage.ended_by, stage.reason) == ("model_error", reason)
    assert stage.usage.prompt_tokens == 900
    assert reason in (root / "run.log").read_text(encoding="utf-8")


async def test_a_stage_can_be_resumed_after_a_sensitive_reply(world):
    first = ScriptedModel([stopped("sensitive")])
    store, config, _ = world
    runner, _ = run_managers(
        store=store, config=config, models=OneModel(first), executor=worker_client()
    )
    state = await runner.start("demo", "extractor", USER)
    await asyncio.gather(*list(runner._tasks.values()), return_exceptions=True)

    second = ScriptedModel([finish([], "Worked this time.")])
    runner._models = OneModel(second)
    await runner.resume("demo", "extractor", state.run_id, USER)
    await asyncio.gather(*list(runner._tasks.values()), return_exceptions=True)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished"
    assert SENSITIVE in "\n".join(m.content or "" for m in second.calls[0])


async def test_an_assistant_turn_keeps_reasoning_out_of_every_record(world):
    model = ScriptedModel(
        [
            reasoned(tool("get_canvas"), f"{MARK} look at the canvas, key {KEY}"),
            reasoned(say("All done."), f"{MARK} wrap up"),
        ]
    )
    turn = await run_turn(world, model)
    assert turn.status == "finished" and turn.reply_text == "All done."
    assert turn.messages == ["All done."]

    kept = [m.reasoning for m in model.calls[1] if m.role == "assistant"]
    assert kept == [f"{MARK} look at the canvas, key [redacted]"]
    project = world[0].project_root("demo")
    assert files_holding(project, MARK) == []
    assert files_holding(project, KEY) == []
    folder = project / "assistant"
    for name in ("transcript.jsonl", "transcript.md", "assistant.log"):
        assert (folder / name).is_file(), name


async def test_a_sensitive_reply_fails_an_assistant_turn(world):
    model = ScriptedModel([stopped("sensitive", prompt=100, completion=40)])
    turn = await run_turn(world, model)
    assert turn.status == "failed" and turn.reason == SENSITIVE
    assert turn.messages == [] and turn.reply_text is None
    assert turn.usage == Usage(prompt_tokens=100, completion_tokens=40)
    assert len(model.calls) == 1
    log = (world[0].project_root("demo") / "assistant" / "assistant.log").read_text(encoding="utf-8")
    assert SENSITIVE in log


@pytest.mark.parametrize("compaction_on", [True, False])
@pytest.mark.parametrize("entry", [{"context_window": 64_000}, {}])
async def test_a_request_larger_than_the_context_fails_an_assistant_turn(
    tmp_path: Path, entry, compaction_on
):
    """Compaction is on by default for a turn too (Pass 7). The first
    request has no earlier step, so a refusal of it is the `nothing` reason,
    in the turn words; with compaction off, the reason also advises to turn
    it on."""
    world = await make_world(tmp_path, **entry)
    if not compaction_on:
        off = Defaults(compaction=Compaction(enabled=False))
        world[1].save_app_settings(AppSettings(defaults=off))
    model = ScriptedModel([stopped("model_context_window_exceeded")])
    turn = await run_turn(world, model)
    if compaction_on:
        reason = TOO_LARGE_NOTHING_TURN_SET if entry else TOO_LARGE_NOTHING_TURN_UNSET
    else:
        reason = TOO_LARGE_OFF_SET if entry else TOO_LARGE_OFF_UNSET
    assert turn.compactions == [] and model.summary_calls == []
    assert turn.status == "failed"
    assert turn.reason == reason


# -- Test connection names every empty stop reason ------------------------------


@pytest.mark.parametrize(
    ("finish_reason", "context_window", "message"),
    [
        ("sensitive", None, SENSITIVE.replace("'fake'", "'glm'")),
        (
            "model_context_window_exceeded",
            None,
            TOO_LARGE_UNSET.replace("'fake'", "'glm'"),
        ),
        (
            "model_context_window_exceeded",
            64_000,
            TOO_LARGE_SET.replace("'fake'", "'glm'"),
        ),
    ],
)
async def test_test_connection_names_an_empty_stop_reason(
    tmp_path: Path, finish_reason, context_window, message
):
    config = ConfigStore(config_root=tmp_path)
    config.save_model(
        ModelEntry(
            label="glm", base_url="http://mock", model="glm-test", api_key=KEY,
            context_window=context_window,
        )
    )
    mock = MockOpenAI()
    mock.push(stopped_reply(finish_reason))
    result = await ModelManager(config=config, client=mock.client()).test_connection("glm")
    assert result.ok is False and result.sample == ""
    assert result.message == message


# -- the loop, closer ---------------------------------------------------------


class RecordingToolset(PlainToolset):
    def __init__(self) -> None:
        self.dispatched: list[str] = []

    async def dispatch(self, call: ToolCall) -> ToolResult:
        self.dispatched.append(call.name)
        return await super().dispatch(call)


def seeded() -> list[Message]:
    return [Message(role="system", content="s"), Message(role="user", content="go")]


NO_LIMITS = Budget(max_iterations=None, stage_token_budget=None)


async def test_a_key_cut_at_the_end_of_the_reasoning_is_redacted_by_the_real_redactor(tmp_path: Path):
    """The prefix rule: the start of a key at the very end of a text is
    replaced too. The reasoning goes through the same redactor as the words."""
    config = ConfigStore(config_root=tmp_path)
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="m", api_key=KEY))
    model = ScriptedModel(
        [
            reasoned(tool("read_file", path="a.txt"), f"thinking, then the key {KEY[:12]}"),
            finish([], "Done."),
        ]
    )
    await run_loop(
        adapter=model, messages=seeded(), toolset=PlainToolset(),
        redact=config.redactor(), budget=NO_LIMITS,
    )
    kept = [m.reasoning for m in model.calls[1] if m.role == "assistant"]
    assert kept == ["thinking, then the key [redacted]"]


async def test_a_cut_reply_with_words_keeps_its_reasoning_and_sends_it_back():
    mock = MockOpenAI()
    cut_reply = with_reasoning(
        (200, {
            "choices": [{"message": {"role": "assistant", "content": "part one"}, "finish_reason": "length"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 256},
        }),
        "thoughts of the cut reply",
    )
    mock.push(cut_reply, ok_tool_call("finish_stage", "{}"))
    messages = seeded()
    outcome = await run_loop(
        adapter=adapter(mock, send_reasoning=True), messages=messages,
        toolset=PlainToolset(), redact=lambda text: text, budget=NO_LIMITS,
    )
    assert outcome.status == "finished"
    kept = [m for m in messages if m.role == "assistant" and m.content == "part one"]
    assert [m.reasoning for m in kept] == ["thoughts of the cut reply"]
    sent = [m for m in mock.requests[1]["body"]["messages"] if m["role"] == "assistant"]
    assert sent == [
        {"role": "assistant", "content": "part one", "reasoning_content": "thoughts of the cut reply"}
    ]


async def test_a_cut_reply_with_only_reasoning_keeps_nothing():
    only_reasoning = ChatResponse(
        message=Message(role="assistant", reasoning="all of the budget went on thinking"),
        finish_reason="length",
    )
    model = ScriptedModel([only_reasoning, finish([], "Done.")], send_reasoning=True)
    messages = seeded()
    await run_loop(
        adapter=model, messages=messages, toolset=PlainToolset(),
        redact=lambda text: text, budget=NO_LIMITS,
    )
    assert [m.role for m in model.calls[1] if m.role == "assistant"] == []
    assert not any(m.reasoning for m in model.calls[1])


async def test_a_sensitive_reply_with_tool_calls_runs_none_and_keeps_nothing():
    reply = reasoned(tool("read_file", path="a.txt"), "private").model_copy(
        update={"finish_reason": "sensitive"}
    )
    model = ScriptedModel([reply])
    toolset = RecordingToolset()
    messages = seeded()
    outcome = await run_loop(
        adapter=model, messages=messages, toolset=toolset,
        redact=lambda text: text, budget=NO_LIMITS,
    )
    assert outcome.status == "model_error" and outcome.reason == SENSITIVE
    assert toolset.dispatched == []
    assert [m.role for m in messages] == ["system", "user"]


async def test_the_shared_messages_of_each_request_are_byte_identical_with_masking_on():
    """With reasoning sent and masking active, a clearing changes old tool
    results only: every reply's reasoning, and every message outside a
    clearing step, is byte-identical from one request to the next."""
    model, events, _ = await masked_run(send_reasoning=True)
    cleared_at = {event.iteration for event in events if event.kind == "mask"}
    assert cleared_at, "the run must clear at least once"

    def dump(message: Message) -> str:
        return json.dumps(message.model_dump(), sort_keys=True)

    for index in range(1, len(model.calls)):
        before, after = model.calls[index - 1], model.calls[index]
        assert len(after) > len(before)
        for position, old in enumerate(before):
            if index + 1 in cleared_at and old.role == "tool":
                continue
            assert dump(after[position]) == dump(old), (index + 1, position)
