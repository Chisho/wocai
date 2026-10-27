"""A reply cut at the model's output limit (SPEC §5, CR-013, BUG-040).

The fake LLM plays replies with `finish_reason == "length"`. The loop of an
Assistant turn must never take one for a final answer, must not run its tool
calls, must ask once to continue, and must fail on a second cut in a row.
Agent stages run through Copilot now (copilot-local Task 5). No token is
spent.
"""

import asyncio
from pathlib import Path

import pytest

from tests.local_runs import run_manager
from tests.fake_llm import ScriptedModel, cut, say, tool
from tests.user_helpers import set_assistant_model
from wocai.assistant.service import AssistantService
from wocai.models.types import Usage
from wocai.runtime.loop import CUT_NOTICE
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateStage
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.store import ProjectStore

USER = Author()
MAX_TOKENS = 2048
REASON = (
    "The model's reply was cut at its output limit two times in a row "
    f"(model 'fake', max_tokens {MAX_TOKENS}). Raise max_tokens for this model in "
    "Settings → Models, or ask for smaller steps."
)


class OneModel:
    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(
            label="fake", base_url="http://mock", model="fake-1",
            api_key="fake-api-key-1234567890", max_tokens=MAX_TOKENS,
        )
    )
    user_config = set_assistant_model(config, "fake")
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    return store, config, user_config


def assert_every_tool_call_has_a_result(conversation) -> None:
    """The API refuses a tool call that has no tool result."""
    answered = {m.tool_call_id for m in conversation if m.role == "tool"}
    for message in conversation:
        for call in message.tool_calls:
            assert call.id in answered, f"tool call {call.id} ({call.name}) has no result"


# -- an Assistant turn ----------------------------------------------------


def assistant(world, model, events=None):
    store, config, user_config = world
    models = OneModel(model)
    runs = run_manager(store=store, config=config)
    return AssistantService(
        store=store, config=config, user_config=user_config, runs=runs,
        models=models, emit=None,
    )


async def run_turn(world, script):
    store, _, _ = world
    model = ScriptedModel(script, max_tokens=MAX_TOKENS)
    service = assistant(world, model)
    await service.start("demo", "do the work", USER)
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)
    return model, service.list_turns("demo")[0], store.project_root("demo") / "assistant"


async def test_a_cut_assistant_reply_is_not_a_final_answer(world):
    model, turn, folder = await run_turn(
        world,
        [
            cut(tool("add_node", type="agent", name="cutagent")),
            say("Done after the second try."),
        ],
    )
    assert turn.status == "finished"
    assert turn.reply_text == "Done after the second try."
    assert "cutagent" not in {n.label for n in world[0].get_project("demo").canvas.nodes}
    log = (folder / "assistant.log").read_text(encoding="utf-8")
    assert log.count("[cut]") == 1 and f"{MAX_TOKENS} tokens" in log
    assert model.calls[1][-1].content == CUT_NOTICE
    for conversation in model.calls:
        assert_every_tool_call_has_a_result(conversation)


async def test_two_cut_assistant_replies_fail_the_turn(world):
    model, turn, folder = await run_turn(
        world,
        [cut(say("", prompt=100, completion=40)), cut(say("", prompt=130, completion=60))],
    )
    assert turn.usage == Usage(prompt_tokens=230, completion_tokens=100)
    assert turn.context_tokens == 130
    assert turn.messages == [], "a cut reply with no words adds no empty entry"
    assert turn.status == "failed"
    assert turn.reason == REASON
    assert turn.reply_text is None
    assert len(model.calls) == 2
    assert (folder / "assistant.log").read_text(encoding="utf-8").count("[cut]") == 2
    kept = world[0].read_file("demo", "assistant/transcript.jsonl").text
    assert "two times in a row" in kept


async def test_an_assistant_turn_cut_good_cut_does_not_fail(world):
    model, turn, _ = await run_turn(
        world,
        [
            cut(say("one")),
            tool("get_canvas"),
            cut(say("two")),
            say("All done."),
        ],
    )
    assert turn.status == "finished" and turn.reply_text == "All done."


async def test_a_key_in_a_cut_assistant_reply_never_reaches_the_record(world):
    key = "fake-api-key-1234567890"
    model, turn, folder = await run_turn(world, [cut(say(f"my key is {key}")), say("Done.")])
    assert turn.status == "finished"
    text = "\n".join(m.content or "" for m in model.calls[1])
    assert "[redacted]" in text and key not in text
    for name in ("transcript.jsonl", "transcript.md", "assistant.log"):
        assert key not in (folder / name).read_text(encoding="utf-8"), name
    assert all(key not in message for message in turn.messages)
