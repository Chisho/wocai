# Wocai conventions — the house style

What Wocai's Assistant teaches, and what its scaffolds follow. Distilled from
the Req_Extractor pipeline in `archive/` (`extractor/pipeline.md` and
`extractor/stages/*/rules.md`), which is reference material only. Twelve
rules. `backend/wocai/assistant/prompt.py::HOUSE_STYLE` states the same
rules to Copilot in the Assistant's prompt; when one changes, change both.

1. **Stages are numbered with gaps.** `10-extract`, `20-classify`,
   `30-report`. A stage inserted later takes a number between its
   neighbours (`61-compare-essence` sits beside `60-compare` in the
   archive). Reordering renumbers folders; nothing else moves.
2. **One `rules.md` per stage.** Shape: a title `# Stage NN — <Title>`, a
   goal, the rules, and a "done when" line that names the output file. An
   optional `## Amendments` section at the end holds lessons learned and
   **overrides the body on conflict** — the body is not rewritten, the
   amendment is appended.
3. **A stage's rules name its output file and its schema.** The header
   row, the columns, the closed vocabulary of each column. A downstream
   stage reads that file by name; nothing is passed in memory.
4. **Outputs carry the stage number.** `10-items.csv`, `20-items.csv`. A
   stage reads the previous stage's numbered file and writes its own.
   File presence is the state: if the file exists, the stage is done.
5. **Stop and name what must run first.** A stage whose input is missing
   does not invent it, does not produce an empty output, and does not
   guess. It fails and names the stage that produces the missing file.
6. **No stage edits another stage's rules.** A lesson learned in stage 20
   goes into stage 20's Amendments, never into stage 10's rules.
7. **Two kinds of stage, one model.** A judgment stage reads and decides.
   A deterministic stage says "run this script, do not improvise". Both
   are a folder with a `rules.md`; the difference is what the rules say.
8. **Optional stages never block the main path.** They run only when
   their input is present, and the next stage reads the earlier file if
   the optional one did not run.
9. **Run-report discipline.** One `## Stage NN — <date>` section per stage
   attempt, appended, never rewritten. It records what was done and why:
   counts, scope decisions, judgment calls, anomalies, what went wrong on
   the way. Written to be true, never tuned to match expectations.
10. **Open judgment calls are recorded as questions.** A question a human
    can answer without the source document, with a suggested resolution
    and an action (decide / confirm). Not buried in prose.
11. **`soul.md` is identity; `rules.md` is the job.** The soul holds who
    the agent is, its style and standing constraints. A stage's rules hold
    one stage's job. The soul is not repeated in every stage.
12. **The trail stays on disk.** Failed attempts, intermediate files and
    scripts the agent wrote are not cleaned up. They are what a human
    reads to find out what happened.

What does not carry over from the archive: the Claude Code invocation
lines, the requirements-extraction domain (`REQ-`/`INF-` ids, the taxonomy),
and the `comparisons/` sets. Those were one pipeline's content, not the
house style.
