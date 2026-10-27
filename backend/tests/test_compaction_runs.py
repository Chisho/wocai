"""Context compaction in an Assistant turn (Pass 7, Task 8), under the fake
LLM. No test here spends a token. Agent stages run through Copilot now and
have no compaction (copilot-local Task 5).

The world: a 4,096-token context window, so the compaction trigger is
round(0.8 × 4096) = 3,277 tokens; masking off; `keep_recent` 1; three
workspace parts of about 6,000 characters.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from tests.local_runs import run_manager
from tests.fake_llm import ScriptedModel, boom, cut, say, summary, tool
from tests.user_helpers import set_assistant_model
from wocai.assistant.service import AssistantService
from wocai.models.types import ChatResponse, Usage
from wocai.runtime.compaction import SUMMARY_FRAME
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateStage, WriteFile
from wocai.store.config import AppSettings, Compaction, ConfigStore, Defaults, Masking, ModelEntry
from wocai.store.store import ProjectStore
from wocai.store.transcript import TurnView
from wocai.store.user_config import UserConfigStore

USER = Author()
KEY = "fake-api-key-1234567890"
COMPACTION = Compaction(enabled=True, trigger_ratio=0.8, keep_recent=1, max_per_attempt=3)
NO_MASKING = Masking(enabled=False, trigger_ratio=0.6, keep_recent=5, min_clear_tokens=0)


async def make_world(tmp_path: Path, **entry_fields):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    fields = dict(
        label="fake", base_url="http://mock", model="fake-1", api_key=KEY, context_window=4_096
    )
    fields.update(entry_fields)
    config.save_model(ModelEntry(**fields))
    config.save_app_settings(
        AppSettings(defaults=Defaults(masking=NO_MASKING, compaction=COMPACTION))
    )
    set_assistant_model(config, "fake")
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(
        CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER
    )
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    for n in range(3):
        await store.apply(
            WriteFile(
                project="demo",
                path=f"agents/extractor/workspace/part{n}.txt",
                text=f"part {n}\n" + ("y" * 99 + "\n") * 60,
            ),
            USER,
        )
    return store, config


@pytest.fixture
async def world(tmp_path: Path):
    return await make_world(tmp_path)


class OneModel:
    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


def files_holding(root: Path, needle: str) -> list[str]:
    return [
        str(path.relative_to(root))
        for path in root.rglob("*")
        if path.is_file() and needle.encode() in path.read_bytes()
    ]


# -- the Assistant (Task 8) -------------------------------------------
#
# The same world. A turn reads part0 ten times: each read is one step of
# about 1,500 tokens. The first nine calls report a prompt of 10 tokens and
# the tenth reports 3,500, so the estimate goes above the 3,277-token
# trigger only at call 11. The span is then the first nine steps (18
# messages); the tenth stays (keep_recent 1). The summary is 38 characters:
# about 9 tokens.

SHORT = "## Task state\nPart 0 was read 9 times."
PART0 = "agents/extractor/workspace/part0.txt"


def turn_script(*, last_prompt: int = 1_234) -> list[ChatResponse]:
    return [
        *[tool("read_file", path=PART0, prompt=10) for _ in range(9)],
        tool("read_file", path=PART0, prompt=3_500),
        say("I read part 0 ten times.", prompt=last_prompt),
    ]


class Turns:
    """An Assistant service on the world. It keeps each view that it sent,
    so a test can read the live steps of a turn."""

    def __init__(self, world, model) -> None:
        store, config = world
        self.store = store
        self.views: list[TurnView] = []
        runs = run_manager(store=store, config=config)

        async def emit(project: str, view: TurnView) -> None:
            self.views.append(view)

        self.service = AssistantService(
            store=store, config=config, user_config=UserConfigStore(config), runs=runs,
            models=OneModel(model), emit=emit,
        )

    async def turn(self, text: str = "read part 0 ten times"):
        started = await self.service.start("demo", text, USER)
        await asyncio.gather(*list(self.service._tasks.values()), return_exceptions=True)
        (turn,) = [t for t in self.service.list_turns("demo") if t.turn_id == started.turn_id]
        return turn

    def live_steps(self):
        return self.views[-1].steps

    def assistant_file(self, name: str) -> str:
        return (self.store.project_root("demo") / "assistant" / name).read_text(encoding="utf-8")


async def test_an_assistant_turn_compacts_and_shows_a_compact_step(world):
    model = ScriptedModel(turn_script(), summaries=[summary(SHORT, prompt=700, completion=40)])
    turns = Turns(world, model)
    turn = await turns.turn()

    assert turn.status == "finished", turn.reason
    assert len(SHORT) // 4 == 9
    live_steps = turns.live_steps()
    assert [s.text for s in live_steps if s.kind == "compact"] == [
        "Context compacted: 18 messages → summary of about 9 tokens"
    ]
    (step,) = [s for s in live_steps if s.kind == "compact"]
    assert (step.iteration, step.is_error, step.tool) == (11, False, None)

    assistant_log = turns.assistant_file("assistant.log")
    assert "[compact]" in assistant_log and "    summary | " in assistant_log
    lines = assistant_log.splitlines()
    (at,) = [i for i, line in enumerate(lines) if "[compact]" in line]
    assert lines[at].endswith("[compact] #11 18 messages → summary of about 9 tokens [700p/40c]")
    assert lines[at + 1 : at + 3] == [f"    summary | {line}" for line in SHORT.splitlines()]

    (record,) = turn.compactions
    assert "attempt" not in record.model_dump()
    assert (record.iteration, record.trigger, record.outcome) == (11, "estimate", "done")
    assert (record.messages, record.summary_tokens) == (18, 9)
    assert record.usage == Usage(prompt_tokens=700, completion_tokens=40)
    # The request of call 11 is the head, the summary message and the tail.
    head = len(model.calls[0])
    assert model.calls[10][head].content == f"{SUMMARY_FRAME}\n\n{SHORT}"
    assert len(model.calls[10]) == head + 1 + 2
    # The summary text is in assistant.log only. The transcript gives the
    # compaction as numbers.
    for name in ("transcript.jsonl", "transcript.md"):
        assert "Part 0 was read 9 times." not in turns.assistant_file(name), name
    assert "Context compacted: 1 time (18 messages)." in turns.assistant_file("transcript.md")
    assert all("Part 0 was read" not in s.text for s in live_steps)


async def test_a_key_in_a_turn_summary_is_redacted_in_assistant_log_and_never_in_the_transcript(world):
    leaked = f"## Task state\nThe key is {KEY} in part0."
    model = ScriptedModel(turn_script(), summaries=[summary(leaked)])
    turns = Turns(world, model)
    turn = await turns.turn()

    assert turn.status == "finished", turn.reason
    assert turn.compactions[0].outcome == "done"
    assistant_log = turns.assistant_file("assistant.log")
    assert "    summary | The key is [redacted] in part0." in assistant_log
    assert KEY not in assistant_log
    for name in ("transcript.jsonl", "transcript.md"):
        assert KEY not in turns.assistant_file(name), name
    (step,) = [s for s in turns.live_steps() if s.kind == "compact"]
    assert KEY not in step.text
    assert files_holding(turns.store.project_root("demo"), KEY) == []


async def test_the_summary_call_never_sets_the_context_meter(world):
    model = ScriptedModel(
        turn_script(last_prompt=1_234), summaries=[summary(SHORT, prompt=99_999, completion=40)]
    )
    turn = await Turns(world, model).turn()

    assert turn.status == "finished", turn.reason
    assert turn.compactions[0].outcome == "done"
    model_last_main_prompt = 1_234
    assert turn.context_tokens != 99_999 and turn.context_tokens == model_last_main_prompt


async def test_the_turn_usage_includes_the_summary_call(world):
    script = turn_script()
    replies = [summary(SHORT, prompt=700, completion=40)]
    every = Usage()
    for reply in [*script, *replies]:
        every = every + reply.usage
    model = ScriptedModel(script, summaries=replies)
    turn = await Turns(world, model).turn()

    assert turn.status == "finished", turn.reason
    assert turn.usage == every and turn.usage_known
    # A summary call is not an iteration.
    assert turn.iterations == len(model.calls) == 11


async def test_the_earlier_turns_stay_in_the_head_of_every_request(world):
    model = ScriptedModel(
        [say("Hello, I am ready.", prompt=10), *turn_script()],
        summaries=[summary(SHORT, prompt=700, completion=40)],
    )
    turns = Turns(world, model)
    first = await turns.turn("hello there")
    assert first.status == "finished" and first.compactions == []
    second = await turns.turn()
    assert second.status == "finished", second.reason
    assert len(second.compactions) == 1

    calls = model.calls[1:]
    head = len(calls[0])
    # The earlier turn is in the head of turn 2.
    assert any("Hello, I am ready." in (m.content or "") for m in calls[0])
    assert any("hello there" in (m.content or "") for m in calls[0])
    for request in calls:
        assert request[:head] == calls[0]
    # The compaction changes the request first at index `head`.
    assert calls[-1][head].content == f"{SUMMARY_FRAME}\n\n{SHORT}"
    # The span is after the head: the earlier turn is not summarized.
    (request,) = model.summary_calls
    rendered = request[1].content or ""
    assert "Hello, I am ready." not in rendered and "hello there" not in rendered


async def test_a_failed_compaction_step_names_the_failure_and_is_an_error(world):
    model = ScriptedModel(turn_script(), summaries=[cut(summary(SHORT))])
    turns = Turns(world, model)
    turn = await turns.turn()

    # A failed summary on the proactive path does not end the turn.
    assert turn.status == "finished", turn.reason
    (step,) = [s for s in turns.live_steps() if s.kind == "compact"]
    assert step.text == "Context compaction failed: the summary was cut at the output limit"
    assert step.is_error is True
    (record,) = turn.compactions
    assert (record.outcome, record.failure) == ("failed", "cut")
    assert not any(SUMMARY_FRAME in (m.content or "") for m in model.calls[-1])

    assistant_log = turns.assistant_file("assistant.log")
    (line,) = [l for l in assistant_log.splitlines() if "[compact]" in l]
    assert line.endswith(
        "[compact] #11 18 messages → compaction failed: the summary was cut at the output limit "
        "[10p/5c]"
    )
    assert "    summary | " not in assistant_log
    assert (
        "Context compaction failed 1 time: the summary was cut at the output limit."
        in turns.assistant_file("transcript.md")
    )


async def test_a_failed_summary_call_with_no_spend_keeps_the_turn_spend_known(world):
    """Ruling R6, for a turn: a ModelError of the summary call adds no spend
    and keeps the spend known."""
    script = turn_script()
    every = Usage()
    for reply in script:
        every = every + reply.usage
    model = ScriptedModel(script, summaries=[boom("rate_limited")])
    turns = Turns(world, model)
    turn = await turns.turn()

    assert turn.status == "finished", turn.reason
    assert turn.usage == every and turn.usage_known
    (step,) = [s for s in turns.live_steps() if s.kind == "compact"]
    assert (step.text, step.is_error) == (
        "Context compaction failed: the summary call failed (rate_limited)", True,
    )
