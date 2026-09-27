# Phase 8D — Token economy (caching and masking): exit record

Run 2026-09-27 and 2026-09-28 on the user's machine (Windows 11, Docker
Desktop), against the user's z.ai model `glm-5.3-flash` (GLM Coding Plan),
with the user's approval for the token spend. Plan:
[`phase-8d-token-economy.md`](phase-8d-token-economy.md) (rulings R1–R16);
design: [`phase-8d-token-economy-design.md`](phase-8d-token-economy-design.md).
Branch `phase-8d`, commits `24c444a` to the housekeeping commit. Built task
by task, with a code review after each task, one final whole-branch review,
one fix wave, and one build fix.

## Automated suites

| Suite | Command | Result |
|---|---|---|
| Backend | `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q` | 1340 passed, 1 skipped |
| Frontend unit | `cd frontend && npm test` | 577 passed (54 files) |
| Frontend lint | `npm run lint` | clean |
| Frontend build | `npm run build`, and the Docker `frontend-build` stage | built |
| Browser | `npm run e2e` | 3 passed |
| Compose | `docker compose [-f docker-compose.dev.yml] config -q` | both valid |

No test spends tokens or uses the network: the fake LLM and the mock
OpenAI-compatible server only.

## Production upgrade

With the user's approval, `docker compose up -d --build`. The first try
failed in the image build: `tsc -b` found a type error in a test file that
the fix wave added (`ModelForm.test.tsx`, a mock with no type). A local
build did not show it, because of stale incremental build information. The
fix (`7457dcf`) typed the mock, and a scoped review confirmed it. The
second try recreated `wocai` and `wocai-worker`, both healthy. The app
shows the masking defaults (enabled, 0.6, 5, 20,000) and the model `zai`
has no `context_window`.

## Live checks (z.ai)

A test project `exit-8d`, an agent `reader` with two stages (10-read reads
six workspace files of about 14,000 characters each and writes an index;
20-count counts its lines). The project was deleted after the checks.

| # | What | Result |
|---|---|---|
| 1 | A normal run: cached tokens and the hit rate are recorded | **pass**: 84,800 of 107,766 prompt tokens cached (78%); stage 10 79%, stage 20 76%; `cache_reported: true`; no clearing (the flat trigger is 100,000 tokens). |
| 2 | A forced clearing (for this run only: `context_window` 8,000, so the trigger is 4,800; `keep_recent` 2; `min_clear_tokens` 2,000) | **pass**: stage 10 cleared 5 tool results (about 17,686 tokens) at iteration 3 and 1 tool result (about 3,574 tokens) at iteration 4, and it finished. The report and `run.log` have one line for each clearing ("cleared 1 tool result" in the singular). `run.json` records the settings and the trigger (4,800). Both settings were restored and checked afterwards. |
| 3 | A stage that fails, then resumes (the BUG-033 repeat) | **pass**: a 15,000-token stage budget stopped stage 10 after 2 iterations (`ended_by: budget`). After the budget was removed, the resumed attempt 2 found its run folder and its resume facts in the first user message and finished in 2 iterations, and stage 20 finished. The Phase 7 record needed four attempts for a stage like this. Each report section gives its own attempt's figures; the stage total adds them. |
| 4 | Assistant turns with a canvas change between them | **pass**: turns after a canvas change (a new agent, a renamed agent, with and without a 15 s wait) and turns with no change all had about 4,600–4,700 of about 5,300–5,400 prompt tokens cached (about 87%). |

A probe inside the app container, through the app's own adapter (the key
never left the app), showed that z.ai caches a shared system prefix across
requests: a second request with the same system message and a new user
message had 5,760 of 5,770 tokens cached.

## Discrepancies

- **One Assistant turn had 0 cached tokens** (the second turn of check 4,
  3 s after the first turn, which was the first request with this system
  message). It did not repeat in five later turns, including one right
  after a canvas change. It agrees with a best-effort provider cache; the
  code sends the same system message on every turn (checked in the code
  and by the tests). No BUG is logged.
- **The production image build failed once** on a test-only type error that
  a local incremental build hid (fixed in `7457dcf`, see above). The local
  check for later phases must build without stale build information.

## Parked findings (for later)

- A tool-call argument (for example `write_file`'s `text`) is never
  cleared — a known limit for compaction (SPEC §16, TASK-071).
- Docstring and test-fixture style points; the commit prefix of `7457dcf`.

Each one has its line and ruling in the SDD ledger of this phase.
