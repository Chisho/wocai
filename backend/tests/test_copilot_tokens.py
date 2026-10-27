"""The token registry (copilot-local design §7): one token for one stage
attempt or one Assistant turn, dead when that attempt or turn ends."""

import pytest

from wocai.copilot.tokens import Grant, TokenRegistry
from wocai.store.author import Author
from wocai.store.paths import PathError


def grant(project: str = "demo", kind: str = "stage") -> Grant:
    return Grant(
        project=project,
        author=Author(kind="agent_run" if kind == "stage" else "assistant", id="r1"),
        kind=kind,
        toolset=object(),
    )


def test_a_token_resolves_to_the_grant_that_made_it():
    registry = TokenRegistry()
    made = grant()
    token = registry.issue(made)
    assert registry.resolve(token) is made


def test_a_revoked_token_is_expired():
    registry = TokenRegistry()
    token = registry.issue(grant())
    registry.revoke(token)
    with pytest.raises(PathError) as raised:
        registry.resolve(token)
    assert raised.value.code == "token_expired"


def test_an_unknown_token_is_expired():
    with pytest.raises(PathError) as raised:
        TokenRegistry().resolve("never-issued")
    assert raised.value.code == "token_expired"


def test_revoking_twice_changes_nothing():
    registry = TokenRegistry()
    token = registry.issue(grant())
    registry.revoke(token)
    registry.revoke(token)


def test_two_tokens_differ_and_each_one_is_revoked_alone():
    registry = TokenRegistry()
    first = registry.issue(grant("one"))
    second = registry.issue(grant("two"))
    assert first != second
    registry.revoke(first)
    assert registry.resolve(second).project == "two"


def test_the_toolset_is_not_in_a_dump():
    assert "toolset" not in grant().model_dump()


def test_the_live_count_follows_issue_and_revoke():
    registry = TokenRegistry()
    assert registry.live_count() == 0
    first, second = registry.issue(grant()), registry.issue(grant(kind="turn"))
    assert registry.live_count() == 2
    registry.revoke(first)
    registry.revoke(first)
    assert registry.live_count() == 1
    registry.revoke(second)
    assert registry.live_count() == 0
