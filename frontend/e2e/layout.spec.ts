/**
 * Layout checks at every text size (BUG-043, BUG-044): the current folder in
 * the bar of the Files panel is not cut off, and the time of a Console line
 * stays on one line. Layout needs a real browser: jsdom has none. It runs
 * against backend/tests/e2e_backend.py and spends no Copilot request.
 */
import { expect, test } from '@playwright/test'

import { BACKEND, createProject, dragCapsuleItemToCanvas, center } from './helpers'

const TEXT_SIZES = ['small', 'default', 'large', 'larger'] as const

test.describe('layout at every text size', () => {
  for (const size of TEXT_SIZES) {
    test(`the folder name and the Console time fit at text size ${size}`, async ({ page }) => {
      await page.goto('/')
      await createProject(page, `layout-${size}`)
      // The attribute the appearance settings write, set here in the page
      // only: the user settings of the shared e2e backend stay as they are.
      await page.evaluate((value) => document.documentElement.setAttribute('data-text-size', value), size)

      // A Files panel of about 730 px: the main part is 150 px (the tree) less.
      const bar = page.locator('.wc-files-bar')
      await expect(bar).toBeVisible()
      await bar.evaluate((element) => {
        element.style.width = '580px'
        element.style.flex = 'none'
      })
      const crumbs = page.locator('.wc-crumbs')
      const cut = await crumbs.evaluate((element) => element.scrollWidth - element.clientWidth)
      expect(cut, 'the folder name is cut off').toBeLessThanOrEqual(0)

      // A deeper folder: the folders above may be cut with an ellipsis, the
      // name of the current folder never (its whole path is the tooltip).
      page.once('dialog', (dialog) => void dialog.accept('extractor'))
      await dragCapsuleItemToCanvas(page, 'palette-agent', await center(page, '[data-testid=canvas]'))
      await page.getByRole('button', { name: 'Open the folder extractor' }).click({ timeout: 15_000 })
      await page.locator('.wc-tree-name[title="agents/extractor/workflow"]').click({ timeout: 15_000 })
      await expect(page.locator('.wc-crumbs b')).toHaveText('workflow')
      await expect(crumbs).toHaveAttribute('title', 'agents/extractor/workflow')
      const name = await page.locator('.wc-crumbs b').evaluate((element) => {
        const box = element.getBoundingClientRect()
        const outer = element.closest('.wc-crumbs')!.getBoundingClientRect()
        return { whole: element.scrollWidth <= element.clientWidth, inside: box.right <= outer.right + 0.5 }
      })
      expect(name, 'the current folder name is cut off').toEqual({ whole: true, inside: true })

      // The time of a Console line: HH:MM:SS on one line.
      const lines = await page.evaluate(() => {
        const host = document.createElement('div')
        host.className = 'wc-console'
        host.style.width = '480px'
        host.innerHTML = '<div class="wc-line"><span class="t">11:42:36</span><span class="m">tool call</span></div>'
        document.body.append(host)
        const time = host.querySelector('.t') as HTMLElement
        const range = document.createRange()
        range.selectNodeContents(time)
        const tops = new Set(Array.from(range.getClientRects()).map((rect) => Math.round(rect.top)))
        host.remove()
        return tops.size
      })
      expect(lines, 'the time wraps').toBe(1)
    })

    test(`an over-long current folder name ends with an ellipsis inside the bar at text size ${size}`, async ({ page }) => {
      const project = `long-name-${size}`
      await page.goto('/')
      await createProject(page, project)
      await page.evaluate((value) => document.documentElement.setAttribute('data-text-size', value), size)
      const bar = page.locator('.wc-files-bar')
      await bar.evaluate((element) => {
        element.style.width = '580px'
        element.style.flex = 'none'
      })

      // A folder with a 120-character name under files/: wider than the bar.
      const folder = `files/${'long-folder-name-'.repeat(7)}`
      const made = await page.request.put(`${BACKEND}/api/projects/${project}/file?path=${encodeURIComponent(`${folder}/a.txt`)}`, {
        data: { text: 'x', base_sha: null },
      })
      expect(made.ok()).toBe(true)
      await page.locator(`.wc-tree-name[title="${folder}"]`).click({ timeout: 15_000 })
      const crumb = page.locator('.wc-crumbs b')
      await expect(crumb).toHaveAttribute('aria-current', 'page')
      await expect(crumb).toHaveText(folder.split('/')[1])
      const cut = await crumb.evaluate((element) => ({
        cut: element.scrollWidth > element.clientWidth,
        ellipsis: getComputedStyle(element).textOverflow,
        // The right end of the name, where the ellipsis is, is inside the bar.
        inside: element.getBoundingClientRect().right <= element.closest('.wc-crumbs')!.getBoundingClientRect().right + 0.5,
      }))
      expect(cut, 'the name is cut with an ellipsis, inside the bar').toEqual({ cut: true, ellipsis: 'ellipsis', inside: true })
    })
  }
})
