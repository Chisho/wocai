import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { SegmentedControl } from './SegmentedControl'

const OPTIONS = [
  { value: 'a', label: 'A' },
  { value: 'b', label: 'B' },
] as const

afterEach(() => cleanup())

describe('SegmentedControl', () => {
  it('a disabled control has every radio off, and an arrow key or a click changes nothing', () => {
    const onChange = vi.fn()
    render(<SegmentedControl label="Pick" options={OPTIONS} value="a" onChange={onChange} disabled />)
    const radios = screen.getAllByRole('radio') as HTMLButtonElement[]
    expect(radios.every((radio) => radio.disabled)).toBe(true)
    fireEvent.keyDown(radios[0], { key: 'ArrowRight' })
    fireEvent.click(radios[1])
    expect(onChange).not.toHaveBeenCalled()
  })

  it('an enabled control follows the arrow keys', () => {
    const onChange = vi.fn()
    render(<SegmentedControl label="Pick" options={OPTIONS} value="a" onChange={onChange} />)
    fireEvent.keyDown(screen.getByRole('radio', { name: 'A' }), { key: 'ArrowRight' })
    expect(onChange).toHaveBeenCalledWith('b')
  })
})
