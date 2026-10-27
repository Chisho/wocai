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
"""

import os

os.environ["WOCAI_ALLOWED_HOSTS"] = "test,testserver"
os.environ["WOCAI_STATIC_ROOT"] = ""
