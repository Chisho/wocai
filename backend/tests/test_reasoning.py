"""The model's reasoning in the OpenAI-compatible adapter, and the
provider's other stop reasons (SPEC §8; TASK-082, CR-014).

The adapter and the wire are tested against the mock OpenAI-compatible
server (the raw request bytes are what is asserted). No token is spent. The
Assistant and the agent stages run through Copilot now (copilot-local Tasks
5 and 6); the adapter stays until Task 7.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.mock_openai import (
    MockOpenAI,
    ok_text,
    ok_tool_call,
    stopped_reply,
    with_reasoning,
)
from wocai.models.manager import ModelManager
from wocai.models.openai_compat import OpenAICompatAdapter
from wocai.models.types import Message, ModelError
from wocai.store.config import ConfigStore, ModelEntry
from wocai.tooltypes import ToolCall, ToolSpec

KEY = "fake-api-key-1234567890"

SENSITIVE = "The provider stopped the model's reply because of its content rules (model 'fake')."
TOO_LARGE_SET = (
    "The request is larger than the context of model 'fake' (context_window 64000). "
    "Lower the Masking trigger in Settings, or check the model's context_window."
)
TOO_LARGE_UNSET = (
    "The request is larger than the context of model 'fake' (no context_window is set). "
    "Lower the Masking trigger in Settings, or set the model's context_window."
)

TOOLS = [
    ToolSpec(name="read_file", description="Read a file", parameters={"type": "object"}),
]
ASK = [Message(role="user", content="go")]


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
