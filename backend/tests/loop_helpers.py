"""Helpers that more than one loop test uses (Pass 7): a toolset with results
of a fixed size, replies that report the size of the request they got, the
points where the loop calls the model, and the check that a request keeps
each tool call with its result."""

from __future__ import annotations

import json
from collections.abc import Callable

from wocai.models.types import ChatResponse, Message, Usage
from wocai.runtime.masking import message_chars
from wocai.tooltypes import ToolCall, ToolResult, ToolSpec

TERMINAL_TOOLS = ("finish_stage", "fail_stage")
RESULT_CHARS = 6_000
CLEARABLE = {"read_file": "refetch", "list_files": "refetch", "run_script": "rerun_agent"}
"""The tools of `SizedToolset` whose old results masking may clear, with the
stub each gets. The loop tests use it; no production toolset has these
three now (the agents' toolset went with copilot-local Task 5)."""


class SizedToolset:
    """read_file and run_script answer with a fixed-size text; finish_stage
    ends the stage. No disk, no script: the sizes are exact."""

    def __init__(self, filler: str = "x") -> None:
        self.filler = filler

    def specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(name=name, description=f"The {name} tool.", parameters={"type": "object"})
            for name in ("read_file", "run_script", "finish_stage")
        ]

    async def dispatch(self, call: ToolCall) -> ToolResult:
        if call.name == "finish_stage":
            return ToolResult(content="Stage finished.", terminal="finish", report="Done.")
        head = f"{call.name} {call.id}: "
        body = (self.filler * RESULT_CHARS)[: RESULT_CHARS - len(head)]
        return ToolResult(content=head + body)


def metered(make: ChatResponse) -> Callable[[list[Message]], ChatResponse]:
    """A reply whose prompt_tokens is what a provider would report for the
    view it got: chars ÷ 4 of that view (the estimate's count, with no
    reasoning). Deterministic."""

    def reply(messages: list[Message]) -> ChatResponse:
        return make.model_copy(
            update={
                "usage": Usage(
                    prompt_tokens=message_chars(messages, False) // 4, completion_tokens=5
                )
            }
        )

    return reply


def seeded() -> list[Message]:
    return [
        Message(role="system", content="You are the agent. Do the stage."),
        Message(role="user", content="Run stage 10."),
    ]


def canonical(message: Message) -> str:
    return json.dumps(message.model_dump(), sort_keys=True)


def reachable_prefixes(messages: list[Message], *, head: int = 2) -> list[list[Message]]:
    """The stored lists that `run_loop` sends to the model, in order, for a
    list that it made.

    The loop calls the model once at the start, and again each time a reply
    leaves it able to go on. Each reply stores one of these: an assistant
    message (with its results, a nudge or a cut notice after it), or, for a
    cut reply with no words, only a cut notice. So a call was made with each
    prefix that ends just before an assistant message, or just before a
    user message that does not follow an assistant message.

    The whole list is a prefix too when the loop could call again: its last
    message is a nudge, a cut notice, or a tool result, every call of the
    last assistant message has its result, and none of them is a terminal
    tool. A terminal batch (finish_stage or fail_stage, maybe with the calls
    after it not run) ends the loop: that list is not a prefix. (A
    finish_stage that the toolset refused does not end the loop; the
    messages alone cannot show that, so this helper takes it as an end and
    gives one prefix fewer.) A refused reply stores nothing and adds no
    prefix."""
    prefixes = [
        messages[:index]
        for index in range(head, len(messages))
        if messages[index].role == "assistant"
        or (messages[index].role == "user" and messages[index - 1].role != "assistant")
    ]
    if _open(messages, head):
        prefixes.append(list(messages))
    return prefixes


def _open(messages: list[Message], head: int) -> bool:
    last = messages[-1]
    if last.role == "user":
        return True
    if last.role != "tool":
        return False
    position = len(messages) - 1
    while position >= head and messages[position].role == "tool":
        position -= 1
    calls = messages[position].tool_calls
    answered = {message.tool_call_id for message in messages[position + 1 :]}
    return all(call.id in answered for call in calls) and not any(
        call.name in TERMINAL_TOOLS for call in calls
    )


def assert_paired(messages: list[Message]) -> None:
    """Each tool message answers a call of the assistant message just before
    its batch (only tool messages between them), and each call of each
    assistant message has its result in the batch after it. The provider
    refuses a request that breaks either rule."""
    for index, message in enumerate(messages):
        if message.role == "tool":
            position = index - 1
            while position >= 0 and messages[position].role == "tool":
                position -= 1
            assert position >= 0 and messages[position].role == "assistant", (
                f"tool message {index} ({message.tool_call_id}) has no assistant message "
                "just before its batch"
            )
            ids = [call.id for call in messages[position].tool_calls]
            assert message.tool_call_id in ids, (
                f"tool message {index} answers {message.tool_call_id}, which is not a call "
                f"of message {position} ({ids})"
            )
        elif message.role == "assistant" and message.tool_calls:
            end = index + 1
            while end < len(messages) and messages[end].role == "tool":
                end += 1
            answered = {other.tool_call_id for other in messages[index + 1 : end]}
            missing = [call.id for call in message.tool_calls if call.id not in answered]
            assert not missing, f"the calls {missing} of message {index} have no result"
