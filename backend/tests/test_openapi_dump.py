"""`backend/openapi.json` is generated, never hand-edited (TASK-051 A3): it is
what `python -m wocai.api.schema` writes. This fails the moment a route's
response type changes without a fresh dump — the same discipline
`generated.test.ts` holds the frontend's generated types to."""

from __future__ import annotations

from pathlib import Path

from wocai.api.schema import build_schema, dump

OPENAPI_JSON = Path(__file__).resolve().parent.parent / "openapi.json"
REGENERATE_COMMAND = (
    "docker compose -f docker-compose.dev.yml run --rm backend "
    "python -m wocai.api.schema > backend/openapi.json"
)


def test_the_checked_in_schema_matches_a_fresh_dump() -> None:
    # `newline=""` on both sides: a byte-exact comparison, not one Python's
    # universal-newline translation could paper over on a platform whose
    # text mode rewrites "\n" — the same reason `dump()` promises a fixed
    # format (sorted keys, 2-space indent, one trailing newline) in the first
    # place, so the checked-in file is a clean diff and never a coin flip.
    on_disk = OPENAPI_JSON.open(encoding="utf-8", newline="").read()
    fresh = dump()
    assert on_disk == fresh, (
        f"backend/openapi.json is stale — regenerate it with:\n  {REGENERATE_COMMAND}"
    )


def test_the_422_schema_lists_only_what_the_handler_sends() -> None:
    """`main.handle_validation_error` keeps `loc`, `msg` and `type` of each
    error and never the input or the context."""
    errors = build_schema()["components"]["schemas"]["ValidationError"]
    assert sorted(errors["properties"]) == ["loc", "msg", "type"]
    assert sorted(errors["required"]) == ["loc", "msg", "type"]
