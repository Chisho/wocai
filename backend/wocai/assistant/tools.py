"""The Assistant's toolset (SPEC §6, copilot-local design §7): the commands
that Copilot runs as `wocai <tool>` during an Assistant turn.

Thirteen tools in two groups — canvas and runs. Copilot reads and writes text
files (soul.md, rules.md, scripts) with its own file tools; the file watcher
records those edits with the turn's author. Every mutation here is a
`ProjectStore.apply(command, author)` with the SAME commands the HTTP routes
apply, so an Assistant edit and a drag on the canvas are the same thing to
the store, to the history log (Phase 4) and to every subscriber. The author
is the turn: `Author(kind="assistant", id=<turn-id>)`, which the grant of the
turn's exchange names (`wocai.copilot.exchange`).

Choices made on purpose:
- no scope object: the Assistant is unscoped inside the project (SPEC §6),
  and project confinement is the store's (`resolve_in_project` fails closed);
- no executor of its own: run_script starts a script run through the run
  manager, so the script runs with the venv's Python, in a run folder of
  its own. That is the same call the Run button makes;
- mutating tools answer with a JSON object, so Copilot — and a scripted
  test — can read ids back from the result;
- every mutating tool appends a `Change`, which becomes the turn's changelog.

Every failure mode is a ToolResult with is_error=True. Nothing here raises
past dispatch except genuine infrastructure failure — the same discipline
that makes an agent's self-recovery possible makes the Assistant's.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import ValidationError

from wocai.assistant.placement import next_position
from wocai.runtime.runs import RunManager
from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import (
    Connect,
    CreateAgent,
    CreateScript,
    CreateStage,
    DeleteStage,
    Disconnect,
    MoveNode,
    OutputEntry,
    PlaceFile,
    RemoveNode,
    RenameAgent,
    RenameStage,
    ReorderStages,
    RepointNode,
    UpdateAgentSettings,
)
from wocai.store.history import HistoryEntry
from wocai.store.layout import workflow_relpath
from wocai.store.paths import PathError, agent_folder, agent_of, normalize_relpath, slugify
from wocai.store.runstate import WORKFLOW_KINDS, RunState
from wocai.store.store import NodeView, ProjectStore
from wocai.store.transcript import Change
from wocai.tooltypes import ToolCall, ToolResult, ToolSpec

EDGE_TYPES: tuple[str, ...] = ("data_in", "chain", "attach")
WAIT_DEFAULT_S = 300
WAIT_CAP_S = 600
TAIL_CHARS = 4000
"""The last characters of stdout and stderr in a tool result; the files
have the rest."""
SCRIPT_WAIT_MARGIN_S = 30
"""run_script waits for the time limit of the script plus this margin."""
STILL_RUNNING_NOTE = "The script is still running. Run wocai get-run-status later."
STAGE_STAYS_CHANGE = "from the canvas only: its folder stays and the stage still runs"
STAGE_STAYS_NOTE = (
    "The node left the canvas, but the folder stays on disk and the stage still runs: a run "
    "executes the stage folders. To remove the stage, call delete_stage with the agent and "
    "the folder."
)

_POSITION = {
    "type": "object",
    "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
    "required": ["x", "y"],
}

ASSISTANT_TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        name="get_canvas",
        description=(
            "The whole project as structured JSON: every node (id, type, path, label, "
            "status), every edge, each agent's model, time limit and latest run, each "
            "agent's 'stages' (every stage folder that a run executes, in order) with "
            "'stages_not_on_canvas' (the ones of them that have no node, compared exactly: "
            "a stage node in another case shows 'missing' and does not count) and "
            "'stages_error' (null, or why no run can start: for example a folder with no "
            "stage number), 'agents_not_on_canvas' (the folders under agents/ that have no "
            "agent node; start_run takes them by name), and the files on disk that no node "
            "points at ('not_on_canvas' lists the files under files/ that you can put on "
            "the canvas with add_node, type 'input'). Paths only, never file content — read "
            "a file with your own file tool."
        ),
        parameters={"type": "object", "properties": {}},
    ),
    ToolSpec(
        name="add_node",
        description=(
            "Add an object to the canvas. type 'agent' needs 'name' (creates the agent "
            "folder, soul.md, an empty workflow and a workspace). type 'stage' needs "
            "'agent' and 'name'; it is numbered after the last stage, or after 'after' "
            "(a stage number) when given — write its rules.md afterwards. type 'script' "
            "needs 'agent' and 'name' and lands in the agent's workspace, or in a "
            "stage's scripts folder when 'stage' (a stage folder like '10-extract') is "
            "given. An agent's Outputs are the entries of its output template — set with "
            "update_node's 'outputs' — not nodes added here. type 'input' needs 'path', "
            "the project-relative path of a file that already exists (a file under "
            "files/, or a .py in an agent's workspace or in a stage's scripts folder). "
            "It puts that file on the canvas, as the user does when they drag it from "
            "the Files panel. It does not make, copy or upload a file: write the file "
            "first, or ask the user to import it. A path that a node already shows is "
            "refused with the id of that node. 'position' is optional; a sensible one "
            "is chosen when absent. Returns the new node's id, type and path."
        ),
        parameters={
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["agent", "stage", "script", "input"]},
                "name": {"type": "string"},
                "path": {"type": "string"},
                "agent": {"type": "string"},
                "stage": {"type": "string"},
                "after": {"type": "integer"},
                "position": _POSITION,
            },
            "required": ["type"],
        },
    ),
    ToolSpec(
        name="update_node",
        description=(
            "Change one thing about a node, per call. 'name' renames an agent or a "
            "stage (the folder moves with it). 'model' (the Copilot model of the agent's "
            "stages, a model name; null: the app default) and/or 'time_limit_minutes' (the "
            "time limit of one stage attempt; null: the app default) set an agent's "
            "settings — this is the only way to set them. 'outputs' replaces the whole "
            "output template — a list of {name, description} entries, in delivery "
            "order — declaring what the agent produces; an Output is never added with "
            "add_node, it docks to the agent node the moment its template entry exists, "
            "as a placeholder until a run produces the file. 'order' (every stage folder "
            "of an agent, in the wanted order) renumbers the agent's stages. 'path' "
            "re-points a node at a different backing file: an agent node only at an agent "
            "folder (agents/<name>), and its stage nodes and the nodes under its old path "
            "go with it; a stage node only at a stage folder of its agent; an input or a "
            "script node only at a file where add_node can put that type. 'name' and 'order' "
            "are refused while the agent has a run in progress. 'path' changes only the "
            "canvas, so a run does not stop it."
        ),
        parameters={
            "type": "object",
            "properties": {
                "node_id": {"type": "string"},
                "name": {"type": "string"},
                "model": {"type": ["string", "null"]},
                "time_limit_minutes": {"type": ["integer", "null"]},
                "outputs": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "description": {"type": "string"},
                        },
                        "required": ["name"],
                    },
                },
                "order": {"type": "array", "items": {"type": "string"}},
                "path": {"type": "string"},
            },
            "required": ["node_id"],
        },
    ),
    ToolSpec(
        name="remove_node",
        description=(
            "Remove a node from the canvas. Its backing file or folder stays on disk "
            "unless 'delete_backing' is true — every change you make in a turn is one "
            "undoable step for the user, still only do that when the user asked for the "
            "files to go. A stage node removed without 'delete_backing' leaves its folder, "
            "and the stage still runs: a run executes the folders, not the canvas. To remove "
            "a stage, use delete_stage. Removing an agent removes its stages from the canvas "
            "with it. "
            "An Output cannot be removed here: it is an entry of the agent's output template."
        ),
        parameters={
            "type": "object",
            "properties": {"node_id": {"type": "string"}, "delete_backing": {"type": "boolean"}},
            "required": ["node_id"],
        },
    ),
    ToolSpec(
        name="delete_stage",
        description=(
            "Delete one stage of an agent: its folder under workflow/, with rules.md and its "
            "scripts, and its node when it has one. It works for a folder with no node "
            "('stages_not_on_canvas' in get_canvas). After it, a run does not execute that "
            "stage. Run folders and the history stay, and the other stages keep their "
            "numbers. Undoing the turn restores the stage. Refused while the agent has a run "
            "in progress, and when a file in the folder is above the history cap, because "
            "undo could not restore it: the refusal names the file, and the user can delete "
            "the folder by hand."
        ),
        parameters={
            "type": "object",
            "properties": {
                "agent": {"type": "string"},
                "folder": {
                    "type": "string",
                    "description": "The stage folder, as in get_canvas: for example 20-classify.",
                },
            },
            "required": ["agent", "folder"],
        },
    ),
    ToolSpec(
        name="connect",
        description=(
            "Wire two nodes. 'data_in': an input into an agent. 'chain': one agent's "
            "Output (its id from get_canvas) into another agent. 'attach': a script onto "
            "a stage. Returns the edge id."
        ),
        parameters={
            "type": "object",
            "properties": {
                "source": {"type": "string"},
                "target": {"type": "string"},
                "type": {"type": "string", "enum": list(EDGE_TYPES)},
            },
            "required": ["source", "target", "type"],
        },
    ),
    ToolSpec(
        name="disconnect",
        description="Remove an edge by id (edge ids are in get_canvas).",
        parameters={
            "type": "object",
            "properties": {"edge_id": {"type": "string"}},
            "required": ["edge_id"],
        },
    ),
    ToolSpec(
        name="move_node",
        description="Move a top-level node to canvas coordinates x, y.",
        parameters={
            "type": "object",
            "properties": {
                "node_id": {"type": "string"},
                "x": {"type": "number"},
                "y": {"type": "number"},
            },
            "required": ["node_id", "x", "y"],
        },
    ),
    ToolSpec(
        name="start_run",
        description=(
            "Start a run of an agent's whole workflow, or of one stage when you give "
            "'stage'. Returns at once with the run id; "
            "the run continues in the background — call wait_for_run to see how it "
            "ends. Refused when the agent has no stages, a wired input that "
            "is not on disk, or a run already in progress. A stage run is also refused "
            "when no run has the results of the earlier stages."
        ),
        parameters={
            "type": "object",
            "properties": {
                "agent": {"type": "string"},
                "stage": {
                    "type": "string",
                    "description": (
                        "The folder of one stage, for example 20-classify. With it, only that "
                        "stage runs, in a new run folder, from the results of the earlier "
                        "stages of the newest run that has them. The later stages do not run, "
                        "and the Outputs that they made show as stale."
                    ),
                },
            },
            "required": ["agent"],
        },
    ),
    ToolSpec(
        name="resume_run",
        description=(
            "Resume a failed, interrupted or cancelled run from its failed stage, "
            "after you fixed what made it fail. Re-reads the wiring, so a corrected "
            "input or connection is picked up. Returns at once; wait_for_run follows."
        ),
        parameters={
            "type": "object",
            "properties": {"agent": {"type": "string"}, "run_id": {"type": "string"}},
            "required": ["agent", "run_id"],
        },
    ),
    ToolSpec(
        name="wait_for_run",
        description=(
            "Wait until a run ends, or until timeout_s (default 300, at most 600) "
            "passes, then return its status, each stage's status and reason, the "
            "declared outputs and the report path. On timeout the run is still "
            "running and is NOT cancelled."
        ),
        parameters={
            "type": "object",
            "properties": {
                "agent": {"type": "string"},
                "run_id": {"type": "string"},
                "timeout_s": {"type": "integer"},
            },
            "required": ["agent", "run_id"],
        },
    ),
    ToolSpec(
        name="get_run_status",
        description=(
            "A run's status without waiting: the given run_id, or the agent's latest "
            "run when run_id is absent. Same shape as wait_for_run's answer."
        ),
        parameters={
            "type": "object",
            "properties": {"agent": {"type": "string"}, "run_id": {"type": "string"}},
            "required": ["agent"],
        },
    ),
    ToolSpec(
        name="run_script",
        description=(
            "Run one Python script of an agent (a .py file under agents/<agent>/) with the venv's "
            "Python, as a script run with its own run folder, and wait for it. Returns the exit "
            "code, how it ended, the last 4,000 characters of stdout and stderr, and the paths of "
            "stdout.txt, stderr.txt and the files the script made. Read those files for more."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Project-relative path of the script."},
                "args": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Command-line arguments.",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    ),
]

SANDBOX_TOOL_SPECS = [spec for spec in ASSISTANT_TOOL_SPECS if spec.name != "run_script"]
"""The twelve tools of a turn in sandbox mode (SPEC §6): a script runs in
the sandboxed shell of the turn, so run_script is not a tool."""

class _BadArguments(PathError):
    """A tool called with the wrong shape, carried as a PathError so dispatch
    turns it into a tool result through the same arm as a store refusal."""


class AssistantToolset:
    def __init__(
        self,
        *,
        store: ProjectStore,
        runs: RunManager,
        project: str,
        author: Author,
    ) -> None:
        self._store = store
        self._runs = runs
        self._project = project
        self._author = author
        self._marked: list[tuple[int, Change]] = []

    def marked_changes(self) -> list[tuple[int, Change]]:
        """Each change with the history sequence number that came next after
        it: the place of the change among the history entries of the turn."""
        return list(self._marked)

    def specs(self) -> list[ToolSpec]:
        """The tools of the turn: twelve in sandbox mode, thirteen in mode off."""
        return SANDBOX_TOOL_SPECS if self._runs.sandbox else ASSISTANT_TOOL_SPECS

    async def dispatch(self, call: ToolCall) -> ToolResult:
        specs = self.specs()
        handler = getattr(self, f"_tool_{call.name}", None)
        if handler is None or call.name not in {spec.name for spec in specs}:
            names = ", ".join(sorted(spec.name for spec in specs))
            return _error(f"There is no tool called {call.name!r}. The tools are: {names}.")
        try:
            return await handler(call.arguments)
        except PathError as exc:
            return _error(exc.message)
        except ValidationError as exc:
            first = exc.errors()[0]
            return _error(
                f"{call.name} was called with arguments of the wrong shape: {first['msg']} at "
                f"{'.'.join(map(str, first['loc']))}."
            )
        except OSError as exc:
            problem = f"{self._failed_path(call, exc)!r}: {exc.strerror or exc}."
            notes = getattr(exc, "__notes__", None)
            if notes:
                return _error(f"{call.name} stopped at {problem} {' '.join(notes)}")
            return _error(f"{call.name} could not touch {problem} Check the path and try again.")

    # -- the snapshot (also the prompt's opening view) -----------------

    def snapshot(self) -> dict[str, Any]:
        """The project as get_canvas returns it. Paths and settings, no content.

        Positions are left out: the model never reasons in pixels, and the
        canvas view already carries them for the UI.
        """
        view = self._store.get_project(self._project)
        live = self._runs.live_run_ids(self._project)
        agents: dict[str, Any] = {}
        for node in view.canvas.nodes:
            # An agent node off its folder has no settings, stages or runs;
            # `nodes` below shows its path.
            name = agent_folder(node.path) if node.type == "agent" else None
            if name is None:
                continue
            try:
                settings = self._store.agent_settings(self._project, name)
                model, time_limit = settings.model, settings.time_limit_minutes
            except PathError:
                model, time_limit = None, None
            runs = self._store.list_runs(self._project, name, live=live)
            # The workflow's latest run, an agent run or a stage run (P17); a
            # script run is not one (Phase 8C).
            latest = next((run for run in runs if run.kind in WORKFLOW_KINDS), None)
            latest_script = next((run for run in runs if run.kind == "script"), None)
            agents[name] = {
                "node_id": node.id,
                "model": model,
                "time_limit_minutes": time_limit,
                "stages": node.stage_folders,
                # Exact, as the view is: a stage node in another case shows
                # "missing", so its folder has no node that works.
                "stages_not_on_canvas": node.stages_not_on_canvas,
                "stages_error": node.stages_error,
                "latest_run": None
                if latest is None
                else {
                    "run_id": latest.run_id,
                    "kind": latest.kind,
                    "status": latest.status,
                    "reason": latest.reason,
                    # Cheap: the run index already holds the whole RunState
                    # (D3a), so this is no extra disk read — the agent's
                    # deliverables show alongside its stage outputs (D4).
                    "stages": [
                        {"folder": s.folder, "status": s.status, "outputs": list(s.outputs)}
                        for s in latest.stages
                    ],
                },
            }
            if latest_script is not None:
                agents[name]["latest_script_run"] = {
                    "run_id": latest_script.run_id,
                    "status": latest_script.status,
                }
        return {
            "project": view.id,
            "nodes": [
                {
                    "id": n.id,
                    "type": n.type,
                    "path": n.path,
                    "label": n.label,
                    "status": n.status,
                    "parent": n.parent,
                    "description": n.description,
                    "resolved_path": n.resolved_path,
                    "stale": n.stale.model_dump() if n.stale is not None else None,
                }
                for n in view.canvas.nodes
            ],
            "edges": [e.model_dump() for e in view.canvas.edges],
            "agents": agents,
            "agents_not_on_canvas": view.agents_not_on_canvas,
            "not_on_canvas": view.not_on_canvas,
            "not_declared": view.not_declared,
        }

    # -- canvas tools --------------------------------------------------

    async def _tool_get_canvas(self, arguments: dict) -> ToolResult:
        return ToolResult(content=json.dumps(self.snapshot(), indent=1))

    async def _tool_add_node(self, arguments: dict) -> ToolResult:
        kind = _require(arguments, "type", "add_node")
        if kind == "input":
            return await self._place_file(arguments)
        if kind == "output":
            return _error(
                "An Output is an entry of its agent's output template (agent.json "
                "'outputs'), not a node added here."
            )
        if kind not in ("agent", "stage", "script"):
            return _error("add_node's 'type' must be one of agent, stage, script, input.")
        position = _position(arguments.get("position"))
        view = self._store.get_project(self._project)

        if kind == "agent":
            name = _require(arguments, "name", "add_node")
            result = await self._apply(
                CreateAgent(project=self._project, name=name, position=position or next_position(view, "agent"))
            )
            node = self._node(result.node_id)
            self._record("CreateAgent", f"added Agent '{node.label}'", [node.path], node.id)
            return _ok(
                node_id=node.id,
                path=node.path,
                note="The agent has an empty soul.md and no stages or model yet.",
            )

        agent = _require(arguments, "agent", "add_node")
        self._store.require_agent(self._project, agent)
        if kind == "stage":
            name = _require(arguments, "name", "add_node")
            after = arguments.get("after")
            if after is not None and not isinstance(after, int):
                return _error("add_node's 'after' must be a stage number, like 10.")
            self._runs.assert_no_live_run(self._project, agent)
            result = await self._apply(
                CreateStage(
                    project=self._project, agent=agent, name=name, after=after, guard=self._refuse_live_run
                )
            )
            node = self._node(result.node_id)
            self._record("CreateStage", f"added stage {node.label} to '{agent}'", [node.path], node.id)
            return _ok(node_id=node.id, path=node.path, rules=f"{node.path}/rules.md")

        name = _require(arguments, "name", "add_node")
        stage = arguments.get("stage")
        owner = (
            f"agents/{agent}/workflow/{stage}/scripts"
            if isinstance(stage, str) and stage
            else f"agents/{agent}/workspace"
        )
        result = await self._apply(
            CreateScript(
                project=self._project,
                owner=owner,
                name=name,
                position=position or next_position(view, "script", agent),
            )
        )
        node = self._node(result.node_id)
        self._record("CreateScript", f"added script {node.label}", [node.path], node.id)
        return _ok(node_id=node.id, path=node.path, note="It holds a stub — write it.")

    async def _place_file(self, arguments: dict) -> ToolResult:
        """add_node(type="input"): the user's drag from the Files panel, as
        the same PlaceFile command. The store decides the node type and
        refuses a missing file, a folder, a path outside the project, a
        store-owned file and a place that has no node."""
        given = _require(arguments, "path", "add_node")
        try:
            path = normalize_relpath(given).as_posix()
        except PathError as exc:
            raise PathError(exc.code, f"{given!r} is not a path in this project: {exc.message}") from None
        view = self._store.get_project(self._project)
        shown = next((n for n in view.canvas.nodes if n.path == path), None)
        if shown is not None:
            return _error(f"{path!r} is already on the canvas, as node {shown.id!r}.")
        position = _position(arguments.get("position"))
        if position is None:
            parts = PurePosixPath(path).parts
            position = (
                next_position(view, "script", parts[1])
                if len(parts) > 1 and parts[0] == "agents"
                else next_position(view, "input")
            )
        result = await self._apply(PlaceFile(project=self._project, path=path, position=position))
        node = self._node(result.node_id)
        self._record("PlaceFile", f"put {node.path} on the canvas", [node.path], node.id)
        return _ok(node_id=node.id, type=node.type, path=node.path)

    async def _tool_update_node(self, arguments: dict) -> ToolResult:
        node_id = _require(arguments, "node_id", "update_node")
        node = self._node(node_id)
        wanted = [
            k for k in ("name", "model", "time_limit_minutes", "outputs", "order", "path")
            if k in arguments
        ]
        settings_change = {"model", "time_limit_minutes"} & set(wanted)
        distinct = (set(wanted) - settings_change) | ({"settings"} if settings_change else set())
        if len(distinct) != 1:
            return _error(
                "update_node changes one thing per call: 'name', 'model' and/or "
                "'time_limit_minutes', "
                "'outputs', 'order', or 'path'."
            )
        agent = agent_of(node.path)
        if node.type == "agent" and agent is None and "path" not in wanted:
            return _error(
                f"Agent node {node_id!r} points at {node.path!r}, which is not an agent folder. "
                "Set 'path' to agents/<name> first."
            )

        if "name" in wanted:
            name = _require(arguments, "name", "update_node")
            if node.type == "agent":
                self._runs.assert_no_live_run(self._project, agent)
                await self._apply(
                    RenameAgent(project=self._project, agent=agent, name=name, guard=self._refuse_live_run)
                )
                renamed = f"agents/{slugify(name)}"
                self._record("RenameAgent", f"renamed Agent '{agent}' to '{slugify(name)}'", [renamed], node_id)
                return _ok(node_id=node_id, path=renamed)
            if node.type == "stage":
                self._runs.assert_no_live_run(self._project, agent)
                await self._apply(
                    RenameStage(
                        project=self._project,
                        agent=agent,
                        folder=node.label,
                        name=name,
                        guard=self._refuse_live_run,
                    )
                )
                after = self._node(node_id)
                self._record("RenameStage", f"renamed stage {node.label} to {after.label}", [after.path], node_id)
                return _ok(node_id=node_id, path=after.path)
            return _error("Only agents and stages can be renamed.")

        if settings_change:
            if node.type != "agent":
                return _error("'model' and 'time_limit_minutes' apply to an agent node.")
            current = self._store.agent_settings(self._project, agent)
            model = arguments.get("model", current.model)
            if model is not None and not isinstance(model, str):
                return _error("'model' must be a model name, or null for the app default.")
            minutes = arguments.get("time_limit_minutes", current.time_limit_minutes)
            if minutes is not None and (isinstance(minutes, bool) or not isinstance(minutes, int)):
                return _error("'time_limit_minutes' must be a whole number of minutes, or null.")
            await self._apply(
                UpdateAgentSettings(
                    project=self._project, agent=agent, model=model, time_limit_minutes=minutes
                )
            )
            self._record(
                "UpdateAgentSettings", f"set '{agent}' model to {model}", [f"agents/{agent}/agent.json"], node_id
            )
            return _ok(node_id=node_id, model=model, time_limit_minutes=minutes)

        if "outputs" in wanted:
            if node.type != "agent":
                return _error("'outputs' apply to an agent node.")
            raw = arguments["outputs"]
            if not isinstance(raw, list) or not all(isinstance(entry, dict) for entry in raw):
                return _error(
                    "'outputs' must be a list of {name, description} objects — the "
                    "whole template, in delivery order."
                )
            entries = [OutputEntry(**entry) for entry in raw]
            await self._apply(UpdateAgentSettings(project=self._project, agent=agent, outputs=entries))
            names = ", ".join(entry.name for entry in entries) or "(none)"
            self._record(
                "UpdateAgentSettings",
                f"set '{agent}' output template: {names}",
                [f"agents/{agent}/agent.json"],
                node_id,
            )
            return _ok(node_id=node_id, outputs=[entry.model_dump() for entry in entries])

        if "order" in wanted:
            order = arguments["order"]
            if node.type != "agent" or not isinstance(order, list):
                return _error("'order' lists every stage folder of an agent node, in the wanted order.")
            self._runs.assert_no_live_run(self._project, agent)
            await self._apply(
                ReorderStages(project=self._project, agent=agent, order=order, guard=self._refuse_live_run)
            )
            folders = self._store.stage_folders(self._project, agent)
            self._record("ReorderStages", f"reordered '{agent}' stages: {', '.join(folders)}", [f"agents/{agent}/workflow"], node_id)
            return _ok(node_id=node_id, stages=folders)

        path = _require(arguments, "path", "update_node")
        await self._apply(RepointNode(project=self._project, node=node_id, path=path))
        self._record("RepointNode", f"re-pointed {node.label} at {path}", [path], node_id)
        return _ok(node_id=node_id, path=path)

    async def _tool_remove_node(self, arguments: dict) -> ToolResult:
        node_id = _require(arguments, "node_id", "remove_node")
        delete_backing = bool(arguments.get("delete_backing", False))
        node = self._node(node_id)
        agent = agent_of(node.path)
        if delete_backing and agent is not None:
            self._runs.assert_no_live_run(self._project, agent)
        await self._apply(
            RemoveNode(
                project=self._project,
                node=node_id,
                delete_backing=delete_backing,
                guard=self._refuse_live_run,
            )
        )
        what = f"removed {node.type} '{node.label}'"
        if delete_backing:
            what += " and deleted its files"
        elif node.type == "stage" and self._stage_stays(node):
            self._record("RemoveNode", f"{what} {STAGE_STAYS_CHANGE}", [], node_id)
            return _ok(
                node_id=node_id, deleted_files=False, stage_still_runs=True, note=STAGE_STAYS_NOTE
            )
        self._record("RemoveNode", what, [node.path] if delete_backing else [], node_id)
        return _ok(node_id=node_id, deleted_files=delete_backing)

    async def _tool_delete_stage(self, arguments: dict) -> ToolResult:
        agent = _require(arguments, "agent", "delete_stage")
        folder = _require(arguments, "folder", "delete_stage")
        self._store.require_agent(self._project, agent)
        self._runs.assert_no_live_run(self._project, agent)
        await self._apply(
            DeleteStage(
                project=self._project,
                agent=agent,
                folder=folder,
                must_be_undoable=True,
                guard=self._refuse_live_run,
            )
        )
        self._record(
            "DeleteStage",
            f"deleted stage {folder} of '{agent}'",
            [f"{workflow_relpath(agent)}/{folder}"],
        )
        return _ok(agent=agent, folder=folder)

    async def _tool_connect(self, arguments: dict) -> ToolResult:
        source = _require(arguments, "source", "connect")
        target = _require(arguments, "target", "connect")
        edge_type = _require(arguments, "type", "connect")
        if edge_type not in EDGE_TYPES:
            return _error(f"connect's 'type' must be one of {', '.join(EDGE_TYPES)}.")
        result = await self._apply(
            Connect(project=self._project, source=source, target=target, type=edge_type)  # type: ignore[arg-type]
        )
        view = self._store.get_project(self._project)
        labels = {n.id: n.label for n in view.canvas.nodes}
        self._record("Connect", f"wired {labels.get(source, source)} → {labels.get(target, target)}", [])
        return _ok(edge_id=result.edge_id, type=edge_type)

    async def _tool_disconnect(self, arguments: dict) -> ToolResult:
        edge_id = _require(arguments, "edge_id", "disconnect")
        await self._apply(Disconnect(project=self._project, edge=edge_id))
        self._record("Disconnect", f"removed connection {edge_id}", [])
        return _ok(edge_id=edge_id)

    async def _tool_move_node(self, arguments: dict) -> ToolResult:
        node_id = _require(arguments, "node_id", "move_node")
        position = _position({"x": arguments.get("x"), "y": arguments.get("y")})
        if position is None:
            return _error("move_node needs numeric 'x' and 'y'.")
        await self._apply(MoveNode(project=self._project, node=node_id, position=position))
        self._record("MoveNode", f"moved {self._node(node_id).label}", [], node_id)
        return _ok(node_id=node_id, x=position.x, y=position.y)

    # -- run tools -------------------------------------------------------

    async def _tool_start_run(self, arguments: dict) -> ToolResult:
        agent = _require(arguments, "agent", "start_run")
        stage = arguments.get("stage")
        if stage is None:
            state = await self._runs.start(self._project, agent, self._author)
            self._record("start_run", f"started run {state.run_id} of '{agent}'", [], None)
        elif isinstance(stage, str):
            state = await self._runs.start_stage(self._project, agent, stage, self._author)
            self._record(
                "start_run", f"started stage run {state.run_id} of '{agent}' ({stage})", [], None
            )
        else:
            return _error("start_run's 'stage' must be a stage folder, like 20-classify.")
        return _ok(**run_summary(state))

    async def _tool_resume_run(self, arguments: dict) -> ToolResult:
        agent = _require(arguments, "agent", "resume_run")
        run_id = _require(arguments, "run_id", "resume_run")
        state = await self._runs.resume(self._project, agent, run_id, self._author)
        self._record("resume_run", f"resumed run {run_id} of '{agent}'", [], None)
        return _ok(**run_summary(state))

    async def _tool_wait_for_run(self, arguments: dict) -> ToolResult:
        agent = _require(arguments, "agent", "wait_for_run")
        run_id = _require(arguments, "run_id", "wait_for_run")
        raw = arguments.get("timeout_s", WAIT_DEFAULT_S)
        if not isinstance(raw, (int, float)):
            return _error("wait_for_run's 'timeout_s' must be a number of seconds.")
        timeout = max(0.0, min(float(raw), WAIT_CAP_S))
        state = await self._runs.wait(self._project, agent, run_id, timeout_s=timeout)
        return _ok(**run_summary(state))

    async def _tool_get_run_status(self, arguments: dict) -> ToolResult:
        agent = _require(arguments, "agent", "get_run_status")
        live = self._runs.live_run_ids(self._project, agent)
        run_id = arguments.get("run_id")
        if isinstance(run_id, str) and run_id:
            return _ok(**run_summary(self._store.read_run(self._project, agent, run_id, live=live)))
        runs = self._store.list_runs(self._project, agent, live=live)
        if not runs:
            return _error(f"Agent {agent!r} has no runs yet.")
        return _ok(**run_summary(runs[0]))

    async def _tool_run_script(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "run_script")
        args = arguments.get("args") or []
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            return _error("run_script's 'args' must be a list of strings.")
        parts = normalize_relpath(path).parts
        if len(parts) < 3 or parts[0] != "agents":
            return _error("run_script runs a .py file under agents/<agent>/.")
        agent = parts[1]
        state = await self._runs.start_script(self._project, agent, path, args, self._author)
        run_id = state.run_id
        limits = state.script_limits
        assert limits is not None
        try:
            state = await self._runs.wait(
                self._project, agent, run_id, timeout_s=limits.timeout_s + SCRIPT_WAIT_MARGIN_S
            )
        except asyncio.CancelledError:
            # The turn stopped; the script run continues. The changelog
            # tells that it started.
            self._record("run_script", f"started {path} (run {run_id})", [])
            raise
        record = state.script
        assert record is not None
        folder = f"agents/{agent}/runs/{run_id}"
        if record.ended == "infrastructure":
            # The venv's Python did not start, so the script did not run.
            # The run is failed with the reason; this is not the script's answer.
            self._record("run_script", f"{path} did not run (run {run_id})", [])
            return _error(
                f"The script did not start: {state.reason}. The run folder {folder} "
                "records the attempt."
            )
        if state.status == "running":
            self._record("run_script", f"started {path} (run {run_id}, still running)", [])
        else:
            self._record("run_script", f"ran {path} (run {run_id})", [])
        stdout_path, stderr_path = f"{folder}/stdout.txt", f"{folder}/stderr.txt"
        extra = {"note": STILL_RUNNING_NOTE} if state.status == "running" else {}
        return _ok(
            run_id=state.run_id,
            status=state.status,
            reason=state.reason,
            exit_code=record.exit_code,
            ended=record.ended,
            stdout_tail=self._tail(stdout_path),
            stderr_tail=self._tail(stderr_path),
            stdout_path=stdout_path,
            stderr_path=stderr_path,
            made=[f"{folder}/{name}" for name in record.made],
            made_truncated=record.made_truncated,
            **extra,
        )

    # -- helpers ---------------------------------------------------------

    def _stage_stays(self, node: NodeView) -> bool:
        """A stage folder is at this stage node's path. Folded, unlike
        `stages_not_on_canvas`: that list asks which folder has a node that
        works, and this asks what stays on disk. NTFS finds a node whose case
        differs from its folder, and that folder stays and still runs."""
        parts = node.path.split("/")
        if len(parts) < 2:
            return False
        try:
            stages, _ = self._store.workflow_folders(self._project, parts[1])
        except PathError:
            return False
        folders = {f"{workflow_relpath(parts[1])}/{folder}".casefold() for folder in stages}
        return node.path.casefold() in folders

    def _refuse_live_run(self, agent: str) -> None:
        """The `guard` of a structural command."""
        self._runs.assert_no_live_run(self._project, agent)

    def _failed_path(self, call: ToolCall, exc: OSError) -> str:
        """The path to name in a tool's OSError message: its `path` argument,
        else the file that the error names, project-relative when it is in
        the project (a held file in a folder delete)."""
        given = call.arguments.get("path")
        if given:
            return given
        if not exc.filename:
            return "that path"
        name = Path(str(exc.filename))
        root = self._store.project_root(self._project)
        return name.relative_to(root).as_posix() if name.is_relative_to(root) else str(name)

    def _tail(self, path: str) -> str:
        """The last TAIL_CHARS characters of a text file, or "" when the file
        is not there (a script run that ended before it wrote its streams)."""
        if not self._store.file_exists(self._project, path):
            return ""
        text = self._store.read_file(self._project, path).text or ""
        return text[-TAIL_CHARS:]

    async def _apply(self, cmd):
        """An OSError after part of the work gets a note that says so, from
        the partial entry that `apply` recorded."""
        index = self._store.history(self._project)
        mark = index.next_seq
        try:
            return await self._store.apply(cmd, self._author)
        except OSError as exc:
            for entry in reversed(index.entries):
                if entry.seq < mark:
                    break
                if entry.failed is not None and entry.author == self._author:
                    exc.add_note(_partial_text(entry))
                    break
            raise

    def _node(self, node_id: str) -> NodeView:
        node = next(
            (n for n in self._store.get_project(self._project).canvas.nodes if n.id == node_id), None
        )
        if node is None:
            raise PathError("not_found", f"There is no node {node_id!r} — get_canvas lists the ids.")
        return node

    def _record(self, command: str, summary: str, paths: list[str], node_id: str | None = None) -> None:
        mark = self._store.history(self._project).next_seq
        self._marked.append((mark, Change(command=command, summary=summary, paths=paths, node_id=node_id)))


def _require(arguments: dict, field: str, tool_name: str, allow_empty: bool = False) -> str:
    value = arguments.get(field)
    if not isinstance(value, str) or (not allow_empty and not value):
        raise _BadArguments("invalid_name", f"{tool_name} needs a '{field}' argument (a string).")
    return value


def _position(raw: Any) -> Position | None:
    if not isinstance(raw, dict):
        return None
    x, y = raw.get("x"), raw.get("y")
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        return Position(x=float(x), y=float(y))
    return None


def _ok(**fields: Any) -> ToolResult:
    return ToolResult(content=json.dumps({"ok": True, **fields}))


def _error(message: str) -> ToolResult:
    return ToolResult(content=message, is_error=True)


def _partial_text(entry: HistoryEntry) -> str:
    """What a partial entry means for the turn: part of the work is on disk."""
    deleted = any(op.op == "write" and op.after is None for op in entry.files)
    done = "Part of the folder went, and the rest stays" if deleted else "Part of the change is on disk"
    if entry.reversible:
        return f"{done}. Undoing this turn restores it."
    return f"{done}. Undo cannot restore it: {entry.reason}."


def run_summary(state: RunState) -> dict[str, Any]:
    """A run as the Assistant reads it: status, per-stage outcome, where the
    report is. No token figures: Copilot CLI gives none, and the
    Assistant acts on outcomes. A stage run adds the stage, the run it copied from and the
    warnings of the copy."""
    folder = f"agents/{state.agent}/runs/{state.run_id}"
    summary: dict[str, Any] = {
        "run_id": state.run_id,
        "agent": state.agent,
        "kind": state.kind,
        "status": state.status,
        "reason": state.reason,
        "stages": [
            {"folder": s.folder, "status": s.status, "reason": s.reason, "outputs": list(s.outputs)}
            for s in state.stages
        ],
        "report": f"{folder}/run-report.md",
        "log": f"{folder}/run.log",
    }
    if state.stage_run is not None:
        summary["stage_run"] = {
            "stage": state.stage_run.stage,
            "source": state.stage_run.source,
            "warnings": list(state.stage_run.warnings),
        }
    return summary
