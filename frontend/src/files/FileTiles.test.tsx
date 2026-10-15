import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ListingEntry } from '../api/types'
import { FileTiles, type TileHandlers } from './FileTiles'

const entry = (name: string): ListingEntry => ({
  name,
  path: `files/${name}`,
  kind: 'file',
  size: 10,
  modified_at: '2026-10-01T10:00:00Z',
  items: null,
})

const ENTRIES = ['a.csv', 'b.csv', 'c.csv', 'd.csv'].map(entry)
const MARKS = { notOnCanvas: new Set<string>(), notDeclared: new Set<string>() }

const handlers = (): TileHandlers => ({ onSelect: vi.fn(), onOpen: vi.fn(), onMenu: vi.fn() })

function show(view: 'grid' | 'list', selected: string[] = []) {
  return (
    <FileTiles
      projectId="demo"
      entries={ENTRIES}
      view={view}
      marks={MARKS}
      selected={new Set(selected)}
      showFolder={false}
      handlers={handlers()}
    />
  )
}

const options = () => screen.getAllByRole('option')
const tabStops = () => options().filter((option) => option.tabIndex === 0)

afterEach(cleanup)

describe.each(['grid', 'list'] as const)('FileTiles, %s', (view) => {
  it('is one Tab stop: the first tile, when none is selected', () => {
    render(show(view))
    expect(tabStops()).toEqual([options()[0]])
  })

  it('gives the Tab stop to the first selected tile', () => {
    render(show(view, ['files/c.csv']))
    expect(tabStops()).toEqual([options()[2]])
  })

  it('moves the focus with the arrow keys, Home and End, and the Tab stop follows it', () => {
    render(show(view))
    options()[0].focus()
    fireEvent.keyDown(options()[0], { key: 'ArrowDown' })
    expect(document.activeElement).toBe(options()[1])
    expect(tabStops()).toEqual([options()[1]])
    fireEvent.keyDown(options()[1], { key: 'End' })
    expect(document.activeElement).toBe(options()[3])
    fireEvent.keyDown(options()[3], { key: 'ArrowDown' })
    expect(document.activeElement).toBe(options()[3])
    fireEvent.keyDown(options()[3], { key: 'Home' })
    expect(document.activeElement).toBe(options()[0])
    fireEvent.keyDown(options()[0], { key: 'ArrowUp' })
    expect(document.activeElement).toBe(options()[0])
  })

  it('keeps Enter and Space for open and select', () => {
    const onOpen = vi.fn()
    const onSelect = vi.fn()
    render(
      <FileTiles
        projectId="demo"
        entries={ENTRIES}
        view={view}
        marks={MARKS}
        selected={new Set()}
        showFolder={false}
        handlers={{ onSelect, onOpen, onMenu: vi.fn() }}
      />,
    )
    fireEvent.keyDown(options()[1], { key: 'Enter' })
    expect(onOpen).toHaveBeenCalledWith(ENTRIES[1])
    fireEvent.keyDown(options()[2], { key: ' ' })
    expect(onSelect).toHaveBeenCalledWith('files/c.csv', false)
  })
})
