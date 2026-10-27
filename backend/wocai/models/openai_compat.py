from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

import httpx

from wocai.models.types import ChatResponse, Message, ModelError, Usage
from wocai.tooltypes import ToolCall, ToolSpec

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
AUTH_STATUS = {401, 403}
# Enough of a failing provider's body to diagnose, not enough to fill a log.
BODY_EXCERPT = 300
# `finish_reason` values for which a reply with no words and no tool call is
# expected (SPEC §5): the output limit, the provider's content rules, a
# request larger than the context, a failed network call.
EMPTY_REPLY_REASONS = {
    "length",
    "sensitive",
    "model_context_window_exceeded",
    "network_error",
}


class OpenAICompatAdapter:
    """The single v1 adapter (SPEC §8): OpenAI-compatible `/chat/completions`.

    Covers GLM (z.AI), OpenAI, OpenRouter, Mistral, Copilot-style endpoints and
    local Ollama / LM Studio. `sleep` is injected so retry tests are instant and
    deterministic rather than actually waiting.
    """

    def __init__(
        self,
        *,
        label: str,
        base_url: str,
        model: str,
        api_key: str,
        temperature: float,
        max_tokens: int,
        client: httpx.AsyncClient,
        send_reasoning: bool = False,
        reasoning_effort: str | None = None,
        max_attempts: int = 4,
        backoff_base: float = 0.5,
        request_timeout: float = 120.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.label = label
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._api_key = api_key
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._send_reasoning = send_reasoning
        self._reasoning_effort = reasoning_effort
        self._client = client
        self._max_attempts = max_attempts
        self._backoff_base = backoff_base
        self._request_timeout = request_timeout
        self._sleep = sleep

    @property
    def max_tokens(self) -> int:
        return self._max_tokens

    @property
    def send_reasoning(self) -> bool:
        return self._send_reasoning

    async def complete(self, messages: list[Message], tools: list[ToolSpec]) -> ChatResponse:
        payload: dict = {
            "model": self._model,
            "messages": [_to_wire(message, self._send_reasoning) for message in messages],
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
        }
        if self._reasoning_effort is not None:
            payload["reasoning_effort"] = self._reasoning_effort
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in tools
            ]

        last: ModelError | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = await self._client.post(
                    self._url,
                    json=payload,
                    # The key travels here and nowhere else. It is never put
                    # into a log line, an exception, or a returned model.
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self._request_timeout,
                )
            except httpx.HTTPError as exc:
                last = ModelError("unreachable", f"{self.label} is unreachable: {exc!s}")
            else:
                if response.status_code in AUTH_STATUS:
                    # Never retried, and surfaced immediately (SPEC §12): a
                    # wrong key does not get better by waiting, and the user
                    # needs to be sent somewhere they can fix it.
                    raise ModelError(
                        "auth",
                        f"{self.label} rejected the API key "
                        f"({response.status_code}) — check the model settings",
                    )
                if response.status_code in RETRYABLE_STATUS:
                    kind = "rate_limited" if response.status_code == 429 else "server"
                    # The body is carried here, not just on the non-retryable
                    # path. A 429 that means "slow down" and a 429 that means
                    # "your account has no quota" are the same status code and
                    # completely different problems, and only the body says
                    # which — without it the user is told to wait forever for a
                    # condition that will never clear.
                    last = ModelError(
                        kind,
                        f"{self.label} returned {response.status_code}: "
                        f"{_excerpt(response, self._api_key)}",
                    )
                elif response.is_error:
                    raise ModelError(
                        "bad_response",
                        f"{self.label} returned {response.status_code}: "
                        f"{_excerpt(response, self._api_key)}",
                    )
                else:
                    parsed = _parse(self.label, response)
                    if parsed.finish_reason != "network_error":
                        return parsed
                    # The provider says its own network failed for this call
                    # (SPEC §5): asked again like a server error. The reply
                    # carries no usage that counts.
                    last = ModelError(
                        "server", f"{self.label} reported a network error (finish_reason network_error)"
                    )

            if attempt < self._max_attempts:
                await self._sleep(self._backoff_base * 2 ** (attempt - 1))

        assert last is not None
        # Keep the cause; add the count. See ErrorKind's note on why there is
        # no `retry_exhausted` kind.
        raise ModelError(
            last.kind,
            f"{last.message} — gave up after {self._max_attempts} attempts",
            attempts=self._max_attempts,
        )


def _excerpt(response: httpx.Response, api_key: str) -> str:
    """A provider's error body, truncated and with our own key redacted.

    The body is worth carrying: a 429 meaning "slow down" and a 429 meaning
    "no quota" are indistinguishable without it. But the body is written by
    the provider, and a provider that echoes the request back — or a proxy in
    front of one — can put the key in it. Truncating alone would not help,
    since the key could be in the first 300 characters.

    So the body is carried and the key is scrubbed. Redacting a secret we
    already hold is exact; there is no guessing involved.

    Redact FIRST, truncate second. The other order looks equivalent and is not:
    a key straddling the cut is only partly present in the string `replace`
    scans, so `replace` matches nothing and the surviving prefix goes into the
    message — and from there into `run.json` inside a portable project folder.
    """
    return response.text.replace(api_key, "[redacted]")[:BODY_EXCERPT]


def _to_wire(message: Message, send_reasoning: bool) -> dict:
    wire: dict = {"role": message.role}
    if message.content is not None:
        wire["content"] = message.content
    if send_reasoning and message.role == "assistant" and message.reasoning is not None:
        wire["reasoning_content"] = message.reasoning
    if message.tool_calls:
        wire["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in message.tool_calls
        ]
    if message.tool_call_id is not None:
        wire["tool_call_id"] = message.tool_call_id
    return wire


def _parse(label: str, response: httpx.Response) -> ChatResponse:
    try:
        body = response.json()
    except ValueError as exc:
        raise ModelError("bad_response", f"{label} did not return JSON") from exc

    choices = body.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise ModelError("bad_response", f"{label} returned no choices")
    raw = choices[0].get("message")
    if not isinstance(raw, dict):
        raise ModelError("bad_response", f"{label} returned a choice with no message")

    calls: list[ToolCall] = []
    for index, call in enumerate(raw.get("tool_calls") or []):
        if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
            continue
        name = call["function"].get("name")
        if not isinstance(name, str) or not name:
            # A tool call with no name is protocol garbage, not a recoverable
            # model mistake — there is nothing to dispatch and nothing to tell
            # the agent to fix. Indexing blindly here raised a bare KeyError
            # that no caller catches, which killed the run silently.
            raise ModelError("bad_response", f"{label} sent a tool call with no name")
        calls.append(
            ToolCall(
                id=call.get("id") or f"call_{index}",
                name=name,
                arguments=call["function"].get("arguments") or "{}",
            )
        )
    content = raw.get("content")
    reasoning = raw.get("reasoning_content")
    finish_reason = choices[0].get("finish_reason")
    if content is None and not calls and finish_reason not in EMPTY_REPLY_REASONS:
        # Neither words nor an action: there is nothing the loop can do with
        # this, and pretending otherwise sends an empty turn round again.
        # Reasoning alone is not an answer. A reply that the provider ended
        # for a named cause is the exception: it is empty for a known cause,
        # and the loop (or the retry loop) acts on that cause (CR-013,
        # CR-014).
        raise ModelError("bad_response", f"{label} returned neither content nor a tool call")

    reported = isinstance(body.get("usage"), dict)
    usage_body = body.get("usage") or {}
    cached = _cached(usage_body)
    return ChatResponse(
        message=Message(
            role="assistant",
            content=content,
            tool_calls=calls,
            reasoning=reasoning if isinstance(reasoning, str) else None,
        ),
        usage=Usage(
            prompt_tokens=int(usage_body.get("prompt_tokens") or 0),
            completion_tokens=int(usage_body.get("completion_tokens") or 0),
            cached_tokens=cached or 0,
        ),
        usage_reported=reported,
        cache_reported=cached is not None,
        finish_reason=finish_reason,
    )


def _count(value) -> int | None:
    """A token count the provider sent, or None. A bool is not a count."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _cached(usage_body: dict) -> int | None:
    """The cached-token count, from whichever field the provider used.

    z.AI nests it under `prompt_tokens_details.cached_tokens`; DeepSeek sends
    `prompt_cache_hit_tokens` at the top level. When both are present, the
    nested field wins.
    """
    details = usage_body.get("prompt_tokens_details")
    if isinstance(details, dict):
        cached = _count(details.get("cached_tokens"))
        if cached is not None:
            return cached
    return _count(usage_body.get("prompt_cache_hit_tokens"))
