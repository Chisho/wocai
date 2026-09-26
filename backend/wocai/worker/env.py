"""Project environments (Phase 8C): uv compiles requirements.in into pins,
builds one venv per project under the envs root, and installs the pins.
The worker never writes into a project: the app writes requirements.txt
and the log from what this module returns."""

from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
from collections.abc import AsyncIterator
from contextlib import aclosing
from pathlib import Path

from wocai.worker.runner import RequestRefused, _settled, _signal_group, venv_dir
from wocai.worker.schema import PINS_HEADER, SYNC_TIMEOUT_S, EnvSynced, EnvSyncResult, SyncMode

MARKER = ".wocai-synced"
PYTHON_VERSION = "3.12"
# One lock for each venv key. A second sync of the same project while one
# runs is refused (env_busy), not queued.
_locks: dict[str, asyncio.Lock] = {}
# The longest uv log line the worker reads. The default of asyncio (64 KiB)
# is enough for uv; the margin keeps a long resolver message from failing.
_LINE_LIMIT_BYTES = 1 << 20


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_marker(envs_root: Path, key: str) -> EnvSynced | None:
    """The synced state of a venv, or None when it is not built."""
    marker = venv_dir(envs_root, key) / MARKER
    try:
        synced = EnvSynced.model_validate_json(marker.read_bytes())
    except (OSError, ValueError):
        return None
    # A new base interpreter makes every venv stale (G18).
    return synced if synced.python == PYTHON_VERSION else None


def forget(envs_root: Path, key: str) -> None:
    """Remove the venv of a project. A venv that is not there is not an error."""
    shutil.rmtree(venv_dir(envs_root, key), ignore_errors=True)


def uv_env() -> dict[str, str]:
    """An allowlist, like the script's (runner._child_env). UV_NO_CONFIG:
    a script can write ~/.config/uv/uv.toml in wocai-home. The concurrency
    caps keep uv's threads well under the worker's pids_limit (G27)."""
    parent = os.environ
    envs_root = Path(parent.get("WOCAI_ENVS_ROOT", "/data/envs"))
    env = {
        "PATH": parent.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": parent.get("HOME", "/tmp"),
        "LANG": parent.get("LANG", "C.UTF-8"),
        "UV_CACHE_DIR": str(envs_root / "cache"),
        "UV_LINK_MODE": "hardlink",
        "UV_NO_CONFIG": "1",
        "UV_PYTHON_DOWNLOADS": "never",
        "UV_NO_PROGRESS": "1",
        "NO_COLOR": "1",
        "UV_CONCURRENT_DOWNLOADS": "4",
        "UV_CONCURRENT_INSTALLS": "2",
        "UV_CONCURRENT_BUILDS": "1",
    }
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        if parent.get(name):
            env[name] = parent[name]
    if parent.get("WOCAI_UV_INDEX_URL"):
        env["UV_INDEX_URL"] = parent["WOCAI_UV_INDEX_URL"]
    if parent.get("WOCAI_UV_FIND_LINKS"):
        env["UV_FIND_LINKS"] = parent["WOCAI_UV_FIND_LINKS"]
    if parent.get("WOCAI_UV_OFFLINE") == "1":
        env["UV_OFFLINE"] = "1"
    return env


def _index_args() -> list[str]:
    """uv 0.12 has no environment variable for --no-index, so the flag is
    given on the command line. With local wheels, uv uses them only."""
    return ["--no-index"] if os.environ.get("WOCAI_UV_FIND_LINKS") else []


async def _uv(args: list[str], *, cwd: Path, out: list[str]) -> AsyncIterator[str]:
    """Run one uv command: yield its stderr lines as they come; collect its
    stdout into `out`. A cancel, or a consumer that closes this generator,
    kills the process group at once (8B's rule for /run). Raises
    RuntimeError on a non-zero exit."""
    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("uv is not installed in the worker image")
    proc = await asyncio.create_subprocess_exec(
        uv, *args, cwd=str(cwd), env=uv_env(), stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        start_new_session=True, limit=_LINE_LIMIT_BYTES,
    )
    assert proc.stdout is not None and proc.stderr is not None
    reader = asyncio.create_task(proc.stdout.read())
    try:
        async for raw in proc.stderr:
            yield raw.decode("utf-8", "replace").rstrip("\n")
        out.append((await reader).decode("utf-8", "replace"))
        if await proc.wait() != 0:
            raise RuntimeError(f"uv {' '.join(args[:2])} exited with {proc.returncode}")
    except BaseException:
        # A cancel (the client went away, the worker stops, the timeout), a
        # GeneratorExit (the consumer closed the stream), or a read error.
        if proc.returncode is None:
            _signal_group(proc, hard=True)
            await _settled(proc)
        reader.cancel()
        raise


async def sync(
    *, project: Path, key: str, envs_root: Path, python: Path, mode: SyncMode
) -> AsyncIterator[str | EnvSyncResult]:
    """Yield log lines, then one EnvSyncResult. Raises RequestRefused before
    the first yield for a request it will not start (the route answers 400/409).

    The first yield comes before any uv process and before the timeout
    starts. So the route can pull it in its own task and give the rest of
    the stream to another task. The lock is held from the first yield until
    the generator ends or is closed: the caller must close it."""
    lock = _locks.setdefault(key, asyncio.Lock())
    if lock.locked():
        raise RequestRefused("env_busy")
    folder = project / "environment"
    in_path, txt_path = folder / "requirements.in", folder / "requirements.txt"
    in_bytes = in_path.read_bytes() if in_path.is_file() else None
    txt_bytes = txt_path.read_bytes() if txt_path.is_file() else None
    in_sha = _sha(in_bytes) if in_bytes is not None else None
    current_pins = _current_pins(txt_bytes, in_sha)
    if mode == "install":
        if txt_bytes is None:
            raise RequestRefused("pins_missing")
        if current_pins is None:
            raise RequestRefused("pins_stale")
    elif in_bytes is None:
        raise RequestRefused("pins_missing")
    # No await between the check above and this acquire: the lock is free,
    # so the acquire does not suspend, and no other request can come in.
    async with lock:
        venv = venv_dir(envs_root, key)
        pins = current_pins if mode != "update" else None
        yield "Compiling requirements.in" if pins is None else "Installing requirements.txt"
        try:
            async with asyncio.timeout(SYNC_TIMEOUT_S):
                if pins is None:
                    out: list[str] = []
                    args = ["pip", "compile", "requirements.in", "--python", str(python), "--no-header", *_index_args()]
                    if mode == "update":
                        args.append("--upgrade")
                    # cwd is environment/, so a relative `-r other.txt` in
                    # requirements.in works (R10).
                    async with aclosing(_uv(args, cwd=folder, out=out)) as lines:
                        async for line in lines:
                            yield line
                    pins = f"{PINS_HEADER}{in_sha}\n" + out[0]
                txt_sha = _sha(pins.encode("utf-8"))
                # The marker goes before the install and comes back after
                # it: an install that stops half-way reads "not built".
                (venv / MARKER).unlink(missing_ok=True)
                if not (venv / "bin" / "python").exists():
                    shutil.rmtree(venv, ignore_errors=True)
                    async with aclosing(_uv(["venv", str(venv), "--python", str(python)], cwd=folder, out=[])) as lines:
                        async for line in lines:
                            yield line
                pending = venv / ".pending-requirements.txt"
                pending.write_text(pins, encoding="utf-8")
                install = ["pip", "sync", str(pending), "--python", str(venv / "bin" / "python"), *_index_args()]
                async with aclosing(_uv(install, cwd=folder, out=[])) as lines:
                    async for line in lines:
                        yield line
                pending.unlink(missing_ok=True)
                marker = EnvSynced(requirements_sha256=txt_sha, python=PYTHON_VERSION)
                (venv / MARKER).write_text(marker.model_dump_json(), encoding="utf-8")
        except (RuntimeError, OSError, TimeoutError) as exc:
            message = f"sync did not finish in {SYNC_TIMEOUT_S:.0f} s" if isinstance(exc, TimeoutError) else str(exc)
            yield message
            yield EnvSyncResult(status="failed", pins=None, in_sha256=in_sha, txt_sha256=None, error=message)
            return
        yield EnvSyncResult(status="ok", pins=pins, in_sha256=in_sha, txt_sha256=txt_sha, error=None)


def _current_pins(txt_bytes: bytes | None, in_sha: str | None) -> str | None:
    """The text of requirements.txt when its header names this
    requirements.in, else None. Pins that are not UTF-8 are not current."""
    if txt_bytes is None or in_sha is None:
        return None
    try:
        text = txt_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text if text.startswith(f"{PINS_HEADER}{in_sha}\n") else None
