import json
from pathlib import Path

import pytest

from tests.mock_openai import MockOpenAI, ok_tool_call
from tests.fake_llm import ScriptedModel, batch, boom, fail, finish, say, tool, unmetered
from tests.local_runs import local_executor
from wocai.models.openai_compat import OpenAICompatAdapter
from wocai.models.types import Message, ModelError
from wocai.runtime.loop import Budget, run_loop
from wocai.runtime.scope import AgentScope
from wocai.runtime.tools import AgentToolset
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateRunFolder
from wocai.store.store import ProjectStore
from wocai.runtime.scripts import ScriptLimits
from wocai.tooltypes import ScriptStreams, ToolResult, ToolSpec

RUN = "agents/extractor/runs/r1"
START = [Message(role="user", content="Run stage 10.")]
KEY = "sk-loop-leak-0123456789"


class RecordingToolset:
    """A toolset that records calls and returns canned results, so the loop's
    own behavior is tested without dragging in disk or subprocesses."""

    def __init__(self, results: dict[str, ToolResult]) -> None:
        self.results = results
        self.dispatched: list[str] = []
        self.dispatched_arguments: dict[str, str] = {}
        """The last call's own `arguments`, by tool name — so a test can tell
        whether dispatch received the loop's redacted call or the model's
        raw one (Phase 8B fix round 1, F1)."""

    def specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(name=name, description=name, parameters={"type": "object"})
            for name in self.results
        ]

    async def dispatch(self, call):
        self.dispatched.append(call.name)
        self.dispatched_arguments[call.name] = call.arguments
        return self.results[call.name]


def plain_budget(**overrides) -> Budget:
    fields = {"max_iterations": 10, "stage_token_budget": 100_000}
    fields.update(overrides)
    return Budget(**fields)


async def test_the_loop_ends_when_the_model_finishes_the_stage():
    model = ScriptedModel([finish([f"{RUN}/out.csv"], "Wrote 5 rows.")])
    tools = RecordingToolset(
        {
            "finish_stage": ToolResult(
                content="Stage finished.",
                terminal="finish",
                outputs=[f"{RUN}/out.csv"],
                report="Wrote 5 rows.",
            )
        }
    )
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=plain_budget(),
    )
    assert outcome.status == "finished"
    assert outcome.outputs == [f"{RUN}/out.csv"]
    assert outcome.report == "Wrote 5 rows."
    assert outcome.iterations == 1


async def test_the_loop_ends_when_the_model_fails_the_stage():
    model = ScriptedModel([fail("three parsers", "a text-layer PDF")])
    tools = RecordingToolset(
        {
            "fail_stage": ToolResult(
                content="Stage failed.",
                terminal="fail",
                report="Tried: three parsers\nNeeded: a text-layer PDF",
            )
        }
    )
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=plain_budget(),
    )
    assert outcome.status == "failed"
    assert "text-layer PDF" in outcome.reason


async def test_a_reply_with_no_tool_call_is_nudged_rather_than_ending_the_stage():
    """A model that narrates instead of acting is common and recoverable. The
    nudge is what turns it back into a tool call instead of ending the run."""
    model = ScriptedModel([say("Let me think about this."), finish([], "Done.")])
    tools = RecordingToolset(
        {"finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="Done.")}
    )
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=plain_budget(),
    )
    assert outcome.status == "finished"
    assert outcome.iterations == 2
    nudged = model.calls[1]
    assert nudged[-1].role == "user"
    assert "tool" in (nudged[-1].content or "").lower()


async def test_the_iteration_limit_stops_a_runaway_loop():
    model = ScriptedModel([say("thinking")] * 3)
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=RecordingToolset({}),
        redact=lambda text: text,
        budget=plain_budget(max_iterations=3),
    )
    assert outcome.status == "iterations_exhausted"
    assert outcome.iterations == 3
    assert "3" in outcome.reason


async def test_an_unset_rail_never_stops_the_loop():
    """`None` is "no limit": the loop runs past what any number would allow
    and ends only when the model finishes the stage."""
    model = ScriptedModel([say("thinking")] * 12 + [finish([], "Done.")])
    tools = RecordingToolset({"finish_stage": ToolResult(content="Stage finished.", terminal="finish")})
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=Budget(max_iterations=None, stage_token_budget=None),
    )
    assert outcome.status == "finished"
    assert outcome.iterations == 13


async def test_the_token_budget_stops_the_loop_before_the_next_call():
    """Checked BEFORE calling, so a breach costs nothing extra — the point of a
    budget is not to notice overspending after paying for it."""
    model = ScriptedModel([say("a", prompt=60, completion=40), say("b")])
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=RecordingToolset({}),
        redact=lambda text: text,
        budget=plain_budget(stage_token_budget=100),
    )
    assert outcome.status == "budget_exhausted"
    assert len(model.calls) == 1
    assert outcome.usage.total == 100
    assert "100" in outcome.reason


async def test_usage_is_summed_across_every_call():
    model = ScriptedModel([say("a", prompt=10, completion=5), finish([], "done")])
    tools = RecordingToolset(
        {"finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="done")}
    )
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=plain_budget(),
    )
    assert outcome.usage.prompt_tokens == 20
    assert outcome.usage.completion_tokens == 10
    assert outcome.usage_known is True


async def test_an_unmetered_provider_says_so_and_falls_back_to_the_iteration_rail():
    """CR-002 delta I. Reporting 0 tokens for a provider that never told us
    would be the spend counter lying, which is the same defect class as a
    lying canvas."""
    model = ScriptedModel([unmetered("thinking")] * 2)
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=RecordingToolset({}),
        redact=lambda text: text,
        budget=plain_budget(max_iterations=2, stage_token_budget=1),
    )
    assert outcome.usage_known is False
    assert outcome.status == "iterations_exhausted"  # not budget_exhausted
    assert outcome.usage.total == 0


async def test_several_tool_calls_in_one_reply_run_in_order():
    model = ScriptedModel(
        [batch(("read_file", {"path": "a"}), ("read_file", {"path": "b"})), finish([], "d")]
    )
    tools = RecordingToolset(
        {
            "read_file": ToolResult(content="content"),
            "finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="d"),
        }
    )
    await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=plain_budget(),
    )
    assert tools.dispatched == ["read_file", "read_file", "finish_stage"]


async def test_a_terminal_tool_ends_the_batch_and_later_calls_are_not_run():
    """CR-002 delta J. Any other rule lets a stage finish and then keep writing."""
    model = ScriptedModel(
        [batch(("finish_stage", {}), ("write_file", {"path": "x", "text": "y"}))]
    )
    tools = RecordingToolset(
        {
            "finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="d"),
            "write_file": ToolResult(content="written"),
        }
    )
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=plain_budget(),
    )
    assert tools.dispatched == ["finish_stage"]
    assert outcome.status == "finished"


async def test_a_model_error_is_not_swallowed():
    """Infrastructure breakage is one of SPEC §5's three run-ending causes, and
    the loop is not the place that decides what to do about it."""
    model = ScriptedModel([boom("unreachable", "provider is down")])
    with pytest.raises(ModelError) as exc:
        await run_loop(
            adapter=model,
            messages=list(START),
            toolset=RecordingToolset({}),
            redact=lambda text: text,
            budget=plain_budget(),
        )
    assert exc.value.kind == "unreachable"


async def test_the_observer_sees_the_loop_as_it_happens():
    seen: list[tuple[str, int]] = []

    async def observer(event) -> None:
        seen.append((event.kind, event.iteration))

    model = ScriptedModel([tool("read_file", path="a"), finish([], "done")])
    tools = RecordingToolset(
        {
            "read_file": ToolResult(content="content"),
            "finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="done"),
        }
    )
    await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=plain_budget(),
        observer=observer,
    )
    kinds = [kind for kind, _ in seen]
    assert kinds[0] == "iteration"
    assert "tool_call" in kinds and "tool_result" in kinds
    assert kinds[-1] == "end"


async def test_the_agent_recovers_from_a_crashing_script_without_the_run_failing(tmp_path: Path):
    """TASK-008's headline case, against the REAL toolset, executor and store.

    The model writes a broken script, runs it, gets a traceback back as a tool
    result, writes a fixed one, runs that, and finishes. Nothing about this is
    mocked except the model itself.
    """
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    author = Author(kind="agent_run", id="r1")
    await store.apply(CreateProject(name="demo"), Author())
    await store.apply(
        CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), Author()
    )
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), author)

    toolset = AgentToolset(
        store=store,
        scope=AgentScope(
            project_root=store.project_root("demo"),
            agent="extractor",
            run_id="r1",
            inputs=(),
            upstream=(),
        ),
        executor=local_executor(),
        limits=ScriptLimits(timeout_s=20, output_cap_bytes=16_384),
        project="demo",
        agent="extractor",
        run_id="r1",
        author=author,
        redact=lambda text: text,
        holds_secret=lambda text: False,
    )
    model = ScriptedModel(
        [
            tool(
                "write_file",
                path=f"{RUN}/build.py",
                text="rows = [1, 2, 3]\nopen('out.csv', 'w').write(rows)\n",
            ),
            tool("run_script", path=f"{RUN}/build.py"),
            tool(
                "write_file",
                path=f"{RUN}/build.py",
                text="rows = [1, 2, 3]\nopen('out.csv', 'w').write('\\n'.join(str(r) for r in rows))\n",
            ),
            tool("run_script", path=f"{RUN}/build.py"),
            finish(
                [f"{RUN}/out.csv"],
                "First attempt passed a list to write(); fixed it and reran.",
            ),
        ]
    )

    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=toolset,
        redact=lambda text: text,
        budget=plain_budget(),
    )

    assert outcome.status == "finished"
    assert outcome.outputs == [f"{RUN}/out.csv"]
    # The crash genuinely reached the model — otherwise "it recovered" is a
    # claim about a script that happened to be replaced, not about recovery.
    assert model.saw_tool_result_containing("TypeError")
    # And every file produced along the way is still there, failed attempt
    # included: that trail is the point (SPEC §5).
    # The script wrote in text mode, so Windows put CRLF in the file.
    assert store.read_file("demo", f"{RUN}/out.csv").text == "1\r\n2\r\n3"


async def test_a_text_reply_ends_the_loop_when_the_caller_asks_for_that():
    """Phase 3. An Assistant turn has no finish_stage: the Assistant is done
    when it talks to the user. Agents keep the nudge — the flag is opt-in."""
    model = ScriptedModel([say("Built the extractor and wired it.")])
    tools = RecordingToolset({})
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=plain_budget(),
        text_ends_loop=True,
    )
    assert outcome.status == "finished"
    assert outcome.report == "Built the extractor and wired it."
    assert outcome.iterations == 1
    assert tools.dispatched == []


async def test_the_flag_defaults_off_so_agents_are_still_nudged():
    model = ScriptedModel([say("thinking"), finish([], "Done.")])
    tools = RecordingToolset(
        {"finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="Done.")}
    )
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=plain_budget(),
    )
    assert outcome.status == "finished"
    assert outcome.iterations == 2


async def test_the_replied_event_carries_the_reply_text():
    """The panel shows what the Assistant said between tool calls; the
    observer is the only thing that sees the loop live."""
    seen: list = []

    async def observer(event) -> None:
        seen.append(event)

    model = ScriptedModel([say("I will read the report first.")])
    await run_loop(
        adapter=model,
        messages=list(START),
        toolset=RecordingToolset({}),
        redact=lambda text: text,
        budget=plain_budget(),
        observer=observer,
        text_ends_loop=True,
    )
    replied = [e for e in seen if e.kind == "iteration" and "replied" in e.detail]
    assert len(replied) == 1
    assert replied[0].content == "I will read the report first."
    calling = [e for e in seen if e.kind == "iteration" and "calling" in e.detail]
    assert calling[0].content is None


async def test_every_tool_result_and_emitted_line_is_redacted():
    """Phase 8B security I-4, fix round 1 (F1, F2). A configured key must not
    survive anywhere this loop hands text back to the model, to `messages`,
    or to an observer: a seeded message's content (the stage context —
    soul.md, rules.md, an Assistant system prompt — quoting a key by
    mistake), a tool call's own arguments, and a tool result's stdout/stderr,
    whichever one carried it in."""
    seeded = [
        Message(role="system", content=f"Some rules mention the key {KEY} by mistake."),
        Message(role="user", content="Run stage 10."),
    ]
    model = ScriptedModel([tool("leak", path=KEY), finish([], "done")])
    tools = RecordingToolset(
        {
            "leak": ToolResult(content=f"stdout:\n{KEY}\nstderr:\n{KEY}"),
            "finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="done"),
        }
    )
    lines: list[str] = []

    async def observer(event) -> None:
        lines.append(event.detail)

    messages = list(seeded)
    await run_loop(
        adapter=model,
        messages=messages,
        toolset=tools,
        redact=lambda text: text.replace(KEY, "[redacted]"),
        budget=plain_budget(),
        observer=observer,
    )

    # The seeded system message is redacted in place, before the first call.
    assert messages[0].content == "Some rules mention the key [redacted] by mistake."
    for message in messages:
        assert KEY not in (message.content or "")
        for call in message.tool_calls:
            assert KEY not in call.arguments
    assert not any(KEY in line for line in lines)
    leak_result = next(m for m in messages if m.role == "tool" and "[redacted]" in (m.content or ""))
    assert leak_result.content == "stdout:\n[redacted]\nstderr:\n[redacted]"
    tool_call_lines = [line for line in lines if line.startswith("leak ")]
    assert tool_call_lines and "[redacted]" in tool_call_lines[0]
    # The dispatched call itself carried the redacted arguments, not the raw
    # ones — a tool never receives what the model must never keep saying.
    assert tools.dispatched_arguments["leak"] == '{"path": "[redacted]"}'


async def test_the_streams_of_a_result_reach_the_observer_redacted_and_never_the_model():
    """R4: the loop gives a result's streams to the observer only. It
    redacts them itself, whatever the toolset did, and never puts them
    into `messages`."""
    model = ScriptedModel([tool("run_script", path="x.py"), finish([], "done")])
    tools = RecordingToolset(
        {
            "run_script": ToolResult(
                content="x.py finished with exit code 0.",
                streams=ScriptStreams(
                    stdout=f"key {KEY}\n",
                    stderr="",
                    stdout_truncated=False,
                    stderr_truncated=False,
                ),
            ),
            "finish_stage": ToolResult(content="ok", terminal="finish", outputs=[], report="done"),
        }
    )
    events = []

    async def observer(event) -> None:
        events.append(event)

    messages = list(START)
    await run_loop(
        adapter=model,
        messages=messages,
        toolset=tools,
        redact=lambda text: text.replace(KEY, "[redacted]"),
        budget=plain_budget(),
        observer=observer,
    )

    carrying = [event for event in events if event.streams is not None]
    assert [event.kind for event in carrying] == ["tool_result"]
    assert carrying[0].streams.stdout == "key [redacted]\n"
    assert all("key " not in (message.content or "") for message in messages)


async def test_a_finished_stages_report_is_redacted_too():
    """F2: `finish_stage`'s report lands in run-report.md, a project file —
    the loop must not leave a key readable there even though `report` is a
    separate field from `content`."""
    model = ScriptedModel([tool("finish_stage", outputs=[], report=f"Wrote it using {KEY}.")])
    tools = RecordingToolset(
        {
            "finish_stage": ToolResult(
                content="ok", terminal="finish", outputs=[], report=f"Wrote it using {KEY}."
            )
        }
    )
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text.replace(KEY, "[redacted]"),
        budget=plain_budget(),
    )
    assert outcome.status == "finished"
    assert KEY not in outcome.report
    assert "[redacted]" in outcome.report


async def test_a_failed_stages_reason_is_redacted_when_it_falls_back_to_the_report():
    """F2, the `reason` fallback path: a fail_stage call with no report at all
    falls back to the (redacted) tool content for `reason`."""
    model = ScriptedModel([tool("fail_stage", tried="everything", needed=KEY)])
    tools = RecordingToolset(
        {"fail_stage": ToolResult(content=f"Needed: {KEY}", terminal="fail")}
    )
    outcome = await run_loop(
        adapter=model,
        messages=list(START),
        toolset=tools,
        redact=lambda text: text.replace(KEY, "[redacted]"),
        budget=plain_budget(),
    )
    assert outcome.status == "failed"
    assert KEY not in outcome.reason
    assert "[redacted]" in outcome.reason


def _mock_adapter(mock):
    async def sleep(seconds: float) -> None:
        pass

    return OpenAICompatAdapter(
        label="mock", base_url="http://mock", model="mock-1", api_key="mock-key-0123456789",
        temperature=0.2, max_tokens=256, client=mock.client(), sleep=sleep,
    )


def _tools_bytes(raw: bytes) -> bytes:
    """The exact bytes of the request's `tools` array, as sent."""
    start = raw.index(b'"tools":') + len(b'"tools":')
    text = raw.decode("utf-8")
    # Characters and bytes agree here: the request is plain ASCII.
    _, end = json.JSONDecoder().raw_decode(text, start)
    return raw[start:end]


async def test_the_serialized_tools_are_byte_identical_on_every_call():
    """R3: the tool specs are part of the cached prefix, so their bytes on
    the wire do not change between the calls of one stage."""
    mock = MockOpenAI()
    mock.push(
        ok_tool_call("read_file", '{"path": "a.txt"}', call_id="c1"),
        ok_tool_call("read_file", '{"path": "b.txt"}', call_id="c2"),
        ok_tool_call("finish_stage", "{}", call_id="c3"),
    )
    tools = RecordingToolset(
        {
            "read_file": ToolResult(content="text"),
            "finish_stage": ToolResult(content="ok", terminal="finish", report="done"),
        }
    )
    await run_loop(
        adapter=_mock_adapter(mock),
        messages=list(START),
        toolset=tools,
        redact=lambda text: text,
        budget=plain_budget(),
    )
    assert len(mock.raw_bodies) == 3
    sent = [_tools_bytes(raw) for raw in mock.raw_bodies]
    assert sent[0] and sent[0] == sent[1] == sent[2]


async def test_tool_call_arguments_go_back_as_the_raw_string_the_model_gave():
    """G2: the arguments the model sent are replayed as its own string —
    spacing and key order kept — after redaction only, never parsed and
    serialized again (which would change the bytes of the cached prefix)."""
    raw_arguments = '{ "path" :"a.txt",  "note": "' + KEY + '" ,"b":1 }'
    mock = MockOpenAI()
    mock.push(
        ok_tool_call("read_file", raw_arguments, call_id="c1"),
        ok_tool_call("finish_stage", "{}", call_id="c2"),
    )
    tools = RecordingToolset(
        {
            "read_file": ToolResult(content="text"),
            "finish_stage": ToolResult(content="ok", terminal="finish", report="done"),
        }
    )
    await run_loop(
        adapter=_mock_adapter(mock),
        messages=list(START),
        toolset=tools,
        redact=lambda text: text.replace(KEY, "[redacted]"),
        budget=plain_budget(),
    )
    second = json.loads(mock.raw_bodies[1])
    replayed = second["messages"][1]["tool_calls"][0]["function"]["arguments"]
    assert replayed == raw_arguments.replace(KEY, "[redacted]")
    assert KEY.encode() not in mock.raw_bodies[1]
