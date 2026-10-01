---
description: Essential rules — always loaded
---
# Wocai Rules

## Pre-Production — No Legacy

This project is in active development with no production deployment or users. Therefore:

- **No backward compatibility code.** If a schema, API, or format changes (`canvas.json`, `agent.json`, the history log, the tool contract), update all consumers. No fallback paths for old formats.
- **No deprecated patterns or "legacy" labels.** If something is replaced, delete the old version entirely.
- **No stale documentation.** Context files must reflect the current implementation, not historical states. Remove outdated references immediately.
- **No dead code.** Unused functions, imports, and types must be deleted, not commented out or left "for later."

## Workflow

Follow this explicit sequence for every task:

**1. Explore**
Load the relevant `.docs/` files and the governing section of `Wocai/SPEC.md`, then read the codebase sections that will be affected.

**2. Plan**
Present a clear implementation plan for user review before writing any code.

**3. Implement**
Start work only after the plan is approved.

**4. Test**

- Backend: `pytest` for the project store (path safety, history log, watcher reconciliation, `canvas.json` integrity), the model adapter (against a mock OpenAI-compatible server), and the script worker (timeouts, caps, cwd lock).
- Runtime: exercise the full agent loop as an integration test driven by a **fake LLM** with scripted tool-call responses — including a deliberately crashing script, to prove self-recovery. Integration tests must never spend real tokens.
- Frontend: component tests for the canvas store; one Playwright happy path (drop input → wire agent → run with fake LLM → output node appears).
- Live smoke tests against a real configured model are **manual and explicit** — never part of an automated run.
- Until the test harness exists, say so plainly instead of claiming a change is verified.

**5. Housekeeping**
Update relevant `.docs/` docs if something meaningful changed. Move the task from `todo.md` to `todo_done.md`. If a new system or concept was introduced that doesn't fit an existing doc, ask the user if it's worth creating a new `.docs/` file. When a doc is added or removed, update both the `.docs/` folder and the Context Files list in `CLAUDE.md` to stay in sync. **If project scope, stack, or run instructions change, update `.claude/CLAUDE.md` ("What This Project Does" / "How to Run") to match — it's a hand-written doc and won't drift in sync on its own.**

## Missing Setup Data (`{{TODO}}` markers)

When the user makes a request, check whether `.docs/` files or `.claude/CLAUDE.md` contain `{{TODO: ...}}` markers in sections the request depends on (run instructions, repo layout, deployment target, etc.). If a relevant TODO is unfilled, **stop and tell the user which TODO is in the way** — name the file, the section, and what's missing. Do not guess or invent values.

## No Hardcoded User Paths

Use `~` or `$HOME`, never absolute paths with username. Inside the container, paths are `/data/projects` and `/data/config`; the container name (`WOCAI_CONTAINER_NAME`) is used only to render `vscode://vscode-remote/attached-container+…` links.

## Agents

Use specialized agents (`.claude/agents/`) for domain-specific tasks. Agents can run in foreground or background. Always tell the user which agent you are invoking and why before launching it.

- **architect** *(read-only)* — component boundaries, data flow, phase sequencing, trade-off calls. Use before starting any phase, or any change that crosses component seams.
- **agent-runtime-specialist** — the tool loop, stage context assembly, tool dispatch, model adapters, budget and iteration enforcement, the fake-LLM harness. Use for anything under SPEC.md §5, §6 (engine side), §8.
- **backend-developer** — FastAPI routes, WebSocket hub, project store, file watcher, history log, the script worker.
- **frontend-developer** — React Flow canvas, palette, inspector editor, Assistant chat panel, Runs panel and Console, Files panel, Settings sheet.
- **code-reviewer** *(read-only)* — invoke after any non-trivial change; it checks the invariants below as well as ordinary quality.
- **security-expert** *(read-only)* — invoke on anything touching path resolution, the script worker, or API keys.

---

# Project-Specific Rules

These derive from `Wocai/SPEC.md`. They are invariants, not preferences — if a change appears to require breaking one, stop and raise it with the user.

## The spec is authoritative

`Wocai/SPEC.md` defines intended behavior. Do not silently deviate from it. If implementation reveals the spec is wrong or under-specified, **say so and propose the amendment** — do not quietly implement something else. Spec changes require the user's explicit approval before code follows.

## File-first: state is files

- A project is a folder of human-readable files. **If a file exists, the work it represents is done.** Nothing a human should be able to read lives only in a database or in app memory.
- `canvas.json` holds only what files cannot: node positions, edge wiring, and the node-id → backing-path registry. Never duplicate file content into it.
- An agent's identity (`soul.md`) and every stage's behavior (`rules.md`) live in markdown a human can read, diff and edit directly. One `.md` per object in v1.
- Project folders are portable and contain **no secrets**. API keys live only in `config/`, masked in the UI, never sent to the frontend, never written into a project.

## One write path

Every mutation — UI drag-and-drop, inspector save, Assistant tool call, watcher-detected disk edit — goes through the same API into the project store, which writes the file and appends the history entry. Never add a second route that touches disk or mutates state directly. Assistant edits and manual edits must be indistinguishable to the history system.

## The project store is the only component that touches disk

It is the migration seam for the future database backend. Its interface is defined by what the rest of the app asks of it, not by folder layout. Any `open()`, `pathlib` write, or `os` filesystem call outside the project store and the script worker (`wocai.worker`, which also binds its socket) is a bug. One more sanctioned reader: `wocai.api.static` serves the built frontend from the image's own files (`/app/static`) in production — a read of the image, not of project or config state (CR-005 delta 1).

## Path confinement is non-negotiable

Every path in every API call and every agent tool call is resolved and validated to sit inside the owning project — and, for agent tools, inside that agent's allowed scopes (read: workspace, run folder, wired inputs, upstream outputs, own workflow rules; write: workspace and run folder only). No `..` traversal, no symlink escapes. Validate at the boundary, fail closed.

## The canvas never lies

If `canvas.json` references a file that vanished, the node renders in a "missing backing file" state. The app never silently self-repairs, never invents content, never crashes. Files on disk with no node show in the Files panel, marked "Not on canvas" (a file under `files/`) or "Not declared" (a workflow file that no agent declares). The server is always authoritative; a dropped WebSocket resyncs from it.

## Fail loudly — and only when the loop truly cannot continue

- A crashing script is **a tool result, not a run failure**. The traceback flows back into the agent loop and the agent is free to fix it. Inside its workspace and run folder the agent has Claude-Code-level freedom: no approval gates, no confirmation prompts.
- A run fails only on explicit `fail_stage`, an exhausted budget or iteration limit, or infrastructure breakage. A failed run halts at its stage, keeps every file produced so far (including failed attempts — that trail is the point), and re-runs resume from the failed stage.
- Missing prerequisites stop the run and **name what must run first** (Req_Extractor's rule, generalized). Never fabricate a missing upstream artifact.

## Run-report discipline

Every stage appends its `## Stage <nn> — <date>` section to `runs/<run-id>/run-report.md`. Reports record what was actually done and why — never tuned to match expectations.

## Numbered stages with gaps

Workflow stages are numbered `10-`, `20-`, `30-` … so stages can be inserted later. Reordering renumbers folders. Keep the convention in generated scaffolds, sample projects, and the Assistant's system prompt.

## Undoability follows the author, not the location

User and Assistant edits are undoable wherever they land — including an Assistant fix inside an agent's workspace. Files written **by agent runs** are records of something that happened and are not undoable; runs are deleted explicitly instead. One Assistant turn is one history transaction.

## Build in phase order

The roadmap (SPEC.md §15) is: 1 Skeleton → 2 Runtime → 3 Assistant → 4 History → 5 Polish & hardening. Phases 1–2 carry the risk. Do not start a later phase's work opportunistically while an earlier phase's exit test is unmet; if a later phase forces an earlier API change, do it deliberately and record it.

## Respect the v1 non-goals

Not multi-user (the auth seam is built but inert — every API route carries an author identity defaulting to "local user"). Not a hardened sandbox. Not a plugin marketplace: six object types, one script language (Python). One adapter type: OpenAI-compatible — keep the adapter interface clean so a native Anthropic adapter drops in later without touching the runtime.

## `archive/` is read-only reference

`archive/` holds the Req_Extractor pipeline Wocai generalizes. Read it for conventions worth carrying over (stage rules style, run reports, the "stop and name the stage" rule). Never modify it, never extend it, never make Wocai depend on it at runtime.
