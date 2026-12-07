"""The fake Copilot (copilot-local design §12): a program that stands in for
`copilot -p`, so that no test calls the real one.

It has two modes. With FAKE_COPILOT_SCRIPT set (the backend tests), it
reads a JSON list of actions from that file and does each one in order.
With FAKE_COPILOT_POLICY=prompt (the browser tests, tests/e2e_backend.py),
it reads the prompt file and decides the actions itself (`policy_actions`,
below). With neither, it writes a message on stderr and exits 2.

The file of FAKE_COPILOT_SCRIPT can also hold `{"runs": [[...], [...]]}`:
then each start of the fake takes the first list and writes the rest back,
so a run of two stages (or a resume) gets a different list each time. With
no list left, the fake does nothing and exits 0.

In each text of an action, `{prompt_dir}` is the folder of the prompt file
that the `-p` text names, and `{run_dir}` is the folder above it (for a
stage: the run folder); `{stage}` and `{run_id}` are their names.

The actions:

- {"emit": {...}}: print one JSON line (the format of wocai/copilot/events.py)
- {"write": "<path>", "text": "..."}: write a file, with the text unchanged (no
  CR is added)
- {"shell": ["cmd", "arg", ...]}: run a command with the environment of the
  fake, and print its output as a `tool.execution_complete` event. The
  command is found on PATH, as a shell finds it (Windows itself would look
  in the folder of the fake's own Python first)
- {"sleep": seconds}
- {"wait_for": "<path>"}: wait until the file is there (at most 60 s), so a
  test decides when the stage goes on
- {"child_sleep": seconds}: start a child python that sleeps, and write its
  pid to `child.pid` (wait until the file is there)
- {"stderr": "text"}
- {"exit": code}: stop with this exit code
- {"policy_extra": "<path>", "list": "readonlyPaths" | "readwritePaths"}:
  add a path to the policy file (sandbox mode), as a Copilot that does not
  keep to Wocai's lists would
- {"policy_remove": true}: remove the policy file (sandbox mode)

The policy of FAKE_COPILOT_POLICY=prompt has no state. It reads only the
prompt file:

- A stage prompt (`# Stage ...`, wocai/copilot/stage.py `stage_prompt`):
  write `out.md` in the run folder that the prompt names, write the report
  to the file that its `wocai finish-stage` line names, run that command
  with `--outputs <run folder>\\out.md`, and give a final message. So a
  spec that runs an agent must declare the output `out.md` in the agent's
  output template: an Output shows only the file of its own name.
- An Assistant turn prompt (`# A turn of the Wocai Assistant`,
  wocai/assistant/prompt.py `turn_prompt`): when the user's message is
  "Add a stage <name> to <agent>", run `wocai add-node --type stage --agent
  <agent> --name <name>` and give a final message that says so. For each
  other message, give the final message `Hello from the fake Copilot.`
- Another prompt: write a message on stderr and exit 2.

`--version` alone prints `1.2.3` and exits 0 (the check of Settings).

`login --device-code` is the sign-in (SPEC §8, `_login`). It prints the
measured line "To authenticate, visit https://github.com/login/device and
enter code FAKE-C0DE", then "Waiting for authorization...", and waits. With
FAKE_COPILOT_LOGIN set, that file is a JSON object that changes it:

- "lines": the lines to print in place of the two (a test of a line that
  has no code, or an `http://` URL)
- "pid": add the pid of the fake to this file first, one line for each
  start, so a test counts the processes
- "close_output": close standard output and standard error after the
  lines, and go on (a program that closes its output and keeps running)
- "release": wait until this file is there (at most 600 s), then end
- "account": write `lastLoggedInUser` with this login to the `config.json`
  of `COPILOT_HOME` before the end
- "last": print this line before the end
- "exit": the exit code (default 0)

With no "release", the fake ends after the lines. With no
FAKE_COPILOT_LOGIN, it waits 600 s and exits 1.

It checks that `-p` is there and that the file that the `-p` text names
exists, and writes its argv to `argv.json` next to that file (in its cwd
when the check fails). So a stage's argv stays in the stage's folder of the
run, not in the agent's workspace. When `--share` is
in argv, it writes a short Markdown text to that file when it stops. When
`--sandbox` is in argv, it also writes `sandbox.json` there: the
`settings.json` and `config.json` of its `COPILOT_HOME`, and its
environment (`_record_sandbox`). In sandbox mode it acts as Copilot does
for the sandbox stops of Wocai (SPEC §5): it writes a policy file in
`COPILOT_HOME/session-state/<id>/policies/` with the lists of
`settings.json` and the paths that Copilot adds by itself (sandbox design
F1, F4), and each shell action gives a `tool.execution_complete` with a
`toolCallId` and `sandboxApplied: "true"`, after a
`tool.execution_start` with the same `toolCallId` (F20). The fake does not enforce
the policy: it proves Wocai's half only.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

VERSION = "1.2.3"
POINTER = re.compile(r"^Read the file (?P<path>.+) and do the job it describes\. Follow it exactly\.$")

POLICY_REPLY = "Hello from the fake Copilot."
"""The reply of the policy to a turn that asks for nothing that it knows."""
_RUN_FOLDER = re.compile(r"^- Run folder: (?P<path>.+)$", re.MULTILINE)
_REPORT_FILE = re.compile(r'wocai finish-stage .*--report "@(?P<path>[^"]+)"')
_ADD_STAGE = re.compile(r"^Add a stage (?P<name>[\w-]+) to (?:agent )?(?P<agent>[\w-]+)\.?$", re.IGNORECASE)
_USER_HEADING = "\n\n## The user's message\n\n"
_ATTACHED_HEADING = "\n\n## Attached files\n\n"


def _emit(obj: dict) -> None:
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def _finish(argv: list[str], code: int) -> None:
    if "--share" in argv:
        Path(argv[argv.index("--share") + 1]).write_text(
            "# Fake Copilot session\n\nThe fake Copilot ran.\n", encoding="utf-8"
        )
    sys.exit(code)


def _child_sleep(seconds: float) -> None:
    code = (
        "import os, pathlib, time; "
        "pathlib.Path('child.pid.tmp').write_text(str(os.getpid())); "
        "os.replace('child.pid.tmp', 'child.pid'); "
        f"time.sleep({seconds})"
    )
    subprocess.Popen([sys.executable, "-c", code])
    deadline = time.monotonic() + 15
    while not Path("child.pid").exists() and time.monotonic() < deadline:
        time.sleep(0.05)


def _next_actions(script: Path) -> list:
    """The actions of this start (see the module text)."""
    loaded = json.loads(script.read_text(encoding="utf-8"))
    if isinstance(loaded, list):
        return loaded
    runs = loaded["runs"]
    script.write_text(json.dumps({"runs": runs[1:]}), encoding="utf-8")
    return runs[0] if runs else []


def _final(text: str) -> dict:
    return {"emit": {"type": "result", "data": {"content": text}}}


def _stage_actions(prompt: str) -> list | None:
    """The actions of a stage, or None when the prompt does not name its
    run folder and its report file."""
    run_folder = _RUN_FOLDER.search(prompt)
    report = _REPORT_FILE.search(prompt)
    if run_folder is None or report is None:
        return None
    out = os.path.join(run_folder["path"].strip(), "out.md")
    return [
        {"emit": {"type": "assistant.message", "data": {"content": "I write out.md."}}},
        {"write": out, "text": "# Out\n\nDone.\n"},
        {"write": report["path"], "text": "Wrote out.md.\n"},
        {"shell": ["wocai", "finish-stage", "--outputs", out, "--report", "@" + report["path"]]},
        _final("The stage is done."),
    ]


def _turn_actions(prompt: str) -> list:
    """The actions of an Assistant turn: from the user's message only."""
    message = prompt.rpartition(_USER_HEADING)[2].rpartition(_ATTACHED_HEADING)[0].strip()
    add = _ADD_STAGE.match(message)
    if add is None:
        return [_final(POLICY_REPLY)]
    return [
        {"shell": ["wocai", "add-node", "--type", "stage", "--agent", add["agent"], "--name", add["name"]]},
        _final(f"Added the stage {add['name']} to the agent {add['agent']}."),
    ]


def policy_actions(prompt: str) -> list | None:
    """The actions that the policy decides for `prompt`, or None when the
    prompt is neither a stage nor an Assistant turn."""
    if prompt.startswith("# Stage "):
        return _stage_actions(prompt)
    if prompt.startswith("# A turn of the Wocai Assistant"):
        return _turn_actions(prompt)
    return None


def _actions(prompt_file: Path) -> list | None:
    """The actions of this start, from the mode (see the module text), or
    None when the fake cannot decide them. Only a script's actions get the
    placeholders filled: the policy writes its paths in full."""
    script = os.environ.get("FAKE_COPILOT_SCRIPT")
    if script:
        prompt_dir = prompt_file.parent
        return _fill(
            _next_actions(Path(script)),
            {
                "prompt_dir": str(prompt_dir),
                "run_dir": str(prompt_dir.parent),
                "stage": prompt_dir.name,
                "run_id": prompt_dir.parent.name,
            },
        )
    if os.environ.get("FAKE_COPILOT_POLICY") == "prompt":
        return policy_actions(prompt_file.read_text(encoding="utf-8"))
    return None


def _fill(value, names: dict[str, str]):
    """`value` with each `{name}` of `names` replaced, in every text."""
    if isinstance(value, str):
        for name, text in names.items():
            value = value.replace("{" + name + "}", text)
        return value
    if isinstance(value, list):
        return [_fill(item, names) for item in value]
    if isinstance(value, dict):
        return {key: _fill(item, names) for key, item in value.items()}
    return value


def _record_sandbox(path: Path) -> None:
    """What a sandboxed start got: the policy and the sign-in keys of its
    COPILOT_HOME, and its environment. The attempt folder goes at the end of
    the attempt, so a test reads them here. The fake does not enforce the
    policy: it proves Wocai's half only."""
    home = Path(os.environ["COPILOT_HOME"])

    def read(name: str):
        file = home / name
        return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else None

    path.write_text(
        json.dumps({"settings": read("settings.json"), "config": read("config.json"), "env": dict(os.environ)}),
        encoding="utf-8",
    )


_POLICY: Path | None = None
"""The policy file that the fake wrote, in sandbox mode."""


def _write_policy() -> None:
    """The policy file of a sandboxed session, as Copilot writes it (F1, F4):
    Wocai's lists, and the session files and the logs in COPILOT_HOME."""
    global _POLICY
    home = Path(os.environ["COPILOT_HOME"])
    settings = json.loads((home / "settings.json").read_text(encoding="utf-8"))
    filesystem = settings["sandbox"]["userPolicy"]["filesystem"]
    session = home / "session-state" / "0f0f0f0f-fake-fake-fake-0f0f0f0f0f0f"
    (session / "policies").mkdir(parents=True, exist_ok=True)
    _POLICY = session / "policies" / "fake0001.json"
    policy = {
        "version": "1.0.0",
        "network": {"egress": {"default": "deny"}, "ingress": {"default": "allow", "hostLoopback": "allow"}},
        "filesystem": {
            "readonlyPaths": [*filesystem["readonlyPaths"], str(session / "events.jsonl"), str(home / "logs")],
            "readwritePaths": [*filesystem["readwritePaths"], str(session / "files")],
            "deniedPaths": [],
            "clearPolicyOnExit": True,
        },
    }
    _POLICY.write_text(json.dumps(policy, indent=2), encoding="utf-8")


def _policy_extra(path: str, which: str) -> None:
    assert _POLICY is not None, "policy_extra needs --sandbox"
    policy = json.loads(_POLICY.read_text(encoding="utf-8"))
    policy["filesystem"][which].append(path)
    _POLICY.write_text(json.dumps(policy, indent=2), encoding="utf-8")


LOGIN_CODE = "FAKE-C0DE"
LOGIN_LINES = [
    f"To authenticate, visit https://github.com/login/device and enter code {LOGIN_CODE}",
    "Waiting for authorization...",
]


def _login() -> None:
    """`login --device-code`: the module docstring says what it does."""
    spec_file = os.environ.get("FAKE_COPILOT_LOGIN")
    spec = json.loads(Path(spec_file).read_text(encoding="utf-8")) if spec_file else {"release": None}
    if "pid" in spec:
        with open(spec["pid"], "a", encoding="utf-8") as pids:
            pids.write(f"{os.getpid()}\n")
    for line in spec.get("lines", LOGIN_LINES):
        print(line, flush=True)
    if spec.get("close_output"):
        sys.stdout.close()
        sys.stderr.close()
        os.close(1)
        os.close(2)
    release = spec.get("release", "")
    if release is None:
        time.sleep(600)
        sys.exit(1)
    if release:
        deadline = time.monotonic() + 600
        while not Path(release).exists() and time.monotonic() < deadline:
            time.sleep(0.05)
    if spec.get("account"):
        home = Path(os.environ["COPILOT_HOME"])
        home.mkdir(parents=True, exist_ok=True)
        user = {"host": "https://github.com", "login": spec["account"]}
        (home / "config.json").write_text(
            json.dumps({"loggedInUsers": [user], "lastLoggedInUser": user}), encoding="utf-8"
        )
    if spec.get("last"):
        print(spec["last"], flush=True)
    sys.exit(spec.get("exit", 0))


def main() -> None:
    argv = sys.argv[1:]
    if argv[:1] == ["--fake-script"]:
        # The script given in the command itself (`WOCAI_COPILOT_COMMAND`),
        # for a test that starts Wocai's code in a process of its own: the
        # short environment of sandbox mode does not pass FAKE_COPILOT_SCRIPT.
        os.environ["FAKE_COPILOT_SCRIPT"] = argv[1]
        argv = argv[2:]
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if argv == ["--version"]:
        print(VERSION)
        sys.exit(0)
    if argv == ["login", "--device-code"]:
        _login()
    if "-p" not in argv or argv.index("-p") + 1 >= len(argv):
        Path("argv.json").write_text(json.dumps(argv), encoding="utf-8")
        print("fake copilot: -p is missing", file=sys.stderr)
        _finish(argv, 2)
    match = POINTER.match(argv[argv.index("-p") + 1])
    if match is None or not Path(match["path"]).is_file():
        Path("argv.json").write_text(json.dumps(argv), encoding="utf-8")
        print("fake copilot: the -p text does not name an existing file", file=sys.stderr)
        _finish(argv, 2)
    prompt_file = Path(match["path"])
    (prompt_file.parent / "argv.json").write_text(json.dumps(argv), encoding="utf-8")
    sandboxed = "--sandbox" in argv
    if sandboxed:
        _record_sandbox(prompt_file.parent / "sandbox.json")
        _write_policy()
    actions = _actions(prompt_file)
    if actions is None:
        print(
            "fake copilot: set FAKE_COPILOT_SCRIPT, or FAKE_COPILOT_POLICY=prompt for a prompt that the policy knows",
            file=sys.stderr,
        )
        _finish(argv, 2)
    for action in actions:
        if "emit" in action:
            _emit(action["emit"])
        elif "write" in action:
            Path(action["write"]).write_text(action["text"], encoding="utf-8", newline="")
        elif "shell" in action:
            command = list(action["shell"])
            command[0] = shutil.which(command[0]) or command[0]
            call_id = f"call_fake_{time.monotonic_ns()}"
            if sandboxed:
                # As Copilot 1.0.107 does (F20): a start, and then a complete
                # with the same toolCallId that says the sandbox applied.
                _emit({
                    "type": "tool.execution_start",
                    "data": {
                        "toolCallId": call_id, "toolName": "powershell",
                        "arguments": {"command": " ".join(action["shell"])},
                        "shellToolInfo": {"possiblePaths": [], "hasWriteFileRedirection": False},
                    },
                })
            done = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8", env=os.environ.copy()
            )
            data: dict = {"toolName": "shell", "result": {"content": done.stdout + done.stderr}}
            if sandboxed:
                data["toolCallId"] = call_id
                data["toolTelemetry"] = {"properties": {"sandboxApplied": "true"}}
            _emit({"type": "tool.execution_complete", "data": data})
        elif "sleep" in action:
            time.sleep(action["sleep"])
        elif "wait_for" in action:
            deadline = time.monotonic() + 60
            while not Path(action["wait_for"]).exists() and time.monotonic() < deadline:
                time.sleep(0.05)
        elif "child_sleep" in action:
            _child_sleep(action["child_sleep"])
        elif "stderr" in action:
            print(action["stderr"], file=sys.stderr, flush=True)
        elif "exit" in action:
            _finish(argv, action["exit"])
        elif "policy_extra" in action:
            _policy_extra(action["policy_extra"], action.get("list", "readonlyPaths"))
        elif "policy_remove" in action:
            assert _POLICY is not None, "policy_remove needs --sandbox"
            _POLICY.unlink()
    _finish(argv, 0)


if __name__ == "__main__":
    main()
