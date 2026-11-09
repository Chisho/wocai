"""The checks of sandbox mode that need no Copilot: `check_lists` (stop 2 of
SPEC §5) and the copy of the sign-in keys (`login_keys`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.copilot_helpers import VENV_SCRIPTS
from wocai.copilot.sandbox import STOP_PREFIX, Sandboxed, SandboxRefused, SandboxWatch, check_lists, fixed_roots
from wocai.store.attempts import login_keys


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "projects" / "demo"
    (root / "files").mkdir(parents=True)
    (root / "files" / "a.md").write_text("a", encoding="utf-8")
    (root / "canvas.json").write_text("{}", encoding="utf-8")
    return root


def lists(project: Path, **changes) -> Sandboxed:
    fields = {"readwrite": ("files",), "readonly": (), "files": ("files/a.md",)}
    fields.update(changes)
    return Sandboxed(project=project, **fields)


def test_the_lists_that_pass(project):
    fixed = fixed_roots(VENV_SCRIPTS)
    readwrite, readonly = check_lists(lists(project), fixed, ())
    assert readwrite == [project / "files"]
    assert readonly == [*fixed, project / "files" / "a.md"]


def test_a_read_write_path_that_is_a_file_is_refused(project):
    with pytest.raises(SandboxRefused, match="is not a folder"):
        check_lists(lists(project, readwrite=("canvas.json",)), (), ())


def test_a_files_entry_that_is_a_folder_is_refused(project):
    with pytest.raises(SandboxRefused, match="is not a file"):
        check_lists(lists(project, files=("files",)), (), ())


def test_a_fixed_root_that_is_not_a_folder_is_refused(project, tmp_path):
    (tmp_path / "not a folder").write_text("x", encoding="utf-8")
    with pytest.raises(SandboxRefused) as refused:
        check_lists(lists(project), (tmp_path / "not a folder",), ())
    assert str(refused.value).startswith(STOP_PREFIX)


@pytest.mark.parametrize("wide", ["drive", "home", "holds the home", "holds the project", "holds the attempts"])
def test_a_fixed_root_that_opens_too_much_is_refused(project, tmp_path, wide):
    """Security review L2 and its re-review: a drive root, or a folder that
    holds the home folder, the project or the attempt folders, is never a
    fixed root."""
    attempts = tmp_path / "config" / "attempts" / "0123456789abcdef"
    (attempts / "calls").mkdir(parents=True)
    root = {
        "drive": Path(project.resolve().anchor),
        "home": Path.home().resolve(),
        "holds the home": Path.home().resolve().parent,
        "holds the project": (tmp_path / "projects").resolve(),
        "holds the attempts": (tmp_path / "config").resolve(),
    }[wide]
    with pytest.raises(SandboxRefused, match="would open too much"):
        check_lists(lists(project), (root,), (attempts / "calls",))


def test_the_sign_in_keys_and_nothing_else(tmp_path):
    (tmp_path / "config.json").write_text(
        "\ufeff// a comment of Copilot\n"
        + json.dumps(
            {
                "loggedInUsers": [{"host": "https://github.com", "login": "ana"}],
                "lastLoggedInUser": {"host": "https://github.com", "login": "ana"},
                "trustedFolders": ["D:/x"],
            }
        ),
        encoding="utf-8",
    )
    assert login_keys(tmp_path) == {
        "loggedInUsers": [{"host": "https://github.com", "login": "ana"}],
        "lastLoggedInUser": {"host": "https://github.com", "login": "ana"},
    }


@pytest.mark.parametrize(
    "content",
    [
        "[1, 2]",
        "not json",
        json.dumps({"loggedInUsers": "ana", "lastLoggedInUser": {"login": {"token": "x"}}}),
        json.dumps({"loggedInUsers": [{"login": "ana", "token": 7}], "lastLoggedInUser": ["ana"]}),
    ],
)
def test_sign_in_keys_of_a_shape_that_wocai_does_not_know_are_not_copied(tmp_path, content):
    (tmp_path / "config.json").write_text(content, encoding="utf-8")
    assert login_keys(tmp_path) == {}


def test_no_sign_in_file_gives_no_keys(tmp_path):
    assert login_keys(tmp_path) == {}



# -- stop 4 and stop 6: the compare of one policy file ------------------------


def watch_for(tmp_path: Path) -> SandboxWatch:
    home = tmp_path / "attempt" / "home"
    return SandboxWatch(
        home=home,
        readwrite=[tmp_path / "p" / "files", tmp_path / "attempt" / "calls"],
        readonly=[tmp_path / "venv", tmp_path / "p" / "canvas.json"],
        read_policies=lambda: [],
    )


def policy(tmp_path: Path, *, readwrite=(), readonly=(), denied=()) -> bytes:
    home = tmp_path / "attempt" / "home"
    session = home / "session-state" / "s1"
    return json.dumps({
        "version": "1.0.0",
        "filesystem": {
            "readwritePaths": [str(tmp_path / "p" / "files"), str(tmp_path / "attempt" / "calls"),
                               str(session / "files"), *readwrite],
            "readonlyPaths": [str(tmp_path / "venv"), str(tmp_path / "p" / "canvas.json"),
                              str(session / "events.jsonl"), str(home / "logs"), *readonly],
            "deniedPaths": list(denied),
        },
    }).encode("utf-8")


def test_a_policy_with_the_lists_and_what_copilot_adds_passes(tmp_path):
    builtin = r"C:\Users\x\AppData\Local\copilot\pkg\win32-x64\1.0.107\builtin"
    assert watch_for(tmp_path).compare("p.json", policy(tmp_path, readonly=[builtin])) is None


def test_another_spelling_of_a_listed_path_passes(tmp_path):
    data = policy(tmp_path).replace(b"canvas.json", b"CANVAS.JSON")
    assert watch_for(tmp_path).compare("p.json", data) is None


@pytest.mark.parametrize(
    "changes, words",
    [
        ({"readwrite": [r"C:\Users\x\Documents"]}, "a path that Wocai did not list"),
        ({"readonly": [r"C:\Users\x\.ssh"]}, "a path that Wocai did not list"),
        ({"readwrite": [r"C:\Users\x\AppData\Local\copilot\pkg\builtin"]}, "a path that Wocai did not list"),
        ({"readonly": [r"C:\Tools\builtin"]}, "a path that Wocai did not list"),
        ({"denied": [r"C:\x"]}, "denies paths"),
    ],
)
def test_a_policy_that_is_not_wocais_is_a_stop(tmp_path, changes, words):
    reason = watch_for(tmp_path).compare("p.json", policy(tmp_path, **changes))
    assert reason is not None and reason.startswith("Sandbox stop (the policy): ") and words in reason


def test_a_policy_without_a_listed_path_is_a_stop(tmp_path):
    data = policy(tmp_path).replace(json.dumps(str(tmp_path / "venv"))[1:-1].encode(), b"C:\\\\other")
    reason = watch_for(tmp_path).compare("p.json", data)
    assert reason is not None and ("does not hold" in reason or "did not list" in reason)


@pytest.mark.parametrize("data", [b"", b"not json", b"[]", b'{"filesystem": 3}'])
def test_a_policy_file_that_cannot_be_read_is_a_stop(tmp_path, data):
    reason = watch_for(tmp_path).compare("p.json", data)
    assert reason is not None and "cannot be read" in reason


@pytest.mark.parametrize(
    "line, stops",
    [
        ("Error: sandbox is not available on this version of Windows", True),
        ("warning: --sandbox was ignored", True),
        ("Failed to start sandbox: access denied", True),
        ("Session exported to D:\\x\\session.md", False),
        ("sandbox denial capture finalized", False),
    ],
)
def test_stop_3_reads_a_line_that_says_the_sandbox_is_not_there(tmp_path, line, stops):
    assert (watch_for(tmp_path).stderr_line(line) is not None) is stops
