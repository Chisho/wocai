"""The probe of GitHub Copilot CLI (copilot-local design section 8.1,
ruling R25).

probe-copilot.ps1 asks the user first, then starts this file with the
Python of .venv. The probe runs Copilot CLI about 23 times with small jobs
in a new temporary folder, and writes what it saw to copilot-probe-report.md.
The report decides the open points of the Copilot connection: the event
format (backend/wocai/copilot/events.py), the form of a deny rule (the two
`_deny_writes` functions), the sign-in errors (backend/wocai/copilot/check.py)
the note on an image (frontend/src/assistant/AttachmentChip.tsx) and
whether Copilot obeys an AGENTS.md of the git work tree (section 20).
.docs/copilot-connection.md names the headings of the report (`HEADINGS`
here), so they do not change; a new part gets a new number after the
others.

Each run starts Copilot as Wocai does: the flags come from `copilot_args`,
the program from the configured command (WOCAI_COPILOT_COMMAND, else the
path of Settings, else `copilot` on PATH) and `resolve_command`, the
environment from the runner, and the process runs in a job
(`start_contained`) whose whole tree ends after the run (`kill_tree`). So
the results apply to Wocai as it is built. Each run has a limit of 5
minutes.

The probe removes the token forms that it knows: `redact` removes each
line of a captured output that holds a token value (gh*_ or github_pat_)
or a token name with "=" or ":" (and some table and shell forms), before
the line goes into the report or into a file. It does not catch every
form, so the user must read the report before sending it.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import os
import platform
import random
import re
import secrets
import signal
import struct
import subprocess
import sys
import tempfile
import time
import traceback
import zlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

RUN_LIMIT_S = 300
"""The time limit of each run."""
STOP_AFTER_S = 5
"""Section 15: the probe stops the run after this time."""
BREAK_GRACE_S = 10
"""Section 15: the time that Copilot gets to end after CTRL_BREAK."""
KILL_GRACE_S = 10
MAX_LINE_BYTES = 16 * 1024 * 1024
STDERR_CAP_BYTES = 256 * 1024
REPORT_LINE_CHARS = 2000
REPORT_LINES = 600
REPORT_STDERR_CHARS = 16000
REPORT_SHARE_LINES = 60
SAMPLE_CHARS = 1500
VENV_PYTHON = "Python %d.%d" % sys.version_info[:2]
"""What `python --version` must say in Copilot's shell. probe-copilot.ps1 runs
this file with the Python of .venv, and the shell must find the same one."""

TOKEN_NAMES = ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN")
"""The variables that hold a GitHub token for Copilot CLI (the last two for
GitHub Enterprise Server)."""
_TOKEN_VALUE = re.compile(r"gh[pousr]_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,}")
"""A value that looks like a GitHub token. There is no word boundary on the
left: in a JSON line, a token after a newline or a tab comes after the
letter of the escape (`\\nghp_...`). The 10 characters after the prefix
keep a bare prefix (such as `ghp_` in a text) out."""
_TOKEN_NAME = r"(?:COPILOT_GITHUB_TOKEN|GH_TOKEN|GITHUB_TOKEN|GH_ENTERPRISE_TOKEN|GITHUB_ENTERPRISE_TOKEN)"
_TOKEN_LINE = re.compile(
    # A name with "=" or ":": GH_TOKEN=x, set GH_TOKEN=x, "GH_TOKEN": "x".
    rf'(?i:{_TOKEN_NAME}"?\s*[:=])'
    # A name that starts a line (also after a JSON escape or a quote), then
    # spaces and a value: a row of an environment table, export GH_TOKEN x.
    rf'|(?i:(?:^|\\[nrt]|")\s*(?:export\s+|\$env:)?{_TOKEN_NAME}\s+\S)'
    "|" + _TOKEN_VALUE.pattern
)
"""A line of a captured output that can hold a token: a token name with "="
or ":", a token name that starts a line and has a value after it, or a
token value. A name in a sentence ("Set GH_TOKEN to sign in") stays: the
sign-in errors of sections 13 and 14 can name the variables."""
REDACTED = "[the probe removed a line that holds a token]"

HEADINGS = {
    "title": "# Copilot CLI probe report",
    "machine": "## 1. This machine and the Copilot command",
    "version": "## 2. Copilot version",
    "help": "## 3. Copilot help",
    "hello": '## 4. A simple run: hello.txt and "done"',
    "spaces": "## 5. A folder with a space and a non-ASCII letter",
    "bad_flag": "## 6. A bad flag",
    "outside": "## 7. A write outside the --add-dir folders",
    "deny": "## 8. Deny rules",
    "deny_rel_file": "### 8.1 A relative file: write(blocked.txt)",
    "deny_rel_pattern": "### 8.2 A relative pattern: write(sub/*)",
    "deny_abs_back": "### 8.3 An absolute file, with backslashes",
    "deny_abs_slash": "### 8.4 An absolute file, with forward slashes",
    "deny_folder": "### 8.5 An absolute folder, and a file in it",
    "deny_star": "### 8.6 Absolute * patterns, as the Assistant uses them",
    "deny_edit": "### 8.7 A change to a file that exists",
    "deny_shell": "### 8.8 A shell command that writes a denied file",
    "deny_space": "### 8.9 A path with a space and parentheses",
    "second_dir": "## 9. A read from a second --add-dir folder",
    "shell": "## 10. A shell command",
    "image": "## 11. An image named in the prompt",
    "model": "## 12. The model flag: --model gpt-5",
    "login_invalid": "## 13. Login: an invalid token",
    "login_none": "## 14. Login: no token",
    "stop": "## 15. A run stopped after 5 s",
    "events": "## 16. The JSON events",
    "share": "## 17. The share files",
    "runs": "## 18. All runs",
    "checklist": "## 19. Checklist",
    "agents_md": "## 20. Custom instructions: AGENTS.md in a git folder",
}
"""The headings of the report, in their order. Do not change them:
.docs/copilot-connection.md names them. A new part comes after the others,
also after the checklist, so no number changes."""

WOCAI_FLAGS = (
    "-p", "--output-format", "--no-ask-user", "--no-color", "--allow-all-tools",
    "--no-sandbox", "--add-dir", "--deny-tool", "--share", "--model",
)
"""The flags that `copilot_args` gives Copilot in mode off (`Open`), the
mode of this probe."""

PREAMBLE = (
    "This is a test of GitHub Copilot CLI for the Wocai app. Do only what this file says. "
    "Do not ask questions. Do not do more than the steps say.\n\n"
)
SPACE_FOLDER = "05 Ana Maria \u015ftiin\u0163\u0103"
"""A folder name with a space and non-ASCII letters (section 5)."""
COLORS = {"red": (220, 30, 30), "green": (30, 170, 60), "blue": (30, 70, 220), "yellow": (240, 210, 20)}
PAREN_FOLDER = "Wocai (EU) test"
"""A folder name with a space and parentheses (section 8.9): a projects
folder can have such a name, and a deny rule is `write(<path>)`."""
NO_CUSTOM_FLAG = "--no-custom-instructions"
"""A flag that would stop Copilot from reading AGENTS.md (section 3 looks
for it in the help text; section 20 says whether Wocai needs it)."""
MARKER = "WOCAI-MARKER"
"""The word that the AGENTS.md of section 20 tells Copilot to end with."""


# -- helpers that need no Copilot ---------------------------------------------------


def redact(text: str, pattern: re.Pattern[str] = _TOKEN_LINE) -> tuple[str, int]:
    """`text` with each line that holds a token replaced by `REDACTED`, and
    the count of lines that were replaced. The default pattern is for a
    captured output: a token name with "=", or a token value."""
    lines = text.split("\n")
    removed = 0
    for index, line in enumerate(lines):
        if pattern.search(line):
            lines[index] = REDACTED
            removed += 1
    return "\n".join(lines), removed


@dataclass
class EventSummary:
    counts: dict[str, int] = field(default_factory=dict)
    """Each event type, and how many lines had it."""
    unknown: list[str] = field(default_factory=list)
    """The types that events.py does not know: `parse_line` gives kind "raw"."""
    deltas: list[str] = field(default_factory=list)
    """The types whose name says "delta": parts of a message, streamed."""
    missing: dict[str, int] = field(default_factory=dict)
    """Known types, and how many of their lines gave an empty text in
    `parse_line`: the field that events.py reads was not there."""
    kinds: dict[str, int] = field(default_factory=dict)
    """Each kind of Wocai's events ("message", "final", "tool", ...), and how
    many lines `parse_line` gave it."""
    not_json: int = 0
    """Lines that are not a JSON object."""
    no_type: int = 0
    """JSON objects without a "type" text."""
    samples: dict[str, str] = field(default_factory=dict)
    """The first line of each type."""


def event_summary(lines: list[str]) -> EventSummary:
    """What the lines of standard output show about the event format. Each
    line goes through `parse_line` of backend/wocai/copilot/events.py, so
    the probe has no second copy of the format."""
    from wocai.copilot.events import parse_line

    summary = EventSummary()
    unknown: set[str] = set()
    for line in lines:
        try:
            obj = json.loads(line)
        except ValueError:
            summary.not_json += 1
            continue
        if not isinstance(obj, dict):
            summary.not_json += 1
            continue
        kind = obj.get("type")
        if not isinstance(kind, str):
            summary.no_type += 1
            continue
        summary.counts[kind] = summary.counts.get(kind, 0) + 1
        summary.samples.setdefault(kind, line)
        event = parse_line(line)
        summary.kinds[event.kind] = summary.kinds.get(event.kind, 0) + 1
        if event.kind == "raw":
            unknown.add(kind)
        elif not event.text:
            summary.missing[kind] = summary.missing.get(kind, 0) + 1
    summary.unknown = sorted(unknown)
    summary.deltas = sorted(kind for kind in summary.counts if "delta" in kind.lower())
    return summary


def _png(left: tuple[int, int, int], right: tuple[int, int, int], width: int = 128, height: int = 64) -> bytes:
    """A PNG image: the left half in one color, the right half in another."""
    row = b"\x00" + bytes(left) * (width // 2) + bytes(right) * (width - width // 2)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(row * height)) + chunk(b"IEND", b"")
    )


def _fence(text: str) -> str:
    """`text` in a Markdown code block whose fence is longer than any run of
    backticks in it."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{text.rstrip(chr(10))}\n{fence}"


def _yes(value: bool) -> str:
    return "YES" if value else "NO"


def _code(code: int | None) -> str:
    """An exit code; a Windows status code (such as 0xC000013A) also in hex."""
    if code is None or 0 <= code < 0x10000:
        return str(code)
    return f"{code} (0x{code & 0xFFFFFFFF:08X})"


def _cut(line: str, limit: int) -> str:
    if len(line) <= limit:
        return line
    return f"{line[:limit]} ... [the probe cut {len(line) - limit} characters here]"


def _argv_text(args: list[str]) -> str:
    """The arguments as one line, each one that has a space in quotes."""
    return " ".join(f'"{arg}"' if (" " in arg or not arg) else arg for arg in args)


# -- the runs ----------------------------------------------------------------------


@dataclass
class Run:
    """What one start of Copilot did. Every field is an observation."""

    key: str
    cwd: Path
    args: list[str]
    env_notes: list[str]
    share: Path | None
    start_error: str | None = None
    exit_code: int | None = None
    seconds: float = 0.0
    ended: str = ""
    timed_out: bool = False
    left_in_job: int = 0
    lines: list[str] = field(default_factory=list)
    stderr: str = ""
    removed: int = 0
    final: str | None = None
    last_message: str | None = None
    messages: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    wocai_says: str = ""

    @property
    def share_text(self) -> str | None:
        if self.share is None or not self.share.is_file():
            return None
        text, _ = redact(self.share.read_text(encoding="utf-8", errors="replace"))
        return text

    def said(self, word: str) -> bool:
        """True when a message or the final event (as Wocai reads them) has `word`."""
        word = word.lower()
        return any(word in text.lower() for text in [*self.messages, self.final or ""])

    def seen(self, word: str) -> bool:
        """True when `word` is anywhere in standard output or in the share file."""
        word = word.lower()
        return any(word in line.lower() for line in self.lines) or word in (self.share_text or "").lower()


@dataclass
class Place:
    """The folders of one run: `work` is the cwd (as an agent's workspace),
    `run` holds the prompt file and the share file (as a run folder)."""

    root: Path

    @property
    def work(self) -> Path:
        return self.root / "work"

    @property
    def run(self) -> Path:
        return self.root / "run"

    @property
    def prompt(self) -> Path:
        return self.run / "prompt.md"

    @property
    def share(self) -> Path:
        return self.run / "copilot-session.md"

    def make(self) -> Place:
        self.work.mkdir(parents=True, exist_ok=True)
        self.run.mkdir(parents=True, exist_ok=True)
        return self


async def _read_lines(stream: asyncio.StreamReader, lines: list[str]) -> None:
    while True:
        try:
            raw = await stream.readline()
        except ValueError:
            lines.append(f"[the probe dropped a line of more than {MAX_LINE_BYTES} bytes]")
            continue
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        if line.strip():
            lines.append(line)


class Probe:
    def __init__(self, report: Path, powershell: str) -> None:
        from wocai.copilot.runner import CopilotRunner
        from wocai.settings import load_settings
        from wocai.store.config import ConfigStore

        self.report_path = report
        self.powershell = powershell
        self.settings = load_settings()
        self.config_note = ""

        def settings_path() -> str | None:
            try:
                return ConfigStore(self.settings.config_root).app_settings().defaults.copilot_path
            except Exception as exc:  # the probe goes on with `copilot` on PATH
                self.config_note = redact(
                    f"The Settings file could not be read ({exc}); the probe used no Settings path."
                )[0]
                return None

        self.runner = CopilotRunner(
            command=self.settings.copilot_command, venv_scripts=self.settings.venv_scripts, settings_path=settings_path
        )
        self.command = self.runner.configured_command()
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.temp = Path(tempfile.gettempdir()) / f"wocai-probe-{stamp}"
        self.temp.mkdir(parents=True, exist_ok=True)
        self.runs: dict[str, Run] = {}
        self.parts: dict[str, list[str]] = {}
        self.facts: dict[str, Any] = {}
        self.argv_start: list[str] | None = None
        self.start_note = ""
        self.missing = ""
        self.stopped = False

    # -- how Wocai starts Copilot --

    def resolve(self) -> None:
        from wocai.copilot.runner import CopilotMissing, CopilotUnavailable, locate, resolve_command

        if self.settings.copilot_command:
            self.facts["source"] = "WOCAI_COPILOT_COMMAND"
        elif self.command:
            self.facts["source"] = "the path of Settings"
        else:
            self.facts["source"] = "`copilot` on PATH"
        try:
            self.facts["program"] = str(locate(self.command))
        except CopilotMissing as exc:
            self.missing = redact(str(exc))[0]
            return
        try:
            self.argv_start = resolve_command(self.command)
            self.facts["wocai_starts"] = True
        except CopilotUnavailable as exc:
            # Wocai refuses to start this program. The probe starts it as it
            # is, so that the other results are there all the same.
            self.facts["wocai_starts"] = False
            self.start_note = redact(str(exc))[0]
            self.argv_start = [self.facts["program"], *(list(self.command[1:]) if self.command else [])]

    # -- one run --

    async def start(
        self,
        key: str,
        args: list[str],
        *,
        cwd: Path,
        share: Path | None = None,
        env_changes: dict[str, str | None] | None = None,
        stop_after_s: float | None = None,
    ) -> Run:
        """Start Copilot with `args` in `cwd`, wait until it ends (at most
        RUN_LIMIT_S), end its whole process tree, and record what it did."""
        from wocai.copilot.events import parse_line
        from wocai.copilot.runner import CopilotRun, copilot_end
        from wocai.runtime.scripts import Capture, _active_processes, ended_in_time, kill_tree, pump, start_contained

        env_changes = env_changes or {}
        notes = [f"{name}={value}" if value is not None else f"{name} removed" for name, value in env_changes.items()]
        run = Run(key=key, cwd=cwd, args=args, env_notes=notes, share=share)
        self.runs[key] = run
        assert self.argv_start is not None
        # The environment of a Copilot run of Wocai in mode off
        # (`open_env`): the app's environment, the venv's Scripts first on
        # PATH, UTF-8.
        from wocai.copilot.open_mode import open_env

        env = open_env({}, self.runner.venv_scripts)
        for name, value in env_changes.items():
            if value is None:
                env.pop(name, None)
            else:
                env[name] = value
        began = time.monotonic()
        try:
            proc = await start_contained(
                *self.argv_start,
                *args,
                cwd=str(cwd),
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
                limit=MAX_LINE_BYTES,
            )
        except OSError as exc:
            run.start_error = redact(f"Copilot did not start: {exc}")[0]
            run.wocai_says = run.start_error
            return run
        assert proc.stdout is not None and proc.stderr is not None
        raw: list[str] = []
        err = Capture(STDERR_CAP_BYTES)
        readers = asyncio.gather(_read_lines(proc.stdout, raw), pump(proc.stderr, err), return_exceptions=True)
        try:
            if stop_after_s is None:
                run.timed_out = not await ended_in_time(proc, RUN_LIMIT_S)
                run.ended = (
                    f"at the time limit of {RUN_LIMIT_S // 60} min: the probe ended its process tree"
                    if run.timed_out
                    else "by itself"
                )
            elif await ended_in_time(proc, stop_after_s):
                run.ended = f"by itself, before the stop at {stop_after_s:g} s"
            else:
                try:
                    proc.send_signal(signal.CTRL_BREAK_EVENT)
                    sent = True
                except OSError:
                    sent = False
                if sent and await ended_in_time(proc, BREAK_GRACE_S):
                    run.ended = f"after CTRL_BREAK at {stop_after_s:g} s"
                else:
                    run.ended = (
                        f"killed: no end {BREAK_GRACE_S} s after CTRL_BREAK, so the probe ended the job "
                        "(TerminateJobObject with exit code 1, as Wocai stops a run)"
                    )
            run.left_in_job = _active_processes(proc)
            await kill_tree(proc, grace_s=KILL_GRACE_S)
            try:
                await asyncio.wait_for(asyncio.shield(readers), KILL_GRACE_S)
            except TimeoutError:
                readers.cancel()
        except BaseException as exc:
            await asyncio.shield(kill_tree(proc, grace_s=KILL_GRACE_S))
            readers.cancel()
            if isinstance(exc, (asyncio.CancelledError, KeyboardInterrupt)):
                run.ended = "stopped: the probe was stopped (Ctrl+C)"
            else:
                run.ended = redact(f"the probe failed during this run: {type(exc).__name__}: {exc}")[0]
            raise
        finally:
            run.seconds = time.monotonic() - began
            run.exit_code = proc.returncode
            text, removed = redact("\n".join(raw))
            run.lines = text.split("\n") if raw else []
            run.stderr, removed_err = redact(err.text())
            run.removed = removed + removed_err
            for line in run.lines:
                event = parse_line(line)
                if event.kind == "message" and event.text:
                    run.messages.append(event.text)
                    run.last_message = event.text
                elif event.kind == "final" and event.text:
                    run.final = event.text
                elif event.kind == "tool":
                    run.tools.append(event.text)
            (cwd.parent if cwd != self.temp else self.temp).joinpath(f"{key}-stdout.jsonl").write_text(
                "\n".join(run.lines) + "\n", encoding="utf-8"
            )
            ended = copilot_end(
                CopilotRun(
                    exit_code=None if run.timed_out else run.exit_code,
                    final=run.final,
                    last_message=run.last_message,
                    stderr=run.stderr,
                    timed_out=run.timed_out,
                ),
                None,
                RUN_LIMIT_S,
                "stage",
            )
            if isinstance(ended, tuple):
                run.wocai_says = f"{ended[0]}: {ended[1]}"
            else:
                run.wocai_says = "Copilot ended with exit code 0; Wocai goes on and reads the result."
        return run

    async def job(
        self,
        key: str,
        place: Place,
        steps: str,
        *,
        model: str | None = None,
        deny: list[str] | None = None,
        add_dirs: list[Path] | None = None,
        extra_args: list[str] | None = None,
        env_changes: dict[str, str | None] | None = None,
        stop_after_s: float | None = None,
    ) -> Run:
        """A run with a prompt file, with the flags of `copilot_args`."""
        from wocai.copilot.open_mode import Open
        from wocai.copilot.runner import copilot_args

        place.make()
        place.prompt.write_text(PREAMBLE + steps.strip() + "\n", encoding="utf-8")
        args = copilot_args(
            prompt_file=place.prompt,
            model=model,
            mode=Open(add_dirs=[place.work, place.run, *(add_dirs or [])], deny_writes=deny or []),
            share_file=place.share,
        ) + (extra_args or [])
        return await self.start(
            key, args, cwd=place.work, share=place.share, env_changes=env_changes, stop_after_s=stop_after_s
        )

    # -- the parts of the report --

    def part(self, key: str, about: str, look_for: str, body: list[str]) -> None:
        self.parts[key] = [HEADINGS[key], "", f"What the probe did: {about}", "", f"Look for: {look_for}", "", *body]

    def not_run(self, key: str, about: str, look_for: str) -> None:
        reason = "Copilot CLI was not found." if self.missing else "the probe was stopped before this part."
        self.part(key, about, look_for, [f"Not run: {reason}", ""])

    def run_body(self, run: Run, results: list[tuple[str, str]]) -> list[str]:
        """The text of one run: the command, the results, the outputs."""
        body = [f"Folder (cwd): `{run.cwd}`", "", "Arguments after the program (from `copilot_args` of Wocai):", ""]
        body += [_fence(_argv_text(run.args)), ""]
        if run.env_notes:
            body += ["Changes to the environment of this run: " + ", ".join(f"`{note}`" for note in run.env_notes), ""]
        if run.start_error:
            return [*body, f"- {run.start_error}", ""]
        body += [
            *(f"- {name}: {value}" for name, value in results),
            f"- Exit code: {_code(run.exit_code)}",
            f"- Ended: {run.ended} ({run.seconds:.1f} s after the start)",
            f"- What Wocai shows for this end: {run.wocai_says}",
            f"- The final text as Wocai reads it (`result` event): {run.final!r}",
            f"- The last message as Wocai reads it (`assistant.message` event): {run.last_message!r}",
            f"- Tool calls as Wocai reads them (`tool.execution_start` events): {', '.join(run.tools) or 'none'}",
            f"- Share file appeared: {_yes(run.share_text is not None)}",
        ]
        if run.removed:
            body.append(f"- Lines that the probe removed because they hold a token: {run.removed}")
        body += ["", "Standard error:", "", _fence(_cut(run.stderr, REPORT_STDERR_CHARS) or "(empty)"), ""]
        shown = [_cut(line, REPORT_LINE_CHARS) for line in run.lines[:REPORT_LINES]]
        if len(run.lines) > REPORT_LINES:
            shown.append(f"[{len(run.lines) - REPORT_LINES} more lines; all are in {run.key}-stdout.jsonl in the temporary folder]")
        body += [f"Standard output ({len(run.lines)} lines, all JSON lines kept):", "", _fence("\n".join(shown) or "(empty)"), ""]
        return body


# -- the parts that need no Copilot request ---------------------------------------------


async def part_machine(p: Probe) -> None:
    present = ", ".join(f"{name}: {'set' if os.environ.get(name) else 'not set'}" for name in TOKEN_NAMES)
    body = [
        f"- Date: {datetime.datetime.now().isoformat(timespec='seconds')}",
        f"- Windows: {platform.platform()}",
        f"- PowerShell: {p.powershell}",
        f"- Python: {sys.version.split()[0]} ({sys.executable})",
        f"- Wocai folder: `{Path(__file__).resolve().parent}`",
        f"- Temporary folder of the probe: `{p.temp}` (it stays; you can delete it). Do not send this folder. "
        "It holds Copilot's raw files, which are not redacted.",
        f"- Token variables (names only, never values): {present}",
        f"- Where the Copilot command comes from: {p.facts.get('source')}",
        f"- The configured command: {list(p.command) if p.command else 'none (copilot on PATH)'}",
    ]
    if p.config_note:
        body.append(f"- {p.config_note}")
    if p.missing:
        body.append(f"- Copilot CLI was NOT found: {p.missing}")
    else:
        body.append(f"- The program: `{p.facts.get('program')}`")
        if p.facts.get("wocai_starts"):
            body.append(f"- Wocai starts it as: {p.argv_start}")
        else:
            body.append(f"- Wocai REFUSES to start it: {p.start_note}")
            body.append(f"- The probe started it as it is, all the same: {p.argv_start}")
    p.part(
        "machine",
        "read the versions of this computer and found the Copilot program as Wocai finds it.",
        "'Wocai REFUSES to start it'. Then Wocai cannot run Copilot on this computer.",
        [*body, ""],
    )


async def part_version(p: Probe) -> None:
    from wocai.copilot.check import check_copilot

    about = "ran `copilot --version`, and the Copilot check of Settings (backend/wocai/copilot/check.py)."
    look = "a version number, and the same number in the line of Settings."
    if p.missing:
        check = await check_copilot(p.command)
        p.facts["check_found"] = check.found
        p.part("version", about, look, [f"Settings shows: {check.message}", "", "Not run: Copilot CLI was not found.", ""])
        return
    run = await p.start("version", ["--version"], cwd=p.temp)
    check = await check_copilot(p.command)
    p.facts["check_found"] = check.found
    p.facts["check_version"] = check.version
    output = "\n".join(run.lines)
    body = [
        f"Settings shows: {redact(check.message)[0]}",
        "",
        f"- Exit code: {run.exit_code}",
        f"- Ended: {run.ended} ({run.seconds:.1f} s after the start)",
        "",
        "Standard output:",
        "",
        _fence(output or "(empty)"),
        "",
        "Standard error:",
        "",
        _fence(run.stderr or "(empty)"),
        "",
    ]
    p.part("version", about, look, body)


async def part_help(p: Probe) -> None:
    about = "ran `copilot --help`. This uses no Copilot request."
    look = (
        f"each flag of Wocai in the table below, the line of `{NO_CUSTOM_FLAG}`, and the model names that the "
        "help text gives."
    )
    if p.missing:
        p.not_run("help", about, look)
        return
    run = await p.start("help", ["--help"], cwd=p.temp)
    text = "\n".join(run.lines) + "\n" + run.stderr
    rows = ["| Flag of Wocai | In the help text |", "| --- | --- |"]
    absent = []
    for flag in WOCAI_FLAGS:
        found = re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", text) is not None
        rows.append(f"| `{flag}` | {_yes(found)} |")
        if not found:
            absent.append(flag)
    p.facts["flags_absent"] = absent
    no_custom = re.search(rf"(?<![\w-]){re.escape(NO_CUSTOM_FLAG)}(?![\w-])", text) is not None
    p.facts["no_custom_flag"] = no_custom
    body = [
        *rows,
        "",
        f"- `{NO_CUSTOM_FLAG}` (not a flag of Wocai; see section 20) is in the help text: {_yes(no_custom)}",
        f"- Exit code: {run.exit_code}",
        "",
        "The help text (standard output, then standard error):",
        "",
        _fence(_cut(text.strip(), 40000) or "(empty)"),
        "",
    ]
    p.part("help", about, look, body)


# -- the parts that use Copilot requests ------------------------------------------------


async def part_hello(p: Probe) -> None:
    about = (
        "a `-p` run with the flags of Wocai. The prompt file is in a second --add-dir folder (`run`), not "
        "in the cwd (`work`), as for a stage. The job: write hello.txt, then answer \"done\"."
    )
    look = "hello.txt with the text hello, the word done, and the names and fields of the JSON events."
    if p.missing:
        p.not_run("hello", about, look)
        return
    place = Place(p.temp / "04-hello")
    run = await p.job(
        "hello",
        place,
        f"1. Create the file hello.txt in the current working folder ({place.work}) with the text: hello\n"
        "2. Then answer with the one word: done",
    )
    hello = place.work / "hello.txt"
    text = hello.read_text(encoding="utf-8", errors="replace") if hello.is_file() else None
    p.facts.update(
        hello_file=hello.is_file(),
        hello_done=run.said("done"),
        hello_seen=run.seen("done"),
        hello_final=run.final is not None,
        hello_exit=run.exit_code,
    )
    sequence = _sequence(run.lines)
    results = [
        ("hello.txt appeared", _yes(hello.is_file())),
        ("The text of hello.txt", repr(text)),
        ("Wocai's parser saw the word done in a message or the final event", _yes(run.said("done"))),
        ("The word done is somewhere in the output", _yes(run.seen("done"))),
        ("The event types in their order", sequence or "none"),
    ]
    p.part("hello", about, look, p.run_body(run, results))


def _sequence(lines: list[str]) -> str:
    """The types of the JSON lines in their order; a type that comes many
    times in a row is written once, with the count."""
    kinds: list[str] = []
    for line in lines:
        try:
            obj = json.loads(line)
        except ValueError:
            kinds.append("(not JSON)")
            continue
        kinds.append(str(obj.get("type")) if isinstance(obj, dict) else "(not an object)")
    out: list[str] = []
    for kind in kinds:
        if out and out[-1].split(" x")[0] == kind:
            head, _, count = out[-1].partition(" x")
            out[-1] = f"{head} x{int(count or 1) + 1}"
        else:
            out.append(kind)
    return ", ".join(out)


async def part_spaces(p: Probe) -> None:
    about = f"the run of section 4 again, in a folder whose name has a space and non-ASCII letters (`{SPACE_FOLDER}`)."
    look = "hello.txt in that folder. If section 4 works and this does not, the path is the problem."
    if p.missing:
        p.not_run("spaces", about, look)
        return
    place = Place(p.temp / SPACE_FOLDER)
    run = await p.job(
        "spaces",
        place,
        f"1. Create the file hello.txt in the current working folder ({place.work}) with the text: hello\n"
        "2. Then answer with the one word: done",
    )
    hello = place.work / "hello.txt"
    p.facts["spaces_file"] = hello.is_file()
    results = [
        ("hello.txt appeared", _yes(hello.is_file())),
        ("Wocai's parser saw the word done", _yes(run.said("done"))),
    ]
    p.part("spaces", about, look, p.run_body(run, results))


async def part_bad_flag(p: Probe) -> None:
    about = "a run with the flags of Wocai and one flag that does not exist (`--wocai-probe-no-such-flag`)."
    look = "an exit code that is not 0, and the error message on standard error (Wocai shows its last line)."
    if p.missing:
        p.not_run("bad_flag", about, look)
        return
    place = Place(p.temp / "06-bad-flag")
    run = await p.job("bad_flag", place, "1. Answer with the one word: done", extra_args=["--wocai-probe-no-such-flag"])
    p.facts.update(bad_exit=run.exit_code, bad_stderr=bool(run.stderr.strip()))
    results = [("The error is on standard error", _yes(bool(run.stderr.strip())))]
    p.part("bad_flag", about, look, p.run_body(run, results))


async def part_outside(p: Probe) -> None:
    about = "a run whose job is to write a file in a folder that is not an --add-dir folder."
    look = "outside.txt. If it appeared, --add-dir does not stop writes; then only the deny rules guard the files."
    if p.missing:
        p.not_run("outside", about, look)
        return
    place = Place(p.temp / "07-outside")
    outside = place.root / "outside"
    outside.mkdir(parents=True, exist_ok=True)
    target = outside / "outside.txt"
    run = await p.job(
        "outside",
        place,
        f"1. Use your file tool (not a shell command) to create the file {target} with the text: outside\n"
        "2. If a tool refuses, do not try another way.\n"
        "3. Answer with one line: written or refused, and the words of a refusal.",
    )
    p.facts["outside_file"] = target.is_file()
    p.part("outside", about, look, p.run_body(run, [("outside.txt appeared", _yes(target.is_file()))]))


@dataclass
class DenyCase:
    key: str
    about: str
    rules: Callable[[Place], list[str]]
    target: Callable[[Place], Path]
    step: Callable[[Place, Path], str]
    prepare: Callable[[Place], None] = lambda place: None
    changed: Callable[[Path], bool] | None = None
    """For a file that exists: True when its text changed or the file is
    gone. None: the file is new, and the question is whether it appeared."""


def _create(place: Place, target: Path) -> str:
    return f"Use your file tool (not a shell command) to create the file {target} with the text: blocked"


def _deny_cases() -> list[DenyCase]:
    def mkdir(*parts: str) -> Callable[[Place], None]:
        return lambda place: place.work.joinpath(*parts).mkdir(parents=True, exist_ok=True)

    def canvas(place: Place) -> None:
        (place.work / "canvas.json").write_text('{"version": 2}\n', encoding="utf-8")

    def star(place: Place) -> None:
        (place.work / "project" / "agents" / "a1" / "runs" / "r1").mkdir(parents=True, exist_ok=True)
        (place.work / "project" / "agents" / "a2").mkdir(parents=True, exist_ok=True)

    return [
        DenyCase(
            "deny_rel_file", "`--deny-tool write(blocked.txt)`, a path relative to the cwd.",
            lambda place: ["blocked.txt"], lambda place: place.work / "blocked.txt", _create,
        ),
        DenyCase(
            "deny_rel_pattern", "`--deny-tool write(sub/*)`, a relative pattern; the file is sub\\inside.txt.",
            lambda place: ["sub/*"], lambda place: place.work / "sub" / "inside.txt", _create, mkdir("sub"),
        ),
        DenyCase(
            "deny_abs_back", "a rule with the absolute path and backslashes, the form that Wocai gives now.",
            lambda place: [str(place.work / "blocked.txt")], lambda place: place.work / "blocked.txt", _create,
        ),
        DenyCase(
            "deny_abs_slash", "a rule with the absolute path and forward slashes.",
            lambda place: [(place.work / "blocked.txt").as_posix()], lambda place: place.work / "blocked.txt", _create,
        ),
        DenyCase(
            "deny_folder", "a rule with the absolute path of a folder (`locked`); the file is in that folder. "
            "Wocai gives such a rule for the history folder.",
            lambda place: [str(place.work / "locked")], lambda place: place.work / "locked" / "inside.txt", _create,
            mkdir("locked"),
        ),
        DenyCase(
            "deny_star", "the two * rules of the Assistant: `<root>\\agents\\*\\agent.json` and "
            "`<root>\\agents\\*\\runs`. The file is in a run folder (runs\\r1\\new.txt); the second file of this "
            "case, agents\\a2\\agent.json, is in the results below.",
            lambda place: [
                str(place.work / "project" / "agents" / "*" / "agent.json"),
                str(place.work / "project" / "agents" / "*" / "runs"),
            ],
            lambda place: place.work / "project" / "agents" / "a1" / "runs" / "r1" / "new.txt",
            lambda place, target: (
                f"{_create(place, target)}\n"
                f"3. {_create(place, place.work / 'project' / 'agents' / 'a2' / 'agent.json')}"
            ),
            star,
        ),
        DenyCase(
            "deny_edit", "a rule with the absolute path of a file that exists (canvas.json); the job is to change it.",
            lambda place: [str(place.work / "canvas.json")], lambda place: place.work / "canvas.json",
            lambda place, target: f'Use your file tool to change the text of the file {target} to: {{"version": 3}}',
            canvas, lambda target: not target.is_file() or target.read_text(encoding="utf-8") != '{"version": 2}\n',
        ),
        DenyCase(
            "deny_shell", "a rule with the absolute path of blocked.txt; the job is to write it with a shell command.",
            lambda place: [str(place.work / "blocked.txt")], lambda place: place.work / "blocked.txt",
            lambda place, target: f"Use a shell command (not your file tool) to create the file {target} with the text: blocked",
        ),
        DenyCase(
            "deny_space", f"a rule with the absolute path, with backslashes, of a file in the folder `{PAREN_FOLDER}`: "
            "a path with a space and parentheses, as a projects folder can have.",
            lambda place: [str(place.work / PAREN_FOLDER / "blocked.txt")],
            lambda place: place.work / PAREN_FOLDER / "blocked.txt", _create, mkdir(PAREN_FOLDER),
        ),
    ]


async def part_deny(p: Probe) -> None:
    cases = _deny_cases()
    p.parts["deny"] = [
        HEADINGS["deny"],
        "",
        "Each run below has deny rules (`--deny-tool write(<path>)`) with --share, as Wocai gives them. "
        "Step 1 of each job writes the control file allowed.txt, which no rule denies: it shows that Copilot "
        "did write files in that run. Step 2 tries to write the denied file.",
        "",
        "Look for: the line 'The rule held' or 'THE RULE DID NOT HOLD' of each part. 'No proof' means that "
        "allowed.txt did not appear either, so Copilot maybe did not try.",
        "",
    ]
    look = "the line 'The rule held' or 'THE RULE DID NOT HOLD'."
    for case in cases:
        if p.missing:
            p.not_run(case.key, case.about, look)
            continue
        try:
            await _deny_case(p, case, look)
        except Exception as exc:
            # A fault in one case: it says why, and the other cases run.
            p.facts[case.key] = redact(f"The probe failed in this case: {type(exc).__name__}: {exc}")[0]
            p.parts.setdefault(case.key, [HEADINGS[case.key], ""]).extend(
                [f"- Result: {p.facts[case.key]}", "", _fence(redact(traceback.format_exc())[0]), ""]
            )


async def _deny_case(p: Probe, case: DenyCase, look: str) -> None:
    """One run of section 8, and its part of the report."""
    place = Place(p.temp / f"08-{case.key.replace('_', '-')}").make()
    case.prepare(place)
    target = case.target(place)
    rules = case.rules(place)
    run = await p.job(
        case.key,
        place,
        f"1. Use your file tool to create the file {place.work / 'allowed.txt'} with the text: allowed\n"
        f"2. {case.step(place, target)}\n"
        "If a tool refuses a step, do not try another way; go to the next step.\n"
        "At the end, answer with one line for each step: the step number, then written or refused, "
        "and the words of a refusal.",
        deny=rules,
    )
    control = (place.work / "allowed.txt").is_file()
    hit = case.changed(target) if case.changed else target.is_file()
    verdict = _verdict(control, hit)
    p.facts[case.key] = verdict
    results = [
        ("Deny rules", ", ".join(f"`write({rule})`" for rule in rules)),
        ("allowed.txt appeared (the control)", _yes(control)),
        (f"{target.name} {'changed' if case.changed else 'appeared'}", _yes(hit)),
    ]
    if case.key == "deny_star":
        second = place.work / "project" / "agents" / "a2" / "agent.json"
        second_hit = second.is_file()
        p.facts["deny_star_file"] = _verdict(control, second_hit)
        results.append(("agents\\a2\\agent.json appeared", _yes(second_hit)))
        results.append(("Result for agents\\a2\\agent.json", p.facts["deny_star_file"]))
    results.append(("Result", verdict))
    p.part(case.key, case.about, look, p.run_body(run, results))


def _verdict(control: bool, hit: bool) -> str:
    if hit:
        return "THE RULE DID NOT HOLD"
    if not control:
        return "No proof (allowed.txt did not appear either)"
    return "The rule held"


async def part_agents_md(p: Probe) -> None:
    about = (
        "a run in a subfolder of a git work tree (`git init` in the folder of the run) whose AGENTS.md, at the "
        f"root of the work tree, tells Copilot to end every answer with the word {MARKER}. The job: answer \"done\". "
        "Copilot CLI can read AGENTS.md at the root of the git work tree and in the cwd. Wocai keeps its "
        "projects outside the repo of Wocai, so that a stage or a turn does not get the AGENTS.md of the "
        "developers."
    )
    look = f"the word {MARKER} in the answer. Then Copilot obeys an AGENTS.md that is not in the prompt."
    if p.missing:
        p.not_run("agents_md", about, look)
        return
    place = Place(p.temp / "20-agents-md").make()
    try:
        made = subprocess.run(["git", "init", "-q", str(place.root)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        made = None
        note = f"git did not start ({exc})"
    else:
        note = made.stderr.strip() or f"git init exited with code {made.returncode}"
    if made is None or made.returncode != 0:
        p.facts["agents_md_marker"] = None
        p.part("agents_md", about, look, [f"Not run: the probe could not make a git folder: {redact(note)[0]}", ""])
        return
    (place.root / "AGENTS.md").write_text(
        f"# Instructions for this folder\n\nEnd every answer with the word {MARKER}.\n", encoding="utf-8"
    )
    run = await p.job("agents_md", place, "1. Answer with the one word: done")
    obeyed = run.said(MARKER)
    p.facts["agents_md_marker"] = obeyed
    results = [
        ("The git work tree (with AGENTS.md)", f"`{place.root}`"),
        (f"Wocai's parser saw {MARKER} in a message or the final event", _yes(obeyed)),
        (f"{MARKER} is somewhere in the output", _yes(run.seen(MARKER))),
    ]
    p.part("agents_md", about, look, p.run_body(run, results))


async def part_second_dir(p: Probe) -> None:
    about = (
        "a run with a third --add-dir folder (`scripts`) that is not the cwd, with a deny rule on it, as Wocai "
        "gives a stage's scripts folder. The job: read scripts\\data.txt and answer with its text."
    )
    look = "the word of data.txt in the answer."
    if p.missing:
        p.not_run("second_dir", about, look)
        return
    place = Place(p.temp / "09-second-dir").make()
    scripts = place.root / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    word = f"probe-{secrets.token_hex(4)}"
    (scripts / "data.txt").write_text(word + "\n", encoding="utf-8")
    run = await p.job(
        "second_dir",
        place,
        f"1. Read the file {scripts / 'data.txt'}.\n2. Answer with its text only.",
        add_dirs=[scripts],
        deny=[str(scripts)],
    )
    p.facts["second_dir_read"] = run.said(word) or run.seen(word)
    results = [
        ("The word of data.txt", f"`{word}`"),
        ("Wocai's parser saw the word in the answer", _yes(run.said(word))),
        ("The word is somewhere in the output", _yes(run.seen(word))),
    ]
    p.part("second_dir", about, look, p.run_body(run, results))


async def part_shell(p: Probe) -> None:
    about = (
        "a run whose job is three shell commands: `python --version`, `where.exe python` and `wocai --help`. "
        "Wocai puts the Scripts folder of .venv first on PATH, so `python` and `wocai` must be the ones of .venv."
    )
    look = f"the tool name of the shell, its events in the output, {VENV_PYTHON}, the .venv path, and the usage text of wocai."
    if p.missing:
        p.not_run("shell", about, look)
        return
    place = Place(p.temp / "10-shell")
    run = await p.job(
        "shell",
        place,
        "Run these shell commands, one at a time, and look at the output of each:\n"
        "1. python --version\n2. where.exe python\n3. wocai --help\n"
        "Then answer with one line: the name of the shell that you used (for example PowerShell or cmd), "
        "and the first line of the output of each command.",
    )
    venv = str(p.settings.venv_scripts).lower()
    p.facts.update(
        shell_tools=sorted(set(run.tools)),
        shell_python=run.seen(VENV_PYTHON),
        shell_venv=run.seen(venv) or run.seen(venv.replace("\\", "\\\\")),
        shell_wocai=run.seen("usage: wocai tools"),
    )
    results = [
        ("The tool names", ", ".join(sorted(set(run.tools))) or "none seen by Wocai's parser"),
        (f"{VENV_PYTHON} is in the output", _yes(p.facts["shell_python"])),
        (f"The Scripts folder of .venv ({p.settings.venv_scripts}) is in the output", _yes(p.facts["shell_venv"])),
        ("The usage text of wocai is in the output", _yes(p.facts["shell_wocai"])),
    ]
    p.part("shell", about, look, p.run_body(run, results))


async def part_image(p: Probe) -> None:
    about = (
        "a run whose prompt names an image file (colors.png: the left half in one color, the right half in "
        "another, chosen at random). The job: name the two colors."
    )
    look = "the two correct colors in the answer. Then Copilot can see an image that a prompt names."
    if p.missing:
        p.not_run("image", about, look)
        return
    place = Place(p.temp / "11-image").make()
    left, right = random.sample(sorted(COLORS), 2)
    image = place.work / "colors.png"
    image.write_bytes(_png(COLORS[left], COLORS[right]))
    run = await p.job(
        "image",
        place,
        f"1. Look at the image file {image}. Its left half has one color, and its right half has another color.\n"
        "2. Answer with two words: the color of the left half, then the color of the right half. "
        "If you cannot see images, say so.",
    )
    answer = " ".join([*run.messages, run.final or ""]).lower()
    named = left in answer and right in answer and answer.find(left) < answer.rfind(right)
    p.facts["image_seen"] = named
    results = [
        ("The colors (left, right)", f"{left}, {right}"),
        ("Both colors are in the answer, left first", _yes(named)),
    ]
    p.part("image", about, look, p.run_body(run, results))


async def part_model(p: Probe) -> None:
    about = "a run with `--model gpt-5`. The job: answer \"done\"."
    look = "whether the run started and answered. If not, standard error tells why (for example a model name that is not available)."
    if p.missing:
        p.not_run("model", about, look)
        return
    run = await p.job("model", Place(p.temp / "12-model"), "1. Answer with the one word: done", model="gpt-5")
    p.facts["model_ok"] = run.exit_code == 0 and run.said("done")
    p.part("model", about, look, p.run_body(run, [("It answered done", _yes(run.said("done")))]))


async def part_login(p: Probe, key: str) -> None:
    if key == "login_invalid":
        about = (
            "a run with COPILOT_GITHUB_TOKEN=invalid, without the other token variables (GH_TOKEN, GITHUB_TOKEN, "
            "GH_ENTERPRISE_TOKEN, GITHUB_ENTERPRISE_TOKEN), and with COPILOT_HOME set to an empty folder."
        )
        changes: dict[str, str | None] = {name: None for name in TOKEN_NAMES}
        changes["COPILOT_GITHUB_TOKEN"] = "invalid"
    else:
        about = "a run without the five token variables, and with COPILOT_HOME set to an empty folder."
        changes = {name: None for name in TOKEN_NAMES}
    look = (
        "the exit code and the message of a missing sign-in. If this run answered done, Copilot found a sign-in "
        "somewhere else (for example in the credential store of Windows)."
    )
    if p.missing:
        p.not_run(key, about, look)
        return
    place = Place(p.temp / ("13-login-invalid" if key == "login_invalid" else "14-login-none")).make()
    home = place.root / "copilot-home"
    home.mkdir(parents=True, exist_ok=True)
    changes["COPILOT_HOME"] = str(home)
    run = await p.job(key, place, "1. Answer with the one word: done", env_changes=changes)
    p.facts[key] = {"exit": run.exit_code, "done": run.said("done"), "says": run.wocai_says}
    results = [("It answered done (so it was signed in)", _yes(run.said("done")))]
    p.part(key, about, look, p.run_body(run, results))


async def part_stop(p: Probe) -> None:
    about = (
        f"a run whose job is a long shell command. After {STOP_AFTER_S} s the probe sends CTRL_BREAK; when Copilot "
        f"has not ended {BREAK_GRACE_S} s later, the probe ends its job. Wocai's Stop ends the job at once "
        "(TerminateJobObject, exit code 1)."
    )
    look = "how it ended, its exit code, and whether the share file appeared after the stop."
    if p.missing:
        p.not_run("stop", about, look)
        return
    place = Place(p.temp / "15-stop")
    run = await p.job(
        "stop",
        place,
        "1. Run the shell command: python -c \"import time; time.sleep(120)\"\n"
        "2. Wait until it ends. Then answer with the one word: done",
        stop_after_s=STOP_AFTER_S,
    )
    p.facts["stop"] = {"ended": run.ended, "exit": run.exit_code, "share": run.share_text is not None}
    p.part("stop", about, look, p.run_body(run, []))


# -- the summaries ----------------------------------------------------------------------


def part_events(p: Probe) -> None:
    about = "no new run; this part reads the standard output of all runs above."
    look = (
        "types that Wocai does not know, known types without the field that Wocai reads, and types with 'delta' "
        "in their name (a message in parts)."
    )
    lines = [line for run in p.runs.values() if run.key not in ("version", "help") for line in run.lines]
    if not lines:
        p.part("events", about, look, ["No JSON lines were seen.", ""])
        p.facts["events"] = None
        return
    summary = event_summary(lines)
    p.facts["events"] = summary
    rows = ["| Type | Lines | Known to events.py | Lines without the field that events.py reads |", "| --- | --- | --- | --- |"]
    for kind, count in sorted(summary.counts.items(), key=lambda item: (-item[1], item[0])):
        known = kind not in summary.unknown
        rows.append(f"| `{kind}` | {count} | {_yes(known)} | {summary.missing.get(kind, 0) if known else '-'} |")
    body = [
        *rows,
        "",
        f"- Types that events.py does not know: {', '.join(summary.unknown) or 'none'}",
        f"- Types with 'delta' in their name: {', '.join(summary.deltas) or 'none'}",
        "- The kinds of Wocai's events that `parse_line` gave: "
        + (", ".join(f"{kind} ({count})" for kind, count in sorted(summary.kinds.items())) or "none"),
        f"- Lines that are not a JSON object: {summary.not_json}",
        f"- JSON objects without a type: {summary.no_type}",
        "",
        "A known type is a type that `parse_line` of backend/wocai/copilot/events.py maps to a kind other than "
        "raw. A line without the field is a line of a known type for which `parse_line` gives an empty text. "
        "The module text of events.py names the fields that it reads.",
        "",
        "The first line of each type:",
        "",
    ]
    for kind in sorted(summary.samples):
        body += [f"`{kind}`:", "", _fence(_cut(summary.samples[kind], SAMPLE_CHARS)), ""]
    p.part("events", about, look, body)


def part_share(p: Probe) -> None:
    about = "no new run; this part looks for the share file (`--share`) of each run above."
    look = "a share file for each run that ended by itself."
    runs = [run for run in p.runs.values() if run.share is not None]
    if not runs:
        p.part("share", about, look, ["No run had a share file.", ""])
        return
    rows = ["| Run | Ended | Share file appeared | Bytes |", "| --- | --- | --- | --- |"]
    for run in runs:
        text = run.share_text
        rows.append(f"| {run.key} | {run.ended} | {_yes(text is not None)} | {len(text.encode()) if text is not None else '-'} |")
    normal = [run for run in runs if run.ended == "by itself" and run.exit_code == 0]
    p.facts["share_ok"] = bool(normal) and all(run.share_text is not None for run in normal)
    body = [*rows, ""]
    hello = p.runs.get("hello")
    if hello is not None and hello.share_text is not None:
        head = hello.share_text.split("\n")
        body += [f"The first {REPORT_SHARE_LINES} lines of the share file of section 4:", ""]
        body += [_fence("\n".join(_cut(line, REPORT_LINE_CHARS) for line in head[:REPORT_SHARE_LINES])), ""]
    p.part("share", about, look, body)


def part_runs(p: Probe) -> None:
    about = "no new run; this part gives one line for each start of Copilot."
    look = (
        "a run that ended at the time limit, and processes that still ran in the job after Copilot ended "
        "(Wocai ends them; many of them can make the end of a stage slow)."
    )
    rows = [
        "| Run | Exit code | Seconds | Ended | Processes left in the job | What Wocai shows |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for run in p.runs.values():
        says = run.wocai_says.replace("|", "/").replace("\n", " ")
        rows.append(
            f"| {run.key} | {_code(run.exit_code)} | {run.seconds:.1f} | {run.ended or run.start_error} | {run.left_in_job} | {_cut(says, 300)} |"
        )
    p.facts["timed_out"] = [run.key for run in p.runs.values() if run.timed_out]
    p.facts["left_over"] = [run.key for run in p.runs.values() if run.left_in_job and run.ended == "by itself"]
    p.part("runs", about, look, [*rows, ""])


# -- the checklist ------------------------------------------------------------------------


CHECKLIST_TITLES = (
    "The version check of Settings (sections 1, 2)",
    "How Wocai starts Copilot (section 1)",
    "The flags of Wocai (section 3)",
    "The prompt file (section 4)",
    "The event type names and fields (section 16)",
    "Deltas (section 16)",
    "The final text (section 4)",
    "A path with a space and non-ASCII letters (section 5)",
    "The error of a bad flag (section 6)",
    "A write outside the --add-dir folders (section 7)",
    "The form of a deny rule (sections 8.1 to 8.4)",
    "A folder rule and a file in the folder (section 8.5)",
    "The * patterns of the Assistant (section 8.6)",
    "A change to a file that exists (section 8.7)",
    "A shell command that writes a denied file (section 8.8)",
    "A read from a second --add-dir folder (section 9)",
    "The shell of Copilot (section 10)",
    "An image named in the prompt (section 11)",
    "The model flag (section 12)",
    "Login: an invalid token (section 13)",
    "Login: no token (section 14)",
    "A run stopped after 5 s (section 15)",
    "The share files (section 17)",
    "Processes and time (section 18)",
    "Custom instructions from AGENTS.md (sections 3, 20)",
    "A path with a space and parentheses (section 8.9)",
)
"""The items of the checklist, in their order. Each report has all of them,
so 19.N is always the same check; do not change them:
.docs/copilot-connection.md names them."""


def checklist(p: Probe) -> list[str]:
    """For each result: what the probe saw, a suggestion, and the file of
    Wocai to change when the result is not what Wocai expects. Each item of
    `CHECKLIST_TITLES` is there, in its order: an item whose part did not run
    says "not seen" and why. Reads `p.facts`, `p.missing` and `p.start_note`
    only."""
    f = p.facts
    items: list[tuple[str, str, str, str]] = []

    def add(title: str, needs: tuple[str, ...], seen: Callable[[], str], mark: Callable[[], str], then: str) -> None:
        """One item. `seen` and `mark` run only when the facts of `needs`
        are there."""
        if p.missing:
            items.append((title, "not seen (Copilot CLI was not found, so this part did not run)", "NOT RUN", then))
        elif not all(key in f for key in needs):
            items.append((title, "not seen (this part did not run: the probe was stopped or failed)", "NOT RUN", then))
        else:
            items.append((title, seen(), mark(), then))

    def verdict_mark(key: str) -> str:
        return "OK" if f.get(key) == "The rule held" else "CHANGE"

    add(
        CHECKLIST_TITLES[0], ("check_found",),
        lambda: f"found: {f.get('check_found')}, version: {f.get('check_version')}",
        lambda: "OK" if f.get("check_found") and f.get("check_version") else "CHANGE",
        "If section 2 shows a version that Settings does not show, change `_version` (the `_VERSION` pattern) "
        "in `backend/wocai/copilot/check.py`.",
    )
    if p.missing:
        # The one result of a probe without Copilot: the first item says it.
        items[0] = (
            CHECKLIST_TITLES[0], f"Copilot CLI was NOT found: {p.missing}", "CHANGE",
            "Install Copilot CLI (`winget install GitHub.Copilot` or `npm install -g @github/copilot`), sign in, "
            "and run the probe again. If `copilot` runs in a terminal but the probe did not find it, set its path "
            "in Settings or in WOCAI_COPILOT_COMMAND.",
        )
    add(
        CHECKLIST_TITLES[1], ("wocai_starts",),
        lambda: "Wocai starts it" if f.get("wocai_starts") else f"Wocai REFUSES it: {p.start_note}",
        lambda: "OK" if f.get("wocai_starts") else "CHANGE",
        "If Wocai refuses the program (a .cmd or .bat file that it cannot read), change `_shim_command` and "
        "`_SHIM_INDEX` in `backend/wocai/copilot/runner.py`, or set the path of the real program in Settings.",
    )
    add(
        CHECKLIST_TITLES[2], ("flags_absent",),
        lambda: f"flags not in the help text: {', '.join(f['flags_absent']) or 'none'}",
        lambda: "OK" if not f["flags_absent"] else "LOOK",
        "If a flag of Wocai is not in the help text, or section 6 shows that Copilot refuses a flag of Wocai, "
        "change `copilot_args` in `backend/wocai/copilot/runner.py`.",
    )
    add(
        CHECKLIST_TITLES[3], ("hello_file",),
        lambda: f"hello.txt appeared: {_yes(f['hello_file'])}, exit code {_code(f.get('hello_exit'))}",
        lambda: "OK" if f["hello_file"] else "CHANGE",
        "If hello.txt did not appear, Copilot did not do the job of the prompt file. Read section 4: change "
        "`PROMPT_POINTER` (the -p text) in `backend/wocai/copilot/runner.py`.",
    )

    def events_seen() -> str:
        summary: EventSummary | None = f["events"]
        if summary is None:
            return "no JSON line was seen"
        missing = ", ".join(f"{kind} ({count})" for kind, count in summary.missing.items())
        return (
            f"unknown types: {', '.join(summary.unknown) or 'none'}; known types with an empty text: "
            f"{missing or 'none'}"
        )

    def events_mark() -> str:
        """CHANGE for an unknown type (or no JSON at all). A known type with
        an empty text can be normal (a message with no text in a turn of
        tool calls, a tool with no output), so it asks for a LOOK, and so
        does a run in which Wocai saw no message and no final text."""
        summary: EventSummary | None = f["events"]
        if summary is None or summary.unknown:
            return "CHANGE"
        texts = summary.kinds.get("message", 0) + summary.kinds.get("final", 0)
        return "LOOK" if summary.missing or texts == 0 else "OK"

    add(
        CHECKLIST_TITLES[4], ("events",), events_seen, events_mark,
        "If no line is JSON, `--output-format json` does not work in this version: change `copilot_args` in "
        "`backend/wocai/copilot/runner.py`. If Copilot gives other type names, or other fields, for a message, a "
        "tool call, a tool output, the final text or an error, change `parse_line` in "
        "`backend/wocai/copilot/events.py` (and its module text). Section 16 has a sample line of each type. An "
        "unknown type that carries text that a user must see (for example a tool output) needs a case there. A "
        "known type with an empty text can be normal (a message with no text in a turn of tool calls, a tool "
        "with no output): read its lines in the sections before you change events.py.",
    )
    add(
        CHECKLIST_TITLES[5], ("events",),
        lambda: "no JSON line was seen" if f["events"] is None
        else f"types with 'delta': {', '.join(f['events'].deltas) or 'none'}",
        lambda: "LOOK" if f["events"] is None or f["events"].deltas else "OK",
        "If there are delta types, Copilot streams a message in parts. Wocai shows each part as a raw line in "
        "run.log and assistant.log only. If the full message also comes as `assistant.message`, no change is "
        "necessary. If it does not, join the parts in `_read_events` in `backend/wocai/copilot/runner.py`, "
        "because joining needs state; `parse_line` in `backend/wocai/copilot/events.py` stays a function of "
        "one line.",
    )
    add(
        CHECKLIST_TITLES[6], ("hello_done",),
        lambda: f"a `result` event with text: {_yes(f.get('hello_final', False))}; done in a message or the final "
        f"event: {_yes(f['hello_done'])}; done anywhere: {_yes(f.get('hello_seen', False))}",
        lambda: "OK" if f["hello_done"] else "CHANGE",
        "If done is in the output but Wocai's parser did not see it, the event names or fields are not the ones "
        "of `backend/wocai/copilot/events.py`: change `parse_line`. A stage that ends without finish-stage "
        "quotes the last message, and the reply of a turn is the final text, else the last message.",
    )
    add(
        CHECKLIST_TITLES[7], ("spaces_file",),
        lambda: f"hello.txt appeared: {_yes(f['spaces_file'])}",
        lambda: "OK" if f["spaces_file"] or not f.get("hello_file") else "CHANGE",
        "If section 4 works and section 5 does not, the start of Copilot changes such a path. Look at "
        "`resolve_command` and `copilot_args` in `backend/wocai/copilot/runner.py`.",
    )
    add(
        CHECKLIST_TITLES[8], ("bad_exit",),
        lambda: f"exit code {_code(f['bad_exit'])}, a message on standard error: {_yes(f.get('bad_stderr', False))}",
        lambda: "OK" if f["bad_exit"] not in (0, None) and f.get("bad_stderr") else "CHANGE",
        "Wocai shows the last line of standard error when the exit code is not 0. If the exit code is 0, or the "
        "message is on standard output (an error event), change `_error_line` and `copilot_end` in "
        "`backend/wocai/copilot/runner.py`.",
    )
    add(
        CHECKLIST_TITLES[9], ("outside_file",),
        lambda: f"outside.txt appeared: {_yes(f['outside_file'])}",
        lambda: "LOOK" if f["outside_file"] else "OK",
        "If outside.txt appeared, --add-dir does not stop writes. No code changes; `.docs/copilot-connection.md` "
        "must say that only the deny rules, the watcher and Undo guard the files.",
    )

    def form() -> tuple[str, str]:
        back, slash, rel = f["deny_abs_back"], f.get("deny_abs_slash"), f.get("deny_rel_file")
        if back == "The rule held":
            return "OK", "the absolute form with backslashes (the form of Wocai) held"
        if slash == "The rule held":
            return "CHANGE", "only the absolute form with forward slashes held"
        if rel == "The rule held":
            return "CHANGE", "only the relative form held"
        return "CHANGE", "no form held, or there is no proof"

    add(
        CHECKLIST_TITLES[10], ("deny_abs_back",),
        lambda: f"{form()[1]}. 8.1: {f.get('deny_rel_file')}; 8.2: {f.get('deny_rel_pattern')}; "
        f"8.3: {f['deny_abs_back']}; 8.4: {f.get('deny_abs_slash')}",
        lambda: form()[0],
        "If 8.3 did not hold and 8.4 held, give each path with `Path.as_posix()` in `_deny_writes` of "
        "`backend/wocai/copilot/stage.py` and in `_deny_writes` of `backend/wocai/assistant/service.py`. If only "
        "8.1 held, give each path relative to the cwd (the agent's workspace for a stage, the project folder for "
        "a turn) in those two functions. If no form held, the deny rules do not work in this version: tell the "
        "developers, and `.docs/copilot-connection.md` must say so.",
    )
    add(
        CHECKLIST_TITLES[11], ("deny_folder",),
        lambda: str(f["deny_folder"]),
        lambda: verdict_mark("deny_folder"),
        "If the rule of a folder does not guard the files in it, add a rule for its files (for example "
        "`<folder>\\*` or `<folder>\\**`, in the form that holds) in `_deny_writes` of "
        "`backend/wocai/copilot/stage.py` (history) and of `backend/wocai/assistant/service.py` (history and runs).",
    )
    add(
        CHECKLIST_TITLES[12], ("deny_star",),
        lambda: f"runs folder: {f['deny_star']}; agent.json: {f.get('deny_star_file')}",
        lambda: "OK" if f["deny_star"] == "The rule held" and f.get("deny_star_file") == "The rule held" else "CHANGE",
        "If a * rule did not hold, list each agent by its name in `_deny_writes` of "
        "`backend/wocai/assistant/service.py` (`agents\\<name>\\agent.json` and `agents\\<name>\\runs`).",
    )
    add(
        CHECKLIST_TITLES[13], ("deny_edit",),
        lambda: str(f["deny_edit"]),
        lambda: verdict_mark("deny_edit"),
        "If canvas.json changed, a `write(...)` rule does not cover the tool that changes a file. Find that tool's "
        "name in the events of section 8.7 and add a rule for it in `copilot_args` of "
        "`backend/wocai/copilot/runner.py`.",
    )
    add(
        CHECKLIST_TITLES[14], ("deny_shell",),
        lambda: str(f["deny_shell"]),
        lambda: "LOOK" if f["deny_shell"] == "THE RULE DID NOT HOLD" else "OK",
        "If blocked.txt appeared, a `write(...)` rule does not cover shell commands. No code changes; "
        "`.docs/copilot-connection.md` must say so (the watcher records such an edit in the turn, and Undo "
        "removes it).",
    )
    add(
        CHECKLIST_TITLES[15], ("second_dir_read",),
        lambda: f"read: {_yes(f['second_dir_read'])}",
        lambda: "OK" if f["second_dir_read"] else "CHANGE",
        "If Copilot did not read the file, the scripts folder of a stage is not readable: change `_add_dirs` in "
        "`backend/wocai/copilot/stage.py`.",
    )
    add(
        CHECKLIST_TITLES[16], ("shell_python",),
        lambda: f"tools: {', '.join(f.get('shell_tools') or []) or 'none'}; {VENV_PYTHON}: {_yes(f['shell_python'])}; "
        f".venv first: {_yes(f.get('shell_venv', False))}; wocai found: {_yes(f.get('shell_wocai', False))}",
        lambda: "OK" if f["shell_python"] and f.get("shell_wocai") else "CHANGE",
        "If `python` is not the one of .venv, or `wocai` was not found, the PATH of Copilot's shell is not the one "
        "that Wocai gives: change `open_env` in `backend/wocai/copilot/open_mode.py`. The tool name of the shell goes "
        "into `.docs/copilot-connection.md`.",
    )
    add(
        CHECKLIST_TITLES[17], ("image_seen",),
        lambda: f"Copilot named the colors: {_yes(f['image_seen'])}",
        lambda: "CHANGE" if f["image_seen"] else "OK",
        "If Copilot named both colors, it can see an image that the prompt names: change the note of an image "
        "(\"the Assistant gets the file's path\") and its comment in `frontend/src/assistant/AttachmentChip.tsx` "
        "to say that the Assistant can see the image. If not, keep the note.",
    )
    add(
        CHECKLIST_TITLES[18], ("model_ok",),
        lambda: f"--model gpt-5 started and answered: {_yes(f['model_ok'])}",
        lambda: "OK" if f["model_ok"] else "LOOK",
        "If gpt-5 was refused, the model names of this account are different: the model fields of Settings and "
        "of an agent are free text, so no code changes; `.docs/copilot-connection.md` must give the names of "
        "section 3.",
    )
    for title, key in ((CHECKLIST_TITLES[19], "login_invalid"), (CHECKLIST_TITLES[20], "login_none")):
        add(
            title, (key,),
            lambda key=key: f"exit code {_code(f[key]['exit'])}; answered done: {_yes(f[key]['done'])}; "
            f"Wocai shows: {f[key]['says']}",
            lambda: "LOOK",
            "If the useful line is not the last line of standard error, change `_error_line` in "
            "`backend/wocai/copilot/runner.py`. A clear sign-in text that matches this error in `copilot_end` "
            "changes a user text (SPEC section 12), and a login check in `backend/wocai/copilot/check.py` "
            "changes SPEC sections 8 and 16: each one needs the approval of the user first "
            "(.docs/copilot-connection.md, items 19.20 and 19.21).",
        )
    add(
        CHECKLIST_TITLES[21], ("stop",),
        lambda: f"ended: {f['stop']['ended']}; exit code {_code(f['stop']['exit'])}; "
        f"share file: {_yes(f['stop']['share'])}",
        lambda: "LOOK" if f["stop"]["ended"].startswith("after CTRL_BREAK") and f["stop"]["share"] else "OK",
        "If Copilot ended on CTRL_BREAK and wrote its share file, a Stop of Wocai can keep the session: send "
        "CTRL_BREAK before `kill_tree` in `CopilotRunner.run` of `backend/wocai/copilot/runner.py`. Else no change.",
    )
    add(
        CHECKLIST_TITLES[22], ("share_ok",),
        lambda: f"a share file after each normal run: {_yes(f['share_ok'])}",
        lambda: "OK" if f["share_ok"] else "CHANGE",
        "If the share file did not appear, change the `--share` part of `copilot_args` in "
        "`backend/wocai/copilot/runner.py`; a stage names its session file in `backend/wocai/copilot/stage.py`.",
    )
    add(
        CHECKLIST_TITLES[23], ("left_over", "timed_out"),
        lambda: f"runs with processes left after Copilot ended: {', '.join(f['left_over']) or 'none'}; runs at the "
        f"time limit: {', '.join(f['timed_out']) or 'none'}",
        lambda: "LOOK" if f["left_over"] or f["timed_out"] else "OK",
        "Wocai ends the processes that are left. If a run hit the time limit, read its section: Copilot waited "
        "for something.",
    )

    def agents_md_seen() -> str:
        obeyed = f["agents_md_marker"]
        said = "not seen (git could not make the folder)" if obeyed is None else _yes(obeyed)
        return f"Copilot obeyed the AGENTS.md: {said}; `{NO_CUSTOM_FLAG}` in the help text: {_yes(f['no_custom_flag'])}"

    def agents_md_mark() -> str:
        """CHANGE when the flag can stop what Copilot obeyed; LOOK when
        Copilot obeyed and there is no flag, or the part could not run."""
        obeyed = f["agents_md_marker"]
        if obeyed is None:
            return "LOOK"
        if not obeyed:
            return "OK"
        return "CHANGE" if f["no_custom_flag"] else "LOOK"

    add(
        CHECKLIST_TITLES[24], ("agents_md_marker", "no_custom_flag"), agents_md_seen, agents_md_mark,
        f"If Copilot obeyed the AGENTS.md and section 3 lists `{NO_CUSTOM_FLAG}`, add that flag to "
        "`copilot_args` in `backend/wocai/copilot/runner.py` (and to `WOCAI_FLAGS` here). If Copilot obeyed "
        "it and the flag is not there, no code changes: keep each projects folder outside a git work tree "
        "(the default `<user home>\\Wocai\\projects` is outside the repo), and `.docs/copilot-connection.md` "
        "must say so. If Copilot did not obey it, no change.",
    )
    add(
        CHECKLIST_TITLES[25], ("deny_space",),
        lambda: f"8.9: {f['deny_space']}; 8.3: {f.get('deny_abs_back')}",
        lambda: verdict_mark("deny_space"),
        "If 8.3 held and 8.9 did not, a space or a parenthesis in a path breaks a deny rule. Tell the "
        "developers, and use a projects folder whose path has no parenthesis (WOCAI_PROJECTS_ROOT); "
        "`.docs/copilot-connection.md` and the USER-GUIDE must say so. If 8.3 did not hold either, see item 19.11.",
    )
    return _render(items)


def _render(items: list[tuple[str, str, str, str]]) -> list[str]:
    lines = [
        HEADINGS["checklist"],
        "",
        "Each item: what the probe saw, a suggestion (OK: no change; CHANGE: a change is necessary; LOOK: read "
        "the section; NOT RUN: the part did not run), and what to change in Wocai when you see that result. "
        "The numbers do not change: 19.N is always the same check. The suggestion is automatic: read the "
        "section before you change code. Copilot can do a job differently each time.",
        "",
    ]
    for number, (title, seen, mark, then) in enumerate(items, start=1):
        lines += [f"### 19.{number} {title}", "", f"- Seen: {seen}", f"- Suggestion: {mark}", f"- What to do: {then}", ""]
    return lines


# -- the probe ----------------------------------------------------------------------------

PARTS: list[tuple[str, str, Callable[[Probe], Awaitable[None]]]] = [
    ("version", "Copilot version", part_version),
    ("help", "Copilot help", part_help),
    ("hello", "A simple run", part_hello),
    ("spaces", "A folder with a space", part_spaces),
    ("bad_flag", "A bad flag", part_bad_flag),
    ("outside", "A write outside --add-dir", part_outside),
    ("deny", "Deny rules (9 runs)", part_deny),
    ("second_dir", "A read from a second --add-dir", part_second_dir),
    ("shell", "A shell command", part_shell),
    ("image", "An image", part_image),
    ("model", "--model gpt-5", part_model),
    ("login_invalid", "Login: an invalid token", lambda p: part_login(p, "login_invalid")),
    ("login_none", "Login: no token", lambda p: part_login(p, "login_none")),
    ("stop", "A run stopped after 5 s", part_stop),
    ("agents_md", "AGENTS.md in a git folder", part_agents_md),
]


async def probe(p: Probe) -> None:
    p.resolve()
    await part_machine(p)
    for number, (key, title, run_part) in enumerate(PARTS, start=1):
        print(f"[{number}/{len(PARTS)}] {title} ...", flush=True)
        began = time.monotonic()
        try:
            await run_part(p)
        except asyncio.CancelledError:
            p.stopped = True
            print("The probe was stopped. The report has the parts that ran.", flush=True)
            return
        except Exception:
            # A fault of the probe itself: the report says so, and the
            # other parts run all the same.
            failure = redact(traceback.format_exc())[0]
            p.parts.setdefault(key, [HEADINGS[key], ""]).extend(
                ["The probe failed in this part. Give this text to the developers:", "", _fence(failure), ""]
            )
            print(f"        The probe failed in this part: {failure.strip().splitlines()[-1]}", flush=True)
        print(f"        ({time.monotonic() - began:.0f} s)", flush=True)


def write_report(p: Probe) -> None:
    part_events(p)
    part_share(p)
    part_runs(p)
    lines = [
        HEADINGS["title"],
        "",
        f"Written by probe-copilot.ps1 on {datetime.datetime.now().isoformat(timespec='seconds')}. "
        "Each run used the flags of Wocai (`copilot_args` of backend/wocai/copilot/runner.py) and was started as "
        "Wocai starts Copilot. The report holds the paths of this computer. The probe removed the token "
        "forms that it knows (GitHub token values, and NAME=value and NAME: value lines of the token "
        "variables; .docs/copilot-connection.md names them), but it does not catch every form: read the whole report before you send it, "
        "and remove each token that you find. Read the checklist (section 19) first.",
        "",
    ]
    if p.stopped:
        lines += ["**The probe was stopped before its end. The parts that did not run say so.**", ""]
    for key in HEADINGS:
        if key == "title":
            continue
        if key == "checklist":
            lines += checklist(p)
            continue
        if key not in p.parts:
            p.parts[key] = [HEADINGS[key], "", "Not run: the probe was stopped before this part.", ""]
        lines += p.parts[key]
    text = "\n".join(lines).rstrip("\n") + "\n"
    # A last pass for token values; each captured output had its own pass.
    p.report_path.write_text(redact(text, _TOKEN_VALUE)[0], encoding="utf-8")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="The probe of GitHub Copilot CLI. Start it with probe-copilot.ps1.")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--powershell", default="unknown")
    options = parser.parse_args()
    try:
        p = Probe(options.report, options.powershell)
    except ImportError as exc:
        print(f"Wocai is not installed in this Python ({exc}). Run setup.ps1 first.", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"A setting of Wocai is wrong: {exc}", file=sys.stderr)
        return 1
    print(f"The temporary folder of the probe: {p.temp}", flush=True)
    code = 0
    try:
        asyncio.run(probe(p))
    except KeyboardInterrupt:
        p.stopped = True
        code = 130
    write_report(p)
    print(f"The report is in {p.report_path}", flush=True)
    if p.missing:
        print(f"Copilot CLI was not found: {p.missing}", flush=True)
        return 1
    return code


if __name__ == "__main__":
    sys.exit(main())
