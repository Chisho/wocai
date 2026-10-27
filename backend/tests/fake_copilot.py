"""The fake Copilot (copilot-local design §12): a program that stands in for
`copilot -p`, so that no test calls the real one.

It reads a JSON list of actions from the file in FAKE_COPILOT_SCRIPT and
does each one in order:

- {"emit": {...}}: print one JSON line (the format of wocai/copilot/events.py)
- {"write": "<path>", "text": "..."}: write a file
- {"shell": ["cmd", "arg", ...]}: run a command with the environment of the
  fake, and print its output as a `tool.execution_complete` event
- {"sleep": seconds}
- {"child_sleep": seconds}: start a child python that sleeps, and write its
  pid to `child.pid` (wait until the file is there)
- {"stderr": "text"}
- {"exit": code}: stop with this exit code

It writes its argv to `argv.json` in its cwd, and it checks that `-p` is
there and that the file that the `-p` text names exists. When `--share` is
in argv, it writes a short Markdown text to that file when it stops.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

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


def main() -> None:
    argv = sys.argv[1:]
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    Path("argv.json").write_text(json.dumps(argv), encoding="utf-8")
    if "-p" not in argv or argv.index("-p") + 1 >= len(argv):
        print("fake copilot: -p is missing", file=sys.stderr)
        _finish(argv, 2)
    match = POINTER.match(argv[argv.index("-p") + 1])
    if match is None or not Path(match["path"]).is_file():
        print("fake copilot: the -p text does not name an existing file", file=sys.stderr)
        _finish(argv, 2)
    actions = json.loads(Path(os.environ["FAKE_COPILOT_SCRIPT"]).read_text(encoding="utf-8"))
    for action in actions:
        if "emit" in action:
            _emit(action["emit"])
        elif "write" in action:
            Path(action["write"]).write_text(action["text"], encoding="utf-8")
        elif "shell" in action:
            done = subprocess.run(
                action["shell"], capture_output=True, text=True, encoding="utf-8", env=os.environ.copy()
            )
            _emit({
                "type": "tool.execution_complete",
                "data": {"toolName": "shell", "result": {"content": done.stdout + done.stderr}},
            })
        elif "sleep" in action:
            time.sleep(action["sleep"])
        elif "child_sleep" in action:
            _child_sleep(action["child_sleep"])
        elif "stderr" in action:
            print(action["stderr"], file=sys.stderr, flush=True)
        elif "exit" in action:
            _finish(argv, action["exit"])
    _finish(argv, 0)


if __name__ == "__main__":
    main()
