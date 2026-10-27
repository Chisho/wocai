/**
 * Phase 9's browser exit test (the interface redesign): the appearance
 * settings apply at once and survive a reload; a file imported into one
 * project is imported into another, put on the canvas from the Files panel,
 * run by the fake Copilot, followed in the Console and read in the run report;
 * a pinned project shows its status on the picker. It runs against
 * backend/tests/e2e_backend.py (a temporary root; the fake Copilot plays the
 * stage) and spends no Copilot request.
 *
 * The selectors use the names the interface gives: the Settings controls,
 * the Files panel's "Not on canvas" filter, the region "Pinned" of the
 * picker, and `data-testid="file-tile-<path>"` on each tile. A dockview tab
 * is found by its text (`.dv-tab`), as in happy-path.spec.ts.
 */
import { expect, test, type Page } from '@playwright/test'

import { BACKEND, center, createProject, leaveProject, setUpFakeAgent } from './helpers'

// The default 1280 px viewport leaves the canvas narrow between the Inspector and the Assistant: too narrow for three nodes side by side.
test.use({ viewport: { width: 1920, height: 1080 } })

const dockTab = (page: Page, name: string) => page.locator('.dv-tab', { hasText: new RegExp(`^${name}$`) })

test.describe('Phase 9 redesign', () => {
  test('appearance applies at once and persists across a reload', async ({ page }) => {
    // A choice made before the user settings are loaded builds on the defaults and loses the
    // earlier choices; a busy backend (the specs run side by side) makes that load slow.
    const settingsLoaded = page.waitForResponse((r) => r.url().endsWith('/api/me/settings') && r.request().method() === 'GET')
    await page.goto('/')
    await settingsLoaded
    await page.getByRole('button', { name: 'Settings' }).click()
    // Settings opens on Appearance (the first section of its sidebar).
    await expect(page.getByRole('heading', { level: 1, name: 'Appearance' })).toBeVisible()
    // Each click sends one PATCH; the reload waits for all three answers.
    let answered = 0
    page.on('response', (r) => {
      if (r.url().endsWith('/api/me/settings') && r.request().method() === 'PATCH') answered += 1
    })
    for (const choice of ['Dark', 'Purple', 'Larger']) {
      await page.getByRole('radio', { name: choice, exact: true }).click()
    }
    const html = page.locator('html')
    await expect(html).toHaveAttribute('data-theme', 'dark')
    await expect(html).toHaveAttribute('data-accent', 'purple')
    await expect(html).toHaveAttribute('data-text-size', 'larger')

    // The values are the user's settings on the server: a reload keeps them,
    // once every save has been answered.
    await expect.poll(() => answered).toBe(3)
    await page.reload()
    await expect(html).toHaveAttribute('data-theme', 'dark')
    await expect(html).toHaveAttribute('data-accent', 'purple')
    await expect(html).toHaveAttribute('data-text-size', 'larger')

    // Leave the shared e2e backend as found.
    await page.request.patch(`${BACKEND}/api/me/settings`, {
      data: { appearance: { theme: 'auto', accent: 'blue', text_size: 'default' } },
    })
  })

  test('import from another project, place it, run, follow the Console, read the report', async ({ page }) => {
    await page.goto('/')
    await createProject(page, 'source-project')
    // Import from this computer into files/ (the Files panel opens on files/).
    await expect(page.getByTestId('files-panel')).toBeVisible()
    await page.getByLabel('Import files from this computer').setInputFiles({
      name: 'notes.md',
      mimeType: 'text/markdown',
      buffer: Buffer.from('# Notes\n'),
    })
    await expect(page.getByTestId('file-tile-files/notes.md')).toBeVisible()

    await leaveProject(page)
    await createProject(page, 'target-project')
    await expect(page.getByTestId('files-panel')).toBeVisible()
    await page.getByRole('button', { name: 'Import' }).click()
    await page.getByRole('menuitem', { name: 'From another project…' }).click()
    const sheet = page.getByRole('dialog', { name: 'Import from another project' })
    await sheet.getByRole('button', { name: 'source-project' }).click()
    await sheet.getByRole('checkbox', { name: /notes\.md/ }).click()
    await sheet.getByRole('button', { name: 'Import 1 file' }).click()
    await expect(sheet).toHaveCount(0)

    // An import makes no node: the file is "Not on canvas" until it is placed.
    await page.getByRole('radio', { name: 'Not on canvas' }).click()
    const tile = page.getByTestId('file-tile-files/notes.md')
    await expect(tile).toBeVisible()
    // The same drag as the Palette's: dragstart on the tile writes the
    // DataTransfer, the drop lands on the React Flow pane.
    const dataTransfer = await page.evaluateHandle(() => new DataTransfer())
    const at = await center(page, '[data-testid=canvas]')
    const eventInit = { dataTransfer, bubbles: true, cancelable: true, clientX: at.x - 250, clientY: at.y }
    await tile.dispatchEvent('dragstart', eventInit)
    const pane = page.locator('[data-testid=canvas] .react-flow__pane')
    await pane.dispatchEvent('dragenter', eventInit)
    await pane.dispatchEvent('dragover', eventInit)
    await pane.dispatchEvent('drop', eventInit)
    const input = page.locator('[data-node-type=input]')
    await expect(input).toContainText('notes.md')
    // Placed: it leaves the "Not on canvas" list.
    await expect(tile).toHaveCount(0)

    await setUpFakeAgent(page, '[data-node-type=input]')
    await page.getByTestId('run-button').click()

    // The Console follows the run: the stage starts, and its end is a line.
    await dockTab(page, 'Console').click()
    const runConsole = page.getByTestId('console')
    await expect(runConsole).toContainText('10-extract', { timeout: 30_000 })
    await expect(runConsole).toContainText('attempt 1 ended: finish_stage', { timeout: 30_000 })
    await dockTab(page, 'Runs').click()
    await expect(page.getByTestId('runs-panel')).toContainText('Finished', { timeout: 30_000 })

    // The run report: a Markdown file under the agent's run folder, read in a file window.
    await dockTab(page, 'Files').click()
    await page.getByRole('navigation', { name: 'Folders' }).getByRole('button', { name: 'agents', exact: true }).click()
    // The filter goes back to "All" when the scope changes.
    await expect(page.getByRole('radio', { name: 'All', exact: true })).toBeChecked()
    await page.getByRole('searchbox', { name: /^Search/ }).fill('run-report.md')
    const report = page.locator('[data-testid^="file-tile-agents/extractor/runs/"][data-testid$="/run-report.md"]')
    await expect(report).toHaveCount(1)
    await report.dblclick()
    const win = page.locator('[data-testid^="file-window-agents/extractor/runs/"]')
    await expect(win).toHaveCount(1)
    await expect(win.getByRole('heading', { level: 2 }).first()).toBeVisible()
  })

  // BUG-041: the file tiles of the import sheet are buttons. A long list
  // must keep the row height of each tile; jsdom has no layout, so only a
  // browser can show that the tiles do not overlap.
  test('the import sheet lays out a long list of files without overlapping tiles', async ({ page }) => {
    await page.goto('/')
    await createProject(page, 'many-source')
    await expect(page.getByTestId('files-panel')).toBeVisible()
    const files = Array.from({ length: 120 }, (_, index) => ({
      name: `file-${String(index).padStart(3, '0')}.md`,
      mimeType: 'text/markdown',
      buffer: Buffer.from(`# ${index}
`),
    }))
    await page.getByLabel('Import files from this computer').setInputFiles(files)
    await expect(page.getByTestId('file-tile-files/file-119.md')).toBeVisible()

    await leaveProject(page)
    await createProject(page, 'many-target')
    await expect(page.getByTestId('files-panel')).toBeVisible()
    await page.getByRole('button', { name: 'Import' }).click()
    await page.getByRole('menuitem', { name: 'From another project…' }).click()
    const sheet = page.getByRole('dialog', { name: 'Import from another project' })
    await sheet.getByRole('button', { name: 'many-source' }).click()
    const tiles = sheet.getByRole('checkbox')
    await expect(tiles).toHaveCount(120)

    const boxes = await tiles.evaluateAll((nodes) =>
      nodes.map((node) => {
        const box = node.getBoundingClientRect()
        return { top: box.top, height: box.height }
      }),
    )
    const rowTops = [...new Set(boxes.map((box) => Math.round(box.top)))]
    expect(rowTops.length).toBeGreaterThan(1)
    const tileHeight = Math.min(...boxes.map((box) => box.height))
    expect(tileHeight).toBeGreaterThan(60)
    // The tops of adjacent rows are at least one tile height apart.
    for (let index = 1; index < rowTops.length; index += 1) {
      expect(rowTops[index] - rowTops[index - 1]).toBeGreaterThanOrEqual(tileHeight)
    }
  })

  test('a pinned project shows its status on the picker', async ({ page }) => {
    await page.goto('/')
    await createProject(page, 'pinned-one')
    await leaveProject(page)
    await page.getByRole('button', { name: 'Pin pinned-one' }).click()
    const pinned = page.getByRole('region', { name: 'Pinned' })
    await expect(pinned.getByRole('button', { name: 'pinned-one', exact: true })).toBeVisible()
    await expect(pinned.getByText('No runs yet')).toBeVisible()
    await page.getByRole('button', { name: 'Unpin pinned-one' }).click()
    await expect(page.getByRole('region', { name: 'Pinned' })).toHaveCount(0)
  })
})
