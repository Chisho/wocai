"""The Assistant's toolset (SPEC §6): a builder's tools on the same engine.

Eighteen tools in three groups — canvas, authoring, runs. Every mutation is
a `ProjectStore.apply(command, author)` with the SAME commands the HTTP
routes apply, so an Assistant edit and a drag on the canvas are the same
thing to the store, to the history log (Phase 4) and to every subscriber.
The author is the turn: `Author(kind="assistant", id=<turn-id>)`.

Differences from `AgentToolset`, on purpose:
- no scope object: the Assistant is unscoped inside the project (SPEC §6),
  and project confinement is the store's (`resolve_in_project` fails closed);
- no executor of its own: run_script starts a script run through the run
  manager (Phase 8C), so the script runs in the project's environment, in a
  run folder of its own; sync_environment goes through the environment
  manager. These are the same calls the Run and Sync buttons make;
- mutating tools answer with a JSON object, so the model — and a scripted
  test — can read ids back from the result;
- every mutating tool appends a `Change`, which becomes the turn's changelog.

Every failure mode is a ToolResult with is_error=True. Nothing here raises
past dispatch except genuine infrastructure failure — the same discipline
that makes an agent's self-recovery possible makes the Assistant's.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any, Callable

from pydantic import ValidationError

from wocai.assistant.placement import next_position
from wocai.models.types import ToolCall, ToolSpec
from wocai.runtime.environment import EnvironmentManager
from wocai.runtime.masking import StubKind
from wocai.runtime.runs import RunManager
from wocai.runtime.tools import (
    LINE_LIMIT,
    LINE_OFFSET,
    READ_CAP_CHARS,
    READ_MAX_BYTES,
    ToolResult,
    list_files_result,
    read_window,
)
from wocai.runtime.worker_client import WorkerRefused, WorkerUnavailable
from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import (
    Budgets,
    Connect,
    CreateAgent,
    CreateScript,
    CreateStage,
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
    WriteFile,
)
from wocai.store.config import ConfigStore, memory_line, remove_fact
from wocai.store.layout import ENV_IN, ENV_LOGS, ENV_TXT
from wocai.store.paths import ASSISTANT_MEMORY, PathError, normalize_relpath, slugify
from wocai.store.runstate import RUNTIME_OWNED, WORKFLOW_KINDS, RunState
from wocai.store.store import NodeView, ProjectStore
from wocai.store.user_config import UserConfigStore
from wocai.store.transcript import Change

EDGE_TYPES: tuple[str, ...] = ("data_in", "chain", "attach")
WAIT_DEFAULT_S = 300
WAIT_CAP_S = 600
TAIL_CHARS = 4000
"""The last characters of stdout, stderr and a sync log in a tool result;
read_file reads the rest."""
SCRIPT_WAIT_MARGIN_S = 30
"""run_script waits for the time limit of the script plus this margin."""
STILL_RUNNING_NOTE = "The script is still running. Call get_run_status later."
MEMORY_HEADING_PROJECT = "# Assistant memory (this project)"
_SECRET_IN_MEMORY = "That looks like an API key. Memory may not hold a key, token or password."
FORGET_NEEDLE_MIN = 3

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
            "status), every edge, each agent's model, budgets, stage folders and latest "
            "run, and the files on disk that no node points at ('not_on_canvas' lists the "
            "files under files/ that you can put on the canvas with add_node, type "
            "'input'). Paths only, never file content — read a file with read_file."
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
            "stage (the folder moves with it). 'model' (a configured model label) and/or "
            "'budgets' set an agent's settings — this is the only way to set the model, "
            "so the label is checked against the registry. 'outputs' replaces the whole "
            "output template — a list of {name, description} entries, in delivery "
            "order — declaring what the agent produces; an Output is never added with "
            "add_node, it docks to the agent node the moment its template entry exists, "
            "as a placeholder until a run produces the file. 'order' (every stage folder "
            "of an agent, in the wanted order) renumbers the agent's stages. 'path' "
            "re-points a node at a different backing file. Refused while the agent has a "
            "run in progress."
        ),
        parameters={
            "type": "object",
            "properties": {
                "node_id": {"type": "string"},
                "name": {"type": "string"},
                "model": {"type": "string"},
                "budgets": {
                    "type": "object",
                    "properties": {
                        "stage_token_budget": {"type": ["integer", "null"]},
                        "max_iterations": {"type": ["integer", "null"]},
                    },
                },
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
            "files to go. Removing an agent removes its stages from the canvas with it. "
            "An Output cannot be removed here: it is an entry of the agent's output template."
        ),
        parameters={
            "type": "object",
            "properties": {"node_id": {"type": "string"}, "delete_backing": {"type": "boolean"}},
            "required": ["node_id"],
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
        name="read_file",
        description=(
            "Read any text file in the project: souls, rules, scripts, inputs, every "
            "agent's workspace and run folders, run reports and logs. One read returns "
            f"at most {READ_CAP_CHARS} characters, cut at a line, with a note that gives "
            "the file's size and the offset to read on from. 'offset' and 'limit' read "
            "a part, by line; tail=true reads the last part instead (right for "
            "run.log). Binary files do not come back."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "offset": LINE_OFFSET,
                "limit": LINE_LIMIT,
                "tail": {"type": "boolean"},
            },
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="write_file",
        description=(
            "Write a text file anywhere in the project, creating or replacing it: a "
            "soul.md, a stage's rules.md, a script, a file in an agent's workspace. Not "
            "run.json, run-report.md or run.log inside a run folder (the runtime owns "
            "them), and not agent.json (use update_node with 'model')."
        ),
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}, "text": {"type": "string"}},
            "required": ["path", "text"],
        },
    ),
    ToolSpec(
        name="list_files",
        description="List a folder's direct contents, project-relative, folders with a trailing slash.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="remember",
        description=(
            "Keep one fact for later turns. scope 'project': this project only, in "
            "assistant/memory.md (undoable with your turn). scope 'app': across every "
            "project, in the app's config folder (not undoable). One sentence; never a "
            "key, token, password or private data; never what the files already say."
        ),
        parameters={
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["project", "app"]},
                "fact": {"type": "string"},
            },
            "required": ["scope", "fact"],
        },
    ),
    ToolSpec(
        name="forget",
        description="Remove the first remembered fact whose text contains 'fact' (case-insensitive), in the given scope.",
        parameters={
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["project", "app"]},
                "fact": {"type": "string"},
            },
            "required": ["scope", "fact"],
        },
    ),
    ToolSpec(
        name="start_run",
        description=(
            "Start a run of an agent's whole workflow, or of one stage when you give "
            "'stage'. Returns at once with the run id; "
            "the run continues in the background — call wait_for_run to see how it "
            "ends. Refused when the agent has no model, no stages, a wired input that "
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
            "Run one Python script of an agent (a .py file under agents/<agent>/) in the project's "
            "environment, as a script run with its own run folder, and wait for it. Returns the exit "
            "code, how it ended, the last 4,000 characters of stdout and stderr, and the paths of "
            "stdout.txt, stderr.txt and the files the script made. Read more with read_file."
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
    ToolSpec(
        name="sync_environment",
        description=(
            "Apply environment/requirements.in: compile the pins into environment/requirements.txt and "
            "install them. update=true moves every pin to the newest allowed version. Waits. Returns the "
            "state, the last 4,000 characters of the log, the log path and a one-line diff of the pins."
        ),
        parameters={
            "type": "object",
            "properties": {"update": {"type": "boolean"}},
            "additionalProperties": False,
        },
    ),
]

_NAMES = ", ".join(sorted(spec.name for spec in ASSISTANT_TOOL_SPECS))

ASSISTANT_CLEARABLE: dict[str, StubKind] = {
    "get_canvas": "refetch",
    "read_file": "refetch",
    "list_files": "refetch",
    "get_run_status": "refetch",
    "wait_for_run": "refetch",
    "run_script": "saved_output",
    "sync_environment": "saved_output",
}
"""The Assistant tools whose old results masking may clear inside one turn
(Phase 8D, R4), with the stub each gets. A script run and a sync keep their
full output in a file, so their stub names that file. The mutating tools are
not in it: their short results are the record of what the turn changed."""


class _BadArguments(PathError):
    """A tool called with the wrong shape, carried as a PathError so dispatch
    turns it into a tool result through the same arm as a store refusal."""


class AssistantToolset:
    def __init__(
        self,
        *,
        store: ProjectStore,
        config: ConfigStore,
        user_config: UserConfigStore,
        user: str,
        runs: RunManager,
        environments: EnvironmentManager,
        project: str,
        author: Author,
        redact: Callable[[str], str],
    ) -> None:
        """`redact` is the turn's redactor: a text is redacted whole before
        any cut, so a cut never leaves part of a key in view. `user` is the
        id of the person who sent the turn: `remember` and `forget` with
        scope 'app' change that user's memory."""
        self._store = store
        self._config = config
        self._user_config = user_config
        self._user = user
        self._runs = runs
        self._environments = environments
        self._project = project
        self._author = author
        self._redact = redact
        self.changes: list[Change] = []

    def specs(self) -> list[ToolSpec]:
        return ASSISTANT_TOOL_SPECS

    async def dispatch(self, call: ToolCall) -> ToolResult:
        handler = getattr(self, f"_tool_{call.name}", None)
        if handler is None:
            return _error(f"There is no tool called {call.name!r}. The tools are: {_NAMES}.")
        try:
            arguments = json.loads(call.arguments or "{}")
        except json.JSONDecodeError as exc:
            return _error(
                f"The arguments for {call.name} were not valid JSON ({exc.msg}). "
                "Send them again as a JSON object."
            )
        if not isinstance(arguments, dict):
            return _error(f"The arguments for {call.name} must be a JSON object.")
        try:
            return await handler(arguments)
        except PathError as exc:
            return _error(exc.message)
        except ValidationError as exc:
            first = exc.errors()[0]
            return _error(
                f"{call.name} was called with arguments of the wrong shape: {first['msg']} at "
                f"{'.'.join(map(str, first['loc']))}."
            )
        except OSError as exc:
            return _error(
                f"{call.name} could not touch {arguments.get('path', 'that path')!r}: "
                f"{exc.strerror or exc}. Check the path and try again."
            )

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
            if node.type != "agent":
                continue
            name = node.path.split("/")[1]
            try:
                settings = self._store.agent_settings(self._project, name)
                model, budgets = settings.model, settings.budgets.model_dump()
            except PathError:
                model, budgets = None, {}
            try:
                stages = self._store.stage_folders(self._project, name)
            except PathError:
                stages = []
            runs = self._store.list_runs(self._project, name, live=live)
            # The workflow's latest run, an agent run or a stage run (P17); a
            # script run is not one (Phase 8C).
            latest = next((run for run in runs if run.kind in WORKFLOW_KINDS), None)
            latest_script = next((run for run in runs if run.kind == "script"), None)
            agents[name] = {
                "node_id": node.id,
                "model": model,
                "budgets": budgets,
                "stages": stages,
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
        if kind == "stage":
            name = _require(arguments, "name", "add_node")
            after = arguments.get("after")
            if after is not None and not isinstance(after, int):
                return _error("add_node's 'after' must be a stage number, like 10.")
            self._runs.assert_no_live_run(self._project, agent)
            result = await self._apply(
                CreateStage(project=self._project, agent=agent, name=name, after=after)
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
            k for k in ("name", "model", "budgets", "outputs", "order", "path")
            if k in arguments
        ]
        settings_change = {"model", "budgets"} & set(wanted)
        distinct = (set(wanted) - settings_change) | ({"settings"} if settings_change else set())
        if len(distinct) != 1:
            return _error(
                "update_node changes one thing per call: 'name', 'model' and/or 'budgets', "
                "'outputs', 'order', or 'path'."
            )
        agent = node.path.split("/")[1] if node.path.startswith("agents/") else None

        if "name" in wanted:
            name = _require(arguments, "name", "update_node")
            if node.type == "agent":
                self._runs.assert_no_live_run(self._project, agent)
                await self._apply(RenameAgent(project=self._project, agent=agent, name=name))
                renamed = f"agents/{slugify(name)}"
                self._record("RenameAgent", f"renamed Agent '{agent}' to '{slugify(name)}'", [renamed], node_id)
                return _ok(node_id=node_id, path=renamed)
            if node.type == "stage":
                self._runs.assert_no_live_run(self._project, agent)
                await self._apply(
                    RenameStage(project=self._project, agent=agent, folder=node.label, name=name)
                )
                after = self._node(node_id)
                self._record("RenameStage", f"renamed stage {node.label} to {after.label}", [after.path], node_id)
                return _ok(node_id=node_id, path=after.path)
            return _error("Only agents and stages can be renamed.")

        if settings_change:
            if node.type != "agent":
                return _error("'model' and 'budgets' apply to an agent node.")
            current = self._store.agent_settings(self._project, agent)
            model = arguments.get("model", current.model)
            if model is not None:
                if not isinstance(model, str):
                    return _error("'model' must be a configured model label.")
                labels = [m.label for m in self._config.list_models()]
                if model not in labels:
                    listed = ", ".join(labels) or "none"
                    return _error(
                        f"There is no configured model called {model!r}. The labels are: {listed}."
                    )
            budgets = current.budgets
            if "budgets" in arguments:
                if not isinstance(arguments["budgets"], dict):
                    return _error("'budgets' must be an object with stage_token_budget and/or max_iterations.")
                budgets = Budgets(**{**current.budgets.model_dump(), **arguments["budgets"]})
            await self._apply(
                UpdateAgentSettings(project=self._project, agent=agent, model=model, budgets=budgets)
            )
            self._record(
                "UpdateAgentSettings", f"set '{agent}' model to {model}", [f"agents/{agent}/agent.json"], node_id
            )
            return _ok(node_id=node_id, model=model, budgets=budgets.model_dump())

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
            await self._apply(ReorderStages(project=self._project, agent=agent, order=order))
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
        if delete_backing and node.path.startswith("agents/"):
            self._runs.assert_no_live_run(self._project, node.path.split("/")[1])
        await self._apply(RemoveNode(project=self._project, node=node_id, delete_backing=delete_backing))
        what = f"removed {node.type} '{node.label}'" + (" and deleted its files" if delete_backing else "")
        self._record("RemoveNode", what, [node.path] if delete_backing else [], node_id)
        return _ok(node_id=node_id, deleted_files=delete_backing)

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

    # -- authoring tools -------------------------------------------------

    async def _tool_read_file(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "read_file")
        tail = arguments.get("tail", False)
        if not isinstance(tail, bool):
            # "false" as a string is truthy: only a real boolean decides (L-5).
            return _error("read_file's 'tail' must be true or false.")
        content = self._store.read_file(self._project, path, max_bytes=READ_MAX_BYTES)
        if content.binary or content.text is None:
            return ToolResult(content=f"{path} is a binary file, so it cannot be read as text.")
        # The whole file first: a window, or a later page, can then never
        # return part of a key.
        return ToolResult(
            content=read_window(path, self._redact(content.text), arguments, tail=tail)
        )

    async def _tool_write_file(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "write_file")
        text = _require(arguments, "text", "write_file", allow_empty=True)
        _assert_assistant_writable(path)
        # The memory file is read into every prompt, so it gets the same
        # key guard `remember` has (security M-3).
        if normalize_relpath(path).as_posix().casefold() == ASSISTANT_MEMORY and self._config.contains_secret(text):
            return _error(_SECRET_IN_MEMORY)
        await self._apply(WriteFile(project=self._project, path=path, text=text))
        self._record("WriteFile", f"wrote {path}", [path])
        return _ok(path=path, characters=len(text))

    async def _tool_list_files(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "list_files")
        return list_files_result(path, self._store.list_dir(self._project, path))

    async def _tool_remember(self, arguments: dict) -> ToolResult:
        scope = _require(arguments, "scope", "remember")
        fact = _require(arguments, "fact", "remember")
        if scope not in ("project", "app"):
            return _error("remember's 'scope' is 'project' or 'app'.")
        if self._config.contains_secret(fact):
            return _error(_SECRET_IN_MEMORY)
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        line, flat = memory_line(fact, today)
        if scope == "app":
            self._user_config.append_memory(self._user, fact)
            self._record("Remember", f"remembered (app-wide, not undoable): {flat}", [])
            return _ok(scope=scope, fact=flat)
        current = self._store.read_file(self._project, ASSISTANT_MEMORY).text if self._store.file_exists(self._project, ASSISTANT_MEMORY) else ""
        text = (current or f"{MEMORY_HEADING_PROJECT}\n\n").rstrip("\n") + "\n" + line + "\n"
        await self._apply(WriteFile(project=self._project, path=ASSISTANT_MEMORY, text=text))
        self._record("Remember", f"remembered: {flat}", [ASSISTANT_MEMORY])
        return _ok(scope=scope, fact=flat)

    async def _tool_forget(self, arguments: dict) -> ToolResult:
        scope = _require(arguments, "scope", "forget")
        fact = _require(arguments, "fact", "forget")
        if scope not in ("project", "app"):
            return _error("forget's 'scope' is 'project' or 'app'.")
        # Security M3: every bullet holds a space and a date, so a needle
        # that short would match the first bullet whatever it says.
        needle = " ".join(fact.split())
        if len(needle) < FORGET_NEEDLE_MIN:
            return _error(
                f"forget's 'fact' must be at least {FORGET_NEEDLE_MIN} characters of the "
                "remembered text, so it names one fact and not the first bullet."
            )
        if scope == "app":
            removed = self._user_config.remove_memory(self._user, needle)
            if removed is None:
                return _error(f"No app-wide memory contains {needle!r}.")
            self._record("Forget", f"forgot (app-wide, not undoable): {removed}", [])
            return _ok(scope=scope, fact=needle, removed=removed)
        if not self._store.file_exists(self._project, ASSISTANT_MEMORY):
            return _error("This project has no memory yet.")
        current = self._store.read_file(self._project, ASSISTANT_MEMORY).text or ""
        text, removed = remove_fact(current, needle)
        if removed is None:
            return _error(f"No project memory contains {needle!r}.")
        await self._apply(WriteFile(project=self._project, path=ASSISTANT_MEMORY, text=text))
        self._record("Forget", f"forgot: {removed}", [ASSISTANT_MEMORY])
        return _ok(scope=scope, fact=needle, removed=removed)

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
        try:
            state = await self._runs.start_script(self._project, agent, path, args, self._author)
        except (WorkerUnavailable, WorkerRefused) as exc:
            return _error(f"The script worker is not available: {exc}. Try again later.")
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
            # The worker gave no usable answer, so the script did not run.
            # The run is failed with the reason; this is not the script's answer.
            self._record("run_script", f"{path} did not run (run {run_id})", [])
            return _error(
                f"The script worker is not available: {state.reason}. The script did not "
                f"run; the run folder {folder} records the attempt."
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

    async def _tool_sync_environment(self, arguments: dict) -> ToolResult:
        update = arguments.get("update", False)
        if not isinstance(update, bool):
            return _error("sync_environment's 'update' must be true or false.")
        pins_before = self._txt_sha256()
        try:
            outcome = await self._environments.sync(self._project, update=update, author=self._author)
        except asyncio.CancelledError:
            # The turn stopped; the sync continues and writes as this turn.
            # The changelog names it.
            verb = "update" if update else "sync"
            self._record(
                "sync_environment", f"started to {verb} the environment (it continues after the stop)", []
            )
            raise
        what = "updated the environment" if update else "synced the environment"
        fields = {
            "state": outcome.view.state,
            "log_path": outcome.log_path,
            "log_tail": self._redact(outcome.log_tail),
            "pins_diff": outcome.pins_diff,
        }
        # The files this sync wrote, which are of this turn: its log always,
        # the pins only when they changed.
        written = [outcome.log_path] if outcome.log_path else []
        if not outcome.ok:
            # The model gets an error result to act on.
            self._record("sync_environment", f"{what} (failed)", written)
            return ToolResult(content=json.dumps({"ok": False, **fields}), is_error=True)
        if self._txt_sha256() != pins_before:
            written.append(ENV_TXT)
        self._record("sync_environment", f"{what}: {outcome.pins_diff}", written)
        return _ok(**fields)

    # -- helpers ---------------------------------------------------------

    def _txt_sha256(self) -> str | None:
        """The hash of requirements.txt now, to tell whether a sync wrote it."""
        return self._store.read_environment(self._project).txt_sha256

    def _tail(self, path: str) -> str:
        """The last TAIL_CHARS characters of a text file, or "" when the file
        is not there (a script run that ended before it wrote its streams)."""
        if not self._store.file_exists(self._project, path):
            return ""
        text = self._store.read_file(self._project, path).text or ""
        return self._redact(text)[-TAIL_CHARS:]

    async def _apply(self, cmd):
        return await self._store.apply(cmd, self._author)

    def _node(self, node_id: str) -> NodeView:
        node = next(
            (n for n in self._store.get_project(self._project).canvas.nodes if n.id == node_id), None
        )
        if node is None:
            raise PathError("not_found", f"There is no node {node_id!r} — get_canvas lists the ids.")
        return node

    def _record(self, command: str, summary: str, paths: list[str], node_id: str | None = None) -> None:
        self.changes.append(Change(command=command, summary=summary, paths=paths, node_id=node_id))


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


def run_summary(state: RunState) -> dict[str, Any]:
    """A run as the Assistant reads it: status, per-stage outcome, where the
    report is. No token figures — the panel shows spend; the model acts on
    outcomes. A stage run adds the stage, the run it copied from and the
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


_RUNTIME_OWNED_FOLDED = frozenset(name.casefold() for name in RUNTIME_OWNED)
_SYNC_PINS = PurePosixPath(ENV_TXT).parts
_SYNC_LOGS = PurePosixPath(ENV_LOGS).parts
"""The files Sync writes (Phase 8C), as case-folded path parts."""


def _assert_assistant_writable(path: str) -> None:
    """CR-003 delta 2: "any project file" minus five names.

    The store's own assert_writable refuses canvas.json, history/ and
    assistant/ (store-owned). This adds the runtime-owned three inside a run
    folder — a component that can rewrite run-report.md can edit the trail
    (the same reasoning as CR-002 delta C) — and agent.json, whose model
    label must pass the registry check that only update_node performs.
    Phase 8C adds the files Sync writes: requirements.txt and the logs. The
    Assistant edits requirements.in and calls sync_environment instead.
    """
    # Case-folded like the agent-side gate (security M-2): on the Windows
    # bind mount `RUN-REPORT.MD` is `run-report.md`.
    parts = tuple(part.casefold() for part in normalize_relpath(path).parts)
    if len(parts) >= 5 and parts[0] == "agents" and parts[2] == "runs" and parts[-1] in _RUNTIME_OWNED_FOLDED:
        raise PathError(
            "store_owned",
            f"{path!r} is written by the runtime and records what the run did; the "
            "Assistant may not edit it. Fix the cause and resume the run instead.",
        )
    if parts == _SYNC_PINS or parts[:2] == _SYNC_LOGS:
        raise PathError(
            "store_owned",
            f"`{path}` is written by Sync. Edit `{ENV_IN}`, then call sync_environment.",
        )
    if len(parts) == 3 and parts[0] == "agents" and parts[2] == "agent.json":
        raise PathError(
            "store_owned",
            f"{path!r} holds the agent's model and budgets — set them with update_node "
            "so the model label is checked against the registry.",
        )
