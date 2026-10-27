from __future__ import annotations

import uuid
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from wocai.store import confined
from wocai.store.paths import CANVAS_FILE, CANVAS_TMP_FILE, PathError, relpath_for_model

NodeType = Literal["input", "agent", "stage", "script"]
"""What canvas.json stores. An Output is not here: it is derived from its
agent's output template when the canvas is read (SPEC §2, §3)."""
EndpointType = Literal["input", "agent", "stage", "script", "output"]
"""What an edge may connect: a stored node, or a derived Output."""
EdgeType = Literal["data_in", "chain", "attach"]

# SPEC §2: the three typed edges, and the only pairings each may connect.
LEGAL_EDGES: dict[EdgeType, tuple[EndpointType, EndpointType]] = {
    "data_in": ("input", "agent"),
    "chain": ("output", "agent"),
    "attach": ("script", "stage"),
}

OUTPUT_ID_PREFIX = "out:"


def output_id(agent_node_id: str, name: str) -> str:
    """The stable id of a derived Output: its agent node and its template
    name. A chain edge stores this as its source."""
    return f"{OUTPUT_ID_PREFIX}{agent_node_id}:{name}"


def parse_output_id(value: str) -> tuple[str, str] | None:
    """(agent node id, template name) for a derived Output id, else None.
    Node ids hold no colon, so the first one after the prefix splits it."""
    if not value.startswith(OUTPUT_ID_PREFIX):
        return None
    agent, sep, name = value[len(OUTPUT_ID_PREFIX) :].partition(":")
    if not sep or not agent or not name:
        return None
    return agent, name


class Position(BaseModel):
    """A finite point: JSON has no NaN or Infinity, so `canvas.json` would
    hold `null` and the whole project would fail to read (security L1)."""

    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)


class Node(BaseModel):
    """A canvas node. Holds only what files cannot: identity, wiring, placement.

    Labels and status are derived from disk at read time and never stored here.
    Stage nodes carry `parent` (their agent node's id) and no `position` —
    they render as rows inside their agent node, and their order lives in the
    folder number prefix.
    """

    id: str
    type: NodeType
    path: str
    position: Position | None = None
    parent: str | None = None

    @field_validator("path")
    @classmethod
    def _inside_the_project(cls, value: str) -> str:
        """canvas.json is a file a human may edit (security M-1): a path
        that leaves the project is malformed canvas data, not a node whose
        status the store goes and checks outside the project."""
        return relpath_for_model(value)


class Edge(BaseModel):
    id: str
    source: str
    target: str
    type: EdgeType


class Canvas(BaseModel):
    version: Literal[2] = 2
    """v2: no workflow and no output nodes. A v1 file is not valid canvas
    data — there is no conversion."""
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)

    def node(self, node_id: str) -> Node | None:
        return next((n for n in self.nodes if n.id == node_id), None)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def read_canvas(project_root: Path) -> Canvas:
    """Read canvas.json, typing a malformed file as a store error.

    This is the one place the app parses untrusted data from disk, so it is
    the one place a pydantic ValidationError means "the user's file is broken"
    rather than "this code is broken". A project folder is a plain folder a
    human is invited to edit (SPEC §3), so a hand-edited or truncated
    canvas.json is an ordinary user action and deserves a named error.

    Translating here rather than app-wide is what keeps the distinction: a
    ValidationError raised anywhere else is a coding bug and must surface as a
    500. An app-wide handler cannot tell the two apart, and reported every bug
    as a 404 blaming the user's file.
    """
    try:
        return Canvas.model_validate_json(confined.read_text(project_root, CANVAS_FILE))
    except FileNotFoundError as exc:
        # A folder that is not a project yet — one being copied in, whose
        # canvas.json has not arrived (BUG-036). The same named error as a
        # broken file, so every caller that handles one handles both.
        raise PathError("not_found", f"{project_root.name}/{CANVAS_FILE} is missing") from exc
    except ValidationError as exc:
        # The first error's location and message name what to fix
        # (`nodes.0.path: Value error, Illegal path segment: '..'`) without
        # echoing the offending value whole (security M-1).
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first["loc"])
        raise PathError(
            "not_found",
            f"{CANVAS_FILE} is not valid canvas data",
            detail=f"{location}: {first['msg']}",
        ) from exc


def canvas_text(canvas: Canvas) -> str:
    """canvas.json as the app writes it. The export writes it the same way
    (Pass 5), so an exported canvas.json holds no field the model does not
    know. model_dump_json writes LF only: a project folder is meant to be
    zipped, copied and git-ed between machines (SPEC §3), so its files must
    not change line endings depending on where they were written."""
    return canvas.model_dump_json(indent=2, exclude_none=True)


def write_canvas(project_root: Path, canvas: Canvas) -> None:
    """Write canvas.json atomically: temp file in the same directory, then replace.

    The temp file must live in the same directory as the target so that
    os.replace is a same-filesystem rename — the only way the replace is
    atomic. A reader (or a dropped-and-reconnected WebSocket resync) never
    observes a partially written canvas.json. `confined` writes both relative
    to the project folder's descriptor, so neither follows a link.
    """
    confined.write_text(project_root, CANVAS_FILE, canvas_text(canvas), tmp_name=CANVAS_TMP_FILE)


def endpoint_exists(canvas: Canvas, endpoint: str) -> bool:
    """A stored node, or a derived Output whose agent node is on the canvas.
    Whether the name is still in the template is the read model's question
    (a broken edge), not this one's."""
    parsed = parse_output_id(endpoint)
    if parsed is None:
        return canvas.node(endpoint) is not None
    agent = canvas.node(parsed[0])
    return agent is not None and agent.type == "agent"


def validate_edge(
    canvas: Canvas,
    source_id: str,
    target_id: str,
    edge_type: EdgeType,
    outputs: frozenset[str] = frozenset(),
) -> None:
    """`outputs` holds the derived Output ids that exist — the caller reads
    them from the output template, which canvas.json does not hold."""

    def type_of(endpoint: str) -> EndpointType | None:
        if endpoint in outputs:
            return "output"
        node = canvas.node(endpoint)
        return node.type if node is not None else None

    source_type, target_type = type_of(source_id), type_of(target_id)
    if source_type is None or target_type is None:
        missing = source_id if source_type is None else target_id
        raise PathError("not_found", f"Edge endpoint {missing!r} does not exist")
    expected = LEGAL_EDGES[edge_type]
    if (source_type, target_type) != expected:
        raise PathError(
            "invalid_edge",
            f"{edge_type} must connect {expected[0]} to {expected[1]}, "
            f"not {source_type} to {target_type}",
        )
    if any(
        e.source == source_id and e.target == target_id and e.type == edge_type
        for e in canvas.edges
    ):
        raise PathError("invalid_edge", "That connection already exists")
