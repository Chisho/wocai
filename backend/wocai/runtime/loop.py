from __future__ import annotations

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Awaitable, Literal

from pydantic import BaseModel, Field

from wocai.models.types import ChatResponse, Message, ModelAdapter, ModelError, Usage, stop_reason
from wocai.runtime.compaction import (
    CompactionRecord,
    CompactionSettings,
    CompactionTrigger,
    CompactState,
    Span,
    advance,
    compose_view,
    counted,
    describe_compaction,
    end_reason,
    plan_span,
    request_size,
    should_compact,
    span_tokens,
    summary_chars,
    summary_failure,
    summary_request,
)
from wocai.runtime.masking import (
    FLAT_TRIGGER_TOKENS,
    Clearing,
    MaskingSettings,
    MaskState,
    StubKind,
    build_request_view,
    describe,
)
from wocai.runtime.tools import Toolset
from wocai.tooltypes import ScriptStreams


class Budget(BaseModel):
    """The two rails of the loop, for an Assistant turn: `None` is "no
    limit", and the loop does not check that rail."""

    max_iterations: int | None
    stage_token_budget: int | None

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


class LoopEvent(BaseModel):
    kind: Literal["iteration", "tool_call", "tool_result", "nudge", "cut", "end", "mask", "compact"]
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
    compaction: CompactionRecord | None = None
    """On a "compact" event only: the numbers and the outcome of the summary
    call (Pass 7)."""
    summary: str | None = None
    """On a "compact" event only: the redacted summary text, for the log. Never
    on a step, never in a record."""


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
    compaction: CompactionSettings | None = None,
    compaction_trigger: int | None = None,
    unit: Literal["stage", "turn"] = "stage",
) -> LoopOutcome:
    """The shared engine (SPEC §5, §6). One model call is one iteration.

    Knows nothing about runs, stores, reports or the canvas — it takes a
    conversation and a toolset and returns what happened. That is what lets
    Phase 3's Assistant run this same function with a completely different
    toolset, rather than forking a second engine that drifts.

    `messages` is mutated in place: the caller owns the conversation and may
    want it after a failure. A ModelError of a main call propagates untouched
    — infrastructure breakage is a run-level decision (SPEC §5), not this
    function's. A ModelError of a summary call (below) is a failed
    compaction, not a failed loop.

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
    provider stopped for its content rules (`sensitive`) ends the loop at
    once as `model_error` (CR-014). So does a request larger than the
    model's context (`model_context_window_exceeded`), unless compaction is
    on (below). `context_window` is the entry's value (None: not set); it
    only goes into the text of the reasons of a request that is too large.

    The model's reasoning (`Message.reasoning`) is redacted like the reply
    text before the message is appended. It stays in `messages` and nowhere
    else: no event carries it. `adapter.send_reasoning` says whether the
    adapter sends it back; it only changes the masking size estimate.
    `context_window` comes from
    the model entry, as `trigger_tokens` does.

    `compaction` (Pass 7): with settings that are enabled, the request can
    also replace its older part with a summary that the model writes. In
    each iteration: the iteration and budget checks; masking; the view
    composed with the current compaction (the head, the summary message, the
    tail from the cut); then, when the estimate of that request is above
    `compaction_trigger`, the cap is not reached and a large enough span of
    whole steps exists, one summary call (`_summarize`), a "compact" event,
    and the view composed again; after a summary call, the budget check
    again; then the main call. The summary request is separate: its own
    system prompt, the rendered span and no tools. A summary call is not an
    iteration, but its tokens count in the budget. A failed summary does not
    end the loop: the main call goes on with the request as it was.
    `messages` is never changed by compaction, as by masking: the request is
    a view. `compaction_trigger` None (the model entry sets no window): no
    proactive compaction.

    The reactive path (design §1.2, plan P1): when the provider refuses a
    request as larger than the context, compaction makes one forced summary
    call in that same iteration, with only the last step kept, and the next
    iteration makes the main call again. The refused reply is not stored;
    its usage counts. The loop ends as `model_error` instead, with a named
    reason, when (in this order) the refusal comes again with no other
    reply after a forced compaction, the cap is reached, the budget is used
    up (then `budget_exhausted`), there is no earlier step to summarize, or
    the forced summary fails. With compaction off, the refusal ends the loop
    at once and its advice also names the Compaction switch. One iteration
    can hold two "compact" events: a proactive one before the main call,
    then a forced one after the provider refused that call.

    `compaction` None: no compaction, and every request is the one that
    masking alone makes; a refusal ends the loop at once with the
    `stop_reason` text, which gives no Compaction advice. `unit` names a
    stage or an Assistant turn in the end reasons of compaction.
    """
    usage = Usage()
    usage_known = True
    iterations = 0
    # Cut replies since the last complete one (SPEC §5): the second ends the loop.
    cuts_in_a_row = 0
    # The masking inputs of the next call (Phase 8D). `sent_upto`: the
    # number of STORED messages when the previous main call was made (0
    # before the first call), not the length of its view, which a
    # compaction makes shorter (Pass 7, design §4.3). `last_prompt_tokens`:
    # the prompt tokens the provider reported for that call; 0 when it
    # reported no usage, and 0 after a done forced compaction (P2: the next
    # iteration then estimates the whole new request).
    mask_state = MaskState()
    sent_upto = 0
    last_prompt_tokens = 0
    # The compactions of this attempt or turn (Pass 7): the cut, the summary
    # and the count of summary calls, in stored indices as in MaskState.
    compact_state = CompactState()
    # True from a done forced compaction until the next reply that
    # `stop_reason` does not stop: a refusal then is a refusal "again".
    refused_unanswered = False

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
        compaction: CompactionRecord | None = None,
        summary: str | None = None,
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
                    compaction=compaction,
                    summary=summary,
                )
            )

    def _over_budget() -> bool:
        # Skipped entirely when the provider reports no usage — enforcing a
        # token limit on numbers we do not have would stop runs at an
        # arbitrary point (CR-002 delta I) — and when no budget is set
        # (None: no limit).
        return (
            budget.stage_token_budget is not None
            and usage_known
            and usage.total >= budget.stage_token_budget
        )

    async def _budget_end(done: int) -> LoopOutcome:
        reason = (
            f"Stopped after spending {usage.total} tokens, reaching the "
            f"{budget.stage_token_budget}-token budget for this stage."
        )
        await emit("end", reason)
        return LoopOutcome(
            status="budget_exhausted",
            usage=usage,
            usage_known=usage_known,
            iterations=done,
            reason=reason,
        )

    async def _compact(
        view: list[Message], span: Span, trigger: CompactionTrigger
    ) -> CompactionRecord:
        # One summary call, on either path: the new state, the spend for
        # the budget rail, and the "compact" event.
        nonlocal compact_state, usage, usage_known
        compact_state, record, summarized, text = await _summarize(
            adapter=adapter,
            view=view,
            state=compact_state,
            span=span,
            trigger=trigger,
            iteration=iterations,
            redact=redact,
            send_reasoning=adapter.send_reasoning,
        )
        if summarized is not None:
            # The loop's own total, for the budget rail only. The observers
            # sum the spend from the "compact" event (one accumulator,
            # BUG-012).
            usage = usage + summarized.usage
            usage_known = usage_known and summarized.usage_reported
        await emit(
            "compact",
            describe_compaction(record.messages, record.summary_tokens, record.failure),
            record.usage if summarized is not None else None,
            reported=record.usage_reported,
            cache_reported=record.cache_reported,
            compaction=record,
            summary=text,
        )
        return record

    def _ending(
        case: Literal["cap", "again", "failed", "nothing"],
        *,
        calls: int = 0,
        failure: str | None = None,
    ) -> str:
        return end_reason(
            case,
            label=adapter.label,
            context_window=context_window,
            unit=unit,
            calls=calls,
            failure=failure,
        )

    def _at_iteration_limit() -> bool:
        return budget.max_iterations is not None and iterations >= budget.max_iterations

    async def _iterations_end() -> LoopOutcome:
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

    while True:
        if _at_iteration_limit():
            return await _iterations_end()

        # Checked BEFORE the call: a budget that only notices a breach after
        # paying for it is a report, not a rail.
        if _over_budget():
            return await _budget_end(iterations)

        iterations += 1
        await emit("iteration", f"calling {adapter.label}")
        specs = toolset.specs()
        # `masked` keeps the stored indices (only stubs differ); `view` is
        # the request: `masked` composed with the current compaction.
        clearing: Clearing | None = None
        if masking is None:
            masked = list(messages)
        else:
            masked, mask_state, clearing = build_request_view(
                messages,
                mask_state,
                masking,
                head=head,
                tools=specs,
                last_prompt_tokens=last_prompt_tokens,
                sent_upto=sent_upto,
                trigger=trigger_tokens,
                clearable=clearable,
                send_reasoning=adapter.send_reasoning,
                cut=compact_state.cut,
                summary_chars=summary_chars(compact_state),
            )
            if clearing is not None:
                await emit(
                    "mask",
                    describe(clearing.count, clearing.estimated_tokens),
                    mask=clearing,
                )
        view = compose_view(masked, compact_state, head=head)

        # Mask first, then compact (design §5): a summary call only when the
        # masked request is still above the compaction trigger.
        span = (
            plan_span(messages, compact_state, head=head, keep=compaction.keep_recent)
            if compaction is not None and compaction.enabled
            else None
        )
        if compaction is not None and span is not None:
            size = request_size(
                masked,
                specs,
                head=head,
                state=compact_state,
                last_prompt_tokens=last_prompt_tokens,
                sent_upto=sent_upto,
                saving=clearing.estimated_tokens if clearing is not None else 0,
                send_reasoning=adapter.send_reasoning,
            )
            replaced = span_tokens(
                masked, compact_state, span, send_reasoning=adapter.send_reasoning
            )
            if should_compact(
                size=size,
                trigger=compaction_trigger,
                span_tokens=replaced,
                state=compact_state,
                settings=compaction,
            ):
                record = await _compact(masked, span, "estimate")
                # No `last_prompt_tokens = 0` here: the main call below sets
                # it before any estimate reads it again.
                if record.outcome == "done":
                    view = compose_view(masked, compact_state, head=head)
                # The summary call spent tokens that the check at the top
                # did not see (C10). This iteration then made no main call,
                # so it is not counted.
                if _over_budget():
                    return await _budget_end(iterations - 1)

        response = await adapter.complete(view, specs)
        sent_upto = len(messages)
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
        stopped = stop_reason(
            response.finish_reason,
            adapter.label,
            context_window,
            compaction_off=compaction is not None and not compaction.enabled,
        )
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
            if (
                response.finish_reason == "model_context_window_exceeded"
                and compaction is not None
                and compaction.enabled
            ):
                # The reactive path (design §1.2, plan P1): one forced
                # compaction in this refused iteration, then the main call
                # again in the next one. The checks come in this order;
                # the first one that holds ends the loop.
                if refused_unanswered:
                    stopped = _ending("again")
                elif compact_state.calls >= compaction.max_per_attempt:
                    stopped = _ending("cap", calls=compact_state.calls)
                elif _over_budget():
                    # This iteration made its main call, so it is counted.
                    return await _budget_end(iterations)
                elif _at_iteration_limit():
                    # No later call would use a summary: do not pay for one.
                    return await _iterations_end()
                else:
                    # keep 1: only the last step stays as it is.
                    forced = plan_span(messages, compact_state, head=head, keep=1)
                    if forced is None:
                        stopped = _ending("nothing")
                    else:
                        record = await _compact(masked, forced, "provider")
                        if record.outcome == "done":
                            # P2: the refused call's count is of the request
                            # before the compaction. Kept, it would start a
                            # second compaction at once; with 0, the next
                            # estimate is of the whole new request.
                            last_prompt_tokens = 0
                            refused_unanswered = True
                            continue
                        stopped = _ending("failed", failure=record.failure)
            await emit("end", stopped)
            return LoopOutcome(
                status="model_error",
                usage=usage,
                usage_known=usage_known,
                iterations=iterations,
                reason=stopped,
            )
        # A reply that the provider did not stop, a cut one too: a refusal
        # after it is not a refusal "again".
        refused_unanswered = False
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


async def _summarize(
    *,
    adapter: ModelAdapter,
    view: list[Message],
    state: CompactState,
    span: Span,
    trigger: CompactionTrigger,
    iteration: int,
    redact: Callable[[str], str],
    send_reasoning: bool,
) -> tuple[CompactState, CompactionRecord, ChatResponse | None, str | None]:
    """One summary call (Pass 7, design §3): the new state, the record, the
    response (None after a ModelError), and the redacted summary text when
    the compaction is done (else None).

    `view` is the masked view, in stored indices. The request is
    `summary_request`, sent with no tools. Only a ModelError is caught, as
    the failure `model_error:<kind>`; its message is not kept, because it
    can quote the provider's body. A cancel, and any other exception, goes
    to the caller. The content is redacted before it is checked, kept or
    returned; the reply's reasoning and tool calls are dropped, also from
    the response that is returned. Each call counts toward the cap, done or
    failed (C6)."""
    replaced = span_tokens(view, state, span, send_reasoning=send_reasoning)
    count = span.end - span.start
    try:
        response = await adapter.complete(summary_request(view, state, span), [])
    except ModelError as error:
        record = CompactionRecord(
            iteration=iteration,
            trigger=trigger,
            messages=count,
            span_tokens=replaced,
            summary_tokens=0,
            usage=Usage(),
            usage_reported=False,
            outcome="failed",
            failure=f"model_error:{error.kind}",
        )
        return counted(state), record, None, None
    raw = response.message.content
    content = redact(raw) if raw is not None else None
    # The reasoning is never kept (CR-014) and a summary runs no tool.
    response = response.model_copy(
        update={"message": Message(role="assistant", content=content)}
    )
    failure = summary_failure(
        finish_reason=response.finish_reason, content=content, span_tokens=replaced
    )
    record = CompactionRecord(
        iteration=iteration,
        trigger=trigger,
        messages=count,
        span_tokens=replaced,
        summary_tokens=len(content or "") // 4,
        usage=response.usage,
        usage_reported=response.usage_reported,
        cache_reported=response.cache_reported,
        outcome="failed" if failure is not None else "done",
        failure=failure,
    )
    if failure is not None or content is None:
        return counted(state), record, response, None
    return advance(state, span, content), record, response, content
