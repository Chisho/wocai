"""Context compaction in the loop (Pass 7, Tasks 5 and 6): the proactive
path, the summary call, and the reactive path (a provider refusal, the cap
and the end reasons), under the fake LLM. No test here spends a token.

The main scenario: `SizedToolset` gives 6,000-character results, and each
`read_file` call has 34 characters of name and arguments, so each step adds
6,034 characters (1,508 tokens). The head is 45 characters. The replies are
`metered`: each reports chars ÷ 4 of the request it got. The loop's estimate
at iteration k is the count reported for call k - 1 plus the step added
since: 13,587 + 1,508 = 15,095 at iteration 11, and 15,096 + 1,508 = 16,604
at iteration 12, above the 16,000-token trigger. So with `keep_recent` 2 the
compaction comes before the main call of iteration 12: the span is the
stored indices 2–19 (18 messages, nine steps, 13,576 tokens), and the tail
is 20–23 (the last two steps).
"""

from __future__ import annotations

import asyncio

import pytest

from tests.fake_llm import (
    ScriptedModel,
    batch,
    boom,
    cut,
    finish,
    reasoned,
    say,
    stopped,
    summary,
    tool,
)
from tests.loop_helpers import SizedToolset, assert_paired, canonical, metered, seeded
from wocai.models.types import Message, ModelError, Usage, stop_reason
from wocai.runtime.compaction import (
    SUMMARY_FRAME,
    SUMMARY_PROMPT,
    CompactionSettings,
    compaction_trigger,
    end_reason,
)
from wocai.runtime.loop import Budget, LoopEvent, run_loop
from wocai.runtime.masking import MaskingSettings, estimate, message_chars, trigger_tokens
from wocai.runtime.tools import CLEARABLE

HEAD = 2
TRIGGER = 16_000
STEP_CHARS = 6_034
STUB_OPENING = "[Old tool result cleared:"
TEXT = "## Task state\nTen files were read.\n## Open steps\nRead the rest."
FIRST = "## Task state\nThe first nine files were read."
SECOND = "## Task state\nThe first eighteen files were read."
KEY = "sk-compaction-leak-0123456789"
MARK = "REASONING-MARK-7f3a"


def settings(**overrides) -> CompactionSettings:
    values = {"enabled": True, "trigger_ratio": 0.8, "keep_recent": 2, "max_per_attempt": 3}
    values.update(overrides)
    return CompactionSettings(**values)


def masking(**overrides) -> MaskingSettings:
    values = {"enabled": True, "trigger_ratio": 0.9, "keep_recent": 1, "min_clear_tokens": 1_000}
    values.update(overrides)
    return MaskingSettings(**values)


def reads(count: int) -> list:
    """`count` metered read_file calls, then a metered finish."""
    replies = [metered(tool("read_file", path=f"notes/f{n:02d}.txt")) for n in range(count)]
    return [*replies, metered(finish([], "Done."))]


def frame(text: str) -> Message:
    return Message(role="user", content=f"{SUMMARY_FRAME}\n\n{text}")


async def _run(
    model,
    *,
    compaction: CompactionSettings | None = None,
    trigger: int | None = TRIGGER,
    mask: MaskingSettings | None = None,
    mask_trigger: int = 100_000,
    clearable=CLEARABLE,
    budget: Budget | None = None,
    toolset=None,
    redact=None,
    context_window: int | None = None,
    unit="stage",
    text_ends_loop: bool = False,
):
    events: list[LoopEvent] = []

    async def observe(event: LoopEvent) -> None:
        events.append(event)

    messages = seeded()
    outcome = await run_loop(
        adapter=model,
        messages=messages,
        toolset=toolset or SizedToolset(),
        redact=redact or (lambda text: text),
        budget=budget or Budget(max_iterations=None, stage_token_budget=None),
        observer=observe,
        masking=mask,
        trigger_tokens=mask_trigger,
        clearable=clearable,
        compaction=compaction,
        compaction_trigger=trigger,
        context_window=context_window,
        unit=unit,
        text_ends_loop=text_ends_loop,
    )
    return outcome, events, messages


def compacts(events: list[LoopEvent]) -> list[LoopEvent]:
    return [e for e in events if e.kind == "compact"]


def total(usages: list[Usage]) -> Usage:
    result = Usage()
    for usage in usages:
        result = result + usage
    return result


def stored_index(position: int, cut: int) -> int:
    """The stored index of the message at `position` of a request composed
    with a summary: the head, the frame, then the messages from `cut`."""
    assert position > HEAD
    return cut + position - HEAD - 1


# -- one compaction ---------------------------------------------------


async def test_a_long_stage_compacts_once_and_sends_head_frame_and_tail():
    model = ScriptedModel(reads(15), summaries=[summary(TEXT)])
    outcome, events, messages = await _run(model, compaction=settings())

    # The numbers of the module docstring.
    assert message_chars(messages[:HEAD], False) == 45
    assert message_chars(messages[2:4], False) == STEP_CHARS
    assert message_chars(model.calls[9], False) // 4 + 1_508 == 15_095  # iteration 11
    assert message_chars(model.calls[10], False) // 4 + 1_508 == 16_604  # iteration 12

    assert len(model.summary_calls) == 1 and model.summary_tools == [[]]
    assert model.summary_calls[0][0].content == SUMMARY_PROMPT
    assert [m.role for m in model.summary_calls[0]] == ["system", "user"]
    request = model.calls[11]  # iteration 12
    assert [canonical(m) for m in request] == [
        canonical(m) for m in messages[:2] + [frame(TEXT)] + messages[20:24]
    ]
    assert not any(SUMMARY_FRAME in (m.content or "") for m in messages)  # the stored list did not change
    assert len(messages) == 2 + 16 * 2 and all(m.role != "user" for m in messages[2:])
    # Each later request is the head, the frame and the stored messages from the cut.
    for request in model.calls[11:]:
        assert [canonical(m) for m in request] == [
            canonical(m) for m in messages[:2] + [frame(TEXT)] + messages[20 : 20 + len(request) - 3]
        ]

    summary_usage = Usage(prompt_tokens=10, completion_tokens=5)
    main_usages = [
        Usage(prompt_tokens=message_chars(call, False) // 4, completion_tokens=5) for call in model.calls
    ]
    assert outcome.status == "finished"
    assert outcome.iterations == 16 and len(model.calls) == 16
    assert outcome.usage == total([*main_usages, summary_usage])
    assert outcome.usage_known is True

    (event,) = compacts(events)
    assert (event.iteration, event.compaction.messages, event.compaction.trigger,
            event.compaction.outcome) == (12, 18, "estimate", "done")
    assert event.compaction.span_tokens == 9 * STEP_CHARS // 4 == 13_576
    assert event.compaction.summary_tokens == len(TEXT) // 4
    assert event.compaction.failure is None
    assert event.compaction.usage == summary_usage and event.usage == summary_usage
    assert event.compaction.usage_reported is True and event.usage_reported is True
    assert event.detail == f"18 messages → summary of about {len(TEXT) // 4} tokens"
    assert event.summary == TEXT

    # The order in iteration 12: the start, the compaction, then the main call.
    at_12 = [(e.kind, e.detail) for e in events if e.iteration == 12]
    assert at_12[:3] == [
        ("iteration", "calling fake"),
        ("compact", event.detail),
        ("iteration", "fake replied"),
    ]


async def test_the_summary_request_renders_the_span():
    model = ScriptedModel(reads(15), summaries=[summary(TEXT)])
    await _run(model, compaction=settings())

    body = model.summary_calls[0][1].content
    assert body.startswith("Messages to summarize:\ncall read_file ")
    assert "Earlier summary:" not in body
    assert body.count("call read_file ") == 9 and body.count("result read_file: ") == 9


# -- failures ---------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "code", "words"),
    [
        (boom(), "model_error:unreachable", "the summary call failed (unreachable)"),
        (cut(summary("x")), "cut", "the summary was cut at the output limit"),
        (summary("   "), "empty", "the summary was empty"),
        (
            summary("x" * 60_000),
            "too_long",
            "the summary was longer than half of the messages that it replaces",
        ),
    ],
)
async def test_a_failing_summary_is_recorded_and_the_stage_goes_on(reply, code, words):
    model = ScriptedModel(reads(15), summaries=[reply])
    outcome, events, messages = await _run(model, compaction=settings(max_per_attempt=1))

    (event,) = compacts(events)
    assert outcome.status == "finished" and event.compaction.failure == code
    assert event.compaction.outcome == "failed" and event.iteration == 12
    assert event.detail == f"18 messages → compaction failed: {words}"
    assert event.summary is None
    assert not any(SUMMARY_FRAME in (m.content or "") for r in model.calls for m in r)
    # The text was not used: each request is the full stored prefix.
    for request in model.calls:
        assert [canonical(m) for m in request] == [canonical(m) for m in messages[: len(request)]]
    if code.startswith("model_error:"):
        # No reply, so no spend: the record says it is not known, and the
        # loop's own total does not change.
        assert event.usage is None
        assert event.compaction.usage == Usage() and event.compaction.usage_reported is False
        assert outcome.usage_known is True
        assert "provider is down" not in repr(events)
    else:
        assert event.usage == Usage(prompt_tokens=10, completion_tokens=5)


async def test_the_cap_stops_proactive_compaction():
    """Two failed summaries reach the cap of 2: from iteration 14 on the
    request is still above the trigger, and no summary request is made."""
    model = ScriptedModel(reads(15), summaries=[boom(), summary("   ")])
    outcome, events, _ = await _run(model, compaction=settings(max_per_attempt=2))

    assert outcome.status == "finished"
    assert len(model.summary_calls) == 2
    assert [(e.iteration, e.compaction.failure) for e in compacts(events)] == [
        (12, "model_error:unreachable"),
        (13, "empty"),
    ]


# -- the budget and the iteration rail --------------------------------


async def test_the_budget_is_checked_again_after_a_summary_call():
    """The 11 main calls spend less than the budget, so iteration 12 starts;
    its summary call (1,000 + 5 tokens) takes the total to the budget, so
    the loop ends before the main call of iteration 12."""
    spent = sum((45 + STEP_CHARS * k) // 4 + 5 for k in range(11))
    limit = spent + 1
    model = ScriptedModel(reads(15), summaries=[summary(TEXT, prompt=1_000)])
    outcome, events, _ = await _run(
        model,
        compaction=settings(),
        budget=Budget(max_iterations=None, stage_token_budget=limit),
    )

    assert outcome.status == "budget_exhausted" and len(model.calls) == 11  # no main call 12
    assert len(model.summary_calls) == 1
    assert outcome.usage.total == spent + 1_005
    assert outcome.reason == (
        f"Stopped after spending {spent + 1_005} tokens, reaching the "
        f"{limit}-token budget for this stage."
    )
    # Iteration 12 made no main call: 11 iterations were done.
    assert outcome.iterations == 11
    assert [e.kind for e in events][-2:] == ["compact", "end"]
    assert events[-1].detail == outcome.reason


async def test_a_summary_call_is_not_an_iteration():
    """16 main calls and one summary call: a limit of 16 iterations is not
    reached early."""
    model = ScriptedModel(reads(15), summaries=[summary(TEXT)])
    outcome, events, _ = await _run(
        model,
        compaction=settings(),
        budget=Budget(max_iterations=16, stage_token_budget=None),
    )

    assert outcome.status == "finished"
    assert outcome.iterations == 16 and len(model.calls) == 16 and len(model.summary_calls) == 1
    replied = [e for e in events if e.kind == "iteration" and e.detail == "fake replied"]
    assert [e.iteration for e in replied] == list(range(1, 17))


# -- a second compaction ----------------------------------------------


async def test_a_second_compaction_summarizes_the_first_summary_and_moves_the_cut():
    """After the first compaction (iteration 12, cut 20) the request is the
    head, the frame (341 characters with FIRST) and the tail. It passes the
    trigger again at iteration 21: 15,181 + 1,508 = 16,689. The span is the
    stored indices 20–37 (18 messages) and the earlier frame; the new cut
    is 38."""
    model = ScriptedModel(reads(25), summaries=[summary(FIRST), summary(SECOND)])
    outcome, events, messages = await _run(model, compaction=settings())

    assert outcome.status == "finished" and outcome.iterations == 26
    assert [(e.iteration, e.compaction.messages, e.compaction.outcome) for e in compacts(events)] == [
        (12, 18, "done"),
        (21, 18, "done"),
    ]
    second = compacts(events)[1].compaction
    assert second.span_tokens == (9 * STEP_CHARS + len(frame(FIRST).content)) // 4
    assert model.summary_calls[1][1].content.startswith(
        f"Earlier summary:\n{FIRST}\n\nMessages to summarize:\n"
    )
    assert sum(SUMMARY_FRAME in (m.content or "") for m in model.calls[-1]) == 1
    last = model.calls[-1]
    assert [canonical(m) for m in last] == [
        canonical(m) for m in messages[:2] + [frame(SECOND)] + messages[38 : 38 + len(last) - 3]
    ]


async def test_the_message_wise_prefix_holds_across_a_compaction():
    """Between two compactions each request starts with the request before
    it; at a compaction the first changed message is at the head."""
    model = ScriptedModel(reads(25), summaries=[summary(FIRST), summary(SECOND)])
    outcome, events, _ = await _run(model, compaction=settings())

    compacted_at = {e.iteration for e in compacts(events)}
    assert compacted_at == {12, 21}
    for index in range(1, len(model.calls)):
        before, after = model.calls[index - 1], model.calls[index]
        common = min(len(before), len(after))
        changed = [j for j in range(common) if canonical(before[j]) != canonical(after[j])]
        # model.calls[index] is the request of iteration index + 1.
        if index + 1 in compacted_at:
            assert min(changed) == HEAD
        else:
            assert changed == [] and len(after) > len(before), index + 1
    tools = [repr(offered) for offered in model.tools_offered]
    assert len(set(tools)) == 1


# -- masking and compaction together ----------------------------------


async def test_sent_upto_counts_stored_messages_after_a_compaction():
    """Masking at 20,000 tokens, compaction at 16,000 with a cap of 1. The
    compaction at iteration 12 sets the cut to 20. The composed request
    passes the masking trigger at iteration 24 (19,707 + 1,508 = 21,215). The
    model has then received every stored message before index 46 (the
    stored count at the call of iteration 23), so masking clears each result
    from the cut to there: the 13 results 21, 23, …, 45. A count of the view
    (29 messages) instead of the stored list would clear only 4."""
    model = ScriptedModel(reads(30), summaries=[summary(FIRST)])
    outcome, events, messages = await _run(
        model,
        compaction=settings(max_per_attempt=1),
        mask=masking(),
        mask_trigger=20_000,
    )

    assert outcome.status == "finished"
    assert [e.iteration for e in compacts(events)] == [12]
    clearings = [e for e in events if e.kind == "mask"]
    assert [(e.iteration, e.mask.count) for e in clearings] == [(24, 13)]

    cut = 20
    request = model.calls[23]  # iteration 24
    before = model.calls[22]
    stored_before = cut + len(before) - HEAD - 1
    assert stored_before == 46
    stubbed = {
        stored_index(j, cut)
        for j in range(HEAD + 1, len(request))
        if STUB_OPENING in (request[j].content or "")
    }
    assert stubbed == set(range(21, 46, 2))
    assert all(index < stored_before for index in stubbed)
    assert all(messages[i].role == "tool" for i in stubbed)


async def test_a_provider_with_no_usage_compacts_once_and_masking_counts_the_composed_view():
    """Review Focus 2. No usage block: each estimate is chars ÷ 4 of the
    composed request and the tool specs. One compaction; after it, the
    stored list is far above both triggers, but the composed request is not,
    so there is no second summary and no clearing."""
    replies = [
        tool("read_file", path=f"notes/f{n:02d}.txt").model_copy(
            update={"usage": Usage(), "usage_reported": False}
        )
        for n in range(18)
    ]
    replies.append(finish([], "Done.").model_copy(update={"usage": Usage(), "usage_reported": False}))
    model = ScriptedModel(replies, summaries=[summary(TEXT)])
    outcome, events, messages = await _run(
        model, compaction=settings(), mask=masking(), mask_trigger=20_000
    )

    assert outcome.status == "finished" and outcome.usage_known is False
    assert len(model.summary_calls) == 1
    assert [e.compaction.outcome for e in compacts(events)] == ["done"]
    assert not any(e.kind == "mask" for e in events)
    specs = SizedToolset().specs()
    stored_at_last_call = messages[: len(messages) - 2]
    full = estimate(stored_at_last_call, specs, last_prompt_tokens=0, sent_upto=0)
    assert full > 20_000 > TRIGGER  # a count of the stored list would clear and compact again
    composed = estimate(model.calls[-1], specs, last_prompt_tokens=0, sent_upto=0)
    assert composed < TRIGGER


async def test_a_compaction_trigger_below_the_masking_trigger_runs():
    """An app.json can hold compaction.trigger_ratio below
    masking.trigger_ratio after a load (ruling R1 checks only a save). Then
    compaction can start before masking clears; the loop handles it."""
    window = 32_000
    mask = masking(trigger_ratio=0.9)
    compaction = settings(trigger_ratio=0.5)
    assert trigger_tokens(mask, window) == 28_800
    assert compaction_trigger(compaction, window, None) == 16_000
    model = ScriptedModel(reads(15), summaries=[summary(TEXT)])
    outcome, events, _ = await _run(
        model,
        compaction=compaction,
        trigger=compaction_trigger(compaction, window, None),
        mask=mask,
        mask_trigger=trigger_tokens(mask, window),
    )

    assert outcome.status == "finished"
    assert [e.iteration for e in compacts(events)] == [12]
    assert not any(e.kind == "mask" for e in events)


async def test_a_clearing_and_a_compaction_in_one_iteration_come_in_that_order():
    """Each step runs two scripts and reads one file; only read_file results
    can be cleared. So above 10,000 tokens masking clears one result (about
    1,480 tokens) in each iteration, but each step adds about 4,500, and the
    request still passes the 16,000-token compaction trigger. In each
    iteration with both, the order is the start, the clearing, the
    compaction, then the main call."""
    replies = [
        metered(
            batch(
                ("run_script", {"path": f"a{n:02d}.py"}),
                ("run_script", {"path": f"b{n:02d}.py"}),
                ("read_file", {"path": f"notes/f{n:02d}.txt"}),
            )
        )
        for n in range(12)
    ]
    replies.append(metered(finish([], "Done.")))
    model = ScriptedModel(replies, summaries=[summary(FIRST), summary(SECOND), summary(TEXT)])
    outcome, events, _ = await _run(
        model,
        compaction=settings(),
        mask=masking(),
        mask_trigger=10_000,
        clearable={"read_file": "refetch"},
    )

    assert outcome.status == "finished"
    both = {e.iteration for e in events if e.kind == "mask"} & {
        e.iteration for e in compacts(events)
    }
    assert [(e.iteration, e.compaction.outcome) for e in compacts(events)] == [
        (6, "done"), (9, "done"), (12, "done")
    ]
    assert both == {6, 9, 12}
    for iteration in both:
        kinds = [e.kind for e in events if e.iteration == iteration]
        assert kinds[:4] == ["iteration", "mask", "compact", "iteration"]


# -- the wire ---------------------------------------------------------


def _cut_metered(make):
    inner = metered(make)
    return lambda messages: cut(inner(messages))


def odd_steps(cycles: int) -> list:
    """Odd step shapes, again and again: a parallel batch, a reply with no
    call (a nudge), a cut reply with words (a cut notice), a call, a cut
    reply with no words (only a cut notice), a call. Two cuts are never in
    a row."""
    replies = []
    for n in range(cycles):
        replies += [
            metered(batch(("read_file", {"path": f"a{n}.txt"}), ("read_file", {"path": f"b{n}.txt"}))),
            metered(say("I think about the next file.")),
            _cut_metered(say("I start to wri")),
            metered(tool("read_file", path=f"c{n}.txt")),
            _cut_metered(tool("read_file", path=f"d{n}.txt")),
            metered(tool("read_file", path=f"e{n}.txt")),
        ]
    return [*replies, metered(finish([], "Done."))]


@pytest.mark.parametrize("keep", [1, 2, 4])
async def test_every_request_after_a_compaction_pairs_each_result_with_its_call(keep):
    """Review Focus 1, on the wire: every request the model gets keeps each
    tool result with its call, whatever the step shapes around the cut."""
    model = ScriptedModel(
        odd_steps(10),
        summaries=[summary(FIRST), summary(SECOND), summary(TEXT)],
    )
    outcome, events, _ = await _run(model, compaction=settings(keep_recent=keep))

    assert outcome.status == "finished"
    done = [e for e in compacts(events) if e.compaction.outcome == "done"]
    assert len(done) >= 2
    for request in model.calls:
        assert_paired(request)
    for request in model.summary_calls:
        assert [m.role for m in request] == ["system", "user"]


@pytest.mark.parametrize("compaction", [None, settings(enabled=False)])
async def test_compaction_off_or_absent_sends_no_summary_request(compaction):
    """With no settings, or with compaction off, each request is the full
    stored list, as before compaction. The fake raises on any summary
    request."""
    model = ScriptedModel(reads(15))
    outcome, events, messages = await _run(model, compaction=compaction)

    assert outcome.status == "finished" and outcome.iterations == 16
    assert model.summary_calls == [] and compacts(events) == []
    for request in model.calls:
        assert [canonical(m) for m in request] == [canonical(m) for m in messages[: len(request)]]


# -- secrets and reasoning --------------------------------------------


async def test_a_key_never_reaches_the_summary_request_and_a_key_in_the_summary_is_redacted_in_the_view():
    """The results hold a key; the loop redacts each one before it stores
    it, so the rendered span has none. The summary reply holds the key too:
    the loop redacts it before it goes into the state, the view and the
    event. (The results are shorter after redaction, so the trigger is
    6,000 tokens here.)"""
    model = ScriptedModel(
        reads(15), summaries=[summary(f"The notes were read. The key is {KEY}.")]
    )
    outcome, events, _ = await _run(
        model,
        compaction=settings(),
        trigger=6_000,
        toolset=SizedToolset(filler=KEY + " "),
        redact=lambda text: text.replace(KEY, "[redacted]"),
    )

    assert outcome.status == "finished"
    (compact_event,) = compacts(events)
    assert compact_event.compaction.outcome == "done"
    assert model.summary_calls and all(
        KEY not in (m.content or "") for r in model.summary_calls for m in r
    )
    assert "[redacted]" in model.summary_calls[0][1].content
    request = model.calls[compact_event.iteration - 1]
    frame_message = request[HEAD]
    assert frame_message.content.startswith(SUMMARY_FRAME)
    assert "[redacted]" in frame_message.content and KEY not in frame_message.content
    assert KEY not in (compact_event.summary or "")
    assert compact_event.summary == "The notes were read. The key is [redacted]."
    assert all(KEY not in (m.content or "") for r in model.calls for m in r)
    assert KEY not in repr(events)


async def test_the_summary_request_carries_no_reasoning_and_the_replys_reasoning_is_dropped():
    replies = [
        metered(reasoned(tool("read_file", path=f"notes/f{n:02d}.txt"), f"reason {n:02d}"))
        for n in range(15)
    ]
    replies.append(metered(finish([], "Done.")))
    model = ScriptedModel(
        replies, send_reasoning=True, summaries=[reasoned(summary(TEXT), MARK)]
    )
    outcome, events, messages = await _run(model, compaction=settings())

    assert outcome.status == "finished"
    (event,) = compacts(events)
    assert event.compaction.outcome == "done"
    assert all(m.role != "assistant" for r in model.summary_calls for m in r)
    assert all(m.reasoning is None for r in model.summary_calls for m in r)
    assert all("reason " not in (m.content or "") for r in model.summary_calls for m in r)
    assert MARK not in repr(events) and MARK not in repr(messages)
    assert all(MARK not in canonical(m) for r in model.calls for m in r)

    cut = HEAD + event.compaction.messages
    request = model.calls[event.iteration - 1]
    tail_assistants = [m for m in request if m.role == "assistant"]
    stored = messages[cut : cut + len(request) - HEAD - 1]
    expected_in_order = [m.reasoning for m in stored if m.role == "assistant"]
    assert expected_in_order and all(r is not None for r in expected_in_order)
    assert [m.reasoning for m in tail_assistants] == expected_in_order


# -- a cancel ---------------------------------------------------------


class HangOnSummary:
    """Plays `script` for the main calls; a summary call never returns, so a
    cancel lands during it."""

    label = "fake"
    max_tokens = None
    send_reasoning = False

    def __init__(self, script: list) -> None:
        self.inner = ScriptedModel(script)
        self.hanging = asyncio.Event()

    async def complete(self, messages, tools):
        if messages[0].content == SUMMARY_PROMPT and not tools:
            self.hanging.set()
            await asyncio.sleep(3600)
        return await self.inner.complete(messages, tools)


async def test_a_cancel_during_the_summary_call_propagates():
    """Review Focus 4: the summary call catches only a ModelError, so a
    CancelledError ends the loop as a cancel, not as a failed summary."""
    model = HangOnSummary(reads(15))
    events: list[LoopEvent] = []

    async def observe(event: LoopEvent) -> None:
        events.append(event)

    messages = seeded()
    task = asyncio.create_task(
        run_loop(
            adapter=model,
            messages=messages,
            toolset=SizedToolset(),
            redact=lambda text: text,
            budget=Budget(max_iterations=None, stage_token_budget=None),
            observer=observe,
            compaction=settings(),
            compaction_trigger=TRIGGER,
        )
    )
    await asyncio.wait_for(model.hanging.wait(), timeout=10)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert compacts(events) == [] and not any(e.kind == "end" for e in events)
    assert len(model.inner.calls) == 11 and len(messages) == 2 + 11 * 2


# -- the reactive path: a provider refusal (Task 6) --------------------
#
# Here the replies are plain (10 prompt / 5 completion tokens each) and,
# unless a test says otherwise, there is no proactive trigger: only the
# provider's refusal starts a compaction. With five read_file steps the
# stored list is the head (0-1) and the steps at 2, 4, 6, 8 and 10; a forced
# compaction keeps the last step (keep 1), so its span is 2-9 (8 messages)
# and the new cut is 10.

REFUSED = stopped("model_context_window_exceeded")


def steps(count: int) -> list:
    return [tool("read_file", path=f"notes/f{n:02d}.txt") for n in range(count)]


def reason(case: str, *, window: int | None = None, unit: str = "stage", **extra) -> str:
    return end_reason(case, label="fake", context_window=window, unit=unit, **extra)


async def test_a_refusal_with_no_context_window_compacts_with_keep_1_and_calls_again():
    model = ScriptedModel([*steps(5), REFUSED, finish([], "Done.")], summaries=[summary(TEXT)])
    outcome, events, messages = await _run(model, compaction=settings(), trigger=None)

    (event,) = compacts(events)
    record = event.compaction
    assert record.trigger == "provider" and event.iteration == 6  # the refused iteration
    assert (record.outcome, record.messages, record.failure) == ("done", 8, None)
    assert record.span_tokens == 4 * STEP_CHARS // 4
    assert [canonical(m) for m in model.calls[6]] == [
        canonical(m) for m in messages[:HEAD] + [frame(TEXT)] + messages[10:12]
    ]
    assert outcome.status == "finished" and outcome.iterations == 7
    assert len(model.calls) == 7 and len(model.summary_calls) == 1
    # In the refused iteration: the start, the reply with its usage, then
    # the forced compaction. No "end" event.
    assert [(e.kind, e.detail) for e in events if e.iteration == 6] == [
        ("iteration", "calling fake"),
        ("iteration", "fake replied"),
        ("compact", event.detail),
    ]


async def test_a_second_refusal_right_after_a_compaction_ends_with_also_after_compaction():
    model = ScriptedModel([*steps(5), REFUSED, REFUSED], summaries=[summary(TEXT)])
    outcome, events, _ = await _run(model, compaction=settings(), trigger=None)

    assert (outcome.status, outcome.reason) == ("model_error", reason("again"))
    assert outcome.reason == (
        "The request is larger than the context of model 'fake' (no context_window is set), "
        "also after compaction. The start of the stage and its last step are too large "
        "alone: shorten `soul.md` or the rules, or make the step smaller."
    )
    assert outcome.iterations == 7 and len(model.summary_calls) == 1
    assert (events[-1].kind, events[-1].detail) == ("end", outcome.reason)


async def test_a_cut_reply_between_two_refusals_allows_a_second_forced_compaction():
    """A cut reply is a reply that `stop_reason` does not stop: after it, a
    refusal is not "again". The cut reply has words, so it is a new step,
    and the second span is the last step before it (stored 10-11)."""
    model = ScriptedModel(
        [*steps(5), REFUSED, cut(say("I start to wri")), REFUSED, finish([], "Done.")],
        summaries=[summary(FIRST), summary(SECOND)],
    )
    outcome, events, messages = await _run(model, compaction=settings(), trigger=None)

    assert outcome.status == "finished" and outcome.iterations == 9
    assert [(e.iteration, e.compaction.trigger, e.compaction.messages) for e in compacts(events)] == [
        (6, "provider", 8),
        (8, "provider", 2),
    ]
    assert [canonical(m) for m in model.calls[8]] == [
        canonical(m) for m in messages[:HEAD] + [frame(SECOND)] + messages[12:14]
    ]


async def test_at_the_cap_a_refusal_ends_with_the_cap_reason():
    """A cap of 1: the proactive compaction of iteration 12 uses it, so the
    refusal at iteration 13 makes no summary call."""
    model = ScriptedModel([*reads(15)[:12], REFUSED], summaries=[summary(TEXT)])
    outcome, events, _ = await _run(
        model, compaction=settings(max_per_attempt=1), context_window=20_000
    )

    assert [(e.iteration, e.compaction.trigger) for e in compacts(events)] == [(12, "estimate")]
    assert (outcome.status, outcome.reason) == (
        "model_error",
        reason("cap", window=20_000, calls=1),
    )
    assert outcome.reason.startswith(
        "The request is larger than the context of model 'fake' (context_window 20000). "
    )
    assert outcome.iterations == 13 and len(model.summary_calls) == 1
    assert (events[-1].kind, events[-1].detail) == ("end", outcome.reason)


@pytest.mark.parametrize(
    ("window", "text"),
    [
        (
            None,
            "The request is larger than the context of model 'fake' (no context_window is set). "
            "Lower the Masking trigger in Settings, or set the model's context_window, "
            "or turn on Compaction in Settings.",
        ),
        (
            64_000,
            "The request is larger than the context of model 'fake' (context_window 64000). "
            "Lower the Masking trigger in Settings, or check the model's context_window, "
            "or turn on Compaction in Settings.",
        ),
    ],
)
async def test_a_refusal_with_compaction_off_ends_at_once_with_the_turn_on_advice(window, text):
    model = ScriptedModel([*steps(5), REFUSED])  # a summary request raises
    outcome, events, _ = await _run(
        model, compaction=settings(enabled=False), trigger=None, context_window=window
    )

    assert (outcome.status, outcome.reason, outcome.iterations) == ("model_error", text, 6)
    assert model.summary_calls == [] and compacts(events) == []


@pytest.mark.parametrize(
    ("window", "text"),
    [
        (
            None,
            "The request is larger than the context of model 'fake' (no context_window is set). "
            "Lower the Masking trigger in Settings, or set the model's context_window.",
        ),
        (
            64_000,
            "The request is larger than the context of model 'fake' (context_window 64000). "
            "Lower the Masking trigger in Settings, or check the model's context_window.",
        ),
    ],
)
async def test_a_refusal_with_no_compaction_settings_keeps_todays_text(window, text):
    model = ScriptedModel([*steps(5), REFUSED])
    outcome, events, _ = await _run(model, compaction=None, trigger=None, context_window=window)

    assert (outcome.status, outcome.reason, outcome.iterations) == ("model_error", text, 6)
    assert model.summary_calls == [] and compacts(events) == []


def test_stop_reason_adds_the_turn_on_advice_only_to_a_refusal():
    sensitive = stop_reason("sensitive", "fake", None)
    assert stop_reason("sensitive", "fake", None, compaction_off=True) == sensitive
    assert stop_reason("stop", "fake", None, compaction_off=True) is None
    assert stop_reason(
        "model_context_window_exceeded", "fake", 8_000, compaction_off=True
    ).endswith("or check the model's context_window, or turn on Compaction in Settings.")


async def test_a_sensitive_reply_with_compaction_on_ends_at_once():
    model = ScriptedModel([*steps(5), stopped("sensitive")])  # a summary request raises
    outcome, events, _ = await _run(model, compaction=settings(), trigger=None)

    assert (outcome.status, outcome.reason) == (
        "model_error",
        "The provider stopped the model's reply because of its content rules (model 'fake').",
    )
    assert model.summary_calls == [] and compacts(events) == []


@pytest.mark.parametrize(
    ("reply", "code"),
    [
        (boom(), "model_error:unreachable"),
        (cut(summary("x")), "cut"),
        (summary(" "), "empty"),
        (summary("x" * 60_000), "too_long"),
    ],
)
async def test_a_failed_forced_summary_ends_the_loop_with_the_failure_in_words(reply, code):
    model = ScriptedModel([*steps(5), REFUSED], summaries=[reply])
    outcome, events, _ = await _run(model, compaction=settings(), trigger=None)

    (event,) = compacts(events)
    assert (event.iteration, event.compaction.trigger, event.compaction.outcome) == (
        6,
        "provider",
        "failed",
    )
    assert event.compaction.failure == code
    assert (outcome.status, outcome.reason) == ("model_error", reason("failed", failure=code))
    assert outcome.iterations == 6 and len(model.calls) == 6
    assert [e.kind for e in events][-2:] == ["compact", "end"]
    assert events[-1].detail == outcome.reason


def test_the_failed_reason_gives_the_failure_in_words():
    assert reason("failed", failure="cut") == (
        "The request is larger than the context of model 'fake' (no context_window is set). "
        "Compaction could not help: the summary was cut at the output limit."
    )


@pytest.mark.parametrize("count", [0, 1])
async def test_a_refusal_with_nothing_to_summarize_ends_with_the_nothing_reason(count):
    """The head only, or the head and one step (keep 1 keeps it): no span."""
    model = ScriptedModel([*steps(count), REFUSED])  # a summary request raises
    outcome, events, _ = await _run(model, compaction=settings(), trigger=None)

    assert (outcome.status, outcome.reason) == ("model_error", reason("nothing"))
    assert outcome.iterations == count + 1
    assert model.summary_calls == [] and compacts(events) == []
    assert (events[-1].kind, events[-1].detail) == ("end", outcome.reason)


async def test_a_refusal_over_budget_ends_budget_exhausted_with_no_summary_call():
    """Five steps spend 75 tokens; the refused reply takes the total to the
    90-token budget, so no summary call is made."""
    model = ScriptedModel([*steps(5), REFUSED], summaries=[summary(TEXT)])
    outcome, events, _ = await _run(
        model,
        compaction=settings(),
        trigger=None,
        budget=Budget(max_iterations=None, stage_token_budget=90),
    )

    assert outcome.status == "budget_exhausted"
    assert outcome.reason == (
        "Stopped after spending 90 tokens, reaching the 90-token budget for this stage."
    )
    assert outcome.iterations == 6 and outcome.usage.total == 90
    assert model.summary_calls == [] and compacts(events) == []
    assert (events[-1].kind, events[-1].detail) == ("end", outcome.reason)


async def test_a_refusal_at_the_iteration_limit_ends_with_the_iterations_reason_and_no_summary():
    """The refusal comes in the last allowed iteration: a summary would be
    used by no later call, so none is made."""
    model = ScriptedModel([*steps(5), REFUSED], summaries=[summary(TEXT)])
    outcome, events, _ = await _run(
        model,
        compaction=settings(),
        trigger=None,
        budget=Budget(max_iterations=6, stage_token_budget=None),
    )

    assert outcome.status == "iterations_exhausted"
    assert outcome.reason == (
        "Stopped after 6 iterations, the limit for this stage. The stage was not finished."
    )
    assert outcome.iterations == 6 and len(model.calls) == 6
    assert model.summary_calls == [] and compacts(events) == []
    assert (events[-1].kind, events[-1].detail) == ("end", outcome.reason)


async def test_a_done_forced_compaction_that_reaches_the_budget_ends_before_the_next_call():
    """The summary call (100 + 5 tokens) takes the total to the budget: the
    next iteration does not start, and the refused one counts."""
    model = ScriptedModel([*steps(5), REFUSED], summaries=[summary(TEXT, prompt=100)])
    outcome, events, _ = await _run(
        model,
        compaction=settings(),
        trigger=None,
        budget=Budget(max_iterations=None, stage_token_budget=195),
    )

    assert outcome.status == "budget_exhausted" and outcome.usage.total == 195
    assert outcome.iterations == 6 and len(model.calls) == 6
    assert [e.kind for e in events][-2:] == ["compact", "end"]


async def test_the_refused_reply_is_not_stored_and_its_usage_counts():
    refused = stopped("model_context_window_exceeded", text="partial words", prompt=900, completion=3)
    model = ScriptedModel(
        [*steps(5), refused, finish([], "Done.")],
        summaries=[summary(TEXT, prompt=50, completion=7)],
    )
    outcome, events, messages = await _run(model, compaction=settings(), trigger=None)

    assert outcome.status == "finished"
    assert len(messages) == HEAD + 5 * 2 + 2
    assert not any("partial words" in (m.content or "") for m in messages)
    assert not any("partial words" in (m.content or "") for r in model.calls for m in r)
    assert outcome.usage == Usage(
        prompt_tokens=6 * 10 + 900 + 50, completion_tokens=6 * 5 + 3 + 7
    )
    (replied,) = [e for e in events if e.iteration == 6 and e.detail == "fake replied"]
    assert replied.usage == Usage(prompt_tokens=900, completion_tokens=3)
    assert replied.content is None


@pytest.mark.parametrize(
    ("script", "case", "extra"),
    [
        ([REFUSED], "nothing", {}),
        ([*steps(5), REFUSED, REFUSED], "again", {}),
        ([*steps(5), REFUSED, tool("read_file", path="g.txt"), REFUSED], "cap", {"calls": 1}),
    ],
)
async def test_an_assistant_loop_uses_the_turn_words(script, case, extra):
    model = ScriptedModel(script, summaries=[summary(TEXT)])
    outcome, _, _ = await _run(
        model,
        compaction=settings(max_per_attempt=1),
        trigger=None,
        unit="turn",
        text_ends_loop=True,
    )

    assert (outcome.status, outcome.reason) == ("model_error", reason(case, unit="turn", **extra))
    assert "stage" not in outcome.reason and "attempt" not in outcome.reason


async def test_a_cut_summary_does_not_count_in_cuts_in_a_row():
    """The main reply of iteration 11 is cut (its 6,000 words stay, with a
    cut notice); the proactive summary of iteration 12 is cut too; the main
    reply of iteration 12 is complete. One cut in a row, not two."""
    script = reads(15)
    script[10] = _cut_metered(say("w" * 6_000))
    model = ScriptedModel(script, summaries=[cut(summary("x"))])
    outcome, events, _ = await _run(model, compaction=settings(max_per_attempt=1))

    assert [e.iteration for e in events if e.kind == "cut"] == [11]
    assert [(e.iteration, e.compaction.failure) for e in compacts(events)] == [(12, "cut")]
    assert outcome.status == "finished" and outcome.iterations == 16


@pytest.mark.parametrize(
    ("script", "summary_calls"),
    [
        ([*steps(3), boom()], 0),
        ([*steps(5), REFUSED, boom()], 1),  # the one forced compaction, not a second
    ],
)
async def test_a_model_error_on_a_main_call_starts_no_compaction(script, summary_calls):
    """C17: a ModelError of a main call propagates, and no summary request
    follows it."""
    model = ScriptedModel(script, summaries=[summary(TEXT), summary(SECOND)])
    with pytest.raises(ModelError):
        await _run(model, compaction=settings(), trigger=None)

    assert len(model.summary_calls) == summary_calls
