"""A reply cut at the model's output limit (SPEC §5, CR-013, BUG-040).

The fake LLM plays replies with `finish_reason == "length"`. The shared loop
must never take one for a final answer, must not run its tool calls, must ask
once to continue, and must fail on a second cut in a row. No token is spent.
"""

import asyncio
import re
from pathlib import Path

import pytest

from tests.env_helpers import ready_env, run_managers
from tests.fake_llm import ScriptedModel, commentary, cut, finish, say, tool
from tests.user_helpers import set_assistant_model
from tests.worker_harness import worker_client
from wocai.assistant.service import AssistantService
from wocai.models.types import ChatResponse, Message, Usage
from wocai.runtime.loop import CUT_NOTICE, NUDGE
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateStage, UpdateAgentSettings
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
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake", budgets={}), USER
    )
    await ready_env(store, "demo")
    return store, config, user_config


def with_run_folder(make_reply):
    def reply(messages):
        found = re.search(r"run folder for this run is (\S+)", messages[1].content or "")
        assert found, "the stage context no longer names the run folder"
        return make_reply(found.group(1).rstrip("."))

    return reply


async def run_stage(world, script):
    store, config, _ = world
    model = ScriptedModel(script, max_tokens=MAX_TOKENS)
    runner, _ = run_managers(
        store=store, config=config, models=OneModel(model), executor=worker_client()
    )
    state = await runner.start("demo", "extractor", USER)
    await asyncio.gather(*list(runner._tasks.values()), return_exceptions=True)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    root = store.project_root("demo") / "agents" / "extractor" / "runs" / state.run_id
    return model, final, root


def assert_every_tool_call_has_a_result(conversation) -> None:
    """The API refuses a tool call that has no tool result."""
    answered = {m.tool_call_id for m in conversation if m.role == "tool"}
    for message in conversation:
        for call in message.tool_calls:
            assert call.id in answered, f"tool call {call.id} ({call.name}) has no result"


# -- an agent stage -----------------------------------------------------


async def test_a_cut_reply_is_not_run_and_the_stage_goes_on(world):
    model, final, root = await run_stage(
        world,
        [
            with_run_folder(lambda run: cut(tool("write_file", path=f"{run}/cut.csv", text="id,"))),
            with_run_folder(lambda run: tool("write_file", path=f"{run}/good.csv", text="id\n1\n")),
            with_run_folder(lambda run: finish([f"{run}/good.csv"], "Wrote one file.")),
        ],
    )
    assert final.status == "finished"
    assert final.stages[0].ended_by == "finish_stage"
    assert not (root / "cut.csv").exists(), "the tool call of a cut reply was run"
    assert (root / "good.csv").is_file()

    log = (root / "run.log").read_text(encoding="utf-8")
    cut_lines = [line for line in log.splitlines() if "[cut]" in line]
    assert len(cut_lines) == 1
    assert f"{MAX_TOKENS} tokens" in cut_lines[0] and "fake" in cut_lines[0]
    assert "1 tool call(s) not run" in cut_lines[0]
    assert log.count("[tool_call]") == 2, "only the two complete replies ran a tool"

    # The model was asked, once, to continue in shorter steps.
    second = model.calls[1]
    assert second[-1].role == "user" and second[-1].content == CUT_NOTICE
    assert all(m.content != NUDGE for m in second), "a cut reply is not nudged"
    assert sum(1 for m in model.calls[-1] if m.content == CUT_NOTICE) == 1


async def test_two_cuts_in_a_row_fail_the_stage_as_a_model_error(world):
    model, final, root = await run_stage(
        world,
        [
            cut(say("Part one", prompt=100, completion=40)),
            cut(say("Part two", prompt=130, completion=60)),
        ],
    )
    assert final.status == "failed"
    stage = final.stages[0]
    assert stage.status == "failed" and stage.ended_by == "model_error"
    assert stage.reason == REASON
    assert len(model.calls) == 2
    # Both cut calls were paid for, and both are counted.
    spent = Usage(prompt_tokens=230, completion_tokens=100)
    assert stage.usage == spent and final.usage == spent
    assert stage.iterations == 2

    log = (root / "run.log").read_text(encoding="utf-8")
    assert log.count("[cut]") == 2
    report = (root / "run-report.md").read_text(encoding="utf-8")
    assert "max_tokens" in report


async def test_a_complete_reply_between_two_cuts_resets_the_count(world):
    model, final, root = await run_stage(
        world,
        [
            cut(say("one")),
            with_run_folder(lambda run: tool("write_file", path=f"{run}/a.csv", text="id")),
            cut(say("two")),
            finish([], "Done."),
        ],
    )
    assert final.stages[0].ended_by == "finish_stage"
    assert final.status == "finished"
    assert (root / "run.log").read_text(encoding="utf-8").count("[cut]") == 2


async def test_the_next_request_holds_no_tool_call_without_a_result(world):
    model, final, _ = await run_stage(
        world,
        [
            with_run_folder(
                lambda run: cut(
                    commentary("write_file", text="I will write the file", path=f"{run}/a.csv")
                )
            ),
            finish([], "Done."),
        ],
    )
    assert final.stages[0].ended_by == "finish_stage"
    for conversation in model.calls:
        assert_every_tool_call_has_a_result(conversation)
    kept = [m for m in model.calls[1] if m.role == "assistant"]
    assert [m.content for m in kept] == ["I will write the file"]
    assert kept[0].tool_calls == []


async def test_a_cut_reply_with_no_words_leaves_no_assistant_message(world):
    model, final, _ = await run_stage(
        world,
        [
            ChatResponse(message=Message(role="assistant"), finish_reason="length"),
            finish([], "Done."),
        ],
    )
    assert final.stages[0].ended_by == "finish_stage"
    assert [m.role for m in model.calls[1] if m.role == "assistant"] == []
    assert model.calls[1][-1].content == CUT_NOTICE


async def test_a_cut_reply_then_a_plain_reply_then_a_cut_reply_goes_on(world):
    """A plain reply with no tool call is a complete reply: it gets the
    ordinary nudge, and it resets the count of cuts."""
    model, final, root = await run_stage(
        world,
        [cut(say("one")), say("A complete reply with no tool call."), cut(say("two")), finish([], "Done.")],
    )
    assert final.stages[0].ended_by == "finish_stage"
    assert model.calls[1][-1].content == CUT_NOTICE
    assert model.calls[2][-1].content == NUDGE
    assert model.calls[3][-1].content == CUT_NOTICE
    assert all(m.content != NUDGE for m in model.calls[1])
    assert (root / "run.log").read_text(encoding="utf-8").count("[cut]") == 2


async def test_a_key_in_a_cut_reply_is_redacted_before_the_model_reads_it_again(world):
    key = "fake-api-key-1234567890"
    model, final, root = await run_stage(
        world, [cut(say(f"my key is {key}")), finish([], "Done.")]
    )
    assert final.stages[0].ended_by == "finish_stage"
    text = "\n".join(m.content or "" for m in model.calls[1])
    assert "[redacted]" in text and key not in text
    for name in ("run.log", "run-report.md", "run.json"):
        assert key not in (root / name).read_text(encoding="utf-8"), name


async def test_resuming_after_a_cut_failure_tells_the_stage_why(world):
    store, config, _ = world
    first = ScriptedModel([cut(say("one")), cut(say("two"))], max_tokens=MAX_TOKENS)
    runner, _ = run_managers(
        store=store, config=config, models=OneModel(first), executor=worker_client()
    )
    state = await runner.start("demo", "extractor", USER)
    await asyncio.gather(*list(runner._tasks.values()), return_exceptions=True)

    second = ScriptedModel([finish([], "Worked this time.")])
    runner._models = OneModel(second)
    await runner.resume("demo", "extractor", state.run_id, USER)
    await asyncio.gather(*list(runner._tasks.values()), return_exceptions=True)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished" and final.stages[0].attempts == 2
    context = "\n".join(m.content or "" for m in second.calls[0])
    assert "ended_by: model_error" in context
    assert REASON in context


# -- an Assistant turn ----------------------------------------------------


def assistant(world, model, events=None):
    store, config, user_config = world
    models = OneModel(model)
    runs, environments = run_managers(
        store=store, config=config, models=models, executor=worker_client()
    )
    return AssistantService(
        store=store, config=config, user_config=user_config, runs=runs,
        environments=environments, models=models, emit=None,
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
