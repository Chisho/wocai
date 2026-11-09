"""Suite-wide setup.

The Host check (security I-1) refuses every name but loopback by default.
The test clients present `Host: test` (httpx, `base_url="http://test"`) and
`Host: testserver` (Starlette's TestClient), so those two names are allowed
here — through the same `WOCAI_ALLOWED_HOSTS` door a deployment uses, never
by weakening the default. Set at import, before `wocai.main` builds its
module-level app during collection. `test_origin_guard.py` removes the
variable again to test the default.

An empty `WOCAI_STATIC_ROOT` mounts no UI: without it, every app of the
suite would serve the repo's `frontend/dist` when a build is there, and the
suite would depend on it. `test_static.py` names its own UI folder.

The projects, the config and the export area of the suite are in one
temporary folder, set here before any module of `wocai` is imported:
`wocai.main` builds its app at import and reads the config root then. So
no test reads or writes the folders of the repo (`projects/`,
`config-copilot/`, `.tmp/exports/`) or the config of the main line
(`config/`). A test that needs its own folders sets the variables again.

`WOCAI_COPILOT_COMMAND` names a program that does not exist (ruling R34,
F17). So a test that does not give the fake Copilot gets "Copilot CLI was
not found", and never starts the real Copilot that is signed in on a work
machine and spends its requests. A test that needs the fake sets the
variable again, or gives the runner its command.

`COPILOT_HOME` is an empty folder of the suite: the attempt store copies
the sign-in keys of the app's Copilot from there (`login_keys`), so no test
reads `~/.copilot` of the user.

The tests run in sandbox mode (sandbox design §9). Its environment is a
short list (`PASSED_VARIABLES` of wocai/copilot/sandbox.py); the suite adds
the two variables of the fake Copilot to it, so the fake still reads its
script or its policy. A test sets mode off only to test script runs
(which exist in mode off only) or the flags and folders of mode off.
"""

import atexit
import json
import os
import shutil
import tempfile
from pathlib import Path

import pytest

_SUITE_ROOT = Path(tempfile.mkdtemp(prefix="wocai-suite-"))
atexit.register(shutil.rmtree, _SUITE_ROOT, ignore_errors=True)

os.environ["WOCAI_ALLOWED_HOSTS"] = "test,testserver"
os.environ["WOCAI_STATIC_ROOT"] = ""
os.environ["WOCAI_PROJECTS_ROOT"] = str(_SUITE_ROOT / "projects")
os.environ["WOCAI_CONFIG_ROOT"] = str(_SUITE_ROOT / "config")
os.environ["WOCAI_EXPORTS_ROOT"] = str(_SUITE_ROOT / "exports")
os.environ["WOCAI_COPILOT_COMMAND"] = json.dumps(["wocai-test-no-such-copilot"])
os.environ["COPILOT_HOME"] = str(_SUITE_ROOT / "copilot-home")


FAKE_VERSION = "1.2.3"
"""The version of the fake Copilot (tests/fake_copilot.py `VERSION`)."""


@pytest.fixture(autouse=True)
def _fake_copilot_variables_pass(monkeypatch):
    """The two variables of the fake Copilot reach it in sandbox mode. A
    fixture, not an import here: an import of `wocai` at the load of this
    file changes the timing of the tests of the exchange."""
    from wocai.copilot import sandbox

    monkeypatch.setattr(
        sandbox, "PASSED_VARIABLES", (*sandbox.PASSED_VARIABLES, "FAKE_COPILOT_SCRIPT", "FAKE_COPILOT_POLICY")
    )
    # The fake Copilot says that it is version 1.2.3 (stop 1).
    monkeypatch.setattr(sandbox, "TESTED_VERSIONS", sandbox.TESTED_VERSIONS | {FAKE_VERSION})
