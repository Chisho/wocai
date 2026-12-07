"""Run one Python script as a local subprocess (copilot-local design §8.2
"Script runs", SPEC §11's script rails on Windows).

The script runs with the Python of the repo's one venv, in the cwd the
caller gives (the run folder of a script run, ruling R12), under a time
limit and an output cap. Windows has no `setrlimit`, so there is no memory cap. It is not
a sandbox: the script runs as the user who started Wocai.

Each process starts in a Windows Job Object of its own (`start_contained`),
and every process it starts is in that job too, also a grandchild whose
parent has ended. `kill_tree` ends the whole job and never waits without a
limit. The Copilot runner (Task 3) uses the same two functions. A job is
made with "kill on close", so a job that the app does not close ends with
the app.

This module is the script executor's sanctioned disk use
(.docs/architecture.md, invariant 3): it starts a child whose cwd is a folder the store
made, and every byte that lands there is written by the script itself.
"""

from __future__ import annotations

import asyncio
import ctypes
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from pydantic import BaseModel

from wocai.store.paths import PathError

_CHUNK_BYTES = 8192
_STOP_GRACE_S = 10.0
"""How long the end of the job and the close of the pipes can take."""
_POLL_S = 0.05
"""How often the executor looks whether the script has ended."""
_SETTLE_S = 0.5
"""How long the processes of a job get to end by themselves after the
script ended (a child that exits at the same time, a console host)."""

TRUNCATION_NOTE_START = "\n[wocai: output truncated — "
"""How the note starts that the executor adds at the end of a stream that
the output cap cut."""
LEFT_OVER_NOTE = (
    "\n[wocai: a process that the script started was still running after the script ended; "
    "Wocai killed it]\n"
)
"""The note the executor adds to stderr when it killed the processes that
a script left behind."""

_ENV_DROPPED = (
    "COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN",
    "WOCAI_CALLS",
)
"""The tokens of the app's environment that a script never gets, and the
calls folder of the `wocai` command: a script that Wocai starts is not a
stage attempt or a turn, so it has no exchange."""


class ScriptLimits(BaseModel):
    """SPEC §11's script rails, read at each stage's start (BUG-006)."""

    timeout_s: float
    output_cap_bytes: int
    """The most bytes of each stream that come back, the note included."""


class ScriptResult(BaseModel):
    """What happened. Every field is an observation, never a setting."""

    exit_code: int | None
    """None when the time limit stopped the script: there was no exit of
    its own."""
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool
    killed: bool
    """Wocai killed processes of the script: all of them at the time limit,
    or the ones it left running after it ended."""
    stdout_truncated: bool
    stderr_truncated: bool


class ScriptStartError(Exception):
    """The venv's Python did not start. Infrastructure breakage, not the
    script's mistake: the run ends with `ended = "infrastructure"`."""


# -- Windows Job Objects (ctypes, kernel32) -----------------------------------

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

_CREATE_SUSPENDED = 0x00000004
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_BASIC_ACCOUNTING = 1
_JOB_EXTENDED_LIMITS = 9
_PROCESS_TERMINATE = 0x0001
_PROCESS_SET_QUOTA = 0x0100
_THREAD_SUSPEND_RESUME = 0x0002
_TH32CS_SNAPTHREAD = 0x00000004
_INVALID_HANDLE = ctypes.c_void_p(-1).value


class _IoCounters(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_ulonglong)
        for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )
    ]


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimits),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _BasicAccounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_longlong),
        ("TotalKernelTime", ctypes.c_longlong),
        ("ThisPeriodTotalUserTime", ctypes.c_longlong),
        ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


class _ThreadEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ThreadID", wintypes.DWORD),
        ("th32OwnerProcessID", wintypes.DWORD),
        ("tpBasePri", wintypes.LONG),
        ("tpDeltaPri", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
    ]


def _proto(name: str, restype, *argtypes):
    function = getattr(_k32, name)
    function.restype = restype
    function.argtypes = argtypes
    return function


_CreateJobObjectW = _proto("CreateJobObjectW", wintypes.HANDLE, wintypes.LPVOID, wintypes.LPCWSTR)
_SetInformationJobObject = _proto(
    "SetInformationJobObject", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD
)
_QueryInformationJobObject = _proto(
    "QueryInformationJobObject", wintypes.BOOL,
    wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD,
)
_AssignProcessToJobObject = _proto("AssignProcessToJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE)
_TerminateJobObject = _proto("TerminateJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.UINT)
_OpenProcess = _proto("OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_OpenThread = _proto("OpenThread", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_ResumeThread = _proto("ResumeThread", wintypes.DWORD, wintypes.HANDLE)
_CreateToolhelp32Snapshot = _proto("CreateToolhelp32Snapshot", wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD)
_Thread32First = _proto("Thread32First", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
_Thread32Next = _proto("Thread32Next", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
_CloseHandle = _proto("CloseHandle", wintypes.BOOL, wintypes.HANDLE)

_JOBS: dict[asyncio.subprocess.Process, int] = {}
"""The job of each process that `start_contained` started and `kill_tree`
has not ended yet."""


def _failed(call: str) -> OSError:
    code = ctypes.get_last_error()
    return OSError(code, f"{call} failed: {ctypes.FormatError(code)}")


def _new_job() -> int:
    job = _CreateJobObjectW(None, None)
    if not job:
        raise _failed("CreateJobObjectW")
    limits = _ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not _SetInformationJobObject(job, _JOB_EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)):
        error = _failed("SetInformationJobObject")
        _CloseHandle(job)
        raise error
    return job


def _assign(job: int, pid: int) -> None:
    process = _OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid)
    if not process:
        raise _failed("OpenProcess")
    try:
        if not _AssignProcessToJobObject(job, process):
            raise _failed("AssignProcessToJobObject")
    finally:
        _CloseHandle(process)


def _resume(pid: int) -> None:
    """Resume the threads of a process that was made suspended. Raises
    OSError when it resumes no thread: the process would stay suspended."""
    snapshot = _CreateToolhelp32Snapshot(_TH32CS_SNAPTHREAD, 0)
    if snapshot == _INVALID_HANDLE:
        raise _failed("CreateToolhelp32Snapshot")
    resumed = 0
    try:
        entry = _ThreadEntry()
        entry.dwSize = ctypes.sizeof(entry)
        found = _Thread32First(snapshot, ctypes.byref(entry))
        while found:
            if entry.th32OwnerProcessID == pid:
                thread = _OpenThread(_THREAD_SUSPEND_RESUME, False, entry.th32ThreadID)
                if not thread:
                    raise _failed("OpenThread")
                try:
                    if _ResumeThread(thread) == 0xFFFFFFFF:
                        raise _failed("ResumeThread")
                    resumed += 1
                finally:
                    _CloseHandle(thread)
            found = _Thread32Next(snapshot, ctypes.byref(entry))
    finally:
        _CloseHandle(snapshot)
    if resumed == 0:
        raise OSError(f"no thread of process {pid} was found to resume")


def _active_processes(proc: asyncio.subprocess.Process) -> int:
    """The processes of `proc`'s job that are still running."""
    job = _JOBS.get(proc)
    if job is None:
        return 0
    info = _BasicAccounting()
    if not _QueryInformationJobObject(job, _JOB_BASIC_ACCOUNTING, ctypes.byref(info), ctypes.sizeof(info), None):
        raise _failed("QueryInformationJobObject")
    return info.ActiveProcesses


async def start_contained(*args, **kwargs) -> asyncio.subprocess.Process:
    """`asyncio.create_subprocess_exec(*args, **kwargs)`, with the process
    in a new job before it runs a single instruction: it is made suspended,
    put in the job, then resumed. So every process it starts is in the job.
    Each call must end with `kill_tree`, which releases the job. Raises
    OSError when the process or the job cannot be made."""
    kwargs["creationflags"] = kwargs.get("creationflags", 0) | _CREATE_SUSPENDED
    job = _new_job()
    try:
        proc = await asyncio.create_subprocess_exec(*args, **kwargs)
    except BaseException:
        _CloseHandle(job)
        raise
    try:
        _assign(job, proc.pid)
        _resume(proc.pid)
    except OSError:
        # Closing a job with "kill on close" ends the process if it is in it;
        # if the assignment failed, the process is ended directly.
        _CloseHandle(job)
        proc.kill()
        await proc.wait()
        raise
    _JOBS[proc] = job
    return proc


async def kill_tree(proc: asyncio.subprocess.Process, *, grace_s: float = 10.0) -> None:
    """End every process of `proc`'s job — `proc`, its children, and
    children whose parent has ended — then wait at most `grace_s` for
    `proc` to end and its pipes to close, and release the job. Never waits
    longer. A process that has ended already is not an error, and a second
    call only waits."""
    job = _JOBS.pop(proc, None)
    try:
        if job is not None:
            _TerminateJobObject(job, 1)
        try:
            await asyncio.wait_for(proc.wait(), grace_s)
        except TimeoutError:
            pass
    finally:
        if job is not None:
            _CloseHandle(job)


# -- the executor --------------------------------------------------------------


class Capture:
    """Keep at most `cap` bytes of one stream while it is read to its end.

    The pump always reads, so a process that writes much never fills its
    pipe and stops; what is kept stops at the cap. The bytes live here, not
    in the pump, so the output that a process wrote before it was killed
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


async def pump(stream: asyncio.StreamReader, capture: Capture) -> None:
    """Read `stream` to its end into `capture`."""
    while chunk := await stream.read(_CHUNK_BYTES):
        capture.feed(chunk)


def venv_env(env: dict[str, str], venv_scripts: Path) -> dict[str, str]:
    """`env` with the venv of Wocai made the Python of the process: its
    Scripts folder first on PATH, so `python` and `wocai` are the venv's.
    A script and Copilot CLI (its shell) both get this environment."""
    env = dict(env)
    env["PATH"] = os.pathsep.join([str(venv_scripts), env.get("PATH", "")])
    env["VIRTUAL_ENV"] = str(venv_scripts.parent)
    # UTF-8 on the pipes, so a non-ASCII name prints on a Windows code page.
    env["PYTHONUTF8"] = "1"
    # No .pyc files in the workspace or the run folder: they are a trail.
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # The venv is the one that Wocai itself runs in: a package that pip
    # adds, changes or removes there can stop Wocai. With no index, pip
    # cannot download a package (ruling R34, F2). It is not a lock: a
    # wheel file on disk still installs.
    env["PIP_NO_INDEX"] = "1"
    return env


def _child_env(venv_scripts: Path) -> dict[str, str]:
    """The environment of the app less its tokens, with the venv of Wocai
    (`venv_env`). SYSTEMROOT and the other Windows variables stay: Python
    cannot start without them."""
    env = {name: value for name, value in os.environ.items() if name.upper() not in _ENV_DROPPED}
    env = venv_env(env, venv_scripts)
    # Unbuffered, so a script that dies part way shows what it printed.
    env["PYTHONUNBUFFERED"] = "1"
    return env


async def ended_in_time(proc: asyncio.subprocess.Process, timeout_s: float) -> bool:
    """True when the process ended within `timeout_s`. It looks at the exit
    of the process only: its pipes can stay open in a process it started."""
    deadline = time.monotonic() + timeout_s
    while proc.returncode is None:
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(_POLL_S)
    return True


async def _left_over(proc: asyncio.subprocess.Process) -> bool:
    """True when processes of the job still run `_SETTLE_S` after the
    script ended."""
    deadline = time.monotonic() + _SETTLE_S
    while _active_processes(proc) > 0:
        if time.monotonic() >= deadline:
            return True
        await asyncio.sleep(_POLL_S)
    return False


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
        when the venv's Python does not start. No process of the script
        runs after this returns or is cancelled: at the time limit, at the
        end of the script and at a cancel, the job ends.

        `limits` is required and never defaulted (BUG-006)."""
        started = time.monotonic()
        try:
            proc = await start_contained(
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

        out = Capture(limits.output_cap_bytes)
        err = Capture(limits.output_cap_bytes)
        pumps = asyncio.gather(pump(proc.stdout, out), pump(proc.stderr, err), return_exceptions=True)
        pumps.add_done_callback(ignore_result)

        timed_out = left_over = False
        try:
            if await ended_in_time(proc, limits.timeout_s):
                left_over = await _left_over(proc)
            else:
                timed_out = True
            # Ends what is left (nothing, when the script and all it started
            # ended), and releases the job.
            await kill_tree(proc, grace_s=_STOP_GRACE_S)
            try:
                await asyncio.wait_for(asyncio.shield(pumps), _STOP_GRACE_S)
            except TimeoutError:
                # No process of the job can hold the pipes now; the limit
                # keeps the promise that the executor never hangs.
                pumps.cancel()
        except BaseException:
            # A run cancel, the app that stops, or a failure here. Kill first,
            # then go on with it; a second cancel does not stop the kill.
            stop = asyncio.ensure_future(kill_tree(proc, grace_s=_STOP_GRACE_S))
            stop.add_done_callback(ignore_result)
            try:
                await asyncio.shield(stop)
            except asyncio.CancelledError:
                pass
            pumps.cancel()
            raise

        stderr = err.text()
        if left_over:
            stderr += LEFT_OVER_NOTE
        return ScriptResult(
            # At the time limit the exit code is the one the kill gave, which
            # reads like the script's own and is not. When the script ended
            # by itself, its own code is the true record.
            exit_code=None if timed_out else proc.returncode,
            stdout=out.text(),
            stderr=stderr,
            duration_s=round(time.monotonic() - started, 3),
            timed_out=timed_out,
            killed=timed_out or left_over,
            stdout_truncated=out.truncated,
            stderr_truncated=err.truncated,
        )


def ignore_result(future: asyncio.Future) -> None:
    """Read the end of a future that nobody awaits (the pumps after a
    cancel, a kill that runs on after a second cancel): the result is in
    the caller's record, not in a warning about an exception nobody read."""
    if not future.cancelled():
        future.exception()


# -- the arguments of a script run (SPEC §11) --------------------------------

SCRIPT_ARGS_MAX = 256
SCRIPT_ARG_MAX_CHARS = 4_096
SCRIPT_ARGS_MAX_TOTAL_CHARS = 32_000
"""The caps on a script's command-line arguments (SPEC §11). The total cap
is below the Windows command-line limit of 32,767 characters. It counts the
argument characters only: the command line also holds the paths of Python
and of the script, the spaces and the quotes, so a run near the cap can
still pass 32,767. Then the start fails, and `ScriptStartError` names the
error of Windows."""


def refuse_oversized_arguments(args: list[str]) -> None:
    """Refuse arguments over the caps, before a run folder is made."""
    if (
        len(args) > SCRIPT_ARGS_MAX
        or any(len(arg) > SCRIPT_ARG_MAX_CHARS for arg in args)
        or sum(len(arg) for arg in args) > SCRIPT_ARGS_MAX_TOTAL_CHARS
    ):
        raise PathError(
            "arguments_too_large",
            f"A script takes at most {SCRIPT_ARGS_MAX} arguments, each at most "
            f"{SCRIPT_ARG_MAX_CHARS:,} characters and {SCRIPT_ARGS_MAX_TOTAL_CHARS:,} characters in "
            "total. Write large data to a file and give its path.",
        )


def refuse_nul_arguments(args: list[str]) -> None:
    """Refuse an argument that holds a NUL character: Windows cannot put
    one on a command line, so the script could not start."""
    if any("\x00" in arg for arg in args):
        raise PathError(
            "invalid_name",
            "A script argument may not hold a NUL character (\\x00). Remove it, or write "
            "the data to a file and give its path.",
        )
