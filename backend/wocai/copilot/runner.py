"""The Copilot runner (copilot-local design §8.1): start `copilot -p` as a
contained process, hand each JSON line it prints to the caller as an event,
and end the whole process tree on a cancel, on the time limit and after a
normal exit.

Two uses share it: an agent stage and an Assistant turn. Both start
Copilot through `run_with_grant` (the attempt folder, the exchange of the
`wocai` command and the `WOCAI_*` environment) and read how it ended from
`copilot_end`. The prompt never
goes on a command line: the caller writes it to a file, and `-p` carries
one short fixed text that tells Copilot to read that file. So the 8,191
character limit of cmd.exe and its quoting do not matter.

The Copilot flags are in `copilot_args`, and only there. The format of the
lines is in `wocai.copilot.events`, and only there. A flag or a line format
that a work machine shows to be wrong changes in one place.

The runner uses the Job Object functions of `wocai.runtime.scripts`
(`start_contained`, `kill_tree`), so no process of Copilot outlives a run.
"""

from __future__ import annotations

import asyncio
import functools
import os
import re
import shutil
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal, assert_never

from pydantic import BaseModel

from wocai.copilot.events import CopilotEvent, limit_text, parse_line
from wocai.copilot.exchange import Exchange, Grant, in_pool
from wocai.copilot.open_mode import Open, open_env
from wocai.copilot import sandbox as sandbox_policy
from wocai.copilot.sandbox import (
    Sandboxed,
    SandboxRefused,
    SandboxWatch,
    check_lists,
    fixed_roots,
    policy_settings,
    sandbox_env,
    stop_text,
)
from wocai.runtime.scripts import Capture, ended_in_time, ignore_result, kill_tree, pump, start_contained
from wocai.store.attempts import SESSION_FILE, AttemptFolder, AttemptStore

PROMPT_POINTER = "Read the file {path} and do the job it describes. Follow it exactly."
"""The only prompt text on the command line."""

_STDERR_CAP_BYTES = 64 * 1024
_MAX_LINE_BYTES = 16 * 1024 * 1024
"""The longest line of standard output that the runner reads. A longer line
is dropped, and a raw event says so."""
_STOP_GRACE_S = 10.0
_SHIM_INDEX = re.compile(r'"%dp0%\\([^"]+\.js)"', re.IGNORECASE)
"""The line of an npm `.cmd` shim that starts the program: `node` and a
`.js` file next to the shim."""


class CopilotUnavailable(Exception):
    """Copilot cannot start. The message says why and what to do."""


class CopilotMissing(CopilotUnavailable):
    """No Copilot CLI was found."""


class CopilotRun(BaseModel):
    """What happened. Every field is an observation. A cancel is not a
    field: it raises CancelledError after the process tree has ended, and
    the caller keeps its own record of the stop."""

    exit_code: int | None
    """None when the time limit or a sandbox stop ended Copilot: the exit
    code is then the one of the kill, not Copilot's own."""
    final: str | None
    """The text of the last non-empty `final` event, or None."""
    last_message: str | None
    """The text of the last non-empty `message` event, or None."""
    stderr: str
    """Standard error, at most 64 KiB."""
    timed_out: bool
    sandbox_stop: str | None = None
    """The reason of the sandbox stop that ended the run (SPEC §5, stops 3
    to 6), or None. It comes first in the end of a stage and of a turn."""
    sandbox_seen: bool = False
    """Sandbox mode: the stops read at least one policy file of the session
    and it was Wocai's. "Sandbox: on" in the report comes from this, not
    from the config (SPEC §5)."""
    copilot_version: str | None = None
    """Sandbox mode: the version that stop 1 checked."""
    records: list[tuple[str, bytes]] = []
    """Sandbox mode: the records of the attempt folder (`AttemptStore.records`:
    `session.md`, the policy files, the denials), read before the folder
    goes. The caller copies them into the project through the store."""


def _error_line(ran: CopilotRun) -> str:
    """Why a Copilot that exited with an error failed: the last line of its
    standard error, else its exit code."""
    lines = [line.strip() for line in ran.stderr.splitlines() if line.strip()]
    return lines[-1] if lines else f"Copilot CLI exited with code {ran.exit_code}."


CopilotFailure = tuple[Literal["copilot_error", "time_limit"], str]
"""How a Copilot run failed: (code, reason)."""


def copilot_end(
    ran: CopilotRun | None, unavailable: str | None, time_limit_s: int, unit: str
) -> CopilotRun | CopilotFailure:
    """How a Copilot run ended: the run itself when Copilot ended by itself
    with exit code 0, else a `CopilotFailure`. `ran` is None when Copilot
    did not start (`unavailable` says why). `unit` names what has the time
    limit: "stage" or "turn". A stage and a turn give these same texts."""
    if ran is None:
        return "copilot_error", unavailable or "Copilot CLI did not start."
    if ran.sandbox_stop is not None:
        return "copilot_error", ran.sandbox_stop
    if ran.timed_out:
        return "time_limit", f"The {unit} passed its time limit of {limit_text(time_limit_s)}."
    if ran.exit_code != 0:
        return "copilot_error", _error_line(ran)
    return ran


Mode = Sandboxed | Open
"""How Copilot runs: in its sandbox, with the lists of the attempt; or in
mode off, with the folders and the deny rules of the attempt (temporary,
TASK-094)."""

SANDBOX_FLAGS = (
    "--sandbox",
    "--no-auto-update",
    "--disallow-temp-dir",
    "--allow-all-paths",
    "--disable-builtin-mcps",
    "--no-custom-instructions",
)
"""The flags of sandbox mode (sandbox design §4.2). The policy file holds
the lists, so there is no `--add-dir`: its folder is always read-write.
`--allow-all-paths` turns off Copilot's own check of a path by its text, so
the policy is the one limit (F24)."""


def copilot_args(*, prompt_file: Path, model: str | None, mode: Mode, share_file: Path) -> list[str]:
    """Every Copilot flag, in one place. In mode off, each folder of
    `mode.add_dirs` becomes an `--add-dir`, and each path of
    `mode.deny_writes` a `--deny-tool write(<path>)` rule."""
    args = [
        "-p", PROMPT_POINTER.format(path=prompt_file),
        "--output-format", "json",
        "--no-ask-user",
        "--no-color",
        "--allow-all-tools",
    ]
    match mode:
        case Sandboxed():
            args += SANDBOX_FLAGS
        case Open(add_dirs=add_dirs, deny_writes=deny_writes):
            args.append("--no-sandbox")
            for folder in add_dirs:
                args += ["--add-dir", str(folder)]
            for path in deny_writes:
                args += ["--deny-tool", f"write({path})"]
        case _:
            assert_never(mode)
    args += ["--share", str(share_file)]
    if model:
        args += ["--model", model]
    return args


def _shim_command(shim: Path) -> list[str]:
    """`[node, index.js]` for an npm `.cmd` shim. A shim is never run: cmd.exe
    would change the quotes of the arguments."""
    refusal = CopilotUnavailable(
        "Copilot CLI is installed as a script that Wocai cannot start safely; set its path in Settings."
    )
    try:
        text = shim.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise CopilotUnavailable(f"Copilot CLI shim {shim} cannot be read: {exc}. Set its path in Settings.") from exc
    match = _SHIM_INDEX.search(text)
    if match is None:
        raise refusal
    index = shim.parent / match.group(1)
    if not index.is_file():
        raise refusal
    local_node = shim.parent / "node.exe"
    node = str(local_node) if local_node.is_file() else shutil.which("node")
    if node is None:
        raise CopilotUnavailable("Copilot CLI needs Node.js, and Node.js was not found on PATH.")
    return [node, str(index)]


def locate(command: tuple[str, ...] | None) -> Path:
    """The program file that `command` starts; None means `copilot` on
    PATH. Raises CopilotMissing when there is no such program."""
    program = command[0] if command else "copilot"
    found = shutil.which(program)
    if found is None:
        raise CopilotMissing(
            f"Copilot CLI was not found ({program}). Install it, or set its path in Settings."
        )
    return Path(found)


def resolve_command(command: tuple[str, ...] | None) -> list[str]:
    """The argv start of the Copilot process. `command` is the configured
    command; None means `copilot` on PATH. A first part that is a `.cmd` or
    `.bat` file is replaced by what the file runs (`_shim_command`)."""
    found = locate(command)
    rest = list(command[1:]) if command else []
    if found.suffix.lower() in (".cmd", ".bat"):
        return [*_shim_command(found), *rest]
    return [str(found), *rest]


class _Reading:
    """What the readers of standard output and standard error keep, and the
    stop path: the first sandbox stop sets `stop`, and the runner then ends
    the process tree at once."""

    def __init__(self, watch: SandboxWatch | None) -> None:
        self.final: str | None = None
        self.last_message: str | None = None
        self.callback_error: BaseException | None = None
        self.watch = watch
        self.stop = asyncio.Event()

    @property
    def sandbox_stop(self) -> str | None:
        return None if self.watch is None else self.watch.stopped

    def stopped(self, reason: str | None) -> None:
        if reason is not None:
            self.stop.set()


async def _read_events(
    stream: asyncio.StreamReader, reading: _Reading, on_event: Callable[[CopilotEvent], Awaitable[None]]
) -> None:
    """Read standard output line by line until it closes. It always reads
    to the end, so Copilot never blocks on a full pipe, even when `on_event`
    failed; the first failure is raised by the runner after the run. In
    sandbox mode, each event goes to the watch first (stops 4 and 5)."""
    while True:
        try:
            raw = await stream.readline()
        except ValueError:
            event = CopilotEvent(kind="raw", text=f"[wocai: a line over {_MAX_LINE_BYTES} bytes was dropped]")
            if reading.watch is not None:
                reading.watch.dropped_line()
        else:
            if not raw:
                return
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            event = parse_line(line)
            if event.kind == "message" and event.text:
                reading.last_message = event.text
            elif event.kind == "final" and event.text:
                reading.final = event.text
            if reading.watch is not None and reading.watch.stopped is None:
                try:
                    reading.stopped(await reading.watch.event(event))
                except Exception as exc:  # noqa: BLE001 — fail closed, read on
                    reading.stopped(reading.watch.fault(exc))
        if reading.callback_error is None:
            try:
                await on_event(event)
            except Exception as exc:
                reading.callback_error = exc


async def _read_stderr(stream: asyncio.StreamReader, capture: Capture, reading: _Reading) -> None:
    """Read standard error to its end into `capture`, one line at a time,
    so the watch sees each line while it arrives (stop 3)."""
    while True:
        try:
            raw = await stream.readline()
        except ValueError:
            # A line over the limit: the reader drops it. Keep reading.
            capture.feed(b"[wocai: a line of standard error was too long]\n")
            continue
        if not raw:
            return
        capture.feed(raw)
        if reading.watch is not None and reading.watch.stopped is None:
            try:
                reading.stopped(reading.watch.stderr_line(raw.decode("utf-8", errors="replace")))
            except Exception as exc:  # noqa: BLE001 — fail closed, read on
                reading.stopped(reading.watch.fault(exc))


class CopilotRunner:
    def __init__(
        self,
        *,
        command: tuple[str, ...] | None,
        venv_scripts: Path,
        settings_path: Callable[[], str | None] = lambda: None,
        sandbox: bool = True,
    ) -> None:
        """`command` is `WOCAI_COPILOT_COMMAND` (`Settings.copilot_command`).
        `settings_path` gives the path to Copilot of Settings
        (`Defaults.copilot_path`); it is read at each start of Copilot, so a
        change in Settings applies to the next stage or turn. `sandbox` is
        the mode (`defaults.sandbox` of `app.json`, read one time when the
        app starts): the one holder of the mode. A stage and a turn pick
        `Sandboxed` or `Open` from it."""
        self.command = command
        self.venv_scripts = venv_scripts
        self._settings_path = settings_path
        self.sandbox = sandbox
        self.observed_version: str | None = None
        """The version of Copilot CLI that the last stop 1 saw (`GET
        /api/runtime`); None before the first sandboxed start."""

    def configured_command(self) -> tuple[str, ...] | None:
        """The command that starts Copilot now (ruling R5): the environment's
        command, else the path of Settings, else None (`copilot` on PATH)."""
        if self.command:
            return self.command
        path = self._settings_path()
        return (path,) if path else None

    async def run(
        self,
        *,
        cwd: Path,
        args: list[str],
        env: dict[str, str],
        time_limit_s: float,
        on_event: Callable[[CopilotEvent], Awaitable[None]],
        watch: SandboxWatch | None = None,
    ) -> CopilotRun:
        """Run Copilot with `args` in `cwd` and report what happened. `env`
        is the whole environment of Copilot (`sandbox_env` or `open_env`).
        In sandbox mode, `watch` sees each event and each line of standard
        error; its first stop ends the process tree at once, and the run
        records the stop (`CopilotRun.sandbox_stop`).

        Raises CopilotUnavailable (CopilotMissing, when it is not installed)
        when Copilot cannot start. A non-zero exit, a message on stderr and
        the time limit are each a `CopilotRun`, never an exception. No
        process of the run is left when this returns or is cancelled: the
        job ends in each case. An exception of `on_event` is raised after
        the run ended."""
        argv = [*resolve_command(self.configured_command()), *args]
        try:
            proc = await start_contained(
                *argv,
                cwd=str(cwd),
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
                limit=_MAX_LINE_BYTES,
            )
        except OSError as exc:
            raise CopilotUnavailable(f"Copilot CLI did not start: {exc}") from exc
        assert proc.stdout is not None and proc.stderr is not None  # PIPE was requested

        reading = _Reading(watch)
        err = Capture(_STDERR_CAP_BYTES)
        pumps = asyncio.gather(
            _read_events(proc.stdout, reading, on_event),
            _read_stderr(proc.stderr, err, reading) if watch is not None else pump(proc.stderr, err),
            return_exceptions=True,
        )
        pumps.add_done_callback(ignore_result)

        timed_out = False
        try:
            timed_out = not await _ended_or_stopped(proc, time_limit_s, reading.stop)
            # Ends what is left (nothing, when Copilot and all it started
            # ended), and releases the job.
            await kill_tree(proc, grace_s=_STOP_GRACE_S)
            try:
                await asyncio.wait_for(asyncio.shield(pumps), _STOP_GRACE_S)
            except TimeoutError:
                # No process of the job can hold the pipes now; the limit
                # keeps the promise that the runner never hangs.
                pumps.cancel()
        except BaseException:
            # A cancel, the app that stops, or a failure here. Kill first,
            # then go on with it; a second cancel does not stop the kill.
            stop = asyncio.ensure_future(kill_tree(proc, grace_s=_STOP_GRACE_S))
            stop.add_done_callback(ignore_result)
            try:
                await asyncio.shield(stop)
            except asyncio.CancelledError:
                pass
            pumps.cancel()
            raise

        if reading.callback_error is not None:
            raise reading.callback_error
        stopped = reading.sandbox_stop is not None
        return CopilotRun(
            sandbox_stop=reading.sandbox_stop,
            # At the time limit the exit code is the one the kill gave, and
            # it reads like Copilot's own.
            exit_code=None if timed_out or stopped else proc.returncode,
            final=reading.final,
            last_message=reading.last_message,
            stderr=err.text(),
            timed_out=timed_out,
        )


async def _ended_or_stopped(proc: asyncio.subprocess.Process, time_limit_s: float, stop: asyncio.Event) -> bool:
    """`ended_in_time`, or True at once when a sandbox stop sets `stop`
    first: the caller then ends the process tree (it does not wait for the
    end of the run, SPEC §5). False only at the time limit."""
    ended = asyncio.ensure_future(ended_in_time(proc, time_limit_s))
    stopped = asyncio.ensure_future(stop.wait())
    try:
        await asyncio.wait({ended, stopped}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        stopped.cancel()
        if not ended.done():
            ended.cancel()
    return ended.result() if ended.done() and not ended.cancelled() else True


async def _make_folder(attempts: AttemptStore) -> AttemptFolder:
    """`attempts.make()` in a worker thread. A cancel does not stop the make:
    the folder that it makes is removed when it is there, so no folder and
    no open `held` file stays until the next start of the app."""
    making = asyncio.ensure_future(in_pool(attempts.make))
    try:
        return await asyncio.shield(making)
    except asyncio.CancelledError:
        making.add_done_callback(functools.partial(_remove_made, attempts))
        raise


_REMOVALS: set[asyncio.Future] = set()
"""The removals of `_remove_made` that run: the event loop keeps only a weak
reference to a task."""


def _remove_made(attempts: AttemptStore, making: asyncio.Future) -> None:
    if making.cancelled() or making.exception() is not None:
        return
    removal = asyncio.ensure_future(in_pool(attempts.remove, making.result()))
    _REMOVALS.add(removal)
    removal.add_done_callback(_REMOVALS.discard)
    removal.add_done_callback(ignore_result)


CALLS_VARIABLE = "WOCAI_CALLS"  # Keep equal to CALLS_VARIABLE in wocai/cli.py.


async def _check_version(runner: CopilotRunner) -> str:
    """Stop 1 (SPEC §5): `copilot --version` must give a version of
    `TESTED_VERSIONS`; gives it. Raises CopilotUnavailable when Copilot
    does not answer, and SandboxRefused for a version that is not a tested
    one. The version is kept as `runner.observed_version`."""
    # check.py imports this module: an import at the top would be a cycle.
    from wocai.copilot.check import check_copilot

    checked = await check_copilot(runner.configured_command())
    if not checked.found:
        raise CopilotUnavailable(checked.message)
    runner.observed_version = checked.version
    # Read at each start: a checked version is added there (after
    # probe-sandbox.ps1 passed on a computer), and the tests add the fake's.
    tested_versions = sandbox_policy.TESTED_VERSIONS
    if checked.version not in tested_versions:
        tested = ", ".join(sorted(tested_versions))
        raise SandboxRefused(
            stop_text(
                "the version",
                f"Copilot CLI {checked.version or '(no version)'} is not a version whose sandbox was "
                f"checked (checked: {tested}). Run probe-sandbox.ps1 for this version, or install a "
                "checked version.",
            )
        )
    return checked.version


async def run_with_grant(
    runner: CopilotRunner,
    attempts: AttemptStore,
    grant: Grant,
    *,
    cwd: Path,
    prompt_file: Path,
    model: str | None,
    mode: Mode,
    share_file: Path,
    time_limit_s: float,
    on_event: Callable[[CopilotEvent], Awaitable[None]],
) -> tuple[CopilotRun | None, str | None]:
    """Run Copilot for `grant`: a stage attempt or a turn.

    Makes the attempt folder (`AttemptStore.make`) and starts its exchange
    (`Exchange`) before Copilot starts. In sandbox mode (`Sandboxed`), it
    then checks the lists (`check_lists`, with the fixed roots and the
    attempt's `calls\\` and `tmp\\`), writes the policy into the attempt's
    `home\\` and gives Copilot the short environment (`sandbox_env`). In mode
    off (`Open`), Copilot gets the environment of the app (`open_env`). The
    environment gives the `wocai` command its context: `WOCAI_CALLS` (the
    absolute path of the folder of the exchange) and `WOCAI_PROJECT`.

    In sandbox mode, the version of Copilot must be a tested one (stop 1,
    `_check_version`) before anything else starts, a `SandboxWatch` sees
    the run (stops 3 to 5), and at the end it compares the policy files
    again (stop 6): its reason goes into `CopilotRun.sandbox_stop`.

    Gives (the run, None), or (None, the reason) when Copilot cannot start,
    its version is not a tested one, or a path of the lists fails its
    check. A folder that cannot be made,
    or a tools file or a policy that cannot be written, is a fault of
    Wocai, not of Copilot: its OSError goes up. The exchange stops and the
    folder goes in every case, also on a cancel, which this raises after
    Copilot's process tree ended. Every file call is in a worker thread
    (`in_pool`)."""
    folder = await _make_folder(attempts)
    exchange = Exchange(attempts, folder, grant)
    try:
        await exchange.start()
        extra = {CALLS_VARIABLE: str(folder.calls), "WOCAI_PROJECT": grant.project}
        watch: SandboxWatch | None = None
        version: str | None = None
        if isinstance(mode, Sandboxed):
            version = await _check_version(runner)
            # The host writes the session file outside the lists (F32).
            share_file = folder.path / SESSION_FILE
            readwrite, readonly = await in_pool(
                check_lists, mode, fixed_roots(runner.venv_scripts), (folder.calls, folder.tmp)
            )
            await in_pool(attempts.write_policy, folder, policy_settings(readwrite, readonly))
            env = {**sandbox_env(dict(os.environ), runner.venv_scripts, home=folder.home, tmp=folder.tmp), **extra}
            watch = SandboxWatch(
                home=folder.home,
                readwrite=readwrite,
                readonly=readonly,
                read_policies=functools.partial(attempts.policy_files, folder),
            )
        else:
            env = open_env(extra, runner.venv_scripts)
        ran = await runner.run(
            cwd=cwd,
            args=copilot_args(prompt_file=prompt_file, model=model, mode=mode, share_file=share_file),
            env=env,
            time_limit_s=time_limit_s,
            on_event=on_event,
            watch=watch,
        )
        if watch is not None:
            # Stop 6: before the end of the attempt is decided.
            try:
                reason = await watch.finish(
                    ended_by_itself=not ran.timed_out and ran.sandbox_stop is None and ran.exit_code == 0
                )
            except Exception as exc:  # noqa: BLE001 — fail closed
                reason = watch.fault(exc)
            ran = ran.model_copy(
                update={
                    "sandbox_stop": ran.sandbox_stop or reason,
                    "sandbox_seen": watch.seen,
                    "copilot_version": version,
                    "records": await in_pool(attempts.records, folder),
                }
            )
    except (CopilotUnavailable, SandboxRefused) as exc:
        return None, str(exc)
    finally:
        await exchange.stop()
        await in_pool(attempts.remove, folder)
    return ran, None
