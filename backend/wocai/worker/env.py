"""Project environments (Phase 8C): uv compiles requirements.in into pins,
builds one venv per project under the envs root, and installs the pins.
The worker never writes into a project: the app writes requirements.txt
and the log from what this module returns."""

from __future__ import annotations

import asyncio
import errno
import hashlib
import os
import shutil
import stat
from collections.abc import AsyncIterator, Iterator
from contextlib import aclosing, contextmanager
from pathlib import Path

from wocai.worker.runner import RequestRefused, _settled, _signal_group, venv_dir
from wocai.worker.schema import (
    PINS_HEADER,
    REQUIREMENTS_CAP_BYTES,
    SYNC_TIMEOUT_S,
    EnvSynced,
    EnvSyncResult,
    SyncMode,
)

MARKER = ".wocai-synced"
PYTHON_VERSION = "3.12"
# The venv keys with a sync or a delete that runs now (see `claim`).
_busy: set[str] = set()
# The longest uv log line the worker reads. The default of asyncio (64 KiB)
# is enough for uv; the margin keeps a long resolver message from failing.
# What the worker sends of a line is cut to SYNC_LINE_FRAME_CAP (app.line_frame).
_LINE_LIMIT_BYTES = 1 << 20
# The most output of one uv command the worker keeps (the compiled pins).
UV_OUTPUT_CAP_BYTES = 4 * 1024 * 1024


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@contextmanager
def claim(key: str) -> Iterator[None]:
    """Hold a venv key for one sync or one delete. A second sync or delete
    of the same key while one runs is refused (env_busy), not queued: a
    delete under a running `uv pip sync` leaves a half venv, and a sync
    during a delete can install into a half-removed venv and mark it built.
    The check and the add have no await between them, so no other request
    can come in between. A set, not a lock: nothing waits."""
    if key in _busy:
        raise RequestRefused("env_busy")
    _busy.add(key)
    try:
        yield
    finally:
        _busy.discard(key)


def read_marker(envs_root: Path, key: str) -> EnvSynced | None:
    """The synced state of a venv, or None when it is not built."""
    marker = venv_dir(envs_root, key) / MARKER
    try:
        synced = EnvSynced.model_validate_json(marker.read_bytes())
    except (OSError, ValueError):
        return None
    # A new base interpreter makes every venv stale (G18).
    return synced if synced.python == PYTHON_VERSION else None


async def forget(envs_root: Path, key: str) -> None:
    """Remove the venv of a project. A venv that is not there is not an error.
    The removal runs in a thread: a large venv must not stop the event loop,
    which also watches every script's timeout."""
    await asyncio.to_thread(shutil.rmtree, venv_dir(envs_root, key), ignore_errors=True)


def read_requirements(path: Path) -> bytes | None:
    """The bytes of requirements.in or requirements.txt, or None when the
    file is not there. Refuses a file that is not a regular file (a link, a
    FIFO, a folder, a device: requirements_not_a_file), a file larger than
    the cap (requirements_too_large), and a file the worker cannot open
    (requirements_unreadable). The read is bounded: a file that grows after
    the check is refused too."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        # ENOTDIR: environment/ is a file, so there is no requirements file.
        if exc.errno in (errno.ENOENT, errno.ENOTDIR):
            return None
        if exc.errno == errno.ELOOP:
            raise RequestRefused("requirements_not_a_file") from None
        raise RequestRefused("requirements_unreadable") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise RequestRefused("requirements_not_a_file")
        if info.st_size > REQUIREMENTS_CAP_BYTES:
            raise RequestRefused("requirements_too_large")
        data = b""
        while len(data) <= REQUIREMENTS_CAP_BYTES:
            try:
                chunk = os.read(fd, REQUIREMENTS_CAP_BYTES + 1 - len(data))
            except OSError:
                raise RequestRefused("requirements_unreadable") from None
            if not chunk:
                break
            data += chunk
    finally:
        os.close(fd)
    if len(data) > REQUIREMENTS_CAP_BYTES:
        raise RequestRefused("requirements_too_large")
    return data


def uv_env() -> dict[str, str]:
    """An allowlist, like the script's (runner._child_env). UV_NO_CONFIG:
    a script can write ~/.config/uv/uv.toml in wocai-home. The concurrency
    caps keep uv's threads well under the worker's pids_limit (G27).

    UV_LINK_MODE=copy: each venv gets its own copy of every file. With
    hardlinks, a venv and the cache share one inode, so a script that edits
    an installed file in place changes the cache and every other project,
    and the change stays after a rebuild."""
    parent = os.environ
    envs_root = Path(parent.get("WOCAI_ENVS_ROOT", "/data/envs"))
    env = {
        "PATH": parent.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": parent.get("HOME", "/tmp"),
        "LANG": parent.get("LANG", "C.UTF-8"),
        "UV_CACHE_DIR": str(envs_root / "cache"),
        "UV_LINK_MODE": "copy",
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


async def _read_capped(stream: asyncio.StreamReader, cap: int) -> bytes | None:
    """Read a stream to its end. None when it held more than `cap` bytes.
    It reads on after the cap, so uv never blocks on a full pipe."""
    kept = bytearray()
    over = False
    while chunk := await stream.read(65536):
        if len(kept) + len(chunk) > cap:
            over = True
        if not over:
            kept += chunk
    return None if over else bytes(kept)


async def _uv(args: list[str], *, cwd: Path, out: list[str], deadline: float) -> AsyncIterator[str]:
    """Run one uv command: yield its stderr lines as they come; collect its
    stdout into `out`. A cancel, or a consumer that closes this generator,
    kills the process group at once (8B's rule for /run).

    The deadline (loop time) applies only while this generator waits for
    uv, never across a yield. So the timeout never cancels the consumer
    while it sends a line to the client.

    Raises RuntimeError on a non-zero exit or too much output, TimeoutError
    at the deadline, and ValueError for a log line over the line limit."""
    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("uv is not installed in the worker image")
    proc = await asyncio.create_subprocess_exec(
        uv, *args, cwd=str(cwd), env=uv_env(), stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        start_new_session=True, limit=_LINE_LIMIT_BYTES,
    )
    assert proc.stdout is not None and proc.stderr is not None
    reader = asyncio.create_task(_read_capped(proc.stdout, UV_OUTPUT_CAP_BYTES))
    try:
        while True:
            async with asyncio.timeout_at(deadline):
                raw = await proc.stderr.readline()
            if not raw:
                break
            yield raw.decode("utf-8", "replace").rstrip("\n")
        async with asyncio.timeout_at(deadline):
            data = await reader
            code = await proc.wait()
        if data is None:
            raise RuntimeError("uv output too large")
        if code != 0:
            raise RuntimeError(f"uv {' '.join(args[:2])} exited with {code}")
        out.append(data.decode("utf-8", "replace"))
    except BaseException:
        # A cancel (the client went away, the worker stops), a GeneratorExit
        # (the consumer closed the stream), the deadline, or a read error.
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

    The first yield comes before any uv process and before the deadline
    starts. So the route can pull it in its own task and give the rest of
    the stream to another task. The key is claimed from the start until
    the generator ends or is closed: the caller must close it.

    `sync` compiles only when the pins are not current, and gives uv the
    pins on disk as preferences: a pin moves only when the new
    requirements.in needs it. `update` compiles with --upgrade, so every
    pin moves to the newest allowed version, and it builds a new venv, so
    no file planted in the old one stays."""
    with claim(key):
        folder = project / "environment"
        in_bytes = read_requirements(folder / "requirements.in")
        txt_bytes = read_requirements(folder / "requirements.txt")
        in_sha = _sha(in_bytes) if in_bytes is not None else None
        current_pins = _current_pins(txt_bytes, in_sha)
        if mode == "install":
            if txt_bytes is None:
                raise RequestRefused("pins_missing")
            if current_pins is None:
                raise RequestRefused("pins_stale")
        elif in_bytes is None:
            raise RequestRefused("pins_missing")
        venv = venv_dir(envs_root, key)
        pins = current_pins if mode != "update" else None
        yield "Compiling requirements.in" if pins is None else "Installing requirements.txt"
        deadline = asyncio.get_running_loop().time() + SYNC_TIMEOUT_S
        try:
            if pins is None:
                out: list[str] = []
                compiling = _compile(folder, venv, txt_bytes, mode, python, out, deadline)
                async with aclosing(compiling) as lines:
                    async for line in lines:
                        yield line
                pins = f"{PINS_HEADER}{in_sha}\n" + out[0]
            txt_sha = _sha(pins.encode("utf-8"))
            # The marker goes before the install and comes back after it:
            # an install that stops half-way reads "not built".
            (venv / MARKER).unlink(missing_ok=True)
            if mode == "update" or not (venv / "bin" / "python").exists():
                await forget(envs_root, key)
                args = ["venv", str(venv), "--python", str(python)]
                async with aclosing(_uv(args, cwd=folder, out=[], deadline=deadline)) as lines:
                    async for line in lines:
                        yield line
            pending = venv / ".pending-requirements.txt"
            pending.write_text(pins, encoding="utf-8")
            install = ["pip", "sync", str(pending), "--python", str(venv / "bin" / "python"), *_index_args()]
            async with aclosing(_uv(install, cwd=folder, out=[], deadline=deadline)) as lines:
                async for line in lines:
                    yield line
            pending.unlink(missing_ok=True)
            marker = EnvSynced(requirements_sha256=txt_sha, python=PYTHON_VERSION)
            (venv / MARKER).write_text(marker.model_dump_json(), encoding="utf-8")
        except (RuntimeError, OSError, ValueError) as exc:
            # OSError includes TimeoutError. ValueError is a uv log line over
            # the line limit.
            message = _failure(exc)
            yield message
            yield EnvSyncResult(status="failed", pins=None, in_sha256=in_sha, txt_sha256=None, error=message)
            return
        yield EnvSyncResult(status="ok", pins=pins, in_sha256=in_sha, txt_sha256=txt_sha, error=None)


async def _compile(
    folder: Path, venv: Path, txt_bytes: bytes | None, mode: SyncMode, python: Path, out: list[str], deadline: float
) -> AsyncIterator[str]:
    """Run `uv pip compile` and put the pins (with no header) in `out`.

    uv reads the pins of its output file (-o) as preferences. That file is
    the worker's own copy under the envs root, never the project's
    requirements.txt: the worker does not write into a project. For `sync`
    it holds the pins on disk; for `update` it is empty, and --upgrade
    ignores preferences anyway. cwd is environment/, so a relative
    `-r other.txt` in requirements.in works (R10)."""
    venv.mkdir(parents=True, exist_ok=True)
    preferences = venv / ".pins-in.txt"
    if mode == "sync" and txt_bytes is not None:
        preferences.write_bytes(txt_bytes)
    else:
        preferences.unlink(missing_ok=True)
    args = [
        "pip", "compile", "requirements.in", "--python", str(python), "--no-header",
        "-o", str(preferences), *_index_args(),
    ]
    if mode == "update":
        args.append("--upgrade")
    try:
        async with aclosing(_uv(args, cwd=folder, out=out, deadline=deadline)) as lines:
            async for line in lines:
                yield line
    finally:
        preferences.unlink(missing_ok=True)


def _failure(exc: Exception) -> str:
    if isinstance(exc, TimeoutError):
        return f"sync did not finish in {SYNC_TIMEOUT_S:.0f} s"
    if isinstance(exc, ValueError):
        return f"a uv log line was too long: {exc}"
    return str(exc)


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
