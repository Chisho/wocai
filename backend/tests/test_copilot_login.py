"""The sign-in to Copilot (SPEC §8, "The sign-in to Copilot"), against the
fake Copilot (`login --device-code`, tests/fake_copilot.py). No test starts
the real `copilot login`, and each test gives its own COPILOT_HOME. Each
sign-in that a test starts ends in the teardown of the `logins` fixture, so
a failed assert leaves no fake that waits."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx
import pytest

from tests.copilot_helpers import fake_command, live_app
from tests.fake_copilot import LOGIN_CODE
from tests.test_copilot_check import alive
from wocai.copilot.login import (
    CODE_MARK,
    EXPIRED,
    NO_OUTPUT,
    NOT_ACCEPTED,
    CopilotLogin,
    NotAccepted,
    parse_code_line,
)
from wocai.main import create_app
from wocai.store.attempts import LOGIN_FILE_MAX_BYTES, stored_account

DEVICE_URL = "https://github.com/login/device"


def code_line(url: str = DEVICE_URL, code: str = LOGIN_CODE) -> str:
    return f"To authenticate, visit {url} and enter code {code}"


REFUSED_LINES = [
    code_line(url="https://evil.example/login/device"),
    code_line(url="http://github.com/login/device"),
    code_line(url="https://user@github.com/login/device"),
    code_line(url="https://github.com:8443/login/device"),
    code_line(url="https://github.com/" + "a" * 200),
    code_line(url="https://github.com.evil.example/login/device"),
    code_line(code="ab12-cd34"),
    code_line(code="ABCDE-1234"),
]


@pytest.fixture
def home(tmp_path: Path, monkeypatch) -> Path:
    """An empty COPILOT_HOME of the test: no account is stored."""
    path = tmp_path / "copilot-home"
    path.mkdir()
    monkeypatch.setenv("COPILOT_HOME", str(path))
    return path


@pytest.fixture
async def logins(home: Path) -> AsyncIterator[Callable[..., CopilotLogin]]:
    """Make a `CopilotLogin`; each one ends at the teardown."""
    made: list[CopilotLogin] = []

    def make(**limits) -> CopilotLogin:
        made.append(CopilotLogin(**limits))
        return made[-1]

    yield make
    for login in made:
        await login.aclose()


def login_spec(tmp_path: Path, monkeypatch, **spec) -> Path:
    """Tell the fake what to do (FAKE_COPILOT_LOGIN). Gives the file that
    lets the fake end: the test makes it."""
    release = tmp_path / "release"
    spec.setdefault("release", str(release))
    spec.setdefault("pid", str(tmp_path / "pid.txt"))
    path = tmp_path / "login.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    monkeypatch.setenv("FAKE_COPILOT_LOGIN", str(path))
    return release


def pids(tmp_path: Path) -> list[int]:
    """The pid of each start of the fake, in order."""
    file = tmp_path / "pid.txt"
    return [int(line) for line in file.read_text(encoding="utf-8").split()] if file.exists() else []


async def until(condition: Callable[[], bool], timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < deadline, "the condition did not come"
        await asyncio.sleep(0.05)


async def until_ended(login: CopilotLogin) -> None:
    await until(lambda: login.state().status != "waiting")


def test_the_code_line():
    line = parse_code_line(code_line(code="AB12-CD34"))
    assert line is not None and line.url == DEVICE_URL and line.code == "AB12-CD34"
    # A dot at the end of the sentence is not part of the code.
    assert parse_code_line(code_line(code="AB12-CD34.")).code == "AB12-CD34"
    assert parse_code_line("Waiting for authorization...") is None


@pytest.mark.parametrize("line", REFUSED_LINES)
def test_another_url_or_code_is_refused(line: str):
    with pytest.raises(NotAccepted):
        parse_code_line(line)


async def test_the_start_shows_the_url_and_the_code(tmp_path: Path, monkeypatch, logins):
    login_spec(tmp_path, monkeypatch)
    login = logins()
    state = await login.start(fake_command())
    assert state.status == "waiting"
    assert state.url == DEVICE_URL
    assert state.code == LOGIN_CODE
    assert state.message is None and state.account is None
    assert login.state() == state


async def test_a_second_start_gives_the_same_sign_in(tmp_path: Path, monkeypatch, logins):
    login_spec(tmp_path, monkeypatch)
    login = logins()
    first, second = await asyncio.gather(login.start(fake_command()), login.start(fake_command()))
    third = await login.start(fake_command())
    assert first == second == third
    assert first.code == LOGIN_CODE
    assert len(pids(tmp_path)) == 1


async def test_exit_0_is_signed_in_with_the_account_read_again(tmp_path: Path, monkeypatch, logins):
    release = login_spec(tmp_path, monkeypatch, account="ana_VNE", last="Signed in successfully.")
    login = logins()
    state = await login.start(fake_command())
    assert state.status == "waiting" and state.account is None
    release.touch()
    await until_ended(login)
    state = login.state()
    assert state.status == "signed_in"
    assert state.account == "ana_VNE"
    assert state.message == "Signed in as ana_VNE. Make sure that this is your account."
    assert state.url is None and state.code is None


async def test_exit_0_with_no_account_says_so(tmp_path: Path, monkeypatch, logins):
    release = login_spec(tmp_path, monkeypatch)
    login = logins()
    await login.start(fake_command())
    release.touch()
    await until_ended(login)
    state = login.state()
    assert state.status == "signed_in" and state.account is None
    assert "no stored account" in state.message


async def test_another_exit_code_fails_with_the_exit_code_and_the_last_line(tmp_path: Path, monkeypatch, logins):
    release = login_spec(tmp_path, monkeypatch, exit=3, last="Error: " + "x" * 400)
    login = logins()
    await login.start(fake_command())
    release.touch()
    await until_ended(login)
    state = login.state()
    assert state.status == "failed"
    assert state.message == "Copilot CLI stopped with exit code 3. Its last line: " + ("Error: " + "x" * 400)[:300]
    assert state.url is None and state.code is None


async def test_a_failure_with_no_line_after_the_code_line(tmp_path: Path, monkeypatch, logins):
    release = login_spec(tmp_path, monkeypatch, lines=[code_line()], exit=4)
    login = logins()
    await login.start(fake_command())
    release.touch()
    await until_ended(login)
    # The code line is not a last line: Copilot gave no other line.
    assert login.state().message == "Copilot CLI stopped with exit code 4 and gave no message."


async def test_the_code_is_in_no_message(tmp_path: Path, monkeypatch, logins):
    release = login_spec(tmp_path, monkeypatch, exit=5, last=f"Error: the device code {LOGIN_CODE} was refused (ZZ99-QQ11)")
    login = logins()
    await login.start(fake_command())
    release.touch()
    await until_ended(login)
    message = login.state().message
    assert LOGIN_CODE not in message and "ZZ99-QQ11" not in message
    assert message.endswith(f"Error: the device code {CODE_MARK} was refused ({CODE_MARK})")


async def test_an_end_before_the_code_line_fails_with_the_last_line(tmp_path: Path, monkeypatch, logins):
    login_spec(
        tmp_path, monkeypatch, lines=["Error: the policy blocks this (code AB12-CD34)"], release="", exit=1
    )
    login = logins()
    state = await login.start(fake_command())
    assert state.status == "failed"
    assert state.message == f"Error: the policy blocks this (code {CODE_MARK})"


async def test_a_closed_output_answers_at_once_and_ends_the_tree(tmp_path: Path, monkeypatch, logins):
    """A program that closes its output and keeps running gets no wait for
    its end. The base Python runs the fake: the venv's launcher would keep
    the pipe open."""
    login_spec(tmp_path, monkeypatch, lines=["Starting..."], close_output=True)
    login = logins()
    started = time.monotonic()
    command = (getattr(sys, "_base_executable", sys.executable), fake_command()[1])
    state = await login.start(command)
    assert time.monotonic() - started < 15
    assert state.status == "failed" and state.message == "Starting..."
    assert not alive(pids(tmp_path)[0])


async def test_a_closed_output_with_no_line(tmp_path: Path, monkeypatch, logins):
    login_spec(tmp_path, monkeypatch, lines=[], close_output=True)
    login = logins()
    command = (getattr(sys, "_base_executable", sys.executable), fake_command()[1])
    state = await login.start(command)
    assert state.status == "failed" and state.message == NO_OUTPUT


async def test_no_code_line_in_time_fails_and_ends_the_tree(tmp_path: Path, monkeypatch, logins):
    login_spec(tmp_path, monkeypatch, lines=["Starting..."])
    login = logins(first_line_s=1)
    started = time.monotonic()
    state = await login.start(fake_command())
    assert time.monotonic() - started < 15
    assert state.status == "failed"
    assert "showed no sign-in code in 1 s" in state.message
    assert "Starting..." in state.message
    assert not alive(pids(tmp_path)[0])


async def test_the_time_limit_ends_the_tree(tmp_path: Path, monkeypatch, logins):
    login_spec(tmp_path, monkeypatch)
    login = logins(limit_s=1.5)
    state = await login.start(fake_command())
    assert state.status == "waiting"
    await until_ended(login)
    state = login.state()
    assert state.status == "failed"
    assert state.message == EXPIRED
    assert not alive(pids(tmp_path)[0])


async def test_cancel_is_idle_and_ends_the_tree(tmp_path: Path, monkeypatch, logins):
    login_spec(tmp_path, monkeypatch)
    login = logins()
    await login.start(fake_command())
    [pid] = pids(tmp_path)
    assert alive(pid)
    state = await login.cancel()
    assert state.status == "idle"
    assert state.url is None and state.code is None and state.message is None
    assert not alive(pid)
    # A new start after the cancel starts a new sign-in.
    again = await login.start(fake_command())
    assert again.status == "waiting" and len(pids(tmp_path)) == 2


async def test_a_start_during_a_cancel_waits_and_starts_a_new_sign_in(tmp_path: Path, monkeypatch, logins):
    login_spec(tmp_path, monkeypatch)
    login = logins()
    await login.start(fake_command())
    cancel = asyncio.create_task(login.cancel())
    await asyncio.sleep(0)
    state = await login.start(fake_command())
    assert (await cancel).status == "idle"
    assert state.status == "waiting" and state.code == LOGIN_CODE
    assert login.state().status == "waiting"
    first, second = pids(tmp_path)
    assert not alive(first) and alive(second)
    assert (await login.cancel()).status == "idle"
    assert not alive(second)


async def test_a_cancel_during_the_start_answers_idle(tmp_path: Path, monkeypatch, logins):
    login_spec(tmp_path, monkeypatch, lines=["Starting..."])
    login = logins()
    start = asyncio.create_task(login.start(fake_command()))
    await until(lambda: len(pids(tmp_path)) == 1)
    cancelled = await login.cancel()
    state = await asyncio.wait_for(start, 10)
    assert cancelled.status == "idle"
    assert state.status == "idle" and state.url is None and state.code is None
    assert not alive(pids(tmp_path)[0])


async def test_the_stop_of_the_app_ends_the_tree(tmp_path: Path, monkeypatch, logins):
    login_spec(tmp_path, monkeypatch)
    login = logins()
    await login.start(fake_command())
    [pid] = pids(tmp_path)
    await login.aclose()
    assert not alive(pid)


@pytest.mark.parametrize("line", REFUSED_LINES)
async def test_a_refused_url_or_code_fails_and_shows_neither(tmp_path: Path, monkeypatch, logins, line: str):
    login_spec(tmp_path, monkeypatch, lines=[line])
    login = logins()
    state = await login.start(fake_command())
    assert state.status == "failed"
    assert state.url is None and state.code is None
    assert state.message == NOT_ACCEPTED
    assert not alive(pids(tmp_path)[0])


async def test_a_missing_copilot_fails(tmp_path: Path, logins):
    login = logins()
    state = await login.start((str(tmp_path / "no-such-copilot.exe"),))
    assert state.status == "failed"
    assert "Copilot CLI was not found" in state.message


async def test_the_code_is_in_no_log_line(tmp_path: Path, monkeypatch, logins, caplog):
    caplog.set_level(logging.DEBUG)
    release = login_spec(tmp_path, monkeypatch, exit=5, last=f"Error after {LOGIN_CODE}")
    login = logins()
    state = await login.start(fake_command())
    assert state.code == LOGIN_CODE
    release.touch()
    await until_ended(login)
    assert login.state().status == "failed"
    assert caplog.records, "the sign-in logs its start and its end"
    assert LOGIN_CODE not in caplog.text


def test_a_config_file_over_1_mib_is_not_read(home: Path):
    user = {"login": "ana_VNE"}
    body = json.dumps({"lastLoggedInUser": user, "loggedInUsers": [user]})
    (home / "config.json").write_text(body, encoding="utf-8")
    assert stored_account(home) == "ana_VNE"
    (home / "config.json").write_text(body + " " * LOGIN_FILE_MAX_BYTES, encoding="utf-8")
    assert stored_account(home) is None


def app_environment(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_COPILOT_COMMAND", json.dumps(list(fake_command())))


async def test_the_routes(tmp_path: Path, monkeypatch, home: Path):
    """The three routes through the API, the account in the check,
    `Cache-Control: no-store` on the four answers, and the Origin guard on
    the two routes that change state."""
    app_environment(tmp_path, monkeypatch)
    release = login_spec(tmp_path, monkeypatch, account="ana_VNE")
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            checked = await http.post("/api/copilot/check")
            assert checked.headers["cache-control"] == "no-store"
            assert checked.json()["found"] is True and checked.json()["account"] is None
            read = await http.get("/api/copilot/login")
            assert read.headers["cache-control"] == "no-store"
            assert read.json() == {"status": "idle", "url": None, "code": None, "message": None, "account": None}

            foreign = {"Origin": "https://evil.example"}
            refused = await http.post("/api/copilot/login", headers=foreign)
            assert refused.status_code == 403
            assert refused.json()["error"]["code"] == "forbidden_origin"
            assert pids(tmp_path) == []

            posted = await http.post("/api/copilot/login")
            assert posted.headers["cache-control"] == "no-store"
            started = posted.json()
            assert started["status"] == "waiting"
            assert started["url"] == DEVICE_URL and started["code"] == LOGIN_CODE
            assert (await http.get("/api/copilot/login")).json() == started
            assert (await http.post("/api/copilot/login")).json() == started

            assert (await http.delete("/api/copilot/login", headers=foreign)).status_code == 403
            deleted = await http.delete("/api/copilot/login")
            assert deleted.headers["cache-control"] == "no-store"
            assert deleted.json()["status"] == "idle"

            assert (await http.post("/api/copilot/login")).json()["status"] == "waiting"
            release.touch()
            deadline = time.monotonic() + 20
            while (state := (await http.get("/api/copilot/login")).json())["status"] == "waiting":
                assert time.monotonic() < deadline
                await asyncio.sleep(0.05)
            assert state["status"] == "signed_in" and state["account"] == "ana_VNE"
            assert (await http.post("/api/copilot/check")).json()["account"] == "ana_VNE"
    finally:
        await app.state.copilot_login.aclose()


def test_the_lifespan_of_the_app_ends_a_sign_in(tmp_path: Path, monkeypatch, home: Path):
    app_environment(tmp_path, monkeypatch)
    login_spec(tmp_path, monkeypatch)
    app = create_app()
    with live_app(app) as url:
        state = httpx.post(f"{url}/api/copilot/login", timeout=40).json()
        assert state["status"] == "waiting"
        [pid] = pids(tmp_path)
        assert alive(pid)
    assert not alive(pid)
