import { useRef, type KeyboardEvent, type ReactNode } from 'react'

import { nextIndex } from './roving'

export interface SegmentOption<T extends string> {
  value: T
  label: ReactNode
  /** The tooltip, for a segment whose label is an icon or a short word. A
   *  segment whose label is not text takes it as its accessible name. */
  title?: string
}

/**
 * Two to five exclusive choices on a surface-3 track (SegmentedControl.md):
 * a radio group, one Tab stop; the arrow keys move the choice and the focus
 * together.
 */
export function SegmentedControl<T extends string>({
  label,
  options,
  value,
  onChange,
  disabled = false,
}: {
  label: string
  options: readonly SegmentOption<T>[]
  value: T
  onChange: (value: T) => void
  /** Every segment is off; the caller says why in a note near the control. */
  disabled?: boolean
}) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  const current = Math.max(0, options.findIndex((option) => option.value === value))

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (disabled) return
    const next = nextIndex(event.key, current, options.length)
    if (next === null) return
    event.preventDefault()
    onChange(options[next].value)
    buttons.current[next]?.focus()
  }

  return (
    <div className="wc-seg" role="radiogroup" aria-label={label} onKeyDown={onKeyDown}>
      {options.map((option, index) => (
        <button
          key={option.value}
          ref={(element) => {
            buttons.current[index] = element
          }}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          disabled={disabled}
          tabIndex={index === current ? 0 : -1}
          title={option.title}
          aria-label={typeof option.label === 'string' ? undefined : option.title}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}
