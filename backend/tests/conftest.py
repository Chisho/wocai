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

from tests.worker_harness import start_worker


@pytest.fixture(scope="session", autouse=True)
def script_worker(tmp_path_factory):
    """One real worker for the session (Phase 8B). Its projects root is the
    session's base temp folder, so every test's tmp_path is inside it. The
    app side finds it through WOCAI_WORKER_SOCKET, as in production."""
    root = tmp_path_factory.getbasetemp()
    sock = root / "worker.sock"
    proc = start_worker(sock, root)
    os.environ["WOCAI_WORKER_SOCKET"] = str(sock)
    yield sock
    proc.terminate()
    proc.wait(timeout=10)
