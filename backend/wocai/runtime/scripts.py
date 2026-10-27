"""Run one Python script as a local subprocess (copilot-local design §8.2
"Script runs", SPEC §11's script rails on Windows).

The script runs with the Python of the repo's one venv, in the cwd the
caller gives (a run folder or a workspace), under a time limit and an
output cap. Windows has no `setrlimit`, so there is no memory cap. It is not
a sandbox: the script runs as the user who started Wocai.

This module is the script executor's sanctioned disk use
(.claude/rules/rules.md): it starts a child whose cwd is a folder the store
made, and every byte that lands there is written by the script itself.
`kill_tree` is also the stop of the Copilot runner (Task 3): on Windows a
child is not killed with its parent, so the whole tree is ended.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from pathlib import Path

from pydantic import BaseModel

_CHUNK_BYTES = 8192
_STOP_GRACE_S = 10.0
"""How long the kill of the tree and the close of the pipes can take."""

TRUNCATION_NOTE_START = "\n[wocai: output truncated — "
"""How the note starts that the executor adds at the end of a stream that
the output cap cut. The app splits the note off before it redacts the
stream: a key that the cap cut is at the end of the stream's own text."""
ORPHAN_NOTE = "\n[wocai: a process that the script started still held its output after the script ended]\n"
"""The note the executor adds to stderr when a process that the script
started kept the output open: after the script itself ended, or out of the
reach of the tree kill."""


class ScriptLimits(BaseModel):
    """SPEC §11's script rails, read at each stage's start (BUG-006)."""

    timeout_s: float
    output_cap_bytes: int
    """The most bytes of each stream that come back, the note included."""


class ScriptResult(BaseModel):
    """What happened. Every field is an observation, never a setting."""

    exit_code: int | None
    """None when Wocai killed the script: there was no exit of its own."""
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool
    killed: bool
    """Wocai cut the script short: it killed the process tree at the time
    limit, or it stopped reading output that a left-over process held."""
    stdout_truncated: bool
    stderr_truncated: bool


class ScriptStartError(Exception):
    """The venv's Python did not start. Infrastructure breakage, not the
    script's mistake: the run ends with `ended = "infrastructure"`."""


async def kill_tree(proc: asyncio.subprocess.Process) -> None:
    """End `proc` and every process below it (`taskkill /T /F`), then wait
    for it. A process that has already ended is not an error."""
    killer = await asyncio.create_subprocess_exec(
        "taskkill", "/PID", str(proc.pid), "/T", "/F",
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await killer.wait()
    await proc.wait()


class _Capture:
    """Keep at most `cap` bytes of one stream while it is read to its end.

    The pump always reads, so a script that writes much never fills its
    pipe and stops; what is kept stops at the cap. The bytes live here, not
    in the pump, so the output that a script wrote before it was killed
    stays.
    """

    def __init__(self, cap: int) -> None:
        self.cap = cap
        self.seen = 0
        self._kept = bytearray()

    def feed(self, chunk: bytes) -> None:
        self.seen += len(chunk)
        room = self.cap - len(self._kept)
        if room > 0:
            self._kept += chunk[:room]

    @property
    def truncated(self) -> bool:
        return self.seen > self.cap

    def text(self) -> str:
        """The stream as text. A cut stream ends with the note, and the note
        is part of the cap. errors="replace": a script that prints bytes
        that are not UTF-8 gets a result, not an error in the runtime."""
        if not self.truncated:
            return self._kept.decode("utf-8", errors="replace")
        note = f"{TRUNCATION_NOTE_START}{self.seen} bytes produced, the cap is {self.cap} bytes]\n"
        room = max(0, self.cap - len(note.encode("utf-8")))
        return self._kept[:room].decode("utf-8", errors="replace") + note


async def _pump(stream: asyncio.StreamReader, capture: _Capture) -> None:
    while chunk := await stream.read(_CHUNK_BYTES):
        capture.feed(chunk)


def _child_env(venv_scripts: Path) -> dict[str, str]:
    """The environment of the app, with the venv's Scripts folder first on
    PATH, so `python` and `pip` in a script are the venv's. SYSTEMROOT and
    the other Windows variables stay: Python cannot start without them."""
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(venv_scripts), env.get("PATH", "")])
    env["VIRTUAL_ENV"] = str(venv_scripts.parent)
    # Unbuffered, so a script that dies part way shows what it printed.
    env["PYTHONUNBUFFERED"] = "1"
    # UTF-8 on the pipes, so a non-ASCII name prints on a Windows code page.
    env["PYTHONUTF8"] = "1"
    # No .pyc files in the workspace or the run folder: they are a trail.
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


class LocalScriptExecutor:
    """Runs scripts with `<venv_scripts>/python.exe`."""

    def __init__(self, *, venv_scripts: Path) -> None:
        self.venv_scripts = venv_scripts

    @property
    def python(self) -> Path:
        return self.venv_scripts / "python.exe"

    async def run(
        self, *, project_root: Path, script: Path, cwd: Path, args: list[str], limits: ScriptLimits
    ) -> ScriptResult:
        """Run `script` with `args` in `cwd` and report what happened.

        `project_root` is the project of the script. The caller resolved
        `script` and `cwd` inside it, through the store's confinement, so
        the executor does not check them again. Never raises for what the
        script did: a crash, an exit code, a missing script file and the
        time limit are each a `ScriptResult`. It raises `ScriptStartError`
        when the venv's Python does not start. A cancel kills the tree
        first, then goes on.

        `limits` is required and never defaulted (BUG-006)."""
        started = time.monotonic()
        try:
            proc = await asyncio.create_subprocess_exec(
                str(self.python),
                str(script),
                *args,
                cwd=str(cwd),
                env=_child_env(self.venv_scripts),
                # No stdin: a script that waits for input would wait until the
                # time limit for a person who is not there.
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        except OSError as exc:
            raise ScriptStartError(f"{self.python} did not start: {exc}") from exc
        assert proc.stdout is not None and proc.stderr is not None  # PIPE was requested

        out = _Capture(limits.output_cap_bytes)
        err = _Capture(limits.output_cap_bytes)
        pumps = asyncio.gather(_pump(proc.stdout, out), _pump(proc.stderr, err), return_exceptions=True)

        timed_out = killed = orphan = False
        try:
            try:
                await asyncio.wait_for(_ended(proc, pumps), limits.timeout_s)
            except TimeoutError:
                killed = True
                # `proc.wait()` ends only when the process has ended AND both
                # pipes are closed. A return code here means the script ended
                # and a process that it started holds its output.
                orphan = proc.returncode is not None
                timed_out = not orphan
                try:
                    await asyncio.wait_for(_stop(proc, pumps, kill=timed_out), _STOP_GRACE_S)
                except TimeoutError:
                    # A process outside the tree holds the pipes: a child of
                    # a child that ended. taskkill cannot find it. Stop reading.
                    orphan = True
                    pumps.cancel()
        except asyncio.CancelledError:
            # A run cancel, or the app that stops. Kill first, then go on
            # with the cancel; a second cancel does not stop the kill.
            if proc.returncode is None:
                stop = asyncio.ensure_future(asyncio.wait_for(kill_tree(proc), _STOP_GRACE_S))
                stop.add_done_callback(_ignore_result)
                try:
                    await asyncio.shield(stop)
                except (asyncio.CancelledError, TimeoutError):
                    pass
            pumps.cancel()
            raise

        stderr = err.text()
        if orphan:
            stderr += ORPHAN_NOTE
        return ScriptResult(
            # A killed script has the exit code that taskkill gave it, which
            # reads like the script's own and is not. When only a left-over
            # process held the output, the script ended by itself, and its
            # own code is the true record.
            exit_code=None if timed_out else proc.returncode,
            stdout=out.text(),
            stderr=stderr,
            duration_s=round(time.monotonic() - started, 3),
            timed_out=timed_out,
            killed=killed,
            stdout_truncated=out.truncated,
            stderr_truncated=err.truncated,
        )


async def _ended(proc: asyncio.subprocess.Process, pumps: asyncio.Future) -> None:
    """The script ended and both streams were read to their end."""
    await proc.wait()
    await asyncio.shield(pumps)


async def _stop(proc: asyncio.subprocess.Process, pumps: asyncio.Future, *, kill: bool) -> None:
    """Kill the tree (when `kill`), then read the streams to their end."""
    if kill:
        await kill_tree(proc)
    await asyncio.shield(pumps)


def _ignore_result(task: asyncio.Future) -> None:
    """A kill that did not end in time is reported by the caller's result,
    not by a warning about an exception that nobody read."""
    if not task.cancelled():
        task.exception()
