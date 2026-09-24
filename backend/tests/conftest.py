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
