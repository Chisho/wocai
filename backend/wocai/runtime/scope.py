"""What an agent may reach, and with which verb.

Two gates, in this order, always. `resolve_in_project` first, so `..`, absolute
paths, names illegal on the Windows bind mount and symlinks leaving the project
are refused by the gate Phase 1 already over-tested. Then containment of the
*resolved* path inside the *resolved* allowed roots — the case the first gate
cannot see, because a symlink in the workspace pointing at `files/` never leaves
the project and is still outside this agent's scope. A path is in scope because
of where it ends up, not because of how it was spelled.

Three verbs, deliberately not one. Read is the widest: workspace, run folder,
own workflow, plus the exact files this run was wired and the project's pins
(`environment/requirements.txt`). Write is workspace and run folder. Execute is narrower than read on purpose — a `.py` sitting in
`files/` is the user's file, not this agent's tool, and a stage's `scripts/`
folder is runnable but never writable (SPEC §5: stage-attached scripts "are
design, not scratch"; to change one mid-run the agent copies it into its
workspace).

Refusals name the roots the agent may use instead. That is not politeness. The
message goes back into the loop as a tool result, and SPEC §5's self-recovery
only works if the agent is told enough to correct itself.
"""

from __future__ import annotations

from pathlib import Path

from wocai.store.layout import ENV_TXT
from wocai.store.paths import (
    PathError,
    assert_writable,
    resolve_in_project,
    validate_segment,
)
from wocai.store.runstate import RUNTIME_OWNED

# Folded for the same reason paths.py folds its store-owned names: projects/ is
# a Windows bind mount, where "RUN.LOG" and "run.log" are one file, so a
# case-sensitive check here is a way to overwrite the run's own log.
_RUNTIME_OWNED_FOLDED = frozenset(name.casefold() for name in RUNTIME_OWNED)


def _within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


class AgentScope:
    """The allowed roots of one agent, in one run. Fails closed."""

    def __init__(
        self,
        *,
        project_root: Path,
        agent: str,
        run_id: str,
        inputs: tuple[str, ...] = (),
        upstream: tuple[str, ...] = (),
    ) -> None:
        # The agent name and the run id become path segments. Validating them
        # here means a malformed one cannot start a run at all, instead of
        # surfacing as a refused tool call halfway through a later stage.
        validate_segment(agent)
        validate_segment(run_id)

        self.project_root = project_root.resolve()
        self.agent = agent
        self.run_id = run_id

        # The folder convention is layout.py's; these are its project-relative
        # spelling, which is what the agent sees in guidance and in refusals.
        # test_the_scope_roots_match_the_store_layout pins the two together.
        self._workspace_rel = f"agents/{agent}/workspace"
        self._run_rel = f"agents/{agent}/runs/{run_id}"
        self._workflow_rel = f"agents/{agent}/workflow"

        self._workspace = resolve_in_project(self.project_root, self._workspace_rel)
        self._run = resolve_in_project(self.project_root, self._run_rel)
        self._workflow = resolve_in_project(self.project_root, self._workflow_rel)

        # Wired inputs and upstream outputs are granted as exact files, never as
        # folders. An upstream output lives in another agent's run folder, which
        # is otherwise closed: granting the folder would hand over that agent's
        # whole debugging trail along with the one file that was wired.
        self._input_rels = tuple(inputs)
        self._upstream_rels = tuple(upstream)
        # The project's pins too (Phase 8C): an agent may see what its
        # scripts can import. Not requirements.in, which is the user's. A
        # plain join, never resolved: `resolve_read` resolves the path it
        # is asked for, so the two are equal only when no link lies on the
        # way — a link at the pins grants nothing, and a link out of the
        # project cannot stop the run here.
        self._granted = frozenset(
            (
                *(resolve_in_project(self.project_root, rel) for rel in (*inputs, *upstream)),
                self.project_root.joinpath(*ENV_TXT.split("/")),
            )
        )

    # -- resolution ---------------------------------------------------

    def resolve_read(self, relpath: str) -> Path:
        resolved = resolve_in_project(self.project_root, relpath)
        if resolved in self._granted:
            return resolved
        if any(
            _within(resolved, root)
            for root in (self._workspace, self._run, self._workflow)
        ):
            return resolved
        raise self._refuse(relpath, "read", self.readable_roots())

    def resolve_write(self, relpath: str) -> Path:
        resolved = resolve_in_project(self.project_root, relpath)
        if not any(_within(resolved, root) for root in (self._workspace, self._run)):
            raise self._refuse(relpath, "write", self._writable_roots())
        if (
            resolved.parent == self._run
            and resolved.name.casefold() in _RUNTIME_OWNED_FOLDED
        ):
            raise PathError(
                "out_of_scope",
                f"{relpath!r} is written by the run itself "
                f"({', '.join(sorted(RUNTIME_OWNED))} are not yours to edit). "
                "Report through finish_stage or fail_stage; anything else you "
                f"want to keep goes in {self._run_rel}/ under a different name.",
            )
        # Second gate, kept deliberately even though the containment check above
        # already refuses canvas.json and history/ today. It is the reason the
        # store-owned invariant does not depend on these roots staying narrow:
        # if a later change ever widens the write scope, this line still refuses
        # the files the project store owns.
        assert_writable(self.project_root, relpath)
        return resolved

    def resolve_script(self, relpath: str) -> Path:
        resolved = resolve_in_project(self.project_root, relpath)
        if any(_within(resolved, root) for root in (self._workspace, self._run)):
            return resolved
        if self._is_stage_script(resolved):
            return resolved
        raise self._refuse(relpath, "run", self._executable_roots())

    # -- roots --------------------------------------------------------

    def readable_roots(self) -> tuple[str, ...]:
        """Folders first (trailing slash), then the exact files this run was
        wired, then the project's installed packages (the pins). Used verbatim in the tool guidance and in every read refusal, so
        the agent is told the same thing in both places.
        """
        return (
            f"{self._workspace_rel}/",
            f"{self._run_rel}/",
            f"{self._workflow_rel}/",
            *self._input_rels,
            *self._upstream_rels,
            ENV_TXT,
        )

    def _writable_roots(self) -> tuple[str, ...]:
        return (f"{self._workspace_rel}/", f"{self._run_rel}/")

    def _executable_roots(self) -> tuple[str, ...]:
        return (
            f"{self._workspace_rel}/",
            f"{self._run_rel}/",
            f"{self._workflow_rel}/<stage>/scripts/",
        )

    # -- helpers ------------------------------------------------------

    def _is_stage_script(self, resolved: Path) -> bool:
        if not _within(resolved, self._workflow):
            return False
        parts = resolved.relative_to(self._workflow).parts
        # workflow/<stage>/scripts/... — the stage folder, then a literal
        # scripts folder. rules.md sits beside it and is readable, not runnable.
        return len(parts) >= 3 and parts[1] == "scripts"

    def _refuse(self, relpath: str, verb: str, roots: tuple[str, ...]) -> PathError:
        return PathError(
            "out_of_scope",
            f"{relpath!r} is outside this agent's {verb} scope. "
            f"You may {verb}: {', '.join(roots)}",
        )
