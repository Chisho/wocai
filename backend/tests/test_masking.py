"""The masking view (Phase 8D, Task 6): a pure function over the unchanged
message list. No fake LLM: every test gives the inputs and reads the outputs."""

from __future__ import annotations

import json

from wocai.models.types import Message, ToolCall, ToolSpec
from wocai.runtime.masking import (
    FLAT_TRIGGER_TOKENS,
    SAVED_PATH_FIELDS,
    Clearing,
    MaskingSettings,
    MaskState,
    build_request_view,
    call_name,
    estimate,
    message_chars,
    saved_paths,
    stub,
    trigger_tokens,
)

AGENT_CLEARABLE = {"read_file": "refetch", "list_files": "refetch", "run_script": "rerun_agent"}
TOOLS = [
    ToolSpec(name="read_file", description="Read a file.", parameters={"type": "object"}),
    ToolSpec(name="run_script", description="Run a script.", parameters={"type": "object"}),
]
BIG = "x" * 40_000  # 10,000 tokens by the chars ÷ 4 estimate


def _settings(**overrides) -> MaskingSettings:
    values = {"enabled": True, "trigger_ratio": 0.6, "keep_recent": 5, "min_clear_tokens": 20_000}
    values.update(overrides)
    return MaskingSettings(**values)


def _head() -> list[Message]:
    return [
        Message(role="system", content="You are the agent."),
        Message(role="user", content="Run stage 10."),
    ]


def _pair(n: int, tool: str, content: str, arguments: str | None = None) -> list[Message]:
    """One assistant message with one call, then its tool result."""
    call_id = f"call_{n}"
    args = arguments if arguments is not None else json.dumps({"path": f"file_{n}.txt"})
    return [
        Message(role="assistant", tool_calls=[ToolCall(id=call_id, name=tool, arguments=args)]),
        Message(role="tool", tool_call_id=call_id, content=content),
    ]


def _conversation(tools_and_contents: list[tuple[str, str]]) -> list[Message]:
    messages = _head()
    for n, (tool, content) in enumerate(tools_and_contents):
        messages += _pair(n, tool, content)
    return messages


def _view(messages, state=None, settings=None, *, head=2, trigger=1_000,
          last_prompt_tokens=0, sent_upto=None, clearable=None, **extra):
    """`sent_upto` defaults to the whole list: the model has received every
    message (D22). The estimate does not read it without a prompt count."""
    if sent_upto is None:
        sent_upto = len(messages)
    return build_request_view(
        messages,
        state if state is not None else MaskState(),
        settings if settings is not None else _settings(),
        head=head,
        tools=TOOLS,
        last_prompt_tokens=last_prompt_tokens,
        sent_upto=sent_upto,
        trigger=trigger,
        clearable=clearable if clearable is not None else AGENT_CLEARABLE,
        **extra,
    )


def _tool_indices(messages: list[Message]) -> list[int]:
    return [i for i, m in enumerate(messages) if m.role == "tool"]


def _dump(view: list[Message]) -> str:
    return json.dumps([m.model_dump() for m in view], sort_keys=True)


# --- rule 1 -----------------------------------------------------------------


def test_disabled_sends_the_full_list():
    messages = _conversation([("read_file", BIG)] * 10)
    state = MaskState(cleared={3: "an earlier stub"})

    view, new_state, clearing = _view(messages, state, _settings(enabled=False), trigger=0)

    assert view == messages
    assert view is not messages  # a copy: the loop's list is never shared
    assert new_state == state
    assert new_state.cleared == {3: "an earlier stub"}
    assert clearing is None


# --- rule 2 -----------------------------------------------------------------


def test_same_input_same_bytes():
    messages = _conversation([("read_file", BIG)] * 10)

    first = _view(messages)
    second = _view(messages)

    assert _dump(first[0]) == _dump(second[0])
    assert first[1] == second[1]
    assert first[2] == second[2]
    # The input list and the input state stay as they were.
    assert all(m.content == BIG for m in messages if m.role == "tool")


def test_a_cleared_result_stays_cleared_with_the_same_text_on_every_later_call():
    messages = _conversation([("read_file", BIG)] * 10)
    view, state, clearing = _view(messages)
    assert clearing is not None
    stored = dict(state.cleared)

    # Later calls: more messages arrive, and the estimate is under the
    # trigger now. The stored stubs stay, with the same text.
    for n in range(10, 14):
        messages = messages + _pair(n, "read_file", "short")
        view, state, again = _view(messages, state, trigger=10**9)
        assert again is None
        for index, text in stored.items():
            assert state.cleared[index] == text
            assert view[index].content == text
        assert len(view) == len(messages)

    # A second clearing only adds entries; the earlier ones do not change.
    messages = messages + [m for n in range(14, 24) for m in _pair(n, "read_file", BIG)]
    view, state, clearing = _view(messages, state)
    assert clearing is not None
    for index, text in stored.items():
        assert state.cleared[index] == text
    assert set(stored) < set(state.cleared)


def test_the_view_applies_the_stored_stubs_to_copies():
    messages = _conversation([("read_file", BIG)] * 3)
    state = MaskState(cleared={3: "the stored stub"})

    view, new_state, clearing = _view(messages, state, trigger=10**9)

    assert clearing is None
    assert new_state == state
    assert view[3].content == "the stored stub"
    assert view[3].tool_call_id == messages[3].tool_call_id
    assert messages[3].content == BIG  # the original message is not changed
    assert [m.content for i, m in enumerate(view) if i != 3] == [
        m.content for i, m in enumerate(messages) if i != 3
    ]


# --- rules 3 and 4 ----------------------------------------------------------


def test_nothing_clears_below_the_trigger():
    messages = _conversation([("read_file", BIG)] * 10)
    size = estimate(messages, TOOLS, last_prompt_tokens=0, sent_upto=0)

    view, state, clearing = _view(messages, trigger=size)  # equal: not above

    assert clearing is None
    assert state.cleared == {}
    assert view == messages

    view, state, clearing = _view(messages, trigger=size - 1)
    assert clearing is not None


def test_the_estimate_falls_back_to_chars_when_no_prompt_count():
    messages = _conversation([("read_file", "a" * 400), ("run_script", "b" * 800)])
    chars = sum(len(m.content or "") for m in messages) + sum(
        len(c.name) + len(c.arguments) for m in messages for c in m.tool_calls
    )
    tools_json = len(json.dumps([t.model_dump() for t in TOOLS]))

    # sent_upto is not used when there is no prompt count.
    for sent_upto in (0, 3, len(messages)):
        assert estimate(messages, TOOLS, last_prompt_tokens=0, sent_upto=sent_upto) == (
            chars + tools_json
        ) // 4

    # The fallback still triggers a clearing (Review Focus 1: no usage block).
    big = _conversation([("read_file", BIG)] * 10)
    _, state, clearing = _view(big, last_prompt_tokens=0, trigger=50_000)
    assert clearing is not None
    assert state.cleared


def test_the_estimate_uses_the_last_prompt_count_plus_the_new_messages():
    messages = _conversation([("read_file", "a" * 400)])
    sent = len(messages)
    messages = messages + _pair(1, "read_file", "b" * 800, arguments='{"path": "q"}')
    new_chars = len("read_file") + len('{"path": "q"}') + 800

    assert estimate(messages, TOOLS, last_prompt_tokens=5_000, sent_upto=sent) == (
        5_000 + new_chars // 4
    )
    # Nothing new since the last call: the provider's count alone.
    assert estimate(messages, TOOLS, last_prompt_tokens=5_000, sent_upto=len(messages)) == 5_000


def test_the_estimate_reads_the_view_not_the_full_list():
    """R5: always the view that was sent. A stored stub is counted, not the
    original content it replaces."""
    messages = _conversation([("read_file", BIG)] * 10)
    state = MaskState(cleared={i: "s" for i in _tool_indices(messages)[:8]})
    full = estimate(messages, TOOLS, last_prompt_tokens=0, sent_upto=0)

    # Eight of ten results are already stubs: the view is small, under the
    # trigger that the full list is above.
    _, new_state, clearing = _view(messages, state, trigger=full - 1)

    assert clearing is None
    assert new_state == state


def test_the_trigger_uses_the_window_or_the_flat_100k():
    settings = _settings()
    assert trigger_tokens(settings, 50_000) == 30_000
    assert trigger_tokens(settings, None) == 100_000
    assert FLAT_TRIGGER_TOKENS == 100_000
    # The flat value takes no ratio.
    assert trigger_tokens(_settings(trigger_ratio=0.3), None) == 100_000
    assert trigger_tokens(_settings(trigger_ratio=0.95), 200_000) == 190_000


# --- rules 5 and 6 ----------------------------------------------------------


def test_nothing_clears_below_the_batch_minimum_and_everything_eligible_clears_above_it():
    # Ten results; the last five are kept; five are eligible, each saves
    # (40,000 - len(stub)) // 4 tokens, a little under 10,000.
    messages = _conversation([("read_file", BIG)] * 10)
    tool_indices = _tool_indices(messages)
    eligible = tool_indices[:5]
    saving = sum(
        (len(BIG) - len(stub("refetch", "read_file", len(BIG)))) // 4 for _ in eligible
    )

    # A minimum just above the saving: no clearing at all.
    view, state, clearing = _view(messages, settings=_settings(min_clear_tokens=saving + 1))
    assert clearing is None
    assert state.cleared == {}
    assert view == messages

    # A minimum equal to the saving: every eligible result clears in one step.
    view, state, clearing = _view(messages, settings=_settings(min_clear_tokens=saving))
    assert clearing == Clearing(count=5, estimated_tokens=saving)
    assert sorted(state.cleared) == eligible
    for index in eligible:
        assert view[index].content == stub("refetch", "read_file", len(BIG))
    for index in tool_indices[5:]:
        assert view[index].content == BIG


def test_the_last_keep_recent_results_are_never_cleared():
    messages = _conversation([("read_file", BIG)] * 10)
    tool_indices = _tool_indices(messages)

    for keep in (1, 3, 5, 9):
        view, state, clearing = _view(
            messages, settings=_settings(keep_recent=keep, min_clear_tokens=0)
        )
        assert clearing is not None
        assert sorted(state.cleared) == tool_indices[: 10 - keep]
        for index in tool_indices[10 - keep :]:
            assert view[index].content == BIG

    # keep_recent counts tool messages, whatever the tool: two recent
    # write_file results are two of the kept five.
    mixed = _conversation([("read_file", BIG)] * 8 + [("write_file", "ok")] * 2)
    view, state, clearing = _view(mixed, settings=_settings(min_clear_tokens=0))
    assert sorted(state.cleared) == _tool_indices(mixed)[:5]

    # Fewer results than keep_recent: nothing is eligible.
    few = _conversation([("read_file", BIG * 10)] * 5)
    view, state, clearing = _view(few, settings=_settings(min_clear_tokens=0))
    assert clearing is None
    assert state.cleared == {}


def test_the_head_is_never_cleared():
    # For the Assistant the head holds earlier turns; here a seeded head that
    # holds tool results itself.
    messages = _conversation([("read_file", BIG)] * 10)
    tool_indices = _tool_indices(messages)
    head = tool_indices[3] + 1  # the first four results are in the head

    view, state, clearing = _view(messages, head=head, settings=_settings(min_clear_tokens=0))

    assert clearing is not None
    assert sorted(state.cleared) == tool_indices[4:5]
    for index in range(head):
        assert view[index] == messages[index]

    # A head that covers everything: nothing is eligible, whatever the size.
    view, state, clearing = _view(
        messages, head=len(messages), settings=_settings(min_clear_tokens=0), trigger=0
    )
    assert clearing is None
    assert view == messages


def test_a_tool_not_in_the_clearable_map_is_never_cleared():
    # Review Focus 5: a turn with only mutating calls clears nothing, whatever the size.
    assistant_clearable = {
        "get_canvas": "refetch",
        "read_file": "refetch",
        "list_files": "refetch",
        "get_run_status": "refetch",
        "wait_for_run": "refetch",
        "run_script": "saved_output",
        "sync_environment": "saved_output",
    }
    messages = _conversation([("add_node", BIG * 5), ("write_file", BIG * 5)] * 10)

    view, state, clearing = _view(
        messages, trigger=0, settings=_settings(min_clear_tokens=0), clearable=assistant_clearable
    )

    assert clearing is None
    assert state.cleared == {}
    assert view == messages

    # Mixed: only the clearable tool's results clear.
    mixed = _conversation([("add_node", BIG), ("read_file", BIG)] * 10)
    view, state, clearing = _view(
        mixed, settings=_settings(min_clear_tokens=0), clearable=assistant_clearable
    )
    assert clearing is not None
    for index in state.cleared:
        call_id = mixed[index].tool_call_id
        assert mixed[index - 1].tool_calls[0].id == call_id
        assert mixed[index - 1].tool_calls[0].name == "read_file"


def test_a_tool_result_whose_call_cannot_be_found_is_never_cleared():
    messages = _conversation([("read_file", BIG)] * 10)
    orphan = messages[3].model_copy(update={"tool_call_id": "call_nowhere"})
    messages = messages[:3] + [orphan] + messages[4:]

    _, state, clearing = _view(messages, settings=_settings(min_clear_tokens=0))

    assert clearing is not None
    assert 3 not in state.cleared
    assert sorted(state.cleared) == _tool_indices(messages)[1:5]


def test_a_result_no_longer_than_its_stub_is_never_cleared():
    """A stub that is as long as the result, or longer, makes the request
    larger and removes the content. Such a result is not eligible."""
    short = "s" * 20
    length = 10
    while len(stub("refetch", "read_file", length)) != length:
        length = len(stub("refetch", "read_file", length))
    exact = "e" * length  # its stub is exactly as long as it
    messages = _conversation([("read_file", short), ("read_file", exact), ("read_file", BIG)]
                             + [("read_file", "recent")] * 5)

    view, state, clearing = _view(messages, settings=_settings(min_clear_tokens=0))

    assert clearing is not None
    assert sorted(state.cleared) == [7]
    assert view[3].content == short
    assert view[5].content == exact


def test_several_calls_in_one_assistant_message_are_each_found():
    calls = [
        ToolCall(id="a", name="read_file", arguments="{}"),
        ToolCall(id="b", name="add_node", arguments="{}"),
        ToolCall(id="c", name="run_script", arguments="{}"),
    ]
    messages = _head() + [
        Message(role="assistant", tool_calls=calls),
        Message(role="tool", tool_call_id="a", content=BIG),
        Message(role="tool", tool_call_id="b", content=BIG),
        Message(role="tool", tool_call_id="c", content=BIG),
    ]
    messages += [m for n in range(5) for m in _pair(n, "read_file", "recent")]

    view, state, clearing = _view(messages, settings=_settings(min_clear_tokens=0))

    assert clearing is not None
    assert sorted(state.cleared) == [3, 5]
    assert view[3].content == stub("refetch", "read_file", len(BIG))
    assert view[4].content == BIG
    assert view[5].content == stub("rerun_agent", "run_script", len(BIG))


# --- the stub ---------------------------------------------------------------


def test_each_stub_kind_has_the_exact_text():
    assert stub("refetch", "read_file", 1234) == (
        "[Old tool result cleared: 1234 chars. "
        "Call read_file again with the same arguments if you need it.]"
    )
    assert stub("refetch", "get_canvas", 7) == (
        "[Old tool result cleared: 7 chars. "
        "Call get_canvas again with the same arguments if you need it.]"
    )
    assert stub("rerun_agent", "run_script", 50000) == (
        "[Old tool result cleared: 50000 chars. Running the script again repeats what it "
        "does. To keep output, have the script write it to a file.]"
    )
    assert stub("saved_output", "run_script", 9, ["a/stdout.txt", "a/stderr.txt"]) == (
        "[Old tool result cleared: 9 chars. The full output is in a/stdout.txt, "
        "a/stderr.txt; read it with read_file.]"
    )
    assert stub("saved_output", "sync_environment", 9, ["environment/sync.log"]) == (
        "[Old tool result cleared: 9 chars. The full output is in environment/sync.log; "
        "read it with read_file.]"
    )


# --- D22: only results the model has received -------------------------------


def test_a_parallel_batch_is_not_cleared_before_the_model_reads_it():
    """One assistant message with 8 parallel calls and keep_recent 5: the
    oldest 3 results of the batch are outside the kept 5, but the model has
    not received them yet. The first request after the batch clears none of
    the 8; the request after that may clear the oldest 3."""
    messages = _conversation([("read_file", BIG)] * 4)
    sent = len(messages)  # the model received these 4 results
    calls = [ToolCall(id=f"p{n}", name="run_script", arguments="{}") for n in range(8)]
    messages = messages + [Message(role="assistant", tool_calls=calls)] + [
        Message(role="tool", tool_call_id=f"p{n}", content=BIG) for n in range(8)
    ]
    batch = _tool_indices(messages)[4:]
    settings = _settings(min_clear_tokens=0)

    view, state, clearing = _view(messages, settings=settings, trigger=0, sent_upto=sent)

    assert clearing is not None
    assert sorted(state.cleared) == _tool_indices(messages)[:4]
    for index in batch:
        assert index not in state.cleared
        assert view[index].content == BIG

    # The next request: the model has received the whole batch now.
    messages = messages + [Message(role="assistant", content="thinking")]
    view, state, clearing = _view(messages, state, settings, trigger=0, sent_upto=len(view))

    assert clearing is not None
    assert sorted(i for i in state.cleared if i in batch) == batch[:3]
    for index in batch[3:]:
        assert view[index].content == BIG


# --- D23: the saved_output stub names the saved files ------------------------

SAVED_CLEARABLE = {"run_script": "saved_output", "sync_environment": "saved_output"}


def _run_script_result(n: int) -> str:
    return json.dumps({
        "ok": True,
        "stdout_tail": BIG,
        "stdout_path": f"agents/a/runs/r{n}/stdout.txt",
        "stderr_path": f"agents/a/runs/r{n}/stderr.txt",
    })


def test_a_saved_output_result_is_cleared_with_its_paths():
    sync = json.dumps({"ok": True, "log_tail": BIG, "log_path": "environment/logs/sync.log"})
    messages = _conversation(
        [("run_script", _run_script_result(0)), ("sync_environment", sync)]
        + [("read_file", "recent")] * 5
    )

    view, state, clearing = _view(
        messages, settings=_settings(min_clear_tokens=0),
        clearable={**AGENT_CLEARABLE, **SAVED_CLEARABLE},
    )

    assert clearing is not None
    run_len = len(messages[3].content)
    assert view[3].content == (
        f"[Old tool result cleared: {run_len} chars. The full output is in "
        "agents/a/runs/r0/stdout.txt, agents/a/runs/r0/stderr.txt; read it with read_file.]"
    )
    assert view[5].content == (
        f"[Old tool result cleared: {len(sync)} chars. The full output is in "
        "environment/logs/sync.log; read it with read_file.]"
    )


def test_the_saved_paths_come_in_the_fixed_order():
    content = json.dumps({"log_path": "c", "stderr_path": "b", "stdout_path": "a"})
    assert saved_paths(content) == ["a", "b", "c"]
    assert SAVED_PATH_FIELDS == ("stdout_path", "stderr_path", "log_path")
    # Only non-empty strings.
    assert saved_paths(json.dumps({"stdout_path": "", "stderr_path": None, "log_path": 3})) == []
    assert saved_paths("not json") == []
    assert saved_paths(json.dumps(["stdout_path"])) == []
    assert saved_paths(None) == []


def test_a_saved_output_result_with_no_path_is_never_cleared():
    no_path = json.dumps({"ok": False, "error": BIG})
    not_json = BIG
    null_path = json.dumps({"ok": False, "log_path": None, "log_tail": BIG})
    messages = _conversation(
        [("run_script", no_path), ("run_script", not_json), ("sync_environment", null_path)]
        + [("read_file", "recent")] * 5
    )

    view, state, clearing = _view(
        messages, trigger=0, settings=_settings(min_clear_tokens=0), clearable=SAVED_CLEARABLE
    )

    assert clearing is None
    assert state.cleared == {}
    assert view == messages


def test_the_stub_length_is_the_length_of_the_text_given():
    # R8: the loop redacts before it stores; the view reads only that text,
    # so <N> is the length of the redacted content.
    redacted = "key: [REDACTED]\n" + "y" * 39_000
    messages = _conversation([("read_file", redacted)] + [("read_file", "recent")] * 5)

    view, state, clearing = _view(messages, settings=_settings(min_clear_tokens=0))

    assert clearing is not None
    assert state.cleared == {3: stub("refetch", "read_file", len(redacted))}
    assert f"cleared: {len(redacted)} chars." in view[3].content


# --- rule 7 -----------------------------------------------------------------


def test_pairs_are_never_separated_and_arguments_never_change():
    args = json.dumps({"path": "inputs/big.pdf", "offset": 0, "note": "z" * 3_000})
    messages = _head()
    for n in range(10):
        messages += _pair(n, "read_file", BIG, arguments=args)

    view, state, clearing = _view(messages, settings=_settings(min_clear_tokens=0))

    assert clearing is not None
    assert len(view) == len(messages)
    for original, sent in zip(messages, view):
        assert sent.role == original.role
        assert sent.tool_call_id == original.tool_call_id
        assert sent.tool_calls == original.tool_calls
        if original.role != "tool":
            assert sent == original
    # Every tool result still follows the assistant message that holds its call.
    for index in _tool_indices(view):
        assert view[index - 1].role == "assistant"
        assert view[index - 1].tool_calls[0].id == view[index].tool_call_id


# --- the compaction cut (Pass 7, Task 1) ------------------------------------


def _cut_settings() -> MaskingSettings:
    return _settings(keep_recent=1, min_clear_tokens=1_000)


def test_message_chars_and_call_name_are_public():
    messages = _conversation([("read_file", "abc")])
    # content of both head messages, the call name and arguments, the result
    expected = (
        len("You are the agent.") + len("Run stage 10.")
        + len("read_file") + len('{"path": "file_0.txt"}') + 3
    )
    assert message_chars(messages, False) == expected
    assert call_name(messages, 3) == "read_file"
    assert call_name(messages, 1) is None


def test_a_result_before_the_cut_is_never_cleared():
    # head 2, six read_file steps: results at 3, 5, 7, 9, 11, 13; cut=8
    messages = _conversation([("read_file", BIG)] * 6)

    view, state, clearing = _view(
        messages, settings=_cut_settings(), cut=8, summary_chars=40
    )

    assert clearing is not None
    assert state.cleared  # something was cleared
    assert all(i >= 8 for i in state.cleared)
    assert set(state.cleared) == {9, 11}  # 13 is the last result: kept
    assert [view[i].content for i in (3, 5, 7)] == [BIG] * 3

    # Without the cut, the old results are eligible too.
    _, state, _ = _view(messages, settings=_cut_settings())
    assert {3, 5, 7} <= set(state.cleared)


def test_the_head_is_not_eligible_when_the_cut_is_below_it():
    messages = _conversation([("read_file", BIG)] * 6)

    _, state, _ = _view(messages, settings=_cut_settings(), head=6, cut=4, summary_chars=0)

    assert state.cleared
    assert all(i >= 6 for i in state.cleared)


def test_the_fallback_estimate_counts_the_head_the_summary_and_the_messages_after_the_cut():
    # Three big steps before the cut, three small steps after it.
    messages = _conversation([("read_file", BIG)] * 3 + [("read_file", "tiny")] * 3)
    tools_chars = len(json.dumps([t.model_dump() for t in TOOLS]))
    composed = (
        message_chars(messages[:2] + messages[8:], False) + 400 + tools_chars
    ) // 4
    full = estimate(messages, TOOLS, last_prompt_tokens=0, sent_upto=0)
    assert composed < 1_000 < full  # the trigger below is far below the full list

    _, _, clearing = _view(
        messages, settings=_cut_settings(), last_prompt_tokens=0, cut=8, summary_chars=400,
        trigger=composed,  # equal: not above
    )
    assert clearing is None

    # One token less is above the trigger. The small tail has nothing to clear.
    _, _, clearing = _view(
        messages, settings=_cut_settings(), last_prompt_tokens=0, cut=8, summary_chars=400,
        trigger=composed - 1,
    )
    assert clearing is None

    # Without the cut, the same trigger sees the full list and clears.
    _, _, clearing = _view(
        messages, settings=_cut_settings(), last_prompt_tokens=0, trigger=composed
    )
    assert clearing is not None


def test_the_fallback_estimate_with_a_cut_counts_the_summary_chars():
    messages = _conversation([("read_file", "x" * 4_000)] * 4)
    tools_chars = len(json.dumps([t.model_dump() for t in TOOLS]))
    base = message_chars(messages[:2] + messages[6:], False) + tools_chars
    settings = _settings(keep_recent=1, min_clear_tokens=0)

    # The summary pushes the estimate over a trigger the base is under.
    trigger = base // 4
    _, _, clearing = _view(messages, settings=settings, cut=6, summary_chars=0, trigger=trigger)
    assert clearing is None
    _, _, clearing = _view(messages, settings=settings, cut=6, summary_chars=4_000, trigger=trigger)
    assert clearing is not None


def test_the_reported_estimate_does_not_change_with_a_cut():
    messages = _conversation([("read_file", BIG)] * 6)
    sent = len(messages) - 2
    reported = 20_000
    size = estimate(messages, TOOLS, last_prompt_tokens=reported, sent_upto=sent)

    for trigger, expect_clearing in ((size, False), (size - 1, True)):
        plain = _view(
            messages, settings=_cut_settings(), last_prompt_tokens=reported, sent_upto=sent,
            trigger=trigger, cut=None,
        )
        cut = _view(
            messages, settings=_cut_settings(), last_prompt_tokens=reported, sent_upto=sent,
            trigger=trigger, cut=4, summary_chars=10_000,
        )
        assert (plain[2] is not None) is expect_clearing
        assert (cut[2] is not None) is expect_clearing


def test_no_cut_gives_the_same_bytes_as_before():
    messages = _conversation([("read_file", BIG)] * 10)

    without = _view(messages)
    with_none = _view(messages, cut=None, summary_chars=0)

    assert _dump(without[0]) == _dump(with_none[0])
    assert without[1] == with_none[1]
    assert without[2] == with_none[2]
    assert without[2] is not None
