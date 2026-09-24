# TASK-047 — SPEC §11 security audit of Wocai after Phase 5

Date: 2026-09-18. Reviewer: security-expert (read-only). Scope: the ten
surfaces in `task-8-brief.md` Step 1. Method: code read with file:line
evidence, and probes run in the dev container with `pytest` against a
`tmp_path` only. The repository's `config/zai.key`, `config/models.json` and
`projects/` were not opened and not touched. No git command was run (there
is no repository). The probe files live in the session scratchpad, not in
the repo; each probe is described inline so the backend-developer can lift
it into `backend/tests/`.

Threat model applied (SPEC §11, §16; `.docs/architecture.md` "Trust
boundaries"): one trusted local user; localhost; scripts run as the
container's non-root user and are NOT isolated (known, §16). Reported: what
widens that. Not reported as new: what SPEC §11 already accepts.

## Counts

| Severity | Count |
|---|---|
| Critical | 0 |
| Important | 3 (I-1, I-2, I-3) |
| Minor | 8 (M-1 to M-8) |
| Note (accepted / §16 / sound) | 13 (N-1 to N-13) |

The earlier per-task reports (Tasks 1, 2, 4, 5, 6) were read. Their accepted
notes are not repeated unless this audit disagrees; where it disagrees, it
says so (M-1 on Task 4 L1, M-6 on the Task 1 chown note).

---

## Findings by severity

### Important

#### I-1 — No Host or Origin check: DNS rebinding makes any website a same-origin API client, and simple-request CSRF can start runs

**Surface:** item 8 (WebSocket) and the HTTP API generally.
**Evidence:** `backend/wocai/main.py:189-200` — the app is built with no
middleware at all; `backend/wocai/api/ws.py:30-35` — `/ws` validates
`project` and accepts, never looks at `Origin`; grep of `backend/wocai/` for
`Origin`, `CORS`, `TrustedHost`, `Host` finds nothing. Probe (container,
`TestClient`):

```python
evil = {"Origin": "https://evil.example", "Host": "evil.example"}
client.post("/api/projects", json={"name": "csrf"}, headers=evil)   # -> 200
client.post("/api/projects/csrf/agents/nope/runs", headers=evil)    # -> 404 (not 403: no gate)
client.websocket_connect("/ws?project=csrf", headers=evil)          # accepted
```

**Impact.** Three chains, all from a web page the user has open in another
tab, with the app on `127.0.0.1:8700` as the compose file binds it:

1. *DNS rebinding* (the attacker's hostname re-resolves to 127.0.0.1 after
   a short TTL): the page's JavaScript is now same-origin by name and the
   server does not check `Host`. It can read every route (`GET
   /projects/{p}/file`, `/config/memory`, `/config/models`) and call every
   mutating one. The key-leak chain: `PATCH /api/config/models/{label}`
   with `base_url: "https://attacker/v1"` (no key field sent, so the stored
   key is kept — `api/config.py:97-103`), then `POST
   /api/config/models/{label}/test`. `models/openai_compat.py:74-80` then
   sends `Authorization: Bearer <real key>` to the attacker's host. That is
   the one path this audit found by which a configured key leaves the
   machine without an action of the user.
2. *Cross-site simple requests* (no rebinding needed): an HTML form POST is
   never preflighted. `POST .../agents/{a}/runs`, `.../resume`,
   `.../cancel`, `POST /projects` and the multipart `POST
   /projects/{p}/files` all accept a bodiless or form-encoded request, so a
   page can start runs (spend tokens) or drop files into a project whose id
   it guesses. Responses stay opaque; the side effects do not.
3. *WebSocket read*: browsers apply no same-origin rule to WebSocket
   connects. Any page can open `/ws?project=<id>` and receive the live
   `canvas.changed` (full project view and paths), `assistant.changed`
   (the chat text of the user and the replies of the Assistant) and
   `history.changed` frames.

**Ruling proposal: in phase.**
- Add `starlette.middleware.trustedhost.TrustedHostMiddleware` with
  `allowed_hosts=["localhost", "127.0.0.1", "[::1]"]` (it compares the host
  without the port). This closes chain 1. Provide `WOCAI_ALLOWED_HOSTS` (a
  comma list) for the compose comment "change the left side to 0.0.0.0"
  case, and say so in that comment.
- A small middleware for chains 2 and 3: when an `Origin` header is
  present and is not `http(s)://localhost[:port]`, `127.0.0.1` or `[::1]`,
  refuse state-changing methods (`POST`, `PUT`, `PATCH`, `DELETE`) with 403
  and refuse the `/ws` upgrade (close 1008 before accept, beside the
  existing `validate_project_id`). Requests with no `Origin` (curl, the
  healthcheck at `Dockerfile:59-60`) pass. The Vite dev origin
  (`http://localhost:5173`) and the e2e origin (`localhost:5174`) pass by
  the loopback rule.
- Tests: the three probe lines above, expecting 400/403 and a refused
  socket; and a positive test with `Origin: http://localhost:5173`.

#### I-2 — The group kill never fires once the script has exited: an orphaned child that holds the pipes survives, burns the whole timeout, and the tool result says "killed after the time limit"

**Surface:** item 2, `runtime/executor.py`.
**Evidence:** `executor.py:289` — `_kill_group` starts with `if
proc.returncode is not None: return`. Two facts make that guard wrong:
(a) the asyncio subprocess transport resolves `proc.wait()` only when the
process has exited AND every pipe has hit EOF, so a child that inherited
stdout keeps `await proc.wait()` (`executor.py:187`) pending until the
timeout even though the script itself exited at once; (b) by then
`_process_exited` has already set `returncode`, so both `_kill_group` calls
(`executor.py:191`, `:200`) return without a signal. The docstring at
`:282-287` promises the opposite ("must leave no survivor").

Probe (container, uid 1000), script:

```python
import os, subprocess, sys
print(os.getpid(), flush=True)
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])  # inherits stdout
sys.exit(0)
```

`ScriptExecutor().run(..., limits=ScriptLimits(timeout_s=5, memory_cap_mb=0,
output_cap_bytes=65536))` returned after **10.0 s** (timeout 5 + drain 5)
with `exit_code=None, timed_out=True, killed=True`; `/proc` then showed the
grandchild `(pid 8, state S, ppid 1)` alive in the process group of the
script. With `_kill_group` patched to always signal the group (the
`returncode` test kept only around the `_settled` waits), the same run
returned after 5.0 s and the grandchild was dead (a zombie under PID 1 —
see M-6 on `init`). A process group outlives its reaped leader (the kernel
keeps the pgid allocated while any member lives), so `os.killpg(proc.pid,
...)` is correct after the exit.

**Impact.** Within the v1 model this is not an escape (a script could
`setsid` on purpose, N-3), but it is the ordinary accident: an
agent-written script that starts a helper with `Popen` and returns leaves
that helper alive in the container after the tool result says it was
killed; every such call costs the full `script_timeout_s` (120 s default);
and the agent is told "make it finish faster" about a script that finished
in 60 ms, which SPEC §5 self-recovery turns into a wrong repair.

**Ruling proposal: in phase.**
- `_kill_group`: signal the group unconditionally (`_signal_group` already
  swallows `ProcessLookupError`); only the two `_settled` waits stay behind
  `proc.returncode is None`.
- Honest reporting: after the `wait_for` timeout, if `proc.returncode is not
  None` the script did not run long — a process it started held its output.
  Report `exit_code=proc.returncode`, `timed_out=False`, `killed=True`, and
  append a line to `stderr` such as `[wocai: a process this script started
  was still running and was killed]`; `tools.py:269-277` then gives the
  agent the right message.
- Test: the orphan script above; assert the duration is under the timeout,
  the group has no non-zombie member, and the result fields.

#### I-3 — Resume runs the run where `run.json` says, not where the folder is: a copied project resumes into the original project

**Surface:** item 5, `run.json` fields `project`, `agent`, `run_id`.
**Evidence:** `runtime/runs.py:192` reads the record at the route's
`project/agent/run_id`; `:227-236` `model_copy` keeps the file's
`project`, `agent` and `run_id`; from `:331` on, the task key
(`:332`), `_run_stage` (`:477-514`: soul, rules, workspace, `AgentScope`,
`project_root(state.project)`), `_persist` (`:627-633`), `_append` in
`observe` (`:525-536`) and `_materialize` (`:596-601`) all use
`state.project` / `state.agent` / `state.run_id`. Only the resume log line
(`:260-269`) uses the route values.

Probe (container): create `demo` with one agent and one stage, run it to
`failed` with the fake model, `shutil.copytree(projects/"demo",
projects/"demo-copy")` (SPEC §3: a project folder is portable), then
`resume("demo-copy", "extractor", run_id)` with a model that finishes.
Result: `demo/.../run.json` status **finished**, `demo/.../run-report.md`
grew by 120 bytes; `demo-copy/.../run.json` still `failed`. The copy got
nothing on its canvas; the original did. A hand-edited `project` that
names another existing project fails only by accident (`_write_run_state`,
`commands.py:808`, wants the run folder to exist there); `agent` edited to
another agent of the same project runs as that agent (its soul, its
workspace) with no such check.

**Impact.** A write into a project other than the one the request named,
from an ordinary user action (a copy of a project), under the runtime's
own author. It is not an escape from `/data/projects`, but it breaks
"every path in every API call ... inside the owning project" (SPEC §11) at
the level of which project owns the run.

**Ruling proposal: in phase.** The folder is the identity; the copy in
`run.json` is a convenience. In `resume`, set `project`, `agent` and
`run_id` from the route in the `model_copy` update, and when they differed
from the file, add one `run.log` line that says so (the trail must not hide
it). Alternative, if the controller prefers "never self-repair": refuse
with `name_conflict` and name both. Test: the copytree probe above.

### Minor

#### M-1 — `Node.path` from `canvas.json` is used unvalidated at read time: an absolute path reports `ok` from outside the project, and the raw string reaches the `vscode://` link of the frontend

**Surface:** items 5 and 4.
**Evidence:** `store/canvas.py:29-45` — `Node` has no validator on `path`,
while `history.py:89-107` (`CanvasOp`) validates the same shape through
`normalize_relpath` (BUG-019). `store/store.py:175` — `target = root /
node.path`; a `pathlib` join with an absolute right side discards `root`.
`:244-249` — `NodeView` carries the string verbatim to the API and the
`canvas.changed` frame. Probe: a `canvas.json` node with `"path":
"/etc/hostname"` reads back as `('/etc/hostname', 'ok')`; one with
`"../../../etc/hostname"` is sent to the frontend as is. In
`frontend/src/vscode.ts:12` the segments are only percent-encoded, so `..`
survives (Task 4 L1); the "server-side backstop" that review relied on does
not exist at read time, only at write time.

**Impact.** An existence oracle for arbitrary container paths (no content),
and a traversal-shaped `vscode://file/` link — both only from a hand-edited
or foreign `canvas.json`, and the link needs a click. Reads of such a path
are still refused (`read_file` resolves and fails closed). Low reach, but
it is the one place the untrusted file of the file-first contract is
consumed without the gate every other consumer has.

**Ruling proposal: in phase.** (1) `Node`: a `field_validator("path")`
that calls `normalize_relpath` (raise `ValueError` as `_relpath_or_raise`
does), so a canvas with an out-of-project path is "not valid canvas data"
like any other malformed field — consistent with the existing `read_canvas`
rule, no new state. (2) `vscodeFileUrl`: drop `..` and `.` segments (the
Task 4 L1 fix), so the contract of the function holds on its own. Tests:
the probe above expecting `PathError("not_found")` from `get_project`; a
vscode unit test with `../x`.

I agree with Task 4 that L1 to L3 stay Low; the L1 fix is folded in here.

#### M-2 — The runtime-owned check of the Assistant is case-sensitive; on the Windows bind mount `RUN-REPORT.MD` is `run-report.md`

**Surface:** item 6 (case-sensitivity), `assistant/tools.py`.
**Evidence:** `assistant/tools.py:823-824` — `parts[-1] in RUNTIME_OWNED`
and `parts[2] == "runs"`, both exact. The agent-side gate folds for exactly
this reason (`runtime/scope.py:36-39, 107-108`), and `paths.py:40-43`
documents the mount as case-insensitive (verified there). Probe:
`normalize_relpath("agents/a/runs/r/RUN-REPORT.MD").parts[-1] not in
RUNTIME_OWNED` is `True`, so the write goes on to `WriteFile`, whose
`assert_writable` knows only store-owned names.

**Impact.** A confused Assistant (adversary 1) can rewrite the trail of a
run on the sanctioned Windows deployment; CR-002 delta C exists to prevent
exactly that. In-project only.

**Ruling proposal: in phase.** Compare `parts[-1].casefold()` against a
folded `RUNTIME_OWNED`, and `parts[2].casefold() == "runs"`, `parts[0]`
likewise; same for the `agent.json` check at `:830`. Test with the
upper-case spelling.

#### M-3 — The Assistant `write_file` onto `assistant/memory.md` skips the secret guard

**Surface:** item 6.
**Evidence:** `assistant/tools.py:657-663` — `_tool_write_file` calls
`_assert_assistant_writable` and applies `WriteFile`; no `contains_secret`.
The guard is on `remember` (`:675`), on `PUT /file` (`api/files.py:49-50`),
on the config routes (`config.py:229-244`) and on the read side
(`assistant/service.py:99-110`).

**Impact.** Small: the read-side refusal stops the next turn with a clear
message, so the sink (the provider) stays closed; and the Assistant holds a
key only if the user pasted one into chat. But the write-side guard is
advertised as covering "the tools", and this tool is one of them.

**Ruling proposal: in phase.** In `_tool_write_file`, when
`normalize_relpath(path).as_posix() == ASSISTANT_MEMORY`, run
`self._config.contains_secret(text)` and return the same error `remember`
returns. Test: the fake Assistant writes the configured test key into the
memory file; expect the refusal and an unchanged file.

#### M-4 — One symlink out of the project in a watched folder aborts the whole reconcile batch, so ordinary edits beside it are never recorded

**Surface:** item 5 (watcher / `ReconcileDiskChange`), item 1 (symlinks).
**Evidence:** `commands.py:943-947` guards only the top-level path of a
batch; the files found under it are `normalize_relpath`-checked (`:956-959`)
but not resolved, and `mirror.refresh(relpath)` at `:987` resolves
(`mirror.py:123`) and raises `PathError` for a link that leaves the project
— not caught in the handler. `store.py:698-704` records nothing for the
batch (no `Tx` op was made) and re-raises; `watcher.py:96` logs it. Probe:
`files/good.txt` plus `files/escape.txt -> /etc/hostname`, then
`apply(ReconcileDiskChange(paths=["files"]))` gives `PathError:
path_outside_project`, history entries `[]`, no blob of `/etc/hostname`.
The next poll repeats the same failure while the link exists.

**Impact.** Fails closed on the secret (correct) and fails open on the
record: a disk edit the panel should show is silently lost, and the log
fills with the same exception per poll. In-project; needs a symlink the
user (or a script, N-2) created.

**Ruling proposal: in phase.** In `_reconcile_disk_change`, wrap the
per-path `mirror.refresh` in `try/except PathError: continue` (the same
"one such file must not silence the rest" rule `_under_disk_path` states),
and let `Mirror.scan` skip a surface path that fails `resolve_in_project`
so it is not reported again every poll. Test: the probe above, expecting
one entry for `files/good.txt`.

#### M-5 — App defaults accept zero and negative rails

**Surface:** item 2 (limits per call) and the budget rails.
**Evidence:** `store/config.py:73-91` — plain `int` fields, no bounds;
`api/config.py:166-175` saves whatever parses. Effects: `script_timeout_s:
0` makes `asyncio.wait_for(..., 0)` (`executor.py:187`) expire at once, so
every script reports "killed after the time limit"; a negative
`stage_token_budget` or `max_iterations` (the `or` at `runs.py:395-396`
catches only zero) ends every stage at its first check (`loop.py:103,
121`); `script_output_cap_bytes: 0` truncates all output;
`history_max_entries: 0` rewrites the log on every apply.

**Impact.** Self-inflicted, but a rail set to a nonsense value is a rail
that lies, and the UI cannot tell the user why every run stops.

**Ruling proposal: in phase (small).** `Field(gt=0)` on the five rail
fields and the three history caps (the memory cap may keep `>= 0` with 0
meaning "no cap", which `_memory_cap_hook` already documents), so `PUT
/config/app` returns 422 with the field named. Mirror the bounds in
`Budgets` (`commands.py:585-587`, `agent.json`). Test the 422.

#### M-6 — Production compose and image hardening: orphan reaping, no-new-privileges, dropped capabilities, and the `/app` chown

**Surface:** item 3.
**Evidence:** `docker-compose.yml:3-26` — no `init`, no `security_opt`, no
`cap_drop`; `Dockerfile:64` — uvicorn is PID 1; `Dockerfile:55` — `chown -R
wocai:wocai /data /app` makes `/app/static` writable by the uid that runs
scripts (the Task 1 note). The I-2 probe showed a killed orphan left as a
zombie under PID 1 — in production PID 1 is uvicorn, which does not reap,
so each such script leaves one zombie for the life of the container.

**Impact.** None of these widens the v1 trust boundary (Task 1 was right
that a script already reaches more than `/app/static`); they are defense
in depth against the very process (an unsandboxed script) SPEC §11 names
as the residual risk, and they cost nothing at runtime.

**Ruling proposal: in phase (compose and Dockerfile only).** `init: true`
(tini reaps orphans; also in `docker-compose.dev.yml`), `security_opt:
["no-new-privileges:true"]`, `cap_drop: ["ALL"]` (uvicorn on 8700 as uid
1000 needs no capability; the healthcheck is plain Python). Scope the
runtime-stage chown to `/data` — I disagree with the Task 1 wording
"optional": the runtime image is new this phase and the one-line change
removes the only writable copy of served code. Add `frontend/test-results`
and `frontend/e2e` to `.dockerignore` (they enter the build context today;
the runtime stage copies only `dist`, so this is hygiene). Exit check:
`docker compose up`, healthcheck green, one run with a script.

#### M-7 — `config/models.json` is written world-readable

**Surface:** item 1 (`_write_atomic`) and item 9.
**Evidence:** `store/config.py:105-114` — `tmp.write_text` then
`os.replace`; the umask of the container is `022` (probed), so the file
that holds an inline `api_key` has mode `0644`. On a Linux host the bind
mount keeps that mode for every local account.

**Impact.** Outside the single-user threat model; on the sanctioned Windows
deployment POSIX modes do not apply. Hygiene for the Linux host the compose
comments already anticipate.

**Ruling proposal: in phase (two lines).** `os.chmod(tmp, 0o600)` before
`os.replace` in `_write_atomic` (config files only — project files stay as
they are). Test: `stat().st_mode & 0o777 == 0o600` on POSIX.

#### M-8 — The backend has no lockfile; every image build resolves dependencies afresh

**Surface:** item 3 (dependencies).
**Evidence:** `backend/pyproject.toml:10-26` — `>=` ranges only;
`Dockerfile:51` — `pip install ".[scripts]"` at build time; no
`requirements*.txt`, `uv.lock` or `poetry.lock` in `backend/`. The
frontend is pinned (`package-lock.json`, `npm ci`, `Dockerfile:6-7`).
Installed today (probed): starlette 1.6.0, fastapi 0.141.1, uvicorn 0.53.0,
httpx 0.28.1, pydantic 2.13.5 — all current, none with a known
vulnerability, and `StaticFiles.lookup_path` in this Starlette is the
`realpath` + `commonpath` implementation (traversal-safe).

**Impact.** Reproducibility and supply-chain drift, not an exploit.

**Ruling proposal: in phase if cheap, else accepted as hygiene.** A
`backend/requirements.lock` produced by `pip freeze` in the runtime stage
and installed with `-r` (or `--require-hashes`), refreshed on purpose.

### Notes — sound, accepted, or §16

#### N-1 — BUG-005 (hard links) restated with its §16 ruling

A script in the workspace can `os.link` a file from anywhere on the same
filesystem into the workspace; the link resolves to a workspace path, so
`AgentScope.resolve_read` and `resolve_write` allow it
(`runtime/scope.py:91-123`). Restated precisely: this widens **read and
write** (`Tx.write_bytes` truncates the shared inode, so a "workspace"
write changes `files/input.csv` or `history/log.jsonl` in place), and it
stays inside `/data/projects` — `/data/config` is a separate bind mount,
and `link(2)` does not cross mounts (EXDEV); on the Windows bind mount hard
links are usually refused outright. The ruling stands: §16 sandbox
hardening; do not ban symlinks. (An `st_nlink > 1` refusal in
`resolve_write` would be a cheap partial, noted only; the reasoning in the
todo entry against a patch holds.)

#### N-2 — "Scripts are not sandboxed" (SPEC §11): what a stage script can reach today

As uid 1000 in the container (`Dockerfile:13, 56`; `executor.py:1-18`):
read and write all of `/data/projects` (every project, every `history/`,
around `apply` and the log), all of `/data/config` (`zai.key`,
`models.json` with inline keys, `assistant-memory.md`), `/app/static`
(M-6), `$HOME`, `/tmp`; unrestricted outbound network (exfiltration is one
`urllib` call); `import wocai` and call the store directly; spawn
processes. Limits that hold: `RLIMIT_AS` per process (probed: a 600 MiB
`bytearray` under a 256 MiB cap dies with `MemoryError`; uid 1000 may lower
the limit; the hard limit was unlimited) — but N processes get N caps; the
timeout on the direct child (I-2 for orphans); the output caps; a scrubbed
environment (`_child_env`, an allowlist — no `WOCAI_*`, no proxy variables;
keys are files, never env). It cannot become root or change site-packages
(root-owned, installed at build). Ruling: §16, unchanged.

#### N-3 — A script that calls `setsid` escapes the group kill

`start_new_session=True` puts the child in its own group
(`executor.py:237-240`); a descendant that calls `os.setsid()` leaves it and
survives `killpg`. Same class as N-2 (a deliberate script); §16. I-2 is
different: it is the accidental case with the rail in place.

#### N-4 — Memory is a persistent prompt-injection channel by design

`remember` (`assistant/tools.py:670-687`) lets text the Assistant read from
a document persist into `assistant/memory.md` or the app-wide
`config/assistant-memory.md` and into every later system prompt
(`prompt.py:131-140`, tail-capped at 8192 chars; a fact capped at 500,
`config.py:15-22`). SPEC §6 "It remembers" chose this; the mitigations are
the Memory drawer (visible), project memory undoable with the turn, and
`forget`. Accepted; named here so the residual is on record.

#### N-5 — A key pasted into chat is recorded in the transcript of the project

`assistant/service.py:116, 137-143` write `user_text` to
`assistant/assistant.log` and `transcript.jsonl` / `.md` before the loop.
A user who pastes a configured key into chat puts it into a portable
project folder by their own action. Optional hardening (not proposed as a
fix): `contains_secret(text)` in `AssistantService.start` with the same
refusal the memory guard gives.

#### N-6 — WebSocket: the server never reads; frames are bounded by uvicorn

`ws.py:38-43` only sends; nothing client-sent is parsed or reaches the hub
(`hub.py:21-29` only ever queues hub-made dicts or the sentinel, as Task 1
verified). uvicorn buffers unread frames at `ws_max_size` 16 MiB times
`ws_max_queue` 32 per socket (probed defaults) — local memory only.
`validate_project_id` runs before `accept` (`ws.py:30-35`).
`--timeout-graceful-shutdown 3` is as Task 1 described. Sound, subject to
the I-1 Origin check.

#### N-7 — The e2e never-list holds; one observation

`backend/tests/e2e_backend.py:37-47` refuses `/data*` and relative roots;
the key is `e2e-not-a-key` (`:33`); the app publishes on `127.0.0.1:8701`
and the mock stays on `127.0.0.1:8702` inside the container
(`playwright.config.ts:17-19`, `e2e_backend.py:88-89`); Vite binds
localhost:5174; the roots are `/tmp/e2e/*` in a `--rm` container.
Observation: `docker compose run ... backend` inherits the volumes of the
dev service, so the real `./config` and `./projects` are still mounted at
`/data/*` in the e2e container; nothing reads them (roots overridden,
refusal in place). Sound.

#### N-8 — The `PUT /file` memory-file guard is case-sensitive, and that is safe

`api/files.py:49` compares `normalize_relpath(path).as_posix()` to
`assistant/memory.md` exactly. Probe: `WriteFile(path="Assistant/Memory.md")`
is refused with `PathError store_owned` by `assert_writable`
(`paths.py:140-146`: `_is_memory_file` needs the exact resolved path,
`resolve()` does not fold case, so the variant falls through to the
store-owned refusal). The miss in the route cannot reach disk. Sound; a
`casefold()` in the route would only make the two spellings agree.

#### N-9 — Item 1: `paths.py`, `config.py`, `scope.py` — sound

Checked: `normalize_relpath` refuses absolute paths (two ways), `..`, `.`,
empty, NUL and control characters, backslash and the Windows-illegal set,
reserved device names, trailing dot or space, segments over 255 chars
(`paths.py:62-99`). `resolve_in_project` resolves, then checks containment
of the resolved path (`:102-113`), so a symlink out of the project is
refused wherever the link sits. `assert_writable` folds the first segment
and re-checks by resolved path (`:116-153`); `_is_memory_file` uses a plain
join against the resolved root (`:156-167`), which closes Task 6 M1.
`resolve_key` confines the key file with the same resolver and returns the
key only to `ModelManager.adapter_for` (`config.py:177-207`,
`manager.py:44-53`); `contains_secret` returns a bool only (`:246-256`).
`AgentScope`: resolved containment against resolved roots, exact-file
grants for inputs and upstream outputs, execute narrower than read,
`assert_writable` as a second write gate, runtime-owned names folded
(`scope.py:91-131`). `finish_stage` outputs pass the read gate
(`tools.py:289-301`). `import_files` validates the upload name as one
segment (`commands.py:728`). A read of a symlink-to-file in `files/` fails
closed (`read_file` resolves), and `rglob` in Python 3.12 does not descend
symlinked folders (probed).

#### N-10 — Item 3: image and static serving — sound

The runtime stage copies `backend/pyproject.toml`, `backend/wocai/` and the
built `dist` only (`Dockerfile:46-53`), no tests, no dev extra, non-root
(`:56`), `EXPOSE 8700` only; `.dockerignore:6-7` excludes `config` and
`projects`; compose binds `127.0.0.1:8700` (`docker-compose.yml:22`) with
the two mounts and `WOCAI_WATCH_FORCE_POLLING` documented (`:13-18`).
`api/static.py` delegates confinement to `lookup_path` of Starlette 1.6.0
(realpath + commonpath, `follow_symlink=False`); the fallback serves the
literal `index.html` only for GET with no dotted last segment (`:40-48`);
the routers are included before the mount (`main.py:198-200`); the cache
headers are as Task 1 verified. The two remaining Task 1 notes (runs not
drained at shutdown; the static RuntimeError names a container path) are
unchanged and stay accepted.

#### N-11 — Item 5: the other human-editable fields — what each can make the store do

- `history/log.jsonl` — `FileOp.path` and `to` normalized, blob ids
  sha-checked, dir flags checked (`history.py:52-81`); `CanvasOp` sides
  validated as Node or Edge with relative paths (`:89-107`);
  `HistoryEntry.author.kind` is a literal (`author.py:16`); `undo_of` (Task
  5 N1, accepted), `skipped`, `during_runs`, `paths`, `failed` and
  `summary` are display or string-compare only (`revert.py:89-100`,
  `entry_view`). Oversized lines are skipped unread (`:192-213`, the Task 5
  M1 fix confirmed). `_assert_revertable` (`revert.py:251-277`) runs on the
  `path` and `to` of every op in the dry run, before anything is applied:
  write and move are refused into store-owned paths, a `dir` op is allowed
  only on exactly `assistant`, and `canvas.json` is never byte-written
  through `Tx` — so the store-owned write class is closed for every op
  kind. Residual, accepted: a crafted log line whose `after` matches the
  current sha can make Undo overwrite or delete any non-store-owned file
  with blob content — inside the project only, and the history of a shared
  zip is as trusted as its files.
- `history/mirror.json` — keys normalized, `sha` pattern-checked
  (`mirror.py:60-101`); Task 5 N2 stands.
- `runs/*/run.json` — I-3 for `project`, `agent`, `run_id`;
  `stages[].folder` is checked against disk only for the resumed stage
  (`runs.py:214-220`); later folders reach `read_file` through the resolver
  and fail the run loudly; `inputs` and `upstream` are re-resolved from the
  graph on resume (`:213, 232-233`) and confined at scope construction;
  `outputs` are re-materialized through `MaterializeOutputs`, which
  requires the run prefix and resolves (`commands.py:1084-1088`); `model`
  is a label compared by equality; `reason` is text.
- `assistant/transcript.jsonl` — `TurnRecord` shape-validated, a bad line
  skipped (`store.py:370-376`); `user_text` and `reply_text` feed the
  prompt as prior turns (self-inflicted injection only); `turn_id` is a
  dict key and the `undo_turn` filter.
- `agents/*/agent.json` — `model` is a label (equality); `budgets` ints
  (M-5).
- `canvas.json` — `Node.path` (M-1); `pinned_run` is used only after
  `validate_segment` and a resolved `is_file` (`commands.py:1141-1148`);
  `parent` is a display id; edge endpoints are re-validated by
  `resolve_wiring` (`wiring.py:40-50`: a dangling edge stops the run and
  names it) and by `validate_edge` on connect.

#### N-12 — Item 9: keys in logs and records — sound

Every logging call in `backend/wocai/` is listed in the Task 1 review and
was grepped again here; none formats a `ModelEntry`, a key or the content
of a key file. `ModelEntry` is never `repr`'d or returned: the API returns
`ModelView` (`config.py:55-70, 263-272`), `key_set` and the `key_file`
name only; `RunState.model` is `{label, name}` (`runstate.py:74-76`). The
adapter puts the key in the `Authorization` header only
(`openai_compat.py:74-80`), does not follow redirects (the httpx default),
and redacts the key before it truncates a provider body it quotes
(`:129-146`); the auth-failure message is fixed text (`:89-93`); the
`unreachable` message is `str(httpx.HTTPError)`, which carries no header.
Those messages are what reach `run.json`, `run-report.md`, `run.log`
(`runs.py:421, 436`), the transcript and `assistant.log`. The `failed`
text of a partial entry is rendered without absolute paths
(`store.py:94-110`, Task 5 Mn1). `history/` blobs capture project files
only; `config/` never passes through `apply` (`config.py:117-130`), so a
captured before-content can hold a key only if the user or a script (N-2)
first wrote one into the project. Error envelopes name files, never
contents (`main.py:75-79, 206-220`). One edge: a key the user embeds in
`base_url` is not redacted by `_excerpt` and is shown in the UI as part of
the URL — the user's own choice of URL; noted, not proposed.

#### N-13 — `contains_secret` is an exact-substring test

`config.py:246-256`. A key split by whitespace or truncated passes; Task 6
accepted this and this audit agrees — a fuzzy matcher would refuse
ordinary text, and the read-side refusal is the backstop the design chose.

---

## Item-by-item verdicts (the order of the brief)

1. `paths.py` / `config.py` / `scope.py` — **sound** (N-9), with M-7 as
   hygiene on `_write_atomic`.
2. `executor.py` — **I-2** (group kill after exit), **M-5** (unbounded
   rails); RLIMIT_AS as uid 1000 **works** (probed); `_child_env` sound;
   the `setsid` escape is §16 (N-3).
3. Image / compose / `.dockerignore` / `static.py` — **sound** (N-10);
   **M-6** hardening; **M-8** lockfile.
4. `vscode.ts` / `OpenInVsCode.tsx` — Task 4 L1 to L3 stay Low; the missing
   backstop of L1 is **M-1**; `host_projects_path` in `app.json` is the
   user's own path, sent to the frontend as SPEC §4 and §10 intend — sound.
5. Human-editable files — **I-3** (`run.json` identity), **M-1**
   (`Node.path`), **M-4** (reconcile batch); the revert gate closes the
   store-owned write class for every op kind (N-11).
6. Memory — **M-2** (case folding in the runtime-owned check of the
   Assistant), **M-3** (`write_file` onto the memory file); the `PUT /file`
   case guard is safe (N-8); the tail cap and the `remember` cap confirmed;
   the injection channel named (N-4).
7. e2e never-list — **sound** (N-7).
8. WebSocket — **I-1** (Origin and Host), otherwise sound (N-6).
9. Keys in logs and records — **sound** (N-12, N-13, N-5).
10. BUG-005 restated (N-1); the residual class stated plainly (N-2).

## Probes run (all in the dev container, uid 1000, against `tmp_path`)

| Probe | Result |
|---|---|
| `os.getuid()`; `setrlimit(RLIMIT_AS, 256 MiB)` in a fork | uid 1000; lowering allowed; hard limit was unlimited |
| 600 MiB `bytearray` under `memory_cap_mb=256` | `MemoryError`, exit 1, 66 ms |
| Orphan `Popen` that holds stdout, `timeout_s=5` | current: 10.0 s, `timed_out=True`, grandchild alive; patched `_kill_group`: 5.0 s, grandchild dead |
| `canvas.json` node `path="/etc/hostname"` | `status="ok"`; `../../../etc/hostname` sent verbatim |
| `WriteFile("Assistant/Memory.md")` | refused `store_owned` |
| `normalize_relpath("agents/a/runs/r/RUN-REPORT.MD").parts[-1] in RUNTIME_OWNED` | `False` |
| `POST /api/projects`, `POST .../runs`, `/ws` with `Origin: https://evil.example` | 200, 404, accepted |
| copytree `demo` to `demo-copy`, resume in the copy | the run of the original finished and its report grew |
| `files/escape.txt -> /etc/hostname` beside `files/good.txt`, reconcile | `path_outside_project`, zero entries, no blob of the target |
| `Path.rglob("*")` over a folder with a dir symlink and a file symlink (Python 3.12.14) | lists both links, does not descend the dir link |
| Library versions in the image | starlette 1.6.0, fastapi 0.141.1, uvicorn 0.53.0, httpx 0.28.1, pydantic 2.13.5; umask 022; `ws_max_size` 16 MiB, `ws_max_queue` 32 |
