from __future__ import annotations

from collections.abc import Callable
from typing import Awaitable, Literal

from pydantic import BaseModel, Field

from wocai.models.types import Message, ModelAdapter, Usage
from wocai.runtime.tools import Toolset
from wocai.store.runstate import Budget  # re-exported: `run_loop`'s signature uses it,
# and `from wocai.runtime.loop import Budget` keeps working for every caller.

LoopStatus = Literal["finished", "failed", "budget_exhausted", "iterations_exhausted"]

NUDGE = (
    "You answered with words but called no tool. Nothing happens in this stage "
    "except through tools. Call the tool you need, or finish_stage if the work "
    "is done, or fail_stage if you genuinely cannot continue."
)


class LoopEvent(BaseModel):
    kind: Literal["iteration", "tool_call", "tool_result", "nudge", "end"]
    iteration: int
    detail: str
    usage: Usage | None = None
    content: str | None = None
    """The model's own words, on the "replied" iteration event only.

    Phase 3's Assistant panel shows what the Assistant said between tool
    calls as it happens, and the observer is the only thing that sees the
    loop live. Agents' observers ignore it; run.log carries the usage
    figures, not the prose.
    """
    usage_reported: bool = True
    """False on a "replied" event when the provider sent no usage block, so
    an observer that accumulates spend live can say "unknown" rather than 0."""


Observer = Callable[[LoopEvent], Awaitable[None]]


class LoopOutcome(BaseModel):
    status: LoopStatus
    outputs: list[str] = Field(default_factory=list)
    report: str | None = None
    usage: Usage = Field(default_factory=Usage)
    usage_known: bool = True
    iterations: int = 0
    reason: str | None = None


async def run_loop(
    *,
    adapter: ModelAdapter,
    messages: list[Message],
    toolset: Toolset,
    redact: Callable[[str], str],
    budget: Budget,
    observer: Observer | None = None,
    text_ends_loop: bool = False,
) -> LoopOutcome:
    """The shared engine (SPEC §5, §6). One model call is one iteration.

    Knows nothing about runs, stores, reports or the canvas — it takes a
    conversation and a toolset and returns what happened. That is what lets
    Phase 3's Assistant run this same function with a completely different
    toolset, rather than forking a second engine that drifts.

    `messages` is mutated in place: the caller owns the conversation and may
    want it after a failure. A ModelError propagates untouched — infrastructure
    breakage is a run-level decision (SPEC §5), not this function's.

    Every tool result and every emitted tool line passes through `redact`
    first (Phase 8B): a key a project file happens to hold must never reach
    the model or a log.

    `text_ends_loop` is the one place agents and the Assistant differ inside
    the engine. A stage ends through finish_stage or fail_stage, so a reply
    with no tool call is a mistake and is nudged. An Assistant turn has no
    terminal tool — it is done when it talks to the user — so with the flag
    set, a reply with no tool call ends the loop as `finished` with the
    reply text as the report (CR-003 delta 4).
    """
    usage = Usage()
    usage_known = True
    iterations = 0

    async def emit(
        kind: str,
        detail: str,
        spend: Usage | None = None,
        content: str | None = None,
        reported: bool = True,
    ) -> None:
        if observer is not None:
            await observer(
                LoopEvent(
                    kind=kind,
                    iteration=iterations,
                    detail=detail,
                    usage=spend,
                    content=content,
                    usage_reported=reported,
                )
            )

    while True:
        if budget.max_iterations is not None and iterations >= budget.max_iterations:
            reason = (
                f"Stopped after {iterations} iterations, the limit for this stage. "
                "The stage was not finished."
            )
            await emit("end", reason)
            return LoopOutcome(
                status="iterations_exhausted",
                usage=usage,
                usage_known=usage_known,
                iterations=iterations,
                reason=reason,
            )

        # Checked BEFORE the call: a budget that only notices a breach after
        # paying for it is a report, not a rail. Skipped entirely when the
        # provider reports no usage — enforcing a token limit on numbers we do
        # not have would stop runs at an arbitrary point (CR-002 delta I) —
        # and when no budget is set (None: no limit).
        if (
            budget.stage_token_budget is not None
            and usage_known
            and usage.total >= budget.stage_token_budget
        ):
            reason = (
                f"Stopped after spending {usage.total} tokens, reaching the "
                f"{budget.stage_token_budget}-token budget for this stage."
            )
            await emit("end", reason)
            return LoopOutcome(
                status="budget_exhausted",
                usage=usage,
                usage_known=usage_known,
                iterations=iterations,
                reason=reason,
            )

        iterations += 1
        await emit("iteration", f"calling {adapter.label}")
        response = await adapter.complete(messages, toolset.specs())
        usage = usage + response.usage
        usage_known = usage_known and response.usage_reported
        messages.append(response.message)
        await emit(
            "iteration",
            f"{adapter.label} replied",
            response.usage,
            content=response.message.content,
            reported=response.usage_reported,
        )

        if not response.message.tool_calls:
            if text_ends_loop:
                await emit("end", "turn finished")
                return LoopOutcome(
                    status="finished",
                    report=response.message.content,
                    usage=usage,
                    usage_known=usage_known,
                    iterations=iterations,
                )
            await emit("nudge", "reply carried no tool call")
            messages.append(Message(role="user", content=NUDGE))
            continue

        calls = response.message.tool_calls
        for index, call in enumerate(calls):
            await emit("tool_call", redact(f"{call.name} {call.arguments[:200]}"))
            result = await toolset.dispatch(call)
            content = redact(result.content)
            messages.append(Message(role="tool", tool_call_id=call.id, content=content))
            await emit(
                "tool_result",
                f"{call.name}: {'error' if result.is_error else 'ok'} — {content[:200]}",
            )

            if result.terminal is not None:
                # CR-002 delta J: a terminal tool ends the batch. Dispatching
                # the rest would let a finished stage keep writing files.
                skipped = [other.name for other in calls[index + 1 :]]
                if skipped:
                    await emit("tool_result", f"not run after {call.name}: {', '.join(skipped)}")
                status: LoopStatus = "finished" if result.terminal == "finish" else "failed"
                await emit("end", f"stage {status}")
                return LoopOutcome(
                    status=status,
                    outputs=result.outputs,
                    report=result.report,
                    usage=usage,
                    usage_known=usage_known,
                    iterations=iterations,
                    reason=None if status == "finished" else (result.report or content),
                )
