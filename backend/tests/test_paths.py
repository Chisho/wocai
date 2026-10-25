import os
from pathlib import Path

import pytest

from wocai.store.paths import (
    CANVAS_FILE,
    CANVAS_TMP_FILE,
    MAX_RELPATH_BYTES,
    PathError,
    assert_writable,
    normalize_relpath,
    resolve_in_project,
    slugify,
    validate_project_id,
    validate_segment,
)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "projects" / "demo"
    (root / "files").mkdir(parents=True)
    return root


def test_resolves_an_ordinary_relative_path(project):
    resolved = resolve_in_project(project, "files/spec.pdf")
    assert resolved == (project / "files" / "spec.pdf").resolve()


def test_resolves_a_path_whose_parents_do_not_exist_yet(project):
    resolved = resolve_in_project(project, "agents/extractor/soul.md")
    assert resolved == (project / "agents" / "extractor" / "soul.md").resolve()


@pytest.mark.parametrize(
    "bad",
    [
        "../escape.txt",
        "files/../../escape.txt",
        "files/sub/../../../outside.txt",
        "/etc/passwd",
        "..",
    ],
)
def test_rejects_traversal_and_absolute_paths(project, bad):
    with pytest.raises(PathError):
        resolve_in_project(project, bad)


@pytest.mark.parametrize(
    "bad",
    [
        "a<b.md",
        "a>b.md",
        'a"b.md',
        "a|b.md",
        "a?b.md",
        "a*b.md",
        "a\\b.md",
        "C:/Windows/system32",
        "trailing.md ",
        "trailing.md.",
        "con.md",
        "NUL",
        "LPT1.py",
        "aux",
    ],
)
def test_rejects_names_that_are_illegal_on_windows(project, bad):
    with pytest.raises(PathError) as exc:
        resolve_in_project(project, bad)
    assert exc.value.code == "invalid_name"


@pytest.mark.parametrize("bad", ["a/b.txt", "sub/dir", "x" * 256])
def test_rejects_a_name_that_is_a_path_or_too_long(bad):
    """These arrive as single user-supplied names — an uploaded filename, an
    agent name — where a separator or an over-long name would otherwise reach
    the filesystem and raise an untyped OSError instead of a PathError."""
    with pytest.raises(PathError) as exc:
        validate_segment(bad)
    assert exc.value.code == "invalid_name"


def test_accepts_a_name_at_the_length_limit():
    assert validate_segment("x" * 255) is None


def test_rejects_a_symlink_that_escapes_the_project(project, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("s", encoding="utf-8")
    try:
        os.symlink(outside, project / "files" / "link", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted on this host; the container run covers this")
    with pytest.raises(PathError) as exc:
        resolve_in_project(project, "files/link/secret.txt")
    assert exc.value.code == "path_outside_project"


@pytest.mark.parametrize(
    "owned",
    [
        "canvas.json",
        "history",
        "history/log.jsonl",
        # write_canvas renames this onto canvas.json. Anything else occupying
        # the name breaks every later write on the project permanently: a
        # directory there can neither be written to nor replaced, so mutations
        # fail forever while reads keep succeeding.
        ".canvas.json.tmp",
        ".canvas.json.tmp/x.md",
        ".CANVAS.JSON.TMP",
        "assistant",
        "assistant/transcript.md",
        "ASSISTANT/x",
    ],
)
def test_refuses_writes_to_store_owned_paths(project, owned):
    with pytest.raises(PathError) as exc:
        assert_writable(project, owned)
    assert exc.value.code == "store_owned"


@pytest.mark.parametrize(
    "owned",
    ["Canvas.json", "CANVAS.JSON", "cAnVaS.json", "History", "HISTORY/log.jsonl", "History/x"],
)
def test_refuses_store_owned_paths_whatever_their_case(project, owned):
    """projects/ is a Windows bind mount: "Canvas.json" IS "canvas.json".

    A case-sensitive check here lets a caller write the canvas registry through
    the generic file route, defeating the one-write-path invariant.
    """
    with pytest.raises(PathError) as exc:
        assert_writable(project, owned)
    assert exc.value.code == "store_owned"


def test_refuses_a_store_owned_file_reached_through_a_filesystem_alias(project):
    """The second gate: any alias the OS honours resolves onto the real path.

    On Windows an NTFS 8.3 short name (CANVAS~1.JSO) names canvas.json; the
    string gate cannot see that, the resolved-path gate can. Skipped where the
    filesystem generates no such alias — the Linux container does not.
    """
    (project / "canvas.json").write_text("{}", encoding="utf-8")
    alias = project / "CANVAS~1.JSO"
    if not alias.exists():
        pytest.skip("filesystem generates no 8.3 alias here")
    with pytest.raises(PathError) as exc:
        assert_writable(project, "CANVAS~1.JSO")
    assert exc.value.code == "store_owned"


def test_allows_writes_to_ordinary_paths(project):
    assert assert_writable(project, "agents/extractor/soul.md") is None


@pytest.mark.parametrize("ordinary", ["canvas.json.bak", "historyof/x.md", "canvas.jsonx"])
def test_allows_paths_that_merely_resemble_store_owned_ones(project, ordinary):
    """The guard matches whole first segments, not prefixes."""
    assert assert_writable(project, ordinary) is None


@pytest.mark.parametrize("bad", ["//server/share/x", "C:foo", "\\\\server\\share\\x"])
def test_rejects_unc_and_drive_relative_paths(project, bad):
    """These are rejected today via the illegal-character rule. Pinned so that
    narrowing _ILLEGAL_CHARS later cannot silently open them up."""
    with pytest.raises(PathError):
        resolve_in_project(project, bad)


@pytest.mark.parametrize("empty", ["", "."])
def test_an_empty_or_dot_path_resolves_to_the_project_root(project, empty):
    """Documented on purpose: callers expecting a leaf file must check for a
    directory. Not a confinement break — the root is inside the project."""
    assert resolve_in_project(project, empty) == project.resolve()


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Extractor Agent", "extractor-agent"),
        ("  Spaced  Out  ", "spaced-out"),
        ("Ünïcode Ünits", "unicode-units"),
        ("café-notes", "cafe-notes"),
        ("weird!!chars??", "weird-chars"),
        ("--leading-and-trailing--", "leading-and-trailing"),
    ],
)
def test_slugify_produces_safe_lowercase_names(raw, expected):
    assert slugify(raw) == expected


def test_slugify_rejects_a_name_with_nothing_usable_left():
    with pytest.raises(PathError) as exc:
        slugify("!!!")
    assert exc.value.code == "invalid_name"


def test_the_canvas_temp_name_is_derived_from_the_canvas_name(project):
    """Two literals would drift; a drift here is silent until a write lands on it.

    Ownership is asserted through assert_writable rather than through the
    private owned-name set: the set is an implementation detail, and refusing
    the write is the property that actually protects write_canvas.
    """
    assert CANVAS_TMP_FILE == f".{CANVAS_FILE}.tmp"
    with pytest.raises(PathError) as exc:
        assert_writable(project, CANVAS_TMP_FILE)
    assert exc.value.code == "store_owned"


def test_the_assistant_memory_file_is_writable_and_nothing_else_in_assistant_is(project):
    """TASK-048 (CR-005 delta 15): the one human-writable file in the
    store-owned assistant/ folder, exempted by exact resolved path."""
    assert_writable(project, "assistant/memory.md")
    for refused in ("assistant/transcript.md", "assistant/x.md", "assistant/memory.md/x", "assistant/../assistant/transcript.md", "ASSISTANT/MEMORY.MD/../transcript.md"):
        with pytest.raises(PathError):
            assert_writable(project, refused)


def test_a_symlink_at_the_memory_path_that_escapes_is_refused(project, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("x", encoding="utf-8")
    (project / "assistant").mkdir(exist_ok=True)
    (project / "assistant" / "memory.md").symlink_to(outside)
    with pytest.raises(PathError):
        assert_writable(project, "assistant/memory.md")


def test_a_symlinked_assistant_folder_does_not_route_the_memory_write_elsewhere(project):
    """Fix round 1: `assistant -> history` must not turn a memory write into
    history/memory.md. The resolved path is compared with a plain join on
    the resolved root, so any link on the path breaks the equality."""
    (project / "history").mkdir()
    os.symlink(project / "history", project / "assistant", target_is_directory=True)
    with pytest.raises(PathError) as exc:
        assert_writable(project, "assistant/memory.md")
    assert exc.value.code == "store_owned"


def test_a_leaf_link_from_the_memory_name_to_the_transcript_is_refused(project):
    (project / "assistant").mkdir()
    (project / "assistant" / "transcript.md").write_text("t", encoding="utf-8")
    os.symlink(project / "assistant" / "transcript.md", project / "assistant" / "memory.md")
    with pytest.raises(PathError) as exc:
        assert_writable(project, "assistant/memory.md")
    assert exc.value.code == "store_owned"


@pytest.mark.parametrize("bad", [".wocai-staging", ".hidden", ".x-2"])
def test_a_project_id_never_starts_with_a_dot(bad):
    with pytest.raises(PathError) as exc:
        validate_project_id(bad)
    assert exc.value.code == "invalid_name"


def test_slugify_never_makes_a_dot():
    assert slugify(".hidden project") == "hidden-project"


# -- Pass 8 T9 fix round 1 (security Low-2, Low-3) -------------------------


@pytest.mark.skipif(os.name != "posix", reason="symlinks; the container run covers this")
@pytest.mark.parametrize("target", ["loop", "other"])
def test_a_link_loop_is_refused_as_a_link(project, target):
    """Path.resolve() raises RuntimeError (Python 3.12) or OSError ELOOP on
    a loop. It is a link refusal, not an error of the server."""
    os.symlink(target, project / "files" / "loop")
    if target == "other":
        os.symlink("loop", project / "files" / "other")
    with pytest.raises(PathError) as exc:
        resolve_in_project(project, "files/loop")
    assert exc.value.code == "path_outside_project"
    assert exc.value.message == (
        "'files/loop' goes through a symbolic link loop; the project store does not follow links"
    )


def test_a_relpath_over_4096_bytes_is_refused_before_it_is_parsed():
    assert MAX_RELPATH_BYTES == 4096
    exact = "files/" + "a/" * ((MAX_RELPATH_BYTES - 7) // 2) + "b"
    exact += "c" * (MAX_RELPATH_BYTES - len(exact))
    assert len(exact.encode("utf-8")) == MAX_RELPATH_BYTES
    normalize_relpath(exact)
    for long in (exact + "d", "files/" + "é" * 2046):
        with pytest.raises(PathError) as exc:
            normalize_relpath(long)
        assert exc.value.code == "invalid_name"
        assert exc.value.message.endswith("bytes in UTF-8; the limit for a path is 4096 bytes")
        assert len(exc.value.message) < 300, "the message does not hold the whole path"
    with pytest.raises(PathError) as exc:
        normalize_relpath("files/" + "\udc80" * 2100)
    assert exc.value.code == "invalid_name"
