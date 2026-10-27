import httpx
import pytest

from tests.mock_openai import MockOpenAI, cut_text, ok_text, ok_tool_call, usageless
from wocai.models.openai_compat import OpenAICompatAdapter
from wocai.models.types import Message, ModelError, Usage
from wocai.tooltypes import ToolSpec

KEY = "sk-do-not-leak-me-9876"

TOOLS = [
    ToolSpec(
        name="read_file",
        description="Read a file",
        parameters={"type": "object", "properties": {"path": {"type": "string"}}},
    )
]


def adapter(mock: MockOpenAI, **overrides) -> OpenAICompatAdapter:
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    fields = dict(
        label="glm",
        base_url="http://mock",
        model="glm-test",
        api_key=KEY,
        temperature=0.2,
        max_tokens=256,
        client=mock.client(),
        sleep=sleep,
    )
    fields.update(overrides)
    made = OpenAICompatAdapter(**fields)
    made.slept = slept  # type: ignore[attr-defined]  # test-only handle
    return made


ASK = [Message(role="user", content="go")]


async def test_a_plain_answer_comes_back_with_usage():
    mock = MockOpenAI()
    mock.push(ok_text("hello", prompt=11, completion=7))
    response = await adapter(mock).complete(ASK, TOOLS)
    assert response.message.content == "hello"
    assert response.usage.prompt_tokens == 11
    assert response.usage.completion_tokens == 7
    assert response.usage_reported is True


async def test_a_tool_call_keeps_its_arguments_as_raw_text():
    mock = MockOpenAI()
    mock.push(ok_tool_call("read_file", '{"path": "input.csv"}'))
    response = await adapter(mock).complete(ASK, TOOLS)
    call = response.message.tool_calls[0]
    assert (call.id, call.name) == ("call_1", "read_file")
    assert call.arguments == '{"path": "input.csv"}'


async def test_malformed_tool_arguments_are_passed_through_not_rejected():
    """The model made a recoverable mistake; the loop must get the chance to say so."""
    mock = MockOpenAI()
    mock.push(ok_tool_call("read_file", "{not json"))
    response = await adapter(mock).complete(ASK, TOOLS)
    assert response.message.tool_calls[0].arguments == "{not json"


async def test_the_request_carries_the_key_the_model_and_the_tools():
    mock = MockOpenAI()
    mock.push(ok_text("ok"))
    await adapter(mock).complete(ASK, TOOLS)
    sent = mock.requests[0]
    assert sent["authorization"] == f"Bearer {KEY}"
    assert sent["body"]["model"] == "glm-test"
    assert sent["body"]["temperature"] == 0.2
    assert sent["body"]["max_tokens"] == 256
    assert sent["body"]["tools"][0]["function"]["name"] == "read_file"
    assert sent["body"]["tools"][0]["type"] == "function"


async def test_a_prior_tool_result_is_sent_back_in_wire_shape():
    mock = MockOpenAI()
    mock.push(ok_tool_call("read_file", "{}"))
    made = adapter(mock)
    first = await made.complete(ASK, TOOLS)
    mock.push(ok_text("done"))
    await made.complete(
        [*ASK, first.message, Message(role="tool", tool_call_id="call_1", content="a,b\n")],
        TOOLS,
    )
    messages = mock.requests[1]["body"]["messages"]
    assert messages[1]["tool_calls"][0]["function"]["arguments"] == "{}"
    assert messages[2] == {"role": "tool", "content": "a,b\n", "tool_call_id": "call_1"}


async def test_a_429_is_retried_with_growing_backoff_then_succeeds():
    mock = MockOpenAI()
    mock.push((429, {"error": "slow down"}), (429, {"error": "slow down"}), ok_text("finally"))
    made = adapter(mock)
    response = await made.complete(ASK, TOOLS)
    assert response.message.content == "finally"
    assert len(mock.requests) == 3
    assert made.slept == [0.5, 1.0]  # doubling, from backoff_base


async def test_an_auth_failure_surfaces_immediately_and_points_at_settings():
    mock = MockOpenAI()
    mock.push((401, {"error": "bad key"}))
    made = adapter(mock)
    with pytest.raises(ModelError) as exc:
        await made.complete(ASK, TOOLS)
    assert exc.value.kind == "auth"
    assert "model settings" in exc.value.message.lower()
    assert len(mock.requests) == 1  # never retried
    assert made.slept == []


async def test_repeated_server_errors_keep_the_cause_and_count_the_attempts():
    """Exhaustion is not a cause. The report must say "the provider 503'd", not
    "retries exhausted" — so the kind survives and `attempts` records the rest."""
    mock = MockOpenAI()
    mock.push(*[(503, {"error": "down"})] * 4)
    made = adapter(mock, max_attempts=4)
    with pytest.raises(ModelError) as exc:
        await made.complete(ASK, TOOLS)
    assert exc.value.kind == "server"
    assert exc.value.attempts == 4
    assert "4 attempts" in exc.value.message
    assert len(mock.requests) == 4


async def test_a_retryable_failure_carries_the_providers_own_explanation():
    """A 429 meaning "slow down" and a 429 meaning "your account has no quota"
    are the same status code and different problems. Only the body says which,
    so the body has to survive into the message a human reads."""
    mock = MockOpenAI()
    mock.push(*[(429, {"error": {"message": "insufficient balance"}})] * 2)
    with pytest.raises(ModelError) as exc:
        await adapter(mock, max_attempts=2).complete(ASK, TOOLS)
    assert "insufficient balance" in exc.value.message


async def test_an_unreachable_provider_is_named_as_such():
    async def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    mock = MockOpenAI()
    made = adapter(
        mock,
        client=httpx.AsyncClient(transport=httpx.MockTransport(refuse), base_url="http://mock"),
        max_attempts=2,
    )
    with pytest.raises(ModelError) as exc:
        await made.complete(ASK, TOOLS)
    assert exc.value.kind == "unreachable"
    assert exc.value.attempts == 2
    assert "unreachable" in exc.value.message.lower()


@pytest.mark.parametrize(
    "body",
    [{}, {"choices": []}, {"choices": [{}]}, {"choices": [{"message": {"role": "assistant"}}]}],
)
async def test_a_response_that_is_not_a_completion_is_a_bad_response(body):
    """The last case has a message but no content and no tool calls: nothing to act on."""
    mock = MockOpenAI()
    mock.push((200, body))
    with pytest.raises(ModelError) as exc:
        await adapter(mock).complete(ASK, TOOLS)
    assert exc.value.kind == "bad_response"


async def test_a_provider_that_reports_no_usage_says_so_rather_than_claiming_zero():
    mock = MockOpenAI()
    mock.push(usageless("hi"))
    response = await adapter(mock).complete(ASK, TOOLS)
    assert response.usage.total == 0
    assert response.usage_reported is False


@pytest.mark.parametrize(
    "usage, cached, reported",
    [
        (
            {"prompt_tokens": 100, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 80}},
            80,
            True,
        ),
        ({"prompt_tokens": 100, "completion_tokens": 5, "prompt_cache_hit_tokens": 60}, 60, True),
        (
            {
                "prompt_tokens": 100,
                "completion_tokens": 5,
                "prompt_tokens_details": {"cached_tokens": 70},
                "prompt_cache_hit_tokens": 60,
            },
            70,
            True,
        ),
        ({"prompt_tokens": 100, "completion_tokens": 5}, 0, False),
        (
            {"prompt_tokens": 100, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": "x"}},
            0,
            False,
        ),
        ({"prompt_tokens": 100, "completion_tokens": 5, "prompt_tokens_details": None}, 0, False),
        # A bool is not a count: JSON true would read as 1 in Python.
        (
            {"prompt_tokens": 100, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": True}},
            0,
            False,
        ),
        (
            {"prompt_tokens": 100, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": False}},
            0,
            False,
        ),
    ],
)
async def test_the_adapter_reads_cached_tokens(usage, cached, reported):
    mock = MockOpenAI()
    mock.push(
        (
            200,
            {
                "choices": [{"message": {"role": "assistant", "content": "hi"}, "finish_reason": "stop"}],
                "usage": usage,
            },
        )
    )
    response = await adapter(mock).complete(ASK, TOOLS)
    assert response.usage.cached_tokens == cached
    assert response.cache_reported is reported


@pytest.mark.parametrize("content", ["Partial answ", "", None])
async def test_a_reply_cut_at_the_output_limit_says_so(content):
    """CR-013: `finish_reason` "length" reaches the loop, even when the cut
    reply has no words at all."""
    mock = MockOpenAI()
    mock.push(cut_text(content))
    response = await adapter(mock).complete(ASK, TOOLS)
    assert response.finish_reason == "length"
    assert response.message.content == content
    assert response.message.tool_calls == []


async def test_a_reply_with_no_words_and_no_cut_is_still_a_bad_response():
    mock = MockOpenAI()
    mock.push(
        (200, {"choices": [{"message": {"role": "assistant", "content": None}, "finish_reason": "stop"}]})
    )
    with pytest.raises(ModelError) as exc:
        await adapter(mock).complete(ASK, TOOLS)
    assert exc.value.kind == "bad_response"


def test_usage_addition_keeps_cached_tokens():
    total = Usage(prompt_tokens=10, completion_tokens=1, cached_tokens=4) + Usage(prompt_tokens=5, cached_tokens=2)
    assert (total.prompt_tokens, total.completion_tokens, total.cached_tokens) == (15, 1, 6)


async def test_a_key_straddling_the_excerpt_boundary_is_still_redacted():
    """Redaction must happen before truncation.

    The other order cuts the key in half before `replace` looks for it, so the
    surviving prefix reaches the message — and from there `run.json`, inside a
    project folder that SPEC §3 says never carries a secret. Found by review
    after the naive ordering shipped.
    """
    from wocai.models.openai_compat import BODY_EXCERPT

    filler = "x" * (BODY_EXCERPT - 12)
    mock = MockOpenAI()
    mock.push((500, {"error": f"{filler}{KEY} trailing"}))
    with pytest.raises(ModelError) as exc:
        await adapter(mock, max_attempts=1).complete(ASK, TOOLS)
    assert KEY not in exc.value.message
    for size in (8, 12, 16):
        assert KEY[:size] not in exc.value.message


@pytest.mark.parametrize("status", [401, 500, 429])
async def test_no_error_ever_quotes_the_key(status):
    mock = MockOpenAI()
    # A hostile provider echoing the key back must not get it into our message.
    mock.push(*[(status, {"error": f"rejected {KEY}"})] * 4)
    with pytest.raises(ModelError) as exc:
        await adapter(mock, max_attempts=4).complete(ASK, TOOLS)
    assert KEY not in str(exc.value)
    assert KEY not in exc.value.message
