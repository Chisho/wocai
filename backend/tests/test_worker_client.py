"""WorkerClient (Phase 8B): the old executor's interface, over the socket,
with the app's own deadline and a strict, capped answer."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from tests.worker_harness import worker_client
from wocai.runtime.worker_client import WorkerClient, WorkerRefused, WorkerUnavailable
from wocai.worker.schema import ScriptLimits

LIMITS = ScriptLimits(timeout_s=0.5, memory_cap_mb=1024, output_cap_bytes=1024)


async def fake_worker(sock: Path, answer: bytes | None):
    """A socket server that sends `answer` raw, or never answers (None)."""
    async def handle(reader, writer):
        await reader.read(65536)
        if answer is None:
            await asyncio.sleep(3600)
        writer.write(answer)
        await writer.drain()
        writer.close()

    return await asyncio.start_unix_server(handle, path=str(sock))


def http(status: int, body: bytes) -> bytes:
    return f"HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\nContent-Type: application/json\r\n\r\n".encode() + body


async def test_the_real_worker_runs_a_script(tmp_path):
    script = tmp_path / "s.py"
    script.write_text("print('hi')", encoding="utf-8")
    result = await worker_client().run(script=script, cwd=tmp_path, limits=LIMITS)
    assert result.exit_code == 0 and result.stdout.strip() == "hi"


async def test_a_missing_socket_is_unavailable(tmp_path):
    with pytest.raises(WorkerUnavailable):
        await WorkerClient(socket=tmp_path / "none.sock").run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS)


async def test_a_stalled_worker_ends_by_the_apps_deadline(tmp_path):
    sock = tmp_path / "stall.sock"
    server = await fake_worker(sock, None)
    try:
        with pytest.raises(WorkerUnavailable, match="deadline"):
            await asyncio.wait_for(
                WorkerClient(socket=sock, grace_s=0.3).run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS), 10
            )
    finally:
        server.close()


async def test_an_oversized_answer_is_refused(tmp_path):
    sock = tmp_path / "big.sock"
    server = await fake_worker(sock, http(200, b"x" * 1_000_000))
    try:
        with pytest.raises(WorkerUnavailable, match="too large"):
            await WorkerClient(socket=sock).run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS)
    finally:
        server.close()


@pytest.mark.parametrize("body", [b"{}", b'{"exit_code": 0, "extra": 1}', b"not json"])
async def test_a_malformed_answer_is_refused(tmp_path, body):
    sock = tmp_path / "bad.sock"
    server = await fake_worker(sock, http(200, body))
    try:
        with pytest.raises(WorkerUnavailable, match="malformed"):
            await WorkerClient(socket=sock).run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS)
    finally:
        server.close()


async def test_a_refusal_names_its_code(tmp_path):
    with pytest.raises(WorkerRefused) as exc:
        await worker_client().run(script=Path("/etc/hostname"), cwd=tmp_path, limits=LIMITS)
    assert exc.value.code == "path_outside_projects"


async def test_a_5xx_is_unavailable(tmp_path):
    sock = tmp_path / "err.sock"
    server = await fake_worker(sock, http(500, b"{}"))
    try:
        with pytest.raises(WorkerUnavailable, match="HTTP 500"):
            await WorkerClient(socket=sock).run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS)
    finally:
        server.close()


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
                WorkerClient(socket=sock, grace_s=0.3).run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS), 10
            )
        assert asyncio.get_running_loop().time() - started < 3
    finally:
        server.close()


async def test_an_unavailable_worker_names_the_cause(tmp_path):
    with pytest.raises(WorkerUnavailable, match=r"^ConnectError: .+"):
        await WorkerClient(socket=tmp_path / "none.sock").run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS)
