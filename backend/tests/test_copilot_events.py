"""The map from Copilot's JSON lines to events (copilot-local design §8.1)."""

from __future__ import annotations

import json

from wocai.copilot.events import CopilotEvent, parse_line


def line(type_: str, data: dict) -> str:
    return json.dumps({"type": type_, "data": data})


def test_message_event():
    event = parse_line(line("assistant.message", {"content": "I will read the file."}))
    assert event == CopilotEvent(kind="message", text="I will read the file.")


def test_tool_event():
    event = parse_line(line("tool.execution_start", {"toolName": "shell", "arguments": {"command": "dir"}}))
    assert event.kind == "tool" and event.text == "shell"
    assert json.loads(event.detail) == {"command": "dir"}


def test_output_event():
    event = parse_line(line("tool.execution_complete", {"toolName": "shell", "result": {"content": "ok"}}))
    assert event == CopilotEvent(kind="output", text="ok", detail="shell", shell=True)


def test_a_measured_shell_pair_of_copilot_1_0_107():
    """Sandbox design F20, the live run of 2026-11-07 (shortened): the shell
    tool is `powershell`; its complete says that the sandbox was applied."""
    start = parse_line(line("tool.execution_start", {
        "toolCallId": "call_fni1GhaGeeIsdgtIfaf6ZK3T", "toolName": "powershell",
        "arguments": {"command": "python probe.py", "mode": "sync"},
        "shellToolInfo": {"possiblePaths": ["probe.py"], "hasWriteFileRedirection": False},
    }))
    complete = parse_line(line("tool.execution_complete", {
        "toolCallId": "call_fni1GhaGeeIsdgtIfaf6ZK3T", "success": True,
        "shellExecution": {"exitCode": 1}, "result": {"content": "error"},
        "toolTelemetry": {"properties": {"sandboxApplied": "true", "sandboxOptOutRequested": "false"}},
    }))
    assert (start.kind, start.call_id, start.shell) == ("tool", "call_fni1GhaGeeIsdgtIfaf6ZK3T", True)
    assert (complete.kind, complete.call_id, complete.shell, complete.sandbox_applied) == (
        "output", "call_fni1GhaGeeIsdgtIfaf6ZK3T", True, True,
    )


def test_a_file_tool_is_not_a_shell_and_a_shell_without_the_mark_is_not_sandboxed():
    view = parse_line(line("tool.execution_complete", {"toolCallId": "c1", "toolName": "view", "result": {"content": "x"}}))
    bare = parse_line(line("tool.execution_complete", {"toolCallId": "c2", "toolName": "powershell", "result": {}}))
    assert view.shell is False and view.sandbox_applied is False
    assert bare.shell is True and bare.sandbox_applied is False


def test_final_event():
    event = parse_line(line("result", {"content": "Done: 3 files."}))
    assert event == CopilotEvent(kind="final", text="Done: 3 files.")


def test_error_event():
    event = parse_line(line("session.error", {"message": "not logged in"}))
    assert event == CopilotEvent(kind="error", text="not logged in")


def test_missing_fields_give_empty_text():
    assert parse_line('{"type": "assistant.message"}') == CopilotEvent(kind="message", text="")


def test_not_json_is_raw():
    assert parse_line("hello") == CopilotEvent(kind="raw", text="hello")


def test_json_that_is_not_an_object_is_raw():
    assert parse_line("[1, 2]") == CopilotEvent(kind="raw", text="[1, 2]")


def test_unknown_type_is_raw():
    text = line("session.usage", {"tokens": 5})
    assert parse_line(text) == CopilotEvent(kind="raw", text=text)
