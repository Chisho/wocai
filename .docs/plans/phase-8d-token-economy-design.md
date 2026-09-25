# Phase 8D — Token economy (caching and masking): design spec

Written 2026-09-25 from a brainstorm with the user and web research (sources
below). Status: **approved design**, not yet planned. Spec deltas: CR-009
(items D1–D5). Phase 8 items: 8A container workspace, 8B worker container,
8C project environment, 8D (this file). 8D depends on no other item.

## Goal

Spend fewer tokens in the tool loop (agents and the Assistant) with no loss
of quality:

1. **Caching:** make the provider's automatic prompt cache hit as often as
   possible, and show the hit rate.
2. **Masking:** stop resending old, large tool results on every iteration.

**Compaction** (an LLM summary of a long context) is **not** in Phase 8. It
goes to the backlog. 8D must not block it (see "Kept open for compaction").

The user's condition: **test it thoroughly.**

## Research summary (2026-09-25)

- z.ai caches implicitly (no markers); cached input costs about 50%; usage
  reports `prompt_tokens_details.cached_tokens`. On the GLM Coding Plan the
  quota tables assume a 95–98% cache hit rate, so the hit rate sets how much
  quota the user gets. https://docs.z.ai/guides/capabilities/cache,
  https://docs.z.ai/devpack/overview
- OpenAI, DeepSeek, Kimi and OpenRouter cache automatically. DeepSeek
  reports `prompt_cache_hit_tokens` instead. Anthropic needs
  `cache_control` (the later native adapter adds it).
- All sources: append-only messages, no volatile data at the start, tools
  byte-identical and in a fixed order.
- Masking old tool results ("observation masking", "context editing") is
  the common method: Anthropic `clear_tool_uses`, OpenAI Agents SDK
  `ToolOutputTrimmer`, SWE-agent `LastNObservations`, Claude Code, OpenCode.
  They keep the last N results and clear in batches to protect the cache.
- Measured: masking cut cost by about 50% with the same or better solve
  rate than LLM summaries (https://arxiv.org/abs/2508.21433); Anthropic
  measured −84% tokens on a 100-turn eval
  (https://claude.com/blog/context-management).
- No library is worth the dependency for our own loop.

## Part 1 — Caching

### What is already true

Inside one stage, `build_stage_context` builds the system message one time,
and the loop only appends. So the prefix is already stable **inside** a
stage. The gain is **across** stages, runs and Assistant turns.

### Changes

- **Order: fixed first, volatile last.**
  - Stage context: the system message holds, in this order, the working
    agreement (the same for every agent), the soul (the same for every run
    of the agent), the stage position and the stage rules. The run folder,
    the manifest, the deliverables and the resume facts move into the
    **first user message**. The working agreement no longer contains the
    run folder; it says "your run folder is named in the first message".
  - Assistant: the system message holds, in this order, the fixed identity
    and teaching, the model list, the memories, then the canvas snapshot
    (the part that changes most often) last.
- **Tools:** the tool list is sorted by name and serialized with the same
  bytes on every call. A test compares them.
- **Tool calls sent back:** the assistant message is sent back with the
  tool-call arguments as the model gave them (the raw string), never
  re-serialized.
- **No time or id at the start:** no date, time, run id or counter in the
  system message. A test checks this.

### Usage and display

- `Usage` gets `cached_tokens: int = 0`. The adapter reads
  `usage.prompt_tokens_details.cached_tokens`; if absent,
  `usage.prompt_cache_hit_tokens`; else 0.
- `run.json` per stage: `cached_tokens` cumulative and for the latest
  attempt, beside the existing figures. `run-report.md`: the stage's last
  line adds "N cached". The Assistant's `transcript.jsonl` and
  `transcript.md` record it per turn.
- The stage timeline and the Assistant's turn footer show the **cache hit
  rate** (cached ÷ prompt tokens).

## Part 2 — Masking

### Principle: a view, never an edit

The loop keeps the **full message list unchanged**. A new pure function,
`build_request_view(messages, state, settings) -> (request_messages,
state)`, makes the list that is sent. `state` holds which tool results are
cleared. It only grows: **a cleared result stays cleared, with the same
text.** So between two clearings every request starts with the exact bytes
of the one before it.

### When it clears

- **Size estimate:** the last response's `usage.prompt_tokens` plus
  characters ÷ 4 for each message added since. (Exact where it matters,
  free, no tokenizer.)
- **Trigger:** the estimate passes `trigger_ratio` (default **0.6**) of
  the model's `context_window`. The model entry gets an optional
  `context_window` field (tokens). When it is empty, the trigger is
  **100,000** tokens.
- **Batch minimum:** it clears only if at least `min_clear_tokens`
  (default **20,000**) can go. Then it clears **every** eligible result in
  one step.
- **Kept:** the last `keep_recent` (default **5**) tool results.

### What it never clears

- The system message and the first user message.
- The results of `finish_stage` and `fail_stage`.
- Any assistant message, and any tool call's arguments.
- A tool result without its call, or a call without its result: a pair is
  never separated.

### The stub

```
[Old tool result cleared: <N> chars. Call <tool> again with the same arguments if you need it.]
```

It is deterministic: no counter, no time. `<N>` is the length of the
original result, which never changes.

### Where it applies

Agents and the Assistant (the same loop). The Assistant's earlier turns
already carry no tool results, so masking works inside one long turn.

### Settings

App-level, in `app.json` `defaults`, editable in Settings like the other
rails: `masking.enabled` (true), `masking.trigger_ratio` (0.6),
`masking.keep_recent` (5), `masking.min_clear_tokens` (20000). Read at the
start of each stage, as the other rails.

### Record: never silent

Each clearing adds one line to the stage's section in `run-report.md`
("Context masking: cleared N tool results, about T tokens") and an entry in
`run.json` (iteration, count, estimated tokens). The Assistant's
`assistant.log` gets the same line.

## Kept open for compaction (backlog)

- The full list is the only stored state. Resume, the run report and a
  later compaction see every original message.
- The view is a function (list + state → request). Compaction becomes a
  second step in the same function.
- Nothing assumes that the head is always one system message plus one user
  message; the "never clear" rule names message roles and positions
  through one helper.
- Masking decisions never depend on time.

## Cost check (why batching)

A clearing changes the list from the first cleared result on, so that call
pays full price for the rest; the next calls are cached again. Example
with 100k context, 60k of it old results, masked to 40k:

| | Each call without masking | The clearing call | Each call after it |
|---|---|---|---|
| Normal API (cached = 50%) | 50k | 40k | 20k |
| Coding Plan (cached ×0.56, uncached ×2.3 — not verified) | 56k | 92k | 22k |

It pays back at once on a normal API, and after about 2 calls on the
Coding Plan. Clearing one small result per call would break the cache on
every call and cost more; the batch minimum prevents that.

## Tests (all with the fake LLM and the mock server; no real tokens)

- **View, unit:**
  - the same list and state give the same bytes;
  - a cleared result stays cleared, with the same text, on every later
    call;
  - no pair is separated;
  - nothing clears below the batch minimum; above it, everything eligible
    clears in one step;
  - the last 5 results, `finish_stage`/`fail_stage` results, the system
    message and the first user message are never cleared;
  - the trigger uses `context_window` when set and 100k when not;
  - the stub text is exact.
- **Prefix, integration:** a fake-LLM stage of 50 iterations with large
  tool results records every request. Between clearings, each request
  starts with the exact bytes of the one before it. At a clearing, the
  first changed byte is after the first user message.
- **Order:** the system message of two runs of the same stage is
  byte-identical; it contains no run id, date or time.
- **Tools:** the serialized tool list is identical on every call and
  sorted.
- **Full list unchanged:** after masking, the stored list, resume facts
  and the run report still have every original result.
- **Usage:** the mock server returns `prompt_tokens_details.cached_tokens`
  (and, in a second test, DeepSeek's field); `run.json`, the report and
  the transcript show the right numbers and hit rate.
- **Record:** each clearing writes its report line and `run.json` entry.
- **Settings:** `masking.enabled = false` sends the full list.
- **Manual (exit record):** a long live stage against z.ai; read the hit
  rate and the cached tokens from the usage.

## Spec deltas (CR-009, items D1–D5)

- **D1** §5 "The agent loop": the order of the stage context (fixed
  first); the first user message carries the run folder, the manifest,
  the deliverables and the resume facts.
- **D2** §5: masking — a view, the rules above, the record.
- **D3** §6: the Assistant's system-message order; masking in long turns.
- **D4** §8: `context_window` on a model entry; `cached_tokens` in usage.
- **D5** §11 Budget rails: the masking settings beside the other rails;
  §16: compaction.

## Backlog

- Compaction (the user wants it later): a summary step in the same view
  function; the research notes on Codex CLI, OpenHands and Anthropic
  compaction are the starting point.

## Out of scope

- Compaction.
- A tokenizer dependency.
- Anthropic `cache_control` (it comes with the native adapter).
