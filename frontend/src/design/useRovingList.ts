import { useCallback, useRef, useState, type FocusEvent, type KeyboardEvent } from 'react'

import { listIndex } from './roving'

/** The attribute that marks an item of the list and holds its key. */
export const ROVING_ATTR = 'data-roving'

/** The columns of a grid, from its computed style; one for any other box. */
function columnsOf(list: HTMLElement): number {
  const template = getComputedStyle(list).gridTemplateColumns
  return template && template !== 'none' ? template.split(' ').length : 1
}

const itemsOf = (list: HTMLElement) => Array.from(list.querySelectorAll<HTMLElement>(`[${ROVING_ATTR}]`))

/**
 * One Tab stop for a long list (up to 1,000 items). The item that had the
 * focus last takes the stop; with none, the first selected item; with none,
 * the first. The arrow keys, Home and End move the focus along the list
 * (`listIndex`: a grid moves by rows too). The list gets `listProps`, and
 * each item gets `tabIndexOf(key)` and `data-roving={key}`. Items must be
 * in the order of `keys`.
 */
export function useRovingList(keys: readonly string[], selected: (key: string) => boolean) {
  const list = useRef<HTMLElement | null>(null)
  const setList = useCallback((element: HTMLElement | null) => {
    list.current = element
  }, [])
  const [focused, setFocused] = useState<string | null>(null)
  const stop = (focused !== null && keys.includes(focused) ? focused : keys.find(selected)) ?? keys[0]

  const onFocus = (event: FocusEvent<HTMLElement>) => {
    const key = (event.target as HTMLElement).getAttribute(ROVING_ATTR)
    if (key !== null) setFocused(key)
  }

  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const target = event.target as HTMLElement
    const container = list.current
    if (!container || event.altKey || event.ctrlKey || event.metaKey || target.getAttribute(ROVING_ATTR) === null) return
    const items = itemsOf(container)
    const next = listIndex(event.key, items.indexOf(target), items.length, columnsOf(container))
    if (next === null) return
    event.preventDefault()
    items[next]?.focus()
  }

  /** Focus the item of `key`; false when the list has none. */
  const focusKey = (key: string): boolean => {
    const item = list.current ? itemsOf(list.current).find((candidate) => candidate.getAttribute(ROVING_ATTR) === key) : undefined
    item?.focus()
    return item !== undefined
  }

  return {
    listProps: { ref: setList, onKeyDown, onFocus },
    tabIndexOf: (key: string): 0 | -1 => (key === stop ? 0 : -1),
    focusKey,
    /** Focus the item that holds the Tab stop. */
    focusStop: (): boolean => stop !== undefined && focusKey(stop),
  }
}
