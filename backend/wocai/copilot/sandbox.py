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

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import wocai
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
