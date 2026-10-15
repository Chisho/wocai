"""A scripted stand-in for a model, implementing `ModelAdapter`.

TASK-008. It plays a fixed list of replies in order, records every
conversation it was handed, and can raise a ModelError on cue. Because it
satisfies the same Protocol the real adapter does, the loop, the toolset, the
executor, the store and the run manager under test are all the real ones — the
model is the only thing replaced, which is exactly the seam SPEC §13 asks for.

Never shipped in `wocai/`.
"""

from __future__ import annotations

import json
from typing import Callable

from wocai.models.types import ChatResponse, Message, ModelError, ToolCall, ToolSpec, Usage

Reply = ChatResponse | ModelError | Callable[[list[Message]], "Reply"]

_next_id = iter(f"call_{n}" for n in range(1, 100_000))


def say(text: str, *, prompt: int = 10, completion: int = 5, cached: int | None = None) -> ChatResponse:
    """A reply with words and no action — the loop should nudge and continue."""
    return ChatResponse(
        message=Message(role="assistant", content=text),
        usage=Usage(prompt_tokens=prompt, completion_tokens=completion, cached_tokens=cached or 0),
        cache_reported=cached is not None,
    )


def tool(
    name: str, /, *, prompt: int = 10, completion: int = 5, cached: int | None = None, **arguments
) -> ChatResponse:
    """`name` is positional-only so a tool argument that happens to be called
    `name` (e.g. add_node's) can still be passed as a keyword — Phase 3's
    Assistant tools are the first callers to need that (task-7)."""
    return batch((name, arguments), prompt=prompt, completion=completion, cached=cached)


def commentary(
    name: str,
    /,
    *,
    text: str,
    prompt: int = 10,
    completion: int = 5,
    cached: int | None = None,
    **arguments,
) -> ChatResponse:
    """A reply that talks AND calls a tool in the same message — the shape a
    live-capped `Step` used to be the only record of (D10): the loop does not
    end (a tool call keeps it going) but the words are a real reply the turn
    gave, due to land in `TurnRecord.messages` same as any other."""
    return ChatResponse(
        message=Message(
            role="assistant",
            content=text,
            tool_calls=[ToolCall(id=next(_next_id), name=name, arguments=json.dumps(arguments))],
        ),
        usage=Usage(prompt_tokens=prompt, completion_tokens=completion, cached_tokens=cached or 0),
        cache_reported=cached is not None,
    )


def batch(
    *calls: tuple[str, dict], prompt: int = 10, completion: int = 5, cached: int | None = None
) -> ChatResponse:
    """Several tool calls in one reply — the parallel-call case (CR-002 delta J)."""
    return ChatResponse(
        message=Message(
            role="assistant",
            tool_calls=[
                ToolCall(id=next(_next_id), name=name, arguments=json.dumps(arguments))
                for name, arguments in calls
            ],
        ),
        usage=Usage(prompt_tokens=prompt, completion_tokens=completion, cached_tokens=cached or 0),
        cache_reported=cached is not None,
    )


def cut(response: ChatResponse) -> ChatResponse:
    """The same reply, cut at the model's output limit: the provider's
    `finish_reason` is "length" (CR-013). A reply with tool calls keeps them,
    as a provider sends them with arguments that can be cut."""
    return response.model_copy(update={"finish_reason": "length"})


def reasoned(response: ChatResponse, reasoning: str) -> ChatResponse:
    """The same reply with the model's reasoning on it (`reasoning_content`,
    CR-014)."""
    return response.model_copy(
        update={"message": response.message.model_copy(update={"reasoning": reasoning})}
    )


def stopped(finish_reason: str, *, text: str | None = None, prompt: int = 10, completion: int = 5) -> ChatResponse:
    """A reply the provider ended for a named cause (CR-014): `sensitive` or
    `model_context_window_exceeded`. It has no tool call and, by default, no words."""
    return ChatResponse(
        message=Message(role="assistant", content=text),
        usage=Usage(prompt_tokens=prompt, completion_tokens=completion),
        finish_reason=finish_reason,
    )


def finish(outputs: list[str], report: str) -> ChatResponse:
    return tool("finish_stage", outputs=outputs, report=report)


def fail(tried: str, needed: str) -> ChatResponse:
    return tool("fail_stage", tried=tried, needed=needed)


def boom(kind: str = "unreachable", message: str = "provider is down") -> ModelError:
    return ModelError(kind, message)  # type: ignore[arg-type]


def unmetered(text: str) -> ChatResponse:
    """A provider that answers without reporting usage (CR-002 delta I)."""
    return ChatResponse(
        message=Message(role="assistant", content=text), usage=Usage(), usage_reported=False
    )


class ScriptedModel:
    """Plays `script` in order.

    Running past the end is a test bug, not a model behavior, so it raises
    loudly rather than looping forever or inventing a reply.
    """

    label = "fake"

    def __init__(
        self, script: list[Reply], *, max_tokens: int | None = None, send_reasoning: bool = False
    ) -> None:
        self.max_tokens = max_tokens
        self.send_reasoning = send_reasoning
        self._script = list(script)
        self.calls: list[list[Message]] = []
        self.tools_offered: list[list[ToolSpec]] = []

    async def complete(self, messages: list[Message], tools: list[ToolSpec]) -> ChatResponse:
        self.calls.append([m.model_copy(deep=True) for m in messages])
        self.tools_offered.append(list(tools))
        if not self._script:
            raise AssertionError(
                f"ScriptedModel ran out of replies after {len(self.calls)} calls — "
                "the loop asked for more turns than the test scripted"
            )
        reply = self._script.pop(0)
        if callable(reply):
            reply = reply(messages)
        if isinstance(reply, ModelError):
            raise reply
        return reply

    def saw_tool_result_containing(self, needle: str) -> bool:
        """Did the model actually receive this text back as a tool result?

        The self-recovery tests assert on this: "the agent fixed the script" is
        only meaningful if the traceback genuinely reached the model.
        """
        return any(
            message.role == "tool" and needle in (message.content or "")
            for conversation in self.calls
            for message in conversation
        )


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
