from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field

ErrorKind = Literal[
    "auth",           # the key is wrong or lacks access — never retried
    "rate_limited",   # 429 — retried
    "server",         # 5xx — retried
    "unreachable",    # DNS, TCP, TLS, timeout — retried
    "bad_response",   # 200 with a body that is not a completion — not retried
]
"""Five causes, and no `retry_exhausted`.

Giving up is not a cause. A run report that says "retries exhausted" tells a
human nothing they can act on; "the provider was unreachable, after 4
attempts" tells them to check the network. `ModelError.attempts` carries the
"we tried" part without eating the "why".
"""


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict  # JSON Schema for the tool's arguments


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: str
    """Raw JSON text, exactly as the provider sent it.

    Not a parsed dict, deliberately. A model that emits `{not json` has made
    the same kind of mistake as calling a tool with a bad path — recoverable,
    and the loop must be able to hand it back as a tool error. Parsing here
    would raise inside the adapter and end the run as infrastructure failure.
    """


class Message(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_call_id: str | None = None
    reasoning: str | None = None
    """The model's reasoning, as the provider returned it in
    `reasoning_content` (SPEC §5). Model text: the loop redacts it like
    `content`. It is kept only in the in-memory list of a stage attempt or a
    turn, and sent back only when the model entry has `send_reasoning`."""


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

    def figures(self, cache_reported: bool) -> str:
        """The prompt and completion figures, then the cached share of the
        prompt when the provider reported it. The run report and the
        transcript both print this text. No cached figure when the provider
        did not report it: a 0 there would say that no token was cached, and
        that is not known. No percent when the prompt is 0. The percent is
        rounded down: with mixed calls it is a lower bound."""
        text = f"{self.prompt_tokens} prompt / {self.completion_tokens} completion tokens"
        if cache_reported:
            text += f", {self.cached_tokens} cached"
            if self.prompt_tokens:
                text += f" ({100 * self.cached_tokens // self.prompt_tokens}%)"
        return text


class ChatResponse(BaseModel):
    message: Message
    usage: Usage = Field(default_factory=Usage)
    usage_reported: bool = True
    """False when the provider sent no usage block (Ollama, LM Studio).

    Carried rather than silently defaulted to zero, because a budget is
    enforced against these numbers: a run that spent tokens it could not count
    must say so in its report instead of reporting a confident 0.
    """
    cache_reported: bool = False
    """True when the provider sent a cache field. A provider with no cache
    field is not a 0% hit rate; the display says nothing then (R13)."""
    finish_reason: str | None = None


def window_text(context_window: int | None) -> str:
    """The words for a model entry's context window, as the end reasons of a
    request that is too large give them: "context_window N", or "no
    context_window is set"."""
    if context_window is None:
        return "no context_window is set"
    return f"context_window {context_window}"


def stop_reason(
    finish_reason: str | None,
    label: str,
    context_window: int | None,
    *,
    compaction_off: bool = False,
) -> str | None:
    """The sentence for a reply that the provider ended for a cause that ends
    the stage or the turn at once (SPEC §5, CR-014), or None. The loop and
    Test connection both give it.

    `compaction_off` (Pass 7): the loop has compaction settings and
    compaction is off, so the advice of a refusal also names that switch.
    Test connection does not pass it."""
    if finish_reason == "sensitive":
        return (
            "The provider stopped the model's reply because of its content rules "
            f"(model '{label}')."
        )
    if finish_reason == "model_context_window_exceeded":
        if context_window is not None:
            advice = "Lower the Masking trigger in Settings, or check the model's context_window"
        else:
            advice = "Lower the Masking trigger in Settings, or set the model's context_window"
        if compaction_off:
            advice += ", or turn on Compaction in Settings"
        return (
            f"The request is larger than the context of model '{label}' "
            f"({window_text(context_window)}). {advice}."
        )
    return None


class ModelError(Exception):
    """A model call that could not produce an answer. Infrastructure, not judgment.

    Contrast with a tool-argument mistake, which is judgment and stays inside
    the loop as a tool result. This ends a run (SPEC §5's third failure cause).
    """

    def __init__(self, kind: ErrorKind, message: str, attempts: int = 1) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.attempts = attempts


class ModelAdapter(Protocol):
    """The one seam between the runtime and any provider.

    Deliberately one method. Everything provider-shaped — auth headers, wire
    format, retries, tool-call encoding — lives behind it, so a native
    Anthropic adapter (SPEC §8, §16) is a new class implementing this and
    nothing in `runtime/` changes.

    Non-streaming in v1, deliberately. Phase 3's Assistant adds an optional
    `stream()` here; nothing about server-sent events belongs in `run_loop`,
    whose contract is one completed answer per iteration.
    """

    label: str

    @property
    def max_tokens(self) -> int | None:
        """The output limit the adapter sends with every request, or None
        when it sets none. Read-only for the runtime: it only goes into the
        text of a cut reply's log line and reason (CR-013)."""
        ...

    @property
    def send_reasoning(self) -> bool:
        """Whether the adapter sends each reply's reasoning back in the
        request (CR-014). Read-only for the runtime: it only changes the
        masking size estimate."""
        ...

    async def complete(
        self, messages: list[Message], tools: list[ToolSpec]
    ) -> ChatResponse: ...
