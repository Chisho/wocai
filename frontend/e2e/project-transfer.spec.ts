/**
 * Pass 5 (SPEC §4, security M5): export a project from the picker, import the
 * zip again, and find the new project open and not synced. Runs against
 * backend/tests/e2e_backend.py (a temporary root, the scripted mock model);
 * no token is spent. The project is made through the API, the transfer is
 * driven through the real UI: the Export dialog and its download link, then
 * the hidden file input of "Import project…" and its confirm dialog.
 *
 * The export area is the backend's default, `/tmp/wocai-exports` inside the
 * e2e container: a folder that the app makes itself and can write to.
 */
import { expect, test } from '@playwright/test'

import { BACKEND } from './helpers'

test('export a project, import it, the new project opens and is not synced', async ({ page }) => {
  const api = `${BACKEND}/api`
  const made = await page.request.post(`${api}/projects`, { data: { name: 'share-me' } })
  expect(made.ok()).toBeTruthy()
  const agent = await page.request.post(`${api}/projects/share-me/agents`, {
    data: { name: 'x', position: { x: 0, y: 0 } },
  })
  expect(agent.ok()).toBeTruthy()
  const model = await page.request.patch(`${api}/projects/share-me/agents/x/settings`, {
    data: { model: 'e2e-fake' },
  })
  expect(model.ok()).toBeTruthy()
  // Exactly one script: the dialog of the import counts it.
  const script = await page.request.post(`${api}/projects/share-me/scripts`, {
    data: { owner: 'agents/x/workspace', name: 'tool', position: { x: 0, y: 200 } },
  })
  expect(script.ok()).toBeTruthy()

  // A new project starts its first sync; the export waits for it to end, so
  // the zip is not built while the worker writes the environment.
  await expect
    .poll(async () => (await page.request.get(`${api}/projects/share-me/environment`).then((r) => r.json())).state, {
      timeout: 60_000,
    })
    .toBe('ready')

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

  // The new project opens; the import starts no Sync, so its environment is not synced.
  await expect(page.getByTestId('canvas')).toBeVisible()
  await expect(page.getByTestId('project-switcher-button')).toHaveText('share-me-2')
  await page.locator('.dv-tab', { hasText: 'Environment' }).click()
  await expect(page.getByTestId('environment-badge')).toHaveText('Not synced')
})
