"""The one-line account of a turn (SPEC §6): "added Agent 'extractor' + 3
stages, wired to input.pdf". Pure. Undo of the turn (`undo_turn`) reverts the
same set of entries this summarizes."""

from __future__ import annotations

from collections import Counter

from wocai.store.transcript import Change


def _agent_of(change: Change) -> str | None:
    if change.paths and change.paths[0].startswith("agents/"):
        return change.paths[0].split("/")[1]
    return None


def summarize(changes: list[Change]) -> str:
    if not changes:
        return "no changes"
    parts: list[str] = []
    created_agents: dict[str, int] = {}  # agent → index into parts
    pending_stages: Counter[str] = Counter()
    writes: list[str] = []

    def flush_stages() -> None:
        for agent, count in pending_stages.items():
            if agent in created_agents:
                parts[created_agents[agent]] += f" + {count} stage{'s' if count != 1 else ''}"
            else:
                parts.append(f"added {count} stage{'s' if count != 1 else ''} to '{agent}'")
        pending_stages.clear()

    def flush_writes() -> None:
        if not writes:
            return
        names = Counter(path.rsplit("/", 1)[-1] for path in writes)
        listed = ", ".join(f"{name} ×{n}" if n > 1 else name for name, n in names.items())
        parts.append(f"wrote {listed}")
        writes.clear()

    for change in changes:
        if change.command == "CreateAgent":
            flush_stages()
            flush_writes()
            agent = _agent_of(change)
            parts.append(change.summary)
            if agent is not None:
                created_agents[agent] = len(parts) - 1
        elif change.command == "CreateStage":
            flush_writes()
            agent = _agent_of(change)
            if agent is not None:
                pending_stages[agent] += 1
            else:
                parts.append(change.summary)
        elif change.command == "WriteFile":
            flush_stages()
            writes.extend(change.paths)
        else:
            flush_stages()
            flush_writes()
            parts.append(change.summary)
    flush_stages()
    flush_writes()
    return ", ".join(parts)
