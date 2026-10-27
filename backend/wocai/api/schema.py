"""The OpenAPI document, dumped to `backend/openapi.json` for the frontend's
`npm run gen:api` (TASK-051 A3): `python -m wocai.api.schema`.

The document is the one the app serves at `/openapi.json`: `create_app`
installs it (`wocai.api.openapi_doc`), with the WebSocket payloads no route
returns and the 422 shape the handler sends.
"""

from __future__ import annotations

import json
import sys

from wocai.main import create_app


def build_schema() -> dict:
    """The document `GET /openapi.json` gives."""
    return create_app().openapi()


def dump() -> str:
    """Sorted keys, 2-space indent, one trailing newline — deterministic, so
    a stale `backend/openapi.json` is a clean diff and `test_openapi_dump.py`
    can compare it exactly."""
    return json.dumps(build_schema(), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    # Bytes, not text: on Windows a text stdout writes CRLF, and the file
    # must be the exact dump.
    sys.stdout.buffer.write(dump().encode("utf-8"))
