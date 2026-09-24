"""Run one Python script for the agent's `run_script` tool.

The rails are SPEC §11's: cwd locked to the run folder, per-script timeout,
memory cap, output-size cap, scrubbed environment. What they are not is a
sandbox. Scripts run inside this container as the same non-root `wocai` user as
the app, with the same filesystem view — including `/data/config`, where the
model API keys live. A script the agent writes can therefore read any key on
this machine. SPEC §11 accepts that for v1 ("scripts are not further isolated
from the container ... Wocai v1 trusts its single user") and §16 defers real
isolation. It is stated here rather than left implicit, because a rail
advertised as confinement that is not one is worse than no rail at all.

This module is the one sanctioned exception to "only the project store touches
disk" (.claude/rules/rules.md), and the exception is narrow: it opens no file,
creates no directory and renames nothing. It spawns a child whose cwd is a run
folder the store already created, and every byte that lands there is written by
the user's own script.
"""

from __future__ import annotations

import asyncio
import os
import signal
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import BaseModel

from wocai.store.runstate import ScriptLimits

if os.name == "posix":
    # Windows has no `resource` module. Imported conditionally rather than
    # guarded at the call site so the absence is visible at the top of the file.
    import resource

_CHUNK_BYTES = 8192
# How long a signalled process gets before the next, harder signal.
_KILL_GRACE_S = 2.0
# How long the pipes get to reach EOF after the process is gone. A grandchild
# that inherited them can hold them open forever, so this wait is bounded and
# ends in a group kill rather than in hope.
_DRAIN_GRACE_S = 5.0
_ORPHAN_NOTE = "\n[wocai: a process this script started was still running and was killed]\n"


class ScriptResult(BaseModel):
    """What the loop is told. Every field is an observation, never a setting."""

    exit_code: int | None
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool
    killed: bool
    stdout_truncated: bool
    stderr_truncated: bool
    memory_capped: bool


class _Capture:
    """Accumulate up to `cap` bytes while still draining the pipe.

    Two requirements pull in opposite directions. A chatty script must not be
    able to fill a 64 KiB pipe buffer and deadlock against a reader that
    stopped reading, so the pump always reads. And the loop must not be fed a
    megabyte of output, so the accumulator stops growing. Reading and keeping
    are therefore separate decisions.

    The bytes live here rather than in the pump coroutine's locals so that
    partial output survives: on timeout or cancellation the pump task is
    cancelled, and whatever the script managed to say before it died is the
    most useful thing the agent can be told.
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
        # errors="replace": a script printing raw bytes is an ordinary accident
        # for an agent to have, and it must produce a tool result rather than a
        # UnicodeDecodeError inside the runtime.
        out = self._kept.decode("utf-8", errors="replace")
        if self.truncated:
            out += (
                f"\n[wocai: output truncated — {self.seen} bytes produced, "
                f"first {self.cap} kept]\n"
            )
        return out


async def _pump(stream: asyncio.StreamReader, capture: _Capture) -> None:
    while True:
        chunk = await stream.read(_CHUNK_BYTES)
        if not chunk:
            return
        capture.feed(chunk)


def _memory_cap_hook(memory_cap_mb: int) -> Callable[[], None] | None:
    """Apply RLIMIT_AS in the child, between fork and exec.

    RLIMIT_AS caps virtual address space, which is the only cap `setrlimit` can
    actually enforce here: Linux has ignored RLIMIT_RSS since 2.4.30, and a
    real resident-set limit needs a cgroup this container's non-root user
    cannot write. Address space over-counts — every arena a library reserves
    and never touches is charged in full — which is why `_child_env` pins the
    thread-pool variables and why the default cap is generous.

    `preexec_fn` forces a fork instead of posix_spawn and is documented as
    unsafe in a threaded process. The work it does is one `setrlimit`, which is
    async-signal-safe, and there is no other hook that runs after fork and
    before exec.
    """
    if memory_cap_mb <= 0:
        return None
    limit = memory_cap_mb * 1024 * 1024

    def apply() -> None:
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))

    return apply


class ScriptExecutor:
    """Spawn a script under the SPEC §11 rails and report what happened.

    `run` never raises for anything the script did — a crash, a non-zero exit,
    a missing file, an exhausted memory cap and a timeout all come back as a
    `ScriptResult`. It raises only for infrastructure breakage: a `cwd` that
    does not exist or an interpreter that cannot be started are the caller's
    bugs, not the agent's, and hiding them in a tool result would send the
    agent off debugging its own script for someone else's mistake.
    """

    def __init__(self, *, python: str = sys.executable) -> None:
        self.python = python

    async def run(
        self, *, script: Path, cwd: Path, args: Sequence[str] = (), limits: ScriptLimits
    ) -> ScriptResult:
        """`limits` is required and never defaulted: a default here would
        re-create BUG-006 (limits fixed at construction) silently. Callers
        resolve them fresh at every stage's start (`RunManager._drive`).
        """
        started = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            self.python,
            str(script),
            *args,
            cwd=str(cwd),
            env=self._child_env(),
            # No stdin: a script that blocks on input would otherwise burn the
            # whole timeout waiting for a human who is not there.
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **self._spawn_options(limits.memory_cap_mb),
        )
        assert proc.stdout is not None and proc.stderr is not None  # PIPE was requested

        out = _Capture(limits.output_cap_bytes)
        err = _Capture(limits.output_cap_bytes)
        # return_exceptions: a pipe broken by a group kill is an expected end,
        # not something to surface over the script's own output.
        pumps = asyncio.gather(
            _pump(proc.stdout, out), _pump(proc.stderr, err), return_exceptions=True
        )

        timed_out = False
        killed = False
        orphan = False
        try:
            try:
                await asyncio.wait_for(proc.wait(), limits.timeout_s)
            except TimeoutError:
                killed = True
                # `proc.wait()` resolves only when the process has exited AND
                # every pipe has hit EOF. A returncode already set here means
                # the script itself ended long ago and a process it started
                # holds its output — not a slow script (security I-2).
                orphan = proc.returncode is not None
                timed_out = not orphan
                await self._kill_group(proc)
            try:
                # wait_for cancels the pumps on expiry; the captures keep what
                # they already hold, which is why the bytes live there.
                await asyncio.wait_for(pumps, _DRAIN_GRACE_S)
            except TimeoutError:
                # The process is gone but something still holds its pipes — an
                # orphaned grandchild. Kill the group to close them.
                killed = True
                orphan = True
                await self._kill_group(proc)
        except asyncio.CancelledError:
            # Cancellation is the run-cancel API's honesty guarantee: when the
            # caller is told a run stopped, no script of that run may still be
            # writing files. Kill first, propagate second.
            killed = True
            await self._kill_group(proc)
            pumps.cancel()
            raise

        stderr = err.text()
        if orphan:
            stderr += _ORPHAN_NOTE
        return ScriptResult(
            # A killed process reports -SIGKILL as its return code, which reads
            # like a script's own exit status and is not one. None says "there
            # was no exit" instead of inviting the loop to interpret it. The
            # orphan case is the exception: the script did exit, and its own
            # code is the honest report.
            exit_code=proc.returncode if orphan or not killed else None,
            stdout=out.text(),
            stderr=stderr,
            duration_s=round(time.monotonic() - started, 3),
            timed_out=timed_out,
            killed=killed,
            stdout_truncated=out.truncated,
            stderr_truncated=err.truncated,
            memory_capped=os.name == "posix" and limits.memory_cap_mb > 0,
        )

    def _spawn_options(self, memory_cap_mb: int) -> dict[str, object]:
        """Posix-only spawn options, passed conditionally because neither is
        portable and neither has an honest Windows equivalent.

        `start_new_session` makes the child a session leader, so its pid is also
        its process-group id and one `killpg` reaches everything it spawned. On
        Windows there is no group kill and no RLIMIT; the container is Linux and
        is the sanctioned runtime, and `memory_capped` reports the difference
        rather than papering over it.
        """
        if os.name != "posix":
            return {}
        return {
            "start_new_session": True,
            "preexec_fn": _memory_cap_hook(memory_cap_mb),
        }

    def _child_env(self) -> dict[str, str]:
        """An allowlist, not a filter.

        The backend's environment carries the WOCAI_* roots and, on a machine
        behind a proxy, HTTP_PROXY and its relatives. None of it is a script's
        business, and a deny-list would need extending every time a new variable
        appears. Building the child's environment from nothing means anything
        not named here is gone by construction.

        The thread variables are not tuning. OpenBLAS reserves a large virtual
        arena per worker thread at import time and glibc reserves 64 MB per
        malloc arena, while RLIMIT_AS charges reserved address space whether or
        not it is touched; left at a big host's core count, `import pandas`
        alone can pass a 1 GB cap. Pinning them is what lets the cap stay both
        switched on and generous.
        """
        parent = os.environ
        env = {
            "PATH": parent.get("PATH", "/usr/local/bin:/usr/local/sbin:/usr/bin:/bin"),
            "HOME": parent.get("HOME", "/tmp"),
            "LANG": parent.get("LANG", "C.UTF-8"),
            # Unbuffered, so a script that dies mid-way still shows what it had
            # printed — the agent debugs from that output.
            "PYTHONUNBUFFERED": "1",
            # No .pyc litter in the workspace or the run folder; those folders
            # are a human-readable trail, not a build directory.
            "PYTHONDONTWRITEBYTECODE": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MALLOC_ARENA_MAX": "2",
        }
        if os.name == "nt":
            # CPython will not start on Windows without SystemRoot. Host runs of
            # this suite are a convenience, but they must not fail here.
            for name in ("SYSTEMROOT", "TEMP"):
                value = parent.get(name)
                if value:
                    env[name] = value
        return env

    async def _kill_group(self, proc: asyncio.subprocess.Process) -> None:
        """SIGTERM the group, wait a moment, then SIGKILL what is left.

        The group, not the process: a script that spawned children — a second
        interpreter, a shell pipeline — must leave no survivor writing into the
        run folder after this call returns.

        Signalled without a returncode check: a process group outlives its
        reaped leader (the kernel keeps the pgid while any member lives), so
        the orphan of a script that already exited is reached only by
        signalling anyway. `_signal_group` swallows the "nobody there" case.
        Only the waits are skipped once the leader is known to be gone.
        """
        self._signal_group(proc, hard=False)
        if proc.returncode is None and await self._settled(proc):
            return
        self._signal_group(proc, hard=True)
        if proc.returncode is None:
            await self._settled(proc)

    def _signal_group(self, proc: asyncio.subprocess.Process, *, hard: bool) -> None:
        try:
            if os.name == "posix":
                # start_new_session made the child a group leader, so its pid is
                # the group id. Signalling proc.pid directly avoids a getpgid
                # round-trip that can race the process's own exit.
                os.killpg(proc.pid, signal.SIGKILL if hard else signal.SIGTERM)
            else:
                proc.kill()
        except (ProcessLookupError, PermissionError, OSError):
            # It finished between the check and the signal. Nothing to kill.
            pass

    @staticmethod
    async def _settled(proc: asyncio.subprocess.Process) -> bool:
        """Wait out the grace period and report whether the process is gone.

        Shielded because this also runs on the cancellation path, where an
        unshielded await is cancelled at once and would leave the process alive
        — the exact outcome the kill exists to prevent. The shielded waiter
        outlives a second cancellation and still reaps the child.
        """
        waiter = asyncio.ensure_future(proc.wait())
        try:
            await asyncio.wait_for(asyncio.shield(waiter), _KILL_GRACE_S)
        except (TimeoutError, asyncio.CancelledError):
            pass
        return proc.returncode is not None
