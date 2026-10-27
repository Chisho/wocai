import json
from pathlib import Path

import pytest

from wocai.models.types import Usage
from wocai.store.commands import (
    AppendAssistantLog,
    Author,
    CreateProject,
    RecordAssistantTurn,
    WriteFile,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.runtime.compaction import CompactionRecord
from wocai.store.transcript import (
    Change,
    TurnRecord,
    compaction_summary_line,
    turn_section,
)

USER = Author()
ASSISTANT = Author(kind="assistant", id="20260916-100000")


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


def record(turn_id: str = "20260916-100000", **overrides) -> TurnRecord:
    fields = dict(
        turn_id=turn_id,
        project="demo",
        status="finished",
        created_at="2026-09-16T10:00:00Z",
        finished_at="2026-09-16T10:00:41Z",
        requested_by=USER,
        user_text="add an extractor agent",
        reply_text="Done: extractor with 2 stages.",
        changes=[
            Change(command="CreateAgent", summary="added Agent 'extractor'", paths=["agents/extractor"]),
            Change(command="CreateStage", summary="added stage 10-extract", paths=["agents/extractor/workflow/10-extract"]),
        ],
        changelog="added Agent 'extractor' + 1 stage",
        usage=Usage(prompt_tokens=900, completion_tokens=100),
        iterations=3,
    )
    fields.update(overrides)
    return TurnRecord(**fields)


async def test_recording_a_turn_writes_the_machine_and_the_human_copy(store):
    result = await store.apply(RecordAssistantTurn(project="demo", record=record()), ASSISTANT)
    root = store.project_root("demo")
    assert (root / "assistant" / "transcript.jsonl").is_file()
    assert (root / "assistant" / "transcript.md").is_file()
    line = (root / "assistant" / "transcript.jsonl").read_text(encoding="utf-8").strip()
    assert json.loads(line)["turn_id"] == "20260916-100000"
    md = (root / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert "## Turn 1 — 2026-09-16T10:00:00Z" in md
    assert "**You:** add an extractor agent" in md
    assert "**Assistant:** Done: extractor with 2 stages." in md
    assert "**Changes:** added Agent 'extractor' + 1 stage" in md
    assert result.canvas_changed is False
    assert result.changed_paths == ["assistant/transcript.jsonl", "assistant/transcript.md"]


async def test_turns_are_numbered_by_their_position_in_the_file(store):
    await store.apply(RecordAssistantTurn(project="demo", record=record("20260916-100000")), ASSISTANT)
    await store.apply(RecordAssistantTurn(project="demo", record=record("20260916-100100")), ASSISTANT)
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert md.count("## Turn 1 ") == 1 and md.count("## Turn 2 ") == 1
    assert [t.turn_id for t in store.list_turns("demo")] == ["20260916-100000", "20260916-100100"]


async def test_list_turns_is_empty_for_a_project_that_never_used_the_assistant(store):
    assert store.list_turns("demo") == []


async def test_a_failed_turn_records_its_reason_in_the_human_copy(store):
    failed = record(status="failed", reply_text=None, reason="Stopped after 40 iterations")
    await store.apply(RecordAssistantTurn(project="demo", record=failed), ASSISTANT)
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert "**Assistant:** (no reply — failed: Stopped after 40 iterations)" in md


async def test_the_log_is_appended_one_line_at_a_time(store):
    await store.apply(AppendAssistantLog(project="demo", text="2026-09-16T10:00:00Z [iteration] #1 calling zai\n"), ASSISTANT)
    await store.apply(AppendAssistantLog(project="demo", text="2026-09-16T10:00:03Z [tool_call] #1 get_canvas {}\n"), ASSISTANT)
    log = (store.project_root("demo") / "assistant" / "assistant.log").read_text(encoding="utf-8")
    assert log.count("\n") == 2


async def test_nothing_else_may_write_into_the_assistant_folder(store):
    with pytest.raises(PathError) as exc:
        await store.apply(
            WriteFile(project="demo", path="assistant/transcript.md", text="# forged"), USER
        )
    assert exc.value.code == "store_owned"


def test_turn_section_shape():
    section = turn_section(record(), number=7)
    assert section.startswith("## Turn 7 — 2026-09-16T10:00:00Z\n")
    assert "3 iterations; 900 prompt / 100 completion tokens" in section


def test_turn_section_gives_the_cached_share_only_when_reported():
    usage = Usage(prompt_tokens=900, completion_tokens=100, cached_tokens=600)
    reported = turn_section(record(usage=usage, cache_reported=True), number=1)
    assert "3 iterations; 900 prompt / 100 completion tokens, 600 cached (66%)" in reported
    assert "cached" not in turn_section(record(usage=usage), number=1)


def compacted(messages: int, failure: str | None = None) -> CompactionRecord:
    return CompactionRecord(
        iteration=4,
        trigger="estimate",
        messages=messages,
        span_tokens=9_000,
        summary_tokens=0 if failure else 300,
        outcome="failed" if failure else "done",
        failure=failure,
    )


def test_transcript_md_names_the_compactions_and_the_failures():
    records = [compacted(42), compacted(18), compacted(6, "empty")]
    section = turn_section(record(compactions=records), number=1)
    line = "Context compacted: 2 times (60 messages); failed 1 time: the summary was empty."
    assert line in section
    # One line after the iterations line, the last line of the section.
    assert section.endswith(f"3 iterations; 900 prompt / 100 completion tokens\n\n{line}\n")


def test_one_done_compaction_says_one_time():
    assert compaction_summary_line([compacted(42)]) == "Context compacted: 1 time (42 messages)."


def test_a_turn_with_only_failed_compactions_says_so():
    records = [compacted(10, "cut"), compacted(10, "model_error:rate_limited")]
    assert compaction_summary_line(records) == (
        "Context compaction failed 2 times: the summary was cut at the output limit; "
        "the summary call failed (rate_limited)."
    )
    assert compaction_summary_line([compacted(10, "too_long")]) == (
        "Context compaction failed 1 time: the summary was longer than half of the "
        "messages that it replaces."
    )


def test_a_turn_with_no_compaction_adds_no_line():
    assert compaction_summary_line([]) is None
    section = turn_section(record(), number=1)
    assert "ompact" not in section
    assert section.endswith("3 iterations; 900 prompt / 100 completion tokens\n")


def test_model_and_context_tokens_are_none_when_not_set():
    assert record().model is None
    assert record().context_tokens is None


async def test_a_turn_keeps_its_model_and_context_tokens(store):
    await store.apply(
        RecordAssistantTurn(project="demo", record=record(model="glm", context_tokens=1400)),
        ASSISTANT,
    )
    [turn] = store.list_turns("demo")
    assert turn.model == "glm"
    assert turn.context_tokens == 1400


def test_attachments_defaults_to_empty_so_an_older_record_still_loads():
    """No compatibility path (D11) — a field default, exercised through the
    same `TurnRecord` every record uses, on a JSON line that simply predates
    the field."""
    line = record().model_dump_json(exclude={"attachments"})
    assert "attachments" not in json.loads(line)
    loaded = TurnRecord.model_validate_json(line)
    assert loaded.attachments == []


def test_turn_section_names_its_attachments():
    section = turn_section(record(attachments=["files/source.pdf"]), number=1)
    assert "**You:** add an extractor agent (attached: files/source.pdf)" in section
    assert "(attached:" not in turn_section(record(), number=1)


def test_messages_defaults_to_empty_so_an_older_record_still_loads():
    """No compatibility path — a field default, exercised through the same
    `TurnRecord` every record uses, on a JSON line that simply predates the
    field (D10)."""
    line = record().model_dump_json(exclude={"messages"})
    assert "messages" not in json.loads(line)
    loaded = TurnRecord.model_validate_json(line)
    assert loaded.messages == []


def test_turn_section_renders_every_message_in_order_not_just_reply_text():
    section = turn_section(
        record(messages=["First, I looked at the canvas.", "Then I added the agent."]),
        number=1,
    )
    assert "**Assistant:** First, I looked at the canvas.\n\nThen I added the agent." in section


def test_turn_section_keeps_a_failed_turns_replies_instead_of_saying_no_reply():
    failed = record(
        status="failed",
        reply_text=None,
        reason="Stopped after 40 iterations",
        messages=["Here is what I found before I ran out of iterations."],
    )
    section = turn_section(failed, number=1)
    assert "Here is what I found before I ran out of iterations." in section
    assert "(turn failed: Stopped after 40 iterations)" in section
    assert "(no reply" not in section


async def test_intermediate_running_lines_carry_the_replies_seen_so_far_in_order(store):
    """The service writes a `running` line after each reply, not only at the
    end — the store side of D10. Each later `running` line for the same
    turn_id supersedes the last (the existing read_run rule), so `list_turns`
    always shows the most recently landed set of replies, in the order they
    were appended, with no transcript.md section written until a terminal
    line lands."""
    running = record(status="running", finished_at=None, reply_text=None, messages=["first reply"])
    await store.apply(RecordAssistantTurn(project="demo", record=running), ASSISTANT)
    await store.apply(
        RecordAssistantTurn(
            project="demo",
            record=running.model_copy(update={"messages": ["first reply", "second reply"]}),
        ),
        ASSISTANT,
    )
    turns = store.list_turns("demo", live={"20260916-100000"})
    assert len(turns) == 1
    assert turns[0].messages == ["first reply", "second reply"]
    assert not (store.project_root("demo") / "assistant" / "transcript.md").exists()


async def test_a_running_record_is_superseded_by_its_final_line_and_reads_interrupted_without_a_task(store):
    running = record(status="running", finished_at=None, reply_text=None)
    await store.apply(RecordAssistantTurn(project="demo", record=running), ASSISTANT)
    assert [t.status for t in store.list_turns("demo")] == ["interrupted"]
    assert [t.status for t in store.list_turns("demo", live={"20260916-100000"})] == ["running"]
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8") if (store.project_root("demo") / "assistant" / "transcript.md").is_file() else ""
    assert "## Turn" not in md
    await store.apply(RecordAssistantTurn(project="demo", record=record()), ASSISTANT)
    turns = store.list_turns("demo")
    assert len(turns) == 1 and turns[0].status == "finished"
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert md.count("## Turn 1 ") == 1


# -- list_turns_page reads from the end (Phase 7) ----------------------------


def _slice(turns: list[TurnRecord], before: str | None, limit: int):
    """What list_turns_page returned when it sliced the whole list — the
    behaviour the reader from the end must keep."""
    if before is not None:
        turns = turns[: [t.turn_id for t in turns].index(before)]
    page = turns[-limit:] if limit > 0 else []
    return page, len(turns) > len(page)


async def _seed(store: ProjectStore, n: int) -> list[str]:
    """`n` turns, each a running line, a line per reply and a terminal line
    — the shape a real turn leaves — with multi-byte and U+2028 text so a
    block boundary lands inside a character and splitlines would break."""
    ids = [f"t{i:03d}" for i in range(n)]
    for i, turn_id in enumerate(ids):
        author = Author(kind="assistant", id=turn_id)
        text = f"turn {i} — ünïcödé ✓ {'x' * (i * 37 % 300)}\u2028second line"
        running = record(turn_id, status="running", user_text=text, reply_text=None, messages=[])
        await store.apply(RecordAssistantTurn(project="demo", record=running), author)
        await store.apply(
            RecordAssistantTurn(
                project="demo", record=running.model_copy(update={"messages": [text]})
            ),
            author,
        )
        if i != n - 1:  # the newest is still running: no task, so it reads interrupted
            done = record(turn_id, user_text=text, messages=[text], reply_text=text)
            await store.apply(RecordAssistantTurn(project="demo", record=done), author)
    return ids


@pytest.mark.parametrize("block", [7, 100, 64 * 1024])
async def test_paging_from_the_end_matches_slicing_the_whole_list(store, monkeypatch, block):
    import wocai.store.store as store_module

    monkeypatch.setattr(store_module, "_TAIL_BLOCK", block)
    ids = await _seed(store, 12)
    everything = store.list_turns("demo")
    assert [t.turn_id for t in everything] == ids
    assert everything[-1].status == "interrupted"
    assert "\u2028second line" in everything[0].user_text
    for before in [None, *ids]:
        for limit in (0, 1, 3, 5, 12, 50):
            got = store.list_turns_page("demo", before=before, limit=limit)
            assert got == _slice(everything, before, limit), (before, limit)
    live = store.list_turns_page("demo", limit=1, live={ids[-1]})
    assert live[0][0].status == "running"


async def test_paging_stops_reading_once_the_page_is_full(store, monkeypatch):
    import wocai.store.store as store_module

    ids = await _seed(store, 30)
    read: list[bytes] = []
    original = store_module._lines_from_end

    def counting(path):
        for line in original(path):
            read.append(line)
            yield line

    monkeypatch.setattr(store_module, "_lines_from_end", counting)
    page, has_more = store.list_turns_page("demo", limit=3)
    assert [t.turn_id for t in page] == ids[-3:] and has_more
    # Three turns of three lines at most, the next turn's last line, the
    # trailing empty line — never the 89 lines of the whole file.
    assert 0 < len(read) <= 3 * 3 + 2


async def test_paging_skips_broken_and_blank_lines_like_list_turns(store):
    await _seed(store, 3)
    jsonl = store.project_root("demo") / "assistant" / "transcript.jsonl"
    lines = jsonl.read_bytes().split(b"\n")
    lines.insert(2, b"{not json")
    lines.insert(4, b"")
    lines.insert(5, bytes([0xFF, 0xFE]) + b"{}")
    jsonl.write_bytes(b"\n".join(lines))
    everything = store.list_turns("demo")
    assert len(everything) == 3
    for limit in (1, 2, 3):
        assert store.list_turns_page("demo", limit=limit) == _slice(everything, None, limit)


async def test_a_turn_whose_lines_are_apart_is_ordered_by_its_first_line(store):
    """A hand edit could put a turn's lines apart; within what is read, the
    turn sits where its first line puts it, as in list_turns."""
    for turn_id in ("a", "b", "a"):
        await store.apply(
            RecordAssistantTurn(project="demo", record=record(turn_id, user_text=turn_id)), ASSISTANT
        )
    everything = store.list_turns("demo")
    assert [t.turn_id for t in everything] == ["a", "b"]
    assert store.list_turns_page("demo", limit=5) == _slice(everything, None, 5)


async def test_paging_an_unknown_before_or_an_empty_transcript(store):
    assert store.list_turns_page("demo") == ([], False)
    with pytest.raises(PathError) as exc:
        store.list_turns_page("demo", before="ghost")
    assert exc.value.code == "not_found"
    await _seed(store, 2)
    with pytest.raises(PathError) as exc:
        store.list_turns_page("demo", before="ghost", limit=0)
    assert exc.value.code == "not_found"


async def test_a_non_utf8_line_does_not_stop_later_turns_being_recorded(store):
    """One bad line in transcript.jsonl is skipped by every reader — the
    recorder that counts the finished turns too, or no later turn could be
    recorded at all."""
    await store.apply(RecordAssistantTurn(project="demo", record=record("t1")), ASSISTANT)
    root = store.project_root("demo")
    jsonl = root / "assistant" / "transcript.jsonl"
    jsonl.write_bytes(jsonl.read_bytes() + bytes([0xFF, 0xFE]) + b"{}\n")
    await store.apply(RecordAssistantTurn(project="demo", record=record("t2")), ASSISTANT)
    assert [t.turn_id for t in store.list_turns("demo")] == ["t1", "t2"]
    assert [t.turn_id for t in store.list_turns_page("demo")[0]] == ["t1", "t2"]
    md = (root / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert "## Turn 2 " in md


def test_the_percent_is_rounded_down():
    """With mixed calls the percent is a lower bound, so it is never rounded
    up: 999 of 1000 is 99%, never 100%."""
    assert Usage(prompt_tokens=1000, cached_tokens=999).figures(True).endswith("999 cached (99%)")
    assert Usage(prompt_tokens=3, cached_tokens=2).figures(True).endswith("2 cached (66%)")
