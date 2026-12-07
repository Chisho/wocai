"""The Copilot check of Settings (copilot-local design §9.1): is Copilot CLI
there, and which version is it?

The check runs `<copilot> --version` and nothing else. It never sends a
prompt, so it never spends a Copilot request. The process is contained in a
job (`start_contained`) and its whole tree ends after the answer or at the
time limit (`kill_tree`). `CopilotChecker` runs one check at a time for
the route. The check also gives the stored account (`stored_account`, SPEC
§8): a read of Copilot's `config.json` that spends no request. It does not
examine the sign-in: only a stage or an Assistant message proves it.
"""

from __future__ import annotations

import asyncio
import re
import subprocess

from pydantic import BaseModel

from wocai.copilot.runner import CopilotMissing, CopilotUnavailable, locate, resolve_command
from wocai.runtime.scripts import Capture, ended_in_time, ignore_result, kill_tree, pump, start_contained
from wocai.store.attempts import copilot_home, stored_account

VERSION_TIMEOUT_S = 20.0
INSTALL_STEPS = (
    "Install it with `winget install GitHub.Copilot` or `npm install -g @github/copilot`, "
    "then check again. Or set the path to Copilot CLI in Settings."
)
_OUTPUT_CAP_BYTES = 16 * 1024
_STOP_GRACE_S = 5.0
_VERSION = re.compile(r"\d+\.\d+(?:\.\d+)?(?:[-+][0-9A-Za-z.-]+)?")
_LINE_CAP = 300


class _Answer(BaseModel):
    """What `<copilot> --version` showed."""

    found: bool
    """True when Copilot CLI answered `--version` with exit code 0."""
    path: str | None
    """The program file that the check started; None when none was found."""
    version: str | None
    message: str
    """What the check found, or what is wrong and what to do."""


class CopilotCheck(_Answer):
    account: str | None
    """The `login` of the account that Copilot stored (`stored_account`),
    or None. Not a proof that its token still works."""


class CopilotChecker:
    """One check at a time. A call that comes while a check runs waits for
    that check and gets its result, so many clicks or many tabs start one
    `--version` process. A caller that goes away does not stop the check
    of the others (`asyncio.shield`)."""

    def __init__(self) -> None:
        self._running: asyncio.Task[CopilotCheck] | None = None

    async def check(self, command: tuple[str, ...] | None) -> CopilotCheck:
        """`check_copilot(command)`, or the result of the check that runs
        now. Nothing awaits between the test and the start, so two calls
        cannot both start a check."""
        if self._running is None or self._running.done():
            self._running = asyncio.create_task(check_copilot(command))
        return await asyncio.shield(self._running)

    async def aclose(self) -> None:
        """Stop a check that runs (the app stops): its process tree ends."""
        running, self._running = self._running, None
        if running is not None and not running.done():
            running.cancel()
            await asyncio.gather(running, return_exceptions=True)


def _last_line(text: str) -> str | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:_LINE_CAP] if lines else None


def _version(stdout: str) -> str | None:
    """The version number in the answer, else its first line."""
    match = _VERSION.search(stdout)
    if match is not None:
        return match.group(0)
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    return lines[0][:_LINE_CAP] if lines else None


async def check_copilot(
    command: tuple[str, ...] | None, *, timeout_s: float = VERSION_TIMEOUT_S
) -> CopilotCheck:
    """Run `<command> --version` and say what it showed, with the stored
    account. `command` is the configured command
    (`CopilotRunner.configured_command`); None means `copilot` on PATH.
    Never raises for a Copilot that is missing, broken or slow: each of
    these is a `CopilotCheck` with `found=False`."""
    answer = await _ask_version(command, timeout_s)
    return CopilotCheck(**answer.model_dump(), account=stored_account(copilot_home()))


async def _ask_version(command: tuple[str, ...] | None, timeout_s: float) -> _Answer:
    try:
        path = str(locate(command))
        argv = resolve_command(command)
    except CopilotMissing as exc:
        return _Answer(found=False, path=None, version=None, message=f"{exc} {INSTALL_STEPS}")
    except CopilotUnavailable as exc:
        return _Answer(found=False, path=None, version=None, message=str(exc))
    try:
        proc = await start_contained(
            *argv,
            "--version",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    except OSError as exc:
        return _Answer(
            found=False, path=path, version=None, message=f"Copilot CLI at {path} did not start: {exc}"
        )
    assert proc.stdout is not None and proc.stderr is not None  # PIPE was requested
    out, err = Capture(_OUTPUT_CAP_BYTES), Capture(_OUTPUT_CAP_BYTES)
    pumps = asyncio.gather(pump(proc.stdout, out), pump(proc.stderr, err), return_exceptions=True)
    pumps.add_done_callback(ignore_result)
    try:
        answered = await ended_in_time(proc, timeout_s)
        await kill_tree(proc, grace_s=_STOP_GRACE_S)
        try:
            await asyncio.wait_for(asyncio.shield(pumps), _STOP_GRACE_S)
        except TimeoutError:
            pumps.cancel()
    except BaseException:
        # A cancel of the request: the tree ends all the same.
        stop = asyncio.ensure_future(kill_tree(proc, grace_s=_STOP_GRACE_S))
        stop.add_done_callback(ignore_result)
        try:
            await asyncio.shield(stop)
        except asyncio.CancelledError:
            pass
        pumps.cancel()
        raise

    if not answered:
        return _Answer(
            found=False,
            path=path,
            version=None,
            message=(
                f"Copilot CLI at {path} did not answer in {timeout_s:g} s. Wocai stopped it. "
                "Start `copilot --version` in a terminal to see what it waits for."
            ),
        )
    if proc.returncode != 0:
        said = _last_line(err.text()) or _last_line(out.text()) or "It gave no message."
        return _Answer(
            found=False,
            path=path,
            version=None,
            message=f"Copilot CLI at {path} stopped with exit code {proc.returncode}: {said}",
        )
    version = _version(out.text())
    if version is None:
        return _Answer(
            found=True, path=path, version=None, message=f"Copilot CLI at {path} gave no version."
        )
    return _Answer(
        found=True,
        path=path,
        version=version,
        message=f"Copilot CLI {version} is at {path}. This check does not examine the sign-in.",
    )
