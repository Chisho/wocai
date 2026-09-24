from __future__ import annotations

from pydantic import BaseModel

from wocai.store.paths import PathError
from wocai.store.store import NodeView, ProjectView


class Wiring(BaseModel):
    inputs: tuple[str, ...] = ()
    upstream: tuple[str, ...] = ()


def resolve_wiring(view: ProjectView, agent_path: str) -> Wiring:
    """Turn edges into the files a run will actually receive (SPEC §5.1).

    A pure function over the project view — it needs no disk of its own,
    because the view already carries each node's `status` computed fresh from
    disk, and each Output's `resolved_path` through its pin (SPEC §5.1). That
    is what keeps the runtime from learning the folder layout.

    Refuses rather than proceeding when something wired in is not there.
    Req_Extractor's rule, generalized: stop and NAME what must run first. An
    agent handed a fabricated or silently-skipped input produces confident
    nonsense, which is worse than a run that will not start.
    """
    nodes = {node.id: node for node in view.canvas.nodes}
    agent = next(
        (n for n in view.canvas.nodes if n.type == "agent" and n.path == agent_path), None
    )
    if agent is None:
        raise PathError("not_found", f"No agent node at {agent_path!r}")

    inputs: list[str] = []
    upstream: list[str] = []

    for edge in view.canvas.edges:
        if edge.target != agent.id:
            continue
        if edge.status == "missing":
            # canvas.json and the output template are files a human is invited
            # to edit (SPEC §3), so a broken edge is an ordinary user state,
            # not a coding bug. Named rather than skipped: silently ignoring
            # it would let a run start without an input the graph appears to
            # promise.
            raise PathError(
                "not_found",
                f"Connection {edge.id!r} comes from {edge.source!r}, which no longer "
                "exists — an Output removed from its agent's output template, or a "
                "node removed from canvas.json. Delete the connection before running.",
            )
        if edge.type == "data_in":
            inputs.append(_require_present(nodes[edge.source]))
        elif edge.type == "chain":
            upstream.append(_require_produced(nodes[edge.source]))

    # Sorted so two runs of the same unchanged graph record the same wiring;
    # canvas.json's node order is an artifact of how it was built.
    return Wiring(inputs=tuple(sorted(inputs)), upstream=tuple(sorted(upstream)))


def _require_present(node: NodeView) -> str:
    if node.status != "ok":
        raise PathError(
            "upstream_not_produced",
            f"{node.path} is wired into this run but is not on disk. "
            "Restore the file or remove the connection.",
        )
    return node.path


def _require_produced(node: NodeView) -> str:
    """An Output's file, through its pin — or the refusal that names the
    agent that must run first (SPEC §5.1)."""
    if node.status == "ok" and node.resolved_path is not None:
        return node.resolved_path
    producer = node.path.split("/")[1] if node.path.startswith("agents/") else "the upstream agent"
    if node.pin is not None:
        raise PathError(
            "upstream_not_produced",
            f"{node.label} of {producer!r} is pinned to run {node.pin}, which no longer "
            f"holds it — unpin it or run {producer!r} again.",
        )
    raise PathError(
        "upstream_not_produced",
        f"{node.label} has not been produced yet — run {producer!r} first.",
    )
