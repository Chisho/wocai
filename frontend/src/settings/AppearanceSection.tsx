import { useRef, type KeyboardEvent } from 'react'

import {
  ACCENTS,
  DEFAULT_APPEARANCE,
  TEXT_SIZES,
  type Accent,
  type Appearance,
  type TextSize,
  type Theme,
} from '../design/appearance'
import { nextIndex } from '../design/roving'
import { SegmentedControl, type SegmentOption } from '../design/SegmentedControl'
import { useUserSettingsReady, useUserStore } from '../store/userStore'
import { SettingsLoadNote } from './SettingsLoadNote'

const THEME_OPTIONS: readonly SegmentOption<Theme>[] = [
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
  { value: 'auto', label: 'Automatic' },
]

const ACCENT_LABELS: Readonly<Record<Accent, string>> = {
  blue: 'Blue',
  purple: 'Purple',
  pink: 'Pink',
  orange: 'Orange',
  green: 'Green',
  graphite: 'Graphite',
}

const TEXT_SIZE_LABELS: Readonly<Record<TextSize, string>> = {
  small: 'Small',
  default: 'Default',
  large: 'Large',
  larger: 'Larger',
}

const TEXT_SIZE_OPTIONS: readonly SegmentOption<TextSize>[] = TEXT_SIZES.map((value) => ({
  value,
  label: TEXT_SIZE_LABELS[value],
}))

/**
 * Settings → Appearance (AppearanceSettings.md): the theme, six accent
 * swatches and four text sizes. A change applies at once; there is no Save
 * button. The values are the user's settings on the server.
 */
export function AppearanceSection() {
  const appearance = useUserStore((s) => s.settings?.appearance ?? DEFAULT_APPEARANCE)
  const patch = useUserStore((s) => s.patch)
  const { ready } = useUserSettingsReady()
  const swatches = useRef<(HTMLButtonElement | null)[]>([])
  const accentIndex = Math.max(0, ACCENTS.indexOf(appearance.accent))

  const change = (next: Partial<Appearance>) => {
    void patch({ appearance: { ...appearance, ...next } })
  }

  const onSwatchKey = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!ready) return
    const next = nextIndex(event.key, accentIndex, ACCENTS.length)
    if (next === null) return
    event.preventDefault()
    change({ accent: ACCENTS[next] })
    swatches.current[next]?.focus()
  }

  return (
    <>
      <div className="form-group">
        <div className="form-row">
          <span className="form-label">Appearance</span>
          <SegmentedControl
            label="Appearance"
            options={THEME_OPTIONS}
            value={appearance.theme}
            disabled={!ready}
            onChange={(theme) => change({ theme })}
          />
        </div>
        <div className="form-row">
          <span className="form-label" id="appearance-accent">
            Accent color
          </span>
          <div className="swatches" role="radiogroup" aria-labelledby="appearance-accent" onKeyDown={onSwatchKey}>
            {ACCENTS.map((accent, index) => (
              <button
                key={accent}
                ref={(element) => {
                  swatches.current[index] = element
                }}
                type="button"
                role="radio"
                className={`swatch swatch-${accent}`}
                aria-checked={accent === appearance.accent}
                aria-label={ACCENT_LABELS[accent]}
                title={ACCENT_LABELS[accent]}
                disabled={!ready}
                tabIndex={index === accentIndex ? 0 : -1}
                onClick={() => change({ accent })}
              />
            ))}
          </div>
        </div>
        <div className="form-row">
          <span className="form-label">Text size</span>
          <SegmentedControl
            label="Text size"
            options={TEXT_SIZE_OPTIONS}
            value={appearance.text_size}
            disabled={!ready}
            onChange={(text_size) => change({ text_size })}
          />
        </div>
      </div>
      <SettingsLoadNote />
      <p className="form-note">
        A change applies at once. Wocai keeps these settings for you on the server, so they also apply in
        a different browser.
      </p>
    </>
  )
}
