import { afterEach, describe, expect, it } from 'vitest'

import { ACCENTS, DEFAULT_APPEARANCE, TEXT_SIZES, applyAppearance, currentTextSize } from './appearance'

const root = document.documentElement

afterEach(() => {
  for (const name of ['data-theme', 'data-accent', 'data-text-size']) root.removeAttribute(name)
})

describe('applyAppearance', () => {
  it('sets the theme, the accent and the text size on <html>', () => {
    applyAppearance({ theme: 'dark', accent: 'purple', text_size: 'larger' })
    expect(root.getAttribute('data-theme')).toBe('dark')
    expect(root.getAttribute('data-accent')).toBe('purple')
    expect(root.getAttribute('data-text-size')).toBe('larger')
  })

  it('removes data-theme for Automatic, so prefers-color-scheme decides', () => {
    applyAppearance({ theme: 'light', accent: 'green', text_size: 'small' })
    applyAppearance(DEFAULT_APPEARANCE)
    expect(root.hasAttribute('data-theme')).toBe(false)
    expect(root.getAttribute('data-accent')).toBe('blue')
    expect(root.getAttribute('data-text-size')).toBe('default')
  })

  it('writes to the root it is given, and only there', () => {
    const element = document.createElement('div')
    applyAppearance({ theme: 'light', accent: 'orange', text_size: 'large' }, element)
    expect(element.getAttribute('data-theme')).toBe('light')
    expect(element.getAttribute('data-accent')).toBe('orange')
    expect(root.hasAttribute('data-accent')).toBe(false)
  })
})

describe('the choices', () => {
  it('offers six accents and four text sizes; the default is Automatic, Blue, Default', () => {
    expect(ACCENTS).toEqual(['blue', 'purple', 'pink', 'orange', 'green', 'graphite'])
    expect(TEXT_SIZES).toEqual(['small', 'default', 'large', 'larger'])
    expect(DEFAULT_APPEARANCE).toEqual({ theme: 'auto', accent: 'blue', text_size: 'default' })
  })
})

describe('currentTextSize', () => {
  it('reads data-text-size, and gives the default for a missing or an unknown value', () => {
    expect(currentTextSize()).toBe('default')
    root.setAttribute('data-text-size', 'large')
    expect(currentTextSize()).toBe('large')
    root.setAttribute('data-text-size', 'huge')
    expect(currentTextSize()).toBe('default')
  })
})
