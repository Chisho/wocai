from pathlib import Path

import pytest

from wocai.store.canvas import (
    Canvas,
    Edge,
    Node,
    Position,
    endpoint_exists,
    new_id,
    output_id,
    parse_output_id,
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
                parent="n_ag",
            )
        ]
    )
    write_canvas(project, canvas)
    raw = (project / "canvas.json").read_text(encoding="utf-8")
    assert "position" not in raw
    assert read_canvas(project).nodes[0].parent == "n_ag"


def test_a_written_canvas_is_version_2(project):
    write_canvas(project, Canvas())
    assert '"version": 2' in (project / "canvas.json").read_text(encoding="utf-8")


def test_a_version_1_canvas_is_not_valid_canvas_data(project):
    """D14: no conversion path. A v1 file is refused and says why."""
    (project / "canvas.json").write_text('{"version": 1, "nodes": [], "edges": []}', encoding="utf-8")
    with pytest.raises(PathError) as exc:
        read_canvas(project)
    assert exc.value.code == "not_found" and "not valid canvas data" in exc.value.message
    assert exc.value.detail is not None and exc.value.detail.startswith("version: ")


@pytest.mark.parametrize("node_type", ["workflow", "output"])
def test_workflow_and_output_nodes_are_not_canvas_data(project, node_type):
    (project / "canvas.json").write_text(
        '{"version": 2, "nodes": [{"id": "n", "type": "%s", "path": "agents/a/workflow"}], "edges": []}'
        % node_type,
        encoding="utf-8",
    )
    with pytest.raises(PathError) as exc:
        read_canvas(project)
    assert exc.value.detail is not None and exc.value.detail.startswith("nodes.0.type: ")


def test_data_out_is_not_an_edge_type(project):
    (project / "canvas.json").write_text(
        '{"version": 2, "nodes": [], "edges": [{"id": "e", "source": "a", "target": "b", "type": "data_out"}]}',
        encoding="utf-8",
    )
    with pytest.raises(PathError) as exc:
        read_canvas(project)
    assert exc.value.detail is not None and exc.value.detail.startswith("edges.0.type: ")


def test_write_leaves_no_temporary_file_behind(project):
    write_canvas(project, Canvas())
    assert [p.name for p in project.iterdir()] == ["canvas.json"]


def test_write_replaces_previous_content_atomically(project):
    write_canvas(project, Canvas(nodes=[Node(id="n_a", type="input", path="files/a.txt")]))
    write_canvas(project, Canvas(nodes=[Node(id="n_b", type="input", path="files/b.txt")]))
    assert [n.id for n in read_canvas(project).nodes] == ["n_b"]


@pytest.mark.parametrize("path", ["/etc/hostname", "../../x", "files/../x", "C:/x"])
def test_a_node_path_outside_the_project_makes_the_file_not_valid_canvas_data(project, path):
    """Security M-1: a hand-edited canvas.json must not turn the store into
    an existence oracle for container paths, nor reach the UI verbatim."""
    (project / "canvas.json").write_text(
        '{"version": 2, "nodes": [{"id": "n", "type": "input", "path": "%s"}], "edges": []}' % path,
        encoding="utf-8",
    )
    with pytest.raises(PathError) as exc:
        read_canvas(project)
    assert exc.value.code == "not_found" and "not valid canvas data" in exc.value.message
    # Final review, Minor 1: the detail names the node and the field, so a
    # hand edit that broke one node is found without opening the file.
    assert exc.value.detail is not None and exc.value.detail.startswith("nodes.0.path: ")
    assert path not in exc.value.detail
    with pytest.raises(ValueError):
        Node(id="n", type="input", path=path)


def test_a_truncated_canvas_file_names_the_field_it_lacks(project):
    (project / "canvas.json").write_text('{"version": 2, "nodes": [{"id": "n"}]}', encoding="utf-8")
    with pytest.raises(PathError) as exc:
        read_canvas(project)
    assert exc.value.detail is not None and exc.value.detail.startswith("nodes.0.type: ")


def test_new_id_is_prefixed_and_unique():
    first, second = new_id("n"), new_id("n")
    assert first.startswith("n_") and second.startswith("n_")
    assert first != second


def test_an_output_id_round_trips_its_agent_node_and_name():
    value = output_id("n_ag", "out/report.md")
    assert value == "out:n_ag:out/report.md"
    assert parse_output_id(value) == ("n_ag", "out/report.md")
    assert parse_output_id("n_ag") is None
    assert parse_output_id("out:n_ag") is None


OUT = output_id("n_ag", "report.md")


@pytest.fixture
def wired() -> Canvas:
    return Canvas(
        nodes=[
            Node(id="n_in", type="input", path="files/spec.pdf"),
            Node(id="n_ag", type="agent", path="agents/extractor"),
            Node(id="n_sc", type="script", path="agents/extractor/workflow/10-x/scripts/s.py"),
            Node(id="n_st", type="stage", path="agents/extractor/workflow/10-x", parent="n_ag"),
        ]
    )


@pytest.mark.parametrize(
    "source,target,edge_type",
    [
        ("n_in", "n_ag", "data_in"),
        (OUT, "n_ag", "chain"),
        ("n_sc", "n_st", "attach"),
    ],
)
def test_accepts_the_three_legal_edge_shapes(wired, source, target, edge_type):
    assert validate_edge(wired, source, target, edge_type, frozenset({OUT})) is None


@pytest.mark.parametrize(
    "source,target,edge_type",
    [
        ("n_ag", "n_ag", "data_in"),
        ("n_in", OUT, "data_in"),
        ("n_in", "n_ag", "chain"),
        ("n_st", "n_sc", "attach"),
    ],
)
def test_rejects_illegal_edge_shapes(wired, source, target, edge_type):
    with pytest.raises(PathError) as exc:
        validate_edge(wired, source, target, edge_type, frozenset({OUT}))
    assert exc.value.code == "invalid_edge"


def test_an_output_the_caller_did_not_vouch_for_does_not_exist(wired):
    """validate_edge knows an Output only through `outputs` — the template."""
    with pytest.raises(PathError) as exc:
        validate_edge(wired, OUT, "n_ag", "chain")
    assert exc.value.code == "not_found"


def test_an_output_endpoint_exists_while_its_agent_node_does(wired):
    assert endpoint_exists(wired, OUT)
    assert not endpoint_exists(wired, output_id("n_ghost", "report.md"))
    assert not endpoint_exists(wired, output_id("n_in", "report.md"))


def test_rejects_a_duplicate_edge(wired):
    wired.edges.append(Edge(id="e_1", source="n_in", target="n_ag", type="data_in"))
    with pytest.raises(PathError) as exc:
        validate_edge(wired, "n_in", "n_ag", "data_in")
    assert exc.value.code == "invalid_edge"


def test_rejects_an_edge_to_a_node_that_does_not_exist(wired):
    with pytest.raises(PathError) as exc:
        validate_edge(wired, "n_in", "n_ghost", "data_in")
    assert exc.value.code == "not_found"


def test_a_missing_canvas_is_a_named_not_found(project):
    """BUG-036: a project folder whose canvas.json is not there (yet) says
    so as a PathError, like a broken one — never a raw FileNotFoundError."""
    with pytest.raises(PathError) as exc:
        read_canvas(project)
    assert exc.value.code == "not_found" and exc.value.message == "demo/canvas.json is missing"
