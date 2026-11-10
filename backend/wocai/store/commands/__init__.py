"""Every mutation command and its handler (SPEC §3, §7, §9).

Split by domain (TASK-051 B1): `base.py` holds the `Command`/`CommandResult`
contract, the three dispatch tables and the couple of helpers more than one
domain needs; `agents.py`, `canvas.py`, `files.py`, `runs.py` and `disk.py`
each define one domain's commands and register their handlers into those
tables on import. This module imports every one of them — which is what
wires a command to its handler — and re-exports every public name so the
rest of the app keeps writing `from wocai.store.commands import X` without
caring which submodule `X` lives in.
"""

from __future__ import annotations

from wocai.store.author import Author  # noqa: F401 — re-exported

from wocai.store.commands.base import (
    CANVAS_HANDLERS,
    FILE_HANDLERS,
    PROJECT_HANDLERS,
    Command,
    CommandResult,
    ProjectGuard,
    Revert,
    RevertGuard,
    RunGuard,
)
from wocai.store.commands.agents import (
    AgentSettings,
    CreateAgent,
    CreateScript,
    CreateStage,
    DeleteAgent,
    DeleteStage,
    OutputEntry,
    PlaceStage,
    RenameAgent,
    RenameStage,
    ReorderStages,
    UpdateAgentSettings,
    read_agent_settings,
    require_agent,
    workflow_folders,
)
from wocai.store.commands.canvas import (
    Connect,
    Disconnect,
    MoveFile,
    MoveNode,
    PlaceFile,
    RemoveNode,
    RepointNode,
)
from wocai.store.commands.disk import ReconcileDiskChange
from wocai.store.commands.files import (
    AppendAssistantLog,
    AppendFile,
    CreateProject,
    DeleteFile,
    DeleteProject,
    ImportedFile,
    ImportFiles,
    ImportProject,
    RecordAssistantTurn,
    RenameProject,
    SaveCopy,
    WriteFile,
    WriteCopilotRecord,
    WriteTurnPrompt,
    require_project,
)
from wocai.store.commands.runs import (
    CopyRunFiles,
    CreateRunFolder,
    CreateRunsFolders,
    DeleteRun,
    WriteRunState,
    require_run,
)

__all__ = [
    "Author",
    "PROJECT_HANDLERS",
    "CANVAS_HANDLERS",
    "FILE_HANDLERS",
    "Command",
    "CommandResult",
    "ProjectGuard",
    "Revert",
    "RevertGuard",
    "RunGuard",
    "AgentSettings",
    "CreateAgent",
    "CreateScript",
    "CreateStage",
    "DeleteAgent",
    "DeleteStage",
    "OutputEntry",
    "PlaceStage",
    "RenameAgent",
    "RenameStage",
    "ReorderStages",
    "UpdateAgentSettings",
    "read_agent_settings",
    "Connect",
    "Disconnect",
    "MoveFile",
    "MoveNode",
    "PlaceFile",
    "RemoveNode",
    "RepointNode",
    "ReconcileDiskChange",
    "AppendAssistantLog",
    "AppendFile",
    "CreateProject",
    "DeleteFile",
    "DeleteProject",
    "ImportedFile",
    "ImportFiles",
    "ImportProject",
    "RecordAssistantTurn",
    "RenameProject",
    "SaveCopy",
    "WriteFile",
    "WriteCopilotRecord",
    "WriteTurnPrompt",
    "CopyRunFiles",
    "CreateRunFolder",
    "CreateRunsFolders",
    "DeleteRun",
    "WriteRunState",
]
