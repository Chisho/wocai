# Wocai Phase 1 (Skeleton) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a project by hand on a canvas — agent, workflow, stages, wiring,
dropped files — restart the container, and have everything persist and
reconstruct from disk. No LLM anywhere in this phase.

**Architecture:** A FastAPI backend whose only disk-touching package is
`wocai.store`. Every HTTP route builds a typed `Command` and hands it to
`store.apply(cmd, author)` — one write path, so Phase 4 history and Phase 3
Assistant tools hook in at a single point. `canvas.json` holds only node
positions, edge wiring and the node-id → path registry; everything else (labels,
status, stage order) is derived from disk at read time. A React + React Flow
frontend mirrors server state verbatim in a Zustand store and replaces it
wholesale on reconnect.

**Tech Stack:** Python 3.12, FastAPI, uvicorn, pydantic v2, pytest,
pytest-asyncio, httpx · React 18, TypeScript, Vite, React Flow, Zustand,
CodeMirror 6, vitest · Docker Compose (dev).

**Spec:** [`Wocai/SPEC.md`](../../Wocai/SPEC.md) — authoritative. Sections
governing this phase: §2 (object model), §3 (file contract), §4 (canvas/UI),
§9 (architecture), §10 (deployment), §11 (rails), §12 (error handling),
§13 (testing), §15 (build order). Supporting context:
[`.docs/architecture.md`](../architecture.md), `.claude/rules/rules.md`.

## Global Constraints

- **No git in this repository, ever.** Tasks end with a *checkpoint* (run the
  full suite), never a commit. Do not run `git init`, `git add` or `git commit`.
- **Python 3.12** in the container image; `requires-python = ">=3.12"` so
  host-side pytest on 3.13 also works. **The container is the source of truth
  for test results.**
- **`wocai.store` is the only package that may call `open()`, `pathlib` write
  methods, `os.replace`, `shutil`, or `os.mkdir`.** Any such call in `api/`,
  `main.py`, or `hub.py` is a defect. Tests may use `tmp_path` freely.
- **Every mutating route takes `author: Author = Depends(current_author)` and
  passes it to `store.apply`.** No exceptions — this is the inert auth seam.
- **No secrets in project folders.** Phase 1 writes nothing to `/data/config`.
- **Stage folders are numbered with gaps** (`10-`, `20-`, `30-`). Reordering
  renumbers folders.
- **Never create empty packages for later phases.** No `runtime/`, no `models/`.
- **`{{TODO: ...}}` is reserved project vocabulary** meaning "stop and ask the
  user". Never use that marker inside generated file stubs.
- **Paths in API calls travel as query parameters** (`?path=...`), never as
  path segments.
- Error responses use one envelope: `{"error": {"code", "message", "detail"}}`
  with codes `path_outside_project`, `invalid_name`, `store_owned`,
  `name_conflict`, `invalid_edge`, `not_found`.

---

## File Structure

**Backend** — `backend/wocai/`

| File | Responsibility |
|---|---|
| `settings.py` | env-driven roots: `/data/projects`, `/data/config` |
| `main.py` | app factory, router mounting, exception handlers |
| `hub.py` | WebSocket connection registry, per-project `seq`, broadcast |
| `api/deps.py` | `current_author()` — the inert auth seam |
| `api/projects.py` | project lifecycle routes |
| `api/objects.py` | agent / stage / script / output routes |
| `api/files.py` | file read, write, delete, multipart import |
| `api/graph.py` | node move/repoint/delete, edge create/delete |
| `api/ws.py` | `/ws` endpoint |
| `store/paths.py` | path resolution + confinement. **The security gate.** |
| `store/canvas.py` | `canvas.json` models, atomic read/write, edge legality |
| `store/layout.py` | folder conventions, stage numbering arithmetic |
| `store/scaffold.py` | project / agent / stage folder creation + stubs |
| `store/commands.py` | `Command` types and their handlers |
| `store/store.py` | `ProjectStore`: `apply()`, read model, per-project lock |

**Frontend** — `frontend/src/`

| File | Responsibility |
|---|---|
| `api/types.ts` | types mirroring the server's wire format |
| `api/client.ts` | REST calls, error-envelope unwrapping |
| `api/ws.ts` | WebSocket client, backoff reconnect, resync trigger |
| `store/canvasStore.ts` | Zustand: server state verbatim + drag positions |
| `projects/ProjectPicker.tsx` | list / create / rename / delete projects |
| `canvas/Canvas.tsx` | React Flow surface, drop target, selection |
| `canvas/Palette.tsx` | the six object types, drag-to-create |
| `canvas/nodes/*.tsx` | one component per node type + missing-file state |
| `inspector/Inspector.tsx` | selection-driven panel |
| `inspector/FileEditor.tsx` | CodeMirror 6 for `.md` / `.py` |

**Root:** `Dockerfile` (dev target), `docker-compose.dev.yml`, `projects/`,
`config/`.

---

## Task 1: Repo skeleton, Docker dev environment, health route

**Files:**
- Create: `backend/pyproject.toml`, `backend/wocai/__init__.py`,
  `backend/wocai/settings.py`, `backend/wocai/main.py`,
  `backend/wocai/api/__init__.py`, `Dockerfile`, `docker-compose.dev.yml`,
  `.dockerignore`, `projects/.keep`, `config/.keep`
- Test: `backend/tests/test_health.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `wocai.settings.Settings(projects_root: Path, config_root: Path,
  host_projects_path: str | None)`, `wocai.settings.load_settings() -> Settings`,
  `wocai.main.create_app() -> FastAPI`, `wocai.api.router: APIRouter` mounted at
  `/api`.

- [ ] **Step 1: Write the failing test**

`backend/tests/test_health.py`:

```python
import httpx

from wocai.main import create_app


async def test_health_reports_ok():
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
```

- [ ] **Step 2: Create `backend/pyproject.toml`**

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "wocai"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
  "fastapi>=0.115",
  "uvicorn[standard]>=0.32",
  "pydantic>=2.9",
  "python-multipart>=0.0.12",
]

[project.optional-dependencies]
dev = ["pytest>=8.3", "pytest-asyncio>=0.24", "httpx>=0.27"]

[tool.setuptools.packages.find]
include = ["wocai*"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
filterwarnings = [
  # Fires from FastAPI's own `fastapi/testclient.py` import line, not from our
  # code, and only once a test uses TestClient (the WebSocket transport test).
  # Narrowly matched on purpose: a blanket ignore would hide real warnings, and
  # "output pristine" is a check this plan applies to every task. Revisit when
  # the project moves to httpx2.
  "ignore:Using `httpx` with `starlette.testclient` is deprecated",
]
```

`asyncio_mode = "auto"` is why the async tests in this plan need no
`@pytest.mark.asyncio` decorator.

- [ ] **Step 3: Run the test to verify it fails**

Run: `cd backend && pytest tests/test_health.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.main'`

- [ ] **Step 4: Write the minimal implementation**

`backend/wocai/__init__.py`: empty file.

`backend/wocai/settings.py`:

```python
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    projects_root: Path
    config_root: Path
    host_projects_path: str | None


def load_settings() -> Settings:
    return Settings(
        projects_root=Path(os.environ.get("WOCAI_PROJECTS_ROOT", "/data/projects")),
        config_root=Path(os.environ.get("WOCAI_CONFIG_ROOT", "/data/config")),
        host_projects_path=os.environ.get("WOCAI_HOST_PROJECTS_PATH") or None,
    )
```

`backend/wocai/api/__init__.py`:

```python
from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
```

`backend/wocai/main.py`:

```python
from fastapi import FastAPI

from wocai.api import router
from wocai.settings import load_settings


def create_app() -> FastAPI:
    app = FastAPI(title="Wocai", version="0.1.0")
    app.state.settings = load_settings()
    app.include_router(router, prefix="/api")
    return app


app = create_app()
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `cd backend && pytest tests/test_health.py -v`
Expected: PASS

- [ ] **Step 6: Write the Docker dev environment**

`Dockerfile`:

```dockerfile
FROM python:3.12-slim AS dev

RUN useradd --create-home --uid 1000 wocai

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app/backend

# Install against package metadata only, so the later bind mount of ./backend
# overlays real source at the same path without needing a reinstall.
COPY backend/pyproject.toml ./pyproject.toml
RUN mkdir -p wocai && touch wocai/__init__.py \
    && pip install --no-cache-dir -e ".[dev]"

RUN mkdir -p /data/projects /data/config && chown -R wocai:wocai /data /app

USER wocai

CMD ["uvicorn", "wocai.main:app", "--host", "0.0.0.0", "--port", "8700", "--reload"]
```

`docker-compose.dev.yml`:

```yaml
services:
  backend:
    build:
      context: .
      dockerfile: Dockerfile
      target: dev
    environment:
      WOCAI_PROJECTS_ROOT: /data/projects
      WOCAI_CONFIG_ROOT: /data/config
    ports:
      - "127.0.0.1:8700:8700"
    volumes:
      - ./backend:/app/backend
      - ./projects:/data/projects
      - ./config:/data/config
```

`.dockerignore`:

```
**/node_modules
**/__pycache__
**/.pytest_cache
frontend/dist
projects
config
archive
.docs
.claude
```

Create empty `projects/.keep` and `config/.keep` so the bind-mount sources exist.

- [ ] **Step 7: Verify the health route inside the container**

Run: `docker compose -f docker-compose.dev.yml up --build -d`
Run: `curl http://127.0.0.1:8700/api/health`
Expected: `{"status":"ok"}`

- [ ] **Step 8: Verify pytest runs inside the container**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: 1 passed

If this fails with an import error, the editable install did not survive the
bind mount — check that `WORKDIR` and the mount target are both `/app/backend`.

- [ ] **Step 9: Checkpoint**

Run: `cd backend && pytest -v` and
`docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: both green. No commit — this repository does not use git.

---

## Task 2: Path confinement

The security gate every later task sits on. Built first, deliberately
over-tested.

**Files:**
- Create: `backend/wocai/store/__init__.py`, `backend/wocai/store/paths.py`
- Test: `backend/tests/test_paths.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `PathError(code: str, message: str)` — carries `.code` and `.message`
  - `validate_segment(segment: str) -> None`
  - `normalize_relpath(relpath: str) -> PurePosixPath`
  - `resolve_in_project(project_root: Path, relpath: str) -> Path`
  - `assert_writable(project_root: Path, relpath: str) -> None`
  - `slugify(name: str) -> str`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_paths.py`:

```python
import os
from pathlib import Path

import pytest

from wocai.store.paths import (
    PathError,
    assert_writable,
    resolve_in_project,
    slugify,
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


@pytest.mark.parametrize("owned", ["canvas.json", "history", "history/log.jsonl"])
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd backend && pytest tests/test_paths.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.store'`

- [ ] **Step 3: Write the implementation**

`backend/wocai/store/__init__.py`: empty file.

`backend/wocai/store/paths.py`:

```python
from __future__ import annotations

import re
import unicodedata
from pathlib import Path, PurePosixPath


class PathError(Exception):
    """Raised when a path or name fails validation. `code` maps to the API envelope."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


_ILLEGAL_CHARS = set('<>:"|?*\\') | {chr(i) for i in range(32)}
_RESERVED_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
# One filesystem path component may not exceed this on NTFS or ext4.
MAX_SEGMENT_LENGTH = 255

# Top-level names the store owns; nothing else may write them. Compared
# case-folded: projects/ is a Windows bind mount, where "Canvas.json" and
# "canvas.json" are the same file, so a case-sensitive check is a bypass.
_STORE_OWNED = {"canvas.json", "history"}


def validate_segment(segment: str) -> None:
    """Reject a path segment that is unsafe or not portable to Windows.

    projects/ is a Windows bind mount, so a name that cannot exist on the host
    makes the project non-portable — defeating the file-first contract (SPEC §3).

    A segment contains no separator by definition. Checking that here rather
    than at each call site closes the whole class: callers that validate a
    single user-supplied name (an uploaded filename, an agent name, an output
    filename) would otherwise let "a/b" through and fail later with an untyped
    filesystem error instead of a PathError.
    """
    if segment in ("", ".", ".."):
        raise PathError("invalid_name", f"Illegal path segment: {segment!r}")
    if "/" in segment:
        raise PathError("invalid_name", f"{segment!r} is a path, not a single name")
    if len(segment) > MAX_SEGMENT_LENGTH:
        raise PathError(
            "invalid_name",
            f"Name is {len(segment)} characters; the limit is {MAX_SEGMENT_LENGTH}",
        )
    if any(ch in _ILLEGAL_CHARS for ch in segment):
        raise PathError("invalid_name", f"{segment!r} contains a character illegal on Windows")
    if segment != segment.rstrip(" ."):
        raise PathError("invalid_name", f"{segment!r} ends with a dot or a space")
    if segment.split(".")[0].upper() in _RESERVED_NAMES:
        raise PathError("invalid_name", f"{segment!r} is a reserved Windows device name")


def normalize_relpath(relpath: str) -> PurePosixPath:
    if relpath.startswith("/"):
        raise PathError("path_outside_project", "Absolute paths are not allowed")
    candidate = PurePosixPath(relpath)
    if candidate.is_absolute():
        raise PathError("path_outside_project", "Absolute paths are not allowed")
    for segment in candidate.parts:
        validate_segment(segment)
    return candidate


def resolve_in_project(project_root: Path, relpath: str) -> Path:
    """Resolve `relpath` inside `project_root`, or raise. Fails closed.

    resolve() follows symlinks, so the containment check below also rejects a
    symlink inside the project that points outside it.
    """
    relative = normalize_relpath(relpath)
    root = project_root.resolve()
    resolved = (root / relative).resolve()
    if resolved != root and root not in resolved.parents:
        raise PathError("path_outside_project", f"{relpath!r} resolves outside the project")
    return resolved


def assert_writable(project_root: Path, relpath: str) -> None:
    """Refuse writes to store-owned paths (canvas.json, history/).

    Two gates, because a name is not a file.

    The casefold check catches the ordinary case and is the only gate that can
    work for a path that does not exist yet. It has to be case-insensitive:
    projects/ is a Windows bind mount, and the container really does see
    "CANVAS.JSON" and "canvas.json" as one file (verified through the mount).

    The resolved-path check then delegates aliasing to the operating system.
    Any alias the filesystem honours — a case variant, an NTFS 8.3 short name
    like CANVAS~1.JSO, anything a future filesystem invents — collapses onto
    the same real path once resolved, and is refused. Matching the supplied
    string alone is not enough: "two names, one file" is an open-ended family,
    and a security gate cannot enumerate it.
    """
    relative = normalize_relpath(relpath)
    if relative.parts and relative.parts[0].casefold() in _STORE_OWNED:
        raise PathError(
            "store_owned",
            f"{relative.parts[0]} is managed by the project store and cannot be written directly",
        )
    resolved = resolve_in_project(project_root, relpath)
    root = project_root.resolve()
    for owned in _STORE_OWNED:
        target = (root / owned).resolve()
        if resolved == target or target in resolved.parents:
            raise PathError(
                "store_owned",
                f"{relpath!r} resolves to {owned}, which the project store manages",
            )


def slugify(name: str) -> str:
    """Fold a display name down to a safe folder name: [a-z0-9-]."""
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    if not slug:
        raise PathError("invalid_name", f"{name!r} contains no usable characters")
    validate_segment(slug)
    return slug
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd backend && pytest tests/test_paths.py -v`
Expected: all PASS (the symlink test may SKIP on the Windows host)

- [ ] **Step 5: Verify in the container, where the symlink test actually runs**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_paths.py -v`
Expected: all PASS, including `test_rejects_a_symlink_that_escapes_the_project`

- [ ] **Step 6: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: green.

---
## Task 3: `canvas.json` model, atomic write, edge legality

**Files:**
- Create: `backend/wocai/store/canvas.py`
- Test: `backend/tests/test_canvas.py`

**Interfaces:**
- Consumes: `wocai.store.paths.PathError`
- Produces:
  - `NodeType = Literal["input","agent","workflow","stage","script","output"]`
  - `EdgeType = Literal["data_in","data_out","chain","attach"]`
  - `Position(x: float, y: float)`
  - `Node(id, type, path, position: Position | None, parent: str | None)`
  - `Edge(id, source, target, type)`
  - `Canvas(version: int, nodes: list[Node], edges: list[Edge])` with
    `.node(node_id) -> Node | None`
  - `new_id(prefix: str) -> str`
  - `read_canvas(project_root: Path) -> Canvas`
  - `write_canvas(project_root: Path, canvas: Canvas) -> None`
  - `validate_edge(canvas, source_id, target_id, edge_type) -> None`
  - `CANVAS_FILE = "canvas.json"`, `LEGAL_EDGES: dict[EdgeType, tuple[NodeType, NodeType]]`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_canvas.py`:

```python
from pathlib import Path

import pytest

from wocai.store.canvas import (
    Canvas,
    Edge,
    Node,
    Position,
    new_id,
    read_canvas,
    validate_edge,
    write_canvas,
)
from wocai.store.paths import PathError


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "demo"
    root.mkdir()
    return root


def test_round_trips_nodes_and_edges(project):
    canvas = Canvas(
        nodes=[
            Node(id="n_in", type="input", path="files/spec.pdf", position=Position(x=10, y=20)),
            Node(id="n_ag", type="agent", path="agents/extractor", position=Position(x=200, y=20)),
        ],
        edges=[Edge(id="e_1", source="n_in", target="n_ag", type="data_in")],
    )
    write_canvas(project, canvas)
    assert read_canvas(project) == canvas


def test_a_stage_node_serializes_without_a_position(project):
    canvas = Canvas(
        nodes=[
            Node(
                id="n_st",
                type="stage",
                path="agents/extractor/workflow/10-extract",
                parent="n_wf",
            )
        ]
    )
    write_canvas(project, canvas)
    raw = (project / "canvas.json").read_text(encoding="utf-8")
    assert "position" not in raw
    assert read_canvas(project).nodes[0].parent == "n_wf"


def test_write_leaves_no_temporary_file_behind(project):
    write_canvas(project, Canvas())
    assert [p.name for p in project.iterdir()] == ["canvas.json"]


def test_write_replaces_previous_content_atomically(project):
    write_canvas(project, Canvas(nodes=[Node(id="n_a", type="input", path="files/a.txt")]))
    write_canvas(project, Canvas(nodes=[Node(id="n_b", type="input", path="files/b.txt")]))
    assert [n.id for n in read_canvas(project).nodes] == ["n_b"]


def test_new_id_is_prefixed_and_unique():
    first, second = new_id("n"), new_id("n")
    assert first.startswith("n_") and second.startswith("n_")
    assert first != second


@pytest.fixture
def wired() -> Canvas:
    return Canvas(
        nodes=[
            Node(id="n_in", type="input", path="files/spec.pdf"),
            Node(id="n_ag", type="agent", path="agents/extractor"),
            Node(id="n_out", type="output", path="agents/extractor/runs/r1/report.md"),
            Node(id="n_sc", type="script", path="agents/extractor/workflow/10-x/scripts/s.py"),
            Node(id="n_st", type="stage", path="agents/extractor/workflow/10-x", parent="n_wf"),
        ]
    )


@pytest.mark.parametrize(
    "source,target,edge_type",
    [
        ("n_in", "n_ag", "data_in"),
        ("n_ag", "n_out", "data_out"),
        ("n_out", "n_ag", "chain"),
        ("n_sc", "n_st", "attach"),
    ],
)
def test_accepts_the_four_legal_edge_shapes(wired, source, target, edge_type):
    assert validate_edge(wired, source, target, edge_type) is None


@pytest.mark.parametrize(
    "source,target,edge_type",
    [
        ("n_ag", "n_ag", "data_in"),
        ("n_in", "n_out", "data_in"),
        ("n_ag", "n_in", "data_out"),
        ("n_st", "n_sc", "attach"),
    ],
)
def test_rejects_illegal_edge_shapes(wired, source, target, edge_type):
    with pytest.raises(PathError) as exc:
        validate_edge(wired, source, target, edge_type)
    assert exc.value.code == "invalid_edge"


def test_rejects_a_duplicate_edge(wired):
    wired.edges.append(Edge(id="e_1", source="n_in", target="n_ag", type="data_in"))
    with pytest.raises(PathError) as exc:
        validate_edge(wired, "n_in", "n_ag", "data_in")
    assert exc.value.code == "invalid_edge"


def test_rejects_an_edge_to_a_node_that_does_not_exist(wired):
    with pytest.raises(PathError) as exc:
        validate_edge(wired, "n_in", "n_ghost", "data_in")
    assert exc.value.code == "not_found"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd backend && pytest tests/test_canvas.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.store.canvas'`

- [ ] **Step 3: Write the implementation**

`backend/wocai/store/canvas.py`:

```python
from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from wocai.store.paths import PathError

NodeType = Literal["input", "agent", "workflow", "stage", "script", "output"]
EdgeType = Literal["data_in", "data_out", "chain", "attach"]

# SPEC §2: the four typed edges, and the only node pairings each may connect.
LEGAL_EDGES: dict[EdgeType, tuple[NodeType, NodeType]] = {
    "data_in": ("input", "agent"),
    "data_out": ("agent", "output"),
    "chain": ("output", "agent"),
    "attach": ("script", "stage"),
}

CANVAS_FILE = "canvas.json"


class Position(BaseModel):
    x: float
    y: float


class Node(BaseModel):
    """A canvas node. Holds only what files cannot: identity, wiring, placement.

    Labels and status are derived from disk at read time and never stored here.
    Stage nodes carry `parent` and no `position` — they render inside their
    workflow node, and their order lives in the folder number prefix.
    """

    id: str
    type: NodeType
    path: str
    position: Position | None = None
    parent: str | None = None


class Edge(BaseModel):
    id: str
    source: str
    target: str
    type: EdgeType


class Canvas(BaseModel):
    version: int = 1
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)

    def node(self, node_id: str) -> Node | None:
        return next((n for n in self.nodes if n.id == node_id), None)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def read_canvas(project_root: Path) -> Canvas:
    return Canvas.model_validate_json(
        (project_root / CANVAS_FILE).read_text(encoding="utf-8")
    )


def write_canvas(project_root: Path, canvas: Canvas) -> None:
    """Write canvas.json atomically: temp file in the same directory, then replace."""
    target = project_root / CANVAS_FILE
    tmp = project_root / f".{CANVAS_FILE}.tmp"
    # newline="
" pins LF regardless of host OS: a project folder is meant to be
    # zipped, copied and git-ed between machines (SPEC §3), so its files must not
    # change line endings depending on where they were written.
    tmp.write_text(
        canvas.model_dump_json(indent=2, exclude_none=True),
        encoding="utf-8",
        newline="
",
    )
    os.replace(tmp, target)


def validate_edge(
    canvas: Canvas, source_id: str, target_id: str, edge_type: EdgeType
) -> None:
    source, target = canvas.node(source_id), canvas.node(target_id)
    if source is None or target is None:
        missing = source_id if source is None else target_id
        raise PathError("not_found", f"Edge endpoint {missing!r} does not exist")
    expected = LEGAL_EDGES[edge_type]
    if (source.type, target.type) != expected:
        raise PathError(
            "invalid_edge",
            f"{edge_type} must connect {expected[0]} to {expected[1]}, "
            f"not {source.type} to {target.type}",
        )
    if any(
        e.source == source_id and e.target == target_id and e.type == edge_type
        for e in canvas.edges
    ):
        raise PathError("invalid_edge", "That connection already exists")
```

Note the temp file is named `.canvas.json.tmp` — a dotfile in the same
directory, so `os.replace` stays on one filesystem and
`test_write_leaves_no_temporary_file_behind` sees only `canvas.json`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd backend && pytest tests/test_canvas.py -v`
Expected: all PASS

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: green.

---

## Task 4: Folder layout and stage numbering

Pure arithmetic and naming, no I/O. Isolated so the gap-numbering rules
(SPEC §2, §3) are testable without touching disk.

**Files:**
- Create: `backend/wocai/store/layout.py`
- Test: `backend/tests/test_layout.py`

**Interfaces:**
- Consumes: `wocai.store.paths.PathError`
- Produces:
  - `agent_dir(project_root: Path, agent: str) -> Path`
  - `workflow_dir(project_root: Path, agent: str) -> Path`
  - `parse_stage_folder(name: str) -> tuple[int, str]`
  - `stage_folder(number: int, slug: str) -> str`
  - `next_stage_number(existing: list[int]) -> int`
  - `insert_stage_number(existing: list[int], after: int | None) -> int | None`
    — `None` means no gap remains and the workflow must renumber
  - `renumber(slugs: list[str]) -> list[str]`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_layout.py`:

```python
import pytest

from wocai.store.layout import (
    insert_stage_number,
    next_stage_number,
    parse_stage_folder,
    renumber,
    stage_folder,
)
from wocai.store.paths import PathError


@pytest.mark.parametrize(
    "name,expected",
    [("10-extract", (10, "extract")), ("05-a", (5, "a")), ("120-long-name", (120, "long-name"))],
)
def test_parses_a_numbered_stage_folder(name, expected):
    assert parse_stage_folder(name) == expected


@pytest.mark.parametrize("name", ["extract", "-extract", "10extract", ""])
def test_rejects_a_folder_that_is_not_a_numbered_stage(name):
    with pytest.raises(PathError) as exc:
        parse_stage_folder(name)
    assert exc.value.code == "invalid_name"


def test_formats_a_stage_folder_with_two_digit_padding():
    assert stage_folder(10, "extract") == "10-extract"
    assert stage_folder(5, "a") == "05-a"
    assert stage_folder(120, "b") == "120-b"


def test_first_stage_is_numbered_ten():
    assert next_stage_number([]) == 10


def test_each_appended_stage_leaves_a_gap_of_ten():
    assert next_stage_number([10]) == 20
    assert next_stage_number([10, 20, 30]) == 40


def test_inserting_between_two_stages_takes_the_midpoint():
    assert insert_stage_number([10, 20], after=10) == 15


def test_inserting_after_the_last_stage_appends():
    assert insert_stage_number([10, 20], after=20) == 30


def test_inserting_at_the_front_halves_the_first_number():
    assert insert_stage_number([10, 20], after=None) == 5


def test_inserting_at_the_front_of_an_empty_workflow_starts_at_ten():
    assert insert_stage_number([], after=None) == 10


def test_signals_a_renumber_when_no_gap_remains_between_neighbours():
    assert insert_stage_number([10, 11], after=10) is None


def test_signals_a_renumber_when_no_gap_remains_at_the_front():
    assert insert_stage_number([1, 20], after=None) is None


def test_rejects_inserting_after_a_stage_that_does_not_exist():
    with pytest.raises(PathError) as exc:
        insert_stage_number([10, 20], after=15)
    assert exc.value.code == "not_found"


def test_renumber_restores_gaps_of_ten_in_the_given_order():
    assert renumber(["extract", "classify", "report"]) == [
        "10-extract",
        "20-classify",
        "30-report",
    ]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd backend && pytest tests/test_layout.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.store.layout'`

- [ ] **Step 3: Write the implementation**

`backend/wocai/store/layout.py`:

```python
from __future__ import annotations

import re
from pathlib import Path

from wocai.store.paths import PathError

_STAGE_RE = re.compile(r"^(\d+)-(.+)$")


def agent_dir(project_root: Path, agent: str) -> Path:
    return project_root / "agents" / agent


def workflow_dir(project_root: Path, agent: str) -> Path:
    return agent_dir(project_root, agent) / "workflow"


def parse_stage_folder(name: str) -> tuple[int, str]:
    match = _STAGE_RE.match(name)
    if match is None:
        raise PathError("invalid_name", f"{name!r} is not a numbered stage folder")
    return int(match.group(1)), match.group(2)


def stage_folder(number: int, slug: str) -> str:
    return f"{number:02d}-{slug}"


def next_stage_number(existing: list[int]) -> int:
    return max(existing) + 10 if existing else 10


def insert_stage_number(existing: list[int], after: int | None) -> int | None:
    """Number for a stage inserted after `after` (None inserts at the front).

    Returns None when the neighbours are adjacent and the workflow must be
    renumbered to open a gap.
    """
    ordered = sorted(existing)
    if after is None:
        if not ordered:
            return 10
        low, high = 0, ordered[0]
    else:
        if after not in ordered:
            raise PathError("not_found", f"No stage numbered {after}")
        index = ordered.index(after)
        if index + 1 == len(ordered):
            return after + 10
        low, high = after, ordered[index + 1]
    midpoint = (low + high) // 2
    return midpoint if low < midpoint < high else None


def renumber(slugs: list[str]) -> list[str]:
    """Restore gaps of ten across a whole workflow, preserving the given order."""
    return [stage_folder((i + 1) * 10, slug) for i, slug in enumerate(slugs)]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd backend && pytest tests/test_layout.py -v`
Expected: all PASS

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: green.

---

## Task 5: Scaffolding — project, agent and stage folders

**Files:**
- Create: `backend/wocai/store/scaffold.py`
- Test: `backend/tests/test_scaffold.py`

**Interfaces:**
- Consumes: `layout.workflow_dir`, `layout.stage_folder`, `canvas.write_canvas`,
  `canvas.Canvas`
- Produces:
  - `scaffold_project(project_root: Path) -> None`
  - `scaffold_agent(project_root: Path, agent: str) -> None`
  - `scaffold_stage(project_root: Path, agent: str, folder: str, title: str) -> None`
  - `SOUL_STUB`, `RULES_STUB`, `AGENT_JSON_STUB`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_scaffold.py`:

```python
import json
from pathlib import Path

import pytest

from wocai.store.canvas import read_canvas
from wocai.store.scaffold import scaffold_agent, scaffold_project, scaffold_stage


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "demo"
    scaffold_project(root)
    return root


def test_a_new_project_has_the_four_top_level_entries(project):
    assert sorted(p.name for p in project.iterdir()) == [
        "agents",
        "canvas.json",
        "files",
        "history",
    ]


def test_a_new_project_starts_with_an_empty_canvas(project):
    canvas = read_canvas(project)
    assert canvas.version == 1
    assert canvas.nodes == [] and canvas.edges == []


def test_a_new_agent_has_a_soul_a_config_a_workflow_and_a_workspace(project):
    scaffold_agent(project, "extractor")
    agent = project / "agents" / "extractor"
    assert (agent / "soul.md").is_file()
    assert (agent / "agent.json").is_file()
    assert (agent / "workflow").is_dir()
    assert (agent / "workspace").is_dir()
    assert (agent / "runs").is_dir()


def test_the_soul_stub_names_the_agent_and_carries_no_todo_marker(project):
    scaffold_agent(project, "extractor")
    soul = (project / "agents" / "extractor" / "soul.md").read_text(encoding="utf-8")
    assert soul.startswith("# extractor")
    assert "{{TODO" not in soul


def test_the_agent_config_records_no_model_and_no_budgets_yet(project):
    scaffold_agent(project, "extractor")
    config = json.loads((project / "agents" / "extractor" / "agent.json").read_text(encoding="utf-8"))
    assert config == {
        "model": None,
        "budgets": {"stage_token_budget": None, "max_iterations": None},
    }


def test_a_new_stage_has_rules_and_a_scripts_folder(project):
    scaffold_agent(project, "extractor")
    scaffold_stage(project, "extractor", "10-extract", "extract")
    stage = project / "agents" / "extractor" / "workflow" / "10-extract"
    assert (stage / "rules.md").is_file()
    assert (stage / "scripts").is_dir()


def test_the_rules_stub_titles_the_stage_and_carries_no_todo_marker(project):
    scaffold_agent(project, "extractor")
    scaffold_stage(project, "extractor", "10-extract", "extract")
    rules = (
        project / "agents" / "extractor" / "workflow" / "10-extract" / "rules.md"
    ).read_text(encoding="utf-8")
    assert rules.startswith("# Stage 10 — extract")
    assert "{{TODO" not in rules


def test_generated_files_use_lf_line_endings_on_every_platform(project):
    """SPEC §3: a project folder travels between machines. Its line endings
    must not depend on which OS scaffolded it."""
    scaffold_agent(project, "extractor")
    scaffold_stage(project, "extractor", "10-extract", "extract")
    for relative in (
        "canvas.json",
        "agents/extractor/soul.md",
        "agents/extractor/agent.json",
        "agents/extractor/workflow/10-extract/rules.md",
    ):
        raw = (project / relative).read_bytes()
        assert b"

" not in raw, f"{relative} was written with CRLF"


def test_scaffolding_does_not_overwrite_an_existing_soul(project):
    scaffold_agent(project, "extractor")
    soul = project / "agents" / "extractor" / "soul.md"
    soul.write_text("hand written", encoding="utf-8")
    scaffold_agent(project, "extractor")
    assert soul.read_text(encoding="utf-8") == "hand written"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd backend && pytest tests/test_scaffold.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.store.scaffold'`

- [ ] **Step 3: Write the implementation**

`backend/wocai/store/scaffold.py`:

```python
from __future__ import annotations

import json
from pathlib import Path

from wocai.store.canvas import Canvas, write_canvas
from wocai.store.layout import agent_dir, parse_stage_folder, workflow_dir

SOUL_STUB = """# {name}

## Who this agent is

Describe the agent's identity and the job it exists to do.

## Style

How it works and how it communicates.

## Standing constraints

Rules that apply in every stage, without exception.
"""

RULES_STUB = """# Stage {number} — {title}

## Goal

What this stage must accomplish.

## Rules

1. Replace this with the stage's actual rules.

## Done when

The conditions that let this stage call finish_stage.
"""

AGENT_JSON_STUB = {
    "model": None,
    "budgets": {"stage_token_budget": None, "max_iterations": None},
}


def _write_if_absent(path: Path, content: str) -> None:
    """Scaffolding never clobbers work a human already did.

    newline="
" pins LF regardless of host OS. A project folder is meant to be
    zipped, copied and git-ed between machines (SPEC §3); without this, a
    scaffold run on Windows writes CRLF and one run in the Linux container
    writes LF, so the same project would differ by where it was created.
    """
    if not path.exists():
        path.write_text(content, encoding="utf-8", newline="
")


def scaffold_project(project_root: Path) -> None:
    (project_root / "files").mkdir(parents=True, exist_ok=True)
    (project_root / "agents").mkdir(parents=True, exist_ok=True)
    (project_root / "history").mkdir(parents=True, exist_ok=True)
    if not (project_root / "canvas.json").exists():
        write_canvas(project_root, Canvas())


def scaffold_agent(project_root: Path, agent: str) -> None:
    root = agent_dir(project_root, agent)
    for sub in ("workflow", "workspace", "runs"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    _write_if_absent(root / "soul.md", SOUL_STUB.format(name=agent))
    _write_if_absent(
        root / "agent.json", json.dumps(AGENT_JSON_STUB, indent=2) + "\n"
    )


def scaffold_stage(project_root: Path, agent: str, folder: str, title: str) -> None:
    number, _ = parse_stage_folder(folder)
    stage = workflow_dir(project_root, agent) / folder
    (stage / "scripts").mkdir(parents=True, exist_ok=True)
    _write_if_absent(stage / "rules.md", RULES_STUB.format(number=number, title=title))
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd backend && pytest tests/test_scaffold.py -v`
Expected: all PASS

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: green.

---
## Task 6: The command layer and `ProjectStore` — project lifecycle

The one write path. Every later mutation is a `Command` subclass registered in
one of two handler tables; `ProjectStore.apply` is the only function that calls
them. Phase 4 appends history at exactly one place inside `apply`.

A project's **id is its folder name**, and that folder name is its display name.
There is no `project.json` — SPEC §3 lists four top-level entries and this plan
adds none. Renaming a project renames the folder; node paths are project-relative
so nothing else moves.

**Files:**
- Create: `backend/wocai/store/commands.py`, `backend/wocai/store/store.py`
- Modify: `backend/wocai/store/paths.py` — add `validate_project_id`
- Test: `backend/tests/test_project_lifecycle.py`

**Interfaces:**
- Consumes: `paths.PathError`, `paths.slugify`, `scaffold.scaffold_project`,
  `canvas.read_canvas`, `canvas.write_canvas`, `canvas.Canvas`
- Produces:
  - `Author(kind: Literal["user","assistant","agent_run","disk_edit"], id: str)`
  - `Command` (pydantic base), `CommandResult(changed_paths, node_id, project_id)`
  - `CreateProject(name)`, `RenameProject(project, name)`, `DeleteProject(project)`
  - `PROJECT_HANDLERS: dict[type[Command], ProjectHandler]`
  - `CANVAS_HANDLERS: dict[type[Command], CanvasHandler]` (empty until Task 8)
  - `ProjectStore(projects_root: Path, on_change=None)` with
    `async apply(cmd, author) -> CommandResult`, `list_projects() -> list[ProjectSummary]`
  - `paths.validate_project_id(project_id: str) -> str`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_project_lifecycle.py`:

```python
from pathlib import Path

import pytest

from wocai.store.commands import Author, CreateProject, DeleteProject, RenameProject
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    return ProjectStore(projects_root=root)


async def test_creating_a_project_scaffolds_its_folder(store):
    result = await store.apply(CreateProject(name="Req Extractor"), USER)
    assert result.project_id == "req-extractor"
    root = store.projects_root / "req-extractor"
    assert sorted(p.name for p in root.iterdir()) == [
        "agents",
        "canvas.json",
        "files",
        "history",
    ]


async def test_creating_a_project_twice_conflicts(store):
    await store.apply(CreateProject(name="demo"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(CreateProject(name="demo"), USER)
    assert exc.value.code == "name_conflict"


async def test_listing_projects_returns_them_sorted(store):
    await store.apply(CreateProject(name="beta"), USER)
    await store.apply(CreateProject(name="alpha"), USER)
    assert [p.id for p in store.list_projects()] == ["alpha", "beta"]


async def test_listing_ignores_stray_files_next_to_projects(store):
    await store.apply(CreateProject(name="alpha"), USER)
    (store.projects_root / "README.txt").write_text("hi", encoding="utf-8")
    assert [p.id for p in store.list_projects()] == ["alpha"]


async def test_renaming_a_project_renames_its_folder(store):
    await store.apply(CreateProject(name="old"), USER)
    result = await store.apply(RenameProject(project="old", name="New Name"), USER)
    assert result.project_id == "new-name"
    assert (store.projects_root / "new-name").is_dir()
    assert not (store.projects_root / "old").exists()


async def test_renaming_onto_an_existing_project_conflicts(store):
    await store.apply(CreateProject(name="a"), USER)
    await store.apply(CreateProject(name="b"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(RenameProject(project="a", name="b"), USER)
    assert exc.value.code == "name_conflict"


async def test_deleting_a_project_removes_its_folder(store):
    await store.apply(CreateProject(name="doomed"), USER)
    await store.apply(DeleteProject(project="doomed"), USER)
    assert not (store.projects_root / "doomed").exists()


async def test_deleting_a_project_that_does_not_exist_is_not_found(store):
    with pytest.raises(PathError) as exc:
        await store.apply(DeleteProject(project="ghost"), USER)
    assert exc.value.code == "not_found"


@pytest.mark.parametrize("bad", ["../escape", "a/b", "..", "con"])
async def test_a_project_id_may_not_escape_the_projects_root(store, bad):
    with pytest.raises(PathError):
        await store.apply(DeleteProject(project=bad), USER)


def test_a_command_declares_the_projects_it_locks():
    """Lifecycle and canvas commands must share one lock keyspace, or a delete
    could interleave with a canvas transaction on the same project."""
    assert CreateProject(name="Req Extractor").locked_projects() == ("req-extractor",)
    assert DeleteProject(project="demo").locked_projects() == ("demo",)


def test_renaming_locks_both_ends_of_the_rename():
    assert RenameProject(project="old", name="New Name").locked_projects() == (
        "old",
        "new-name",
    )


async def test_lifecycle_and_canvas_commands_use_the_same_lock_object(store):
    """The regression test for disjoint keyspaces: whatever lock a canvas
    command would take for "demo", a DeleteProject on "demo" must take too."""
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(DeleteProject(project="demo"), USER)
    assert "demo" in store._locks
    assert set(store._locks) == {"demo"}


async def test_apply_reports_the_author_to_the_change_listener(store):
    seen = []

    async def listener(project_id, event):
        seen.append((project_id, event))

    store.on_change = listener
    await store.apply(CreateProject(name="watched"), USER)
    assert seen[0][0] == "watched"
    assert seen[0][1]["author"] == {"kind": "user", "id": "local"}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd backend && pytest tests/test_project_lifecycle.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.store.commands'`

- [ ] **Step 3: Add `validate_project_id` to `paths.py`**

Append to `backend/wocai/store/paths.py`:

```python
def validate_project_id(project_id: str) -> str:
    """A project id is exactly one safe path segment — never a path."""
    if "/" in project_id:
        raise PathError("invalid_name", f"{project_id!r} is not a single path segment")
    validate_segment(project_id)
    return project_id
```

- [ ] **Step 4: Write `commands.py`**

`backend/wocai/store/commands.py`:

```python
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, Field

from wocai.store.canvas import Canvas
from wocai.store.paths import PathError, slugify, validate_project_id
from wocai.store.scaffold import scaffold_project


class Author(BaseModel):
    """Who made a change. The team-readiness seam: inert in v1, always present."""

    kind: Literal["user", "assistant", "agent_run", "disk_edit"] = "user"
    id: str = "local"


class Command(BaseModel):
    """Base for every mutation. Subclasses are the only way to change disk state."""

    def locked_projects(self) -> tuple[str, ...]:
        """Project ids this command mutates.

        `apply` locks all of them, in a stable order, for the whole
        read -> mutate -> write transaction. Defaulting to the command's own
        `project` field means every canvas command added later is covered
        without having to remember this.
        """
        project = getattr(self, "project", None)
        return (project,) if project else ()


class CommandResult(BaseModel):
    changed_paths: list[str] = Field(default_factory=list)
    node_id: str | None = None
    project_id: str | None = None


# Handlers that act on the projects root and have no canvas of their own.
ProjectHandler = Callable[[Path, Command], CommandResult]
# Handlers that act inside one project. The store loads the canvas, hands it
# over for in-place mutation, and writes it back afterwards.
CanvasHandler = Callable[[Path, Canvas, Command], CommandResult]

PROJECT_HANDLERS: dict[type[Command], ProjectHandler] = {}
CANVAS_HANDLERS: dict[type[Command], CanvasHandler] = {}


class CreateProject(Command):
    name: str

    def locked_projects(self) -> tuple[str, ...]:
        return (slugify(self.name),)


class RenameProject(Command):
    project: str
    name: str

    def locked_projects(self) -> tuple[str, ...]:
        # Both ends of the rename: another command must not be mid-transaction
        # on either the folder being moved or the name being moved onto.
        return (self.project, slugify(self.name))


class DeleteProject(Command):
    project: str


def _create_project(projects_root: Path, cmd: CreateProject) -> CommandResult:
    slug = slugify(cmd.name)
    root = projects_root / slug
    if root.exists():
        raise PathError("name_conflict", f"A project named {slug!r} already exists")
    scaffold_project(root)
    return CommandResult(project_id=slug)


def _rename_project(projects_root: Path, cmd: RenameProject) -> CommandResult:
    old = projects_root / validate_project_id(cmd.project)
    if not old.is_dir():
        raise PathError("not_found", f"No project named {cmd.project!r}")
    slug = slugify(cmd.name)
    new = projects_root / slug
    if new.exists() and new != old:
        raise PathError("name_conflict", f"A project named {slug!r} already exists")
    os.replace(old, new)
    return CommandResult(project_id=slug)


def _delete_project(projects_root: Path, cmd: DeleteProject) -> CommandResult:
    root = projects_root / validate_project_id(cmd.project)
    if not root.is_dir():
        raise PathError("not_found", f"No project named {cmd.project!r}")
    shutil.rmtree(root)
    return CommandResult(project_id=cmd.project)


PROJECT_HANDLERS[CreateProject] = _create_project
PROJECT_HANDLERS[RenameProject] = _rename_project
PROJECT_HANDLERS[DeleteProject] = _delete_project
```

- [ ] **Step 5: Write `store.py`**

`backend/wocai/store/store.py`:

```python
from __future__ import annotations

import asyncio
from collections import defaultdict
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Awaitable, Callable

from pydantic import BaseModel

from wocai.store.canvas import read_canvas, write_canvas
from wocai.store.commands import (
    CANVAS_HANDLERS,
    PROJECT_HANDLERS,
    Author,
    Command,
    CommandResult,
)
from wocai.store.paths import PathError, validate_project_id

ChangeListener = Callable[[str, dict], Awaitable[None]]


class ProjectSummary(BaseModel):
    id: str


class ProjectStore:
    """The only component that touches disk. The seam for a future database backend."""

    def __init__(self, projects_root: Path, on_change: ChangeListener | None = None) -> None:
        self.projects_root = projects_root
        self.on_change = on_change
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def project_root(self, project_id: str) -> Path:
        root = self.projects_root / validate_project_id(project_id)
        if not root.is_dir():
            raise PathError("not_found", f"No project named {project_id!r}")
        return root

    def list_projects(self) -> list[ProjectSummary]:
        if not self.projects_root.is_dir():
            return []
        return [
            ProjectSummary(id=entry.name)
            for entry in sorted(self.projects_root.iterdir(), key=lambda p: p.name)
            if entry.is_dir() and (entry / "canvas.json").is_file()
        ]

    @asynccontextmanager
    async def _hold(self, project_ids: tuple[str, ...]):
        """Hold every lock the command needs, acquired in a stable order.

        One keyspace for lifecycle and canvas commands alike, so deleting a
        project cannot interleave with a canvas transaction on that same
        project. Sorting the ids makes deadlock impossible when a command
        touches two projects at once (RenameProject touches both ends).
        """
        async with AsyncExitStack() as stack:
            for project_id in sorted(set(project_ids)):
                await stack.enter_async_context(self._locks[project_id])
            yield

    async def apply(self, cmd: Command, author: Author) -> CommandResult:
        """The one write path. Every mutation in the app arrives here."""
        project_handler = PROJECT_HANDLERS.get(type(cmd))
        canvas_handler = CANVAS_HANDLERS.get(type(cmd))
        if project_handler is None and canvas_handler is None:
            raise PathError("not_found", f"No handler for {type(cmd).__name__}")

        async with self._hold(cmd.locked_projects()):
            if project_handler is not None:
                result = project_handler(self.projects_root, cmd)
                project_id = result.project_id or getattr(cmd, "project", None)
            else:
                project_id = cmd.project  # type: ignore[attr-defined]
                root = self.project_root(project_id)
                canvas = read_canvas(root)
                result = canvas_handler(root, canvas, cmd)
                write_canvas(root, canvas)
        # Phase 4 appends the history entry here, using `author` and the
        # before-content captured by the handler. One write path makes that
        # a single insertion point.
        await self._notify(project_id, cmd, author, result)
        return result

    async def _notify(
        self, project_id: str | None, cmd: Command, author: Author, result: CommandResult
    ) -> None:
        if self.on_change is None or project_id is None:
            return
        await self.on_change(
            project_id,
            {
                "command": type(cmd).__name__,
                "author": author.model_dump(),
                "changed_paths": result.changed_paths,
            },
        )
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `cd backend && pytest tests/test_project_lifecycle.py -v`
Expected: all PASS

- [ ] **Step 7: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: green.

---

## Task 7: The read model — derived labels, status, and unplaced files

Nothing here is persisted. Labels come from the path, `status` from `os.stat`,
and unplaced files from a scan. This is what makes "the canvas never lies" true
without a watcher (SPEC §12) — the app cannot show a stale status because it
never stores one.

**Files:**
- Modify: `backend/wocai/store/store.py` — add the read model
- Test: `backend/tests/test_read_model.py`

**Interfaces:**
- Consumes: `canvas.Node`, `canvas.Edge`, `canvas.read_canvas`
- Produces:
  - `NodeView(Node)` with extra `label: str`, `status: Literal["ok","missing"]`
  - `CanvasView(nodes: list[NodeView], edges: list[Edge])`
  - `ProjectView(id: str, canvas: CanvasView, unplaced: list[str])`
  - `FileContent(path: str, text: str | None, binary: bool)`
  - `ProjectStore.get_project(project_id) -> ProjectView`
  - `ProjectStore.read_file(project_id, relpath) -> FileContent`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_read_model.py`:

```python
from pathlib import Path

import pytest

from wocai.store.canvas import Canvas, Node, Position, write_canvas
from wocai.store.commands import Author, CreateProject
from wocai.store.paths import PathError
from wocai.store.scaffold import scaffold_project
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    return ProjectStore(projects_root=root)


@pytest.fixture
async def demo(store: ProjectStore) -> ProjectStore:
    await store.apply(CreateProject(name="demo"), USER)
    return store


async def test_a_node_whose_file_exists_is_ok(demo):
    root = demo.project_root("demo")
    (root / "files" / "spec.pdf").write_bytes(b"%PDF-")
    write_canvas(
        root,
        Canvas(nodes=[Node(id="n_1", type="input", path="files/spec.pdf", position=Position(x=0, y=0))]),
    )
    node = demo.get_project("demo").canvas.nodes[0]
    assert node.status == "ok"
    assert node.label == "spec.pdf"


async def test_a_node_whose_file_vanished_is_marked_missing(demo):
    root = demo.project_root("demo")
    write_canvas(root, Canvas(nodes=[Node(id="n_1", type="input", path="files/gone.pdf")]))
    node = demo.get_project("demo").canvas.nodes[0]
    assert node.status == "missing"
    assert node.label == "gone.pdf"


async def test_status_is_never_written_back_into_canvas_json(demo):
    root = demo.project_root("demo")
    write_canvas(root, Canvas(nodes=[Node(id="n_1", type="input", path="files/gone.pdf")]))
    demo.get_project("demo")
    raw = (root / "canvas.json").read_text(encoding="utf-8")
    assert "status" not in raw
    assert "label" not in raw


async def test_files_with_no_node_are_reported_as_unplaced(demo):
    root = demo.project_root("demo")
    (root / "files" / "placed.txt").write_text("a", encoding="utf-8")
    (root / "files" / "loose.txt").write_text("b", encoding="utf-8")
    write_canvas(root, Canvas(nodes=[Node(id="n_1", type="input", path="files/placed.txt")]))
    assert demo.get_project("demo").unplaced == ["files/loose.txt"]


async def test_unplaced_scanning_reaches_into_subfolders(demo):
    root = demo.project_root("demo")
    (root / "files" / "nested").mkdir()
    (root / "files" / "nested" / "deep.txt").write_text("c", encoding="utf-8")
    assert demo.get_project("demo").unplaced == ["files/nested/deep.txt"]


async def test_reading_a_text_file_returns_its_content(demo):
    root = demo.project_root("demo")
    (root / "files" / "notes.md").write_text("# hello", encoding="utf-8")
    content = demo.read_file("demo", "files/notes.md")
    assert content.text == "# hello"
    assert content.binary is False


async def test_reading_a_binary_file_reports_binary_without_content(demo):
    root = demo.project_root("demo")
    (root / "files" / "blob.bin").write_bytes(b"\x00\x01\x02\xff")
    content = demo.read_file("demo", "files/blob.bin")
    assert content.binary is True
    assert content.text is None


async def test_reading_a_traversal_path_is_refused(demo):
    """`..` is rejected syntactically by validate_segment, before resolution —
    hence invalid_name, not path_outside_project. The containment check is
    defence in depth behind that (it catches symlink escapes)."""
    with pytest.raises(PathError) as exc:
        demo.read_file("demo", "../../etc/passwd")
    assert exc.value.code == "invalid_name"


async def test_reading_an_absolute_path_is_refused(demo):
    """The other rejection family: absolute paths never had a segment to
    validate, so they are refused by normalize_relpath itself."""
    with pytest.raises(PathError) as exc:
        demo.read_file("demo", "/etc/passwd")
    assert exc.value.code == "path_outside_project"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd backend && pytest tests/test_read_model.py -v`
Expected: FAIL — `ImportError: cannot import name 'ProjectView'` / `AttributeError: 'ProjectStore' object has no attribute 'get_project'`

- [ ] **Step 3: Add the read model to `store.py`**

Add these imports to `backend/wocai/store/store.py`:

```python
from typing import Literal

from wocai.store.canvas import Edge, Node
from wocai.store.paths import resolve_in_project
```

Add these models above `class ProjectStore`:

```python
class NodeView(Node):
    """A node plus everything derived from disk. Never persisted."""

    label: str
    status: Literal["ok", "missing", "placeholder"]


class CanvasView(BaseModel):
    nodes: list[NodeView]
    edges: list[Edge]


class ProjectView(BaseModel):
    id: str
    canvas: CanvasView
    unplaced: list[str]


class FileContent(BaseModel):
    path: str
    text: str | None
    binary: bool


def _status_for(root: Path, node: Node) -> str:
    """Derive a node's status from disk.

    An Output node may exist before any run: SPEC §2 says it "renders as a
    placeholder until a run materializes the file". Reporting that as `missing`
    would make the canvas cry wolf about the ordinary case and leave the UI to
    guess which absences are real — so the store says which it is.

    Phase 1 has no runs, so every unmaterialized Output is a placeholder. When
    Phase 2 repoints Output nodes into `runs/<run-id>/`, a file that vanishes
    from a completed run is genuinely missing, and this is where that
    distinction gets refined.
    """
    target = root / node.path
    if node.type == "stage":
        # A stage node's path is the folder (rename and reorder operate on it),
        # but SPEC §2 says a stage IS its rules.md — a folder that survives with
        # rules.md gone is broken, not "ok". Fixed post-exit-test as BUG-002.
        return "ok" if (target / "rules.md").is_file() else "missing"
    if target.exists():
        return "ok"
    if node.type == "output":
        return "placeholder"
    return "missing"
```

Add these methods to `ProjectStore`:

```python
    def get_project(self, project_id: str) -> ProjectView:
        root = self.project_root(project_id)
        canvas = read_canvas(root)
        return ProjectView(
            id=project_id,
            canvas=CanvasView(
                nodes=[self._node_view(root, node) for node in canvas.nodes],
                edges=canvas.edges,
            ),
            unplaced=self._unplaced(root, {node.path for node in canvas.nodes}),
        )

    def _node_view(self, root: Path, node: Node) -> NodeView:
        return NodeView(
            **node.model_dump(),
            label=PurePosixPath(node.path).name,
            status=_status_for(root, node),
        )

    def _unplaced(self, root: Path, referenced: set[str]) -> list[str]:
        """Files under files/ that no node points at (SPEC §12, unplaced tray).

        Phase 1 scans only files/. Agent-produced files arrive in Phase 2.
        """
        files_dir = root / "files"
        if not files_dir.is_dir():
            return []
        found = [
            entry.relative_to(root).as_posix()
            for entry in files_dir.rglob("*")
            if entry.is_file()
        ]
        return sorted(path for path in found if path not in referenced)

    def read_file(self, project_id: str, relpath: str) -> FileContent:
        root = self.project_root(project_id)
        target = resolve_in_project(root, relpath)
        if not target.is_file():
            raise PathError("not_found", f"{relpath!r} is not a file in this project")
        raw = target.read_bytes()
        try:
            return FileContent(path=relpath, text=raw.decode("utf-8"), binary=False)
        except UnicodeDecodeError:
            return FileContent(path=relpath, text=None, binary=True)
```

Add `PurePosixPath` to the `pathlib` import at the top of the file:

```python
from pathlib import Path, PurePosixPath
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd backend && pytest tests/test_read_model.py -v`
Expected: all PASS

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: green.

---
## Task 8: Agent, workflow, stage, script and output commands

**Node relationships.** `parent` in `canvas.json` means "belongs to", not React
Flow nesting. Creating an agent creates **two** nodes: the agent and its
workflow (a workflow belongs to exactly one agent, SPEC §2), with the workflow's
`parent` set to the agent node. Stage nodes have `parent` set to the workflow
node and **no position** — the frontend renders them as the workflow node's
ordered sub-list, and their order lives in the folder number prefix.

**Output placeholders.** An Output node may exist before any run (SPEC §2). Its
path is `agents/<agent>/runs/<filename>` — inside the agent that will produce it,
under a `runs/` folder that exists, naming a file that does not. It therefore
reports `status: "missing"`, which is the truth. Phase 2 repoints it to
`agents/<agent>/runs/<run-id>/<filename>` when a run materializes it.

**Files:**
- Modify: `backend/wocai/store/commands.py`
- Test: `backend/tests/test_object_commands.py`

**Interfaces:**
- Consumes: `layout.workflow_dir`, `layout.parse_stage_folder`,
  `layout.stage_folder`, `layout.next_stage_number`, `layout.insert_stage_number`,
  `layout.renumber`, `scaffold.scaffold_agent`, `scaffold.scaffold_stage`,
  `canvas.Node`, `canvas.Position`, `canvas.new_id`
- Produces:
  - `CreateAgent(project, name, position)`, `RenameAgent(project, agent, name)`,
    `DeleteAgent(project, agent)`
  - `CreateStage(project, agent, name, after: int | None, at_front: bool)`,
    `RenameStage(project, agent, folder, name)`,
    `ReorderStages(project, agent, order: list[str])`,
    `DeleteStage(project, agent, folder)`
  - `CreateScript(project, owner, name, position)`
  - `CreateOutput(project, agent, filename, position)`
  - helpers `_repath_nodes`, `_drop_subtree`, `_apply_stage_order`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_object_commands.py`:

```python
import os
from pathlib import Path

import pytest

import shutil

from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateOutput,
    CreateProject,
    CreateScript,
    CreateStage,
    DeleteAgent,
    DeleteStage,
    RenameAgent,
    RenameStage,
    ReorderStages,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


async def make_agent(store: ProjectStore, name: str = "extractor") -> str:
    result = await store.apply(CreateAgent(project="demo", name=name, position=ORIGIN), USER)
    return result.node_id


def folders(store: ProjectStore, agent: str = "extractor") -> list[str]:
    workflow = store.project_root("demo") / "agents" / agent / "workflow"
    return sorted(p.name for p in workflow.iterdir() if p.is_dir())


def test_every_registered_command_declares_the_projects_it_locks():
    """`apply` only serializes a command if `locked_projects()` names something.

    The base implementation reads the command's `project` field, so a command
    that declares neither a `project` field nor an override would run holding
    NO lock at all — silently, with no error. This guards the lock keyspace
    against that as new commands are registered.
    """
    from wocai.store.commands import CANVAS_HANDLERS, PROJECT_HANDLERS, Command

    for command_type in list(PROJECT_HANDLERS) + list(CANVAS_HANDLERS):
        declares_project = "project" in command_type.model_fields
        overrides = command_type.locked_projects is not Command.locked_projects
        assert declares_project or overrides, (
            f"{command_type.__name__} declares no `project` field and does not "
            "override locked_projects(), so apply() would hold no lock for it"
        )


async def test_creating_an_agent_makes_an_agent_node_and_a_workflow_node(store):
    await make_agent(store)
    canvas = read_canvas(store.project_root("demo"))
    kinds = {node.type: node for node in canvas.nodes}
    assert kinds["agent"].path == "agents/extractor"
    assert kinds["workflow"].path == "agents/extractor/workflow"
    assert kinds["workflow"].parent == kinds["agent"].id


async def test_creating_an_agent_twice_conflicts(store):
    await make_agent(store)
    with pytest.raises(PathError) as exc:
        await make_agent(store)
    assert exc.value.code == "name_conflict"


async def test_stages_are_numbered_with_gaps(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="classify"), USER)
    assert folders(store) == ["10-extract", "20-classify"]


async def test_a_stage_node_has_no_position_and_belongs_to_the_workflow(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    canvas = read_canvas(store.project_root("demo"))
    workflow = next(n for n in canvas.nodes if n.type == "workflow")
    stage = next(n for n in canvas.nodes if n.type == "stage")
    assert stage.position is None
    assert stage.parent == workflow.id


async def test_inserting_a_stage_between_two_others_uses_the_gap(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="classify"), USER)
    await store.apply(
        CreateStage(project="demo", agent="extractor", name="normalize", after=10), USER
    )
    assert folders(store) == ["10-extract", "15-normalize", "20-classify"]


async def test_inserting_when_no_gap_remains_renumbers_the_whole_workflow(store):
    await make_agent(store)
    for name in ("a", "b"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    # Fill 11..19 is unnecessary: force adjacency by inserting repeatedly.
    await store.apply(CreateStage(project="demo", agent="extractor", name="c", after=10), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="d", after=10), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="e", after=10), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="f", after=10), USER)
    numbers = [int(name.split("-")[0]) for name in folders(store)]
    assert numbers == sorted(numbers)
    assert len(numbers) == len(set(numbers))


async def test_a_stage_inserted_after_another_lands_after_it_across_a_renumber(store):
    """Regression, Critical: the renumber branch used to derive the anchor's NEW
    position from its OLD number. That is only correct while nothing has been
    inserted ahead of the anchor, so this test first shifts the anchor's rank,
    then exhausts the gap after it to force a renumber, and checks the new stage
    still lands immediately after the stage it was told to follow."""
    await make_agent(store)
    for name in ("a", "b", "c"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    # Shift c's rank so its number (30) no longer equals rank * 10.
    await store.apply(CreateStage(project="demo", agent="extractor", name="x", after=10), USER)

    def number_of(slug: str) -> int:
        return int(next(f for f in folders(store) if f.split("-", 1)[1] == slug).split("-")[0])

    # The gap after c collapses 40 -> 35 -> 32 -> 31, so the FIFTH insert is the
    # one that forces a renumber. Going further keeps asserting the invariant
    # across later renumbers too; the check runs after every insertion.
    for name in ("d", "e", "f", "g", "h", "i", "j"):
        await store.apply(
            CreateStage(project="demo", agent="extractor", name=name, after=number_of("c")),
            USER,
        )
        order = [f.split("-", 1)[1] for f in folders(store)]
        assert order.index(name) == order.index("c") + 1, (name, order)


async def test_a_failed_reorder_leaves_the_workflow_exactly_as_it_was(store, monkeypatch):
    """Regression, Critical: os.replace on a directory fails routinely on Windows
    (an editor or virus scanner holding a handle is enough). Without rollback, a
    mid-reorder failure strands every stage under a .reorder-N name whose mapping
    back exists only in local variables — and canvas.json, never written because
    the handler raised, then points at folders that no longer exist."""
    await make_agent(store)
    for name in ("extract", "classify", "report"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    before = folders(store)

    real_replace = os.replace
    calls = {"n": 0}

    def flaky_replace(src, dst):
        calls["n"] += 1
        if calls["n"] == 5:  # part-way through the second pass
            raise PermissionError(32, "The process cannot access the file")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky_replace)
    with pytest.raises(PermissionError):
        await store.apply(
            ReorderStages(
                project="demo",
                agent="extractor",
                order=["30-report", "10-extract", "20-classify"],
            ),
            USER,
        )
    monkeypatch.undo()

    assert folders(store) == before
    workflow = store.project_root("demo") / "agents" / "extractor" / "workflow"
    assert [p.name for p in workflow.iterdir() if p.name.startswith(".reorder")] == []


async def test_reordering_stages_renumbers_their_folders(store):
    await make_agent(store)
    for name in ("extract", "classify", "report"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    await store.apply(
        ReorderStages(
            project="demo",
            agent="extractor",
            order=["30-report", "10-extract", "20-classify"],
        ),
        USER,
    )
    assert folders(store) == ["10-report", "20-extract", "30-classify"]


async def test_reordering_updates_the_stage_node_paths(store):
    await make_agent(store)
    for name in ("extract", "classify"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    await store.apply(
        ReorderStages(project="demo", agent="extractor", order=["20-classify", "10-extract"]),
        USER,
    )
    canvas = read_canvas(store.project_root("demo"))
    stage_paths = sorted(n.path for n in canvas.nodes if n.type == "stage")
    assert stage_paths == [
        "agents/extractor/workflow/10-classify",
        "agents/extractor/workflow/20-extract",
    ]


async def test_reordering_must_list_every_stage_exactly_once(store):
    await make_agent(store)
    for name in ("a", "b"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(ReorderStages(project="demo", agent="extractor", order=["10-a"]), USER)
    assert exc.value.code == "invalid_name"


async def test_renaming_a_stage_keeps_its_number(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        RenameStage(project="demo", agent="extractor", folder="10-extract", name="pull out"),
        USER,
    )
    assert folders(store) == ["10-pull-out"]


async def test_deleting_a_stage_removes_its_folder_and_node(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(DeleteStage(project="demo", agent="extractor", folder="10-extract"), USER)
    assert folders(store) == []
    canvas = read_canvas(store.project_root("demo"))
    assert [n for n in canvas.nodes if n.type == "stage"] == []


async def test_renaming_an_agent_moves_the_folder_and_repaths_every_node(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(RenameAgent(project="demo", agent="extractor", name="puller"), USER)
    root = store.project_root("demo")
    assert (root / "agents" / "puller" / "workflow" / "10-extract").is_dir()
    assert not (root / "agents" / "extractor").exists()
    paths = sorted(n.path for n in read_canvas(root).nodes)
    assert paths == [
        "agents/puller",
        "agents/puller/workflow",
        "agents/puller/workflow/10-extract",
    ]


async def test_deleting_an_agent_removes_its_folder_and_every_node_beneath_it(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(DeleteAgent(project="demo", agent="extractor"), USER)
    root = store.project_root("demo")
    assert not (root / "agents" / "extractor").exists()
    assert read_canvas(root).nodes == []


async def test_creating_a_script_writes_a_runnable_stub_and_a_node(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        CreateScript(
            project="demo",
            owner="agents/extractor/workflow/10-extract/scripts",
            name="parse",
            position=ORIGIN,
        ),
        USER,
    )
    script = (
        store.project_root("demo")
        / "agents/extractor/workflow/10-extract/scripts/parse.py"
    )
    assert script.is_file()
    assert "def main()" in script.read_text(encoding="utf-8")
    canvas = read_canvas(store.project_root("demo"))
    assert any(n.type == "script" and n.path.endswith("parse.py") for n in canvas.nodes)


async def test_creating_a_script_outside_the_project_is_refused(store):
    with pytest.raises(PathError):
        await store.apply(
            CreateScript(project="demo", owner="../elsewhere", name="evil", position=ORIGIN),
            USER,
        )


async def test_an_unproduced_output_reads_as_a_placeholder_not_as_missing(store):
    """SPEC §2: an Output node exists before any run and renders as a
    placeholder. Calling that `missing` would make the canvas cry wolf about
    the normal case, and force the UI to infer which absences are real."""
    await make_agent(store)
    await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN),
        USER,
    )
    output = next(n for n in store.get_project("demo").canvas.nodes if n.type == "output")
    assert output.status == "placeholder"


async def test_a_vanished_non_output_file_still_reads_as_missing(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    shutil.rmtree(store.project_root("demo") / "agents/extractor/workflow/10-extract")
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    assert stage.status == "missing"


async def test_an_output_placeholder_points_into_the_producing_agents_runs(store):
    await make_agent(store)
    await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "output")
    assert node.path == "agents/extractor/runs/report.md"
    assert store.get_project("demo").canvas.nodes[-1].status == "placeholder"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd backend && pytest tests/test_object_commands.py -v`
Expected: FAIL — `ImportError: cannot import name 'CreateAgent'`

- [ ] **Step 3: Add the shared helpers to `commands.py`**

Merge these into the imports at the top of `backend/wocai/store/commands.py` —
`Canvas` and `PathError` are already imported from Task 6; extend those lines
rather than duplicating them:

```python
from wocai.store.canvas import Canvas, Node, Position, new_id
from wocai.store.layout import (
    insert_stage_number,
    next_stage_number,
    parse_stage_folder,
    renumber,
    stage_folder,
    workflow_dir,
)
from wocai.store.paths import resolve_in_project, validate_segment
from wocai.store.scaffold import scaffold_agent, scaffold_stage
```

Then append:

```python
SCRIPT_STUB = '''"""{name}."""


def main() -> None:
    raise NotImplementedError("Write what this script should do.")


if __name__ == "__main__":
    main()
'''


def _repath_nodes(canvas: Canvas, old_prefix: str, new_prefix: str) -> None:
    """Move every node at or beneath `old_prefix` to sit beneath `new_prefix`."""
    for node in canvas.nodes:
        if node.path == old_prefix:
            node.path = new_prefix
        elif node.path.startswith(old_prefix + "/"):
            node.path = new_prefix + node.path[len(old_prefix) :]


def _drop_subtree(canvas: Canvas, prefix: str) -> None:
    """Remove every node at or beneath `prefix`, and every edge touching one."""
    doomed = {
        node.id
        for node in canvas.nodes
        if node.path == prefix or node.path.startswith(prefix + "/")
    }
    canvas.nodes = [node for node in canvas.nodes if node.id not in doomed]
    canvas.edges = [
        edge
        for edge in canvas.edges
        if edge.source not in doomed and edge.target not in doomed
    ]


def _stage_numbers(root: Path, agent: str) -> list[int]:
    workflow = workflow_dir(root, agent)
    if not workflow.is_dir():
        raise PathError("not_found", f"Agent {agent!r} has no workflow")
    return sorted(parse_stage_folder(p.name)[0] for p in workflow.iterdir() if p.is_dir())


def _apply_stage_order(root: Path, canvas: Canvas, agent: str, ordered: list[str]) -> None:
    """Renumber `ordered` folder names to 10, 20, 30 … in two collision-free passes.

    Every folder moves to a temp name first because a direct rename collides
    whenever a stage takes a number another stage currently holds.

    Both passes roll back on failure. os.replace on a directory raises ordinary
    OSErrors on Windows — an editor or a virus scanner holding a handle inside a
    stage folder is enough — and without rollback a failure strands the entire
    workflow under meaningless .reorder-N names, with the mapping back to real
    names living only in this function's locals. The in-memory canvas needs no
    rollback: apply() writes canvas.json only after the handler returns, so a
    raising handler discards its canvas mutations along with the transaction.
    """
    workflow = workflow_dir(root, agent)
    targets = renumber([parse_stage_folder(name)[1] for name in ordered])
    prefix = f"agents/{agent}/workflow"
    staged: list[tuple[str, Path]] = []
    finished: list[tuple[Path, str]] = []
    try:
        for index, name in enumerate(ordered):
            temp = workflow / f".reorder-{index}"
            os.replace(workflow / name, temp)
            staged.append((name, temp))
        for (old_name, temp), new_name in zip(staged, targets):
            os.replace(temp, workflow / new_name)
            finished.append((workflow / new_name, old_name))
            _repath_nodes(canvas, f"{prefix}/{old_name}", f"{prefix}/{new_name}")
    except OSError:
        for final_path, original_name in reversed(finished):
            os.replace(final_path, workflow / original_name)
        for original_name, temp in reversed(staged):
            if temp.exists():
                os.replace(temp, workflow / original_name)
        raise
```

- [ ] **Step 4: Add the agent commands**

Append to `commands.py`:

```python
class CreateAgent(Command):
    project: str
    name: str
    position: Position


class RenameAgent(Command):
    project: str
    agent: str
    name: str


class DeleteAgent(Command):
    project: str
    agent: str


def _create_agent(root: Path, canvas: Canvas, cmd: CreateAgent) -> CommandResult:
    slug = slugify(cmd.name)
    if (root / "agents" / slug).exists():
        raise PathError("name_conflict", f"An agent named {slug!r} already exists")
    scaffold_agent(root, slug)
    agent = Node(id=new_id("n"), type="agent", path=f"agents/{slug}", position=cmd.position)
    workflow = Node(
        id=new_id("n"),
        type="workflow",
        path=f"agents/{slug}/workflow",
        position=Position(x=cmd.position.x + 260, y=cmd.position.y),
        parent=agent.id,
    )
    canvas.nodes.extend([agent, workflow])
    return CommandResult(
        node_id=agent.id,
        changed_paths=[f"agents/{slug}/soul.md", f"agents/{slug}/agent.json"],
    )


def _rename_agent(root: Path, canvas: Canvas, cmd: RenameAgent) -> CommandResult:
    validate_segment(cmd.agent)
    old = root / "agents" / cmd.agent
    if not old.is_dir():
        raise PathError("not_found", f"No agent named {cmd.agent!r}")
    slug = slugify(cmd.name)
    new = root / "agents" / slug
    if new.exists() and new != old:
        raise PathError("name_conflict", f"An agent named {slug!r} already exists")
    os.replace(old, new)
    _repath_nodes(canvas, f"agents/{cmd.agent}", f"agents/{slug}")
    return CommandResult(changed_paths=[f"agents/{slug}"])


def _delete_agent(root: Path, canvas: Canvas, cmd: DeleteAgent) -> CommandResult:
    validate_segment(cmd.agent)
    target = root / "agents" / cmd.agent
    if not target.is_dir():
        raise PathError("not_found", f"No agent named {cmd.agent!r}")
    shutil.rmtree(target)
    _drop_subtree(canvas, f"agents/{cmd.agent}")
    return CommandResult(changed_paths=[f"agents/{cmd.agent}"])


CANVAS_HANDLERS[CreateAgent] = _create_agent
CANVAS_HANDLERS[RenameAgent] = _rename_agent
CANVAS_HANDLERS[DeleteAgent] = _delete_agent
```

- [ ] **Step 5: Add the stage commands**

Append to `commands.py`:

```python
class CreateStage(Command):
    project: str
    agent: str
    name: str
    after: int | None = None  # insert after this stage number
    at_front: bool = False    # insert before the first stage


class RenameStage(Command):
    project: str
    agent: str
    folder: str
    name: str


class ReorderStages(Command):
    project: str
    agent: str
    order: list[str]  # every current folder name, in the desired order


class DeleteStage(Command):
    project: str
    agent: str
    folder: str


def _workflow_node_id(canvas: Canvas, agent: str) -> str:
    node = next(
        (n for n in canvas.nodes if n.type == "workflow" and n.path == f"agents/{agent}/workflow"),
        None,
    )
    if node is None:
        raise PathError("not_found", f"Agent {agent!r} has no workflow node")
    return node.id


def _create_stage(root: Path, canvas: Canvas, cmd: CreateStage) -> CommandResult:
    validate_segment(cmd.agent)
    slug = slugify(cmd.name)
    numbers = _stage_numbers(root, cmd.agent)

    if cmd.at_front:
        number = insert_stage_number(numbers, None)
    elif cmd.after is not None:
        number = insert_stage_number(numbers, cmd.after)
    else:
        number = next_stage_number(numbers)

    if number is None:
        # No gap left between the neighbours: reopen gaps, then place again.
        workflow = workflow_dir(root, cmd.agent)
        ordered = sorted(
            (p.name for p in workflow.iterdir() if p.is_dir()),
            key=lambda name: parse_stage_folder(name)[0],
        )
        # Where the anchor sits in the CURRENT order, captured before renumbering.
        # _apply_stage_order moves every stage to (its index + 1) * 10, so the
        # anchor's new number follows from its POSITION, not from its old number.
        # Deriving it from the old number is only correct while nothing has been
        # inserted ahead of the anchor — otherwise the new stage lands *before*
        # the stage the caller asked to insert it after.
        anchor_rank = None if cmd.at_front else sorted(numbers).index(cmd.after) + 1
        _apply_stage_order(root, canvas, cmd.agent, ordered)
        numbers = _stage_numbers(root, cmd.agent)
        if anchor_rank is None:
            number = insert_stage_number(numbers, None)
        else:
            number = insert_stage_number(numbers, anchor_rank * 10)
        if number is None:
            raise PathError("invalid_name", "Cannot place a stage even after renumbering")

    folder = stage_folder(number, slug)
    if (workflow_dir(root, cmd.agent) / folder).exists():
        raise PathError("name_conflict", f"Stage folder {folder!r} already exists")
    scaffold_stage(root, cmd.agent, folder, slug)
    node = Node(
        id=new_id("n"),
        type="stage",
        path=f"agents/{cmd.agent}/workflow/{folder}",
        parent=_workflow_node_id(canvas, cmd.agent),
    )
    canvas.nodes.append(node)
    return CommandResult(node_id=node.id, changed_paths=[f"{node.path}/rules.md"])


def _rename_stage(root: Path, canvas: Canvas, cmd: RenameStage) -> CommandResult:
    validate_segment(cmd.agent)
    number, _ = parse_stage_folder(cmd.folder)
    workflow = workflow_dir(root, cmd.agent)
    old = workflow / cmd.folder
    if not old.is_dir():
        raise PathError("not_found", f"No stage folder {cmd.folder!r}")
    new_folder = stage_folder(number, slugify(cmd.name))
    new = workflow / new_folder
    if new.exists() and new != old:
        raise PathError("name_conflict", f"Stage folder {new_folder!r} already exists")
    os.replace(old, new)
    prefix = f"agents/{cmd.agent}/workflow"
    _repath_nodes(canvas, f"{prefix}/{cmd.folder}", f"{prefix}/{new_folder}")
    return CommandResult(changed_paths=[f"{prefix}/{new_folder}"])


def _reorder_stages(root: Path, canvas: Canvas, cmd: ReorderStages) -> CommandResult:
    validate_segment(cmd.agent)
    workflow = workflow_dir(root, cmd.agent)
    existing = {p.name for p in workflow.iterdir() if p.is_dir()}
    if sorted(cmd.order) != sorted(existing):
        raise PathError("invalid_name", "The order must list every stage exactly once")
    _apply_stage_order(root, canvas, cmd.agent, cmd.order)
    return CommandResult(changed_paths=[f"agents/{cmd.agent}/workflow"])


def _delete_stage(root: Path, canvas: Canvas, cmd: DeleteStage) -> CommandResult:
    validate_segment(cmd.agent)
    target = workflow_dir(root, cmd.agent) / cmd.folder
    if not target.is_dir():
        raise PathError("not_found", f"No stage folder {cmd.folder!r}")
    shutil.rmtree(target)
    _drop_subtree(canvas, f"agents/{cmd.agent}/workflow/{cmd.folder}")
    return CommandResult(changed_paths=[f"agents/{cmd.agent}/workflow/{cmd.folder}"])


CANVAS_HANDLERS[CreateStage] = _create_stage
CANVAS_HANDLERS[RenameStage] = _rename_stage
CANVAS_HANDLERS[ReorderStages] = _reorder_stages
CANVAS_HANDLERS[DeleteStage] = _delete_stage
```

- [ ] **Step 6: Add the script and output commands**

Append to `commands.py`:

```python
class CreateScript(Command):
    project: str
    owner: str  # project-relative folder the script lives in
    name: str
    position: Position


class CreateOutput(Command):
    project: str
    agent: str
    filename: str
    position: Position


def _create_script(root: Path, canvas: Canvas, cmd: CreateScript) -> CommandResult:
    slug = slugify(cmd.name)
    owner = resolve_in_project(root, cmd.owner)
    if not owner.is_dir():
        raise PathError("not_found", f"{cmd.owner!r} is not a folder in this project")
    relpath = f"{cmd.owner.rstrip('/')}/{slug}.py"
    target = resolve_in_project(root, relpath)
    if target.exists():
        raise PathError("name_conflict", f"{relpath!r} already exists")
    target.write_text(SCRIPT_STUB.format(name=slug), encoding="utf-8")
    node = Node(id=new_id("n"), type="script", path=relpath, position=cmd.position)
    canvas.nodes.append(node)
    return CommandResult(node_id=node.id, changed_paths=[relpath])


def _create_output(root: Path, canvas: Canvas, cmd: CreateOutput) -> CommandResult:
    validate_segment(cmd.agent)
    validate_segment(cmd.filename)
    if not (root / "agents" / cmd.agent).is_dir():
        raise PathError("not_found", f"No agent named {cmd.agent!r}")
    relpath = f"agents/{cmd.agent}/runs/{cmd.filename}"
    node = Node(id=new_id("n"), type="output", path=relpath, position=cmd.position)
    canvas.nodes.append(node)
    return CommandResult(node_id=node.id)


CANVAS_HANDLERS[CreateScript] = _create_script
CANVAS_HANDLERS[CreateOutput] = _create_output
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `cd backend && pytest tests/test_object_commands.py -v`
Expected: all PASS

- [ ] **Step 8: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: green.

---

## Task 9: File and graph commands

**Files:**
- Modify: `backend/wocai/store/commands.py`
- Test: `backend/tests/test_file_and_graph_commands.py`

**Interfaces:**
- Consumes: `paths.assert_writable`, `paths.resolve_in_project`,
  `canvas.validate_edge`, `canvas.Edge`, `canvas.EdgeType`
- Produces:
  - `WriteFile(project, path, text)`, `DeleteFile(project, path)`
  - `ImportedFile(name, content: bytes)`,
    `ImportFiles(project, files: list[ImportedFile], position)`
  - `MoveNode(project, node, position)`, `RepointNode(project, node, path)`,
    `RemoveNode(project, node, delete_backing: bool = False)`
  - `Connect(project, source, target, type)`, `Disconnect(project, edge)`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_file_and_graph_commands.py`:

```python
from pathlib import Path

import pytest

from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    Author,
    Connect,
    CreateAgent,
    CreateOutput,
    CreateProject,
    CreateScript,
    CreateStage,
    DeleteFile,
    Disconnect,
    ImportedFile,
    ImportFiles,
    MoveNode,
    RemoveNode,
    RepointNode,
    WriteFile,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    return store


async def test_importing_files_copies_them_and_creates_input_nodes(store):
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(name="a.txt", content=b"A"), ImportedFile(name="b.txt", content=b"B")],
            position=ORIGIN,
        ),
        USER,
    )
    root = store.project_root("demo")
    assert (root / "files" / "a.txt").read_bytes() == b"A"
    inputs = [n for n in read_canvas(root).nodes if n.type == "input"]
    assert sorted(n.path for n in inputs) == ["files/a.txt", "files/b.txt"]


async def test_imported_nodes_are_fanned_out_so_they_do_not_stack(store):
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(name="a.txt", content=b"A"), ImportedFile(name="b.txt", content=b"B")],
            position=Position(x=100, y=100),
        ),
        USER,
    )
    inputs = [n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input"]
    assert len({(n.position.x, n.position.y) for n in inputs}) == 2


async def test_a_name_collision_on_import_gets_a_numeric_suffix(store):
    for _ in range(2):
        await store.apply(
            ImportFiles(
                project="demo",
                files=[ImportedFile(name="dup.txt", content=b"x")],
                position=ORIGIN,
            ),
            USER,
        )
    names = sorted(p.name for p in (store.project_root("demo") / "files").iterdir())
    assert names == ["dup-1.txt", "dup.txt"]


async def test_importing_a_file_whose_name_escapes_the_project_is_refused(store):
    with pytest.raises(PathError):
        await store.apply(
            ImportFiles(
                project="demo",
                files=[ImportedFile(name="../evil.txt", content=b"x")],
                position=ORIGIN,
            ),
            USER,
        )


async def test_writing_a_file_saves_it(store):
    await store.apply(
        WriteFile(project="demo", path="agents/extractor/soul.md", text="# rewritten"), USER
    )
    soul = store.project_root("demo") / "agents" / "extractor" / "soul.md"
    assert soul.read_text(encoding="utf-8") == "# rewritten"


async def test_writing_canvas_json_directly_is_refused(store):
    with pytest.raises(PathError) as exc:
        await store.apply(WriteFile(project="demo", path="canvas.json", text="{}"), USER)
    assert exc.value.code == "store_owned"


async def test_writing_outside_the_project_is_refused(store):
    with pytest.raises(PathError):
        await store.apply(WriteFile(project="demo", path="../evil.md", text="x"), USER)


async def test_deleting_a_file_removes_it(store):
    await store.apply(WriteFile(project="demo", path="files/tmp.md", text="x"), USER)
    await store.apply(DeleteFile(project="demo", path="files/tmp.md"), USER)
    assert not (store.project_root("demo") / "files" / "tmp.md").exists()


async def test_moving_a_node_updates_only_its_position(store):
    agent = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "agent")
    await store.apply(
        MoveNode(project="demo", node=agent.id, position=Position(x=42, y=99)), USER
    )
    moved = read_canvas(store.project_root("demo")).node(agent.id)
    assert (moved.position.x, moved.position.y) == (42, 99)
    assert moved.path == agent.path


async def test_connecting_a_legal_edge_records_it(store):
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(name="a.txt", content=b"A")], position=ORIGIN),
        USER,
    )
    canvas = read_canvas(store.project_root("demo"))
    source = next(n for n in canvas.nodes if n.type == "input")
    target = next(n for n in canvas.nodes if n.type == "agent")
    await store.apply(
        Connect(project="demo", source=source.id, target=target.id, type="data_in"), USER
    )
    edges = read_canvas(store.project_root("demo")).edges
    assert (edges[0].source, edges[0].target, edges[0].type) == (source.id, target.id, "data_in")


async def test_connecting_an_illegal_edge_is_refused(store):
    canvas = read_canvas(store.project_root("demo"))
    agent = next(n for n in canvas.nodes if n.type == "agent")
    workflow = next(n for n in canvas.nodes if n.type == "workflow")
    with pytest.raises(PathError) as exc:
        await store.apply(
            Connect(project="demo", source=agent.id, target=workflow.id, type="data_out"), USER
        )
    assert exc.value.code == "invalid_edge"


async def test_disconnecting_removes_the_edge(store):
    await store.apply(
        CreateOutput(project="demo", agent="extractor", filename="r.md", position=ORIGIN), USER
    )
    canvas = read_canvas(store.project_root("demo"))
    agent = next(n for n in canvas.nodes if n.type == "agent")
    output = next(n for n in canvas.nodes if n.type == "output")
    await store.apply(
        Connect(project="demo", source=agent.id, target=output.id, type="data_out"), USER
    )
    edge_id = read_canvas(store.project_root("demo")).edges[0].id
    await store.apply(Disconnect(project="demo", edge=edge_id), USER)
    assert read_canvas(store.project_root("demo")).edges == []


async def test_removing_a_node_leaves_the_file_on_disk_by_default(store):
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(name="a.txt", content=b"A")], position=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    await store.apply(RemoveNode(project="demo", node=node.id), USER)
    assert (store.project_root("demo") / "files" / "a.txt").exists()
    assert store.get_project("demo").unplaced == ["files/a.txt"]


async def test_removing_a_node_can_delete_its_backing_file_too(store):
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(name="a.txt", content=b"A")], position=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    await store.apply(RemoveNode(project="demo", node=node.id, delete_backing=True), USER)
    assert not (store.project_root("demo") / "files" / "a.txt").exists()


async def test_removing_a_node_also_removes_its_edges(store):
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(name="a.txt", content=b"A")], position=ORIGIN),
        USER,
    )
    canvas = read_canvas(store.project_root("demo"))
    source = next(n for n in canvas.nodes if n.type == "input")
    target = next(n for n in canvas.nodes if n.type == "agent")
    await store.apply(
        Connect(project="demo", source=source.id, target=target.id, type="data_in"), USER
    )
    await store.apply(RemoveNode(project="demo", node=source.id), USER)
    assert read_canvas(store.project_root("demo")).edges == []


async def test_repointing_a_node_updates_its_backing_path(store):
    await store.apply(WriteFile(project="demo", path="files/real.md", text="x"), USER)
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(name="a.txt", content=b"A")], position=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    await store.apply(RepointNode(project="demo", node=node.id, path="files/real.md"), USER)
    assert read_canvas(store.project_root("demo")).node(node.id).path == "files/real.md"


async def test_repointing_onto_a_path_that_does_not_exist_is_allowed(store):
    """Deliberate: repoint is the reconcile action for a node whose file
    vanished (SPEC §12). Requiring the new target to exist would add a failure
    mode to a recovery path, and the read model reports `missing` honestly."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(name="a.txt", content=b"A")], position=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    await store.apply(RepointNode(project="demo", node=node.id, path="files/not-yet.md"), USER)
    view = next(n for n in store.get_project("demo").canvas.nodes if n.id == node.id)
    assert view.path == "files/not-yet.md"
    assert view.status == "missing"


async def test_repointing_onto_a_store_owned_file_is_refused(store):
    """Without this, a node could alias canvas.json and read_file would serve
    the store's own registry back as ordinary node content."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(name="a.txt", content=b"A")], position=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=node.id, path="canvas.json"), USER)
    assert exc.value.code == "store_owned"


async def test_repointing_onto_a_path_that_swallows_another_node_is_refused(store):
    """The destructive case: repoint a stray Input node onto the agent's folder,
    then remove that Input node with delete_backing — _drop_subtree's prefix
    matching would take the entire agent with it."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(name="a.txt", content=b"A")], position=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    with pytest.raises(PathError) as exc:
        await store.apply(
            RepointNode(project="demo", node=node.id, path="agents/extractor"), USER
        )
    assert exc.value.code == "name_conflict"
    assert (store.project_root("demo") / "agents" / "extractor" / "soul.md").is_file()


async def test_importing_a_filename_containing_a_separator_is_refused(store):
    """Upload filenames are attacker-controlled. Without a separator check this
    built files/a/b.txt and died with an untyped FileNotFoundError."""
    with pytest.raises(PathError) as exc:
        await store.apply(
            ImportFiles(
                project="demo",
                files=[ImportedFile(name="a/b.txt", content=b"x")],
                position=ORIGIN,
            ),
            USER,
        )
    assert exc.value.code == "invalid_name"


async def test_repointing_a_node_back_onto_its_own_path_is_allowed_when_it_owns_children(store):
    """Regression: the collision guard treated a node's OWN child as a colliding
    stranger, so a stage owning an attached script could never be re-pointed back
    to its original path — breaking SPEC §12 reconcile for exactly the nodes most
    likely to need it. Found by the Phase 1 exit test."""
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    stage_path = "agents/extractor/workflow/10-extract"
    await store.apply(
        CreateScript(
            project="demo", owner=f"{stage_path}/scripts", name="parse", position=ORIGIN
        ),
        USER,
    )
    stage = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "stage")
    await store.apply(RepointNode(project="demo", node=stage.id, path=stage_path), USER)
    assert read_canvas(store.project_root("demo")).node(stage.id).path == stage_path


async def test_repointing_a_node_outside_the_project_is_refused(store):
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "agent")
    with pytest.raises(PathError):
        await store.apply(RepointNode(project="demo", node=node.id, path="../evil"), USER)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd backend && pytest tests/test_file_and_graph_commands.py -v`
Expected: FAIL — `ImportError: cannot import name 'WriteFile'`

- [ ] **Step 3: Write the implementation**

Add to the imports at the top of `backend/wocai/store/commands.py`:

```python
from wocai.store.canvas import Edge, EdgeType, validate_edge
from wocai.store.paths import assert_writable
```

Append to `commands.py`:

```python
class ImportedFile(BaseModel):
    name: str
    content: bytes


class ImportFiles(Command):
    project: str
    files: list[ImportedFile]
    position: Position


class WriteFile(Command):
    project: str
    path: str
    text: str


class DeleteFile(Command):
    project: str
    path: str


class MoveNode(Command):
    project: str
    node: str
    position: Position


class RepointNode(Command):
    project: str
    node: str
    path: str


class RemoveNode(Command):
    project: str
    node: str
    delete_backing: bool = False


class Connect(Command):
    project: str
    source: str
    target: str
    type: EdgeType


class Disconnect(Command):
    project: str
    edge: str


def _unique_name(folder: Path, name: str) -> str:
    """files/report.md, then report-1.md, report-2.md … on collision."""
    candidate = Path(name)
    stem, suffix = candidate.stem, candidate.suffix
    attempt, result = 0, name
    while (folder / result).exists():
        attempt += 1
        result = f"{stem}-{attempt}{suffix}"
    return result


def _require_node(canvas: Canvas, node_id: str) -> Node:
    node = canvas.node(node_id)
    if node is None:
        raise PathError("not_found", f"No node {node_id!r}")
    return node


def _import_files(root: Path, canvas: Canvas, cmd: ImportFiles) -> CommandResult:
    files_dir = root / "files"
    changed: list[str] = []
    for offset, item in enumerate(cmd.files):
        validate_segment(item.name)
        name = _unique_name(files_dir, item.name)
        relpath = f"files/{name}"
        target = resolve_in_project(root, relpath)
        target.write_bytes(item.content)
        canvas.nodes.append(
            Node(
                id=new_id("n"),
                type="input",
                path=relpath,
                # Fan out so a multi-file drop does not stack nodes on one point.
                position=Position(x=cmd.position.x, y=cmd.position.y + offset * 90),
            )
        )
        changed.append(relpath)
    return CommandResult(changed_paths=changed)


def _write_file(root: Path, canvas: Canvas, cmd: WriteFile) -> CommandResult:
    assert_writable(root, cmd.path)
    target = resolve_in_project(root, cmd.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(cmd.text, encoding="utf-8")
    return CommandResult(changed_paths=[cmd.path])


def _delete_file(root: Path, canvas: Canvas, cmd: DeleteFile) -> CommandResult:
    assert_writable(root, cmd.path)
    target = resolve_in_project(root, cmd.path)
    if not target.is_file():
        raise PathError("not_found", f"{cmd.path!r} is not a file in this project")
    target.unlink()
    return CommandResult(changed_paths=[cmd.path])


def _move_node(root: Path, canvas: Canvas, cmd: MoveNode) -> CommandResult:
    _require_node(canvas, cmd.node).position = cmd.position
    return CommandResult(node_id=cmd.node)


def _assert_no_node_collision(canvas: Canvas, node_id: str, path: str) -> None:
    """A repointed node must not alias or swallow another node.

    Sharing a path would make two nodes one file. Becoming an *ancestor* of
    another node's path is worse: this node's removal sweeps that node away
    through _drop_subtree, so repointing a stray Input node onto an agent's
    folder and then deleting it would destroy the whole agent. Being a
    descendant stays legal — a file genuinely inside an agent folder should
    disappear with it.
    """
    subject = canvas.node(node_id)
    own_prefix = f"{subject.path}/" if subject is not None else None
    for other in canvas.nodes:
        if other.id == node_id:
            continue
        # A node already nested under THIS node's current path is its own child —
        # a stage's attached script, say. That nesting predates the repoint and
        # makes nothing newly deletable, so it is not a collision. Without this,
        # a stage that owns a script can never be re-pointed back to its own path,
        # which breaks SPEC §12 reconcile for exactly the nodes most likely to
        # need it.
        if own_prefix is not None and other.path.startswith(own_prefix):
            continue
        if other.path == path:
            raise PathError("name_conflict", f"{path!r} already backs another node")
        if other.path.startswith(path + "/"):
            raise PathError(
                "name_conflict",
                f"{path!r} contains {other.path!r}, which backs another node",
            )


def _repoint_node(root: Path, canvas: Canvas, cmd: RepointNode) -> CommandResult:
    """Re-point a node at a different backing path (SPEC §12 reconcile).

    The target deliberately need NOT exist: this is the recovery action offered
    when a node's file has vanished, and the read model reports `missing`
    honestly either way. What it must not do is alias a store-owned file or
    swallow another node.
    """
    assert_writable(root, cmd.path)
    resolve_in_project(root, cmd.path)
    _assert_no_node_collision(canvas, cmd.node, cmd.path)
    _require_node(canvas, cmd.node).path = cmd.path
    return CommandResult(node_id=cmd.node)


def _remove_node(root: Path, canvas: Canvas, cmd: RemoveNode) -> CommandResult:
    node = _require_node(canvas, cmd.node)
    changed: list[str] = []
    if cmd.delete_backing:
        assert_writable(root, node.path)
        target = resolve_in_project(root, node.path)
        if target.is_dir():
            shutil.rmtree(target)
            changed.append(node.path)
        elif target.is_file():
            target.unlink()
            changed.append(node.path)
    _drop_subtree(canvas, node.path)
    return CommandResult(changed_paths=changed)


def _connect(root: Path, canvas: Canvas, cmd: Connect) -> CommandResult:
    validate_edge(canvas, cmd.source, cmd.target, cmd.type)
    canvas.edges.append(
        Edge(id=new_id("e"), source=cmd.source, target=cmd.target, type=cmd.type)
    )
    return CommandResult()


def _disconnect(root: Path, canvas: Canvas, cmd: Disconnect) -> CommandResult:
    remaining = [edge for edge in canvas.edges if edge.id != cmd.edge]
    if len(remaining) == len(canvas.edges):
        raise PathError("not_found", f"No edge {cmd.edge!r}")
    canvas.edges = remaining
    return CommandResult()


CANVAS_HANDLERS[ImportFiles] = _import_files
CANVAS_HANDLERS[WriteFile] = _write_file
CANVAS_HANDLERS[DeleteFile] = _delete_file
CANVAS_HANDLERS[MoveNode] = _move_node
CANVAS_HANDLERS[RepointNode] = _repoint_node
CANVAS_HANDLERS[RemoveNode] = _remove_node
CANVAS_HANDLERS[Connect] = _connect
CANVAS_HANDLERS[Disconnect] = _disconnect
```

Note `_remove_node` uses `_drop_subtree(canvas, node.path)`, so removing an agent
node from the canvas also drops its workflow and stage nodes — they cannot be
left orphaned pointing into a folder no node owns.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd backend && pytest tests/test_file_and_graph_commands.py -v`
Expected: all PASS

- [ ] **Step 5: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: green — the whole backend store is now complete and tested.

---
## Task 10: API layer, event hub, and WebSocket

Every mutating route is three lines: build a command, `apply` it, return the
fresh project view. Returning the view means the initiating client never waits
for its own WebSocket echo.

**Files:**
- Create: `backend/wocai/hub.py`, `backend/wocai/api/deps.py`,
  `backend/wocai/api/projects.py`, `backend/wocai/api/objects.py`,
  `backend/wocai/api/files.py`, `backend/wocai/api/graph.py`,
  `backend/wocai/api/ws.py`
- Modify: `backend/wocai/api/__init__.py`, `backend/wocai/main.py`
- Test: `backend/tests/test_api.py`

**Interfaces:**
- Consumes: everything in `wocai.store`
- Produces:
  - `EventHub` with `subscribe(project_id) -> asyncio.Queue`,
    `unsubscribe(project_id, queue)`, `async broadcast(project_id, type, payload, author)`
  - `deps.current_author() -> Author`, `deps.get_store(request)`, `deps.get_hub(request)`
  - `MutationResponse(project: ProjectView, node_id: str | None)`
  - `app.state.store: ProjectStore`, `app.state.hub: EventHub`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_api.py`:

```python
from pathlib import Path

import httpx
import pytest

from wocai.api.deps import current_author
from wocai.main import create_app


@pytest.fixture
def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    app = create_app()
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ), app


async def test_creating_and_listing_a_project(client):
    http, _ = client
    async with http:
        created = await http.post("/api/projects", json={"name": "Demo Project"})
        assert created.status_code == 200
        assert created.json()["id"] == "demo-project"
        listed = await http.get("/api/projects")
        assert [p["id"] for p in listed.json()["projects"]] == ["demo-project"]


async def test_getting_a_project_returns_the_derived_view(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        view = (await http.get("/api/projects/demo")).json()
        assert view == {"id": "demo", "canvas": {"nodes": [], "edges": []}, "unplaced": []}


async def test_creating_an_agent_returns_the_new_canvas_and_node_id(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        response = await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 10, "y": 20}},
        )
        body = response.json()
        assert body["node_id"]
        types = sorted(n["type"] for n in body["project"]["canvas"]["nodes"])
        assert types == ["agent", "workflow"]


@pytest.mark.parametrize(
    "bad,expected_code",
    [
        # `..` is caught syntactically by validate_segment...
        ("../escape.md", "invalid_name"),
        # ...while an absolute path is refused by normalize_relpath itself.
        ("/etc/passwd", "path_outside_project"),
    ],
)
async def test_a_path_escape_attempt_returns_the_error_envelope(client, bad, expected_code):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        response = await http.put(
            "/api/projects/demo/file",
            params={"path": bad},
            json={"text": "x"},
        )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == expected_code


async def test_writing_canvas_json_through_the_file_route_is_refused(client):
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        response = await http.put(
            "/api/projects/demo/file", params={"path": "canvas.json"}, json={"text": "{}"}
        )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "store_owned"


async def test_an_unknown_project_is_a_404_envelope(client):
    http, _ = client
    async with http:
        response = await http.get("/api/projects/ghost")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


# Every mutating route in the app. Update deliberately when routes are added —
# the count assertion below is what stops this test silently inspecting nothing.
MUTATING_ROUTE_COUNT = 19


def test_every_mutating_route_carries_the_author_dependency():
    """The team-readiness seam (SPEC §9) must be present on every write.

    Introspect the routers directly, NOT `app.routes`. FastAPI's
    `include_router` is lazy: `app.routes` holds `_IncludedRouter` wrappers
    whose `methods` is None, so a scan over it matches nothing, finds no
    offenders, and passes while proving nothing. This test was originally
    written that way and was caught only by deliberately deleting a
    `Depends(current_author)` and seeing it still pass.

    The count assertion is therefore load-bearing: it fails if this test ever
    stops seeing the real route surface.
    """
    from fastapi.routing import APIRoute

    from wocai.api import files, graph, objects, projects

    mutating = [
        route
        for module in (projects, objects, files, graph)
        for route in module.router.routes
        if isinstance(route, APIRoute)
        and route.methods & {"POST", "PUT", "PATCH", "DELETE"}
    ]

    assert len(mutating) == MUTATING_ROUTE_COUNT, (
        f"inspected {len(mutating)} mutating routes, expected {MUTATING_ROUTE_COUNT} — "
        "either a route was added without updating this count, or this test has "
        "stopped seeing the real routes"
    )

    offenders = [
        f"{sorted(route.methods)} {route.path}"
        for route in mutating
        if current_author not in [d.call for d in route.dependant.dependencies]
    ]
    assert offenders == []


async def test_a_mutation_broadcasts_a_canvas_changed_event(client):
    http, app = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        queue = app.state.hub.subscribe("demo")
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
    event = queue.get_nowait()
    assert event["type"] == "canvas.changed"
    assert event["seq"] >= 1
    assert event["author"] == {"kind": "user", "id": "local"}
    assert len(event["payload"]["canvas"]["nodes"]) == 2


async def test_every_route_is_reachable_through_http(client):
    """Call every route through the real HTTP layer, once.

    The store-command tests cover behaviour thoroughly. This covers the *wiring*
    the store tests cannot see: path spelling, path-parameter binding,
    request-body field names, response envelope, dependency resolution.

    That gap is not hypothetical — it is exactly how /ws shipped broken. Its hub
    was well tested via `app.state.hub.subscribe(...)`, the endpoint itself was
    never called, and it raised on every connection while the suite stayed green.
    A route that is only ever tested as a command is a route nobody has run.
    """
    http, _ = client
    async with http:
        assert (await http.post("/api/projects", json={"name": "walk"})).status_code == 200

        agent = await http.post(
            "/api/projects/walk/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        assert agent.status_code == 200, agent.text
        agent_node_id = agent.json()["node_id"]

        for name in ("extract", "classify"):
            created = await http.post(
                "/api/projects/walk/agents/extractor/stages", json={"name": name}
            )
            assert created.status_code == 200, created.text

        assert (
            await http.post(
                "/api/projects/walk/agents/extractor/stages/reorder",
                json={"order": ["20-classify", "10-extract"]},
            )
        ).status_code == 200
        assert (
            await http.patch(
                "/api/projects/walk/agents/extractor/stages/10-classify",
                json={"name": "sorted"},
            )
        ).status_code == 200
        assert (
            await http.delete("/api/projects/walk/agents/extractor/stages/20-extract")
        ).status_code == 200

        assert (
            await http.post(
                "/api/projects/walk/scripts",
                json={
                    "owner": "agents/extractor/workflow/10-sorted/scripts",
                    "name": "parse",
                    "position": {"x": 0, "y": 0},
                },
            )
        ).status_code == 200
        output = await http.post(
            "/api/projects/walk/outputs",
            json={"agent": "extractor", "filename": "report.md", "position": {"x": 0, "y": 0}},
        )
        assert output.status_code == 200, output.text
        output_node_id = output.json()["node_id"]

        imported = await http.post(
            "/api/projects/walk/files",
            data={"x": "10", "y": "20"},
            files={"uploads": ("dropped.txt", b"hello", "text/plain")},
        )
        assert imported.status_code == 200, imported.text
        input_node_id = next(
            n["id"] for n in imported.json()["project"]["canvas"]["nodes"] if n["type"] == "input"
        )

        read = await http.get("/api/projects/walk/file", params={"path": "files/dropped.txt"})
        assert read.status_code == 200 and read.json()["text"] == "hello"
        assert (
            await http.put(
                "/api/projects/walk/file",
                params={"path": "agents/extractor/soul.md"},
                json={"text": "# rewritten"},
            )
        ).status_code == 200

        edge = await http.post(
            "/api/projects/walk/edges",
            json={"source": input_node_id, "target": agent_node_id, "type": "data_in"},
        )
        assert edge.status_code == 200, edge.text
        edge_id = edge.json()["project"]["canvas"]["edges"][0]["id"]
        assert (await http.delete(f"/api/projects/walk/edges/{edge_id}")).status_code == 200

        assert (
            await http.patch(
                f"/api/projects/walk/nodes/{input_node_id}",
                json={"position": {"x": 99, "y": 99}},
            )
        ).status_code == 200
        assert (
            await http.delete(f"/api/projects/walk/nodes/{output_node_id}")
        ).status_code == 200
        assert (
            await http.delete("/api/projects/walk/file", params={"path": "files/dropped.txt"})
        ).status_code == 200

        assert (
            await http.patch("/api/projects/walk/agents/extractor", json={"name": "puller"})
        ).status_code == 200
        assert (await http.delete("/api/projects/walk/agents/puller")).status_code == 200

        renamed = await http.patch("/api/projects/walk", json={"name": "walked"})
        assert renamed.status_code == 200 and renamed.json()["id"] == "walked"
        assert (await http.delete("/api/projects/walked")).status_code == 204


@pytest.mark.parametrize(
    "body,expected",
    [
        ({}, "must carry"),
        ({"position": {"x": 1, "y": 2}, "path": "files/a.txt"}, "not both"),
    ],
)
async def test_an_ambiguous_or_empty_node_patch_is_refused(client, body, expected):
    """A patch says move OR repoint. Accepting both and picking one silently is a
    footgun for any caller that over-supplies fields — including Phase 3's
    Assistant, where it would turn an intended move into a repoint."""
    http, _ = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        created = await http.post(
            "/api/projects/demo/agents", json={"name": "a", "position": {"x": 0, "y": 0}}
        )
        node_id = created.json()["node_id"]
        response = await http.patch(f"/api/projects/demo/nodes/{node_id}", json=body)
    assert response.status_code == 400
    assert expected in response.json()["error"]["message"]


def test_the_websocket_endpoint_delivers_canvas_events(tmp_path, monkeypatch):
    """Connect through the real /ws route, not by subscribing to the hub directly.

    The two tests above reach the hub via `app.state.hub.subscribe(...)`, which
    bypasses the endpoint entirely. That is why they stayed green while /ws
    raised on every single connection: its dependency asked for a `Request`,
    which does not exist in a WebSocket scope. A transport needs at least one
    test that actually uses the transport.
    """
    from fastapi.testclient import TestClient

    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()

    with TestClient(create_app()) as client:
        client.post("/api/projects", json={"name": "demo"})
        with client.websocket_connect("/ws?project=demo") as socket:
            client.post(
                "/api/projects/demo/agents",
                json={"name": "extractor", "position": {"x": 0, "y": 0}},
            )
            event = socket.receive_json()

    assert event["type"] == "canvas.changed"
    assert event["seq"] >= 1
    assert len(event["payload"]["canvas"]["nodes"]) == 2


async def test_sequence_numbers_increase_per_project(client):
    http, app = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        queue = app.state.hub.subscribe("demo")
        for name in ("a", "b"):
            await http.post(
                "/api/projects/demo/agents",
                json={"name": name, "position": {"x": 0, "y": 0}},
            )
    seqs = [queue.get_nowait()["seq"] for _ in range(queue.qsize())]
    assert seqs == sorted(seqs)
    assert len(set(seqs)) == len(seqs)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd backend && pytest tests/test_api.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wocai.api.deps'`

- [ ] **Step 3: Write the hub**

`backend/wocai/hub.py`:

```python
from __future__ import annotations

import asyncio
from collections import defaultdict


class EventHub:
    """Fan-out of canvas and file events to every client watching a project."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._seq: dict[str, int] = defaultdict(int)

    def subscribe(self, project_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self._subscribers[project_id].add(queue)
        return queue

    def unsubscribe(self, project_id: str, queue: asyncio.Queue) -> None:
        self._subscribers[project_id].discard(queue)

    async def broadcast(
        self, project_id: str, event_type: str, payload: dict, author: dict
    ) -> None:
        self._seq[project_id] += 1
        event = {
            "type": event_type,
            "seq": self._seq[project_id],
            "payload": payload,
            "author": author,
        }
        for queue in list(self._subscribers[project_id]):
            queue.put_nowait(event)
```

- [ ] **Step 4: Write the dependencies**

`backend/wocai/api/deps.py`:

```python
from __future__ import annotations

from fastapi import Request
from starlette.requests import HTTPConnection

from wocai.hub import EventHub
from wocai.store.commands import Author
from wocai.store.store import ProjectStore


def current_author() -> Author:
    """The auth seam (SPEC §9): built, inert. v1 is always the local user."""
    return Author(kind="user", id="local")


def get_store(request: Request) -> ProjectStore:
    # Request-only, deliberately: no WebSocket route needs the store today.
    # If one ever does, widen this to HTTPConnection as get_hub already is —
    # a Request parameter cannot resolve in a WebSocket scope.
    return request.app.state.store


def get_hub(connection: HTTPConnection) -> EventHub:
    """Typed as HTTPConnection, the common base of Request and WebSocket.

    A `Request` parameter cannot be resolved in a WebSocket scope — FastAPI
    injects a `WebSocket` there — so asking for one makes every /ws connection
    fail at dependency resolution before the handler ever runs.
    """
    return connection.app.state.hub
```

- [ ] **Step 5: Write the routers**

`backend/wocai/api/projects.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from wocai.api.deps import current_author, get_store
from wocai.store.commands import Author, CreateProject, DeleteProject, RenameProject
from wocai.store.store import ProjectStore, ProjectView

router = APIRouter()


class ProjectName(BaseModel):
    name: str


@router.get("/projects")
async def list_projects(store: ProjectStore = Depends(get_store)) -> dict:
    return {"projects": [p.model_dump() for p in store.list_projects()]}


@router.post("/projects")
async def create_project(
    body: ProjectName,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> dict:
    result = await store.apply(CreateProject(name=body.name), author)
    return {"id": result.project_id}


@router.get("/projects/{project_id}")
async def get_project(
    project_id: str, store: ProjectStore = Depends(get_store)
) -> ProjectView:
    return store.get_project(project_id)


@router.patch("/projects/{project_id}")
async def rename_project(
    project_id: str,
    body: ProjectName,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> dict:
    result = await store.apply(RenameProject(project=project_id, name=body.name), author)
    return {"id": result.project_id}


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> Response:
    await store.apply(DeleteProject(project=project_id), author)
    return Response(status_code=204)
```

`backend/wocai/api/objects.py` — agents, stages, scripts, outputs. Every handler
follows the same three-line shape:

```python
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import current_author, get_store
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    Command,
    CreateAgent,
    CreateOutput,
    CreateScript,
    CreateStage,
    DeleteAgent,
    DeleteStage,
    RenameAgent,
    RenameStage,
    ReorderStages,
)
from wocai.store.store import ProjectStore, ProjectView

router = APIRouter()


class MutationResponse(BaseModel):
    project: ProjectView
    node_id: str | None = None


async def run(store: ProjectStore, cmd: Command, author: Author, project_id: str) -> MutationResponse:
    result = await store.apply(cmd, author)
    return MutationResponse(project=store.get_project(project_id), node_id=result.node_id)


class NewAgent(BaseModel):
    name: str
    position: Position


class Rename(BaseModel):
    name: str


class NewStage(BaseModel):
    name: str
    after: int | None = None
    at_front: bool = False


class StageOrder(BaseModel):
    order: list[str]


class NewScript(BaseModel):
    owner: str
    name: str
    position: Position


class NewOutput(BaseModel):
    agent: str
    filename: str
    position: Position


@router.post("/projects/{project_id}/agents")
async def create_agent(
    project_id: str,
    body: NewAgent,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = CreateAgent(project=project_id, name=body.name, position=body.position)
    return await run(store, cmd, author, project_id)


@router.patch("/projects/{project_id}/agents/{agent}")
async def rename_agent(
    project_id: str,
    agent: str,
    body: Rename,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = RenameAgent(project=project_id, agent=agent, name=body.name)
    return await run(store, cmd, author, project_id)


@router.delete("/projects/{project_id}/agents/{agent}")
async def delete_agent(
    project_id: str,
    agent: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = DeleteAgent(project=project_id, agent=agent)
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/agents/{agent}/stages")
async def create_stage(
    project_id: str,
    agent: str,
    body: NewStage,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = CreateStage(
        project=project_id, agent=agent, name=body.name, after=body.after, at_front=body.at_front
    )
    return await run(store, cmd, author, project_id)


@router.patch("/projects/{project_id}/agents/{agent}/stages/{folder}")
async def rename_stage(
    project_id: str,
    agent: str,
    folder: str,
    body: Rename,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = RenameStage(project=project_id, agent=agent, folder=folder, name=body.name)
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/agents/{agent}/stages/reorder")
async def reorder_stages(
    project_id: str,
    agent: str,
    body: StageOrder,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = ReorderStages(project=project_id, agent=agent, order=body.order)
    return await run(store, cmd, author, project_id)


@router.delete("/projects/{project_id}/agents/{agent}/stages/{folder}")
async def delete_stage(
    project_id: str,
    agent: str,
    folder: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = DeleteStage(project=project_id, agent=agent, folder=folder)
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/scripts")
async def create_script(
    project_id: str,
    body: NewScript,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = CreateScript(
        project=project_id, owner=body.owner, name=body.name, position=body.position
    )
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/outputs")
async def create_output(
    project_id: str,
    body: NewOutput,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = CreateOutput(
        project=project_id, agent=body.agent, filename=body.filename, position=body.position
    )
    return await run(store, cmd, author, project_id)
```

`backend/wocai/api/files.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel

from wocai.api.deps import current_author, get_store
from wocai.api.objects import MutationResponse, run
from wocai.store.canvas import Position
from wocai.store.commands import Author, DeleteFile, ImportedFile, ImportFiles, WriteFile
from wocai.store.store import FileContent, ProjectStore

router = APIRouter()


class FileText(BaseModel):
    text: str


@router.get("/projects/{project_id}/file")
async def read_file(
    project_id: str, path: str, store: ProjectStore = Depends(get_store)
) -> FileContent:
    return store.read_file(project_id, path)


@router.put("/projects/{project_id}/file")
async def write_file(
    project_id: str,
    path: str,
    body: FileText,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = WriteFile(project=project_id, path=path, text=body.text)
    return await run(store, cmd, author, project_id)


@router.delete("/projects/{project_id}/file")
async def delete_file(
    project_id: str,
    path: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = DeleteFile(project=project_id, path=path)
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/files")
async def import_files(
    project_id: str,
    x: float = Form(...),
    y: float = Form(...),
    uploads: list[UploadFile] = File(...),
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    files = [
        ImportedFile(name=upload.filename or "unnamed", content=await upload.read())
        for upload in uploads
    ]
    cmd = ImportFiles(project=project_id, files=files, position=Position(x=x, y=y))
    return await run(store, cmd, author, project_id)
```

`backend/wocai/api/graph.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import current_author, get_store
from wocai.api.objects import MutationResponse, run
from wocai.store.canvas import EdgeType, Position
from wocai.store.commands import (
    Author,
    Connect,
    Disconnect,
    MoveNode,
    RemoveNode,
    RepointNode,
)
from wocai.store.store import ProjectStore

router = APIRouter()


class NodePatch(BaseModel):
    position: Position | None = None
    path: str | None = None


class NewEdge(BaseModel):
    source: str
    target: str
    type: EdgeType


@router.patch("/projects/{project_id}/nodes/{node_id}")
async def patch_node(
    project_id: str,
    node_id: str,
    body: NodePatch,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    if body.path is not None and body.position is not None:
        # Fail closed rather than quietly picking one. Phase 3's Assistant calls
        # these same routes, and an LLM over-supplying fields is likely — silently
        # preferring `path` would turn an intended move into a repoint.
        raise PathError(
            "invalid_name",
            "A node patch carries a position or a path, not both — say which you mean",
        )
    if body.path is not None:
        cmd = RepointNode(project=project_id, node=node_id, path=body.path)
    elif body.position is not None:
        cmd = MoveNode(project=project_id, node=node_id, position=body.position)
    else:
        raise PathError("invalid_name", "A node patch must carry a position or a path")
    return await run(store, cmd, author, project_id)


@router.delete("/projects/{project_id}/nodes/{node_id}")
async def remove_node(
    project_id: str,
    node_id: str,
    delete_backing: bool = False,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = RemoveNode(project=project_id, node=node_id, delete_backing=delete_backing)
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/edges")
async def connect(
    project_id: str,
    body: NewEdge,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = Connect(project=project_id, source=body.source, target=body.target, type=body.type)
    return await run(store, cmd, author, project_id)


@router.delete("/projects/{project_id}/edges/{edge_id}")
async def disconnect(
    project_id: str,
    edge_id: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = Disconnect(project=project_id, edge=edge_id)
    return await run(store, cmd, author, project_id)
```

Add `from wocai.store.paths import PathError` to `graph.py`.

`backend/wocai/api/ws.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from wocai.api.deps import get_hub
from wocai.hub import EventHub

router = APIRouter()


@router.websocket("/ws")
async def canvas_socket(
    websocket: WebSocket, project: str, hub: EventHub = Depends(get_hub)
) -> None:
    await websocket.accept()
    queue = hub.subscribe(project)
    try:
        while True:
            await websocket.send_json(await queue.get())
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(project, queue)
```

- [ ] **Step 6: Wire everything together in `main.py` and `api/__init__.py`**

Replace `backend/wocai/api/__init__.py`:

```python
from fastapi import APIRouter

from wocai.api import files, graph, objects, projects

router = APIRouter()
router.include_router(projects.router)
router.include_router(objects.router)
router.include_router(files.router)
router.include_router(graph.router)


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
```

Replace `backend/wocai/main.py`:

```python
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from wocai.api import router
from wocai.api import ws
from wocai.hub import EventHub
from wocai.settings import load_settings
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

_STATUS_FOR_CODE = {
    "path_outside_project": 400,
    "invalid_name": 400,
    "store_owned": 400,
    "not_found": 404,
    "name_conflict": 409,
    "invalid_edge": 409,
}


def create_app() -> FastAPI:
    settings = load_settings()
    hub = EventHub()
    store = ProjectStore(projects_root=settings.projects_root)

    async def on_change(project_id: str, info: dict) -> None:
        try:
            view = store.get_project(project_id)
        except PathError:
            await hub.broadcast(project_id, "project.deleted", {}, info["author"])
            return
        await hub.broadcast(project_id, "canvas.changed", view.model_dump(), info["author"])
        for path in info["changed_paths"]:
            await hub.broadcast(project_id, "file.changed", {"path": path}, info["author"])

    store.on_change = on_change

    app = FastAPI(title="Wocai", version="0.1.0")
    app.state.settings = settings
    app.state.store = store
    app.state.hub = hub
    app.include_router(router, prefix="/api")
    app.include_router(ws.router)

    @app.exception_handler(PathError)
    async def handle_path_error(request: Request, exc: PathError) -> JSONResponse:
        return JSONResponse(
            status_code=_STATUS_FOR_CODE.get(exc.code, 400),
            content={"error": {"code": exc.code, "message": exc.message, "detail": None}},
        )

    return app


app = create_app()
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `cd backend && pytest tests/test_api.py -v`
Expected: all PASS

- [ ] **Step 8: Checkpoint — the whole backend**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Expected: green. Phase 1's backend is complete.

---

## Task 11: Frontend scaffold, API client, and the canvas store

The store's discipline is the load-bearing part: server state is held verbatim
and replaced wholesale, never merged. The only local-authoritative state is an
in-flight drag position.

**Files:**
- Create: `frontend/package.json`, `frontend/vite.config.ts`,
  `frontend/tsconfig.json`, `frontend/index.html`, `frontend/src/main.tsx`,
  `frontend/src/api/types.ts`, `frontend/src/api/client.ts`,
  `frontend/src/store/canvasStore.ts`
- Test: `frontend/src/store/canvasStore.test.ts`

**Interfaces:**
- Consumes: the REST contract from Task 10.
- Produces: `useCanvasStore` (Zustand) with `replaceFromServer`, `applyEvent`,
  `setDragPosition`, `setConnection`, `reset`; `api` client functions
  `listProjects`, `createProject`, `getProject`, `createAgent`, `createStage`,
  `reorderStages`, `writeFile`, `readFile`, `importFiles`, `patchNode`,
  `removeNode`, `connect`, `disconnect`.

- [ ] **Step 1: Scaffold the Vite app**

Run: `cd frontend && npm create vite@latest . -- --template react-ts` (accept
overwriting into the existing folder), then:

Run: `npm install reactflow zustand @uiw/react-codemirror @codemirror/lang-markdown @codemirror/lang-python`
Run: `npm install -D vitest`

Add to `frontend/package.json` scripts: `"test": "vitest run"`.

**Typecheck with `npx tsc -b --noEmit`, never bare `npx tsc --noEmit`.** The Vite
scaffold's root `tsconfig.json` uses `"files": []` plus `"references"`, which bare
`tsc` honours by checking **zero files** — it exits 0 having verified nothing. Only
the build-mode flag walks the referenced projects.

Set `frontend/vite.config.ts`:

```ts
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8700',
      '/ws': { target: 'ws://localhost:8700', ws: true },
    },
  },
})
```

- [ ] **Step 2: Write the failing store tests**

`frontend/src/store/canvasStore.test.ts`:

```ts
import { beforeEach, describe, expect, it } from 'vitest'

import { useCanvasStore } from './canvasStore'
import type { NodeView, ProjectView } from '../api/types'

const node = (id: string, x = 0, y = 0): NodeView => ({
  id,
  type: 'input',
  path: `files/${id}.txt`,
  position: { x, y },
  parent: null,
  label: `${id}.txt`,
  status: 'ok',
})

const view = (nodes: NodeView[]): ProjectView => ({
  id: 'demo',
  canvas: { nodes, edges: [] },
  unplaced: [],
})

beforeEach(() => useCanvasStore.getState().reset())

describe('canvasStore', () => {
  it('takes server state verbatim', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 1)
    expect(useCanvasStore.getState().nodes.map((n) => n.id)).toEqual(['a'])
    expect(useCanvasStore.getState().seq).toBe(1)
  })

  it('drops a node the server no longer reports rather than merging it', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a'), node('b')]), 1)
    useCanvasStore.getState().replaceFromServer(view([node('b')]), 2)
    expect(useCanvasStore.getState().nodes.map((n) => n.id)).toEqual(['b'])
  })

  it('ignores an event whose seq is not newer', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 5)
    useCanvasStore.getState().applyEvent({
      type: 'canvas.changed',
      seq: 5,
      payload: view([]),
      author: { kind: 'user', id: 'local' },
    })
    expect(useCanvasStore.getState().nodes.map((n) => n.id)).toEqual(['a'])
  })

  it('applies an event whose seq is newer', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 1)
    useCanvasStore.getState().applyEvent({
      type: 'canvas.changed',
      seq: 2,
      payload: view([node('c')]),
      author: { kind: 'user', id: 'local' },
    })
    expect(useCanvasStore.getState().nodes.map((n) => n.id)).toEqual(['c'])
  })

  it('keeps a drag position until the server confirms that same position', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a', 0, 0)]), 1)
    useCanvasStore.getState().setDragPosition('a', { x: 50, y: 50 })
    useCanvasStore.getState().replaceFromServer(view([node('a', 0, 0)]), 2)
    expect(useCanvasStore.getState().dragPositions.a).toEqual({ x: 50, y: 50 })
    useCanvasStore.getState().replaceFromServer(view([node('a', 50, 50)]), 3)
    expect(useCanvasStore.getState().dragPositions.a).toBeUndefined()
  })

  it('forgets drag positions for nodes that no longer exist', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 1)
    useCanvasStore.getState().setDragPosition('a', { x: 5, y: 5 })
    useCanvasStore.getState().replaceFromServer(view([]), 2)
    expect(useCanvasStore.getState().dragPositions).toEqual({})
  })
})
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `cd frontend && npm test`
Expected: FAIL — cannot resolve `./canvasStore`

- [ ] **Step 4: Write the types and the store**

`frontend/src/api/types.ts`:

```ts
export type NodeType = 'input' | 'agent' | 'workflow' | 'stage' | 'script' | 'output'
export type EdgeType = 'data_in' | 'data_out' | 'chain' | 'attach'

export interface XY { x: number; y: number }

export interface NodeView {
  id: string
  type: NodeType
  path: string
  position: XY | null
  parent: string | null
  label: string
  status: 'ok' | 'missing' | 'placeholder'
}

export interface EdgeView {
  id: string
  source: string
  target: string
  type: EdgeType
}

export interface ProjectView {
  id: string
  canvas: { nodes: NodeView[]; edges: EdgeView[] }
  unplaced: string[]
}

export interface MutationResponse {
  project: ProjectView
  node_id: string | null
}

export interface WsEvent {
  type: 'canvas.changed' | 'file.changed' | 'project.deleted'
  seq: number
  payload: unknown
  author: { kind: string; id: string }
}

export interface ApiError {
  code: string
  message: string
  detail: string | null
}
```

`frontend/src/store/canvasStore.ts`:

```ts
import { create } from 'zustand'

import type { EdgeView, NodeView, ProjectView, WsEvent, XY } from '../api/types'

type Connection = 'closed' | 'connecting' | 'open'

interface CanvasState {
  projectId: string | null
  nodes: NodeView[]
  edges: EdgeView[]
  unplaced: string[]
  seq: number
  connection: Connection
  dragPositions: Record<string, XY>
  reset: () => void
  replaceFromServer: (view: ProjectView, seq?: number) => void
  applyEvent: (event: WsEvent) => void
  setDragPosition: (id: string, position: XY) => void
  setConnection: (connection: Connection) => void
}

const EMPTY = {
  projectId: null,
  nodes: [] as NodeView[],
  edges: [] as EdgeView[],
  unplaced: [] as string[],
  seq: 0,
  connection: 'closed' as Connection,
  dragPositions: {} as Record<string, XY>,
}

/** A drag position lives only until the server reports that same position. */
function pruneDragPositions(
  current: Record<string, XY>,
  nodes: NodeView[],
): Record<string, XY> {
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const next: Record<string, XY> = {}
  for (const [id, local] of Object.entries(current)) {
    const node = byId.get(id)
    if (!node) continue
    if (node.position && node.position.x === local.x && node.position.y === local.y) continue
    next[id] = local
  }
  return next
}

export const useCanvasStore = create<CanvasState>((set, get) => ({
  ...EMPTY,

  reset: () => set({ ...EMPTY, dragPositions: {} }),

  // SPEC §12: the server is always authoritative. Replace, never merge — this
  // is what makes reconnect correct with no reconciliation logic.
  replaceFromServer: (view, seq) =>
    set((state) => ({
      projectId: view.id,
      nodes: view.canvas.nodes,
      edges: view.canvas.edges,
      unplaced: view.unplaced,
      seq: seq ?? state.seq,
      dragPositions: pruneDragPositions(state.dragPositions, view.canvas.nodes),
    })),

  applyEvent: (event) => {
    if (event.seq <= get().seq) return // stale or duplicate frame
    if (event.type === 'canvas.changed') {
      get().replaceFromServer(event.payload as ProjectView, event.seq)
    } else {
      set({ seq: event.seq })
    }
  },

  setDragPosition: (id, position) =>
    set((state) => ({ dragPositions: { ...state.dragPositions, [id]: position } })),

  setConnection: (connection) => set({ connection }),
}))
```

- [ ] **Step 5: Write the API client**

`frontend/src/api/client.ts`:

```ts
import type { EdgeType, FileContent, MutationResponse, ProjectView, XY } from './types'

export class ApiFailure extends Error {
  readonly code: string

  // Written out longhand rather than as a TypeScript parameter property:
  // parameter properties emit runtime code, which the Vite scaffold's
  // `erasableSyntaxOnly` default forbids. Keeping the scaffold's defaults
  // intact matters more than saving three lines here.
  constructor(code: string, message: string) {
    super(message)
    this.code = code
  }
}

/**
 * Client-side sentinel for a response that is not our error envelope at all:
 * a proxy error page, a dropped backend, or FastAPI's own validation-error
 * shape (`{"detail": [...]}`, which a malformed request body produces). The
 * six server-side codes are unchanged — this one never crosses the wire.
 */
export const TRANSPORT_ERROR = 'transport'

function toFailure(body: unknown, response: Response): ApiFailure {
  const envelope = (body as { error?: { code?: string; message?: string } } | null)?.error
  if (envelope?.code && envelope?.message) {
    return new ApiFailure(envelope.code, envelope.message)
  }
  return new ApiFailure(TRANSPORT_ERROR, `${response.status} ${response.statusText}`)
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      headers: init?.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
      ...init,
    })
  } catch (cause) {
    // fetch() rejects before any response exists: the backend is down, the
    // request was aborted, DNS failed. Without this the "callers only ever see
    // an ApiFailure" guarantee is false in exactly the case that matters most —
    // an outage, which is when the UI most needs to say something useful.
    throw new ApiFailure(
      TRANSPORT_ERROR,
      cause instanceof Error ? cause.message : 'Network request failed',
    )
  }
  if (response.status === 204) return undefined as T

  let body: unknown
  try {
    body = await response.json()
  } catch {
    // Not JSON at all. Callers must always be able to catch an ApiFailure,
    // never a raw SyntaxError from the parse.
    throw new ApiFailure(TRANSPORT_ERROR, `${response.status} ${response.statusText}`)
  }
  if (!response.ok) throw toFailure(body, response)
  return body as T
}

const json = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) })

export const api = {
  listProjects: () => request<{ projects: { id: string }[] }>('/api/projects'),
  createProject: (name: string) => request<{ id: string }>('/api/projects', json({ name })),
  getProject: (id: string) => request<ProjectView>(`/api/projects/${id}`),
  renameProject: (id: string, name: string) =>
    request<{ id: string }>(`/api/projects/${id}`, { method: 'PATCH', body: JSON.stringify({ name }) }),
  deleteProject: (id: string) => request<void>(`/api/projects/${id}`, { method: 'DELETE' }),

  createAgent: (p: string, name: string, position: XY) =>
    request<MutationResponse>(`/api/projects/${p}/agents`, json({ name, position })),
  deleteAgent: (p: string, agent: string) =>
    request<MutationResponse>(`/api/projects/${p}/agents/${agent}`, { method: 'DELETE' }),
  createStage: (p: string, agent: string, name: string, after?: number, atFront = false) =>
    request<MutationResponse>(
      `/api/projects/${p}/agents/${agent}/stages`,
      json({ name, after: after ?? null, at_front: atFront }),
    ),
  reorderStages: (p: string, agent: string, order: string[]) =>
    request<MutationResponse>(`/api/projects/${p}/agents/${agent}/stages/reorder`, json({ order })),
  deleteStage: (p: string, agent: string, folder: string) =>
    request<MutationResponse>(`/api/projects/${p}/agents/${agent}/stages/${folder}`, { method: 'DELETE' }),
  createScript: (p: string, owner: string, name: string, position: XY) =>
    request<MutationResponse>(`/api/projects/${p}/scripts`, json({ owner, name, position })),
  createOutput: (p: string, agent: string, filename: string, position: XY) =>
    request<MutationResponse>(`/api/projects/${p}/outputs`, json({ agent, filename, position })),

  readFile: (p: string, path: string) =>
    request<FileContent>(`/api/projects/${p}/file?path=${encodeURIComponent(path)}`),
  writeFile: (p: string, path: string, text: string) =>
    request<MutationResponse>(`/api/projects/${p}/file?path=${encodeURIComponent(path)}`, {
      method: 'PUT',
      body: JSON.stringify({ text }),
    }),
  importFiles: (p: string, files: File[], position: XY) => {
    const form = new FormData()
    form.append('x', String(position.x))
    form.append('y', String(position.y))
    files.forEach((file) => form.append('uploads', file))
    return request<MutationResponse>(`/api/projects/${p}/files`, { method: 'POST', body: form })
  },

  patchNode: (p: string, node: string, patch: { position?: XY; path?: string }) =>
    request<MutationResponse>(`/api/projects/${p}/nodes/${node}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  removeNode: (p: string, node: string, deleteBacking = false) =>
    request<MutationResponse>(
      `/api/projects/${p}/nodes/${node}?delete_backing=${deleteBacking}`,
      { method: 'DELETE' },
    ),
  connect: (p: string, source: string, target: string, type: EdgeType) =>
    request<MutationResponse>(`/api/projects/${p}/edges`, json({ source, target, type })),
  disconnect: (p: string, edge: string) =>
    request<MutationResponse>(`/api/projects/${p}/edges/${edge}`, { method: 'DELETE' }),
}
```

Add `FileContent` to `types.ts`:

```ts
export interface FileContent {
  path: string
  text: string | null
  binary: boolean
}
```

- [ ] **Step 6: Add client error-shape tests**

`frontend/src/api/client.test.ts`:

```ts
import { afterEach, expect, it, vi } from 'vitest'

import { ApiFailure, TRANSPORT_ERROR, api } from './client'

afterEach(() => vi.unstubAllGlobals())

function respondWith(body: string, status: number, contentType = 'application/json') {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(body, { status, headers: { 'Content-Type': contentType } })),
  )
}

it('surfaces the server error envelope as an ApiFailure', async () => {
  respondWith(JSON.stringify({ error: { code: 'name_conflict', message: 'taken' } }), 409)
  await expect(api.createProject('x')).rejects.toMatchObject({
    code: 'name_conflict',
    message: 'taken',
  })
})

it('turns a validation-error body into an ApiFailure, not a TypeError', async () => {
  // FastAPI's own 422 shape is {"detail": [...]}, not our envelope.
  respondWith(JSON.stringify({ detail: [{ msg: 'field required' }] }), 422)
  const failure = await api.createProject('x').catch((e) => e)
  expect(failure).toBeInstanceOf(ApiFailure)
  expect(failure.code).toBe(TRANSPORT_ERROR)
})

it('turns a non-JSON error page into an ApiFailure, not a SyntaxError', async () => {
  respondWith('<html>502 Bad Gateway</html>', 502, 'text/html')
  const failure = await api.createProject('x').catch((e) => e)
  expect(failure).toBeInstanceOf(ApiFailure)
  expect(failure.code).toBe(TRANSPORT_ERROR)
})

it('turns a network failure into an ApiFailure, not a raw TypeError', async () => {
  // fetch() rejecting outright — the backend is down. This is the case the UI
  // hits during the reconnect exit test, so it must not surface as a TypeError.
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => {
      throw new TypeError('Failed to fetch')
    }),
  )
  const failure = await api.listProjects().catch((e) => e)
  expect(failure).toBeInstanceOf(ApiFailure)
  expect(failure.code).toBe(TRANSPORT_ERROR)
})
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `cd frontend && npm test`
Expected: all PASS

- [ ] **Step 8: Checkpoint**

Run: `cd frontend && npm test` and `npx tsc -b --noEmit`
Expected: tests green, no type errors.

---
## Task 12: WebSocket client, app shell, project picker

Delivers TASK-009 and TASK-010's exit tests: two projects coexist and switch
cleanly, and killing the backend mid-session then restarting it leaves the canvas
correct with no manual refresh.

**Files:**
- Create: `frontend/src/api/ws.ts`, `frontend/src/projects/ProjectPicker.tsx`,
  `frontend/src/App.tsx`, `frontend/src/app.css`
- Modify: `frontend/src/main.tsx`
- Test: `frontend/src/api/ws.test.ts`

**Interfaces:**
- Consumes: `useCanvasStore`, `api`
- Produces: `connectCanvasSocket(projectId: string, onOpen: () => void) => () => void`
  — returns a disposer; calls `onOpen` on **every** successful connect, first
  one included, so a reconnect always triggers a full resync.

- [ ] **Step 1: Write the failing test**

`frontend/src/api/ws.test.ts`:

```ts
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { connectCanvasSocket } from './ws'
import { useCanvasStore } from '../store/canvasStore'

class FakeSocket {
  static instances: FakeSocket[] = []
  onopen: (() => void) | null = null
  onmessage: ((event: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  close = vi.fn(() => this.onclose?.())
  readonly url: string

  // Longhand, not a parameter property: the scaffold's `erasableSyntaxOnly`
  // default forbids syntax that emits runtime code. Same reason as ApiFailure.
  constructor(url: string) {
    this.url = url
    FakeSocket.instances.push(this)
  }
}

beforeEach(() => {
  FakeSocket.instances = []
  vi.stubGlobal('WebSocket', FakeSocket as unknown as typeof WebSocket)
  vi.useFakeTimers()
  useCanvasStore.getState().reset()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('resyncs on the first connect', () => {
  const onOpen = vi.fn()
  connectCanvasSocket('demo', onOpen)
  FakeSocket.instances[0].onopen?.()
  expect(onOpen).toHaveBeenCalledTimes(1)
  expect(useCanvasStore.getState().connection).toBe('open')
})

it('reconnects after a drop and resyncs again', () => {
  const onOpen = vi.fn()
  connectCanvasSocket('demo', onOpen)
  FakeSocket.instances[0].onopen?.()
  FakeSocket.instances[0].onclose?.()
  expect(useCanvasStore.getState().connection).toBe('closed')
  vi.advanceTimersByTime(1000)
  expect(FakeSocket.instances).toHaveLength(2)
  FakeSocket.instances[1].onopen?.()
  expect(onOpen).toHaveBeenCalledTimes(2)
})

it('stops reconnecting once disposed', () => {
  const dispose = connectCanvasSocket('demo', vi.fn())
  FakeSocket.instances[0].onopen?.()
  dispose()
  vi.advanceTimersByTime(30000)
  expect(FakeSocket.instances).toHaveLength(1)
})

it('feeds incoming frames to the store', () => {
  connectCanvasSocket('demo', vi.fn())
  FakeSocket.instances[0].onopen?.()
  FakeSocket.instances[0].onmessage?.({
    data: JSON.stringify({
      type: 'canvas.changed',
      seq: 1,
      payload: { id: 'demo', canvas: { nodes: [], edges: [] }, unplaced: ['files/x.txt'] },
      author: { kind: 'user', id: 'local' },
    }),
  })
  expect(useCanvasStore.getState().unplaced).toEqual(['files/x.txt'])
})
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npm test`
Expected: FAIL — cannot resolve `./ws`

- [ ] **Step 3: Write the WebSocket client**

`frontend/src/api/ws.ts`:

```ts
import { useCanvasStore } from '../store/canvasStore'
import type { WsEvent } from './types'

const MAX_BACKOFF_MS = 10_000

/**
 * Subscribe to one project's live events.
 *
 * `onOpen` fires on every successful connect, the first included — the caller
 * uses it to re-GET the project. SPEC §12: a dropped socket resyncs from the
 * server, it never replays or merges buffered state.
 */
export function connectCanvasSocket(projectId: string, onOpen: () => void): () => void {
  const store = useCanvasStore
  let socket: WebSocket | null = null
  let attempt = 0
  let disposed = false

  const open = () => {
    if (disposed) return
    store.getState().setConnection('connecting')
    const base = window.location.origin.replace(/^http/, 'ws')
    socket = new WebSocket(`${base}/ws?project=${encodeURIComponent(projectId)}`)

    socket.onopen = () => {
      attempt = 0
      store.getState().setConnection('open')
      onOpen()
    }
    socket.onmessage = (event) => {
      store.getState().applyEvent(JSON.parse(event.data) as WsEvent)
    }
    socket.onclose = () => {
      store.getState().setConnection('closed')
      if (disposed) return
      attempt += 1
      setTimeout(open, Math.min(1000 * 2 ** (attempt - 1), MAX_BACKOFF_MS))
    }
  }

  open()
  return () => {
    disposed = true
    socket?.close()
  }
}
```

- [ ] **Step 4: Write the project picker and app shell**

The shell below imports `Canvas`, `Palette` and `Inspector`, which Tasks 13 and
14 build. To keep this task independently runnable, create all three now as
one-line stubs and let the later tasks replace their bodies:

```tsx
// frontend/src/canvas/Canvas.tsx    (replaced in Task 13)
export function Canvas({ projectId }: { projectId: string }) {
  return <main className="canvas-stub">canvas for {projectId}</main>
}

// frontend/src/canvas/Palette.tsx   (replaced in Task 13)
export function Palette() {
  return <aside className="palette-stub" />
}

// frontend/src/inspector/Inspector.tsx  (replaced in Task 14)
export function Inspector({ projectId }: { projectId: string }) {
  return <aside className="inspector-stub" data-project={projectId} />
}
```

`frontend/src/projects/ProjectPicker.tsx` renders `api.listProjects()`, a
create form, and per-row rename and delete buttons. Delete asks for
confirmation naming the project and stating that its folder will be removed.
Selecting a row calls `onOpen(projectId)`.

```tsx
import { useEffect, useState } from 'react'

import { api } from '../api/client'

export function ProjectPicker({ onOpen }: { onOpen: (id: string) => void }) {
  const [projects, setProjects] = useState<{ id: string }[]>([])
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)

  const refresh = () => api.listProjects().then((r) => setProjects(r.projects))
  useEffect(() => { void refresh() }, [])

  const create = async () => {
    try {
      const { id } = await api.createProject(name)
      setName('')
      await refresh()
      onOpen(id)
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  const remove = async (id: string) => {
    if (!confirm(`Delete project "${id}" and its entire folder? This cannot be undone.`)) return
    try {
      await api.deleteProject(id)
      await refresh()
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  const rename = async (id: string) => {
    const next = prompt(`Rename "${id}" to:`, id)
    if (!next || next === id) return
    try {
      await api.renameProject(id, next)
      await refresh()
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  return (
    <div className="picker">
      <h1>Wocai</h1>
      {error && <p className="error">{error}</p>}
      <div className="picker-new">
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="New project name" />
        <button onClick={create} disabled={!name.trim()}>Create</button>
      </div>
      <ul>
        {projects.map((project) => (
          <li key={project.id}>
            <button className="link" onClick={() => onOpen(project.id)}>{project.id}</button>
            <button onClick={() => rename(project.id)}>Rename</button>
            <button onClick={() => remove(project.id)}>Delete</button>
          </li>
        ))}
      </ul>
    </div>
  )
}
```

`frontend/src/App.tsx` holds the open project id, mounts the socket, and resyncs
on every connect:

```tsx
import { useCallback, useEffect, useState } from 'react'

import { api } from './api/client'
import { connectCanvasSocket } from './api/ws'
import { Canvas } from './canvas/Canvas'
import { Inspector } from './inspector/Inspector'
import { Palette } from './canvas/Palette'
import { ProjectPicker } from './projects/ProjectPicker'
import { useCanvasStore } from './store/canvasStore'

export function App() {
  const [projectId, setProjectId] = useState<string | null>(null)
  const connection = useCanvasStore((s) => s.connection)
  const reset = useCanvasStore((s) => s.reset)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)

  const resync = useCallback(async () => {
    if (!projectId) return
    replaceFromServer(await api.getProject(projectId))
  }, [projectId, replaceFromServer])

  useEffect(() => {
    if (!projectId) return
    reset()
    const dispose = connectCanvasSocket(projectId, () => { void resync() })
    return dispose
  }, [projectId, reset, resync])

  if (!projectId) return <ProjectPicker onOpen={setProjectId} />

  return (
    <div className="app">
      <header>
        <button onClick={() => setProjectId(null)}>← Projects</button>
        <span>{projectId}</span>
        <span className={`conn conn-${connection}`}>{connection}</span>
      </header>
      <Palette />
      <Canvas projectId={projectId} />
      <Inspector projectId={projectId} />
    </div>
  )
}
```

Note `resync` runs on every socket open, so the reconnect path and the
first-load path are the same code. There is no separate merge path to get wrong.

Update `frontend/src/main.tsx` to render `<App />` and import `app.css` plus
`reactflow/dist/style.css`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd frontend && npm test`
Expected: all PASS

- [ ] **Step 6: Verify TASK-010's exit test by hand**

Run: `docker compose -f docker-compose.dev.yml up -d` and `cd frontend && npm run dev`
1. Open http://localhost:5173, create two projects, switch between them.
2. Run `docker compose -f docker-compose.dev.yml stop backend` — the header shows `closed`.
3. Run `docker compose -f docker-compose.dev.yml start backend` — within ~10s the
   header shows `open` and the canvas is correct **without a page refresh**.

- [ ] **Step 7: Checkpoint**

Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: green.

---

## Task 13: The canvas — palette, nodes, typed wiring, stage sub-lists

**Files:**
- Modify: `frontend/src/canvas/Canvas.tsx`, `frontend/src/canvas/Palette.tsx` (replacing the Task 12 stubs)
- Create: `frontend/src/canvas/stages.ts`,
  `frontend/src/canvas/nodes/ObjectNode.tsx`,
  `frontend/src/canvas/nodes/WorkflowNode.tsx`,
  `frontend/src/canvas/edgeRules.ts`
- Test: `frontend/src/canvas/edgeRules.test.ts`

**Interfaces:**
- Consumes: `useCanvasStore`, `api`
- Produces: `LEGAL_EDGES`, `edgeTypeFor(sourceType, targetType) => EdgeType | null`,
  `stagesOf(nodes, workflowId) => NodeView[]`, `<Canvas projectId>`, `<Palette />`

- [ ] **Step 1: Write the failing edge-rule test**

`frontend/src/canvas/edgeRules.test.ts`:

```ts
import { expect, it } from 'vitest'

import { edgeTypeFor } from './edgeRules'

it('maps each legal pairing to its edge type', () => {
  expect(edgeTypeFor('input', 'agent')).toBe('data_in')
  expect(edgeTypeFor('agent', 'output')).toBe('data_out')
  expect(edgeTypeFor('output', 'agent')).toBe('chain')
  expect(edgeTypeFor('script', 'stage')).toBe('attach')
})

it('refuses pairings the server would reject', () => {
  expect(edgeTypeFor('agent', 'agent')).toBeNull()
  expect(edgeTypeFor('input', 'output')).toBeNull()
  expect(edgeTypeFor('stage', 'script')).toBeNull()
  expect(edgeTypeFor('workflow', 'agent')).toBeNull()
})
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd frontend && npm test`
Expected: FAIL — cannot resolve `./edgeRules`

- [ ] **Step 3: Write `edgeRules.ts`**

```ts
import type { EdgeType, NodeType } from '../api/types'

/** Mirrors the server's LEGAL_EDGES. The server still validates — this is a hint. */
export const LEGAL_EDGES: Record<EdgeType, [NodeType, NodeType]> = {
  data_in: ['input', 'agent'],
  data_out: ['agent', 'output'],
  chain: ['output', 'agent'],
  attach: ['script', 'stage'],
}

export function edgeTypeFor(source: NodeType, target: NodeType): EdgeType | null {
  const found = Object.entries(LEGAL_EDGES).find(
    ([, [from, to]]) => from === source && to === target,
  )
  return found ? (found[0] as EdgeType) : null
}
```

- [ ] **Step 4: Write the palette**

`Palette.tsx` lists the six object types. Each item sets
`event.dataTransfer.setData('application/wocai-object', type)` on drag start,
**plus a kind-specific marker type** (e.g. `application/wocai-object-script`).
The second one is not redundant: during `dragover` the HTML5 API exposes only
`dataTransfer.types`, never `getData`, so a drop target cannot otherwise tell
what is being dragged until it is too late to offer an affordance.
Stage is draggable only onto a workflow node; the palette marks it as such.

**Two of the six are deliberately not draggable, and must say why rather than
sitting there dead.** Input needs a real file, so its palette entry reads as a
hint — "drop files onto the canvas" — pointing at the drag-and-drop import
Task 15 adds. Workflow is never created alone: it is scaffolded with its agent
(SPEC §2: a workflow belongs to exactly one agent), so its entry says so. Render
both dimmed with that explanation as their label or `title`; a control that
silently does nothing when dragged is worse than one that explains itself.

- [ ] **Step 5: Write the canvas**

`Canvas.tsx` derives React Flow's arrays from the store — it never holds its own
copy. It needs one helper, which collects a workflow node's stages in folder-number
order (the order lives in the folder name, never in `canvas.json`):

```ts
import type { NodeView } from '../api/types'

export function stagesOf(nodes: NodeView[], workflowId: string): NodeView[] {
  return nodes
    .filter((node) => node.type === 'stage' && node.parent === workflowId)
    .sort((a, b) => stageNumber(a) - stageNumber(b))
}

function stageNumber(node: NodeView): number {
  const folder = node.path.split('/').pop() ?? ''
  return Number.parseInt(folder.split('-')[0], 10)
}
```

Then:

```tsx
const nodes = useCanvasStore((s) => s.nodes)
const dragPositions = useCanvasStore((s) => s.dragPositions)

const flowNodes = useMemo(
  () =>
    nodes
      // Stage nodes render inside their workflow node, not as separate nodes.
      .filter((node) => node.type !== 'stage')
      .map((node) => ({
        id: node.id,
        type: node.type === 'workflow' ? 'workflow' : 'object',
        position: dragPositions[node.id] ?? node.position ?? { x: 0, y: 0 },
        data: { node, stages: stagesOf(nodes, node.id) },
      })),
  [nodes, dragPositions],
)
```

Handlers:
- `onNodeDrag` → `setDragPosition(id, position)` (local only)
- `onNodeDragStop` → `api.patchNode(projectId, id, { position })`, **but only if
  the position actually changed.** React Flow fires this on a plain click too (a
  click is a zero-distance drag), so an unguarded call writes `canvas.json`,
  broadcasts a WebSocket event, and — once Phase 4 lands — appends an undo entry
  every time the user merely *selects* a node. Compare against the node's current
  position in the store and skip the call when they match.
- `onConnect` → look up both node types, call `edgeTypeFor`; if null, ignore;
  otherwise `api.connect(...)`
- `isValidConnection` → same check, so illegal wires cannot even be drawn
- `onDrop` → read `application/wocai-object`, prompt for a name, call the
  matching `api.create*` at the projected drop position. **Stage rows in
  `WorkflowNode` handle their own Script drops** (their own `onDragOver` /
  `onDrop`, the latter calling `stopPropagation`), creating the script inside
  that stage's `scripts/` folder rather than under the agent — fixed
  post-exit-test as BUG-003. Offset a node created
  against an owner (a script or output belonging to an agent) from that owner's
  position rather than placing it exactly on top — a node dropped precisely onto
  another cannot be wired without first dragging it clear.
- `onEdgesDelete` → confirm, then `api.disconnect`
- `onNodesDelete` → **refuse Workflow nodes outright**, then confirm naming the
  object, then `api.removeNode` with **`deleteBacking: false`**.

  A workflow belongs to exactly one agent (SPEC §2) and is never created alone,
  so deleting one strands its agent with no workflow and no way back short of
  deleting and recreating the agent. Filter `type === 'workflow'` out and give
  the same kind of explanation the palette gives for its non-draggable entries.

  Removing any other node takes it off the canvas and leaves its file alone; the
  file then surfaces in the unplaced tray, which is the honest outcome. The store
  pins that default deliberately (`test_removing_a_node_leaves_the_file_on_disk_by_default`),
  and a UI deleting files by default would contradict its own backend. Deleting
  the file is a separate, explicit second confirmation. A confirmation for a node
  that owns children must say what goes with it — deleting an Agent takes its
  workflow and every stage.

Every handler's response carries the fresh project view; feed it straight to
`replaceFromServer` so the initiating client updates without waiting for its own
WebSocket echo.

- [ ] **Step 6: Write the node components**

`ObjectNode.tsx` renders label, type badge, and typed handles (source handle only
where that type can originate an edge). `WorkflowNode.tsx` renders its stages as
an ordered list from `data.stages`, each row showing `10-extract` with:
- ▲ / ▼ buttons calling `api.reorderStages` with the swapped order
- a "+" between rows calling `api.createStage(..., after)`
- a "×" calling `api.deleteStage` after confirmation

- [ ] **Step 7: Run the tests to verify they pass**

Run: `cd frontend && npm test`
Expected: all PASS

- [ ] **Step 8: Verify by hand**

Drag an Agent from the palette; confirm the agent and workflow nodes appear and
the folder exists under `projects/<p>/agents/`. Add three stages, reorder them,
and confirm the folders renumber on disk.

- [ ] **Step 9: Checkpoint**

Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: green.

---

## Task 14: The inspector and the embedded editor

**Files:**
- Modify: `frontend/src/inspector/Inspector.tsx` (replacing the Task 12 stub)
- Create: `frontend/src/inspector/FileEditor.tsx`
- Modify: `frontend/src/store/canvasStore.ts` — add `selectedNodeId` +
  `select(id)`
- Modify: `frontend/src/canvas/Canvas.tsx` — `onNodeClick` / `onPaneClick` to
  set and clear the selection. Without these the inspector has no way to be
  reached; selection state with nothing to set it is inert.
- Test: extend `frontend/src/store/canvasStore.test.ts`

**Interfaces:**
- Consumes: `api.readFile`, `api.writeFile`, `useCanvasStore`
- Produces: `<Inspector projectId>`, `<FileEditor path text onSave>`,
  `useCanvasStore.selectedNodeId`, `useCanvasStore.select(id | null)`

- [ ] **Step 1: Add the failing selection tests**

Append to `frontend/src/store/canvasStore.test.ts`:

```ts
it('clears the selection when the selected node disappears', () => {
  useCanvasStore.getState().replaceFromServer(view([node('a')]), 1)
  useCanvasStore.getState().select('a')
  expect(useCanvasStore.getState().selectedNodeId).toBe('a')
  useCanvasStore.getState().replaceFromServer(view([]), 2)
  expect(useCanvasStore.getState().selectedNodeId).toBeNull()
})

it('keeps the selection when the node is still present', () => {
  useCanvasStore.getState().replaceFromServer(view([node('a')]), 1)
  useCanvasStore.getState().select('a')
  useCanvasStore.getState().replaceFromServer(view([node('a', 9, 9)]), 2)
  expect(useCanvasStore.getState().selectedNodeId).toBe('a')
})
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd frontend && npm test`
Expected: FAIL — `selectedNodeId` is undefined

- [ ] **Step 3: Add selection to the store**

Add `selectedNodeId: string | null` (default `null`) to `EMPTY` and the
interface, add `select: (id: string | null) => void` implemented as
`set({ selectedNodeId: id })`, and inside `replaceFromServer` add to the returned
object:

```ts
selectedNodeId: view.canvas.nodes.some((n) => n.id === state.selectedNodeId)
  ? state.selectedNodeId
  : null,
```

- [ ] **Step 4: Write the editor**

`FileEditor.tsx` wraps `@uiw/react-codemirror`, choosing the language extension
from the file suffix (`.md` → markdown, `.py` → python, otherwise none). It keeps
a local draft, shows a dirty dot, and saves with a button and with Ctrl/Cmd-S:

```tsx
export function FileEditor({ path, initial, onSave }: {
  path: string
  initial: string
  onSave: (text: string) => Promise<void>
}) {
  const [draft, setDraft] = useState(initial)
  const [saving, setSaving] = useState(false)
  // Reset on the FILE changing, not on `initial` changing: a canvas.changed
  // event re-renders this panel, and keying the reset on content would throw
  // away whatever the user had unsaved at that moment.
  useEffect(() => setDraft(initial), [path])

  const extensions = path.endsWith('.py') ? [python()] : path.endsWith('.md') ? [markdown()] : []
  const dirty = draft !== initial

  const save = async () => {
    setSaving(true)
    try { await onSave(draft) } finally { setSaving(false) }
  }

  return (
    <div className="editor" onKeyDown={(e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 's') { e.preventDefault(); void save() }
    }}>
      <div className="editor-bar">
        <code>{path}</code>
        {dirty && <span className="dirty" title="Unsaved changes">●</span>}
        <button onClick={save} disabled={!dirty || saving}>Save</button>
      </div>
      <CodeMirror value={draft} extensions={extensions} onChange={setDraft} height="100%" />
    </div>
  )
}
```

- [ ] **Step 5: Write the inspector**

`Inspector.tsx` reads `selectedNodeId`, finds the node, and renders:
- the node's path and derived label
- for a `status === 'missing'` node, the seam where Task 15's reconcile controls
  land, instead of an editor — and **do not fetch its file**: a missing backing
  file means `readFile` 404s, so attempting it produces a pointless error loop.
  A `placeholder` Output is **not** this case: SPEC §2 says it renders as a
  placeholder until a run materializes it, so it gets no error treatment at all
- for a text-backed node (`.md`, `.py`, `.json`, `.txt`), a `FileEditor` loaded
  via `api.readFile`, saving via `api.writeFile` — the same route every other
  mutation uses
- for a binary file, its path and a plain statement that it is binary and not
  editable here. **Not its size** — `FileContent` carries no size field, and
  inventing one would mean either adding a field to a reviewed API for a
  cosmetic gain or fabricating a number. A panel that only echoes the node's
  own label is useless, so say the useful thing instead: what the file is and
  why there is no editor. Phase 5's "Open in VS Code" link (TASK-043) is where
  this panel becomes genuinely actionable.
- for an agent node, the `soul.md` editor
- for a workflow node, its stage list with a shortcut into each `rules.md`

Saving feeds the returned project view to `replaceFromServer`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `cd frontend && npm test`
Expected: all PASS

- [ ] **Step 7: Verify by hand**

Select an agent, edit `soul.md`, save, and confirm the file on the host changed.
Open the same file in VS Code and confirm the content matches.

- [ ] **Step 8: Checkpoint**

Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: green.

---

## Task 15: File import by drag-and-drop, and missing-file reconcile

Delivers TASK-012 and TASK-011.

**Files:**
- Modify: `frontend/src/canvas/Canvas.tsx` — OS-file drop handling
- Create: `frontend/src/canvas/nodes/MissingBadge.tsx`,
  `frontend/src/canvas/UnplacedTray.tsx`
- Modify: `frontend/src/inspector/Inspector.tsx` — reconcile controls
- Test: `backend/tests/test_reconcile.py`

**Interfaces:**
- Consumes: `api.importFiles`, `api.patchNode`, `api.removeNode`
- Produces: `<UnplacedTray />` (read-only list in Phase 1; dragging items onto
  the canvas arrives with the watcher in Phase 4)

- [ ] **Step 1: Write the failing backend test**

`backend/tests/test_reconcile.py`:

```python
import shutil
from pathlib import Path

import pytest

from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    RemoveNode,
    RepointNode,
)
from wocai.store.store import ProjectStore

USER = Author()
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    return store


async def test_a_stage_folder_removed_on_disk_flags_the_node_not_the_app(store):
    """SPEC §12: the canvas never lies, never self-repairs, never crashes."""
    stage_dir = store.project_root("demo") / "agents/extractor/workflow/10-extract"
    # rmtree, not rmdir: the scaffold gave the stage a scripts/ subfolder.
    shutil.rmtree(stage_dir)
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    assert stage.status == "missing"


async def test_the_project_still_loads_with_a_missing_node(store):
    shutil.rmtree(store.project_root("demo") / "agents/extractor/workflow/10-extract")
    view = store.get_project("demo")
    assert [n.status for n in view.canvas.nodes if n.type == "stage"] == ["missing"]
    assert [n.status for n in view.canvas.nodes if n.type == "agent"] == ["ok"]


async def test_reconciling_by_dropping_the_node_leaves_the_rest_intact(store):
    shutil.rmtree(store.project_root("demo") / "agents/extractor/workflow/10-extract")
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    await store.apply(RemoveNode(project="demo", node=stage.id), USER)
    view = store.get_project("demo")
    assert [n.type for n in view.canvas.nodes] == ["agent", "workflow"]
    assert all(n.status == "ok" for n in view.canvas.nodes)


async def test_reconciling_by_repointing_restores_an_ok_status(store):
    root = store.project_root("demo")
    shutil.rmtree(root / "agents/extractor/workflow/10-extract")
    (root / "agents/extractor/workflow/10-renamed").mkdir()
    (root / "agents/extractor/workflow/10-renamed/rules.md").write_text("x", encoding="utf-8")
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    await store.apply(
        RepointNode(
            project="demo", node=stage.id, path="agents/extractor/workflow/10-renamed"
        ),
        USER,
    )
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    assert stage.status == "ok"
```

- [ ] **Step 2: Run to verify they pass or fail honestly**

Run: `cd backend && pytest tests/test_reconcile.py -v`
Expected: PASS — the read model from Task 7 and the commands from Task 9 already
implement this. These tests exist to pin the behaviour SPEC §12 requires. If any
fails, fix the store, not the test.

- [ ] **Step 3: Add OS-file drop to the canvas**

In `Canvas.tsx`, extend `onDrop`: when `event.dataTransfer.files.length > 0`,
call `api.importFiles(projectId, Array.from(files), projectedPosition)` and feed
the response to `replaceFromServer`. Otherwise fall through to the palette-object
branch from Task 13. Add `onDragOver` with `event.preventDefault()` so the pane
accepts drops.

- [ ] **Step 4: Render the missing state and reconcile controls**

`MissingBadge.tsx` renders a warning treatment used by `ObjectNode` when
`node.status === 'missing'`: a dashed border, a muted label, and a "file missing"
badge. The node stays on the canvas — the app never removes it on its own.

In `Inspector.tsx`, a missing node shows the path that vanished and two buttons:
- **Remove node** → `api.removeNode(projectId, node.id)` (leaves disk untouched)
- **Re-point…** → a text input defaulting to the old path, → `api.patchNode(projectId, node.id, { path })`

`UnplacedTray.tsx` lists `useCanvasStore(s => s.unplaced)` in a collapsible strip
with the note that dragging them onto the canvas arrives in Phase 4.

- [ ] **Step 5: Verify by hand**

1. Drag two files from Explorer onto the canvas — Input nodes appear and the
   files land in `projects/<p>/files/`.
2. Delete one of those files on the host — reload the page; the node renders
   missing and the app keeps working.
3. Click **Remove node** on the missing node; confirm it leaves the canvas and
   the app stays working.
4. Take a node whose file still exists, remove it, and confirm the file is
   **still on disk** and now appears in the unplaced tray — removal is
   non-destructive by default. Then remove another and accept the second,
   explicit "also delete the file" confirmation, and confirm that one is gone.

- [ ] **Step 6: Checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: green.

---

## Task 16: Phase 1 exit test and documentation housekeeping

Delivers TASK-007 and DOCS-001. (DOCS-003 was completed alongside TASK-001,
when `.docs/plans/` first came into existence.)

**Files:**
- Create: `.docs/plans/phase-1-exit-test.md` (the run record)
- Modify: `.docs/architecture.md`, `.claude/CLAUDE.md`, `.docs/todo.md`,
  `.docs/todo_done.md`

- [ ] **Step 1: Run the exit test and record what actually happened**

Follow this script exactly, writing the real result of each step into
`.docs/plans/phase-1-exit-test.md`. Record what happened, not what was expected
(run-report discipline, `.claude/rules/rules.md`).

1. `docker compose -f docker-compose.dev.yml up -d --build` and `cd frontend && npm run dev`
2. Create project **smoke**.
3. Drag two files from the host onto the canvas → two Input nodes; confirm both
   files exist under `projects/smoke/files/`.
4. Create agent **extractor**; edit its `soul.md` in the inspector and save.
5. Add stages `extract` and `classify`; insert `normalize` after `extract`;
   confirm folders are `10-extract`, `15-normalize`, `20-classify`.
6. Reorder to put `classify` first; confirm folders renumber to `10-classify`,
   `20-extract`, `30-normalize`.
7. Create a script in `10-classify/scripts/` and attach it to that stage.
8. Wire both Inputs → Agent. Create an Output placeholder `report.md` for
   **extractor** and wire Agent → Output.
9. On the host, list `projects/smoke` and confirm the tree matches SPEC §3.
10. `docker compose -f docker-compose.dev.yml down` then `up -d`; reload the
    browser. **The canvas must reconstruct identically** — same nodes, same
    positions, same wiring.
11. Delete the whole `agents/extractor/workflow/10-classify/` folder on the host
    and reload. The stage node must render "missing" and the app must keep
    working. **Delete the folder, not just its `rules.md`** — a stage node's
    backing path is the folder, so removing only the file leaves the folder
    present and the node honestly reads `ok`. (That the inspector then shows a
    raw 404 rather than the reconcile panel is a real gap, tracked as BUG-002;
    it is not what this step is testing.)
12. Reconcile by re-pointing or removing; confirm the canvas returns to all-ok.

- [ ] **Step 2: Fill the `{{TODO}}` markers**

In `.docs/architecture.md` → "Repository (planned)": replace the `{{TODO}}` block
with the real tree from this plan's File Structure section, retitled
"Repository (as of Phase 1)".

In `.claude/CLAUDE.md` → "How to Run": replace the `{{TODO}}` block with the real
commands:

```
Development:
  docker compose -f docker-compose.dev.yml up -d      # backend at 127.0.0.1:8700
  cd frontend && npm run dev                          # UI at http://localhost:5173

Tests:
  docker compose -f docker-compose.dev.yml run --rm backend pytest
  cd frontend && npm test

Production image: not built yet — Phase 5, TASK-041.
```

Say plainly that the production image does not exist yet rather than describing
`docker compose up` as if it did.

- [ ] **Step 3: Move the finished tasks**

Move TASK-001 through TASK-007, TASK-009 through TASK-012 and DOCS-001 from
`.docs/todo.md` to `.docs/todo_done.md`, and update both tally lines. Leave
TASK-008 (fake-LLM harness) open — it is cross-phase and belongs to Phase 2.
DOCS-003 is already done.

- [ ] **Step 4: Final checkpoint**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -v`
Run: `cd frontend && npm test && npx tsc -b --noEmit`
Expected: green. Phase 1 is complete; Phase 2 begins with TASK-013.

---

## Notes for the executor

**What this plan deliberately does not build.** No LLM, no runs, no model
config, no history log, no file watcher, no Playwright, no production image.
`history/` is created empty by the scaffold and written by nobody until Phase 4.
If a task seems to need one of these, it does not — re-read the task.

**Where Phase 4 hooks in.** `ProjectStore.apply` in Task 6 has one marked
insertion point. Because there is exactly one write path, adding history means
editing that one function, not every handler.

**Where Phase 2 hooks in.** Output placeholder nodes created in Task 8 point at
`agents/<agent>/runs/<filename>` and report `status: "placeholder"` — SPEC §2's
"renders as a placeholder until a run materializes the file". Phase 2 repoints
them to `agents/<agent>/runs/<run-id>/<filename>` on completion via the existing
`RepointNode` command, and refines `_status_for` so a file that vanishes from a
completed run reads as genuinely `missing` rather than as a placeholder.

**If the spec turns out to be wrong.** Stop and raise it with the user; log it
under CR-001 in `.docs/todo.md`. Do not quietly implement something else.
