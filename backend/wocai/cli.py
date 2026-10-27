"""The `wocai` command: how Copilot changes a Wocai project (copilot-local
design §7).

Each call sends one HTTP request to the running app, with the token that the
app made for the stage attempt or the Assistant turn. The tools come from the
app, so a new tool needs no change here: `wocai <tool-name>` has one option
for each parameter in the JSON schema of the tool.

This module uses the Python standard library only, and it never uses the
proxy of the environment: the app is on this computer.

`WOCAI_URL` is the base address of the app, without `/api` (for example
`http://127.0.0.1:8700`). A file that the command reads can have a byte order
mark (PowerShell 5.1 writes one with `-Encoding UTF8`): the command ignores it.

Exit codes: 0 the tool did its work; 1 the tool said no; 2 a usage error;
3 the app cannot be reached, or it refused the call (for example a token that
has ended).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Callable

URL_VARIABLE = "WOCAI_URL"
TOKEN_VARIABLE = "WOCAI_TOKEN"
TOKEN_HEADER = "X-Wocai-Token"  # Keep equal to TOKEN_HEADER in wocai/api/copilot.py: this module must not import FastAPI.
LIST_TIMEOUT_S = 30
# A call has no time limit here: the stage or the turn that runs this command
# has one, and it ends the command.

SCALAR_TYPES = ("string", "integer", "number", "boolean")

MAIN_HELP = """\
usage: wocai tools
       wocai help <tool>
       wocai <tool> [--option value ...] [--args-file file.json]

Change a Wocai project. Wocai starts this command with WOCAI_URL (the base
address of the app, without /api, for example http://127.0.0.1:8700) and
WOCAI_TOKEN in the environment.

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
    answer = _app("POST", "/api/copilot/call", {"name": spec["name"], "arguments": merged}, None)
    print(answer["content"])
    return 0 if answer["ok"] else 1


def _command_name(tool_name: str) -> str:
    return tool_name.replace("_", "-")


def _option(parameter: str) -> str:
    return "--" + parameter.replace("_", "-")


def _first_line(text: str) -> str:
    lines = text.strip().splitlines()
    return lines[0] if lines else ""


def _fetch_specs() -> list[dict]:
    return _app("GET", "/api/copilot/tools", None, LIST_TIMEOUT_S)


def _find_spec(command: str) -> dict:
    specs = _fetch_specs()
    wanted = _command_name(command)
    for spec in specs:
        if _command_name(spec["name"]) == wanted:
            return spec
    names = ", ".join(_command_name(spec["name"]) for spec in specs)
    raise Failure(2, f"There is no command named {command}. The commands are: {names}.")


# The app

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _app(method: str, path: str, body: dict | None, timeout: float | None) -> Any:
    url = os.environ.get(URL_VARIABLE, "")
    token = os.environ.get(TOKEN_VARIABLE, "")
    for name, value in ((URL_VARIABLE, url), (TOKEN_VARIABLE, token)):
        if not value:
            raise Failure(
                3,
                f"{name} is not set. Run wocai only in a session that Wocai started.",
            )
    request = urllib.request.Request(
        url.rstrip("/") + path,
        data=None if body is None else json.dumps(body).encode("utf-8"),
        method=method,
        headers={TOKEN_HEADER: token, "Content-Type": "application/json"},
    )
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise Failure(3, _refusal(error)) from None
    except (urllib.error.URLError, OSError) as error:
        reason = getattr(error, "reason", error)
        raise Failure(3, f"Wocai cannot be reached at {url}: {reason}") from None
    except ValueError:
        raise Failure(3, f"The answer of {url} is not JSON. Is this the Wocai app?") from None


def _refusal(error: urllib.error.HTTPError) -> str:
    """The message of the app for a refused request."""
    try:
        body = json.loads(error.read().decode("utf-8"))
        return body["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return f"The app refused the request (HTTP {error.code})."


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
