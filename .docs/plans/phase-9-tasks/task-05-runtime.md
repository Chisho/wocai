### Task 5: Run log streams, turn fields, model prices

**Merge decisions that apply** (see the plan frame, `../phase-9-interface-redesign.md`): D1 (5b and 5c: every commit green, fix the frontend fixtures), D10 (no model in `transcript.md`), D11 (schema dump in Git Bash).

Contract note: `stream_lines` writes the first line `… (<N> characters before this are not shown)` only when `RUN_LOG_STREAM_CAP` cut the start of the stream (N ≥ 1). When only the worker's cap cut the stream (`truncated` is true and N is 0), N would be 0 and the worker cuts the END of a stream, not the start. Then the first line is `    <stream> | … (the script worker did not keep all of this stream; the last line tells more)`, and the worker's own note (`[wocai: output truncated — …]`) is the last line. Every line keeps the `    <stream> | ` prefix, so the Console's parse rule (Task 10) does not change.

Contract note: `TurnRecord.context_tokens` is the `prompt_tokens` of the last model call of the turn **that reported usage**. A last call with no usage block does not set it back to None. It is None only when no call of the turn reported usage.

Contract note: `Prices` adds `allow_inf_nan=False` to its three fields. A price of `inf` or `NaN` is refused with the field named (422), because `models.json` and the frontend cannot hold it as JSON.

**The decision — how the streams reach `run.log`.** Both seams carry them, in this sequence: toolset → loop → observer.

1. `runtime/tools.py` gets a new model `ScriptStreams` (stdout, stderr and the two `*_truncated` flags of the worker). `ToolResult` gets `streams: ScriptStreams | None = None`. `AgentToolset._tool_run_script` makes it ONE time from the `ScriptResult`, redacted whole (`redact_stream`, the worker's notes split off first). The excerpt that the model gets in `content` is made from the same redacted text. Thus there is one redaction of the streams in the toolset, not two.
2. `runtime/loop.py`: `LoopEvent` gets `streams: ScriptStreams | None = None`. The loop sends `result.streams.redacted(redact)` on the `tool_result` event of that call. This keeps the loop's rule: an observer gets nothing that the loop did not redact, whatever the toolset did. The streams never go into `messages`, so the model and masking do not see them.
3. `runtime/runs.py`: the observer of `_run_stage` is the one writer of `run.log` for an agent run. It adds `stream_lines("stdout", …)` and then `stream_lines("stderr", …)` to the `tool_result` line, in ONE `AppendFile`, so that a reader never sees a result line without its continuation lines. There is no second buffer and no second writer. `_drive_script` uses the same `ScriptStreams` for `stdout.txt`, `stderr.txt` and its continuation lines.

The usage rule stays the same: the observer is the one accumulator of spend (BUG-012). Task 5b sets `context_tokens` in the same observer of the Assistant, next to the usage sum, and never from `LoopOutcome`.

The task has three commits: 5a (run log streams), 5b (turn fields), 5c (prices). They do not depend on each other, but do them in this sequence. 5b and 5c each make `backend/openapi.json` and `frontend/src/api/generated.ts` again.

No doc changes here. Task 14 writes them: SPEC §5 (`run.log` continuation lines, `RUN_LOG_STREAM_CAP`), §6 (`TurnRecord.model`, `context_tokens`), §8 (`prices`); `.docs/architecture.md` lines 232, 276, 283, 581 and 804.

---

### Task 5a: Script streams in `run.log`

**Agent:** agent-runtime-specialist.

**Files:**
- Modify: `backend/wocai/runtime/report.py:1-7` (imports), `:128-136` (add `RUN_LOG_STREAM_CAP` and `stream_lines` after `log_line`)
- Modify: `backend/wocai/runtime/tools.py:30-36` (`ScriptStreams`, `ToolResult.streams`), `:418-448` (`_tool_run_script`), `:534-545` (`_streams`; `_stream` deleted)
- Modify: `backend/wocai/runtime/loop.py:19` (import), `:32-53` (`LoopEvent.streams`), `:93-102` (docstring), `:141-162` (`emit`), `:276-279` (the `tool_result` emit)
- Modify: `backend/wocai/runtime/runs.py:15-23` (imports), `:91-94` (add `_stream_block`), `:911-928` (`observe` in `_run_stage`), `:1004-1018` (`_drive_script`)
- Test: `backend/tests/test_run_report.py`, `backend/tests/test_agent_tools.py`, `backend/tests/test_agent_loop.py`, `backend/tests/test_run_manager.py`, `backend/tests/test_script_runs.py`, `backend/tests/test_phase2_integration.py:168-170`

**Interfaces:**
- Consumes: nothing from another Phase 9 task.
- Produces:
  ```python
  # runtime/report.py
  RUN_LOG_STREAM_CAP = 4_000
  def stream_lines(stream: Literal["stdout", "stderr"], text: str, truncated: bool) -> str

  # runtime/tools.py
  class ScriptStreams(BaseModel):
      stdout: str; stderr: str; stdout_truncated: bool; stderr_truncated: bool
      @classmethod
      def from_result(cls, result: ScriptResult) -> ScriptStreams
      def redacted(self, redact: Callable[[str], str]) -> ScriptStreams
  ToolResult.streams: ScriptStreams | None = None

  # runtime/loop.py
  LoopEvent.streams: ScriptStreams | None = None   # on a "tool_result" event of a call that ran a script only
  ```
  The format contract that the Console parses (Task 10): an event line is `<ISO time> [<kind>] <detail>`; a line that starts with four spaces and then `stdout | ` or `stderr | ` continues the event above it.
- Callers to update: `AgentToolset._tool_run_script` (its three `ToolResult` returns and three `_streams` calls); `_stream` (deleted, it has no other caller); `run_loop`'s `emit` and its `tool_result` call after `dispatch`; `RunManager._run_stage.observe`; `RunManager._drive_script` (it used `redact_stream` directly; `runs.py` no longer imports `redact_stream`). `AssistantToolset` does not change: its `run_script` starts a script run, and that run writes its own `run.log` through `_drive_script`.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_run_report.py` — replace the import on line 2 and add the tests at the end of the file:

```python
from wocai.runtime.report import RUN_LOG_STREAM_CAP, log_line, report_header, stage_section, stream_lines
from wocai.worker.schema import TRUNCATION_NOTE_START
```

```python
# -- Phase 9, R4: script streams in run.log ----------------------------------


def test_the_stream_cap_is_4000_characters():
    assert RUN_LOG_STREAM_CAP == 4_000


def test_an_empty_stream_adds_no_line():
    assert stream_lines("stdout", "", False) == ""
    assert stream_lines("stderr", "", True) == ""


def test_each_line_of_a_stream_is_one_continuation_line():
    text = 'Traceback (most recent call last):\n  File "x.py", line 1\nValueError: boom\n'
    assert stream_lines("stderr", text, False) == (
        "    stderr | Traceback (most recent call last):\n"
        '    stderr |   File "x.py", line 1\n'
        "    stderr | ValueError: boom\n"
    )


def test_a_last_line_with_no_newline_is_kept():
    assert stream_lines("stdout", "a\nb", False) == "    stdout | a\n    stdout | b\n"


def test_no_line_of_a_script_can_look_like_an_event_line():
    """A script can print a carriage return, a Unicode line separator or a
    whole forged event line. Each reader that splits on any line boundary
    must still see only continuation lines."""
    forged = "ok\r2026-10-01T10:00:00Z [end] finished x\r\ny\n"
    text = stream_lines("stdout", forged, False)
    for lines in (text.split("\n"), text.splitlines()):
        assert all(line.startswith("    stdout | ") for line in lines if line)
    assert len(text.splitlines()) == 4


def test_the_cap_keeps_the_end_and_says_how_much_is_not_shown():
    end = "\nValueError: boom\n"
    text = "x" * 5_000 + end
    lines = stream_lines("stderr", text, False).splitlines()
    assert lines[0] == f"    stderr | … ({len(text) - RUN_LOG_STREAM_CAP} characters before this are not shown)"
    assert lines[1] == "    stderr | " + "x" * (RUN_LOG_STREAM_CAP - len(end))
    assert lines[2] == "    stderr | ValueError: boom"
    assert len(lines) == 3


def test_a_stream_the_worker_cut_says_so_first_and_keeps_the_workers_note():
    note = f"{TRUNCATION_NOTE_START}9000 bytes produced, first 1024 kept]\n"
    assert stream_lines("stdout", "hi" + note, True).splitlines() == [
        "    stdout | … (the script worker did not keep all of this stream; the last line tells more)",
        "    stdout | hi",
        "    stdout | [wocai: output truncated — 9000 bytes produced, first 1024 kept]",
    ]


def test_one_marker_line_when_both_caps_cut():
    note = f"{TRUNCATION_NOTE_START}90000 bytes produced, first 65536 kept]\n"
    lines = stream_lines("stdout", "y" * 10_000 + note, True).splitlines()
    assert lines[0].startswith("    stdout | … (")
    assert lines[0].endswith("characters before this are not shown)")
    assert sum("…" in line for line in lines) == 1
    assert lines[-1] == "    stdout | [wocai: output truncated — 90000 bytes produced, first 65536 kept]"
```

`backend/tests/test_agent_tools.py` — add after `test_a_crashing_script_is_a_tool_result_carrying_the_traceback` (line 336):

```python
async def test_run_script_carries_its_streams_for_the_run_log(toolset):
    """R4: the result carries the whole streams of the script for run.log.
    The model gets only `content`. A tool that runs no script carries none."""
    await ready_env(toolset._store, "demo")
    await toolset.dispatch(
        call(
            "write_file",
            {
                "path": f"{RUN}/two.py",
                "text": "import sys\nprint('out')\nprint('err', file=sys.stderr)\n",
            },
        )
    )
    result = await toolset.dispatch(call("run_script", {"path": f"{RUN}/two.py"}))
    assert result.streams is not None
    assert (result.streams.stdout, result.streams.stderr) == ("out\n", "err\n")
    assert result.streams.stdout_truncated is False and result.streams.stderr_truncated is False
    listed = await toolset.dispatch(call("list_files", {"path": RUN}))
    assert listed.streams is None


async def test_a_refused_run_script_carries_no_streams(toolset):
    """No script ran, so there is nothing to put in run.log."""
    result = await toolset.dispatch(call("run_script", {"path": "files/input.csv"}))
    assert result.is_error is True
    assert result.streams is None
```

`backend/tests/test_agent_loop.py` — change line 14 to `from wocai.runtime.tools import AgentToolset, ScriptStreams, ToolResult` and add after `test_every_tool_result_and_emitted_line_is_redacted` (line 469):

```python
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
```

`backend/tests/test_run_manager.py` — add at the end of the file (after `test_a_worker_refusal_says_so_in_the_report`; it uses `_spelled`, `KEY`, `with_run_folder`, `manager`, `settle` and the `world` fixture of this file):

```python
# -- Phase 9, R4: the streams of a script in run.log -------------------------

EVENT_LINE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z \[[a-z_]+\] ")


async def test_a_crashing_scripts_streams_are_in_run_log_redacted_and_the_agent_recovers(world):
    """R4 under the fake LLM. The agent's script crashes. Its traceback is in
    run.log under the result line as `stderr |` lines, and the last line of
    the traceback is the last of them. A key that the script prints is
    `[redacted]` there. The agent fixes the script and the run finishes."""
    store, config, _ = world
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key=KEY))
    crash = (
        f"print('token:', {_spelled(KEY)})\n"
        "raise ValueError('deliberate crash for the run log')\n"
    )
    fixed = "print('fixed')\n"
    model = ScriptedModel(
        [
            with_run_folder(lambda run: tool("write_file", path=f"{run}/job.py", text=crash)),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/job.py")),
            with_run_folder(lambda run: tool("write_file", path=f"{run}/job.py", text=fixed)),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/job.py")),
            finish([], "The first script crashed. I fixed it and ran it again."),
            finish([], "stage 20 done"),
        ]
    )
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished"
    assert model.saw_tool_result_containing("ValueError: deliberate crash for the run log")

    log = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run.log").text
    assert KEY not in log
    lines = log.splitlines()
    # Each line is an event line or a continuation line: the Console's format.
    assert all(
        EVENT_LINE.match(line) or line.startswith(("    stdout | ", "    stderr | "))
        for line in lines
    )

    results = [
        index for index, line in enumerate(lines)
        if "[tool_result]" in line and " run_script: " in line
    ]
    assert len(results) == 2
    crashed, rerun = results
    assert "run_script: error" in lines[crashed]
    assert lines[crashed + 1] == "    stdout | token: [redacted]"
    assert lines[crashed + 2] == "    stderr | Traceback (most recent call last):"
    stderr = [line for line in lines[crashed + 1 : rerun] if line.startswith("    stderr | ")]
    assert stderr[-1] == "    stderr | ValueError: deliberate crash for the run log"
    # The second run: one stdout line, no stderr line, then the next event.
    assert lines[rerun + 1] == "    stdout | fixed"
    assert EVENT_LINE.match(lines[rerun + 2])
```

`backend/tests/test_script_runs.py` — add after `test_a_crashing_script_is_a_failed_but_complete_record` (line 136):

```python
async def test_a_script_runs_streams_are_in_its_run_log_once_under_the_script_line(world):
    """R4: the worker does not stream. So a script run's run.log gets the
    end of each stream one time, when the script ends: after its [script]
    line, before its [end] line, redacted."""
    store, _, runs, _, _ = world
    path = "agents/a/workspace/crash.py"
    await write(store, path, f"print('token:', {spelled(KEY)})\nraise ValueError('deliberate crash')\n")
    state = await run_script(runs, path)
    assert state.status == "failed"
    log = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/run.log").text
    assert KEY not in log
    lines = log.splitlines()
    start = next(index for index, line in enumerate(lines) if " [script] " in line)
    end = next(index for index, line in enumerate(lines) if " [end] " in line)
    between = lines[start + 1 : end]
    assert between[0] == "    stdout | token: [redacted]"
    assert between[-1] == "    stderr | ValueError: deliberate crash"
    assert all(line.startswith(("    stdout | ", "    stderr | ")) for line in between)
    assert lines.count("    stdout | token: [redacted]") == 1


async def test_a_script_with_no_output_adds_no_stream_line(world):
    store, _, runs, _, _ = world
    path = "agents/a/workspace/quiet.py"
    await write(store, path, "pass\n")
    state = await run_script(runs, path)
    assert state.status == "finished"
    lines = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/run.log").text.splitlines()
    start = next(index for index, line in enumerate(lines) if " [script] " in line)
    assert " [end] " in lines[start + 1]
```

`backend/tests/test_phase2_integration.py` — the canonical crash test. Replace lines 168-170 with:

```python
    # 6. run.log recorded the loop, and the crash's traceback under its
    #    result line (R4).
    log = (run_folder / "run.log").read_text()
    assert "[tool_call]" in log and "[iteration]" in log
    assert "    stderr | TypeError: write() argument must be str, not list" in log.splitlines()
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_run_report.py tests/test_agent_tools.py tests/test_agent_loop.py tests/test_run_manager.py tests/test_script_runs.py tests/test_phase2_integration.py -q`
Expected: FAIL. `ImportError: cannot import name 'RUN_LOG_STREAM_CAP'` (test_run_report.py), `ImportError: cannot import name 'ScriptStreams'` (test_agent_loop.py), `AttributeError: 'ToolResult' object has no attribute 'streams'` (test_agent_tools.py), and no `    stderr | ` line in `run.log` (test_run_manager.py, test_script_runs.py, test_phase2_integration.py).

- [ ] **Step 3: Implement**

`backend/wocai/runtime/report.py` — the imports (lines 1-7):

```python
from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from wocai.models.types import Usage
from wocai.runtime.masking import describe
from wocai.store.runstate import MaskRecord
```

Add after `log_line` (line 136):

```python
RUN_LOG_STREAM_CAP = 4_000
"""The characters of each script stream that run.log keeps (Phase 9, R4):
the end of the stream, where a traceback ends. This cap does not change the
tool result or a script run's stdout.txt and stderr.txt."""

_CUT_BY_WORKER = (
    "… (the script worker did not keep all of this stream; the last line tells more)"
)


def stream_lines(stream: Literal["stdout", "stderr"], text: str, truncated: bool) -> str:
    """The continuation lines of one script stream in run.log (Phase 9, R4).

    The format that the Console reads: an event line is
    `<ISO time> [<kind>] <detail>` (`log_line`); a line that starts with
    four spaces and `stdout | ` or `stderr | ` continues the event above it.

    `text` must be redacted already. This function cuts, and a key is
    redacted whole before any cut. Empty text gives "". Else the last
    RUN_LOG_STREAM_CAP characters, one line for each line of the stream.
    `str.splitlines` breaks on every line boundary that a reader can use
    (CR, LF, CRLF, U+2028 and the others), so no line of a script can start
    a line of run.log that looks like an event.

    When this cap cut the start, the first line gives the number of
    characters that are not shown. When only the worker's cap cut the
    stream (`truncated`), the first line says so; the worker's own note is
    then the last line.
    """
    if not text:
        return ""
    prefix = f"    {stream} | "
    shown = text[-RUN_LOG_STREAM_CAP:]
    hidden = len(text) - len(shown)
    head: list[str] = []
    if hidden:
        head.append(f"… ({hidden} characters before this are not shown)")
    elif truncated:
        head.append(_CUT_BY_WORKER)
    return "".join(f"{prefix}{line}\n" for line in [*head, *shown.splitlines()])
```

`backend/wocai/runtime/tools.py` — replace `ToolResult` (lines 30-36) with:

```python
class ScriptStreams(BaseModel):
    """The two streams of one script that ran, whole, for run.log (Phase 9,
    R4). The model does not get these: it gets the excerpt in
    `ToolResult.content`. Each stream ends with the notes of the worker, as
    `redact_stream` keeps them."""

    stdout: str
    stderr: str
    stdout_truncated: bool
    """True when the output cap of the worker cut stdout."""
    stderr_truncated: bool
    """True when the output cap of the worker cut stderr."""

    @classmethod
    def from_result(cls, result: ScriptResult) -> ScriptStreams:
        return cls(
            stdout=result.stdout,
            stderr=result.stderr,
            stdout_truncated=result.stdout_truncated,
            stderr_truncated=result.stderr_truncated,
        )

    def redacted(self, redact: Callable[[str], str]) -> ScriptStreams:
        """Each stream redacted whole, before any cut (`redact_stream`).
        Redacting a redacted stream again changes nothing."""
        return self.model_copy(
            update={
                "stdout": redact_stream(self.stdout, self.stdout_truncated, redact),
                "stderr": redact_stream(self.stderr, self.stderr_truncated, redact),
            }
        )


class ToolResult(BaseModel):
    content: str
    """What the model sees. Errors are phrased as instructions, not verdicts."""
    is_error: bool = False
    terminal: Literal["finish", "fail"] | None = None
    outputs: list[str] = Field(default_factory=list)
    report: str | None = None
    streams: ScriptStreams | None = None
    """For run.log only, never for the model (Phase 9, R4): the redacted
    streams of the script that this call ran. None for every other tool,
    and for a run_script call that ran no script (a refusal)."""
```

Replace the part of `_tool_run_script` from the executor call to the end (lines 427-448) with:

```python
        result = await self._executor.run(
            project_root=self._scope.project_root, script=script, cwd=cwd, args=args, limits=self._limits
        )
        # Redacted one time, whole, here: the excerpt that the model gets and
        # the streams that run.log gets come from the same redacted text.
        streams = ScriptStreams.from_result(result).redacted(self._redact)

        if result.timed_out:
            return ToolResult(
                content=(
                    f"{path} was killed after the time limit. Make it finish faster, or "
                    f"do the work in smaller pieces.\n{_streams(streams)}"
                ),
                is_error=True,
                streams=streams,
            )
        if result.killed:
            # The script itself exited; a helper it started held the output
            # open and was killed with the group (security I-2). Said plainly,
            # or the agent "fixes" a script that finished in a moment.
            return ToolResult(
                content=(
                    f"{path} finished with exit code {result.exit_code}, but a process it "
                    "started was still running and was killed. A script must not leave "
                    f"processes behind — wait for every helper before it exits.\n{_streams(streams)}"
                ),
                is_error=True,
                streams=streams,
            )
        summary = f"{path} finished with exit code {result.exit_code}.\n{_streams(streams)}"
        # A non-zero exit is a TOOL RESULT, not a run failure (SPEC §5). The
        # traceback is in stderr and the agent gets another iteration.
        return ToolResult(content=summary, is_error=result.exit_code != 0, streams=streams)
```

Replace `_streams` and `_stream` (lines 534-545) with one function. `redact_stream` (lines 548-560) does not change:

```python
def _streams(streams: ScriptStreams) -> str:
    """The excerpt of each stream that the model gets: the start of the
    redacted stream, at most SCRIPT_OUTPUT_IN_RESULT characters."""
    parts = []
    if streams.stdout:
        parts.append(f"stdout:\n{streams.stdout[:SCRIPT_OUTPUT_IN_RESULT]}")
    if streams.stderr:
        parts.append(f"stderr:\n{streams.stderr[:SCRIPT_OUTPUT_IN_RESULT]}")
    return "\n".join(parts) if parts else "(no output)"
```

`backend/wocai/runtime/loop.py` — line 19 becomes `from wocai.runtime.tools import ScriptStreams, Toolset`. In `LoopEvent`, add after `mask` (line 53):

```python
    streams: ScriptStreams | None = None
    """On a "tool_result" event of a call that ran a script only (Phase 9,
    R4): the two streams of the script, redacted by this loop, for run.log.
    The model never gets them. The Assistant's observer does not use them."""
```

In the docstring of `run_loop` (lines 100-102), replace the words "and to a tool result's content and report, before either reaches `messages`, the returned `LoopOutcome.report`/`reason`, or an emitted line." with "and to a tool result's content, report and script streams, before any of them reaches `messages`, the returned `LoopOutcome.report`/`reason`, or an emitted line or event." Keep the line width of the docstring.

Replace `emit` (lines 141-162) with:

```python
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
```

Replace the `tool_result` emit after `dispatch` (lines 276-279) with:

```python
            await emit(
                "tool_result",
                f"{call.name}: {'error' if result.is_error else 'ok'} — {content[:200]}",
                # Redacted here too: an observer gets nothing that this
                # function did not redact, whatever the toolset did.
                streams=result.streams.redacted(redact) if result.streams is not None else None,
            )
```

`backend/wocai/runtime/runs.py` — the imports at lines 15-23:

```python
from wocai.runtime.report import (
    log_line,
    report_header,
    script_header,
    script_section,
    stage_section,
    stream_lines,
)
from wocai.runtime.scope import AgentScope
from wocai.runtime.tools import (
    CLEARABLE,
    AgentToolset,
    ScriptStreams,
    refuse_oversized_arguments,
    refuse_secret_arguments,
)
```

Add after `_clearings` (line 94):

```python
def _stream_block(streams: ScriptStreams) -> str:
    """The continuation lines of one script's streams in run.log (Phase 9,
    R4): stdout first, then stderr. The streams are redacted already."""
    return stream_lines("stdout", streams.stdout, streams.stdout_truncated) + stream_lines(
        "stderr", streams.stderr, streams.stderr_truncated
    )
```

In `_run_stage`, replace the first part of `observe` (lines 911-928) with:

```python
        async def observe(event: LoopEvent) -> None:
            spend = (
                f" [{event.usage.prompt_tokens}p/{event.usage.completion_tokens}c]"
                if event.usage is not None
                else ""
            )
            text = log_line(
                _now(),
                event.kind,
                f"{stage.folder} #{event.iteration} {event.detail}{spend}",
            )
            if event.streams is not None:
                # The script's own output, under the line of its result (R4).
                # One append: a reader of run.log never sees the result line
                # without the lines that continue it.
                text += _stream_block(event.streams)
            await self._append(
                state.project, state.agent, state.run_id, RUN_LOG_FILE, text, author
            )
```

The rest of `observe` (the usage accumulator and the `mask` record, lines 929-958) does not change.

In `_drive_script`, replace lines 1004-1018 with:

```python
        # Whole streams, not the tool result's excerpt: stdout.txt and
        # stderr.txt are the record. Written, not appended, so each holds
        # the stream only, even if the script made a file of that name.
        streams = ScriptStreams.from_result(result).redacted(redact)
        for name, text in (("stdout.txt", streams.stdout), ("stderr.txt", streams.stderr)):
            await self._store.apply(
                WriteFile(project=state.project, path=f"{folder}/{name}", text=text),
                author,
            )
        # The end of each stream in run.log too, under the [script] line (R4).
        # The worker does not stream, so they come one time, at the end.
        block = _stream_block(streams)
        if block:
            await self._append(
                state.project, state.agent, state.run_id, RUN_LOG_FILE, block, author
            )
```

- [ ] **Step 4: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_run_report.py tests/test_agent_tools.py tests/test_agent_loop.py tests/test_run_manager.py tests/test_script_runs.py tests/test_phase2_integration.py -q`
Expected: PASS.

Then the whole backend suite: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`
Expected: PASS. No route or response model changed, so `test_openapi_dump.py` passes with no new dump.

- [ ] **Step 5: Commit**

```bash
git add backend/wocai/runtime/report.py backend/wocai/runtime/tools.py backend/wocai/runtime/loop.py backend/wocai/runtime/runs.py backend/tests/test_run_report.py backend/tests/test_agent_tools.py backend/tests/test_agent_loop.py backend/tests/test_run_manager.py backend/tests/test_script_runs.py backend/tests/test_phase2_integration.py
git commit -m "9: script stdout and stderr in run.log as continuation lines, redacted, last 4000 characters" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5b: `TurnRecord.model` and `TurnRecord.context_tokens`

**Agent:** agent-runtime-specialist.

**Files:**
- Modify: `backend/wocai/store/transcript.py:59-90` (`TurnRecord`)
- Modify: `backend/wocai/assistant/service.py:167-175` (the `TurnView` in `start`), `:349-354` (`observe` in `_drive`)
- Generate: `backend/openapi.json`, `frontend/src/api/generated.ts`
- Modify (type fixtures that `Wire<TurnView>` makes fail): `frontend/src/assistant/AssistantPanel.test.tsx:32-51`, `frontend/src/store/assistantStore.test.ts:7-26`
- Test: `backend/tests/test_transcript_store.py`, `backend/tests/test_assistant_service.py`

**Interfaces:**
- Consumes: nothing from another Phase 9 task. Task 2 changes where `start` gets `label` (the user's settings). This task uses only the local `label`, so the two changes do not touch the same lines.
- Produces:
  ```python
  TurnRecord.model: str | None = None            # the label of the model entry the turn ran on, set at start
  TurnRecord.context_tokens: int | None = None   # prompt_tokens of the last call of the turn that reported usage
  ```
  `TurnView` extends `TurnRecord`, so the turn routes and `assistant.changed` carry both.
- Callers to update: `AssistantService.start` (the `TurnView(...)` constructor; the running `TurnRecord` built from it copies the field), `AssistantService._drive.observe`. `_persist` and `_finish` copy every field already. `turn_section` does not change.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_transcript_store.py` — add after `test_turn_section_gives_the_cached_share_only_when_reported` (line 114):

```python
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
```

`backend/tests/test_assistant_service.py` — add after `test_an_unmetered_turn_records_its_spend_as_unknown` (line 138):

```python
async def test_a_turn_records_its_model_and_the_prompt_of_its_last_call(world):
    """R6: the context meter shows how full the last request was, so the
    turn keeps the prompt tokens of its last call, and the model it ran on.
    The observer sets both, live, next to the one accumulator of spend."""
    store, config, make = world
    events = []
    model = ScriptedModel(
        [
            tool("add_node", type="agent", name="extractor", prompt=1000, completion=10),
            say("Added the extractor agent.", prompt=1400, completion=20),
        ]
    )
    service = make(model, events=events)
    view = await service.start("demo", "add an extractor agent", USER)
    assert view.model == "fake-assistant"
    assert view.context_tokens is None
    await settle(service)

    assert any(e.status == "running" and e.context_tokens == 1000 for e in events)
    done = service.list_turns("demo")[0]
    assert done.status == "finished"
    assert done.model == "fake-assistant"
    assert done.context_tokens == 1400
    assert done.usage.prompt_tokens == 2400  # the sum stays the sum
    last = (store.project_root("demo") / "assistant" / "transcript.jsonl").read_text(encoding="utf-8")
    assert json.loads(last.splitlines()[-1])["context_tokens"] == 1400


async def test_a_turn_with_no_reported_usage_has_no_context_tokens(world):
    store, config, make = world
    service = make(ScriptedModel([unmetered("Nothing to change.")]))
    await service.start("demo", "look around", USER)
    await settle(service)

    done = service.list_turns("demo")[0]
    assert done.model == "fake-assistant"
    assert done.context_tokens is None
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_transcript_store.py tests/test_assistant_service.py -q`
Expected: FAIL with `AttributeError: 'TurnRecord' object has no attribute 'model'` (and `'TurnView' object has no attribute 'model'`). Pydantic ignores the unknown keywords, so the constructors do not fail first.

- [ ] **Step 3: Implement**

`backend/wocai/store/transcript.py` — in `TurnRecord`, add after `requested_by` and its docstring (line 67):

```python
    model: str | None = None
    """The label of the model entry the turn ran on, set when the turn
    starts (Phase 9). The model picker and the turn footer show it."""
```

and after `cache_reported` and its docstring (line 88):

```python
    context_tokens: int | None = None
    """The prompt tokens of the last model call of the turn that reported
    usage (Phase 9, R6): the size of the last request. The context meter
    shows it as a share of the model's `context_window`. None while no call
    of the turn has reported usage."""
```

`backend/wocai/assistant/service.py` — in `start`, the `TurnView` (lines 167-175) becomes:

```python
        view = TurnView(
            turn_id=turn_id,
            project=project,
            status="running",
            created_at=_now(),
            requested_by=requested_by,
            model=label,
            user_text=text,
            attachments=attachments,
        )
```

In `_drive`, the usage block of `observe` (lines 349-354) becomes:

```python
            if event.usage is not None:
                # The one accumulator of the turn's spend (BUG-012's rule):
                # the loop's own total is not copied over this sum later.
                view.usage = view.usage + event.usage
                view.usage_known = view.usage_known and event.usage_reported
                view.cache_reported = view.cache_reported or event.cache_reported
                if event.usage_reported:
                    # The size of the last request (R6). Set here, where the
                    # spend is summed, and never from the loop's outcome.
                    view.context_tokens = event.usage.prompt_tokens
```

- [ ] **Step 4: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_transcript_store.py tests/test_assistant_service.py -q`
Expected: PASS.

- [ ] **Step 5: Make the schema and the frontend types again**

```bash
docker compose -f docker-compose.dev.yml run --rm --no-deps -T backend python -m wocai.api.schema > backend/openapi.json
cd frontend && npm run gen:api
```

Run the dump in Git Bash. `-T` keeps the TTY from adding CR characters, and a PowerShell `>` would write UTF-16; `test_openapi_dump.py` compares bytes.

`Wire<TurnView>` makes the two new fields required, so two test fixtures must name them. In `frontend/src/assistant/AssistantPanel.test.tsx` (the `turn` helper, lines 32-51) and in `frontend/src/store/assistantStore.test.ts` (the `turn` helper, lines 7-26), add after the line `requested_by: { kind: 'user', id: 'local' },`:

```ts
  model: 'fake-assistant',
```

and after the line `cache_reported: false,`:

```ts
  context_tokens: null,
```

(`src/api/ws.test.ts` sends its turn as a JSON string, and `src/assistant/format.test.ts` uses `as TurnView`; neither needs a change.)

- [ ] **Step 6: Run every test**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`
Expected: PASS (with `test_openapi_dump.py`).

Run: `cd frontend && npm test && npm run lint && npm run build`
Expected: PASS (with `generated.test.ts`).

- [ ] **Step 7: Commit**

```bash
git add backend/wocai/store/transcript.py backend/wocai/assistant/service.py backend/tests/test_transcript_store.py backend/tests/test_assistant_service.py backend/openapi.json frontend/src/api/generated.ts frontend/src/assistant/AssistantPanel.test.tsx frontend/src/store/assistantStore.test.ts
git commit -m "9: a turn records its model and the prompt tokens of its last call" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5c: Optional prices on a model entry

**Agent:** agent-runtime-specialist.

**Files:**
- Modify: `backend/wocai/store/config.py:53-91` (`Prices`, `ModelEntry.prices`, `ModelView.prices`), `:357-367` (`_view`)
- Modify: `backend/wocai/api/config.py:11` (import), `:18-36` (`ModelRequest`), `:74-82` (`create_model`), `:114-117` (`update_model`)
- Modify: `backend/tests/test_assistant_prompt.py:20` (`ModelView(...)` needs `prices`)
- Generate: `backend/openapi.json`, `frontend/src/api/generated.ts`
- Modify (type fixtures that `Wire<ModelView>` makes fail): `frontend/src/App.test.tsx:44-54`, `frontend/src/inspector/Inspector.test.tsx:95`, `:111`, `frontend/src/settings/modelForm.test.ts:7-16`, `frontend/src/settings/ModelForm.test.tsx:7-16`, `frontend/src/setup/setup.test.ts:6`
- Test: `backend/tests/test_config_api.py`

**Interfaces:**
- Consumes: nothing from another Phase 9 task.
- Produces:
  ```python
  class Prices(BaseModel):
      input: float = Field(ge=0, allow_inf_nan=False)                 # USD per million prompt tokens not served from cache
      cached_input: float | None = Field(None, ge=0, allow_inf_nan=False)  # None → the input price
      output: float = Field(ge=0, allow_inf_nan=False)                # USD per million completion tokens
  ModelEntry.prices: Prices | None = None
  ModelView.prices: Prices | None
  ModelRequest.prices: Prices | None = None   # PATCH: absent keeps, explicit null clears (the context_window rule)
  ```
  No cost is calculated or stored in the backend (R3). Task 7 (the price fields of the model form) and Task 10 (`costOf`) consume this.
- Callers to update: `_view` (the one `ModelView` constructor in `wocai/`), `create_model`, `update_model`, and the test constructor `tests/test_assistant_prompt.py:20`. `ModelEntry` constructors in tests and `e2e_backend.py` need no change (the default is None).

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_config_api.py` — add after `test_a_patched_context_window_round_trips_and_null_clears_it` (line 349):

```python
PRICES = {"input": 0.6, "cached_input": 0.11, "output": 2.2}


async def test_a_model_with_no_prices_shows_null(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        created = await http.post("/api/config/models", json=model_body())
    assert created.status_code == 200, created.text
    assert created.json()["prices"] is None


async def test_prices_round_trip_and_an_absent_field_keeps_them(app_and_mock):
    """R3: prices are kept on the model entry, in models.json, and shown in
    the model view. A PATCH without the field keeps them."""
    http, _, tmp_path = app_and_mock
    async with http:
        created = await http.post("/api/config/models", json=model_body(prices=PRICES))
        assert created.status_code == 200, created.text
        assert created.json()["prices"] == PRICES
        kept = await http.patch("/api/config/models/glm", json={"temperature": 0.5})
        assert kept.json()["prices"] == PRICES
        listed = await http.get("/api/config/models")
    assert listed.json()["models"][0]["prices"] == PRICES
    on_disk = json.loads((tmp_path / "config" / "models.json").read_text(encoding="utf-8"))
    assert on_disk["models"][0]["prices"] == PRICES


async def test_a_null_prices_clears_them(app_and_mock):
    """The context_window rule: an explicit null clears the stored value."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body(prices=PRICES))
        cleared = await http.patch("/api/config/models/glm", json={"prices": None})
        assert cleared.status_code == 200, cleared.text
        listed = await http.get("/api/config/models")
    assert cleared.json()["prices"] is None
    assert listed.json()["models"][0]["prices"] is None


async def test_a_patch_with_prices_replaces_them_whole(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body(prices=PRICES))
        patched = await http.patch(
            "/api/config/models/glm", json={"prices": {"input": 1.0, "output": 3.0}}
        )
    assert patched.json()["prices"] == {"input": 1.0, "cached_input": None, "output": 3.0}


@pytest.mark.parametrize(
    "prices, field",
    [
        ({"input": -1, "output": 1}, "input"),
        ({"input": 1, "output": -0.5}, "output"),
        ({"input": 1, "cached_input": -2, "output": 1}, "cached_input"),
        ({"output": 1}, "input"),
    ],
)
async def test_a_negative_or_missing_price_is_refused_with_the_field_named(
    app_and_mock, prices, field
):
    http, _, _ = app_and_mock
    async with http:
        response = await http.post("/api/config/models", json=model_body(prices=prices))
    assert response.status_code == 422
    assert any(detail["loc"][-1] == field for detail in response.json()["detail"])


async def test_an_infinite_price_is_refused_and_no_model_is_made(app_and_mock):
    """`json.dumps` writes `Infinity`, which Python's JSON reader accepts.
    The body is sent as raw text: httpx's `json=` can refuse to encode it."""
    http, _, _ = app_and_mock
    body = json.dumps(model_body(prices={"input": float("inf"), "output": 1}))
    async with http:
        response = await http.post(
            "/api/config/models", content=body, headers={"content-type": "application/json"}
        )
        listed = await http.get("/api/config/models")
    assert response.status_code == 422
    assert listed.json()["models"] == []
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_config_api.py -q`
Expected: FAIL. `KeyError: 'prices'` on the model view, and the bad prices give 200, not 422 (pydantic ignores the unknown field).

- [ ] **Step 3: Implement**

`backend/wocai/store/config.py` — add before `class ModelEntry` (line 53):

```python
class Prices(BaseModel):
    """What a model costs, in US dollars per million tokens (Phase 9, R3).
    The frontend calculates the cost of a run or a turn from its token
    counts and these prices when it shows the cost. No cost is stored, and a
    budget stays in tokens."""

    input: float = Field(ge=0, allow_inf_nan=False)
    """Per million prompt tokens that the provider did not serve from cache."""
    cached_input: float | None = Field(None, ge=0, allow_inf_nan=False)
    """Per million prompt tokens served from cache. None: the input price."""
    output: float = Field(ge=0, allow_inf_nan=False)
    """Per million completion tokens."""
```

In `ModelEntry`, add after `context_window` and its docstring (line 72):

```python
    prices: Prices | None = None
    """Optional (R3). With no prices, the cost shows "—"."""
```

In `ModelView`, add after `context_window: int | None` (line 91):

```python
    prices: Prices | None
```

`_view` (lines 357-367) becomes:

```python
def _view(entry: ModelEntry) -> ModelView:
    return ModelView(
        label=entry.label,
        base_url=entry.base_url,
        model=entry.model,
        key_set=bool(entry.api_key or entry.api_key_file),
        key_file=entry.api_key_file,
        temperature=entry.temperature,
        max_tokens=entry.max_tokens,
        context_window=entry.context_window,
        prices=entry.prices,
    )
```

`backend/wocai/api/config.py` — line 11 becomes:

```python
from wocai.store.config import AppSettings, ConfigStore, ModelEntry, ModelView, Prices
```

`ModelRequest` (lines 18-36) becomes:

```python
class ModelRequest(BaseModel):
    """What a client may send. `api_key` is write-only: it exists here and in
    no response model anywhere in the app.

    On PATCH, an ABSENT `api_key` means "keep the stored one" — distinguished
    from an explicit null by `model_fields_set`, because a UI that renders the
    masked view and submits the form back must not blank the key it was never
    shown. `context_window` (R12) and `prices` (Phase 9, R3) follow the same
    rule: absent keeps the stored value, an explicit null clears it.
    """

    label: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    api_key_file: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    context_window: int | None = Field(None, ge=1024)
    prices: Prices | None = None
```

In `create_model`, the `ModelEntry(...)` (lines 74-82) becomes:

```python
    entry = ModelEntry(
        label=body.label,
        base_url=body.base_url,
        model=body.model,
        api_key=body.api_key,
        api_key_file=body.api_key_file,
        context_window=body.context_window,
        prices=body.prices,
        **optional,
    )
```

In `update_model`, replace the `context_window` block (lines 114-117) with:

```python
    nullable = {
        field: getattr(body, field) for field in ("context_window", "prices") if field in sent
    }
    if nullable:
        # Copied whole, null included (R12, R3): a field that is present
        # with an explicit null clears the stored value, the way the key
        # field already does above.
        updated = updated.model_copy(update=nullable)
```

`backend/tests/test_assistant_prompt.py` line 20 becomes:

```python
    ModelView(label="zai", base_url="https://api.z.ai/api/coding/paas/v4", model="glm-5.3-flash", key_set=True, key_file="zai.key", temperature=0.2, max_tokens=4096, context_window=None, prices=None),
```

- [ ] **Step 4: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_config_api.py tests/test_config_store.py tests/test_assistant_prompt.py -q`
Expected: PASS.

- [ ] **Step 5: Make the schema and the frontend types again**

```bash
docker compose -f docker-compose.dev.yml run --rm --no-deps -T backend python -m wocai.api.schema > backend/openapi.json
cd frontend && npm run gen:api
```

Run the dump in Git Bash. `-T` keeps the TTY from adding CR characters, and a PowerShell `>` would write UTF-16; `test_openapi_dump.py` compares bytes.

`Wire<ModelView>` makes `prices` required, so each `ModelView` fixture must name it:

- `frontend/src/App.test.tsx` (the `model` constant, lines 44-54), `frontend/src/settings/modelForm.test.ts` (`STORED`, lines 7-16) and `frontend/src/settings/ModelForm.test.tsx` (`STORED`, lines 7-16): add after the `context_window: …,` line:

  ```ts
    prices: null,
  ```

- `frontend/src/inspector/Inspector.test.tsx` lines 95 and 111, and `frontend/src/setup/setup.test.ts` line 6: in the one-line model literal, replace `context_window: null }` with:

  ```ts
  context_window: null, prices: null }
  ```

`ModelPayload` (`ModelRequest`) is a request body and is not `Wire`-d: its new `prices` is optional, and `settings/modelForm.ts` needs no change in this task (Task 7 adds the price fields).

- [ ] **Step 6: Run every test**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`
Expected: PASS (with `test_openapi_dump.py`).

Run: `cd frontend && npm test && npm run lint && npm run build`
Expected: PASS (with `generated.test.ts`).

- [ ] **Step 7: Commit**

```bash
git add backend/wocai/store/config.py backend/wocai/api/config.py backend/tests/test_config_api.py backend/tests/test_assistant_prompt.py backend/openapi.json frontend/src/api/generated.ts frontend/src/App.test.tsx frontend/src/inspector/Inspector.test.tsx frontend/src/settings/modelForm.test.ts frontend/src/settings/ModelForm.test.tsx frontend/src/setup/setup.test.ts
git commit -m "9: optional prices on a model entry, in USD per million tokens" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
