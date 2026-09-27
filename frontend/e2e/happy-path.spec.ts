/**
 * SPEC §13's browser test, Phase 6 shape (D1/D2/D3/D8): drop input → drag an
 * agent out of the palette panel, through the dockview shell, onto the
 * canvas panel → wire agent → declare an output in its template through the
 * inspector's OutputsEditor (never created from the canvas — D2) → run with
 * the fake LLM → the docked Output turns from a placeholder into a resolved
 * file → opening it shows the produced content in a floating file window
 * (D8). Runs against backend/tests/e2e_backend.py (a temporary root; the
 * scripted mock plays the agent). It never spends a token: the only model
 * entry in this world is `e2e-fake`, whose key is `e2e-not-a-real-key` and whose
 * base URL is the mock on localhost; the test asserts the run was made with
 * that entry. That the adapter sends the configured key to the configured
 * URL, and nothing else, is what backend/tests/test_model_adapter.py proves.
 * The repository's config/ and projects/ are never touched.
 *
 * D7 says a drag out of the palette "must survive dockview's drop overlay" —
 * `dragPaletteItemToCanvas` below is what actually drives that: `dragstart`
 * fires on the real `[data-testid=palette-*]` element (letting
 * `Palette.tsx`'s own handler write the `DataTransfer`), and
 * `dragenter`/`dragover`/`drop` fire on the React Flow pane inside the
 * canvas panel — a different dockview panel from the palette's
 * (`shell/Layout.tsx`), so the event genuinely crosses whatever markup
 * dockview puts between the two, rather than only bubbling within one
 * component's own DOM. It stops short of an OS-level native drag (Chromium
 * headless cannot reliably deliver one through Playwright's mouse API), and
 * only the browser's own protected-mode `getData()` restriction — which
 * applies to a real native drag session, not to a `DataTransfer` driven this
 * way — is left untested; see the exit-test record for what that leaves
 * open.
 *
 * A second test below (SPEC §15 item 6's "the Assistant's replies survive a
 * reload") covers D10 against the same mock: a plain, tool-less reply
 * (`agent_policy`'s fallback, since the Assistant's own system prompt never
 * carries the "run folder for this run is" text the stage policy keys on)
 * ends an Assistant turn immediately (`text_ends_loop=True`) and is
 * persisted as it happens, so it is still there after a full page reload.
 */
import { expect, test, type Page } from '@playwright/test'

const BACKEND = 'http://127.0.0.1:8701'

// The default 1280 px viewport leaves the canvas 340 px between the palette,
// the inspector and the Assistant dock — too narrow for three nodes side by
// side.
test.use({ viewport: { width: 1920, height: 1080 } })

/** For an OS file drop only (SPEC §4's "drop files from your computer"): there
 *  is no in-page source to drag from, so this is the one drag this file still
 *  synthesizes a whole `DataTransfer` for rather than driving it out of a
 *  real DOM element. */
async function dropFileOnCanvas(page: Page, at: { x: number; y: number }, files: { name: string; text: string }[]) {
  const dataTransfer = await page.evaluateHandle(
    (files) => {
      const dt = new DataTransfer()
      for (const f of files) dt.items.add(new File([f.text], f.name, { type: 'text/plain' }))
      return dt
    },
    files,
  )
  await page.dispatchEvent('[data-testid=canvas]', 'drop', { dataTransfer, clientX: at.x, clientY: at.y })
}

/**
 * A real drag out of the palette panel, onto the canvas panel, at the drop
 * point `at` — the fix this file owed the brief's "one drag from the palette
 * through dockview must survive dockview's drop overlay" (D7): the palette
 * and the canvas are two different dockview panels (`shell/Layout.tsx`'s
 * `components` map), so this is not just one element bubbling through its
 * own markup — the `dragstart` fires on the actual `[data-testid=palette-*]`
 * `<li>`, letting `Palette.tsx`'s own `onDragStart` populate the
 * `DataTransfer` (never written here directly), and `dragenter`/`dragover`/
 * `drop` all fire on the React Flow pane *inside the canvas panel's own DOM*
 * — the element actually under the drop point, once the event has crossed
 * whatever dockview elements sit between the two panels — sharing that same
 * `DataTransfer` handle throughout. `clientX`/`clientY` are metadata read by
 * `Canvas.tsx`'s own `onDrop` (`rf.screenToFlowPosition`); they need not
 * match the pane locator's own bounding box, the same way the previous
 * synthetic `dropOnCanvas` helper never required its blind dispatch target
 * to be at those coordinates either.
 */
async function dragPaletteItemToCanvas(page: Page, paletteTestId: string, at: { x: number; y: number }) {
  const dataTransfer = await page.evaluateHandle(() => new DataTransfer())
  const eventInit = { dataTransfer, bubbles: true, cancelable: true, clientX: at.x, clientY: at.y }
  await page.getByTestId(paletteTestId).dispatchEvent('dragstart', eventInit)
  const pane = page.locator('[data-testid=canvas] .react-flow__pane')
  await pane.dispatchEvent('dragenter', eventInit)
  await pane.dispatchEvent('dragover', eventInit)
  await pane.dispatchEvent('drop', eventInit)
}

type Box = { x: number; y: number; width: number; height: number }

/** The element's box once React Flow's viewport has stopped moving: the
 *  Controls' zoom is a d3 transition, so a box read right after a click can
 *  be one frame stale. */
async function settledBox(page: Page, selector: string): Promise<Box> {
  let previous = JSON.stringify(await page.locator(selector).boundingBox())
  for (;;) {
    await page.evaluate(() => new Promise(requestAnimationFrame))
    const next = JSON.stringify(await page.locator(selector).boundingBox())
    if (next === previous && next !== 'null') return JSON.parse(next) as Box
    previous = next
  }
}

async function center(page: Page, selector: string) {
  const box = await settledBox(page, selector)
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 }
}

test('the e2e backend names its own container for Open in VS Code', async ({ page }) => {
  // Phase 8A: the runtime the UI builds its links from is the e2e
  // container's, not the dev service's it was started from.
  const runtime = await page.request.get(`${BACKEND}/api/runtime`).then((r) => r.json())
  expect(runtime.container_name).toBe('wocai-e2e')
})

test('drop input → wire agent → run → output node appears', async ({ page }) => {
  page.on('dialog', (dialog) => {
    // window.prompt for the agent's and the stage's name.
    void dialog.accept(dialog.message().startsWith('Agent') ? 'extractor' : 'extract')
  })
  await page.goto('/')
  // The temp config holds a model and the Assistant's model, so the setup
  // screen must not show; the picker does.
  await expect(page.getByPlaceholder('New project name')).toBeVisible()
  await page.getByPlaceholder('New project name').fill('e2e')
  await page.getByTestId('project-create').click()
  await expect(page.getByTestId('canvas')).toBeVisible()

  // 0. Phase 8C: a new project starts its first sync. The Environment panel
  // (a tab of the bottom group) shows it end at Ready, with the one log it
  // wrote, before the run below needs the environment. The e2e backend's
  // worker installs offline from local test wheels.
  await page.locator('.dv-tab', { hasText: 'Environment' }).click()
  await expect(page.getByTestId('environment-badge')).toHaveText('Ready', { timeout: 60_000 })
  const envLogs = page.getByTestId('environment-log')
  await expect(envLogs).toHaveCount(1)
  await expect(envLogs).toContainText('sync ok')
  // Back to Runs: only the active tab of a group is rendered.
  await page.locator('.dv-tab', { hasText: 'Runs' }).click()

  // 1. Drop an input (an OS file drop — the one drag with no in-page source,
  // so it stays a synthetic DataTransfer rather than a real drag).
  const canvas = await center(page, '[data-testid=canvas]')
  await dropFileOnCanvas(page, { x: canvas.x - 250, y: canvas.y }, [{ name: 'data.csv', text: 'a,b\n1,2\n' }])
  const input = page.locator('[data-node-type=input]')
  await expect(input).toContainText('data.csv')

  // 2. Drag an agent out of the palette panel and onto empty canvas, right of
  // the input — a real drag through the dockview shell (`dragPaletteItemToCanvas`):
  // `dragstart` on the palette's own `<li>`, `dragenter`/`dragover`/`drop` on
  // the React Flow pane inside the (separate) canvas panel. The canvas opens
  // on the first node at 100 % (`canvas/fitOnOpen.ts`), so zoom out first:
  // at that zoom the agent's compound card would not fit beside it once its
  // stage row and output row are added below.
  for (let i = 0; i < 3; i++) await page.getByRole('button', { name: 'zoom out' }).click()
  const inputBox = await settledBox(page, '[data-node-type=input]')
  await dragPaletteItemToCanvas(page, 'palette-agent', { x: inputBox.x + inputBox.width + 120, y: inputBox.y })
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

  // 4. One stage: drag a palette Stage onto the agent node itself (the same
  // real palette→canvas drag as step 2) — a workflow is never a node of its
  // own (D1); its stages are rows of the agent's own compound node.
  await dragPaletteItemToCanvas(page, 'palette-stage', await center(page, '[data-node-type=agent]'))
  await expect(agent).toContainText('10-extract')

  // 5. Choose the model and declare the output template (D2 — an Output is
  // never created from the canvas; it comes from the agent's output
  // template, edited here through the inspector's minimal list editor).
  // Clicks the agent's own header (D1), not the card's bounding-box center:
  // that center can now land on the stage row below it, which is separately
  // clickable (it selects the stage instead, for its own rules.md — SPEC
  // §4's "click to select" applies per-row).
  await agent.locator('.wf-agent-header').click()
  await page.getByTestId('agent-model-select').selectOption('e2e-fake')
  await page.getByTestId('output-add').click()
  await page.getByTestId('output-name-0').fill('report.md')
  await page.getByTestId('output-save').click()

  // 6. Exactly one agent node — the workflow node from SPEC §2 is gone
  // (CR-006): the stage and the Output both dock inside this one card. The
  // declared Output shows up as a placeholder before any run has produced it
  // (D2/D3 — "placeholder Outputs are legitimate").
  await expect(page.locator('[data-node-type=agent]')).toHaveCount(1)
  const output = page.locator('[data-node-type=output]')
  await expect(output).toContainText('report.md', { timeout: 10_000 })
  await expect(output).toHaveClass(/wocai-node-placeholder/)
  await expect(output).toContainText('not produced yet')

  // 7. Run.
  await page.getByTestId('run-button').click()

  // 8. The output row resolves — a real file, no longer a placeholder.
  await expect(output).not.toHaveClass(/wocai-node-placeholder/, { timeout: 30_000 })
  // The run monitor lists the run and its final status (BUG-023 fixed: an
  // HTTP response carrying a live snapshot can no longer overwrite a
  // terminal one a run.changed frame already wrote).
  await expect(page.locator('.run-monitor')).toContainText('finished', { timeout: 30_000 })

  // The run's record names the model entry it ran with: `e2e-fake`, the
  // mock-backed entry with the fake key. Where a call went and what key it
  // carried is the adapter's contract, pinned in test_model_adapter.py.
  const runs = await page.request.get(`${BACKEND}/api/projects/e2e/runs`).then((r) => r.json())
  expect(runs.runs[0].status).toBe('finished')
  expect(runs.runs[0].model.label).toBe('e2e-fake')

  // 9. Open the resolved Output in a floating file window (D8): the docked
  // row's own double-click action, over `AgentNode.tsx`'s `OutputRow`. The
  // window is rendered through a portal onto `document.body` (D8: "over the
  // whole shell"), so it is found by its own testid, not inside the canvas.
  await output.dblclick()
  const win = page.locator('[data-testid^="file-window-"]')
  await expect(win).toHaveCount(1)
  await expect(win).toContainText('report.md')
  await expect(win).toContainText('Done.')

  // 10. Close it.
  await win.getByRole('button', { name: 'Close' }).click()
  await expect(win).toHaveCount(0)
})

test("the Assistant's replies survive a reload", async ({ page }) => {
  // D10: a reply between tool calls (here, the whole of it — a plain,
  // tool-less reply ends the turn immediately) used to live only in a
  // live `Step` and vanish on reload; `TurnRecord.messages` now persists
  // every reply as it happens, so it is still there after a full reload —
  // which, since there is no client-side "current project" persistence
  // (`App.tsx` keeps `projectId` in React state only), means re-opening the
  // project from the picker again.
  await page.goto('/')
  await expect(page.getByPlaceholder('New project name')).toBeVisible()
  await page.getByPlaceholder('New project name').fill('e2e-assistant')
  await page.getByTestId('project-create').click()
  await expect(page.getByTestId('canvas')).toBeVisible()

  await page.getByPlaceholder('Tell the Assistant what to build…').fill('Say hi')
  await page.getByRole('button', { name: 'Send' }).click()

  await expect(page.locator('.turn-user')).toContainText('Say hi')
  const reply = page.locator('.turn-reply')
  await expect(reply).toHaveCount(1, { timeout: 30_000 })
  await expect(reply).toContainText('Hello from the e2e mock.')

  await page.reload()
  const reopen = page.getByRole('button', { name: 'e2e-assistant' })
  await expect(reopen).toBeVisible()
  await reopen.click()
  await expect(page.getByTestId('canvas')).toBeVisible()

  // The turn comes back from `GET /assistant/turns` (via the socket's
  // resync on open, `api/ws.ts`), not from anything buffered client-side —
  // the server is authoritative (SPEC's non-negotiable). Exactly one reply,
  // not duplicated by the resync merging into an empty store.
  const replyAfterReload = page.locator('.turn-reply')
  await expect(replyAfterReload).toHaveCount(1, { timeout: 15_000 })
  await expect(replyAfterReload).toContainText('Hello from the e2e mock.')
})
