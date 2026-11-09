"""The exchange of the `wocai` command (sandbox design §5.1): each of its
seven rules, on the test's event loop. The round trips run the real
`wocai.exe` as an asyncio subprocess, so the loop stays free to answer."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path

import pytest

from tests.copilot_helpers import WOCAI_EXE, EchoToolset, turn_grant
from tests.junctions import held_exclusively, make_junction
from wocai.copilot import exchange as exchange_module
from wocai.copilot.exchange import ENDED_MESSAGE, Exchange
from wocai.store.attempts import REQUEST_MAX_BYTES, AttemptFolder, AttemptStore
from wocai.store.paths import PathError
from wocai.tooltypes import ToolCall, ToolResult, ToolSpec

ID_A = "a" * 32
ID_B = "b" * 32
ID_C = "c" * 32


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
    folder = attempts.make()
    toolset = GateToolset()
    exchange = Exchange(attempts, folder, turn_grant(toolset), interval_s=0.02)
    exchange.start()
    yield Live(attempts, folder, exchange, toolset)
    for gate in toolset.gates.values():
        gate.set()
    await _until(lambda: exchange.in_flight == 0)
    exchange.stop()
    await attempts.remove(folder)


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
    await _until(lambda: live.exchange.in_flight == 1)
    assert await live.wocai("echo", "--text", "meanwhile") == (0, "meanwhile\n", "")
    assert not long_call.done()
    live.toolset.gate("long").set()
    assert (await long_call)[:2] == (0, "waited long\n")


async def test_the_calls_in_flight_are_capped(live, monkeypatch):
    monkeypatch.setattr(exchange_module, "MAX_IN_FLIGHT", 1)
    live.put(ID_A, {"name": "wait", "arguments": {"key": "a"}})
    await _until(lambda: live.exchange.in_flight == 1)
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
        exchange._check_once()
        assert len(list(folder.taken.iterdir())) == 2
        await _until(lambda: exchange.in_flight == 0)
    finally:
        exchange.stop()
        await attempts.remove(folder)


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
        (b'{"name": "echo", "arguments": {}, "token": "SECRET"}', "token"),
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
    live.exchange.stop()
    await live.attempts.remove(live.folder)
    with caplog.at_level(logging.WARNING, logger="wocai.copilot.exchange"):
        live.toolset.gate("a").set()
        await _until(lambda: live.exchange.in_flight == 0)
    assert live.toolset.ended == ["a"]
    assert caplog.text == ""


async def test_a_request_found_at_the_end_gets_the_answer_of_an_ended_attempt(tmp_path):
    """Rule 7: the request runs nothing, and its answer says why."""
    attempts = AttemptStore(tmp_path / "config")
    folder = attempts.make()
    toolset = GateToolset()
    exchange = Exchange(attempts, folder, turn_grant(toolset), interval_s=60)
    exchange.start()
    await asyncio.sleep(0)  # the first check has run: the folder was empty
    (folder.calls / f"{ID_A}.request.json").write_text('{"name": "echo", "arguments": {"text": "late"}}')
    exchange.stop()
    answer = json.loads((folder.calls / f"{ID_A}.response.json").read_text(encoding="utf-8"))
    assert answer == {"outcome": "refused", "content": ENDED_MESSAGE}
    assert toolset.calls == []
    await attempts.remove(folder)


async def test_the_command_exits_3_when_the_calls_folder_goes_during_a_call(live):
    """Rule 7: `wocai` that waits for an answer stops when the attempt ends."""
    call = asyncio.create_task(live.wocai("wait", "--args-file", str(_args(live, {"key": "never"}))))
    await _until(lambda: live.exchange.in_flight == 1)
    live.exchange.stop()
    await live.attempts.remove(live.folder)
    code, _, err = await call
    assert code == 3
    assert "has ended" in err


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
