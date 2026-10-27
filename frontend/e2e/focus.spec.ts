/**
 * Keyboard focus rings (BUG-042): the title of a panel group with one panel
 * and the message box of the Assistant show the same accent ring as every
 * other control. A ring is a matter of layout and cascade, so it needs a real
 * browser. It runs against backend/tests/e2e_backend.py and spends no Copilot request.
 */
import { expect, test, type Page } from '@playwright/test'

import { createProject } from './helpers'

/** The outline of the "Add" button of the message box with the keyboard focus: the reference ring. */
async function referenceRing(page: Page) {
  await page.getByPlaceholder('Ask the Assistant').focus()
  await page.keyboard.press('Tab')
  const add = page.locator('.wc-composer').getByRole('button', { name: 'Add', exact: true })
  await expect(add).toBeFocused()
  return add.evaluate((element) => {
    const style = getComputedStyle(element)
    return { width: style.outlineWidth, style: style.outlineStyle, color: style.outlineColor }
  })
}

test.describe('focus rings (BUG-042)', () => {
  test('a panel title and the message box show the accent ring', async ({ page }) => {
    await page.goto('/')
    await createProject(page, 'focus-rings')
    const ring = await referenceRing(page)
    expect(ring.style).toBe('solid')

    for (const title of ['Files', 'Assistant']) {
      const tab = page.locator('.dv-tab', { hasText: title }).first()
      await tab.focus()
      await page.keyboard.press('Shift+Tab')
      await page.keyboard.press('Tab')
      await expect(tab).toBeFocused()
      const shown = await tab.evaluate((element) => {
        const after = getComputedStyle(element, '::after')
        const own = element.getBoundingClientRect()
        const clip = element.parentElement!.getBoundingClientRect()
        const text = getComputedStyle(element)
        return {
          width: after.outlineWidth,
          style: after.outlineStyle,
          color: after.outlineColor,
          // The ring is whole (the tab strip does not cut it) and the title is not under it.
          inside: own.left >= clip.left - 0.5 && own.right <= clip.right + 0.5,
          room: parseFloat(text.paddingLeft),
        }
      })
      expect(shown, `the ring of the ${title} title`).toMatchObject({ width: ring.width, style: ring.style, color: ring.color, inside: true })
      expect(shown.room, `room for the ring of the ${title} title`).toBeGreaterThanOrEqual(4)
    }

    await page.getByPlaceholder('Ask the Assistant').focus()
    const box = await page.locator('.wc-composer').evaluate((element) => {
      const style = getComputedStyle(element)
      return { width: style.outlineWidth, style: style.outlineStyle, color: style.outlineColor }
    })
    expect(box).toEqual(ring)
  })
})
