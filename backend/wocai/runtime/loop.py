from __future__ import annotations

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Awaitable, Literal

from pydantic import BaseModel, Field

from wocai.models.types import Message, ModelAdapter, Usage
from wocai.runtime.masking import (
    FLAT_TRIGGER_TOKENS,
    Clearing,
    MaskingSettings,
    MaskState,
    StubKind,
    build_request_view,
    describe,
)
from wocai.runtime.tools import ScriptStreams, Toolset
from wocai.store.runstate import Budget  # re-exported: `run_loop`'s signature uses it,
# and `from wocai.runtime.loop import Budget` keeps working for every caller.

LoopStatus = Literal[
    "finished", "failed", "budget_exhausted", "iterations_exhausted", "model_error"
]

CUT_NOTICE = (
    "Your last reply was cut at the output limit. Continue from where it "
    "stopped, in shorter steps: one tool call or a short answer at a time."
)

NUDGE = (
    "You answered with words but called no tool. Nothing happens in this stage "
    "except through tools. Call the tool you need, or finish_stage if the work "
    "is done, or fail_stage if you genuinely cannot continue."
)


def _provider_stop(finish_reason: str | None, label: str, context_window: int | None) -> str | None:
    """The reason a stage or a turn ends at once because of the provider's
    `finish_reason`, or None (SPEC §5, CR-014)."""
    if finish_reason == "sensitive":
        return (
            "The provider stopped the model's reply because of its content rules "
            f"(model '{label}')."
        )
    if finish_reason == "model_context_window_exceeded":
        window = (
            f"context_window {context_window}"
            if context_window is not None
            else "no context_window is set"
        )
        return (
            f"The request is larger than the context of model '{label}' ({window}). "
            "Lower the Masking trigger in Settings, or set the model's context_window."
        )
    return None


class LoopEvent(BaseModel):
    kind: Literal["iteration", "tool_call", "tool_result", "nudge", "cut", "end", "mask"]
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
    cache_reported: bool = False
    """True on a "replied" event when the provider sent a cached-tokens
    field, so an observer can tell "0 cached" from "not reported"."""
    mask: Clearing | None = None
    """On a "mask" event only: the clearing made before this iteration's
    model call (Phase 8D)."""
    streams: ScriptStreams | None = None
    """On a "tool_result" event of a call that ran a script only (Phase 9,
    R4): the two streams of the script, redacted by this loop, for run.log.
    The model never gets them. The Assistant's observer does not use them."""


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
    masking: MaskingSettings | None = None,
    trigger_tokens: int = FLAT_TRIGGER_TOKENS,
    clearable: Mapping[str, StubKind] = MappingProxyType({}),
    context_window: int | None = None,
    send_reasoning: bool = False,
) -> LoopOutcome:
    """The shared engine (SPEC §5, §6). One model call is one iteration.

    Knows nothing about runs, stores, reports or the canvas — it takes a
    conversation and a toolset and returns what happened. That is what lets
    Phase 3's Assistant run this same function with a completely different
    toolset, rather than forking a second engine that drifts.

    `messages` is mutated in place: the caller owns the conversation and may
    want it after a failure. A ModelError propagates untouched — infrastructure
    breakage is a run-level decision (SPEC §5), not this function's.

    `redact` is applied everywhere a configured key could otherwise sit in
    something a model reads again or a human reads later (Phase 8B, fix
    round 1): once, at the start, over every seeded message's content (the
    stage context — soul.md, rules.md, an Assistant system prompt — can hold
    a key a human pasted into a project file); to the model's own reply text
    and to every one of its tool calls' arguments, before either is appended
    to `messages` or handed to `toolset.dispatch`; and to a tool result's
    content, report and script streams, before any of them reaches
    `messages`, the returned `LoopOutcome.report`/`reason`, or an emitted
    line or event. Nothing this function hands back to the model, to
    `messages`, or to an observer skips it.

    `text_ends_loop` is the one place agents and the Assistant differ inside
    the engine. A stage ends through finish_stage or fail_stage, so a reply
    with no tool call is a mistake and is nudged. An Assistant turn has no
    terminal tool — it is done when it talks to the user — so with the flag
    set, a reply with no tool call ends the loop as `finished` with the
    reply text as the report (CR-003 delta 4).

    `masking` (Phase 8D): with settings, each model call sends the view
    `build_request_view` makes, not `messages`. The seeded messages (the
    head) are never cleared; `clearable` names the tools whose old results
    may be; `trigger_tokens` is the request size that starts a clearing. A
    clearing is a "mask" event. `messages` itself is never changed by
    masking: the caller keeps every original result. The settings stay the
    same for the whole call, as the one MaskState requires. None: every call
    sends the full list.

    A reply with `finish_reason == "length"` is asked to continue once; a
    second one in a row ends the loop as `model_error`. A reply that the
    provider stopped for its content rules (`sensitive`), and a request larger
    than the model's context (`model_context_window_exceeded`), end the loop
    at once as `model_error` (CR-014). `context_window` is the entry's value
    (None: not set); it only goes into the text of the second reason.

    The model's reasoning (`Message.reasoning`) is redacted like the reply
    text before the message is appended. It stays in `messages` and nowhere
    else: no event carries it. `send_reasoning` says whether the adapter
    sends it back; it only changes the masking size estimate. Both
    `context_window` and `send_reasoning` come from the model entry, as
    `trigger_tokens` does.
    """
    usage = Usage()
    usage_known = True
    iterations = 0
    # Cut replies since the last complete one (SPEC §5): the second ends the loop.
    cuts_in_a_row = 0
    # The masking inputs of the next call (Phase 8D). `sent_upto`: the
    # length of the view the previous call sent (0 before the first call).
    # `last_prompt_tokens`: the prompt tokens the provider reported for that
    # call, or 0 when it reported no usage.
    mask_state = MaskState()
    sent_upto = 0
    last_prompt_tokens = 0

    # A stage's or a turn's seeded context (soul.md, rules.md, an Assistant
    # system prompt) is a project file a human can edit — the one path a key
    # could enter the conversation before the loop ever calls a tool. Done
    # once, here, rather than on every later call: nothing appended after
    # this point is seeded, it is produced (and redacted) by this loop.
    for index, seeded in enumerate(messages):
        if isinstance(seeded.content, str):
            messages[index] = seeded.model_copy(update={"content": redact(seeded.content)})
    head = len(messages)

    async def emit(
        kind: str,
        detail: str,
        spend: Usage | None = None,
        content: str | None = None,
        reported: bool = True,
        cache_reported: bool = False,
        mask: Clearing | None = None,
        streams: ScriptStreams | None = None,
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
                    cache_reported=cache_reported,
                    mask=mask,
                    streams=streams,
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
        specs = toolset.specs()
        if masking is None:
            view = list(messages)
        else:
            view, mask_state, clearing = build_request_view(
                messages,
                mask_state,
                masking,
                head=head,
                tools=specs,
                last_prompt_tokens=last_prompt_tokens,
                sent_upto=sent_upto,
                trigger=trigger_tokens,
                clearable=clearable,
                send_reasoning=send_reasoning,
            )
            if clearing is not None:
                await emit(
                    "mask",
                    describe(clearing.count, clearing.estimated_tokens),
                    mask=clearing,
                )
        response = await adapter.complete(view, specs)
        sent_upto = len(view)
        last_prompt_tokens = response.usage.prompt_tokens if response.usage_reported else 0
        usage = usage + response.usage
        usage_known = usage_known and response.usage_reported
        # The model's own words are read again on every later call in this
        # same conversation (F1, fix round 1): a key that reached it once —
        # through a seeded file, a script's output, anything — must not be
        # replayed forever. Redacted before it is appended, and before a
        # tool call's arguments are dispatched, not after.
        raw_content = response.message.content
        raw_reasoning = response.message.reasoning
        message = response.message.model_copy(
            update={
                "content": redact(raw_content) if raw_content is not None else None,
                "reasoning": redact(raw_reasoning) if raw_reasoning is not None else None,
                "tool_calls": [
                    call.model_copy(update={"arguments": redact(call.arguments)})
                    for call in response.message.tool_calls
                ],
            }
        )
        stopped = _provider_stop(response.finish_reason, adapter.label, context_window)
        if stopped is not None:
            # Nothing of this reply stays in the conversation or is shown as
            # a reply: the spend is counted, the cause is named (SPEC §5).
            await emit(
                "iteration",
                f"{adapter.label} replied",
                response.usage,
                reported=response.usage_reported,
                cache_reported=response.cache_reported,
            )
            await emit("end", stopped)
            return LoopOutcome(
                status="model_error",
                usage=usage,
                usage_known=usage_known,
                iterations=iterations,
                reason=stopped,
            )
        cut = response.finish_reason == "length"
        if cut:
            # A reply cut at the output limit is never a final answer, and its
            # tool calls are never run: their arguments can be cut too (SPEC
            # §5, CR-013). Only its words stay in the conversation. The API
            # needs a result for every tool call it is shown, so a cut reply
            # keeps none, and a cut reply with no words keeps no message.
            if message.content:
                messages.append(
                    Message(role="assistant", content=message.content, reasoning=message.reasoning)
                )
        else:
            messages.append(message)
        await emit(
            "iteration",
            f"{adapter.label} replied",
            response.usage,
            content=message.content,
            reported=response.usage_reported,
            cache_reported=response.cache_reported,
        )

        if cut:
            cuts_in_a_row += 1
            skipped = len(message.tool_calls)
            limit = adapter.max_tokens
            await emit(
                "cut",
                "reply cut at "
                + (
                    f"{limit} tokens, the output limit of {adapter.label}"
                    if limit is not None
                    else f"the output limit of {adapter.label}"
                )
                + (f"; {skipped} tool call(s) not run" if skipped else ""),
            )
            if cuts_in_a_row >= 2:
                reason = (
                    "The model's reply was cut at its output limit two times in a row "
                    f"(model '{adapter.label}'"
                    + (f", max_tokens {limit}" if limit is not None else "")
                    + "). Raise max_tokens for this model in "
                    "Settings → Models, or ask for smaller steps."
                )
                await emit("end", reason)
                return LoopOutcome(
                    status="model_error",
                    usage=usage,
                    usage_known=usage_known,
                    iterations=iterations,
                    reason=reason,
                )
            messages.append(Message(role="user", content=CUT_NOTICE))
            continue
        cuts_in_a_row = 0

        if not message.tool_calls:
            if text_ends_loop:
                await emit("end", "turn finished")
                return LoopOutcome(
                    status="finished",
                    report=message.content,
                    usage=usage,
                    usage_known=usage_known,
                    iterations=iterations,
                )
            await emit("nudge", "reply carried no tool call")
            messages.append(Message(role="user", content=NUDGE))
            continue

        calls = message.tool_calls
        for index, call in enumerate(calls):
            await emit("tool_call", redact(f"{call.name} {call.arguments[:200]}"))
            result = await toolset.dispatch(call)
            content = redact(result.content)
            report = redact(result.report) if result.report is not None else None
            messages.append(Message(role="tool", tool_call_id=call.id, content=content))
            await emit(
                "tool_result",
                f"{call.name}: {'error' if result.is_error else 'ok'} — {content[:200]}",
                # Redacted here too: an observer gets nothing that this
                # function did not redact, whatever the toolset did.
                streams=result.streams.redacted(redact) if result.streams is not None else None,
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
                    report=report,
                    usage=usage,
                    usage_known=usage_known,
                    iterations=iterations,
                    reason=None if status == "finished" else (report or content),
                )
