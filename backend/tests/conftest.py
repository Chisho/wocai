"""Suite-wide setup.

The Host check (security I-1) refuses every name but loopback by default.
The test clients present `Host: test` (httpx, `base_url="http://test"`) and
`Host: testserver` (Starlette's TestClient), so those two names are allowed
here — through the same `WOCAI_ALLOWED_HOSTS` door a deployment uses, never
by weakening the default. Set at import, before `wocai.main` builds its
module-level app during collection. `test_origin_guard.py` removes the
variable again to test the default.
"""

import os

os.environ["WOCAI_ALLOWED_HOSTS"] = "test,testserver"

import pytest

from tests.wheels import build_test_index
from tests.worker_harness import start_worker


@pytest.fixture(scope="session", autouse=True)
def script_worker(tmp_path_factory):
    """One real worker for the session (Phase 8B). Its projects root is the
    session's base temp folder, so every test's tmp_path is inside it. The
    app side finds it through WOCAI_WORKER_SOCKET, as in production.

    The envs root (Phase 8C) sits inside the same base temp folder but is
    no project: the worker refuses a project_root at or below it. The wheel
    index is built once and exported as WOCAI_WHEELS, so a test that needs
    its own extra wheels can add them next to the shared ones."""
    root = tmp_path_factory.getbasetemp()
    wheels = build_test_index(root / "wheels")
    os.environ["WOCAI_WHEELS"] = str(wheels)
    sock = root / "worker.sock"
    proc = start_worker(sock, root, envs_root=root / "envs", wheels=wheels)
    os.environ["WOCAI_WORKER_SOCKET"] = str(sock)
    yield sock
    proc.terminate()
    proc.wait(timeout=10)
