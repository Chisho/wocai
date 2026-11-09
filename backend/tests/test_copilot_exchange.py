"""The exchange of the `wocai` command (sandbox design §5.1): each of its
seven rules, on the test's event loop. The round trips run the real
`wocai.exe` as an asyncio subprocess, so the loop stays free to answer."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from tests.copilot_helpers import WOCAI_EXE, EchoToolset, attempt_folders, turn_grant
from tests.junctions import held_exclusively, make_junction
from wocai.copilot import exchange as exchange_module
from wocai.copilot.exchange import ENDED_MESSAGE, Exchange, in_pool
from wocai.store.attempts import REQUEST_MAX_BYTES, AttemptFolder, AttemptStore, CallsFolderRefused
from wocai.store.paths import PathError
from wocai.tooltypes import ToolCall, ToolResult, ToolSpec

ID_A = "a" * 32
ID_B = "b" * 32
ID_C = "c" * 32
HOLDER = Path(__file__).with_name("oplock_holder.py")


class GateToolset(EchoToolset):
    """`EchoToolset` and three more tools: `wait` holds until the test opens
    the gate of its `key`; `boom` raises an error that is not a PathError;
    `path_error` raises a PathError."""

    def __init__(self) -> None:
        super().__init__()
        self.gates: dict[str, asyncio.Event] = {}
        self.ended: list[str] = []

    def gate(self, key: str) -> asyncio.Event:
        return self.gates.setdefault(key, asyncio.Event())

    def specs(self) -> list[ToolSpec]:
        return [
            *super().specs(),
            ToolSpec(name="wait", description="Wait for a gate.", parameters={"type": "object"}),
            ToolSpec(name="boom", description="Fail.", parameters={"type": "object"}),
            ToolSpec(name="path_error", description="Refuse a path.", parameters={"type": "object"}),
            ToolSpec(name="no_file", description="Miss a file.", parameters={"type": "object"}),
        ]

    async def dispatch(self, call: ToolCall) -> ToolResult:
        if call.name == "wait":
            self.calls.append(call)
            key = call.arguments["key"]
            await self.gate(key).wait()
            self.ended.append(key)
            return ToolResult(content=f"waited {key}")
        if call.name == "boom":
            self.calls.append(call)
            raise RuntimeError("the secret text of the error")
        if call.name == "no_file":
            self.calls.append(call)
            raise FileNotFoundError(2, "No such file", "the-secret-name.txt")
        if call.name == "path_error":
            self.calls.append(call)
            raise PathError("path_outside_project", "That path is not in the project.")
        return await super().dispatch(call)


class Live:
    def __init__(self, attempts: AttemptStore, folder: AttemptFolder, exchange: Exchange, toolset: GateToolset):
        self.attempts = attempts
        self.folder = folder
        self.exchange = exchange
        self.toolset = toolset

    def put(self, call_id: str, body: dict | bytes) -> None:
        """Write a request as `wocai` does: a temporary name, then a rename."""
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        temporary = self.folder.calls / f"{call_id}.request.tmp"
        temporary.write_bytes(data)
        os.rename(temporary, self.folder.calls / f"{call_id}.request.json")

    def answer_path(self, call_id: str) -> Path:
        return self.folder.calls / f"{call_id}.response.json"

    async def answer(self, call_id: str, timeout_s: float = 10) -> dict:
        path = self.answer_path(call_id)
        for _ in range(int(timeout_s / 0.02)):
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
            await asyncio.sleep(0.02)
        raise AssertionError(f"no answer for {call_id}")

    async def wocai(self, *args: str) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            str(WOCAI_EXE), *args,
            env={**os.environ, "WOCAI_CALLS": str(self.folder.calls)},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(), 60)
        return proc.returncode, _text(out), _text(err)


@pytest.fixture
async def live(tmp_path: Path):
    attempts = AttemptStore(tmp_path / "config")
    folder = await in_pool(attempts.make)
    toolset = GateToolset()
    exchange = Exchange(attempts, folder, turn_grant(toolset), interval_s=0.02)
    await exchange.start()
    yield Live(attempts, folder, exchange, toolset)
    for gate in toolset.gates.values():
        gate.set()
    await _until(lambda: not exchange._calls)
    await exchange.stop()
    await in_pool(attempts.remove, folder)


async def test_the_tools_are_written_one_time_at_the_start(live):
    tools = json.loads((live.folder.calls / "tools.json").read_text(encoding="utf-8"))
    assert [tool["name"] for tool in tools] == [spec.name for spec in live.toolset.specs()]
    assert tools[0] == {
        "name": "echo",
        "description": "Give the text back.",
        "parameters": live.toolset.specs()[0].parameters,
    }


async def test_a_round_trip_with_the_command(live):
    """Rule 1: no token; the exchange of the folder calls its own toolset."""
    assert await live.wocai("echo", "--text", "hi ş") == (0, "hi ş\n", "")
    code, out, _ = await live.wocai("refuse")
    assert (code, out) == (1, "No.\n")
    code, _, err = await live.wocai("path-error")
    assert code == 3
    assert "That path is not in the project." in err
    assert [call.name for call in live.toolset.calls] == ["echo", "refuse", "path_error"]


async def test_a_held_request_does_not_run_until_it_is_moved(live):
    """Rule 2: the request runs only after a good move into taken, so one
    time. While another program holds it, the move fails and it waits."""
    live.put(ID_A, {"name": "echo", "arguments": {"text": "once"}})
    with held_exclusively(live.folder.calls / f"{ID_A}.request.json"):
        await asyncio.sleep(0.3)
        assert live.toolset.calls == []
    assert (await live.answer(ID_A)) == {"outcome": "done", "content": "once"}
    await asyncio.sleep(0.2)
    assert [call.arguments for call in live.toolset.calls] == [{"text": "once"}]


async def test_a_replay_of_a_used_name_does_not_run_again(live):
    live.put(ID_A, {"name": "echo", "arguments": {"text": "first"}})
    await live.answer(ID_A)
    live.answer_path(ID_A).unlink()
    live.put(ID_A, {"name": "echo", "arguments": {"text": "again"}})
    await asyncio.sleep(0.3)
    assert [call.arguments for call in live.toolset.calls] == [{"text": "first"}]
    assert not live.answer_path(ID_A).exists()


async def test_a_long_call_does_not_hold_another_call(live):
    """Rule 3: one task for each request; a `wait_for_run` of minutes does
    not stop the check."""
    long_call = asyncio.create_task(live.wocai("wait", "--args-file", str(_args(live, {"key": "long"}))))
    await _until(lambda: len(live.exchange._calls) == 1)
    assert await live.wocai("echo", "--text", "meanwhile") == (0, "meanwhile\n", "")
    assert not long_call.done()
    live.toolset.gate("long").set()
    assert (await long_call)[:2] == (0, "waited long\n")


async def test_the_calls_in_flight_are_capped(live, monkeypatch):
    monkeypatch.setattr(exchange_module, "MAX_IN_FLIGHT", 1)
    live.put(ID_A, {"name": "wait", "arguments": {"key": "a"}})
    await _until(lambda: len(live.exchange._calls) == 1)
    live.put(ID_B, {"name": "echo", "arguments": {"text": "second"}})
    await asyncio.sleep(0.3)
    assert (live.folder.calls / f"{ID_B}.request.json").is_file()
    assert not live.answer_path(ID_B).exists()
    live.toolset.gate("a").set()
    assert (await live.answer(ID_A))["content"] == "waited a"
    assert (await live.answer(ID_B))["content"] == "second"


async def test_one_check_takes_at_most_its_cap(tmp_path, monkeypatch):
    """Rule 4: a cap on the requests that one check reads."""
    monkeypatch.setattr(exchange_module, "MAX_TAKEN_PER_CHECK", 2)
    attempts = AttemptStore(tmp_path / "config")
    folder = attempts.make()
    exchange = Exchange(attempts, folder, turn_grant(GateToolset()))
    try:
        for digit in "01234":
            (folder.calls / f"{digit * 32}.request.json").write_text('{"name": "refuse"}', encoding="utf-8")
        await exchange._check_once()
        assert len(list(folder.taken.iterdir())) == 2
        await _until(lambda: not exchange._calls)
    finally:
        await exchange.stop()
        await in_pool(attempts.remove, folder)


async def test_a_link_a_folder_or_a_hard_link_at_a_request_name_never_runs(live, tmp_path):
    """Rule 4: regular files only. A junction and a folder at a request name
    are never taken; a hard link is taken and refused, and what it names is
    not read into an answer."""
    target = tmp_path / "target"
    target.mkdir()
    (target / "keep.txt").write_text("keep", encoding="utf-8")
    make_junction(live.folder.calls / f"{ID_A}.request.json", target)
    (live.folder.calls / f"{ID_B}.request.json").mkdir()
    secret = tmp_path / "secret.json"
    secret.write_text('{"name": "echo", "arguments": {"text": "planted"}}', encoding="utf-8")
    os.link(secret, live.folder.calls / f"{ID_C}.request.json")
    live.put("d" * 32, {"name": "echo", "arguments": {"text": "good"}})
    assert (await live.answer("d" * 32))["content"] == "good"
    refused = await live.answer(ID_C)
    assert refused["outcome"] == "refused" and "not a plain file" in refused["content"]
    await asyncio.sleep(0.2)
    assert [call.arguments for call in live.toolset.calls] == [{"text": "good"}]
    assert not live.answer_path(ID_A).exists() and not live.answer_path(ID_B).exists()
    assert (target / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert "planted" in secret.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "body, words",
    [
        (b"{not json SECRET", "not a valid wocai call"),
        (b'{"name": "echo", "arguments": ["SECRET"]}', "arguments"),
        (b'{"name": "echo", "arguments": {}, "SECRET": 1}', "the request has an unknown key"),
        (b'["SECRET"]', "not a valid wocai call"),
        (b"\xff\xfeSECRET", "not a valid wocai call"),
    ],
)
async def test_a_bad_request_gets_an_error_answer_without_its_input(live, body, words):
    """Rule 5: JSON that does not parse and a wrong shape get an answer, and
    the answer never repeats the input."""
    live.put(ID_A, body)
    answer = await live.answer(ID_A)
    assert answer["outcome"] == "refused"
    assert words in answer["content"]
    assert "SECRET" not in answer["content"]
    assert live.toolset.calls == []


async def test_a_request_over_the_size_cap_gets_an_error_answer(live):
    live.put(ID_A, b" " * (REQUEST_MAX_BYTES + 1))
    answer = await live.answer(ID_A, timeout_s=30)
    assert answer == {
        "outcome": "refused",
        "content": "The request is larger than 32 MiB. Give less text in one call.",
    }


@pytest.mark.parametrize(
    "tool, error, secret",
    [("boom", "RuntimeError", "the secret text of the error"), ("no-file", "FileNotFoundError", "the-secret-name")],
)
async def test_an_exception_of_the_tool_gets_an_error_answer(live, caplog, tool, error, secret):
    with caplog.at_level(logging.ERROR, logger="wocai.copilot.exchange"):
        code, _, err = await live.wocai(tool)
    assert code == 3
    assert f"Wocai could not run this call: {error}" in err
    assert secret not in err
    assert error in caplog.text


async def test_an_answer_for_a_folder_that_is_gone_is_accepted(live, caplog):
    """Rule 6 and rule 7: the end does not cancel a call in flight; its
    answer goes nowhere, with no error."""
    live.put(ID_A, {"name": "wait", "arguments": {"key": "a"}})
    await _until(lambda: len(live.toolset.calls) == 1)
    await live.exchange.stop()
    await in_pool(live.attempts.remove, live.folder)
    with caplog.at_level(logging.WARNING, logger="wocai.copilot.exchange"):
        live.toolset.gate("a").set()
        await _until(lambda: not live.exchange._calls)
    assert live.toolset.ended == ["a"]
    assert caplog.text == ""


async def test_a_request_found_at_the_end_gets_the_answer_of_an_ended_attempt(tmp_path):
    """Rule 7: the request runs nothing, and its answer says why."""
    attempts = AttemptStore(tmp_path / "config")
    folder = attempts.make()
    toolset = GateToolset()
    exchange = Exchange(attempts, folder, turn_grant(toolset), interval_s=60)
    await exchange.start()
    await asyncio.sleep(0.3)  # the first check has run: the folder was empty
    (folder.calls / f"{ID_A}.request.json").write_text('{"name": "echo", "arguments": {"text": "late"}}')
    await exchange.stop()
    answer = json.loads((folder.calls / f"{ID_A}.response.json").read_text(encoding="utf-8"))
    assert answer == {"outcome": "refused", "content": ENDED_MESSAGE}
    assert toolset.calls == []
    await in_pool(attempts.remove, folder)


async def test_the_command_exits_3_when_the_calls_folder_goes_during_a_call(live):
    """Rule 7: `wocai` that waits for an answer stops when the attempt ends."""
    call = asyncio.create_task(live.wocai("wait", "--args-file", str(_args(live, {"key": "never"}))))
    await _until(lambda: len(live.exchange._calls) == 1)
    await live.exchange.stop()
    await in_pool(live.attempts.remove, live.folder)
    code, _, err = await call
    assert code == 3
    assert "has ended" in err


async def test_a_call_taken_before_the_end_records_nothing_after_it(live, monkeypatch):
    """W1: the request is taken, the attempt ends while its read runs, and
    the tool gets no call: the answer is the one of an ended attempt."""
    release = threading.Event()
    reading = threading.Event()
    real_read = live.attempts.read_request

    def slow_read(folder, call_id):
        reading.set()
        release.wait(10)
        return real_read(folder, call_id)

    monkeypatch.setattr(live.attempts, "read_request", slow_read)
    live.put(ID_A, {"name": "echo", "arguments": {"text": "late"}})
    await _until(reading.is_set)
    await live.exchange.stop()
    release.set()
    answer = await live.answer(ID_A)
    assert answer == {"outcome": "refused", "content": ENDED_MESSAGE}
    assert live.toolset.calls == []


async def test_names_that_stay_in_calls_do_not_starve_a_new_request(live, monkeypatch):
    """S1: replays of used ids stay in calls, but they are never looked at
    again, so they do not fill the requests of one check."""
    monkeypatch.setattr(exchange_module, "MAX_TAKEN_PER_CHECK", 2)
    for call_id in (ID_A, ID_B):
        live.put(call_id, {"name": "echo", "arguments": {"text": call_id[0]}})
        await live.answer(call_id)
        live.answer_path(call_id).unlink()
        live.put(call_id, {"name": "echo", "arguments": {"text": "replay"}})
    live.put(ID_C, {"name": "echo", "arguments": {"text": "new"}})
    assert (await live.answer(ID_C))["content"] == "new"
    assert [call.arguments["text"] for call in live.toolset.calls] == ["a", "b", "new"]


async def test_a_calls_folder_that_is_refused_stops_the_check_with_one_log_line(live, monkeypatch, caplog):
    """S2: when calls is not a plain folder, the check stops and says so one
    time; it does not write a traceback every 100 ms."""

    def refused(*args):
        raise CallsFolderRefused(f"{live.folder.calls} is not a plain folder")

    with caplog.at_level(logging.DEBUG, logger="wocai.copilot.exchange"):
        monkeypatch.setattr(live.attempts, "pending", refused)
        await _until(lambda: live.exchange._check is not None and live.exchange._check.done())
        await asyncio.sleep(0.2)
    records = [record for record in caplog.records if record.name == "wocai.copilot.exchange"]
    assert len(records) == 1
    assert "stops" in records[0].getMessage()


async def test_the_check_goes_on_after_a_failure_and_logs_a_repeat_once(live, monkeypatch, caplog):
    """S2 and S3: a check that raises does not end the exchange; the same
    failure is one full log line, and its repeats are at debug level."""
    real_pending = live.attempts.pending
    failures = [0]

    def flaky(*args):
        if failures[0] < 5:
            failures[0] += 1
            raise RuntimeError("the disk is busy")
        return real_pending(*args)

    with caplog.at_level(logging.DEBUG, logger="wocai.copilot.exchange"):
        monkeypatch.setattr(live.attempts, "pending", flaky)
        live.put(ID_A, {"name": "echo", "arguments": {"text": "after"}})
        assert (await live.answer(ID_A))["content"] == "after"
    levels = [record.levelno for record in caplog.records if "failed" in record.getMessage()]
    assert levels.count(logging.ERROR) == 1
    assert levels.count(logging.DEBUG) == 4


async def test_an_answer_that_cannot_be_written_is_a_log_line(live, monkeypatch, caplog):
    """S3, rule 6: an answer that cannot be written after its tries is a log
    line; the exchange goes on."""
    real_answer = live.attempts.answer
    broken = [True]

    def answer(folder, call_id, text):
        if broken[0]:
            broken[0] = False
            raise PermissionError(13, "Access is denied")
        return real_answer(folder, call_id, text)

    monkeypatch.setattr(live.attempts, "answer", answer)
    with caplog.at_level(logging.ERROR, logger="wocai.copilot.exchange"):
        live.put(ID_A, {"name": "echo", "arguments": {"text": "lost"}})
        await _until(lambda: "could not be written" in caplog.text)
    live.put(ID_B, {"name": "echo", "arguments": {"text": "next"}})
    assert (await live.answer(ID_B))["content"] == "next"
    assert not live.answer_path(ID_A).exists()


async def test_an_oplock_on_an_answer_name_does_not_stop_the_event_loop(live):
    """H1: code in the attempt takes a batch oplock on the answer name of its
    request. The answer waits in a worker thread until that code ends; the
    event loop, and so other calls, the time limit and Stop, go on."""
    holder = await asyncio.create_subprocess_exec(
        sys.executable, str(HOLDER), str(live.folder.calls), ID_A, "60",
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        assert (await asyncio.wait_for(holder.stdout.readline(), 30)).strip() == b"ready"
        await _until(lambda: (live.folder.taken / f"{ID_A}.request.json").exists())
        gaps = await _loop_gaps(1.0)
        assert max(gaps) < 0.3
        # The answer waits. (The test must not open the answer name: an open
        # would wait for the oplock too.)
        assert len(live.exchange._calls) == 1
        live.put(ID_B, {"name": "echo", "arguments": {"text": "meanwhile"}})
        assert (await live.answer(ID_B))["content"] == "meanwhile"
    finally:
        if holder.returncode is None:
            holder.kill()
        await holder.wait()
    assert (await _answer_written(live, ID_A))["content"] == "held"


async def test_a_large_request_is_parsed_off_the_event_loop(live):
    """M2: the parse of a request of a hostile shape runs in a worker
    thread; the event loop goes on."""
    count = (8 * 1024 * 1024) // 3
    body = b'{"name": "echo", "arguments": {"text": "x", "a": [' + b"[]," * (count - 1) + b"[]]}}"
    live.put(ID_A, body)
    waiting = asyncio.create_task(live.answer(ID_A, timeout_s=60))
    gaps = await _loop_gaps(1.0)
    assert max(gaps) < 0.3
    assert (await waiting)["content"] == "x"


@pytest.fixture
async def other(tmp_path: Path):
    """A second attempt with its own exchange, on the same pool."""
    attempts = AttemptStore(tmp_path / "config")
    folder = await in_pool(attempts.make)
    toolset = GateToolset()
    exchange = Exchange(attempts, folder, turn_grant(toolset), interval_s=0.02)
    await exchange.start()
    yield Live(attempts, folder, exchange, toolset)
    await exchange.stop()
    await in_pool(attempts.remove, folder)


async def _round_trip_s(live: Live, call_id: str) -> float:
    loop = asyncio.get_running_loop()
    started = loop.time()
    live.put(call_id, {"name": "echo", "arguments": {"text": "B"}})
    assert (await live.answer(call_id))["content"] == "B"
    return loop.time() - started


async def test_one_attempt_cannot_hold_every_thread_of_the_pool(live, other):
    """Round 2, item 1: nine oplocks on answer names in attempt A hold at
    most two threads of the pool; attempt B still gets its answer at once."""
    holders = []
    try:
        for index in range(9):
            holder = await asyncio.create_subprocess_exec(
                sys.executable, str(HOLDER), str(live.folder.calls), f"{index:032x}", "60",
                stdout=asyncio.subprocess.PIPE,
            )
            holders.append(holder)
            assert (await asyncio.wait_for(holder.stdout.readline(), 30)).strip() == b"ready"
        await _until(lambda: len(list(live.folder.taken.glob("*.request.json"))) == 9)
        await asyncio.sleep(0.3)
        assert await _round_trip_s(other, ID_A) < 1.0
    finally:
        for holder in holders:
            if holder.returncode is None:
                holder.kill()
            await holder.wait()


async def test_a_flood_of_large_requests_does_not_hold_another_attempt(live, other):
    """Round 2, item 1, the form with no oplock: large requests of a hostile
    shape in attempt A, and a small call of attempt B is answered at once."""
    count = (16 * 1024 * 1024) // 3
    body = b'{"name": "echo", "arguments": {"text": "x", "a": [' + b"[]," * (count - 1) + b"[]]}}"
    for index in range(8):
        live.put(f"{index:032x}", body)
    await _until(lambda: len(list(live.folder.taken.glob("*.request.json"))) >= 2)
    assert await _round_trip_s(other, ID_A) < 1.0
    for index in range(8):
        assert (await live.answer(f"{index:032x}", timeout_s=120))["content"] == "x"


async def test_a_request_that_stays_held_is_given_up_with_an_answer(live, monkeypatch):
    """Round 2, item 3: `wocai` does not wait until the time limit."""
    monkeypatch.setattr(exchange_module, "MAX_TAKE_TRIES", 2)
    live.put(ID_A, {"name": "echo", "arguments": {"text": "held"}})
    with held_exclusively(live.folder.calls / f"{ID_A}.request.json"):
        answer = await live.answer(ID_A)
    assert answer == {"outcome": "refused", "content": exchange_module.HELD_MESSAGE}
    await asyncio.sleep(0.2)
    assert live.toolset.calls == []
    assert (live.folder.calls / f"{ID_A}.request.json").is_file()


async def test_only_ids_that_stay_in_calls_are_skipped(live):
    """Round 2, item 4: a taken id is not kept; a replay of it is refused
    once and then skipped."""
    live.put(ID_A, {"name": "echo", "arguments": {"text": "first"}})
    await live.answer(ID_A)
    assert live.exchange._skip == set()
    live.answer_path(ID_A).unlink()
    live.put(ID_A, {"name": "echo", "arguments": {"text": "again"}})
    await _until(lambda: ID_A in live.exchange._skip)
    assert [call.arguments for call in live.toolset.calls] == [{"text": "first"}]


async def test_a_cancel_during_the_make_removes_the_new_folder(tmp_path, monkeypatch):
    """Round 2, item 5: no folder and no open `held` file stay."""
    from wocai.copilot.open_mode import Open
    from wocai.copilot.runner import CopilotRunner, run_with_grant

    attempts = AttemptStore(tmp_path / "config")
    real_make = attempts.make
    started = threading.Event()

    def slow_make():
        started.set()
        time.sleep(0.5)
        return real_make()

    monkeypatch.setattr(attempts, "make", slow_make)

    async def no_event(event) -> None:
        return None

    attempt = asyncio.create_task(
        run_with_grant(
            CopilotRunner(command=("wocai-no-such-copilot",), venv_scripts=Path(sys.executable).parent),
            attempts,
            turn_grant(GateToolset()),
            cwd=tmp_path,
            prompt_file=tmp_path / "prompt.md",
            model=None,
            mode=Open(),
            share_file=tmp_path / "session.md",
            time_limit_s=60,
            on_event=no_event,
        )
    )
    await _until(started.is_set)
    attempt.cancel()
    with pytest.raises(asyncio.CancelledError):
        await attempt
    await _until(lambda: attempts.root.exists() and attempt_folders(attempts) == [], timeout_s=10)


async def _answer_written(live: Live, call_id: str, timeout_s: float = 30) -> dict:
    """The answer, once it is more than the empty file of the holder."""
    path = live.answer_path(call_id)
    for _ in range(int(timeout_s / 0.05)):
        if path.exists() and path.stat().st_size:
            return json.loads(path.read_text(encoding="utf-8"))
        await asyncio.sleep(0.05)
    raise AssertionError(f"no answer for {call_id}")


async def _loop_gaps(seconds: float) -> list[float]:
    """The times between ticks of 10 ms on the event loop, for `seconds`."""
    loop = asyncio.get_running_loop()
    gaps: list[float] = []
    last = start = loop.time()
    while loop.time() - start < seconds:
        await asyncio.sleep(0.01)
        now = loop.time()
        gaps.append(now - last)
        last = now
    return gaps


def _text(data: bytes) -> str:
    return data.decode("utf-8").replace("\r\n", "\n")


def _args(live: Live, arguments: dict) -> Path:
    path = live.folder.path.parent.parent / f"args-{len(list(live.folder.path.parent.parent.iterdir()))}.json"
    path.write_text(json.dumps(arguments), encoding="utf-8")
    return path


async def _until(condition, timeout_s: float = 30) -> None:
    for _ in range(int(timeout_s / 0.02)):
        if condition():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the condition never held")
