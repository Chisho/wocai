### Task 14: Security review, browser exit test, SPEC CR-011, docs, exit record

**Agent:** security-expert (Step 1, read-only), then the main session.

**Files:**
- Create: `frontend/e2e/redesign.spec.ts`, `.docs/plans/phase-9-exit-test.md`
- Modify: `Wocai/SPEC.md` (§3, §4, §6, §8, §9, §15), `Wocai/USER-GUIDE.md`, `.docs/architecture.md`, `.claude/CLAUDE.md`, `.docs/todo.md`, `.docs/todo_done.md`, `.docs/design-system/` (`brand.md`, `tokens.json` already changed in Task 1, `components/StateIndicators.md`, `components/FileManager.md`, `components/Workspace.md`, `components/SettingsSheet.md`, `components/Composer.md`, `components/WorkingIndicator.md`)

**Interfaces:**
- Consumes: every earlier task.
- Produces: the exit record; CR-011 in `.docs/todo.md` (open until the user reviews it); TASK-074 in `todo_done.md`.

- [ ] **Step 1: Security review.** Invoke the security-expert agent on the branch diff (`git diff main...HEAD`). Ask it to check, in this order: Task 4 (`ImportFiles` with `into` and relative paths, `ImportFromProject`, `MoveFile`, the upload caps while streaming, `assert_import_target`, `assert_import_source`, links in the source project), Task 2 (the user id in a config path, `LAYOUT_MAX_BYTES`, mode 0600, memory with a key), Task 3 (`is_store_owned` in listing, index and range; the `/raw` cache header with `v`), Task 6 (the `user:` topic, the Origin check without `project`), Task 5 (redaction before a stream line is written), Task 11 (the Markdown `urlTransform`, raw HTML as text, the project-link resolution with `..`). Each finding it confirms gets a fix commit on the branch with its own test, then a re-check by the same agent. Record the findings and the fixes in the exit record.

- [ ] **Step 2: Write the browser exit test.** `frontend/e2e/redesign.spec.ts`, on the e2e backend (`backend/tests/e2e_backend.py`, the scripted mock model; no token is spent). Use the helpers and fixtures of `e2e/happy-path.spec.ts`.

```ts
import { expect, test } from '@playwright/test'

import { createProject, openProject, scriptMockAgent } from './helpers'

test.describe('Phase 9 redesign', () => {
  test('appearance applies at once and persists across a reload', async ({ page }) => {
    await page.goto('/')
    await page.getByRole('button', { name: 'Settings' }).click()
    await page.getByRole('tab', { name: 'Appearance' }).click()
    await page.getByRole('radio', { name: 'Dark' }).click()
    await page.getByRole('radio', { name: 'Purple' }).click()
    await page.getByRole('radio', { name: 'Larger' }).click()
    const html = page.locator('html')
    await expect(html).toHaveAttribute('data-theme', 'dark')
    await expect(html).toHaveAttribute('data-accent', 'purple')
    await expect(html).toHaveAttribute('data-text-size', 'larger')
    await page.reload()
    await expect(html).toHaveAttribute('data-accent', 'purple')
  })

  test('import from another project, place it, run, follow the Console, read the report', async ({ page }) => {
    await createProject(page, 'source-project')
    await page.getByTestId('files-import-input').setInputFiles({
      name: 'notes.md', mimeType: 'text/markdown', buffer: Buffer.from('# Notes\n'),
    })
    await createProject(page, 'target-project')
    await page.getByRole('button', { name: 'Import' }).click()
    await page.getByRole('menuitem', { name: 'From another project…' }).click()
    await page.getByRole('dialog').getByText('source-project').click()
    await page.getByRole('checkbox', { name: 'files/notes.md' }).check()
    await page.getByRole('dialog').getByRole('button', { name: 'Import' }).click()

    await page.getByRole('button', { name: 'Not on canvas' }).click()
    const tile = page.getByTestId('file-tile-files/notes.md')
    await tile.dragTo(page.getByTestId('canvas'))
    await expect(page.getByTestId('node-input-files/notes.md')).toBeVisible()

    await scriptMockAgent(page, 'target-project')
    await page.getByRole('button', { name: 'Run' }).first().click()
    const consolePanel = page.getByTestId('console')
    await expect(consolePanel.getByText(/10-/)).toBeVisible()
    await expect(consolePanel.getByText(/\[end\]|finished/)).toBeVisible({ timeout: 30_000 })

    await page.getByRole('treeitem', { name: 'agents' }).click()
    await page.getByTestId(/file-tile-.*run-report\.md/).first().dblclick()
    await expect(page.getByRole('dialog').getByRole('heading', { level: 2 }).first()).toBeVisible()
  })

  test('pinned project shows its status on the picker', async ({ page }) => {
    await createProject(page, 'pinned-one')
    await page.getByRole('button', { name: 'Projects' }).click()
    await page.getByRole('button', { name: 'Pin pinned-one' }).click()
    await expect(page.getByTestId('pinned-projects').getByText('No runs yet')).toBeVisible()
  })
})
```

Before you write it, read `e2e/happy-path.spec.ts`: if it has no `helpers` module, move its project-creation and mock-scripting code into `e2e/helpers.ts` (exports `createProject`, `openProject`, `scriptMockAgent`) and import it from both specs. Use the real test ids and accessible names that Tasks 7–13 gave; change the selectors above to match them, not the components.

- [ ] **Step 3: Run every suite.**

```
docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q
cd frontend && npm test && npm run lint && npm run build && npm run e2e
docker compose config -q && docker compose -f docker-compose.dev.yml config -q
```

Expected: all pass. Record the counts.

- [ ] **Step 4: Manual checks (the user's machine, with the user).** Ask the user before each step that changes their running app.
  1. Before the upgrade: move `config/assistant-memory.md` to `config/users/local/assistant-memory.md` (create the folder). Without this the app-wide memory is not read (R1; no migration code).
  2. `docker compose up -d --build`. Open the app: the setup flow or the picker shows; choose the Assistant's model again in Settings → Assistant (R2).
  3. Light, Dark and Automatic (switch the OS theme); each accent; each text size; the canvas and a code editor follow. With the OS "reduce motion" on, the running pulse and the spark do not move.
  4. The R19 shortcut results from Task 8 hold in Chromium and Firefox.
  5. Keyboard only: Tab reaches every toolbar control, the Palette capsule, the Files tiles, the Composer; each shows a focus ring.
  6. Import a folder from the computer into `files/`; import from another project; Undo removes the copies; a name clash gives `(2)` and a toast.
  7. One live agent run against the user's model (only with the user's approval for the token spend): the Console follows it; a crashing script's traceback shows as stderr lines; the Runs panel shows the cost when the model has prices.
  Record each result in the exit record.

- [ ] **Step 5: SPEC and design-system text.** Apply the rulings to `Wocai/SPEC.md`, add the 2026-10-<day> amendment paragraph that names CR-011, and correct the design-system notes:
  - §4: the context meter reads "the last request" (R6); the Files panel's import targets and sources, the caps, the folder rule (R9); thumbnails (R10); files outside the scopes (R13); the status wording (R14); the accent list (R15); the Palette details (R21); the Markdown meta line and the session-only view (R22); the shortcut fallbacks and the Esc rules (R19).
  - §6: the working indicator has no "Writing" state (R7); the model picker shows the URL host (R20); the cost is shown when a model has prices (R3).
  - §3: `run.log` continuation lines (R4); `config/users/<author id>/` holds `settings.json`, `layouts/`, `assistant-memory.md`, with id `local` until Phase 10 (R1).
  - §8: `ModelEntry.prices` (R3); the Assistant's model is a user setting (R2).
  - §15: Phase 9 built (date).
  - `.docs/design-system/`: `StateIndicators.md` (two motions, R7), `WorkingIndicator.md` (no Writing, R7), `Composer.md` (meter without a window, R6), `FileManager.md` (no drag onto a stage, R23; folder icons not in the accent, R15), `Workspace.md` (per user and project, R25), `SettingsSheet.md` (History editable, R18), `brand.md` (no `bundle.js`; budget example in tokens; the hover tokens, R16, R25), `tokens.json` `size-row` usage (no "Unplaced files", R25), `Palette.md` (the capsule cannot be hidden; the View menu switches collapsed and expanded, D6), `components.css` (the primary hover uses `--accent-fill-hover`, not `filter: brightness`, R16). Check that every `.wc-*` class in `frontend/src/app.css` has a user in `frontend/src` (D8); delete each one that has none. Add one line to `.docs/design-system/README.md`: these files changed after the copy; the Design System artifact must get the same changes.

- [ ] **Step 6: Docs.**
  - `Wocai/USER-GUIDE.md`: Appearance; the Files panel and import (targets, sources, caps, files outside the scopes are seen in VS Code); the Console; prices on a model; the one-time move of `assistant-memory.md` and the new choice of the Assistant's model.
  - `.docs/architecture.md`: `store/user_config.py`, `api/me.py`, the new routes, the `user:` topic, the frontend folders (`design/`, `files/`, `console/`, `markdown/`), the deleted tray and `RunMonitor`; remove the `runs/RunReport.tsx` line (it does not exist).
  - `.claude/CLAUDE.md`: status (Phase 9 built and exit-tested, the date, the exit record), the stack line (lucide-react, the token generator, `npm run gen:tokens`), the Context Files list (`phase-9-interface-redesign.md`, `phase-9-exit-test.md`).
  - `.docs/todo.md`: CR-011 with one item per ruling R1–R25 (open until the user reviews R6–R25); Phase 9 "complete"; tallies. `.docs/todo_done.md`: TASK-074 with the date and the exit record. CR-010's E1–E10 marked built.
  - `.docs/plans/phase-9-exit-test.md`: suites with counts, the security findings and fixes, the manual checks, the commits.
  - TASK-075's rollout steps in `todo.md` get one more line: `rm -rf ./config/users/local` (the Phase 9 user folder; its pins and layouts name projects that the rollout deletes).

- [ ] **Step 7: Commit** — `git commit -m "9: exit record, SPEC CR-011, docs"` (with the Co-Authored-By line).
