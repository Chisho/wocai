# Wocai — Work Canvas AI (alpha)

A portable reasoning workbench: drop files onto a canvas, wire them into
agents whose jobs are written in plain markdown, and run staged workflows
that produce real files. An embedded Assistant builds alongside you, with
undo/redo on every step.

**Status: alpha.** Not a product yet — expect rough edges and breaking
changes. The design spec is [`Wocai/SPEC.md`](Wocai/SPEC.md); open work is in
[`.docs/todo.md`](.docs/todo.md).

## Run

```
docker compose up -d        # UI and API at http://localhost:8700
```

The first run opens a setup screen: add one OpenAI-compatible model (base
URL, model name, key), choose the Assistant's model, create a project. Keys
and settings live in `./config`, projects in `./projects` — both are local
and not part of this repository.

## Develop

```
docker compose -f docker-compose.dev.yml up -d   # backend at 127.0.0.1:8700
cd frontend && npm ci && npm run dev             # UI at http://localhost:5173

docker compose -f docker-compose.dev.yml run --rm backend pytest
cd frontend && npm test && npm run e2e
```

Stack: Python 3.12 + FastAPI backend, React + TypeScript frontend (React
Flow, dockview, CodeMirror 6), one Docker image.
