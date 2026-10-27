"""The fake Copilot (copilot-local design §12): a program that stands in for
`copilot -p`, so that no test calls the real one.

It reads a JSON list of actions from the file in FAKE_COPILOT_SCRIPT and
does each one in order. The file can also hold `{"runs": [[...], [...]]}`:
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

`--version` alone prints `1.2.3` and exits 0 (the check of Settings).

It checks that `-p` is there and that the file that the `-p` text names
exists, and writes its argv to `argv.json` next to that file (in its cwd
when the check fails). So a stage's argv stays in the stage's folder of the
run, not in the agent's workspace. When `--share` is
in argv, it writes a short Markdown text to that file when it stops.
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


def main() -> None:
    argv = sys.argv[1:]
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if argv == ["--version"]:
        print(VERSION)
        sys.exit(0)
    if "-p" not in argv or argv.index("-p") + 1 >= len(argv):
        Path("argv.json").write_text(json.dumps(argv), encoding="utf-8")
        print("fake copilot: -p is missing", file=sys.stderr)
        _finish(argv, 2)
    match = POINTER.match(argv[argv.index("-p") + 1])
    if match is None or not Path(match["path"]).is_file():
        Path("argv.json").write_text(json.dumps(argv), encoding="utf-8")
        print("fake copilot: the -p text does not name an existing file", file=sys.stderr)
        _finish(argv, 2)
    prompt_dir = Path(match["path"]).parent
    (prompt_dir / "argv.json").write_text(json.dumps(argv), encoding="utf-8")
    actions = _fill(
        _next_actions(Path(os.environ["FAKE_COPILOT_SCRIPT"])),
        {
            "prompt_dir": str(prompt_dir),
            "run_dir": str(prompt_dir.parent),
            "stage": prompt_dir.name,
            "run_id": prompt_dir.parent.name,
        },
    )
    for action in actions:
        if "emit" in action:
            _emit(action["emit"])
        elif "write" in action:
            Path(action["write"]).write_text(action["text"], encoding="utf-8", newline="")
        elif "shell" in action:
            command = list(action["shell"])
            command[0] = shutil.which(command[0]) or command[0]
            done = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8", env=os.environ.copy()
            )
            _emit({
                "type": "tool.execution_complete",
                "data": {"toolName": "shell", "result": {"content": done.stdout + done.stderr}},
            })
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
    _finish(argv, 0)


if __name__ == "__main__":
    main()
