"""The backend that the browser tests run against (TASK-046; copilot-local
design §12).

It is a test helper: no part of the app imports it. It starts the app
(`wocai.main`) on 127.0.0.1:8701 in this one process, on a new temporary
folder under %TEMP% that holds the projects root, the config root and the
export area. Copilot is the fake Copilot (tests/fake_copilot.py) in its
policy mode, started with the Python of the repo's .venv: it reads each
prompt file and plays the stage or the Assistant turn. No Copilot request
is spent. The app runs in sandbox mode; the fake does not enforce the
lists (it proves Wocai's half only). COPILOT_HOME holds a `config.json`
with a stored account (`E2E_ACCOUNT`), so the first-run check finds one
and the picker opens (SPEC §14).

It refuses to start when a root is relative, or is (or is in) the repo's
own config/, config-copilot/ or projects/ folder, or the default projects
root of the app (<user home>/Wocai/projects).

frontend/e2e/run.mjs starts it, from backend/:

    ..\\.venv\\Scripts\\python tests\\e2e_backend.py

It stops on Ctrl+C, and also when its standard input closes: run.mjs
closes it at the end, so the app stops its runs and turns and the
temporary folder is removed. If the process is killed, the folder stays
under %TEMP% (its name starts with `wocai-e2e-`).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
from collections.abc import Iterable
from pathlib import Path

import uvicorn

from wocai.__main__ import make_server
from wocai.settings import DEFAULT_PROJECTS_ROOT, REPO

APP_PORT = 8701
VENV_PYTHON = REPO / ".venv" / "Scripts" / "python.exe"
FAKE_COPILOT = Path(__file__).with_name("fake_copilot.py")
E2E_ACCOUNT = "e2e-user"
"""The stored account of the fake sign-in: no token, only the two keys."""
REAL_ROOTS = (*(REPO / name for name in ("config", "config-copilot", "projects")), DEFAULT_PROJECTS_ROOT)
"""The folders of real state: the repo's own, and the default projects
root. The e2e backend never writes in them."""
ROOT_VARIABLES = ("WOCAI_PROJECTS_ROOT", "WOCAI_CONFIG_ROOT", "WOCAI_EXPORTS_ROOT")


def check_roots(*roots: Path) -> None:
    """Stop (SystemExit) when a root is relative or is in a real root."""
    for root in roots:
        if not root.is_absolute():
            sys.exit(f"refusing a relative root for the e2e backend: {root}")
        resolved = root.resolve()
        for real in REAL_ROOTS:
            if resolved.is_relative_to(real.resolve()):
                sys.exit(f"refusing to run the e2e backend in a real folder of the repo: {root}")


def foreign_variables(names: Iterable[str]) -> list[str]:
    """The names of `names` that the e2e backend removes before it sets its
    own: every `WOCAI_*` and `FAKE_COPILOT_*` variable that a developer's
    shell can hold. The e2e keeps none of them: it sets the ones it needs
    (`e2e_environment`), and the others take their defaults. Those defaults
    are what the e2e needs: native file events, loopback hosts only
    (`WOCAI_ALLOWED_HOSTS`), and the repo's `.venv/Scripts` for scripts and
    the `wocai` command (`WOCAI_VENV_SCRIPTS`)."""
    return [name for name in names if name.upper().startswith(("WOCAI_", "FAKE_COPILOT_"))]


def e2e_environment(base: Path) -> dict[str, str]:
    """The variables that point the app at the folders in `base` and at the
    fake Copilot."""
    return {
        "WOCAI_PROJECTS_ROOT": str(base / "projects"),
        "WOCAI_CONFIG_ROOT": str(base / "config"),
        "WOCAI_EXPORTS_ROOT": str(base / "exports"),
        "WOCAI_PORT": str(APP_PORT),
        # Vite serves the UI under test, not the built frontend/dist.
        "WOCAI_STATIC_ROOT": "",
        "WOCAI_COPILOT_COMMAND": json.dumps([str(VENV_PYTHON), str(FAKE_COPILOT)]),
        "FAKE_COPILOT_POLICY": "prompt",
        # The attempt store copies the sign-in keys from here: an empty
        # folder, not ~/.copilot of the developer.
        "COPILOT_HOME": str(base / "copilot-home"),
    }


def _stop_when_stdin_closes(server: uvicorn.Server) -> None:
    """Stop `server` when the standard input of this process closes. With no
    standard input (`sys.stdin` is None, as under pythonw), this does
    nothing: the backend then stops only on Ctrl+C or through the kill of
    run.mjs."""
    if sys.stdin is None:
        return

    def wait() -> None:
        sys.stdin.buffer.read()
        server.should_exit = True

    threading.Thread(target=wait, daemon=True).start()


def main() -> None:
    # Before the temporary folder is made: it is not made in a real folder.
    check_roots(Path(tempfile.gettempdir()))
    base = Path(tempfile.mkdtemp(prefix="wocai-e2e-"))
    try:
        environment = e2e_environment(base)
        roots = [Path(environment[name]) for name in ROOT_VARIABLES]
        check_roots(*roots)
        for root in roots:
            root.mkdir()
        # A FAKE_COPILOT_SCRIPT would put the fake in its script mode.
        for name in foreign_variables(list(os.environ)):
            del os.environ[name]
        os.environ.update(environment)
        home = Path(environment["COPILOT_HOME"])
        home.mkdir()
        user = {"host": "https://github.com", "login": E2E_ACCOUNT}
        (home / "config.json").write_text(
            json.dumps({"loggedInUsers": [user], "lastLoggedInUser": user}), encoding="utf-8"
        )
        # The app runs in sandbox mode, with a short environment for
        # Copilot: the fake needs its policy variable in it.
        from wocai.copilot import sandbox

        sandbox.PASSED_VARIABLES = (*sandbox.PASSED_VARIABLES, "FAKE_COPILOT_POLICY")
        # The fake Copilot says that it is version 1.2.3 (stop 1).
        sandbox.TESTED_VERSIONS = sandbox.TESTED_VERSIONS | {"1.2.3"}
        print(f"e2e backend: temporary folder {base}", flush=True)

        # The app's own recipe: the Proactor loop and the shutdown limit.
        server = make_server("wocai.main:app", APP_PORT)
        _stop_when_stdin_closes(server)
        server.run()
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
