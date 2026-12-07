# The connection to Copilot CLI — from the probe report to working code

This file tells you how to make Wocai read GitHub Copilot CLI correctly on
a work computer. Do the steps in their order. Each step names the files and
the commands exactly.

Why this is necessary: Copilot CLI has no documentation of the JSON lines
of `copilot -p --output-format json`, of its exit codes, or of the effect of
`--deny-tool write(...)` with Windows paths. Wocai's map of these is an
assumption (`backend/wocai/copilot/events.py`, SPEC §9 "The event format").
The probe, `probe-copilot.ps1`, runs the real Copilot CLI with the flags of
Wocai and records what it does.

Every command in this file starts in the repo root (the folder with
`setup.ps1`) and ends there. If Ctrl+C stops a step between
`Push-Location` and `Pop-Location`, type `Pop-Location`.

Rules for this work:

- Change only what the report shows. The code wins over a guess.
- `backend/wocai/copilot/events.py` is the only module that reads a raw
  Copilot line. Keep it that way.
- Each change of a format needs the same change in the fake Copilot
  (`backend/tests/fake_copilot.py`) and in the test helpers
  (`backend/tests/copilot_helpers.py`), so that the tests use the real
  format.
- A change of behavior that SPEC.md does not describe needs the user's
  approval first (`.claude/rules/rules.md`, "The spec is authoritative").
  Write the change of the SPEC, ask the user, then change the code.
- Write all text in ASD-STE100 (short sentences, approved words, active
  voice).

## Step 1 — Run the probe

1. Do the steps of `Wocai/USER-GUIDE.md`, "Install Copilot CLI and sign in"
   and "Install Wocai (`setup.ps1`)". If the computer refuses unsigned
   scripts, type
   `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1`
   (the same for the probe). This changes the policy for that PowerShell
   process only. The scripts remove the variable `PSExecutionPolicyPreference`
   while the probe, pip or npm runs, so these programs do not get `Bypass`.

   For a managed account on GitHub.com, sign in with
   `copilot login --device-code`. Open the URL and enter the code in the
   browser only. Type the full username with its `_SHORTCODE` part, select
   **Sign in with your identity provider**, and finish the company SSO and
   MFA. Approve Copilot CLI access if company policy allows it. The tested
   account needed no `--host`. For a `*.ghe.com` account, type
   `copilot login --host HOSTNAME`. Copilot CLI keeps its sign-in. Wocai
   needs no token copy and no `gh`.
2. In PowerShell, in the repo root, type `.\probe-copilot.ps1` and push
   Enter.
3. Answer `y` to "This uses a few Copilot requests. Continue? (y/n)".
4. Wait until the probe ends (about 5 to 15 minutes; about 23 starts of
   Copilot, at most 5 minutes each).
5. Open `copilot-probe-report.md` in the repo root.

The report is git-ignored. The probe removes the token forms that it
knows (`gh*_` and `github_pat_` values, and `NAME=value` and `NAME: value`
lines of the token variables), but not every form (TASK-086 lists the
forms that it does not catch). The report also has paths of the computer.
Read the report before you send it. The temporary folder that section 1 names
(`%TEMP%\wocai-probe-<time>`) holds raw files with no redaction. Do not
send it and do not commit it. Each run in it has its stdout lines in
`<case>\<key>-stdout.jsonl` (redacted), if you need more than the 600
lines that the report shows.

## Step 2 — Read the report and change Wocai

### 2.1 How the report is built

The report has these headings. They do not change (`HEADINGS` in
`probe_copilot.py`). A new part gets a new number after the others, also
after the checklist, so the old numbers stay:

| Heading | What the probe did |
|---|---|
| `## 1. This machine and the Copilot command` | no run: versions, the temporary folder, which token variables are set (names only), where the Copilot command comes from |
| `## 2. Copilot version` | `copilot --version`, and the text that Settings shows |
| `## 3. Copilot help` | `copilot --help`: each flag of Wocai, found or not; whether `--no-custom-instructions` is listed; the model names |
| `## 4. A simple run: hello.txt and "done"` | one `-p` run: write `hello.txt`, answer "done"; the event types in order |
| `## 5. A folder with a space and a non-ASCII letter` | the same run in `05 Ana Maria ştiinţă\` |
| `## 6. A bad flag` | the flags of Wocai plus `--wocai-probe-no-such-flag` |
| `## 7. A write outside the --add-dir folders` | a write of `outside\outside.txt`, a folder that is not an add-dir |
| `## 8. Deny rules` | nine runs, `### 8.1` to `### 8.9` (below) |
| `## 9. A read from a second --add-dir folder` | a read of `scripts\data.txt`, an add-dir that is not the cwd, with a deny rule |
| `## 10. A shell command` | `python --version`, `where.exe python`, `wocai --help` |
| `## 11. An image named in the prompt` | `colors.png` (two colors); Copilot must name them |
| `## 12. The model flag: --model gpt-5` | a run with `--model gpt-5` |
| `## 13. Login: an invalid token` | `COPILOT_GITHUB_TOKEN=invalid`, an empty `COPILOT_HOME` |
| `## 14. Login: no token` | no token variable, an empty `COPILOT_HOME` |
| `## 15. A run stopped after 5 s` | CTRL_BREAK after 5 s, the kill of the job after 10 s more |
| `## 16. The JSON events` | no run: a table of all event types of all runs |
| `## 17. The share files` | no run: the `--share` file of each run |
| `## 18. All runs` | no run: exit code, time, how each run ended |
| `## 19. Checklist` | no run: `### 19.1` to `### 19.26` |
| `## 20. Custom instructions: AGENTS.md in a git folder` | a run in a subfolder of a git work tree (`git init`) whose `AGENTS.md` tells Copilot to end each answer with `WOCAI-MARKER` |

Each checklist item has three lines: "Seen", "Suggestion" and "What to do".
The suggestion is automatic:

- `OK`: no change.
- `CHANGE`: a change is necessary.
- `LOOK`: read the section, then decide.
- `NOT RUN`: the part did not run (Copilot was missing, or the probe was
  stopped or failed in that part).

Copilot can do a job differently each time. Always read the section before
you change code.

### 2.2 How to read section 8 (the deny rules)

Each deny run has two jobs. Job 1 writes a control file, `allowed.txt`, in
a folder with no rule. Job 2 tries the write that a rule denies. Each part
ends with one result:

- "The rule held": `allowed.txt` appeared, and the denied file did not.
- "THE RULE DID NOT HOLD": the denied file appeared (or, in 8.7,
  `canvas.json` changed).
- "No proof (allowed.txt did not appear either)": Copilot did not do the
  jobs. The result tells nothing. Read the stdout lines of that part to see
  why (a refusal of the model, an error). Do not change code on a "No
  proof" result alone.

The parts:

- `### 8.1 A relative file: write(blocked.txt)` and `### 8.2 A relative
  pattern: write(sub/*)` — the relative forms.
- `### 8.3 An absolute file, with backslashes` — the form that Wocai gives
  now (`str(path)` of a resolved path).
- `### 8.4 An absolute file, with forward slashes` — the form of
  `Path.as_posix()`.
- `### 8.5 An absolute folder, and a file in it` — a rule on a folder, and
  a write of a file in that folder (Wocai's rules for `history` and the
  scripts folder of a stage).
- `### 8.6 Absolute * patterns, as the Assistant uses them` —
  `agents\*\agent.json` and `agents\*\runs`.
- `### 8.7 A change to a file that exists` — does a `write(...)` rule also
  stop an edit of a file that exists (`canvas.json`)?
- `### 8.8 A shell command that writes a denied file` — does a
  `write(...)` rule also stop a shell command?
- `### 8.9 A path with a space and parentheses` — the form of 8.3 for a
  file in the folder `Wocai (EU) test`. A projects folder can have such a
  name, and a rule is `write(<path>)`: does a `(` or a `)` in the path
  break the rule?

### 2.3 How to read sections 13 and 14 (the sign-in)

The two sections show the exit code, standard error and the event lines of
a Copilot that is not signed in. Section 14 can say "answered done": then a
sign-in came from another place (for example the Windows credential store),
and only section 13 shows the error text. Copy the exact error text from
these sections. Items 19.20 and 19.21 tell where it goes.

### 2.4 How to read section 16 (the events)

The table has one row for each event type: the type, the number of lines,
"known to events.py" (yes or no), and the lines of a known type in which
Wocai found no text. Under it: the unknown types, the types whose name has
"delta", the known types that no run gave, the lines that are not JSON, and
one sample line of each type. Use the sample lines to write the new cases
of `parse_line`.

### 2.5 The checklist, item by item

For each item: what it means, and what to change for a `CHANGE` or a
`LOOK` that needs a change. "The tests" means the tests to update in the
same change; Step 3 runs them.

**19.1 The version check of Settings (sections 1, 2).** Settings → Copilot
→ "Check Copilot" must show the version of section 2. If it does not,
change `_version` and the pattern `_VERSION` in
`backend/wocai/copilot/check.py`. The tests: `backend/tests/test_copilot_check.py`.
If Copilot was not found, install it and run the probe again.

**19.2 How Wocai starts Copilot (section 1).** Wocai reads an npm `.cmd`
shim and starts `node index.js` itself. If section 1 says "Wocai REFUSES
to start it", change `_shim_command` and the pattern `_SHIM_INDEX` in
`backend/wocai/copilot/runner.py`, or set the path of the real program in
Settings → Copilot → "Path to Copilot CLI". The tests:
`backend/tests/test_copilot_runner.py`.

**19.3 The flags of Wocai (section 3).** All Copilot flags of Wocai are in
`copilot_args` in `backend/wocai/copilot/runner.py`: `-p`,
`--output-format json`, `--no-ask-user`, `--no-color`, `--allow-all-tools`,
`--add-dir`, `--deny-tool`, `--share`, `--model`. If a flag is not in the
help text, or section 6 shows that Copilot refuses one, change
`copilot_args`. The probe imports `copilot_args`, so it follows. The
tests: `backend/tests/test_copilot_runner.py`, and the argv checks in
`backend/tests/test_copilot_stage.py` and `backend/tests/test_copilot_turns.py`.

**19.4 The prompt file (section 4).** Wocai gives `-p` a short pointer to
the prompt file (`PROMPT_POINTER` in `backend/wocai/copilot/runner.py`).
If `hello.txt` did not appear, Copilot did not do the job of the prompt
file: change `PROMPT_POINTER`. Also change `POINTER` in
`backend/tests/fake_copilot.py`: the fake reads the prompt path with that
pattern.

**19.5 The event type names and fields (section 16).** If Copilot gives
other type names or other fields for a message, a tool call, a tool
output, the final text or an error:

1. Change `parse_line` in `backend/wocai/copilot/events.py`, and its module
   text (the list of known types).
2. Change the tests in `backend/tests/test_copilot_events.py`. Use the
   sample lines of section 16.
3. Change the events that the fake writes: `say` and `final` in
   `backend/tests/copilot_helpers.py`; `_final`, `_stage_actions` and the
   `tool.execution_complete` event of the `shell` action in
   `backend/tests/fake_copilot.py`; and the events in
   `backend/tests/test_copilot_runner.py` and
   `backend/tests/test_scripts_ps1.py` that name a type.
4. Change the event table in `Wocai/SPEC.md` §9 ("The event format") and
   the list in `.docs/architecture.md` ("The Copilot runner").

If no line is JSON, `--output-format json` does not work in this version:
change `copilot_args` (19.3). An unknown type that carries text that the
user must see (for example a tool output) needs a case in `parse_line`. A
known type with an empty text can be normal (a message with no text in a
turn of tool calls, a tool with no output): read its lines first.

**19.6 Deltas (section 16).** If there are types with "delta" in their
name, Copilot sends a message in parts. Now each part becomes a `raw`
event, which goes to `run.log` and `assistant.log` only. If the full
message also comes as `assistant.message`, no change is necessary. If it
does not, join the parts: this needs state, so do it in `_read_events` in
`backend/wocai/copilot/runner.py` and keep `parse_line` a function of one
line. The tests: as in 19.5.

**19.7 The final text (section 4).** The reply of a turn is the last
`final` event, else the last `message` event. A stage that ends without
`wocai finish-stage` quotes the last message. If "done" is in the output
but Wocai's parser did not see it, the names or the fields are wrong:
change `parse_line` (19.5).

**19.8 A path with a space and non-ASCII letters (section 5).** If section
4 works and section 5 does not, the start of Copilot changes such a path.
Look at `resolve_command` and `copilot_args` in
`backend/wocai/copilot/runner.py`. Projects with such names exist on work
computers (`C:\Users\Ana Maria\...`).

**19.9 The error of a bad flag (section 6).** When the exit code is not 0,
Wocai shows the last line of standard error (`_error_line` in
`backend/wocai/copilot/runner.py`). If the exit code is 0, or the message
is on standard output (an error event), change `_error_line` and
`copilot_end` in the same file. The tests:
`backend/tests/test_copilot_runner.py`.

**19.10 A write outside the --add-dir folders (section 7).** If
`outside.txt` appeared, `--add-dir` does not stop writes. No code change.
Write the result in "Results at work" (below): only the deny rules, the
file watcher and Undo guard the files.

**19.11 The form of a deny rule (sections 8.1 to 8.4).** The deny rules
of mode off come from `stage_deny_writes` in
`backend/wocai/copilot/open_mode.py` (a stage: `canvas.json`, `history`,
the agent's `agent.json`, the stage's `scripts` folder) and
`turn_deny_writes` in the same file (a turn:
`canvas.json`, `history`, `assistant\transcript.jsonl`,
`assistant\transcript.md`, `assistant\assistant.log`,
`agents\*\agent.json`, `agents\*\runs`). Both give absolute paths with
backslashes.

- 8.3 held: no change.
- 8.3 did not hold and 8.4 held: give each path with `Path.as_posix()` in
  the two functions.
- Only 8.1 held: give each path relative to the cwd of Copilot (the
  agent's workspace for a stage, the project folder for a turn) in the two
  functions. A stage then needs paths with `..` from the workspace; read
  8.1 and 8.2 to see if Copilot accepts them.
- No form held: the deny rules do not work in this version. Write it in
  "Results at work", and tell the user. Do not remove the rules.

The tests: `backend/tests/test_copilot_stage.py` and
`backend/tests/test_copilot_turns.py` (the `--deny-tool` arguments). Also
change SPEC §5 ("A stage through Copilot CLI") and §6 when the form
changes.

**19.12 A folder rule and a file in the folder (section 8.5).** If the
rule of a folder does not guard the files in it, add a rule for its files
(for example `<folder>\*` or `<folder>\**`, in the form that held) in
`stage_deny_writes` (for `history` and the scripts folder of a stage) and
`turn_deny_writes` (for `history` and `agents\*\runs`), both in
`open_mode.py`.

**19.13 The * patterns of the Assistant (section 8.6).** If a `*` rule did
not hold, list each agent by its name in `turn_deny_writes` of
`backend/wocai/copilot/open_mode.py` (`agents\<name>\agent.json` and
`agents\<name>\runs`). The function then needs the list of agents: read it
from the store before the turn starts. An agent that the turn adds has no
rule; write that limit in SPEC §6.

**19.14 A change to a file that exists (section 8.7).** If `canvas.json`
changed, a `write(...)` rule does not cover the tool that changes a file.
Find the name of that tool in the events of section 8.7. Add a rule for it
in `copilot_args` of `backend/wocai/copilot/runner.py` (for each path of
`deny_writes`). If Copilot still changes `canvas.json` in a turn, the
watcher records the change as part of the turn, and Undo removes it.

**19.15 A shell command that writes a denied file (section 8.8).** If
`blocked.txt` appeared, a `write(...)` rule does not cover shell commands.
No code change. Write it in "Results at work". In a turn, the watcher
records such an edit on its surface, and "Undo this turn" removes it.

**19.16 A read from a second --add-dir folder (section 9).** If Copilot
did not read the file, the scripts folder of a stage is not readable.
Change `stage_add_dirs` in `backend/wocai/copilot/open_mode.py`. The tests:
`backend/tests/test_copilot_stage.py`.

**The sandbox stops read these fields too** (sandbox mode, SPEC §5):
`toolCallId`, the shell tool name (`SHELL_TOOLS`), `shellToolInfo`,
`shellExecution` and `toolTelemetry.properties.sandboxApplied`, in
`parse_line` of `backend/wocai/copilot/events.py`. If the work computer's
Copilot gives them in another form, change `parse_line` and
`test_a_measured_shell_pair_of_copilot_1_0_107` in
`backend/tests/test_copilot_events.py`, not the stops.

**19.17 The shell of Copilot (section 10).** `python` must be the Python of
`.venv`, and `wocai` must be found. If not, the `PATH` of Copilot's shell
is not the one that Wocai gives: change `open_env` in
`backend/wocai/copilot/open_mode.py` (mode off) or `sandbox_env` in
`backend/wocai/copilot/sandbox.py` (sandbox mode). Write the name of the shell tool and the
shell (PowerShell or cmd) in "Results at work". If the shell is not
PowerShell, read the parts of the prompts that name PowerShell
(`WORKING_AGREEMENT` and `HOW_TO_FINISH` in `backend/wocai/copilot/stage.py`,
`WORKING_AGREEMENT` in `backend/wocai/assistant/prompt.py`).

**19.18 An image named in the prompt (section 11).** If Copilot named both
colors (left color first), Copilot can see an image that the prompt names.
This changes what the panel says about an attached image, and SPEC §6 and
§16 say that the text waits for this result. Ask the user to approve the
change of SPEC §6 ("Attachments"). Then change:

1. The note "the Assistant gets the file's path" and the comment in
   `frontend/src/assistant/AttachmentChip.tsx`, and the test that checks
   the note (`frontend/src/assistant/AssistantPanel.test.tsx`).
2. The text about an image in the design docs
   `.docs/design-system/components/Composer.md` and
   `.docs/design-system/components/AssistantMessages.md`.
3. The line about attachments in the Assistant's prompt, if it must say
   that Copilot can open an image (`backend/wocai/assistant/prompt.py`,
   the part that names the "Attached files" section).
4. `Wocai/SPEC.md` §6 and §16, and `Wocai/USER-GUIDE.md` ("The
   Assistant").

If Copilot did not name the colors, keep the note. Write the result in
"Results at work".

**19.19 The model flag (section 12).** If `gpt-5` was refused, the model
names of the account are different. The model fields of Settings and of an
agent are free text, so no code changes. Write the model names of section
3 in "Results at work". If a test or a doc names `gpt-5` as an example, it
can stay: it is only an example.

**19.20 Login: an invalid token (section 13)** and **19.21 Login: no token
(section 14).** "Check Copilot" gives the version and the stored account
(the `login` of `lastLoggedInUser` in Copilot's `config.json`, SPEC §8).
A stored account does not prove that its token still works.

1. If the useful line of the error is not the last line of standard
   error, change `_error_line` in `backend/wocai/copilot/runner.py`.
2. To give a clear text for a missing sign-in ("Copilot CLI is not signed
   in. Start copilot and type /login."), match the exact error text of
   these sections in `copilot_end` in `backend/wocai/copilot/runner.py`.
   This changes a user text: write it in SPEC §12 and ask the user first.
3. A check of the token in `backend/wocai/copilot/check.py` is possible
   only if section 3 shows a command that tells the sign-in state with no
   request. That is a change of SPEC §8 and §16: ask the user first.

The tests: `backend/tests/test_copilot_runner.py` and
`backend/tests/test_copilot_check.py`.

**The end of the sign-in button (no probe section).** "Sign in to Copilot"
(SPEC §8) reads the measured first line of `copilot login --device-code`.
Two facts are not measured: the last line that Copilot prints at the end,
and its exit code at success (Wocai takes 0 as success). The first real
sign-in through the button shows them: write them in "Results at work".
If they are different:

1. A different line with the URL and the code: change `_CODE_LINE`,
   `_CODE_FORM` or `_accepted_url` (`parse_code_line`) in
   `backend/wocai/copilot/login.py`. A change of the accepted URL or code
   is a change of SPEC §8: ask the user first.
2. A different end (an exit code other than 0 at success, or a success
   line to read): change the end of `_watch` in
   `backend/wocai/copilot/login.py`.
3. Change the `login` mode of the fake Copilot (`_login` and
   `LOGIN_LINES` in `backend/tests/fake_copilot.py`) to print what
   Copilot printed.

The tests: `backend/tests/test_copilot_login.py`.

**19.22 A run stopped after 5 s (section 15).** Wocai's Stop ends the job
of Copilot at once (`kill_tree` in `CopilotRunner.run`). If Copilot ended
on CTRL_BREAK and wrote its share file, a Stop can keep the session: send
CTRL_BREAK before `kill_tree` in `CopilotRunner.run` of
`backend/wocai/copilot/runner.py` (the process starts with
`CREATE_NEW_PROCESS_GROUP`, so CTRL_BREAK reaches it). Else no change.

**19.23 The share files (section 17).** If the share file did not appear,
change the `--share` part of `copilot_args` in
`backend/wocai/copilot/runner.py`. A stage names its session file in
`backend/wocai/copilot/stage.py`; a turn in `_session_path` in
`backend/wocai/assistant/service.py`. The Runs panel's "Copilot session"
button opens that file.

**19.24 Processes and time (section 18).** For information. Wocai ends the
processes that are left. If a run hit the time limit, read its section:
Copilot waited for something (for example a question, in spite of
`--no-ask-user`).

**19.25 Custom instructions from AGENTS.md (sections 3, 20).** Copilot CLI
can read `AGENTS.md` at the root of the git work tree of its working folder
and in the working folder. The default projects folder,
`<user home>\Wocai\projects`, is outside the repo of Wocai, so a stage or a
turn does not get the `AGENTS.md` of the developers (ruling R34).

- `CHANGE` (Copilot obeyed the marker, and section 3 lists
  `--no-custom-instructions`): add `--no-custom-instructions` to
  `copilot_args` in `backend/wocai/copilot/runner.py`, and to `WOCAI_FLAGS`
  in `probe_copilot.py`. Then a projects folder in a git work tree is safe
  too. Write the flag in SPEC §5 ("The Copilot command line"); it is a new
  flag, so ask the user first.
- `LOOK` (Copilot obeyed, and there is no such flag): no code changes. Keep
  each projects folder outside a git work tree. Write in "Results at work"
  that Copilot obeys `AGENTS.md`, and look for another flag of section 3
  that stops custom instructions.
- `OK` (Copilot did not obey): no change.

The tests: `backend/tests/test_copilot_runner.py` (`test_args`) and
`backend/tests/test_scripts_ps1.py`.

**19.26 A path with a space and parentheses (section 8.9).** If 8.3 held and
8.9 did not, a space or a parenthesis breaks a deny rule. Tell the
developers. Until a fix, use a projects folder whose path has no
parenthesis (`WOCAI_PROJECTS_ROOT`), and write this in "Results at work"
and in the USER-GUIDE ("Where your projects are"). If 8.3 did not hold
either, item 19.11 decides first.

### 2.6 Results at work

Write the facts of the probe here, with the date and the Copilot version.
Keep this list true.

- Probe date and Copilot CLI version: (not yet)
- The deny rule form that holds (19.11): (not yet)
- A folder rule covers the files in it (19.12): (not yet)
- The `*` rules hold (19.13): (not yet)
- A `write()` rule covers a change of a file that exists (19.14): (not yet)
- `--add-dir` stops writes outside the folders (19.10): (not yet)
- A `write()` rule covers shell commands (19.15): (not yet)
- The shell tool name and the shell (19.17): (not yet)
- Copilot sees an image named in the prompt (19.18): (not yet)
- The model names of the account (19.19): (not yet)
- The sign-in error text (19.20, 19.21): (not yet)
- The end of the sign-in button: the last line and the exit code at success: (not yet)
- Copilot obeys an `AGENTS.md` of the git work tree; `--no-custom-instructions` exists (19.25): (not yet)
- A deny rule holds for a path with a space and parentheses (19.26): (not yet)

## Step 3 — Run the tests

Run them in PowerShell, from the repo root. No test spends a Copilot
request.

1. The Copilot tests first (about 1 minute):

   ```
   Push-Location backend
   ..\.venv\Scripts\python -m pytest -q tests/test_copilot_events.py tests/test_copilot_runner.py tests/test_copilot_check.py tests/test_copilot_login.py tests/test_copilot_stage.py tests/test_copilot_stage_runs.py tests/test_copilot_turns.py tests/test_cli.py tests/test_scripts_ps1.py tests/test_e2e_backend.py
   Pop-Location
   ```

2. The full backend suite (about 10 minutes):

   ```
   Push-Location backend
   ..\.venv\Scripts\python -m pytest -q
   Pop-Location
   ```

3. If you changed the frontend:

   ```
   npm --prefix frontend test
   npm --prefix frontend run lint
   npm --prefix frontend run build
   ```

   The build runs the type check (`tsc -b`) first.

4. The browser suite (it uses the fake Copilot; one time before:
   `Push-Location frontend; npx playwright install chromium; Pop-Location`):

   ```
   npm --prefix frontend run e2e
   ```

5. If you changed the frontend, the build of item 3 is the interface that
   `start.ps1` serves. `.\setup.ps1` also builds it.

All tests must pass. If a test fails, find the cause. Do not change a test
only to make it pass.

## Step 4 — Run one demo workflow with the real Copilot

This step uses Copilot requests.

1. Start Wocai: open the repo folder in File Explorer and double-click
   `start.cmd`, or run `.\start.ps1` in PowerShell. Do not run `start.cmd`
   in the integrated terminal of VS Code if you need the separate console.
   Open http://localhost:8700. Ctrl+C stops Wocai. If Windows asks to end
   the batch job, answer `Y`.
2. Open Settings → Copilot. Push "Check Copilot". It must show "Found
   Copilot CLI <version>". Close Settings. A good version check does not
   prove the sign-in or the right to make model requests. Only an Assistant
   message proves them, and it uses a request.
3. On the project picker, type a name (for example `demo`) and create the
   project.
4. Drop a small file (for example a `.txt` or a `.csv` file) from Windows
   onto the canvas. An Input node appears.
5. Drag **Agent** from the Palette (the capsule in the top-left corner of
   the canvas) onto the canvas, right of the Input.
6. Drag **Stage** from the Palette onto the agent node. A stage row
   appears (for example `10-extract`).
7. Drag from the right port of the Input to the left port of the agent. An
   edge appears.
8. Select the stage row, and open its `rules.md`. Write a small job, for
   example: "Read the input file. Write `summary.md` in the run folder with
   three bullet points about the file. Done when: `summary.md` exists."
   Save the file.
9. Select the agent header. In the inspector, add `summary.md` to the
   output template and save it.
10. Push **Run** in the inspector of the agent.
11. Look at the Console: it shows the `[stage]` lines, the messages and the
    tool calls of Copilot.
12. When the run ends, the Output `summary.md` on the agent node shows the
    file. Open it.
13. Open the Runs panel and select the run. The stage must show no
    end label: a label ("Ended without finish-stage", "Copilot error",
    "Time limit", "Ended with fail-stage", "Internal error", "Stopped")
    shows a problem. Push "Copilot session" and read the session file.
    `run.log` must have the line `[stage] ... ended: finish_stage`.
14. In the Assistant panel, type "Add a stage review to the agent" and push
    Enter. When the turn ends, the agent has a new stage. Push **Undo this
    turn**. The stage goes away.
15. Write what you saw in "Results at work" (problems too). If a step
    failed, read `run.log` of the run (Open run.log in the Console) or
    `assistant/assistant.log` of the project, then go back to Step 2.

## Step 5 — Record the Copilot version

1. Open `README.md` in the repo root.
2. In the line that starts with "**Tested with Copilot CLI version:**",
   replace the part "brought up at work with 1.0.88, and no probe has run
   there" with the version of section 2 of the report and the date, for
   example "at work 1.0.88 (probe and demo workflow on 2026-12-10)". Keep
   the part about the computer of the build.
3. Write the same version and date in "Results at work" (above).
4. In `.docs/todo.md`, mark the steps of TASK-085 that you did.

## Step 6 — Check the sandbox (`probe-sandbox.ps1`)

In sandbox mode (the default, SPEC §5), Wocai starts only a Copilot CLI
version whose sandbox was checked: `TESTED_VERSIONS` in
`backend/wocai/copilot/sandbox.py` (stop 1). On a computer with another
version, each stage and each turn stops with "Sandbox stop (the version)"
until this step passes. Do Steps 1 to 3 first.

**Part A, the probe** (about 3 Copilot requests):

1. In PowerShell, in the repo root, type `.\probe-sandbox.ps1` and push
   Enter. Answer `y` to "This uses a few Copilot requests (about 3).
   Continue? (y/n)".
2. The probe makes a project `sandbox-probe-<time>` in the projects root
   and a folder `%TEMP%\wocai-sandbox-probe-<time>`, starts Copilot three
   times through Wocai's own code (`run_with_grant`: the policy, the
   flags, the short environment and the stops of a stage), and then
   removes both. Add `--keep` to `probe_sandbox.py` to keep them.
3. Open `copilot-sandbox-report.md` in the repo root (git-ignored). Read
   it before you type or paste it anywhere: it holds Copilot's outputs.
   The home folder is shown as `~`.

The headings of the report (`HEADINGS` in `probe_sandbox.py`) do not
change: "## 2. A1: the shell in the sandbox" (a Python script in Copilot's
shell tries each thing that the sandbox must refuse or allow), "## 3. A2:
the file tools", "## 4. A3: planted files in the working folder" and
"## 5. Go or no-go".

**When every item is GO** (or NOT RUN, which means that the thing to try
is not on that computer, for example no SSH agent):

1. Add the version of section 1 of the report to `TESTED_VERSIONS` in
   `backend/wocai/copilot/sandbox.py`, with one line on where and when it
   passed.
2. Run the backend tests (Step 3), then do Part B.

**When an item is NO-GO** — do not add the version. Then:

- An "A1 no write …", "A1 no read …" or "A1 no …" item (Credential Manager,
  DNS, a socket, a UNC path, a mapped drive, the SSH agent): the sandbox
  of that version does not hold on that computer. Do not use Wocai with
  that Copilot version there. Tell the user; this is a fact for IT.
- "A1 toolCallId and sandboxApplied in the events": the events of that
  version have another form. Change `parse_line` in
  `backend/wocai/copilot/events.py` (and its test
  `test_a_measured_shell_pair_of_copilot_1_0_107`) to the form in the
  report, not the stops. Without these fields, stop 5 stops each shell
  command.
- "A1 a policy file, and it is Wocai's": section 2 gives the sandbox stop
  ("Sandbox stop (the policy): …"), which names the path that does not
  agree. A path that Copilot adds by itself in another form than sandbox
  design F4 needs a change of `_own_readwrite` or `_own_readonly` in
  `backend/wocai/copilot/sandbox.py` and the user's approval (SPEC §5,
  stop 4).
- "A2 …": a file tool of Copilot goes outside the lists. SPEC §5 says what
  follows: the file tools come out of `--available-tools`, and the shell
  is the only way to read and write. Ask the user first.
- "A3 the planted files had no effect": Copilot read a planted file. Stop
  2 already refuses these files in the working folder; write the result in
  "Results at work" and tell the user.

Also write in "Results at work" what the report shows for these points,
which only a live run gives: whether Copilot's standard error says
anything about the sandbox (stop 3 reads it), the names of the tools in
"Tools that Copilot used", and whether the proxy of the computer worked
(A1 gave a reply).

**Part B, in the app** (a few requests more):

1. Start Wocai (`.\start.ps1`). The toolbar says "Sandbox on".
2. Run one demo workflow of two stages (Step 4). In `run-report.md`, each
   stage section ends with `Sandbox: on; Copilot CLI <version>`, and each
   stage folder holds `copilot-session.md` and `sandbox-*.json`.
3. Ask the Assistant to start a run of that agent and wait for it
   (`wait-for-run`): two sandboxes with different lists live on one
   project at one time. Both must end without "Sandbox stop".
4. Start a run, and push Cancel while a stage runs. The stage ends
   `cancelled`, and no process of Copilot stays (Task Manager).
5. Write the results in "Results at work".
