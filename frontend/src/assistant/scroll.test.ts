import { describe, expect, it } from 'vitest'

import { isNearTop, isPinnedToBottom, scrollTopAfterPrepend } from './scroll'

describe('isPinnedToBottom', () => {
  it('is pinned when the container is scrolled all the way down', () => {
    expect(isPinnedToBottom(560, 600, 40)).toBe(true)
  })

  it('is still pinned within the edge threshold', () => {
    expect(isPinnedToBottom(530, 600, 40)).toBe(true)
  })

  it('is not pinned once the user has scrolled up past the threshold', () => {
    expect(isPinnedToBottom(200, 600, 40)).toBe(false)
  })

  it('is pinned when everything fits without scrolling', () => {
    expect(isPinnedToBottom(0, 100, 200)).toBe(true)
  })
})

describe('isNearTop', () => {
  it('is near the top at scrollTop 0', () => {
    expect(isNearTop(0)).toBe(true)
  })

  it('is near the top within the edge threshold', () => {
    expect(isNearTop(30)).toBe(true)
  })

  it('is not near the top once scrolled well past it', () => {
    expect(isNearTop(200)).toBe(false)
  })
})

describe('scrollTopAfterPrepend', () => {
  it('shifts down by exactly the height the prepend added', () => {
    expect(scrollTopAfterPrepend(50, 1000, 1400)).toBe(450)
  })

  it('leaves scrollTop unchanged when nothing was actually added', () => {
    expect(scrollTopAfterPrepend(50, 1000, 1000)).toBe(50)
  })
})
