import pytest

from wocai.runtime.wiring import StaleUpstream, resolve_wiring
from wocai.store.outputs import StaleNote
from wocai.store.paths import PathError
from wocai.store.store import CanvasView, EdgeView, NodeView, ProjectView


def node(node_id: str, node_type: str, path: str, status: str = "ok") -> NodeView:
    return NodeView(
        id=node_id,
        type=node_type,
        path=path,
        position=None,
        parent=None,
        label=path.rsplit("/", 1)[-1],
        status=status,
    )


def output(
    name: str, status: str, resolved: str | None, stale: StaleNote | None = None
) -> NodeView:
    """A derived Output of agent `scanner` (node id `a0`), as get_project
    builds it."""
    return NodeView(
        id=f"out:a0:{name}",
        type="output",
        path="agents/scanner/agent.json",
        parent="a0",
        label=name,
        status=status,
        resolved_path=resolved,
        stale=stale,
    )


def edge(edge_id: str, source: str, target: str, edge_type: str, status: str = "ok") -> EdgeView:
    return EdgeView(id=edge_id, source=source, target=target, type=edge_type, status=status)


def view(nodes: list[NodeView], edges: list[EdgeView]) -> ProjectView:
    return ProjectView(id="demo", canvas=CanvasView(nodes=nodes, edges=edges), not_on_canvas=[], not_on_canvas_hidden=0, agents_not_on_canvas=[], agents_not_on_canvas_hidden=0, not_declared=[], not_declared_hidden=0)


AGENT = node("a1", "agent", "agents/extractor")


def test_wired_inputs_are_collected():
    spec = node("i1", "input", "files/spec.pdf")
    resolved = resolve_wiring(
        view([AGENT, spec], [edge("e1", "i1", "a1", "data_in")]),
        "agents/extractor",
    )
    assert resolved.inputs == ("files/spec.pdf",)


def test_an_agent_with_no_wiring_resolves_to_nothing_rather_than_failing():
    """A workflow that only writes — a generator, a scaffolder — is legitimate."""
    resolved = resolve_wiring(view([AGENT], []), "agents/extractor")
    assert resolved.inputs == () and resolved.upstream == ()


def test_a_missing_input_file_refuses_the_run_and_names_the_file():
    spec = node("i1", "input", "files/spec.pdf", status="missing")
    with pytest.raises(PathError) as exc:
        resolve_wiring(
            view([AGENT, spec], [edge("e1", "i1", "a1", "data_in")]),
            "agents/extractor",
        )
    assert exc.value.code == "upstream_not_produced"
    assert "files/spec.pdf" in exc.value.message


def test_an_unproduced_upstream_output_names_the_agent_that_must_run_first():
    """Req_Extractor's rule, generalized (SPEC §5.1): stop and name what must
    run first. Never fabricate the missing artifact."""
    upstream = output("pages.csv", "placeholder", None)
    with pytest.raises(PathError) as exc:
        resolve_wiring(
            view([AGENT, upstream], [edge("e1", upstream.id, "a1", "chain")]),
            "agents/extractor",
        )
    assert exc.value.code == "upstream_not_produced"
    assert "pages.csv" in exc.value.message and "'scanner'" in exc.value.message
    assert "run" in exc.value.message.lower()


def test_a_resolved_upstream_output_hands_over_its_resolved_file():
    upstream = output("pages.csv", "ok", "agents/scanner/runs/20260902-090000/pages.csv")
    resolved = resolve_wiring(
        view([AGENT, upstream], [edge("e1", upstream.id, "a1", "chain")]),
        "agents/extractor",
    )
    assert resolved.upstream == ("agents/scanner/runs/20260902-090000/pages.csv",)


def test_resolve_wiring_returns_the_stale_upstream_with_its_note():
    """C12: a stale upstream does not refuse the run; the wiring names it,
    with its note, so the run can say so in its log and its report."""
    note = StaleNote(
        stage_run="20260903-100000",
        stage="10-scan",
        made_by="20-pages",
        run="20260902-090000",
        since="2026-09-03T10:30:00Z",
        based_on="2026-09-02T09:10:00Z",
    )
    stale = output("pages.csv", "ok", "agents/scanner/runs/20260902-090000/pages.csv", note)
    fresh = output("words.csv", "ok", "agents/scanner/runs/20260902-090000/words.csv")
    resolved = resolve_wiring(
        view(
            [AGENT, stale, fresh],
            [edge("e1", stale.id, "a1", "chain"), edge("e2", fresh.id, "a1", "chain")],
        ),
        "agents/extractor",
    )
    assert resolved.upstream == (
        "agents/scanner/runs/20260902-090000/pages.csv",
        "agents/scanner/runs/20260902-090000/words.csv",
    )
    assert resolved.stale == (
        StaleUpstream(
            name="pages.csv",
            agent="scanner",
            path="agents/scanner/runs/20260902-090000/pages.csv",
            note=note,
        ),
    )


def test_a_broken_chain_edge_into_this_agent_refuses_the_run_and_names_it():
    """An Output removed from its template leaves the edge broken (SPEC §12):
    the run does not start as if the edge were not there."""
    with pytest.raises(PathError) as exc:
        resolve_wiring(
            view([AGENT], [edge("e9", "out:a0:gone.csv", "a1", "chain", status="missing")]),
            "agents/extractor",
        )
    assert exc.value.code == "not_found"
    assert "e9" in exc.value.message and "output template" in exc.value.message


def test_a_broken_edge_into_another_agent_does_not_block_this_one():
    other = node("a2", "agent", "agents/other")
    resolved = resolve_wiring(
        view([AGENT, other], [edge("e9", "out:a0:gone.csv", "a2", "chain", status="missing")]),
        "agents/extractor",
    )
    assert resolved.upstream == ()


def test_an_agent_that_is_not_on_the_canvas_is_not_found():
    with pytest.raises(PathError) as exc:
        resolve_wiring(view([], []), "agents/ghost")
    assert exc.value.code == "not_found"


def test_resolution_is_stable_and_sorted():
    """A run's recorded inputs must not depend on canvas.json's node order, or
    two identical runs produce different records."""
    b = node("i1", "input", "files/b.csv")
    a = node("i2", "input", "files/a.csv")
    resolved = resolve_wiring(
        view(
            [AGENT, b, a],
            [edge("e1", "i1", "a1", "data_in"), edge("e2", "i2", "a1", "data_in")],
        ),
        "agents/extractor",
    )
    assert resolved.inputs == ("files/a.csv", "files/b.csv")
