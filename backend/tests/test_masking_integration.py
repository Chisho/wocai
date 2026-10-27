"""The masking view in the loop (Phase 8D, Task 7), under the fake LLM.

The loop sends the view `build_request_view` returns; the message list it
keeps is not changed. A clearing is a `mask` event: the Assistant writes it
to assistant.log. Agent stages run through Copilot now and have no masking
(copilot-local Task 5). No test here spends a token.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from tests.local_runs import run_manager
from tests.fake_llm import ScriptedModel, finish, say, tool
from tests.loop_helpers import CLEARABLE, RESULT_CHARS, SizedToolset, canonical, metered, seeded
from tests.user_helpers import set_assistant_model
from wocai.assistant.service import AssistantService
from wocai.models.types import Message, Usage
from wocai.runtime.loop import Budget, LoopEvent, run_loop
from wocai.runtime.masking import MaskingSettings
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    WriteFile,
)
from wocai.store.config import AppSettings, ConfigStore, Defaults, Masking, ModelEntry
from wocai.store.store import ProjectStore
from wocai.store.user_config import UserConfigStore
from wocai.tooltypes import ToolCall

USER = Author()
STUB_OPENING = "[Old tool result cleared:"
KEY = "sk-masking-leak-0123456789"


# -- the loop alone ---------------------------------------------------


def settings(**overrides) -> MaskingSettings:
    values = {"enabled": True, "trigger_ratio": 0.5, "keep_recent": 1, "min_clear_tokens": 1_000}
    values.update(overrides)
    return MaskingSettings(**values)


async def _run(model, *, messages=None, masking=None, trigger=30_000, toolset=None, redact=None):
    events: list[LoopEvent] = []

    async def observe(event: LoopEvent) -> None:
        events.append(event)

    messages = messages if messages is not None else seeded()
    outcome = await run_loop(
        adapter=model,
        messages=messages,
        toolset=toolset or SizedToolset(),
        redact=redact or (lambda text: text),
        budget=Budget(max_iterations=None, stage_token_budget=None),
        observer=observe,
        masking=masking,
        trigger_tokens=trigger,
        clearable=CLEARABLE,
    )
    return outcome, events, messages


def fifty_tool_calls() -> list:
    """50 tool iterations, read_file and run_script in turn, then finish."""
    replies = []
    for n in range(50):
        if n % 2 == 0:
            replies.append(metered(tool("read_file", path=f"notes/f{n:02d}.txt")))
        else:
            replies.append(metered(tool("run_script", path=f"s{n:02d}.py")))
    replies.append(metered(finish([], "Done.")))
    return replies


async def test_a_50_iteration_stage_keeps_the_message_wise_prefix_between_clearings():
    """Each iteration adds about 1,508 tokens (a 6,000-char result and its
    call). With a 30,000-token trigger and keep_recent 1, the view passes
    the trigger with 20 full results: the call of iteration 21 clears the 19
    oldest. Then 19 stubs and a growing tail of full results: the call of
    iteration 40 clears the next 19. Iteration 51 (finish) is far from a
    third one."""
    model = ScriptedModel(fifty_tool_calls())
    outcome, events, messages = await _run(model, masking=settings())

    assert outcome.status == "finished" and outcome.iterations == 51
    clearings = [e for e in events if e.kind == "mask"]
    assert [(e.iteration, e.mask.count) for e in clearings] == [(21, 19), (40, 19)]
    for event in clearings:
        assert event.detail == (
            f"cleared {event.mask.count} tool results, about {event.mask.estimated_tokens} tokens"
        )
    cleared_at = {e.iteration for e in clearings}

    head = 2
    for index in range(1, len(model.calls)):
        before, after = model.calls[index - 1], model.calls[index]
        assert len(after) > len(before)
        changed = [
            j for j in range(len(before)) if canonical(before[j]) != canonical(after[j])
        ]
        # model.calls[index] is the request of iteration index + 1.
        if index + 1 in cleared_at:
            assert changed and min(changed) >= head
            assert all(STUB_OPENING in (after[j].content or "") for j in changed)
            # Only newly cleared results change: a stored stub never does.
            assert all(STUB_OPENING not in (before[j].content or "") for j in changed)
        else:
            assert changed == [], f"the prefix changed between iterations {index} and {index + 1}"

    tools = [json.dumps([t.model_dump() for t in offered]) for offered in model.tools_offered]
    assert len(set(tools)) == 1


async def test_the_messages_list_in_memory_is_unchanged_after_the_loop():
    model = ScriptedModel(fifty_tool_calls())
    outcome, events, messages = await _run(model, masking=settings())

    assert any(e.kind == "mask" for e in events)
    assert not any(STUB_OPENING in (m.content or "") for m in messages)
    *results, finished = [m for m in messages if m.role == "tool"]
    assert len(results) == 50 and all(len(m.content) == RESULT_CHARS for m in results)
    assert finished.content == "Stage finished."
    # The last request was a view with stubs; the list itself holds every
    # original, and the last request is a prefix of it message by message.
    last = model.calls[-1]
    assert any(STUB_OPENING in (m.content or "") for m in last)
    assert [m.role for m in last] == [m.role for m in messages[: len(last)]]


async def test_disabled_masking_sends_the_full_list():
    model = ScriptedModel(fifty_tool_calls())
    outcome, events, messages = await _run(model, masking=settings(enabled=False))

    assert outcome.status == "finished"
    assert not any(e.kind == "mask" for e in events)
    for request in model.calls:
        assert not any(STUB_OPENING in (m.content or "") for m in request)
        assert [canonical(m) for m in request] == [canonical(m) for m in messages[: len(request)]]


async def test_no_masking_settings_send_the_full_list():
    """The default of `run_loop`: no settings, no masking."""
    model = ScriptedModel(fifty_tool_calls())
    outcome, events, _ = await _run(model, masking=None)

    assert outcome.status == "finished"
    assert not any(e.kind == "mask" for e in events)
    assert not any(STUB_OPENING in (m.content or "") for r in model.calls for m in r)


async def test_a_cleared_result_that_held_a_key_never_reaches_the_adapter():
    """Review Focus 3. The loop redacts a result before it is stored; the
    stub is made from the stored text, so it gives the redacted length and
    never the key."""
    redacted = "[redacted]"
    model = ScriptedModel(fifty_tool_calls())
    outcome, events, messages = await _run(
        model,
        masking=settings(),
        toolset=SizedToolset(filler=KEY + " "),
        redact=lambda text: text.replace(KEY, redacted),
        trigger=10_000,
    )

    assert any(e.kind == "mask" for e in events)
    for request in model.calls:
        for message in request:
            assert KEY not in (message.content or "")
    assert all(KEY not in e.detail for e in events)
    stored = next(m for m in messages if m.role == "tool")
    stubbed = model.calls[-1][3]  # the first result, cleared by the last request
    assert STUB_OPENING in stubbed.content
    assert f"{len(stored.content)} chars" in stubbed.content


async def test_a_provider_with_no_usage_still_masks():
    """Review Focus 1. No usage block: the estimate is chars ÷ 4 of the
    whole view and of the tool specs, and the clearing still happens."""
    replies = []
    for n in range(30):
        replies.append(
            tool("read_file", path=f"f{n}.txt").model_copy(
                update={"usage": Usage(), "usage_reported": False}
            )
        )
    replies.append(finish([], "Done.").model_copy(update={"usage": Usage(), "usage_reported": False}))
    model = ScriptedModel(replies)
    outcome, events, _ = await _run(model, masking=settings())

    assert outcome.usage_known is False
    clearings = [e for e in events if e.kind == "mask"]
    assert clearings, "a provider with no usage block must still mask"
    assert STUB_OPENING in (model.calls[-1][3].content or "")


# -- the world of the Assistant tests ----------------------------------

MASK_SETTINGS = Masking(enabled=True, trigger_ratio=0.5, keep_recent=1, min_clear_tokens=0)
"""With context_window 1024 the trigger is 512 tokens: any request with two
6,000-char results is over it. keep_recent 1 keeps the newest result, so
each call from the third one on clears exactly one result: the one before
the newest."""


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(
            label="fake", base_url="http://mock", model="fake-1",
            api_key="fake-api-key-1234567890", context_window=1024,
        )
    )
    config.save_app_settings(
        AppSettings(defaults=Defaults(masking=MASK_SETTINGS))
    )
    set_assistant_model(config, "fake")
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(
        CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER
    )
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    for n in range(3):
        await store.apply(
            WriteFile(
                project="demo",
                path=f"agents/extractor/workspace/part{n}.txt",
                text=f"part {n}\n" + ("y" * 99 + "\n") * 60,
            ),
            USER,
        )
    return store, config


class OneModel:
    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


def reads() -> list:
    return [tool("read_file", path=f"agents/extractor/workspace/part{n}.txt") for n in range(3)]


# -- the Assistant ----------------------------------------------------


async def test_an_assistant_turn_masks_inside_the_turn_and_logs_the_line(world):
    store, config = world
    model = ScriptedModel([*reads(), say("I read the three parts.")])
    runs = run_manager(store=store, config=config)
    service = AssistantService(
        store=store, config=config, user_config=UserConfigStore(config), runs=runs,
        models=OneModel(model),
    )
    await service.start("demo", "read the three parts", USER)
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)

    done = service.list_turns("demo")[0]
    assert done.status == "finished"
    # A clearing is not a step of the turn: the chat shows no line for it.
    assert AssistantService._step_for(
        LoopEvent(kind="mask", iteration=3, detail="cleared 1 tool result, about 9 tokens")
    ) is None
    assert STUB_OPENING in (model.calls[2][3].content or "")
    assert "Call read_file again with the same arguments" in model.calls[2][3].content
    log = (store.project_root("demo") / "assistant" / "assistant.log").read_text(encoding="utf-8")
    mask_lines = [l for l in log.splitlines() if "[mask]" in l]
    assert len(mask_lines) == 2
    assert "#3 cleared 1 tool result, about " in mask_lines[0]
    assert "#4 cleared 1 tool result, about " in mask_lines[1]


async def test_a_tool_result_seeded_in_the_head_is_never_stubbed():
    """R7: the seeded messages are the head, even when one of them is a
    large tool result. Clearings happen after it, never to it."""
    seeded_call = ToolCall(id="seed", name="read_file", arguments='{"path": "big.txt"}')
    messages = [
        *seeded(),
        Message(role="assistant", tool_calls=[seeded_call]),
        Message(role="tool", tool_call_id="seed", content="s" * 40_000),
    ]
    replies = [metered(tool("read_file", path=f"f{n}.txt")) for n in range(25)]
    model = ScriptedModel([*replies, metered(finish([], "Done."))])
    outcome, events, _ = await _run(model, messages=messages, masking=settings())

    assert outcome.status == "finished"
    assert any(e.kind == "mask" for e in events)
    assert any(STUB_OPENING in (m.content or "") for m in model.calls[-1])
    for request in model.calls:
        assert request[3].content == "s" * 40_000


async def test_an_assistant_turn_with_no_model_entry_uses_the_flat_trigger(world):
    store, config = world
    config.delete_model("fake")
    model = ScriptedModel([*reads(), say("I read the three parts.")])
    runs = run_manager(store=store, config=config)
    service = AssistantService(
        store=store, config=config, user_config=UserConfigStore(config), runs=runs,
        models=OneModel(model),
    )
    await service.start("demo", "read the three parts", USER)
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)

    done = service.list_turns("demo")[0]
    assert done.status == "finished", done.reason
    log = (store.project_root("demo") / "assistant" / "assistant.log").read_text(encoding="utf-8")
    assert "[mask]" not in log
