"""The folder of each stage attempt and each Assistant turn, and the file side
of the exchange of the `wocai` command (sandbox design §4.1, §5.1).

Before a stage attempt or a turn starts Copilot, `AttemptStore.make` makes
`<config root>\\attempts\\<random>\\`:

    held        open by the app while the attempt lives: Windows then
                refuses to rename the folder, so the sweep of a second app
                skips it
    calls\\      the exchange: the `wocai` command writes its requests here,
                and the app writes `tools.json` and the answers
    taken\\      the app's own: each request is moved here before it is read
    home\\       sandbox mode only: COPILOT_HOME, with the policy
                (settings.json) and the sign-in keys (config.json); on no
                list of the policy (`write_policy`)
    tmp\\        sandbox mode only: TEMP and TMP of the attempt, read-write

The folder goes at the end of the attempt (`remove`). At the start of the
app, `sweep` removes the folders that a crash left.

The exchange (`wocai.copilot.exchange` holds its rules): `wocai` writes
`calls\\<id>.request.json` (a temporary name, then a rename), where `<id>`
is 128 random bits in hex, and waits for `calls\\<id>.response.json`. The
app moves the request into `taken\\` (`take`) and reads it only there
(`read_request`). It writes the answer in `taken\\` and renames it into
`calls\\` (`answer`). The names are also in `wocai/cli.py`, which must not
import the store: keep the two equal.

Code that runs in the attempt can write in `calls\\`. A file call there can
wait as long as such code wants (an oplock), so every function of this
module that touches an attempt folder blocks, and the exchange calls it in
a worker thread, never on the event loop. `answer` and `remove` sleep
between their tries for the same reason.

`calls\\tools.json` stays open in the app for the whole attempt (Python's
`open` does not share delete). So the folder is never empty, and Windows
refuses to make it a junction or another reparse point
(ERROR_DIR_NOT_EMPTY). Each move into or out of `calls\\` also checks
that `calls\\` is a plain folder (`CallsFolderRefused`).
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import stat as st
import time
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Literal

from wocai.store import confined

log = logging.getLogger(__name__)

ATTEMPTS_DIR = "attempts"
CALLS_DIR = "calls"
TAKEN_DIR = "taken"
HOME_DIR = "home"
TMP_DIR = "tmp"
HOLD_FILE = "held"
POLICY_FILE = "settings.json"
LOGIN_FILE = "config.json"
LOGIN_FILE_MAX_BYTES = 1024 * 1024
"""The largest `config.json` of Copilot that the store reads."""
LOGIN_KEYS = ("loggedInUsers", "lastLoggedInUser")
"""The keys of Copilot's `config.json` that the home of an attempt gets
(F3): the sign-in works with them, and no token is among them. Copilot
keeps the token in the credential store of Windows."""
SESSION_FILE = "session.md"
"""The `--share` file of a sandboxed attempt: Copilot's host writes it in
the attempt folder, which is on no list (F32)."""
RECORD_MAX_BYTES = 16 * 1024 * 1024
"""The largest record that the store copies into the project."""
POLICY_MAX_BYTES = 1024 * 1024
POLICY_MAX_FILES = 64
"""The policy files that one check reads, at most (`policy_files`)."""
_COMMENT_LINE = re.compile(r"^\s*//.*$", re.MULTILINE)
"""A comment line of Copilot's `config.json`: Copilot writes some."""
TOOLS_FILE = "tools.json"  # Keep equal to TOOLS_FILE in wocai/cli.py: the command must not import the store.
REQUEST_SUFFIX = ".request.json"  # Keep equal to REQUEST_SUFFIX in wocai/cli.py.
RESPONSE_SUFFIX = ".response.json"  # Keep equal to RESPONSE_SUFFIX in wocai/cli.py.
CALL_ID = re.compile(r"[0-9a-f]{32}")
"""The name of one call: 128 random bits in hex (`secrets.token_hex(16)` in
wocai/cli.py). Keep equal to CALL_ID_BYTES in wocai/cli.py."""
REQUEST_MAX_BYTES = 32 * 1024 * 1024
"""The largest request that the app reads (32 MiB). A larger one gets an
error answer and is never parsed."""

_FOLDER_NAME = re.compile(r"[0-9a-f]{16}")
_SWEPT = re.compile(r"[0-9a-f]{16}\.[0-9a-f]{8}\.gone")
"""A folder that a sweep took and could not remove: the next sweep removes
it. No attempt uses such a name."""
_MAKE_TRIES = 3
_REMOVE_TRIES = 5
_REMOVE_DELAY_S = 0.2
_ANSWER_TRIES = 3
_ANSWER_DELAY_S = 0.1
_PENDING_EXAMINE = 4096
"""The entries of `calls\\` that one check looks at, at most: a folder of a
million names costs a fixed number of steps."""

Taken = Literal["taken", "held", "refused"]
"""How a `take` ended: the request is in `taken\\`; Windows refused the move
for now (another program holds the file: try again later); or the move can
never be made (the file is gone, or its name was used before)."""


class RequestRefused(Exception):
    """A request that the app does not read: not a plain file, or too large.
    The message is the text of the error answer."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class CallsFolderRefused(Exception):
    """`calls\\` is not a plain folder (a link, a junction or another reparse
    point): no request is taken from it and no answer goes into it."""


@dataclass
class AttemptFolder:
    """The folder of one attempt, the open `held` file that keeps another
    app's sweep away from it, and the open `calls\\tools.json`."""

    path: Path
    hold: BinaryIO
    tools: BinaryIO | None = None

    @property
    def calls(self) -> Path:
        return self.path / CALLS_DIR

    @property
    def taken(self) -> Path:
        return self.path / TAKEN_DIR

    @property
    def home(self) -> Path:
        return self.path / HOME_DIR

    @property
    def tmp(self) -> Path:
        return self.path / TMP_DIR

    def close(self) -> None:
        """Close the open files: the folder can then be removed."""
        if self.tools is not None:
            self.tools.close()
        self.hold.close()


def _plain_entry(info: os.stat_result) -> bool:
    """A regular file: no link, no reparse point of any kind, no folder."""
    return st.S_ISREG(info.st_mode) and not info.st_file_attributes & st.FILE_ATTRIBUTE_REPARSE_POINT


def _plain_file(info: os.stat_result) -> bool:
    """A regular file with one name (`_plain_entry`, and no hard link to a
    file elsewhere). Only `os.lstat` gives the count of names: the stat of
    a folder listing on Windows has 0 there."""
    return _plain_entry(info) and info.st_nlink == 1


def _call_id(value: str) -> str:
    if CALL_ID.fullmatch(value) is None:
        raise ValueError(f"{value!r} is not the name of a call")
    return value


def _request_id(name: str) -> str | None:
    """The id of a request file name, or None for another name."""
    if not name.endswith(REQUEST_SUFFIX):
        return None
    call_id = name.removesuffix(REQUEST_SUFFIX)
    return call_id if CALL_ID.fullmatch(call_id) else None


def _read_record(path: Path) -> bytes | None:
    """The bytes of a regular file of one name, at most `RECORD_MAX_BYTES`;
    None for no file, a link, a folder or a larger file (a log line)."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    if not _plain_file(info):
        log.warning("the record %s is not a plain file: not copied", path)
        return None
    if info.st_size > RECORD_MAX_BYTES:
        log.warning("the record %s is larger than %d bytes: not copied", path, RECORD_MAX_BYTES)
        return None
    with open(path, "rb") as handle:
        return handle.read(RECORD_MAX_BYTES)


def copilot_home() -> Path:
    """The home of the app's own Copilot CLI: `COPILOT_HOME` of the app,
    else `~/.copilot`."""
    configured = os.environ.get("COPILOT_HOME")
    return Path(configured) if configured else Path.home() / ".copilot"


def login_keys(home: Path) -> dict:
    """`LOGIN_KEYS` of `home\\config.json`, the keys that are there. An empty
    dict when the file is not there, is larger than `LOGIN_FILE_MAX_BYTES`
    or cannot be read (a log line): then Copilot is not signed in, and it
    says so."""
    path = home / LOGIN_FILE
    try:
        with open(path, "rb") as handle:
            raw = handle.read(LOGIN_FILE_MAX_BYTES + 1)
        if len(raw) > LOGIN_FILE_MAX_BYTES:
            raise OSError(f"the file is larger than {LOGIN_FILE_MAX_BYTES} bytes")
        data = json.loads(_COMMENT_LINE.sub("", raw.decode("utf-8-sig")))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        log.warning("the sign-in keys of Copilot CLI in %s cannot be read: %s", path, exc)
        return {}
    if not isinstance(data, dict):
        log.warning("the sign-in keys of Copilot CLI in %s cannot be read: not a JSON object", path)
        return {}
    kept = {}
    for key in LOGIN_KEYS:
        if key not in data:
            continue
        if _login_shape(data[key], many=key == "loggedInUsers"):
            kept[key] = data[key]
        else:
            log.warning("the sign-in key %s of Copilot CLI in %s has a shape that Wocai does not know", key, path)
    return kept


def stored_account(home: Path) -> str | None:
    """The `login` of `lastLoggedInUser` in `home\\config.json` (SPEC §8,
    "The sign-in to Copilot"), else None. It says that an account is
    stored, not that its token still works. It spends no request."""
    login = login_keys(home).get("lastLoggedInUser", {}).get("login")
    return login or None


def _login_shape(value: object, *, many: bool) -> bool:
    """A user of Copilot's sign-in (an object of short texts), or a list of
    them (`many`). Any other value is not copied: only what the sign-in
    needs comes across."""

    def user(item: object) -> bool:
        return isinstance(item, dict) and all(
            isinstance(name, str) and isinstance(text, str) and len(text) <= 256 for name, text in item.items()
        )

    if many:
        return isinstance(value, list) and len(value) <= 32 and all(user(item) for item in value)
    return user(value)


def _check_calls(folder: AttemptFolder) -> None:
    """Raise CallsFolderRefused unless `calls\\` is a plain folder. Raises
    FileNotFoundError when it is gone."""
    info = os.lstat(folder.calls)
    if not st.S_ISDIR(info.st_mode) or info.st_file_attributes & st.FILE_ATTRIBUTE_REPARSE_POINT:
        raise CallsFolderRefused(f"{folder.calls} is not a plain folder")


class AttemptStore:
    """The attempt folders in `<config root>\\attempts`. Not project state:
    nothing here goes through `ProjectStore.apply` or the history."""

    def __init__(self, config_root: Path) -> None:
        # Absolute: `WOCAI_CALLS` names the calls folder to a `wocai` that
        # runs in Copilot's working folder.
        self.root = (config_root / ATTEMPTS_DIR).absolute()

    # -- the folder of an attempt ----------------------------------------

    def make(self) -> AttemptFolder:
        """A new attempt folder with `calls\\` and `taken\\`. The `held` file is
        made right after the folder: a sweep of another app that takes the
        folder in that moment makes the open fail, and a new name is tried.
        Raises OSError when no folder can be made."""
        self.root.mkdir(parents=True, exist_ok=True)
        if not confined.folder_exists(self.root):
            raise NotADirectoryError(f"{self.root} is not a real folder (a link or a junction is refused)")
        for _ in range(_MAKE_TRIES):
            path = self.root / secrets.token_hex(8)
            try:
                path.mkdir()
            except FileExistsError:
                continue
            try:
                hold = open(path / HOLD_FILE, "xb")
            except (FileNotFoundError, PermissionError):
                # Gone, or a delete of it waits: a sweep took it.
                continue
            try:
                (path / CALLS_DIR).mkdir()
                (path / TAKEN_DIR).mkdir()
            except BaseException:
                hold.close()
                shutil.rmtree(path, ignore_errors=True)
                raise
            return AttemptFolder(path=path, hold=hold)
        raise FileExistsError(f"No new attempt folder could be made in {self.root}.")

    def remove(self, folder: AttemptFolder) -> None:
        """Remove the folder of an ended attempt. Blocks: call it in a worker
        thread. A file that another program holds makes Windows refuse the
        removal for a short time, so it is tried again. A folder that stays
        is a log line, never a failure: the next start of the app removes
        it (`sweep`)."""
        folder.close()
        for attempt in range(1, _REMOVE_TRIES + 1):
            try:
                confined.rmtree(self.root, folder.path.name)
                return
            except FileNotFoundError:
                return
            except OSError as exc:
                if attempt == _REMOVE_TRIES:
                    log.warning("the attempt folder %s stays: %s", folder.path, exc)
                    return
                time.sleep(_REMOVE_DELAY_S * attempt)

    def sweep(self) -> int:
        """Remove the attempt folders that a crash left (at the start of the
        app). A folder is first renamed to a name that no attempt uses: an
        attempt of another app that runs holds its `held` file open, so
        Windows refuses the rename, and the folder is skipped. Gives the
        count removed."""
        try:
            found = confined.listdir(self.root, ".")
        except FileNotFoundError:
            return 0
        removed = 0
        for name, kind in found:
            if kind != "dir":
                continue
            if _FOLDER_NAME.fullmatch(name):
                gone = f"{name}.{secrets.token_hex(4)}.gone"
                try:
                    os.rename(self.root / name, self.root / gone)
                except FileNotFoundError:
                    continue
                except PermissionError:
                    log.info("attempt folder %s is in use by another Wocai: skipped", name)
                    continue
            elif _SWEPT.fullmatch(name):
                gone = name
            else:
                continue
            try:
                confined.rmtree(self.root, gone)
            except OSError as exc:
                log.warning("the old attempt folder %s stays: %s", self.root / gone, exc)
                continue
            removed += 1
        return removed

    def write_policy(self, folder: AttemptFolder, settings: dict) -> None:
        """The home of Copilot for a sandboxed attempt (sandbox design
        §4.1): `home\\settings.json`, the policy (`settings`), and
        `home\\config.json`, the sign-in keys of the app's Copilot
        (`LOGIN_KEYS` only, so a token cannot come across); and `tmp\\`,
        TEMP and TMP of the attempt. `home\\` is on no list of the policy,
        so code in the sandbox cannot change its policy. Blocks: call it in a
        worker thread. Raises OSError when a folder or a file cannot be
        made."""
        for name in (HOME_DIR, TMP_DIR):
            (folder.path / name).mkdir()
        confined.write_text(folder.path, f"{HOME_DIR}/{POLICY_FILE}", json.dumps(settings, indent=2) + "\n")
        login = login_keys(copilot_home())
        confined.write_text(folder.path, f"{HOME_DIR}/{LOGIN_FILE}", json.dumps(login, indent=2) + "\n")

    def policy_files(self, folder: AttemptFolder) -> list[tuple[str, bytes]]:
        """The policy files that Copilot wrote for its sandbox (F1):
        `home\\session-state\\<id>\\policies\\*.json`, as (a name for a
        message, the bytes), sorted. A link, a folder or a file over
        `POLICY_MAX_BYTES` is given with empty bytes, so its check fails.
        At most `POLICY_MAX_FILES`. Blocks: call it in a worker thread.
        `home\\` is on no list of the sandbox: only Copilot's host writes
        there."""
        found: list[tuple[str, bytes]] = []
        sessions = folder.home / "session-state"
        try:
            ids = sorted(os.scandir(sessions), key=lambda entry: entry.name)
        except FileNotFoundError:
            return []
        for session in ids:
            if not session.is_dir(follow_symlinks=False):
                continue
            try:
                policies = sorted(os.scandir(Path(session.path) / "policies"), key=lambda entry: entry.name)
            except (FileNotFoundError, NotADirectoryError):
                continue
            for entry in policies:
                if not entry.name.endswith(".json"):
                    continue
                name = f"{session.name}/policies/{entry.name}"
                info = entry.stat(follow_symlinks=False)
                data = b""
                if _plain_entry(info) and info.st_size <= POLICY_MAX_BYTES:
                    with open(entry.path, "rb") as handle:
                        data = handle.read(POLICY_MAX_BYTES + 1)
                found.append((name, data))
                if len(found) >= POLICY_MAX_FILES:
                    return found
        return found

    def records(self, folder: AttemptFolder) -> list[tuple[str, bytes]]:
        """The records of a sandboxed attempt, before the folder goes (SPEC
        §5, "The trail"): `session.md` (the `--share` file), each policy
        file of the session (`<name>.json`) and each file of Copilot's
        `sandbox-denials` folder (`<name>`), as (name, bytes). A link, a
        folder or a file over `RECORD_MAX_BYTES` is left out (a log line).
        Blocks: call it in a worker thread."""
        found: list[tuple[str, bytes]] = []
        session = folder.path / SESSION_FILE
        data = _read_record(session)
        if data is not None:
            found.append((SESSION_FILE, data))
        found += [(name.rsplit("/", 1)[-1], data) for name, data in self.policy_files(folder) if data]
        try:
            ids = sorted(os.scandir(folder.home / "session-state"), key=lambda entry: entry.name)
        except FileNotFoundError:
            return found
        for state in ids:
            if not state.is_dir(follow_symlinks=False):
                continue
            try:
                denials = sorted(os.scandir(Path(state.path) / "sandbox-denials"), key=lambda entry: entry.name)
            except (FileNotFoundError, NotADirectoryError):
                continue
            for entry in denials:
                data = _read_record(Path(entry.path))
                if data is not None:
                    found.append((entry.name, data))
        return found

    # -- the exchange: each function blocks; call it in a worker thread ----

    def write_tools(self, folder: AttemptFolder, text: str) -> None:
        """`calls\\tools.json`: the tools of the attempt, written one time and
        then kept open until `remove` (see the module text)."""
        confined.write_text(folder.path, f"{CALLS_DIR}/{TOOLS_FILE}", text)
        folder.tools = open(folder.calls / TOOLS_FILE, "rb")

    def pending(self, folder: AttemptFolder, limit: int, skip: Collection[str]) -> list[str]:
        """The ids of at most `limit` requests in `calls\\`. Only a regular file
        whose name is `<id>.request.json`, and whose id is not in `skip`,
        counts; a link, a reparse point, a folder or another name is never
        taken, and it does not count toward the limit. An empty list when
        the folder is gone; CallsFolderRefused when it is not a plain
        folder."""
        try:
            _check_calls(folder)
        except FileNotFoundError:
            return []
        found: list[str] = []
        try:
            with os.scandir(folder.calls) as entries:
                for looked, entry in enumerate(entries, 1):
                    if looked > _PENDING_EXAMINE or len(found) == limit:
                        break
                    call_id = _request_id(entry.name)
                    if call_id is None or call_id in skip:
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        continue  # gone between the listing and the stat
                    if _plain_entry(info):
                        found.append(call_id)
        except FileNotFoundError:
            return []
        return found

    def take(self, folder: AttemptFolder, call_id: str) -> Taken:
        """Move a request from `calls\\` into `taken\\`, with one try. Only
        "taken" lets the request run."""
        name = _call_id(call_id) + REQUEST_SUFFIX
        try:
            _check_calls(folder)
            os.rename(folder.calls / name, folder.taken / name)
        except PermissionError:
            return "held"
        except OSError:
            return "refused"
        return "taken"

    def read_request(self, folder: AttemptFolder, call_id: str) -> bytes:
        """The bytes of a taken request. Raises RequestRefused for a request
        that is not a plain file or that is larger than REQUEST_MAX_BYTES,
        and FileNotFoundError when the attempt folder is gone."""
        path = folder.taken / (_call_id(call_id) + REQUEST_SUFFIX)
        if not _plain_file(os.lstat(path)):
            raise RequestRefused("The request is not a plain file. Wocai reads only the files that wocai writes.")
        with open(path, "rb") as handle:
            data = handle.read(REQUEST_MAX_BYTES + 1)
        if len(data) > REQUEST_MAX_BYTES:
            raise RequestRefused(
                f"The request is larger than {REQUEST_MAX_BYTES // (1024 * 1024)} MiB. "
                "Give less text in one call."
            )
        return data

    def answer(self, folder: AttemptFolder, call_id: str, text: str) -> None:
        """Write the answer of a call in `taken\\`, then rename it into
        `calls\\`. Another program (a virus scanner) can hold a file for a
        moment, so a refused write or rename is tried 3 times, 100 ms apart.
        A folder that is gone (the attempt ended) is accepted: nobody waits
        for the answer. CallsFolderRefused when `calls\\` is not a plain
        folder; the last other OSError raises."""
        name = _call_id(call_id) + RESPONSE_SUFFIX
        staged = folder.taken / name
        for attempt in range(1, _ANSWER_TRIES + 1):
            try:
                staged.write_text(text, encoding="utf-8", newline="\n")
                _check_calls(folder)
                os.replace(staged, folder.calls / name)
                return
            except FileNotFoundError:
                return
            except PermissionError:
                if attempt == _ANSWER_TRIES:
                    raise
                time.sleep(_ANSWER_DELAY_S)
