"""Run one Python script in the worker container (Phase 8B, SPEC §11).

The rails: cwd locked to the run folder, per-script timeout, memory cap,
output-size cap, an allowlisted environment. It is not a sandbox: a script
runs as the worker's non-root user with the worker's filesystem view. That
view has no /data/config — the API keys are in the app container only — and
the worker's network has one exit, the egress proxy.

This module and the socket setup in `__main__` are the script executor's
sanctioned disk use (.claude/rules/rules.md): it spawns a child whose cwd is
a run folder the store created, and every byte that lands there is written
by the user's own script.
"""

from __future__ import annotations

import asyncio
import os
import resource
import signal
import stat
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from wocai.worker.schema import ORPHAN_NOTE, TRUNCATION_NOTE_START, ScriptLimits, ScriptResult

_CHUNK_BYTES = 8192
# How long a signalled process gets before the next, harder signal.
_KILL_GRACE_S = 2.0
# How long the pipes get to reach EOF after the process is gone. A grandchild
# that inherited them can hold them open forever, so this wait is bounded and
# ends in a group kill rather than in hope.
_DRAIN_GRACE_S = 5.0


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
                f"{TRUNCATION_NOTE_START}{self.seen} bytes produced, "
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


class RequestRefused(Exception):
    """A request the worker will not run. The app's own confinement should
    have refused it first, so this means a defect there (Phase 8B)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def check_project(
    project_root: str, *, projects_root: Path, envs_root: Path, must_exist: bool = True
) -> tuple[Path, str]:
    """The project folder and its venv key (the path relative to the
    projects root, R3). Absolute; under the projects root, not equal to
    it; not under the envs root.

    `must_exist=False` is for /env/delete: a project that was deleted or
    renamed still has a venv to remove, so the path is normalized without
    resolving it, and it is compared with the normalized (not resolved)
    roots. Leading slashes collapse to one: POSIX keeps "//" at the start
    of a normalized path."""
    if not Path(project_root).is_absolute():
        raise RequestRefused("path_not_absolute")
    if must_exist:
        root = projects_root.resolve(strict=True)
        envs = envs_root.resolve()
        path = Path(project_root).resolve()
    else:
        root = Path(os.path.normpath(projects_root.absolute()))
        envs = Path(os.path.normpath(envs_root.absolute()))
        path = Path(os.path.normpath("/" + project_root.lstrip("/")))
    if path == root or not path.is_relative_to(root) or path.is_relative_to(envs):
        raise RequestRefused("project_outside_projects")
    if must_exist and not path.is_dir():
        raise RequestRefused("project_not_a_folder")
    return path, path.relative_to(root).as_posix()


def venv_dir(envs_root: Path, key: str) -> Path:
    """The venv of the project with this key (Phase 8C). The folder name is
    flat: "%" and "/" in the key are escaped, so the venv of "demo/lib" is
    never inside the venv of "demo". A key with neither keeps its name, so
    in production the folder has the project's name."""
    return envs_root / "venvs" / key.replace("%", "%25").replace("/", "%2F")


def check_paths(*, script: str, cwd: str, projects_root: Path, project: Path) -> tuple[Path, Path]:
    """The worker's second line of path confinement (the app's scope gate is
    the first). Both paths must be absolute and resolve under the projects
    root, and inside `project` (a resolved folder from `check_project`). The
    run folder must exist. A script that does not exist is let through, so
    Python reports it to the agent as a tool result; one that exists must be
    a regular file (not a FIFO, not a link to /proc)."""
    root = projects_root.resolve(strict=True)
    if not Path(script).is_absolute() or not Path(cwd).is_absolute():
        raise RequestRefused("path_not_absolute")
    resolved_script = Path(script).resolve()
    resolved_cwd = Path(cwd).resolve()
    for path in (resolved_script, resolved_cwd):
        if os.path.commonpath([root, path]) != str(root):
            raise RequestRefused("path_outside_projects")
    if not resolved_cwd.is_dir():
        raise RequestRefused("cwd_not_a_folder")
    if resolved_script.exists() and not stat.S_ISREG(resolved_script.stat().st_mode):
        raise RequestRefused("script_not_a_file")
    for path in (resolved_script, resolved_cwd):
        if os.path.commonpath([project, path]) != str(project):
            raise RequestRefused("script_outside_project")
    return resolved_script, resolved_cwd


async def run_script(
    *, python: Path, script: Path, cwd: Path, args: Sequence[str], limits: ScriptLimits
) -> ScriptResult:
    """Spawn a script under the SPEC §11 rails and report what happened.

    `python` is the interpreter of the project's venv (Phase 8C). It is not
    resolved: a uv venv's bin/python is a symlink to the base interpreter,
    and a resolved path would run the script outside the venv.

    Never raises for anything the script did — a crash, a non-zero exit, a
    missing file, an exhausted memory cap and a timeout all come back as a
    `ScriptResult`. It raises only for infrastructure breakage: a `cwd` that
    does not exist or an interpreter that cannot be started are the caller's
    bugs, not the agent's, and hiding them in a tool result would send the
    agent off debugging its own script for someone else's mistake.

    `limits` is required and never defaulted: a default here would re-create
    BUG-006 (limits fixed once and reused) silently. Callers resolve them
    fresh at every stage's start (`RunManager._drive`).
    """
    started = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        str(python),
        str(script),
        *args,
        cwd=str(cwd),
        env=_child_env(),
        # No stdin: a script that blocks on input would otherwise burn the
        # whole timeout waiting for a human who is not there.
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
        preexec_fn=_memory_cap_hook(limits.memory_cap_mb),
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
            await _kill_group(proc)
        try:
            # wait_for cancels the pumps on expiry; the captures keep what
            # they already hold, which is why the bytes live there.
            await asyncio.wait_for(pumps, _DRAIN_GRACE_S)
        except TimeoutError:
            # The process is gone but something still holds its pipes — an
            # orphaned grandchild. Kill the group to close them.
            killed = True
            orphan = True
            await _kill_group(proc)
    except asyncio.CancelledError:
        # A cancel is a client that went away (a run cancel, the app's own
        # deadline) or the worker stopping. No clean-up is owed to the
        # script, so the group gets SIGKILL at once — no SIGTERM grace, in
        # which a script that ignores SIGTERM could keep writing. Kill
        # first, propagate second. The timeout path above keeps the grace.
        killed = True
        _signal_group(proc, hard=True)
        await _settled(proc)
        pumps.cancel()
        raise

    stderr = err.text()
    if orphan:
        stderr += ORPHAN_NOTE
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
        memory_capped=limits.memory_cap_mb > 0,
    )


def _child_env() -> dict[str, str]:
    """An allowlist, not a filter.

    The backend's environment carries the WOCAI_* roots, which are not a
    script's business, and a deny-list would need extending every time a new
    variable appears. Building the child's environment from nothing means
    anything not named here is gone by construction. The proxy variables are
    the one passed-through exception, added below by name.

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
        # A file a script writes under $HOME must never become an import
        # path for the next script (security review, Phase 8B).
        "PYTHONNOUSERSITE": "1",
    }
    # The worker's one network exit (Phase 8B). Passed through by name, so
    # nothing else from the worker's environment reaches a script.
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        value = parent.get(name)
        if value:
            env[name] = value
    return env


async def _kill_group(proc: asyncio.subprocess.Process) -> None:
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
    _signal_group(proc, hard=False)
    if proc.returncode is None and await _settled(proc):
        return
    _signal_group(proc, hard=True)
    if proc.returncode is None:
        await _settled(proc)


def _signal_group(proc: asyncio.subprocess.Process, *, hard: bool) -> None:
    try:
        # start_new_session made the child a group leader, so its pid is
        # the group id. Signalling proc.pid directly avoids a getpgid
        # round-trip that can race the process's own exit.
        os.killpg(proc.pid, signal.SIGKILL if hard else signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        # It finished between the check and the signal. Nothing to kill.
        pass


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
