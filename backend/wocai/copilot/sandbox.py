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

import wocai
from wocai.runtime.scripts import venv_env
from wocai.store import confined
from wocai.store.paths import PathError


@dataclass(frozen=True)
class Sandboxed:
    """The project part of the lists of one attempt or turn: paths relative
    to `project`, in the store's spelling (`agents/a/workspace`). Each one
    must exist when Copilot starts: a read-write path as a real folder, a
    read-only path as a real file or folder (`check_lists`)."""

    project: Path
    readwrite: tuple[str, ...]
    readonly: tuple[str, ...]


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


def _project_path(lists: Sandboxed, relpath: str, *, folder: bool) -> Path:
    """The absolute path of one project entry, after its check: a real
    folder (`folder`), else a real file or folder, with no link or
    junction at any part of the path."""
    try:
        found = confined.kind(lists.project, relpath)
    except PathError as exc:
        raise SandboxRefused(f"The path {relpath} of the sandbox lists is refused: {exc.message}") from exc
    if found is None:
        raise SandboxRefused(f"The path {relpath} of the sandbox lists does not exist.")
    if found == "link":
        raise SandboxRefused(f"The path {relpath} of the sandbox lists is a link or a junction.")
    if found == "other":
        raise SandboxRefused(f"The path {relpath} of the sandbox lists is not a file or a folder.")
    if folder and found != "dir":
        raise SandboxRefused(f"The read-write path {relpath} of the sandbox lists is not a folder.")
    return lists.project.joinpath(*relpath.split("/"))


def check_lists(
    lists: Sandboxed, fixed: tuple[Path, ...], attempt: tuple[Path, ...]
) -> tuple[list[Path], list[Path]]:
    """Stop 2 (SPEC §5): every path of the lists, checked, as the policy
    names it. Gives (read-write, read-only).

    A project path must be in the project with no link or junction on its
    way (`confined`), and exist. A fixed root must be a real folder. The
    attempt's own folders (`calls\\`, `tmp\\`) are read-write: the attempt
    store makes them in the attempt folder (`AttemptStore`). Raises
    SandboxRefused for the first path that fails: fail closed."""
    for root in fixed:
        if not confined.folder_exists(root):
            raise SandboxRefused(f"The folder {root} of the sandbox lists is not a real folder.")
    readwrite = [*(_project_path(lists, rel, folder=True) for rel in lists.readwrite), *attempt]
    readonly = [*fixed, *(_project_path(lists, rel, folder=False) for rel in lists.readonly)]
    return readwrite, readonly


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
