/**
 * Pass 5 (SPEC §4, security M5): export a project from the picker, import the
 * zip again, and find the new project open. Runs against
 * backend/tests/e2e_backend.py (a temporary root, the fake Copilot); no
 * Copilot request is spent. The project is made through the API, the
 * transfer is driven through the real UI: the Export dialog and its
 * download link, then the hidden file input of "Import project…" and its
 * confirm dialog.
 *
 * The export area is in the e2e backend's temporary folder.
 */
import { expect, test } from '@playwright/test'

import { BACKEND } from './helpers'

test('export a project, import it, the new project opens', async ({ page }) => {
  const api = `${BACKEND}/api`
  const made = await page.request.post(`${api}/projects`, { data: { name: 'share-me' } })
  expect(made.ok()).toBeTruthy()
  const agent = await page.request.post(`${api}/projects/share-me/agents`, {
    data: { name: 'x', position: { x: 0, y: 0 } },
  })
  expect(agent.ok()).toBeTruthy()
  // The Copilot model of the agent is in agent.json: it goes with the project.
  const model = await page.request.patch(`${api}/projects/share-me/agents/x/settings`, {
    data: { model: 'gpt-5' },
  })
  expect(model.ok()).toBeTruthy()
  // Exactly one script: the dialog of the import counts it.
  const script = await page.request.post(`${api}/projects/share-me/scripts`, {
    data: { owner: 'agents/x/workspace', name: 'tool', position: { x: 0, y: 200 } },
  })
  expect(script.ok()).toBeTruthy()

  await page.goto('/')
  await page.getByRole('button', { name: 'Export share-me' }).click()
  // The server builds the zip first: under the load of the other specs, that takes time.
  await expect(page.getByText(/Size:/)).toBeVisible({ timeout: 30_000 })
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: 'Download' }).click(),
  ])
  expect(download.suggestedFilename()).toBe('share-me.zip')
  const file = await download.path()

  // The Export dialog closes itself after the download; the picker is back.
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.getByTestId('project-import-input').setInputFiles(file)
  await expect(page.getByText('This file holds 1 script.', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: 'Import', exact: true }).click()
  await expect(page.getByText('Imported as "share-me-2"', { exact: false })).toBeVisible()

  // The new project opens, with the agent and its Copilot model.
  await expect(page.getByTestId('canvas')).toBeVisible()
  await expect(page.getByTestId('project-switcher-button')).toHaveText('share-me-2')
  await expect(page.locator('[data-node-type=agent]')).toHaveCount(1)
  const imported = await page.request.get(`${api}/projects/share-me-2/agents/x/settings`).then((r) => r.json())
  expect(imported.model).toBe('gpt-5')
})
