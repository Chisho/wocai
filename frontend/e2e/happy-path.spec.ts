/**
 * SPEC §13's browser test: drop input → drag an agent out of the Palette
 * capsule on the canvas → wire agent → declare an output in its template
 * through the inspector's OutputsEditor (never created from the canvas —
 * D2) → run with the fake Copilot → the docked Output turns from a
 * placeholder into a resolved file → opening it shows the produced content
 * in a floating file window (D8) → Pass 8: a stage run from the stage row's
 * Run icon → Save a copy of the Output's file, which shows in the Files
 * panel as "Not on canvas".
 *
 * Runs against backend/tests/e2e_backend.py: a temporary root, and the
 * fake Copilot (backend/tests/fake_copilot.py) in its policy mode, which
 * reads each prompt file. A stage prompt makes it write `out.md` in the run
 * folder and run `wocai finish-stage`; an Assistant turn that asks "Add a
 * stage <name> to <agent>" makes it run `wocai add-node`; another turn gets
 * the reply "Hello from the fake Copilot.". No Copilot request is spent,
 * and the repository's config/, config-copilot/ and projects/ are never
 * touched.
 *
 * The Palette is collapsed by default (Phase 9, Palette.md): its capsule sits
 * in the canvas card's top-left corner. `dragCapsuleItemToCanvas` (in `helpers.ts`) fires
 * `dragstart` on the capsule's real `[data-testid=palette-*]` button (so
 * `paletteItems.ts`'s own `startPaletteDrag` writes the `DataTransfer`) and
 * `dragenter`/`dragover`/`drop` on the React Flow pane, sharing one
 * `DataTransfer`. It stops short of an OS-level native drag (Chromium
 * headless cannot deliver one through Playwright's mouse API).
 */
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test } from '@playwright/test'

import { BACKEND, center, createProject, dragCapsuleItemToCanvas, dropFileOnCanvas, settledBox } from './helpers'

// The default 1280 px viewport leaves the canvas narrow between the Inspector and the Assistant: too narrow for three nodes side by side.
test.use({ viewport: { width: 1920, height: 1080 } })

test('the first-run check finds the fake Copilot, and the picker shows', async ({ page }) => {
  // The first-run page is the Copilot check (SPEC §14): it shows only when
  // `copilot --version` fails. The fake answers it, so the picker shows.
  const checked = page.waitForResponse((r) => r.url().endsWith('/api/copilot/check'))
  await page.goto('/')
  const result = await (await checked).json()
  expect(result).toMatchObject({ found: true, version: '1.2.3' })
  await expect(page.getByPlaceholder('New project name')).toBeVisible()

  // Settings → Copilot → "Check Copilot" runs the same check again.
  await page.getByRole('button', { name: 'Settings' }).click()
  await page.getByRole('navigation', { name: 'Settings sections' }).getByRole('button', { name: 'Copilot' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Copilot' })).toBeVisible()
  await page.getByRole('button', { name: 'Check Copilot', exact: true }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Found Copilot CLI 1.2.3' })).toBeVisible()
})

test('drop input → wire agent → run → output node appears', async ({ page }) => {
  page.on('dialog', (dialog) => {
    // window.prompt for the agent's and the stage's name.
    void dialog.accept(dialog.message().startsWith('Agent') ? 'extractor' : 'extract')
  })
  await page.goto('/')
  // The fake Copilot answers the first-run check, so the check page does
  // not show; the picker does.
  await expect(page.getByPlaceholder('New project name')).toBeVisible()
  await page.getByPlaceholder('New project name').fill('e2e')
  await page.getByTestId('project-create').click()
  await expect(page.getByTestId('canvas')).toBeVisible()
  // Phase 9: the Palette starts collapsed, as a capsule on the canvas.
  await expect(page.getByRole('toolbar', { name: 'Palette' })).toBeVisible()

  // 1. Drop an input (an OS file drop — the one drag with no in-page source,
  // so it stays a synthetic DataTransfer rather than a real drag).
  const canvas = await center(page, '[data-testid=canvas]')
  await dropFileOnCanvas(page, { x: canvas.x - 250, y: canvas.y }, [{ name: 'data.csv', text: 'a,b\n1,2\n' }])
  const input = page.locator('[data-node-type=input]')
  await expect(input).toContainText('data.csv')

  // 2. Drag an agent out of the Palette capsule and onto empty canvas, right of
  // the input (`dragCapsuleItemToCanvas`): `dragstart` on the capsule's own
  // button, `dragenter`/`dragover`/`drop` on the React Flow pane. The canvas opens
  // on the first node at 100 % (`canvas/fitOnOpen.ts`), so zoom out first:
  // at that zoom the agent's compound card would not fit beside it once its
  // stage row and output row are added below.
  for (let i = 0; i < 3; i++) await page.getByRole('button', { name: 'zoom out' }).click()
  const inputBox = await settledBox(page, '[data-node-type=input]')
  await dragCapsuleItemToCanvas(page, 'palette-agent', { x: inputBox.x + inputBox.width + 120, y: inputBox.y })
  const agent = page.locator('[data-node-type=agent]')
  await expect(agent).toContainText('extractor')

  // 3. Wire input → agent through the UI: a handle drag.
  const from = await center(page, '[data-node-type=input] .react-flow__handle-right')
  const to = await center(page, '[data-node-type=agent] .react-flow__handle-left')
  await page.mouse.move(from.x, from.y)
  await page.mouse.down()
  await page.mouse.move(to.x, to.y, { steps: 12 })
  await page.mouse.up()
  await expect(page.locator('.react-flow__edge')).toHaveCount(1)

  // 4. One stage: drag the capsule's Stage onto the agent node itself (the same
  // drag as step 2) — a workflow is never a node of its
  // own (D1); its stages are rows of the agent's own compound node.
  await dragCapsuleItemToCanvas(page, 'palette-stage', await center(page, '[data-node-type=agent]'))
  await expect(agent).toContainText('10-extract')

  // 5. Declare the output template (D2 — an Output is never created from
  // the canvas; it comes from the agent's output template, edited here
  // through the inspector's minimal list editor). No Copilot model is set:
  // a run needs none (the app default, or Copilot's own).
  // Clicks the agent's own header (D1), not the card's bounding-box center:
  // that center can now land on the stage row below it, which is separately
  // clickable (it selects the stage instead, for its own rules.md — SPEC
  // §4's "click to select" applies per-row).
  await agent.locator('.wf-agent-header').click()
  await page.getByTestId('output-add').click()
  await page.getByTestId('output-name-0').fill('out.md')
  await page.getByTestId('output-save').click()

  // 6. Exactly one agent node — the workflow node from SPEC §2 is gone
  // (CR-006): the stage and the Output both dock inside this one card. The
  // declared Output shows up as a placeholder before any run has produced it
  // (D2/D3 — "placeholder Outputs are legitimate").
  await expect(page.locator('[data-node-type=agent]')).toHaveCount(1)
  const output = page.locator('[data-node-type=output]')
  await expect(output).toContainText('out.md', { timeout: 10_000 })
  await expect(output).toHaveClass(/wocai-node-placeholder/)
  await expect(output).toContainText('not produced yet')

  // 7. Run.
  await page.getByTestId('run-button').click()

  // 8. The output row resolves — a real file, no longer a placeholder.
  await expect(output).not.toHaveClass(/wocai-node-placeholder/, { timeout: 30_000 })
  // The Runs panel lists the run and its end (BUG-023 fixed: an HTTP
  // response with a live snapshot cannot overwrite a terminal one that a
  // run.changed frame already wrote).
  await page.locator('.dv-tab', { hasText: /^Runs$/ }).click()
  await expect(page.getByTestId('runs-panel')).toContainText('Finished', { timeout: 30_000 })
  // The Console shows the log of the same run: the stage, and the message
  // of the fake Copilot.
  await page.locator('.dv-tab', { hasText: /^Console$/ }).click()
  const runConsole = page.getByTestId('console')
  await expect(runConsole).toContainText('10-extract', { timeout: 30_000 })
  await expect(runConsole).toContainText('I write out.md.')

  // The stage ended through `wocai finish-stage`, not by a Copilot that
  // only stopped.
  const runs = await page.request.get(`${BACKEND}/api/projects/e2e/runs`).then((r) => r.json())
  expect(runs.runs[0].status).toBe('finished')
  expect(runs.runs[0].stages[0].ended_by).toBe('finish_stage')

  // 9. Open the resolved Output in a floating file window (D8): the docked
  // row's own double-click action, over `AgentNode.tsx`'s `OutputRow`. The
  // window is rendered through a portal onto `document.body` (D8: "over the
  // whole shell"), so it is found by its own testid, not inside the canvas.
  await output.dblclick()
  const win = page.locator('[data-testid^="file-window-"]')
  await expect(win).toHaveCount(1)
  await expect(win).toContainText('out.md')
  await expect(win).toContainText('Done.')

  // 10. Close it.
  await win.getByRole('button', { name: 'Close' }).click()
  await expect(win).toHaveCount(0)

  // 11. Pass 8: a stage run. The Run icon of the stage row starts it; the
  // Runs panel shows the run with its stage badge, and the run ends. The
  // only stage is the first one, so the run has no source.
  await page.getByRole('button', { name: 'Run stage 10-extract alone', exact: true }).click()
  // The Console is the active tab of its group since step 8.
  await page.locator('.dv-tab', { hasText: /^Runs$/ }).click()
  await expect(page.getByTestId('runs-panel').getByText('stage 10-extract')).toBeVisible({ timeout: 30_000 })
  await expect
    .poll(
      async () => {
        const all = await page.request.get(`${BACKEND}/api/projects/e2e/runs`).then((r) => r.json())
        return all.runs.find((run: { kind: string }) => run.kind === 'stage')?.status
      },
      { timeout: 30_000 },
    )
    .toBe('finished')

  // 12. Pass 8: Save a copy of the docked Output's file. The name has the
  // browser's local date and time.
  await output.dblclick()
  await expect(win).toHaveCount(1)
  await win.getByRole('button', { name: 'Save a copy' }).click()
  const saved = page.getByText(/Saved a copy as files\/out-\d{4}-\d{2}-\d{2}-\d{4}\.md\./)
  await expect(saved).toBeVisible()
  const copyPath = (await saved.textContent())?.match(/files\/out-\d{4}-\d{2}-\d{2}-\d{4}\.md/)?.[0]
  expect(copyPath).toBeTruthy()

  // 13. The copy is in the Files panel under files/ (where the panel opens),
  // marked "Not on canvas": a copy makes no node.
  const copyTile = page.getByTestId('files-panel').getByTestId(`file-tile-${copyPath}`)
  await expect(copyTile).toBeVisible()
  await expect(copyTile.getByRole('img', { name: 'Not on canvas' })).toBeVisible()
})

test('a stage folder with no node shows as a row, and "Add to canvas" gives it a node', async ({ page }) => {
  page.on('dialog', (dialog) => void dialog.accept(dialog.message().startsWith('Agent') ? 'extractor' : 'extract'))
  await page.goto('/')
  await createProject(page, 'e2e-folder')
  await dragCapsuleItemToCanvas(page, 'palette-agent', { x: 900, y: 400 })
  const agent = page.locator('[data-node-type=agent]')
  await expect(agent).toContainText('extractor')
  await dragCapsuleItemToCanvas(page, 'palette-stage', await center(page, '[data-node-type=agent]'))
  await expect(agent).toContainText('10-extract')

  // A folder made on the disk: the file watcher sees it, and it has no node.
  const runtime = await page.request.get(`${BACKEND}/api/runtime`).then((r) => r.json())
  const folder = join(runtime.projects_root, 'e2e-folder', 'agents', 'extractor', 'workflow', '30-extra')
  mkdirSync(folder)
  writeFileSync(join(folder, 'rules.md'), '# Extra\n')

  const row = page.getByTestId('stage-folder-30-extra')
  await expect(row).toContainText('Not on canvas', { timeout: 15_000 })
  await row.getByRole('button', { name: 'Add stage folder 30-extra to the canvas' }).click()
  await expect(row).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Run stage 30-extra alone', exact: true })).toBeAttached()
})

test("the Assistant's replies survive a reload", async ({ page }) => {
  // D10: the reply of a turn (here, the fake Copilot's final message to a
  // turn that asks for nothing that it knows) is saved with the turn, so it
  // is still there after a full reload —
  // which, since there is no client-side "current project" persistence
  // (`App.tsx` keeps `projectId` in React state only), means re-opening the
  // project from the picker again.
  await page.goto('/')
  await expect(page.getByPlaceholder('New project name')).toBeVisible()
  await page.getByPlaceholder('New project name').fill('e2e-assistant')
  await page.getByTestId('project-create').click()
  await expect(page.getByTestId('canvas')).toBeVisible()

  await page.getByPlaceholder('Ask the Assistant').fill('Say hi')
  await page.getByRole('button', { name: 'Send' }).click()

  await expect(page.locator('.turn-user')).toContainText('Say hi')
  const reply = page.locator('.turn-reply')
  await expect(reply).toHaveCount(1, { timeout: 30_000 })
  await expect(reply).toContainText('Hello from the fake Copilot.')

  await page.reload()
  const reopen = page.getByRole('button', { name: 'e2e-assistant', exact: true })
  await expect(reopen).toBeVisible()
  await reopen.click()
  await expect(page.getByTestId('canvas')).toBeVisible()

  // The turn comes back from `GET /assistant/turns` (via the socket's
  // resync on open, `api/ws.ts`), not from anything buffered client-side —
  // the server is authoritative (SPEC's non-negotiable). Exactly one reply,
  // not duplicated by the resync merging into an empty store.
  const replyAfterReload = page.locator('.turn-reply')
  await expect(replyAfterReload).toHaveCount(1, { timeout: 15_000 })
  await expect(replyAfterReload).toContainText('Hello from the fake Copilot.')
})

test('an Assistant turn adds a stage, and "Undo this turn" removes it', async ({ page }) => {
  // The agent is made through the API; the turn and its undo through the UI.
  const made = await page.request.post(`${BACKEND}/api/projects`, { data: { name: 'e2e-undo' } })
  expect(made.ok()).toBeTruthy()
  const agentMade = await page.request.post(`${BACKEND}/api/projects/e2e-undo/agents`, {
    data: { name: 'extractor', position: { x: 0, y: 0 } },
  })
  expect(agentMade.ok()).toBeTruthy()

  await page.goto('/')
  await page.getByRole('button', { name: 'e2e-undo', exact: true }).click()
  await expect(page.getByTestId('canvas')).toBeVisible()
  const agent = page.locator('[data-node-type=agent]')
  await expect(agent).toContainText('extractor')
  await expect(agent).not.toContainText('10-review')

  // The fake Copilot runs `wocai add-node --type stage --agent extractor
  // --name review`: the stage row appears on the canvas while the turn runs.
  await page.getByPlaceholder('Ask the Assistant').fill('Add a stage review to extractor')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(page.locator('.turn-reply')).toContainText('Added the stage review to the agent extractor.', {
    timeout: 30_000,
  })
  await expect(agent).toContainText('10-review')

  // The whole turn is one step of the history: its undo removes the stage.
  const footer = page.getByTestId('turn-footer')
  await footer.getByRole('button', { name: 'Undo this turn' }).click()
  await expect(agent).not.toContainText('10-review', { timeout: 15_000 })
  await expect(footer.getByText('Undone')).toBeVisible()
  // The folder of the stage is gone from the disk too.
  const listing = await page.request
    .get(`${BACKEND}/api/projects/e2e-undo/listing?path=${encodeURIComponent('agents/extractor/workflow')}`)
    .then((r) => r.json())
  expect(listing.entries.map((entry: { name: string }) => entry.name)).not.toContain('10-review')
})
