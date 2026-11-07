from wocai.assistant.placement import AGENT_GAP, INPUT_GAP, INPUT_STEP, next_position
from wocai.store.canvas import Position
from wocai.store.layout import CHILD_STACK, CHILD_X, CHILD_Y
from wocai.store.store import CanvasView, NodeView, ProjectView


def node(id: str, type: str, path: str, x: float | None, y: float | None, parent=None) -> NodeView:
    return NodeView(
        id=id,
        type=type,
        path=path,
        position=None if x is None else Position(x=x, y=y),
        parent=parent,
        label=path.rsplit("/", 1)[-1],
        status="ok",
    )


def view(*nodes: NodeView) -> ProjectView:
    return ProjectView(id="demo", canvas=CanvasView(nodes=list(nodes), edges=[]), not_on_canvas=[], not_on_canvas_hidden=0, agents_not_on_canvas=[], agents_not_on_canvas_hidden=0, not_declared=[], not_declared_hidden=0)


def test_the_first_agent_goes_at_the_origin():
    assert next_position(view(), "agent") == Position(x=0, y=0)


def test_a_new_agent_goes_right_of_the_rightmost_top_level_node():
    v = view(
        node("i", "input", "files/a.pdf", 0, 100),
        node("a", "agent", "agents/one", 300, 0),
        node("s", "stage", "agents/one/workflow/10-x", None, None, parent="a"),
        node("c", "script", "agents/one/workspace/x.py", 560, 0),
    )
    assert next_position(v, "agent") == Position(x=560 + AGENT_GAP, y=0)


def test_a_child_of_an_agent_uses_the_ui_offset_and_stacks_under_earlier_children():
    """A docked Output has no position and takes no slot in the stack."""
    v = view(
        node("a", "agent", "agents/one", 300, 0),
        node("s1", "script", "agents/one/workspace/a.py", 500, 60),
        node("out:a:report.md", "output", "agents/one/agent.json", None, None, parent="a"),
    )
    assert next_position(v, "script", agent="one") == Position(
        x=300 + CHILD_X, y=0 + CHILD_Y + CHILD_STACK
    )


def test_a_child_of_an_unknown_agent_goes_at_the_origin():
    assert next_position(view(), "script", agent="ghost") == Position(x=0, y=0)


def test_the_first_input_of_an_empty_canvas_goes_at_the_origin():
    assert next_position(view(), "input") == Position(x=0, y=0)


def test_the_first_input_goes_left_of_the_other_nodes():
    v = view(node("a", "agent", "agents/one", 300, 40), node("c", "script", "agents/one/workspace/x.py", 820, 0))
    assert next_position(v, "input") == Position(x=300 - INPUT_GAP, y=40)


def test_the_next_input_goes_under_the_lowest_input():
    v = view(
        node("a", "agent", "agents/one", 300, 0),
        node("i1", "input", "files/a.csv", -60, 10),
        node("i2", "input", "files/b.csv", -60, 120),
    )
    assert next_position(v, "input") == Position(x=-60, y=120 + INPUT_STEP)
