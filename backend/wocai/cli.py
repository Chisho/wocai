"""The `wocai` command: how Copilot changes a Wocai project (copilot-local
design §7, sandbox design §5.1).

The command reaches the app through files, not the network. Wocai makes one
folder for each stage attempt and each Assistant turn, and gives its
`calls` folder in `WOCAI_CALLS`. The app writes `calls\\tools.json` (the
tools of the attempt) before Copilot starts. A call writes
`calls\\<id>.request.json` (a temporary name, then a rename), where `<id>`
is 128 random bits in hex, and waits for `calls\\<id>.response.json`. The
folder names the attempt, so the author of each call; there is no token.
The tools come from the app, so a new tool needs no change here:
`wocai <tool-name>` has one option for each parameter in the JSON schema of
the tool.

This module uses the Python standard library only. The names of the files
are also in `wocai/store/attempts.py`, and the shape of a request and an
answer in `wocai/copilot/exchange.py`: keep them equal (this module must not
import them).

A file that the command reads can have a byte order mark (PowerShell 5.1
writes one with `-Encoding UTF8`): the command ignores it.

Exit codes: 0 the tool did its work; 1 the tool said no; 2 a usage error;
3 the app cannot be reached, or it refused the call (for example a call of
a stage or turn that has ended).
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Any, Callable

CALLS_VARIABLE = "WOCAI_CALLS"  # Keep equal to CALLS_VARIABLE in wocai/copilot/runner.py.
TOOLS_FILE = "tools.json"  # Keep equal to TOOLS_FILE in wocai/store/attempts.py.
REQUEST_SUFFIX = ".request.json"  # Keep equal to REQUEST_SUFFIX in wocai/store/attempts.py.
RESPONSE_SUFFIX = ".response.json"  # Keep equal to RESPONSE_SUFFIX in wocai/store/attempts.py.
CALL_ID_BYTES = 16
"""128 random bits, so the id is 32 hex characters. Keep equal to CALL_ID in
wocai/store/attempts.py."""
TEMP_SUFFIX = ".request.tmp"
"""The name of a request while it is written: the app takes only a
`.request.json` name."""
POLL_S = 0.05
RENAME_TRIES = 40
"""The tries of the rename of a request, 50 ms apart (about 2 s): another
program (a virus scanner) can hold the new file for a moment."""
# A call has no time limit here: the stage or the turn that runs this command
# has one, and it ends the command.
ENDED = (
    "The stage or turn that started this command has ended (its calls folder is gone). "
    "Run wocai only in a session that Wocai started."
)

SCALAR_TYPES = ("string", "integer", "number", "boolean")

MAIN_HELP = """\
usage: wocai tools
       wocai help <tool>
       wocai <tool> [--option value ...] [--args-file file.json]

Change a Wocai project. Wocai starts this command with WOCAI_CALLS in the
environment: the folder through which the command and the app exchange
calls, one folder for each stage attempt and each Assistant turn.

  wocai tools            list the tools you may use
  wocai help <tool>      show the description and the options of one tool
  wocai <tool> ...       run a tool; a tool name uses dashes (finish-stage)

A value that starts with @ is the name of a UTF-8 file to read the value
from: --report @report.md. Use this for long text.
Give a JSON value (an object or a list) from a file too: --position @pos.json.
PowerShell 5.1 removes the double quotes inside an argument that it passes to
a program, so JSON on the command line does not work there.
To give a value that starts with -, write --option=value.

Exit codes: 0 done; 1 the tool said no (read the message); 2 wrong usage;
3 the app cannot be reached, or it refused the call.
"""


class Failure(Exception):
    """An end of the command with a message on stderr and an exit code."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        # The Windows console and a pipe do not use UTF-8 by default.
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    arguments = sys.argv[1:] if argv is None else argv
    try:
        return _run(arguments)
    except Failure as failure:
        print(f"wocai: {failure.message}", file=sys.stderr)
        return failure.code


def _run(arguments: list[str]) -> int:
    if not arguments or arguments[0] in ("-h", "--help"):
        print(MAIN_HELP, end="")
        return 0
    command, rest = arguments[0], arguments[1:]
    if command == "tools":
        for spec in _fetch_specs():
            print(f"{_command_name(spec['name'])}  {_first_line(spec['description'])}")
        return 0
    if command == "help":
        if len(rest) != 1:
            raise Failure(2, "Use: wocai help <tool>")
        print(_parser_for(_find_spec(rest[0])).format_help(), end="")
        return 0
    spec = _find_spec(command)
    parser = _parser_for(spec)
    given = {key: value for key, value in vars(parser.parse_args(rest)).items() if value is not None}
    file_arguments = given.pop("args_file", {})
    merged = {**file_arguments, **given}
    missing = [name for name in spec["parameters"].get("required", []) if name not in merged]
    if missing:
        parser.error("these options are required: " + ", ".join(_option(name) for name in missing))
    answer = _call({"name": spec["name"], "arguments": merged})
    print(answer["content"])
    return 0 if answer["ok"] else 1


def _command_name(tool_name: str) -> str:
    return tool_name.replace("_", "-")


def _option(parameter: str) -> str:
    return "--" + parameter.replace("_", "-")


def _first_line(text: str) -> str:
    lines = text.strip().splitlines()
    return lines[0] if lines else ""


def _find_spec(command: str) -> dict:
    specs = _fetch_specs()
    wanted = _command_name(command)
    for spec in specs:
        if _command_name(spec["name"]) == wanted:
            return spec
    names = ", ".join(_command_name(spec["name"]) for spec in specs)
    raise Failure(2, f"There is no command named {command}. The commands are: {names}.")


# The exchange with the app


def _calls_folder() -> Path:
    value = os.environ.get(CALLS_VARIABLE, "")
    if not value:
        raise Failure(3, f"{CALLS_VARIABLE} is not set. Run wocai only in a session that Wocai started.")
    folder = Path(value)
    if not folder.is_dir():
        raise Failure(3, ENDED)
    return folder


def _fetch_specs() -> list[dict]:
    folder = _calls_folder()
    try:
        with open(folder / TOOLS_FILE, encoding="utf-8") as handle:
            specs = json.load(handle)
    except FileNotFoundError:
        missing = f"The tools of this session are missing ({TOOLS_FILE})."
        raise Failure(3, ENDED if not folder.is_dir() else missing) from None
    except (OSError, ValueError) as error:
        raise Failure(3, f"The tools of this session cannot be read: {error}") from None
    if not isinstance(specs, list) or not all(_good_spec(spec) for spec in specs):
        raise Failure(3, f"The tools of this session cannot be read: {TOOLS_FILE} does not have the right shape.")
    return specs


def _good_spec(spec: Any) -> bool:
    """One entry of tools.json as the app writes it: a name, a description
    and a JSON schema whose properties are objects."""
    if not isinstance(spec, dict):
        return False
    name, description, parameters = spec.get("name"), spec.get("description"), spec.get("parameters")
    if not isinstance(name, str) or not isinstance(description, str) or not isinstance(parameters, dict):
        return False
    properties = parameters.get("properties", {})
    required = parameters.get("required", [])
    return (
        isinstance(properties, dict)
        and all(isinstance(definition, dict) for definition in properties.values())
        and isinstance(required, list)
        and all(isinstance(item, str) for item in required)
    )


def _rename_request(temporary: Path, request: Path) -> None:
    """Rename the written request to its final name, so the app sees it
    whole. A refused rename is tried again for about 2 s."""
    for attempt in range(1, RENAME_TRIES + 1):
        try:
            os.rename(temporary, request)
            return
        except PermissionError:
            if attempt == RENAME_TRIES:
                raise
            time.sleep(POLL_S)


def _call(body: dict) -> dict:
    """Write one request and wait for its answer."""
    folder = _calls_folder()
    call_id = secrets.token_hex(CALL_ID_BYTES)
    temporary = folder / (call_id + TEMP_SUFFIX)
    response = folder / (call_id + RESPONSE_SUFFIX)
    try:
        with open(temporary, "x", encoding="utf-8") as handle:
            json.dump(body, handle)
        _rename_request(temporary, folder / (call_id + REQUEST_SUFFIX))
    except OSError as error:
        raise Failure(3, ENDED if not folder.is_dir() else f"The request cannot be written: {error}") from None
    while True:
        try:
            with open(response, "rb") as handle:
                data = handle.read()
            break
        except FileNotFoundError:
            if not folder.is_dir():
                raise Failure(3, ENDED) from None
        except PermissionError:
            pass  # another program (a virus scanner) holds the new file for a moment
        time.sleep(POLL_S)
    try:
        os.remove(response)
    except OSError:
        pass  # the folder goes at the end of the attempt
    try:
        answer = json.loads(data.decode("utf-8"))
        outcome, content = answer["outcome"], answer["content"]
    except (ValueError, KeyError, TypeError):
        raise Failure(3, "The answer of Wocai cannot be read.") from None
    if outcome not in ("done", "said_no", "refused") or not isinstance(content, str):
        raise Failure(3, "The answer of Wocai cannot be read.")
    if outcome == "refused":
        raise Failure(3, str(content))
    return {"ok": outcome == "done", "content": content}


# The options of one tool


def _parser_for(spec: dict) -> argparse.ArgumentParser:
    schema = spec["parameters"]
    parser = argparse.ArgumentParser(
        prog=f"wocai {_command_name(spec['name'])}",
        description=spec["description"],
        epilog="A value that starts with @ is read from that UTF-8 file. "
        "Give a JSON value from a file: --position @pos.json "
        "(PowerShell 5.1 removes the double quotes inside an argument). "
        "To give a value that starts with -, write --option=value.",
        allow_abbrev=False,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    required = schema.get("required", [])
    for name, definition in schema.get("properties", {}).items():
        _add_option(parser, name, definition, name in required)
    parser.add_argument(
        "--args-file",
        dest="args_file",
        type=_json_file,
        default=None,
        metavar="FILE",
        help="a JSON file with all the arguments; an option on the command line wins",
    )
    return parser


def _plain_type(kind: Any) -> Any:
    """The type of an option. A list of one type and "null" (a value that
    may be cleared) is that one type: a null is given with --args-file."""
    if isinstance(kind, list):
        named = [item for item in kind if item != "null"]
        return named[0] if len(named) == 1 else None
    return kind


def _add_option(parser: argparse.ArgumentParser, name: str, definition: dict, required: bool) -> None:
    kind = _plain_type(definition.get("type"))
    options: dict[str, Any] = {"dest": name, "default": None}
    if kind in SCALAR_TYPES:
        options.update(type=_CONVERTERS[kind], metavar=kind.upper())
    elif kind == "array" and definition.get("items", {}).get("type") in SCALAR_TYPES:
        item = definition["items"]["type"]
        options.update(action="append", type=_CONVERTERS[item], metavar=item.upper())
    else:
        options.update(type=_json_text, metavar="JSON")
    help_text = (definition.get("description") or "").replace("%", "%%")
    if options.get("action") == "append":
        help_text += " Repeat the option for more values."
    if required:
        help_text += " (required)"
    parser.add_argument(_option(name), help=help_text.strip(), **options)


def _text(value: str) -> str:
    return _read_file(value[1:]) if value.startswith("@") else value


def _read_file(name: str) -> str:
    try:
        with open(name, encoding="utf-8-sig") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as error:
        raise argparse.ArgumentTypeError(f"cannot read the file {name}: {error}") from None


def _integer(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a whole number") from None


def _number(value: str) -> float:
    try:
        return float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number") from None


def _boolean(value: str) -> bool:
    lowered = value.lower()
    if lowered in ("true", "yes", "1"):
        return True
    if lowered in ("false", "no", "0"):
        return False
    raise argparse.ArgumentTypeError(f"{value!r} is not true or false")


def _json_text(value: str) -> Any:
    try:
        return json.loads(_text(value))
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"this is not valid JSON: {error}") from None


def _json_file(name: str) -> dict:
    value = _json_text("@" + name)
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError(f"the file {name} must hold a JSON object")
    return value


_CONVERTERS: dict[str, Callable[[str], Any]] = {
    "string": _text,
    "integer": _integer,
    "number": _number,
    "boolean": _boolean,
}


if __name__ == "__main__":
    sys.exit(main())
