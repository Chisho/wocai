"""The sign-in to Copilot (SPEC §8, "The sign-in to Copilot"): start
Copilot's own `copilot login --device-code`, show the URL and the code that
it prints, and wait for its end.

This module is the only code that reads the output of `copilot login`. The
format is the measured one (Copilot CLI 1.0.107, no terminal, standard
input closed): one line "To authenticate, visit <URL> and enter code
<code>", then "Waiting for authorization...", then a wait. `parse_code_line`
takes the URL and the code from that line, and accepts only a URL of
GitHub.com and a code of the form `XXXX-XXXX`. What Copilot prints at the
end and its exit code at success are not measured: exit code 0 is success
(`_watch`).

The process is contained in a job of its own (`start_contained`), with the
environment of the app, standard input closed and the temporary folder as
its working folder (the folder of the app holds `AGENTS.md`). Its tree ends
at every end: Copilot's own end, a failure, a time limit, Cancel and the
stop of the app (`kill_tree`). Wocai never holds a password or a token:
Copilot puts the token in the credential store of Windows. The code is in
the memory of the app only while the sign-in waits. No line of Copilot's
output goes to a log, and a message never holds the code (`_redact`).
"""

from __future__ import annotations

import asyncio
import logging
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel

from wocai.copilot.runner import CopilotUnavailable, locate, resolve_command
from wocai.runtime.scripts import ignore_result, kill_tree, start_contained
from wocai.store.attempts import copilot_home, stored_account

log = logging.getLogger(__name__)

LOGIN_ARGS = ("login", "--device-code")
"""The arguments of the sign-in. The device code flow is the one flow: it
works for an account on GitHub.com and for a managed account."""
FIRST_LINE_S = 30.0
"""The time for the line with the URL and the code."""
LIMIT_S = 15 * 60.0
"""The time for the whole sign-in, from its start."""
LINE_CAP = 300
"""The longest last line of Copilot in a message."""
URL_CAP = 200
URL_HOST = "github.com"
EXPIRED = "The code was not used in 15 minutes. Start the sign-in again."
NOT_ACCEPTED = (
    "Copilot CLI showed a sign-in address or a code that Wocai does not accept, "
    "so Wocai does not show them. Sign in in a terminal with copilot login --device-code."
)
NO_OUTPUT = "Copilot CLI closed its output and showed no sign-in code."
CODE_MARK = "[code]"
"""What a message shows in place of a text of the form of a code."""

_CODE_LINE = re.compile(r"To authenticate, visit (?P<url>\S+) and enter code (?P<code>\S+)")
_CODE_FORM = re.compile(r"[A-Z0-9]{4}-[A-Z0-9]{4}")
_LINE_END = re.compile(rb"\r\n|\r|\n")
_READ_BYTES = 4096
_PENDING_CAP = 64 * 1024
"""The longest part of a line that the reader keeps before its end."""
_STOP_GRACE_S = 5.0

LoginStatus = Literal["idle", "waiting", "signed_in", "failed"]


class LoginState(BaseModel):
    """The state of the sign-in, in the memory of the app only."""

    status: LoginStatus
    url: str | None
    """The sign-in page that Copilot printed: only while `waiting`."""
    code: str | None
    """The code that Copilot printed: only while `waiting`."""
    message: str | None
    """What to tell the user, for `signed_in` and `failed`. Never the code."""
    account: str | None
    """The `login` of the stored account, as in the Copilot check."""


@dataclass(frozen=True)
class CodeLine:
    url: str
    code: str


class NotAccepted(ValueError):
    """The code line named a URL or a code that Wocai does not show."""


def _accepted_url(url: str) -> bool:
    """`https://github.com/…`: no user part, no port, at most `URL_CAP`
    characters of printable ASCII."""
    if len(url) > URL_CAP or not all("!" <= char <= "~" for char in url):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and parts.netloc == URL_HOST


def parse_code_line(line: str) -> CodeLine | None:
    """The URL and the code of the line "To authenticate, visit <URL> and
    enter code <code>", else None. Raises NotAccepted for a URL that is not
    of GitHub.com or a code that is not of the form `XXXX-XXXX`."""
    match = _CODE_LINE.search(line)
    if match is None:
        return None
    url, code = match["url"], match["code"].removesuffix(".")
    if not _accepted_url(url) or _CODE_FORM.fullmatch(code) is None:
        raise NotAccepted
    return CodeLine(url=url, code=code)


def _redact(line: str, code: str | None) -> str:
    """`line` for a message: the known code and every text of the form of a
    code replaced by `CODE_MARK`, at most `LINE_CAP` characters."""
    if code:
        line = line.replace(code, CODE_MARK)
    return _CODE_FORM.sub(CODE_MARK, line)[:LINE_CAP]


class _Lines:
    """The lines of one stream, as they come. A line ends at CR, LF or CRLF.
    A part of a line longer than `_PENDING_CAP` is cut."""

    def __init__(self, stream: asyncio.StreamReader) -> None:
        self._stream = stream
        self._pending = b""
        self._ready: list[bytes] = []
        self._ended = False

    async def next(self) -> str | None:
        """The next line that is not blank, or None at the end of the stream."""
        while True:
            while self._ready:
                text = self._ready.pop(0).decode("utf-8", errors="replace").strip()
                if text:
                    return text
            if self._ended:
                return None
            chunk = await self._stream.read(_READ_BYTES)
            if not chunk:
                self._ended = True
                self._ready.append(self._pending)
                self._pending = b""
                continue
            parts = _LINE_END.split(self._pending + chunk)
            self._pending = parts.pop()[-_PENDING_CAP:]
            self._ready.extend(parts)


class CopilotLogin:
    """One sign-in at a time for the app. `start` gives the state of the
    sign-in that waits, and starts nothing then. `cancel` ends the process
    tree; the state is `idle`. `aclose` ends it when the app stops. A start
    and a Cancel never run at the same time (`_lock`): a start that comes
    during a Cancel waits for its end, and then starts a new sign-in.

    `first_line_s` and `limit_s` are the two time limits; a test makes them
    short."""

    def __init__(self, *, first_line_s: float = FIRST_LINE_S, limit_s: float = LIMIT_S) -> None:
        self.first_line_s = first_line_s
        self.limit_s = limit_s
        self._status: LoginStatus = "idle"
        self._url: str | None = None
        self._code: str | None = None
        self._message: str | None = None
        self._task: asyncio.Task[None] | None = None
        self._shown: asyncio.Event | None = None
        self._lock = asyncio.Lock()

    def state(self) -> LoginState:
        """The state, with the stored account read again."""
        waiting = self._status == "waiting"
        return LoginState(
            status=self._status,
            url=self._url if waiting else None,
            code=self._code if waiting else None,
            message=None if waiting or self._status == "idle" else self._message,
            account=stored_account(copilot_home()),
        )

    async def start(self, command: tuple[str, ...] | None) -> LoginState:
        """Start `<command> login --device-code`, unless a sign-in waits.
        Answers when Copilot showed the code, or when the sign-in ended:
        at most `first_line_s` and the stop of the process. A Cancel during
        the start answers with `idle`."""
        async with self._lock:
            if self._task is None or self._task.done():
                self._set("waiting", None)
                self._shown = asyncio.Event()
                self._task = asyncio.create_task(self._guarded(command, self._shown))
                self._task.add_done_callback(ignore_result)
            shown = self._shown
        assert shown is not None
        await shown.wait()
        return self.state()

    async def cancel(self) -> LoginState:
        """End the sign-in and its process tree. The state is `idle`."""
        async with self._lock:
            await self._stop()
            self._set("idle", None)
            return self.state()

    async def aclose(self) -> None:
        """The app stops: the process tree of a sign-in ends."""
        async with self._lock:
            await self._stop()

    async def _stop(self) -> None:
        """Cancel the task of the sign-in and wait for its end. Its own
        `_guarded` sets its event, so a caller of `start` gets the answer."""
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def _set(self, status: LoginStatus, message: str | None) -> None:
        self._status = status
        self._url = self._code = None
        self._message = message

    async def _guarded(self, command: tuple[str, ...] | None, shown: asyncio.Event) -> None:
        """`_sign_in`, with a fault of Wocai as a failed sign-in and a Cancel
        as `idle`. `shown` is set at the latest when the process tree has
        ended, so that no caller of `start` waits for ever and a failure
        answers after the stop."""
        try:
            await self._sign_in(command, shown)
        except asyncio.CancelledError:
            self._set("idle", None)
            raise
        except Exception as exc:
            log.exception("the sign-in to Copilot failed in Wocai")
            self._set("failed", f"Wocai could not run the sign-in: {type(exc).__name__}.")
        finally:
            shown.set()

    async def _sign_in(self, command: tuple[str, ...] | None, shown: asyncio.Event) -> None:
        try:
            path = str(locate(command))
            argv = resolve_command(command)
        except CopilotUnavailable as exc:
            self._set("failed", str(exc))
            return
        try:
            proc = await start_contained(
                *argv,
                *LOGIN_ARGS,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                cwd=tempfile.gettempdir(),
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        except OSError as exc:
            self._set("failed", f"Copilot CLI at {path} did not start: {exc}")
            return
        log.info("the sign-in to Copilot started (Copilot CLI at %s)", path)
        assert proc.stdout is not None  # PIPE was requested
        try:
            await self._watch(proc, _Lines(proc.stdout), time.monotonic(), shown)
        finally:
            await asyncio.shield(kill_tree(proc, grace_s=_STOP_GRACE_S))

    async def _watch(
        self, proc: asyncio.subprocess.Process, lines: _Lines, started: float, shown: asyncio.Event
    ) -> None:
        last: str | None = None
        found: CodeLine | None = None
        # 1. The code line, in `first_line_s`.
        try:
            async with asyncio.timeout(self.first_line_s):
                while (line := await lines.next()) is not None:
                    try:
                        found = parse_code_line(line)
                    except NotAccepted:
                        log.warning("the sign-in to Copilot gave an address or a code that Wocai does not accept")
                        self._set("failed", NOT_ACCEPTED)
                        return
                    if found is not None:
                        break
                    last = _redact(line, None)
        except TimeoutError:
            log.info("the sign-in to Copilot gave no code in %g s: stopped", self.first_line_s)
            said = f" Its last line: {last}" if last else ""
            self._set("failed", f"Copilot CLI showed no sign-in code in {self.first_line_s:g} s. Wocai stopped it.{said}")
            return
        if found is None:
            # The output is closed: no wait for the end of the program; the
            # caller ends the tree.
            log.info("the sign-in to Copilot closed its output before a code: stopped")
            self._set("failed", last or NO_OUTPUT)
            return
        self._url, self._code = found.url, found.code
        shown.set()

        # 2. The end of Copilot, in what is left of `limit_s`. The lines
        # after the code line are read on, so the last one is known.
        async def read_on() -> None:
            nonlocal last
            while (line := await lines.next()) is not None:
                last = _redact(line, found.code)

        reader = asyncio.create_task(read_on())
        try:
            remaining = max(0.0, self.limit_s - (time.monotonic() - started))
            try:
                code = await asyncio.wait_for(proc.wait(), remaining)
            except TimeoutError:
                log.info("the sign-in to Copilot was not finished in %g s: stopped", self.limit_s)
                self._set("failed", EXPIRED)
                return
            try:
                await asyncio.wait_for(asyncio.shield(reader), _STOP_GRACE_S)
            except TimeoutError:
                pass
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
        log.info("the sign-in to Copilot ended with exit code %s", code)
        if code == 0:
            account = stored_account(copilot_home())
            self._set(
                "signed_in",
                f"Signed in as {account}. Make sure that this is your account."
                if account
                else "Copilot CLI ended the sign-in with no error, but Wocai finds no stored account.",
            )
        elif last:
            self._set("failed", f"Copilot CLI stopped with exit code {code}. Its last line: {last}")
        else:
            self._set("failed", f"Copilot CLI stopped with exit code {code} and gave no message.")
