/**
 * Helpers shared by the browser specs. They drive the real UI of the e2e
 * backend (`backend/tests/e2e_backend.py`: a temporary root, a scripted mock
 * model); no token is spent.
 */
import { expect, type Page } from '@playwright/test'

export const BACKEND = 'http://127.0.0.1:8701'

/** For an OS file drop only (SPEC §4's "drop files from your computer"): there
 *  is no in-page source to drag from, so this is the one drag this file still
 *  synthesizes a whole `DataTransfer` for rather than driving it out of a
 *  real DOM element. */
export async function dropFileOnCanvas(page: Page, at: { x: number; y: number }, files: { name: string; text: string }[]) {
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
 * A drag out of the collapsed Palette's capsule, onto the canvas at `at`:
 * `dragstart` fires on the capsule's own button, so `paletteItems.ts` writes the
 * `DataTransfer`; `dragenter`/`dragover`/`drop` fire on the React Flow pane.
 * `clientX`/`clientY` are what `Canvas.tsx`'s `onDrop` reads.
 */
export async function dragCapsuleItemToCanvas(page: Page, paletteTestId: string, at: { x: number; y: number }) {
  const dataTransfer = await page.evaluateHandle(() => new DataTransfer())
  const eventInit = { dataTransfer, bubbles: true, cancelable: true, clientX: at.x, clientY: at.y }
  await page.getByTestId(paletteTestId).dispatchEvent('dragstart', eventInit)
  const pane = page.locator('[data-testid=canvas] .react-flow__pane')
  await pane.dispatchEvent('dragenter', eventInit)
  await pane.dispatchEvent('dragover', eventInit)
  await pane.dispatchEvent('drop', eventInit)
}

export type Box = { x: number; y: number; width: number; height: number }

/** The element's box once React Flow's viewport has stopped moving: the
 *  Controls' zoom is a d3 transition, so a box read right after a click can
 *  be one frame stale. */
export async function settledBox(page: Page, selector: string): Promise<Box> {
  let previous = JSON.stringify(await page.locator(selector).boundingBox())
  for (;;) {
    await page.evaluate(() => new Promise(requestAnimationFrame))
    const next = JSON.stringify(await page.locator(selector).boundingBox())
    if (next === previous && next !== 'null') return JSON.parse(next) as Box
    previous = next
  }
}

export async function center(page: Page, selector: string) {
  const box = await settledBox(page, selector)
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 }
}

/** From the picker: create a project and wait for its canvas. The picker is
 *  what `page.goto('/')` shows. */
export async function createProject(page: Page, name: string) {
  await page.getByPlaceholder('New project name').fill(name)
  await page.getByTestId('project-create').click()
  await expect(page.getByTestId('canvas')).toBeVisible()
  await expect(page.getByRole('toolbar', { name: 'Palette' })).toBeVisible()
}

/** From a project: back to the picker. */
export async function leaveProject(page: Page) {
  await page.getByRole('button', { name: 'Projects', exact: true }).click()
  await expect(page.getByPlaceholder('New project name')).toBeVisible()
}

/**
 * Give the canvas one agent ("extractor") with one stage ("10-extract") and
 * the output `report.md`, fed by the Input node `input`, on the mock model
 * `e2e-fake`. The mock plays the stage: it writes the report and finishes.
 * Leaves the agent selected, so the Inspector's Run button is on screen.
 */
export async function scriptMockAgent(page: Page, input: string) {
  page.once('dialog', (dialog) => void dialog.accept('extractor'))
  // The canvas opens on the first node at 100 %: zoom out, so that the agent's card fits beside it.
  for (let i = 0; i < 3; i++) await page.getByRole('button', { name: 'zoom out' }).click()
  const inputBox = await settledBox(page, input)
  await dragCapsuleItemToCanvas(page, 'palette-agent', { x: inputBox.x + inputBox.width + 120, y: inputBox.y })
  const agent = page.locator('[data-node-type=agent]')
  await expect(agent).toContainText('extractor')

  const from = await center(page, `${input} .react-flow__handle-right`)
  const to = await center(page, '[data-node-type=agent] .react-flow__handle-left')
  await page.mouse.move(from.x, from.y)
  await page.mouse.down()
  await page.mouse.move(to.x, to.y, { steps: 12 })
  await page.mouse.up()
  await expect(page.locator('.react-flow__edge')).toHaveCount(1)

  page.once('dialog', (dialog) => void dialog.accept('extract'))
  await dragCapsuleItemToCanvas(page, 'palette-stage', await center(page, '[data-node-type=agent]'))
  await expect(agent).toContainText('10-extract')

  await agent.locator('.wf-agent-header').click()
  await page.getByTestId('agent-model-select').selectOption('e2e-fake')
  await page.getByTestId('output-add').click()
  await page.getByTestId('output-name-0').fill('report.md')
  await page.getByTestId('output-save').click()
  await expect(page.locator('[data-node-type=output]')).toContainText('report.md', { timeout: 10_000 })
}
