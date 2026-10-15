/**
 * Layout checks at every text size (BUG-043, BUG-044): the current folder in
 * the bar of the Files panel is not cut off, and the time of a Console line
 * stays on one line. Layout needs a real browser: jsdom has none. It runs
 * against backend/tests/e2e_backend.py and spends no token.
 */
import { expect, test } from '@playwright/test'

import { createProject } from './helpers'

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
  }
})
