"""The compaction records (Pass 7, Task 2): numbers and codes only."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from wocai.runtime.loop import LoopEvent
from wocai.store.runstate import (
    CompactionRecord,
    StageCompaction,
    StageState,
    compaction_failure_words,
)
from wocai.store.transcript import Step, TurnRecord
from wocai.store.author import Author


def test_a_run_json_without_compactions_loads_with_an_empty_list() -> None:
    state = StageState.model_validate({"folder": "10-extract"})
    assert state.compactions == []


def test_a_stage_compaction_holds_numbers_and_codes_only() -> None:
    record = StageCompaction(
        attempt=1,
        iteration=37,
        trigger="estimate",
        messages=42,
        span_tokens=20_000,
        summary_tokens=1_800,
        outcome="done",
    )
    assert set(record.model_dump()) == {
        "attempt",
        "iteration",
        "trigger",
        "messages",
        "span_tokens",
        "summary_tokens",
        "usage",
        "usage_reported",
        "cache_reported",
        "outcome",
        "failure",
    }
    assert record.failure is None
    assert record.usage_reported is True
    assert record.cache_reported is False


def _record(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "iteration": 3,
        "trigger": "provider",
        "messages": 2,
        "span_tokens": 100,
        "summary_tokens": 0,
        "outcome": "failed",
    }
    base.update(changes)
    return base


def test_a_failure_code_outside_the_list_is_refused() -> None:
    with pytest.raises(ValidationError):
        CompactionRecord(**_record(failure="summary was bad"))  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        CompactionRecord(**_record(failure="model_error:Auth"))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("outcome", "failure"),
    [("failed", None), ("done", "cut"), ("done", "model_error:auth")],
)
def test_a_failed_outcome_holds_exactly_when_a_failure_is_set(
    outcome: str, failure: str | None
) -> None:
    with pytest.raises(ValidationError):
        CompactionRecord(**_record(outcome=outcome, failure=failure))  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        StageCompaction(attempt=1, **_record(outcome=outcome, failure=failure))  # type: ignore[arg-type]


def test_a_done_record_with_no_failure_and_a_failed_record_with_one_load() -> None:
    assert CompactionRecord(**_record(outcome="done", failure=None)).failure is None  # type: ignore[arg-type]
    assert CompactionRecord(**_record(outcome="failed", failure="empty")).outcome == "failed"  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("code", "words"),
    [
        ("model_error:auth", "the summary call failed (auth)"),
        ("model_error:rate_limit", "the summary call failed (rate_limit)"),
        ("cut", "the summary was cut at the output limit"),
        ("stopped", "the provider stopped the summary call"),
        ("empty", "the summary was empty"),
        ("too_long", "the summary was longer than half of the messages that it replaces"),
    ],
)
def test_each_failure_code_has_its_words(code: str, words: str) -> None:
    assert compaction_failure_words(code) == words
    assert CompactionRecord(**_record(failure=code)).failure == code  # type: ignore[arg-type]


def test_an_unknown_failure_code_has_no_words() -> None:
    with pytest.raises(ValueError):
        compaction_failure_words("summary was bad")


def test_a_turn_record_keeps_its_compactions_without_an_attempt() -> None:
    record = TurnRecord(
        turn_id="t1",
        project="p",
        created_at="2026-10-18T00:00:00Z",
        requested_by=Author(kind="user", id="local"),
        user_text="hi",
        compactions=[CompactionRecord(**_record(outcome="done", failure=None))],  # type: ignore[arg-type]
    )
    restored = TurnRecord.model_validate_json(record.model_dump_json())
    assert len(restored.compactions) == 1
    assert "attempt" not in restored.compactions[0].model_dump()
    assert TurnRecord.model_validate(
        {k: v for k, v in record.model_dump().items() if k != "compactions"}
    ).compactions == []


def test_a_compact_step_is_a_step_kind() -> None:
    step = Step(kind="compact", iteration=4, text="Context compacted", is_error=False)
    assert step.kind == "compact"


def test_a_loop_event_of_kind_compact_carries_its_record() -> None:
    record = CompactionRecord(**_record(outcome="done", failure=None))  # type: ignore[arg-type]
    event = LoopEvent(
        kind="compact", iteration=3, detail="2 messages", compaction=record, summary="text"
    )
    assert event.compaction == record
    assert event.summary == "text"
    plain = LoopEvent(kind="iteration", iteration=1, detail="x")
    assert plain.compaction is None
    assert plain.summary is None
