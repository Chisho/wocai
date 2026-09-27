"""WorkerClient (Phase 8B, extended Phase 8C): the old executor's interface
over the socket, plus env_state/sync/forget, with the app's own deadline and
a strict, capped answer."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import uuid4

import pytest

from tests.worker_harness import ready_venv, worker_client
from wocai.runtime.worker_client import WorkerBusy, WorkerClient, WorkerRefused, WorkerUnavailable
from wocai.worker.schema import SYNC_LINE_FRAME_CAP, ScriptLimits

LIMITS = ScriptLimits(timeout_s=0.5, memory_cap_mb=1024, output_cap_bytes=1024)


async def noop(_: str) -> None:
    pass


def http(status: int, body: bytes) -> bytes:
    return f"HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\nContent-Type: application/json\r\n\r\n".encode() + body


def _chunked(status: int, body: bytes) -> bytes:
    head = f"HTTP/1.1 {status} X\r\nTransfer-Encoding: chunked\r\nContent-Type: application/x-ndjson\r\n\r\n".encode()
    return head + f"{len(body):x}\r\n".encode() + body + b"\r\n0\r\n\r\n"


_fake_servers: list[asyncio.base_events.Server] = []


@pytest.fixture(autouse=True)
async def _close_fake_workers():
    """Every `fake_worker` server this test opened is closed at its end
    (fix round 1, Minor): `fake_worker` returns only the socket path, so
    this is the one place that holds the servers to close. `wait_closed`
    too (fix round 2, Minor), so the fixture does not return before the
    server has actually released its socket — `fake_worker`'s own handler
    always answers and returns, so this resolves quickly. Bounded all the
    same: a test whose handler never returns (a deliberate stall) manages
    its own server locally instead of through `fake_worker` for exactly
    this reason, but the bound stays here too, so a future test that gets
    this wrong fails fast instead of hanging the whole suite."""
    yield
    for server in _fake_servers:
        server.close()
    for server in _fake_servers:
        try:
            await asyncio.wait_for(server.wait_closed(), 5)
        except TimeoutError:
            pass
    _fake_servers.clear()


async def fake_worker(
    tmp_path: Path, *, status: int = 200, body: bytes = b"", chunked_body: bytes | None = None
) -> Path:
    """A one-shot socket server, on a fresh socket path under `tmp_path`,
    that answers its single request with a canned HTTP answer: a plain
    Content-Length body, or a `Transfer-Encoding: chunked` one when
    `chunked_body` is given."""
    sock = tmp_path / f"fake-{uuid4().hex}.sock"
    answer = _chunked(status, chunked_body) if chunked_body is not None else http(status, body)

    async def handle(reader, writer):
        await reader.read(65536)
        writer.write(answer)
        await writer.drain()
        writer.close()

    server = await asyncio.start_unix_server(handle, path=str(sock))
    _fake_servers.append(server)
    return sock


# -- run ----------------------------------------------------------------


async def test_the_real_worker_runs_a_script(script_worker, tmp_path):
    ready_venv(script_worker, tmp_path)
    script = tmp_path / "s.py"
    script.write_text("print('hi')", encoding="utf-8")
    result = await worker_client().run(project_root=tmp_path, script=script, cwd=tmp_path, limits=LIMITS)
    assert result.exit_code == 0 and result.stdout.strip() == "hi"


async def test_a_missing_socket_is_unavailable(tmp_path):
    with pytest.raises(WorkerUnavailable):
        await WorkerClient(socket=tmp_path / "none.sock").run(
            project_root=tmp_path, script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS
        )


async def test_a_stalled_worker_ends_by_the_apps_deadline(tmp_path):
    sock = tmp_path / "stall.sock"

    async def handle(reader, writer):
        await reader.read(65536)
        await asyncio.sleep(3600)

    server = await asyncio.start_unix_server(handle, path=str(sock))
    try:
        with pytest.raises(WorkerUnavailable, match="deadline"):
            await asyncio.wait_for(
                WorkerClient(socket=sock, grace_s=0.3).run(
                    project_root=tmp_path, script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS
                ),
                10,
            )
    finally:
        server.close()


async def test_an_oversized_answer_is_refused(tmp_path):
    sock = await fake_worker(tmp_path, body=b"x" * 1_000_000)
    with pytest.raises(WorkerUnavailable, match="too large"):
        await WorkerClient(socket=sock).run(
            project_root=tmp_path, script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS
        )


@pytest.mark.parametrize("body", [b"{}", b'{"exit_code": 0, "extra": 1}', b"not json"])
async def test_a_malformed_answer_is_refused(tmp_path, body):
    sock = await fake_worker(tmp_path, body=body)
    with pytest.raises(WorkerUnavailable, match="malformed"):
        await WorkerClient(socket=sock).run(
            project_root=tmp_path, script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS
        )


async def test_a_refusal_names_its_code(script_worker, tmp_path):
    ready_venv(script_worker, tmp_path)
    with pytest.raises(WorkerRefused) as exc:
        await worker_client().run(
            project_root=tmp_path, script=Path("/etc/hostname"), cwd=tmp_path, limits=LIMITS
        )
    assert exc.value.code == "path_outside_projects"


async def test_a_5xx_is_unavailable(tmp_path):
    sock = await fake_worker(tmp_path, status=500, body=b"{}")
    with pytest.raises(WorkerUnavailable, match="HTTP 500"):
        await WorkerClient(socket=sock).run(
            project_root=tmp_path, script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS
        )


async def test_a_worker_that_drips_bytes_ends_by_the_total_deadline(tmp_path):
    """Phase 8B final review: each byte arrives inside httpx's per-read
    timeout, so only one deadline over the whole exchange ends the call."""
    sock = tmp_path / "drip.sock"

    async def handle(reader, writer):
        await reader.read(65536)
        writer.write(b"HTTP/1.1 200 X\r\nContent-Length: 1000\r\nContent-Type: application/json\r\n\r\n")
        for _ in range(1000):
            writer.write(b" ")
            await writer.drain()
            await asyncio.sleep(0.1)
        writer.close()

    server = await asyncio.start_unix_server(handle, path=str(sock))
    try:
        started = asyncio.get_running_loop().time()
        with pytest.raises(WorkerUnavailable, match="no answer before the deadline"):
            await asyncio.wait_for(
                WorkerClient(socket=sock, grace_s=0.3).run(
                    project_root=tmp_path, script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS
                ),
                10,
            )
        assert asyncio.get_running_loop().time() - started < 3
    finally:
        server.close()


async def test_an_unavailable_worker_names_the_cause(tmp_path):
    with pytest.raises(WorkerUnavailable, match=r"^ConnectError: .+"):
        await WorkerClient(socket=tmp_path / "none.sock").run(
            project_root=tmp_path, script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS
        )


# -- env_state, sync, forget (Phase 8C) ----------------------------------


async def test_sync_streams_lines_in_order_then_returns_the_result(script_worker, tmp_path):
    project = tmp_path / "p"
    (project / "environment").mkdir(parents=True)
    (project / "environment" / "requirements.in").write_text("tinyprint\n")
    seen = []

    async def on_line(line):
        seen.append(line)

    result = await worker_client().sync(project, mode="sync", on_line=on_line)
    assert result.status == "ok" and "tinyprint==2.0" in result.pins
    assert seen


async def test_env_state_is_none_before_a_sync(script_worker, tmp_path):
    (tmp_path / "q").mkdir()
    assert await worker_client().env_state(tmp_path / "q") is None


async def test_forget_after_sync_leaves_no_state(script_worker, tmp_path):
    project = tmp_path / "f"
    (project / "environment").mkdir(parents=True)
    (project / "environment" / "requirements.in").write_text("")

    async def ignore(_):
        pass

    await worker_client().sync(project, mode="sync", on_line=ignore)
    await worker_client().forget(project)
    assert await worker_client().env_state(project) is None


async def test_a_sync_answer_with_no_result_frame_is_unavailable(tmp_path):
    sock = await fake_worker(tmp_path, chunked_body=b'{"line":"x"}\n')
    with pytest.raises(WorkerUnavailable, match="no result"):
        await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=noop)


async def test_a_sync_line_over_the_cap_is_unavailable(tmp_path):
    sock = await fake_worker(tmp_path, chunked_body=b'{"line":"' + b"x" * 20_000 + b'"}\n')
    with pytest.raises(WorkerUnavailable, match="line too long"):
        await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=noop)


async def test_a_409_is_worker_busy(tmp_path):
    sock = await fake_worker(tmp_path, status=409, body=b'{"error":"env_busy"}')
    with pytest.raises(WorkerBusy):
        await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=noop)


async def test_a_missing_socket_is_unavailable_for_every_method(tmp_path):
    client = WorkerClient(socket=tmp_path / "none.sock")
    with pytest.raises(WorkerUnavailable):
        await client.env_state(tmp_path)
    with pytest.raises(WorkerUnavailable):
        await client.forget(tmp_path)


async def test_an_on_line_exception_reaches_the_caller_unchanged(tmp_path):
    """Fix round 1, Important 1: `on_line` is the caller's own code. A bug
    in it must surface as itself, not be folded into "the worker's answer
    was malformed" — those are different failures with different owners."""
    sock = await fake_worker(tmp_path, chunked_body=b'{"line":"x"}\n')

    async def bad_on_line(_: str) -> None:
        raise ValueError("mine")

    with pytest.raises(ValueError, match="mine"):
        await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=bad_on_line)


async def test_a_sync_refusal_body_over_the_cap_is_unavailable(tmp_path):
    """Fix round 1, Important 3: the non-200 branch of `sync` must cap its
    read of the error body too, the same as `_post` caps every other
    answer."""
    sock = await fake_worker(tmp_path, status=400, body=b'{"error":"' + b"x" * 100_000 + b'"}')
    with pytest.raises(WorkerUnavailable, match="too large"):
        await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=noop)


async def test_an_on_line_timeout_error_reaches_the_caller_unchanged(tmp_path):
    """Fix round 2, Important 1: the fix round 1 change moved parsing out of
    `on_line`'s way, but `await on_line(...)` still sat inside the same
    `except (TimeoutError, httpx.ReadTimeout)` that reports the deadline —
    so a `TimeoutError` the callback itself raises was still reclassified
    as "no answer before the deadline", exactly the bug round 1 was meant
    to close, for one particular exception type."""
    sock = await fake_worker(tmp_path, chunked_body=b'{"line":"x"}\n')

    async def bad_on_line(_: str) -> None:
        raise TimeoutError("mine")

    with pytest.raises(TimeoutError, match="mine"):
        await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=bad_on_line)


async def test_a_sync_deadline_expiry_is_still_worker_unavailable(tmp_path, monkeypatch):
    """The other half of fix round 2, Important 1: distinguishing on_line's
    own TimeoutError from the deadline's own must not break the deadline
    case itself. SYNC_TIMEOUT_S is shrunk so the deadline can actually be
    reached inside a test.

    Its server manages its own lifecycle with a plain `try/finally`, the
    same as `test_a_stalled_worker_ends_by_the_apps_deadline` above —
    not through `fake_worker`/`_fake_servers` — because its handler never
    returns (it holds the connection open past the deadline on purpose),
    so `_close_fake_workers`' `wait_closed()` would wait on it forever."""
    monkeypatch.setattr("wocai.runtime.worker_client.SYNC_TIMEOUT_S", 0.2)
    sock = tmp_path / "stall.sock"

    async def handle(reader, writer):
        await reader.read(65536)
        await asyncio.sleep(3600)

    server = await asyncio.start_unix_server(handle, path=str(sock))
    try:
        with pytest.raises(WorkerUnavailable, match="deadline"):
            await asyncio.wait_for(
                WorkerClient(socket=sock, grace_s=0.1).sync(tmp_path, mode="sync", on_line=noop), 10
            )
    finally:
        server.close()


async def test_a_non_object_sync_frame_is_malformed(tmp_path):
    """Fix round 2, Minor: a top-level JSON value that is not an object
    (a number, a list, ...) must be "malformed answer", not a bare
    TypeError from an unguarded dict-shaped check."""
    sock = await fake_worker(tmp_path, chunked_body=b"[1]\n")
    with pytest.raises(WorkerUnavailable, match="malformed"):
        await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=noop)


async def test_a_client_that_goes_away_during_a_sync_kills_uv_and_frees_the_key(tmp_path, monkeypatch):
    """A cancelled sync (the app stops, a task is cancelled) closes the
    connection: the worker kills uv's process group and frees the venv's
    key, so the next sync or delete of the project is not refused. A second
    worker finds a fake `uv` first on its PATH: it writes its pid and then
    waits, so the cancel always comes while uv runs. No network."""
    import os
    import signal

    from tests.worker_harness import start_worker

    pids = tmp_path / "uv-pids"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_uv = bin_dir / "uv"
    fake_uv.write_text(
        f"#!/bin/sh\necho $$ >> {pids}\necho 'fake uv runs' >&2\nexec sleep 300\n", encoding="utf-8"
    )
    fake_uv.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    root = tmp_path / "root"
    project = root / "p"
    (project / "environment").mkdir(parents=True)
    (project / "environment" / "requirements.in").write_text("tinyprint\n", encoding="utf-8")
    sock = tmp_path / "w.sock"
    proc = start_worker(sock, root, envs_root=tmp_path / "envs", wheels=Path(os.environ["WOCAI_WHEELS"]))
    try:
        client = WorkerClient(socket=sock)
        lines: list[str] = []

        async def on_line(line: str) -> None:
            lines.append(line)

        task = asyncio.create_task(client.sync(project, mode="sync", on_line=on_line))
        async with asyncio.timeout(15):
            while "fake uv runs" not in lines:
                await asyncio.sleep(0.02)
        uv_pid = int(pids.read_text(encoding="utf-8").split()[0])
        # The sync is live: the worker refuses a delete of the same venv.
        with pytest.raises(WorkerBusy):
            await client.forget(project)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        async def gone() -> None:
            while True:
                try:
                    os.kill(uv_pid, 0)
                except ProcessLookupError:
                    return
                await asyncio.sleep(0.02)

        async with asyncio.timeout(10):
            await gone()
        # The key is free: the delete is not refused any more.
        async with asyncio.timeout(10):
            while True:
                try:
                    await client.forget(project)
                    break
                except WorkerBusy:
                    await asyncio.sleep(0.02)
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10)


# -- final review ---------------------------------------------------------


async def test_a_result_frame_over_the_line_cap_is_read(tmp_path):
    """The line cap is for uv's log lines. The result frame carries the
    whole requirements.txt, which can be much longer; the answer cap
    bounds it."""
    pins = "# wocai: requirements.in sha256=" + "a" * 64 + "\n" + "pkg==1.0\n    # via -r requirements.in\n" * 1000
    frame = json.dumps(
        {"result": {"status": "ok", "pins": pins, "in_sha256": "a" * 64, "txt_sha256": "b" * 64, "error": None}}
    )
    assert len(frame) > SYNC_LINE_FRAME_CAP
    sock = await fake_worker(tmp_path, chunked_body=b'{"line":"x"}\n' + frame.encode() + b"\n")
    result = await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=noop)
    assert result.status == "ok" and result.pins == pins


async def test_a_uv_log_line_over_the_cap_is_cut_by_the_worker(tmp_path, monkeypatch):
    """A long resolver line reaches the app cut, with a note, and the sync
    ends with its own reason, not with "line too long". A fake uv, first on
    the worker's PATH, writes one 100 KiB line (non-ASCII too, which JSON
    escapes to six characters) and fails. No network."""
    import os
    import signal
    import sys

    from tests.worker_harness import start_worker

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_uv = bin_dir / "uv"
    fake_uv.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stderr.write('ü' * 1000 + 'x' * 100_000 + chr(10))\nsys.exit(1)\n",
        encoding="utf-8",
    )
    fake_uv.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    root = tmp_path / "root"
    project = root / "p"
    (project / "environment").mkdir(parents=True)
    (project / "environment" / "requirements.in").write_text("tinyprint\n", encoding="utf-8")
    sock = tmp_path / "w.sock"
    proc = start_worker(sock, root, envs_root=tmp_path / "envs", wheels=Path(os.environ["WOCAI_WHEELS"]))
    try:
        lines: list[str] = []

        async def on_line(line: str) -> None:
            lines.append(line)

        result = await WorkerClient(socket=sock).sync(project, mode="sync", on_line=on_line)
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10)
    assert result.status == "failed" and (result.error or "").endswith("exited with 1")
    cut = next(line for line in lines if line.endswith(" [wocai: line cut]"))
    assert cut.startswith("ü" * 1000 + "x")
    assert len(json.dumps({"line": cut}, separators=(",", ":"))) <= SYNC_LINE_FRAME_CAP
