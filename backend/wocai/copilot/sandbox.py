"""The sandbox of Copilot CLI for one stage attempt or one Assistant turn
(sandbox design §4, SPEC §5).

In sandbox mode (`defaults.sandbox` of `app.json`; a missing key means on),
Copilot runs with `--sandbox` and a policy of its own: `settings.json` in
the `home\\` folder of the attempt (`COPILOT_HOME`). The policy has two
lists. A path on no list cannot be read or written by Copilot's shell and
the programs that it starts. Wocai lists no denied path (F8).

A caller (a stage, a turn) gives its project paths as a `Sandboxed`.
`run_with_grant` (wocai/copilot/runner.py) adds the fixed roots and the
attempt's own `calls\\` and `tmp\\`, checks every path (`check_lists`,
stop 2 of SPEC §5), writes the policy (`policy_settings`) and starts
Copilot with a short environment (`sandbox_env`).

What the sandbox gives, and no more (SPEC §11): the operating system
enforces the lists for Copilot's shell and every program that it starts.
Copilot's file tools keep to the lists as a behavior of Copilot, and its
host process is not sandboxed.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import wocai
from wocai.copilot.events import CopilotEvent
from wocai.runtime.scripts import venv_env
from wocai.store import confined
from wocai.store.attempts import copilot_home
from wocai.store.paths import PathError, normalize_relpath


@dataclass(frozen=True)
class Sandboxed:
    """The project part of the lists of one attempt or turn: paths relative
    to `project`, in the store's spelling (`agents/a/workspace`). Each one
    must exist when Copilot starts (`check_lists`): a `readwrite` path as a
    real folder, a `readonly` path as a real file or folder, and a `files`
    path (read-only too) as a regular file with one name. A `clean` folder
    (the working folder of Copilot and its folders up to the project
    folder) must hold no name of `COPILOT_OWN_NAMES`."""

    project: Path
    readwrite: tuple[str, ...]
    readonly: tuple[str, ...]
    files: tuple[str, ...] = ()
    clean: tuple[str, ...] = ()


COPILOT_OWN_NAMES = frozenset({".git", ".github", ".copilot", ".claude", ".vscode", ".mcp.json", "agents.md"})
"""Names (case-folded) that Copilot CLI can read in its working folder or
its git root as its own settings: instructions, hooks, custom agents, MCP
servers. Code in the sandbox can write the workspace, so a file of this
kind could change how Copilot starts there the next time. A folder of
`Sandboxed.clean` with such a name stops the attempt (stop 2; the user's
decision of 2026-11-10). `probe-sandbox.ps1` tests which of them Copilot
reads."""


class SandboxRefused(Exception):
    """A path of the lists failed its check (stop 2): Copilot does not
    start, and the attempt or the turn ends with `copilot_error`. The
    message names the path and says why."""


PASSED_VARIABLES = (
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "PROGRAMFILES",
    "OS",
    "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS",
    "USERNAME",
    "USERDOMAIN",
    "COMPUTERNAME",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "NODE_EXTRA_CA_CERTS",
    "SSL_CERT_FILE",
)
"""The variables of the app that Copilot gets in sandbox mode (F31): the
Windows variables, and the proxy and certificate variables that a work
computer can need. Every other variable stays in the app: `GIT_DIR`, the
`GITHUB_COPILOT_*` and other `COPILOT_*` switches, and tokens."""


def fixed_roots(venv_scripts: Path) -> tuple[Path, ...]:
    """The folders outside the project that every attempt reads (F15):
    the venv of Wocai, the package `wocai` (the venv installs it as an
    editable package, so `wocai.exe` imports it from `<repo>\\backend`) and
    the base Python of the venv. Each one as it resolves."""
    return (
        venv_scripts.parent.resolve(),
        Path(wocai.__file__).parent.resolve(),
        Path(sys.base_prefix).resolve(),
    )


STOP_PREFIX = "Sandbox stop (the lists): "
"""The start of the reason of stop 2, so the reason names the stop."""

Kind = Literal["dir", "file", "any"]


def _refused(text: str) -> SandboxRefused:
    return SandboxRefused(STOP_PREFIX + text)


def _project_path(lists: Sandboxed, relpath: str, kind: Kind) -> Path:
    """The absolute path of one project entry, after its check: a real
    folder ("dir"), a regular file with one name ("file"), or either
    ("any"), with no link or junction at any part of the path. The path
    is built from the checked spelling (`normalize_relpath`)."""
    try:
        parts = normalize_relpath(relpath).parts
        found = confined.lstat(lists.project, relpath)
    except PathError as exc:
        raise _refused(f"the path {relpath} is refused: {exc.message}") from exc
    if found is None:
        raise _refused(f"the path {relpath} does not exist.")
    what = confined.kind_of(found)
    if what == "link":
        raise _refused(f"the path {relpath} is a link or a junction.")
    if what == "other":
        raise _refused(f"the path {relpath} is not a file or a folder.")
    if kind == "dir" and what != "dir":
        raise _refused(f"the read-write path {relpath} is not a folder.")
    if kind == "file":
        if what != "file":
            raise _refused(f"the path {relpath} is not a file.")
        if found.st_nlink != 1:
            # A hard link could give the sandbox a file outside the project.
            raise _refused(f"the file {relpath} has more than one name (a hard link).")
    return lists.project.joinpath(*parts)


def _too_wide(root: Path, project: Path, attempt: tuple[Path, ...]) -> bool:
    """A fixed root that would open too much: a drive root, or a folder
    that holds the user's home folder, the home of the app's Copilot, the
    project or the attempt folders (the config root)."""
    held = (Path.home(), copilot_home(), project, *attempt)
    return root.parent == root or any(path.resolve().is_relative_to(root) for path in held)


def check_lists(
    lists: Sandboxed, fixed: tuple[Path, ...], attempt: tuple[Path, ...]
) -> tuple[list[Path], list[Path]]:
    """Stop 2 (SPEC §5): every path of the lists, checked, as the policy
    names it. Gives (read-write, read-only).

    A project path must be in the project with no link or junction on its
    way (`confined`), and exist; `files` must be regular files with one
    name; a `clean` folder must hold no name of `COPILOT_OWN_NAMES`. A fixed root must be a real folder, and not a drive root or a
    folder that holds the user's home folder, the home of the app's
    Copilot, the project or the attempt folders. The attempt's
    own folders (`calls\\`, `tmp\\`) are read-write: the attempt store makes
    them in the attempt folder (`AttemptStore`). Raises SandboxRefused for
    the first path that fails: fail closed. The reason starts with
    `STOP_PREFIX`."""
    for root in fixed:
        if not confined.folder_exists(root):
            raise _refused(f"the folder {root} is not a real folder.")
        if _too_wide(root, lists.project, attempt):
            raise _refused(
                f"the folder {root} would open too much: a drive, or a folder that holds the home folder, "
                "the project or the attempt folders."
            )
    for folder in lists.clean:
        _refuse_copilot_names(lists, folder)
    readwrite = [*(_project_path(lists, rel, "dir") for rel in lists.readwrite), *attempt]
    readonly = [
        *fixed,
        *(_project_path(lists, rel, "any") for rel in lists.readonly),
        *(_project_path(lists, rel, "file") for rel in lists.files),
    ]
    return readwrite, readonly


def _refuse_copilot_names(lists: Sandboxed, folder: str) -> None:
    """Raise SandboxRefused when `folder` holds an entry whose name is in
    `COPILOT_OWN_NAMES`, of any kind and in any case."""
    try:
        entries = confined.listdir(lists.project, folder)
    except (OSError, PathError) as exc:
        raise _refused(f"the folder {folder} cannot be read: {exc}") from exc
    for name, _ in entries:
        if name.casefold() in COPILOT_OWN_NAMES:
            shown = f"{folder}/{name}" if folder != "." else name
            raise _refused(
                f"{shown} is in the working folder of Copilot or above it, in the project. Copilot can read "
                "it as its own settings. Move it out of the project, then try again."
            )


def policy_settings(readwrite: list[Path], readonly: list[Path]) -> dict:
    """The `settings.json` of the attempt's `COPILOT_HOME` (sandbox design
    §4.1): no update, the sandbox on with no bypass, no git or `gh` proxy,
    no tool folder of the computer, no network, and the two lists."""
    return {
        "autoUpdate": False,
        "sandbox": {
            "enabled": True,
            "addCurrentWorkingDirectory": False,
            "allowDevToolAccess": False,
            "allowBypass": False,
            "auth": {"git": False, "gh": False},
            "sandboxMcpServers": True,
            "sandboxLspServers": True,
            "sandboxExtensions": True,
            "userPolicy": {
                "network": {"allowOutbound": False, "allowLocalNetwork": False},
                "filesystem": {
                    "readonlyPaths": [str(path) for path in readonly],
                    "readwritePaths": [str(path) for path in readwrite],
                    "deniedPaths": [],
                },
            },
        },
    }


def sandbox_env(environ: dict[str, str], venv_scripts: Path, *, home: Path, tmp: Path) -> dict[str, str]:
    """The short environment of Copilot in sandbox mode (sandbox design
    §4.2): `PASSED_VARIABLES`, a `PATH` of the venv's Scripts folder and
    the Windows folders, the venv (`venv_env`), the attempt's
    `COPILOT_HOME`, `TEMP` and `TMP`, and no update. Copilot gets its
    sign-in from its own store, not from a token in the environment."""
    env = {name: environ[name] for name in PASSED_VARIABLES if name in environ}
    system = environ.get("SYSTEMROOT", r"C:\Windows")
    env["PATH"] = os.pathsep.join(
        [rf"{system}\System32", system, rf"{system}\System32\WindowsPowerShell\v1.0"]
    )
    env = venv_env(env, venv_scripts)
    env["COPILOT_HOME"] = str(home)
    env["TEMP"] = env["TMP"] = str(tmp)
    env["COPILOT_AUTO_UPDATE"] = "false"
    return env


# -- the stops after the start (SPEC §5, "The sandbox stops") ---------------

TESTED_VERSIONS = frozenset({"1.0.107"})
"""The versions of Copilot CLI whose sandbox Wocai's policy was checked on
(stop 1). 1.0.107: the live run i on the computer of the build
(2026-11-07). The version of a work computer is added here after
`probe-sandbox.ps1` (step 9 of the sandbox design) passed there. A version that is not here does not start in
sandbox mode: an update can change the sandbox (F14)."""

_STDERR_SANDBOX = re.compile(r"sandbox", re.IGNORECASE)
_STDERR_FAULT = re.compile(
    r"unavailable|not available|not supported|unsupported|ignored"
    r"|failed to (?:start|initiali[sz]e|launch|apply|enable)",
    re.IGNORECASE,
)
"""Stop 3: a line of standard error with "sandbox" and one of these words.
No such line was measured; `probe-sandbox.ps1` records standard error, and
the words follow what it shows."""

_WATCH_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="wocai-watch")
"""The threads of the watch's file reads. Not the pool of the exchange:
code in an attempt can hold that pool (an oplock), and the reader of the
events must never wait for it (Copilot would block on a full pipe). The
policy files are in the attempt's home, which is on no list of the
sandbox, so no code in a sandbox can hold these reads."""


def stop_text(stop: str, text: str) -> str:
    """The reason of a sandbox stop: it names the stop (SPEC §5)."""
    return f"Sandbox stop ({stop}): {text}"


def _key(path: str) -> str:
    """A path as Windows compares it: one spelling of the separators and of
    the case, with no long-path prefix."""
    if path.startswith(("\\\\?\\", "//?/")):
        path = path[4:]
    return os.path.normcase(os.path.normpath(path))


def _below(path: str, root: str) -> tuple[str, ...] | None:
    """The parts of `path` below `root` (both keys), or None when it is not
    below it."""
    if not path.startswith(root + os.sep):
        return None
    return tuple(path[len(root) + 1:].split(os.sep))


class SandboxWatch:
    """Stops 3 to 6 of one sandboxed attempt or turn (SPEC §5). The runner
    gives it each event and each line of standard error while they arrive,
    and `run_with_grant` asks it at the end. Each method gives the reason
    of a stop, or None. The first stop is kept: later ones do not replace
    it. No method raises: a fault of the watch is a stop ("the watch"), so
    the readers always read to the end.

    `read_policies` gives the policy files that Copilot wrote in the
    attempt's home (`session-state\\<id>\\policies\\*.json`, F1) as (name,
    bytes); it blocks, so the watch calls it in its own threads. A policy
    must hold Wocai's lists and no other path, except the paths that
    Copilot adds by itself (F4), in their measured form only:
    `<home>\\session-state\\<id>\\files` (read-write),
    `<home>\\session-state\\<id>\\events.jsonl` and `<home>\\logs`
    (read-only), and the `builtin` folder of a checked version,
    `%LOCALAPPDATA%\\copilot\\pkg\\<platform>\\<version>\\builtin`
    (read-only). Never the home itself, its `settings.json`, its
    `config.json` or a `policies` folder: then code in the sandbox could
    change its policy."""

    def __init__(
        self,
        *,
        home: Path,
        readwrite: list[Path],
        readonly: list[Path],
        read_policies: Callable[[], list[tuple[str, bytes]]],
    ) -> None:
        self._home = _key(str(home))
        local = os.environ.get("LOCALAPPDATA")
        self._packages = _key(str(Path(local) / "copilot" / "pkg")) if local else None
        self._readwrite = {_key(str(path)) for path in readwrite}
        self._readonly = {_key(str(path)) for path in readonly}
        self._read_policies = read_policies
        self._checked: set[tuple[str, int]] = set()
        self._open_shells: set[str] = set()
        self._dropped = False
        self.stopped: str | None = None

    def _stop(self, reason: str | None) -> str | None:
        if reason is not None and self.stopped is None:
            self.stopped = reason
        return reason

    def fault(self, exc: BaseException) -> str | None:
        """A fault of the watch itself: a stop, so that it fails closed."""
        return self._stop(stop_text("the watch", f"the check of the sandbox failed: {exc!r}"))

    # -- stop 3 --

    def stderr_line(self, line: str) -> str | None:
        """Stop 3: a line of standard error that says that the sandbox is
        not available or is ignored."""
        if _STDERR_SANDBOX.search(line) and _STDERR_FAULT.search(line):
            return self._stop(stop_text("standard error", f"Copilot CLI said: {line.strip()[:300]}"))
        return None

    # -- stops 4 and 5 --

    async def event(self, event: CopilotEvent) -> str | None:
        """Stops 4 and 5 for one event: a tool start or a shell complete
        checks the policy files that are new or changed; a shell complete
        (by its own marks, or by the `toolCallId` of a shell start) must say
        that the sandbox was applied, and there must then be a policy."""
        if event.kind == "tool":
            if event.shell and event.call_id:
                self._open_shells.add(event.call_id)
            return self._stop(await self._check_policies(require=False, strict=False))
        if event.kind == "output" and (event.shell or (event.call_id in self._open_shells)):
            if event.call_id:
                self._open_shells.discard(event.call_id)
            if not event.sandbox_applied:
                return self._stop(
                    stop_text(
                        "the shell",
                        f"a shell command of Copilot ({event.detail or 'a shell tool'}) ran with no sandbox.",
                    )
                )
            return self._stop(await self._check_policies(require=True, strict=False))
        return None

    @property
    def seen(self) -> bool:
        """At least one policy file of the session was read and was
        Wocai's."""
        return bool(self._checked)

    def dropped_line(self) -> None:
        """A line of standard output was too long and was dropped: its event
        is not known (stop 5 counts it at the end)."""
        self._dropped = True

    # -- stop 6 --

    async def finish(self, *, ended_by_itself: bool) -> str | None:
        """Stop 6: all the policy files again, also the ones that were
        checked, and strictly: a file that does not parse now is a stop.
        `ended_by_itself`: Copilot exited by itself with exit code 0 (no
        time limit, no other stop); only then is a shell start with no
        complete, or a dropped line, a fault."""
        if self.stopped is not None:
            return self.stopped
        self._checked.clear()
        reason = await self._check_policies(require=False, strict=True)
        if reason is None and ended_by_itself:
            if self._open_shells:
                reason = stop_text("the end", "a shell command of Copilot started and did not complete.")
            elif self._dropped:
                reason = stop_text("the end", "a line of Copilot's output was too long and was not read.")
        return self._stop(reason)

    # -- the compare --

    async def _check_policies(self, *, require: bool, strict: bool) -> str | None:
        """The policy files that are new or changed (by name and content).
        `strict`: a file that does not parse is a stop; else it is read
        again at the next check (Copilot can be writing it)."""
        try:
            loop = asyncio.get_running_loop()
            files = await loop.run_in_executor(_WATCH_POOL, self._read_policies)
        except Exception as exc:  # noqa: BLE001 — fail closed, never raise to a reader
            return stop_text("the policy", f"the policy files cannot be read: {exc}")
        if require and not files:
            return stop_text("the policy", "a shell command ran, and Copilot wrote no policy file.")
        for name, data in files:
            mark = (name, hash(data))
            if mark in self._checked:
                continue
            policy = self._parse(data)
            if policy is None:
                if strict:
                    return stop_text("the policy", f"the policy file {name} cannot be read.")
                continue
            reason = self.compare(name, policy)
            if reason is not None:
                return reason
            self._checked.add(mark)
        return None

    @staticmethod
    def _parse(data: bytes) -> dict | None:
        """The filesystem part of a policy file, or None when it is not a
        policy that Wocai can read."""
        try:
            policy = json.loads(data.decode("utf-8-sig"))
            filesystem = policy["filesystem"]
            lists = {
                key: filesystem.get(key, [])
                for key in ("readwritePaths", "readonlyPaths", "deniedPaths")
            }
        except Exception:  # noqa: BLE001 — any fault of the parse: "cannot be read"
            return None
        if not all(isinstance(value, list) and all(isinstance(item, str) for item in value) for value in lists.values()):
            return None
        return lists

    def compare(self, name: str, policy: dict | bytes) -> str | None:
        """Stop 4 for one policy file: its lists must be Wocai's lists plus
        what Copilot adds by itself (F4), and it denies no path."""
        lists = self._parse(policy) if isinstance(policy, bytes) else policy
        if lists is None:
            return stop_text("the policy", f"the policy file {name} cannot be read.")
        readwrite = [_key(path) for path in lists["readwritePaths"]]
        readonly = [_key(path) for path in lists["readonlyPaths"]]
        extra = [path for path in readwrite if path not in self._readwrite and not self._own_readwrite(path)]
        extra += [path for path in readonly if path not in self._readonly and not self._own_readonly(path)]
        if extra:
            return stop_text("the policy", f"the policy file {name} gives a path that Wocai did not list: {extra[0]}")
        missing = (self._readwrite - set(readwrite)) | (self._readonly - set(readonly) - set(readwrite))
        if missing:
            return stop_text("the policy", f"the policy file {name} does not hold the path {sorted(missing)[0]}")
        if lists["deniedPaths"]:
            return stop_text("the policy", f"the policy file {name} denies paths, and Wocai denies none.")
        return None

    def _own_readwrite(self, path: str) -> bool:
        """`<home>\\session-state\\<id>\\files` (F4)."""
        parts = _below(path, self._home)
        return parts is not None and len(parts) == 3 and parts[0] == "session-state" and parts[2] == "files"

    def _own_readonly(self, path: str) -> bool:
        """`<home>\\session-state\\<id>\\events.jsonl`, `<home>\\logs` and the
        `builtin` folder of a checked version (F4)."""
        parts = _below(path, self._home)
        if parts is not None:
            return parts == ("logs",) or (
                len(parts) == 3 and parts[0] == "session-state" and parts[2] == "events.jsonl"
            )
        if self._packages is None:
            return False
        parts = _below(path, self._packages)
        return (
            parts is not None
            and len(parts) == 3
            and parts[2] == "builtin"
            and parts[1] in {_key(version) for version in TESTED_VERSIONS}
        )
