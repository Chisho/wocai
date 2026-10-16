import { describe, expect, it } from 'vitest'

import { hiddenNamesNote } from './hiddenNames'

describe('hiddenNamesNote (SPEC §12)', () => {
  it('says nothing when no name is hidden', () => {
    expect(hiddenNamesNote(0)).toBeNull()
  })

  it('uses the singular for one name', () => {
    expect(hiddenNamesNote(1)).toBe('1 name hidden: the app cannot use it; rename it in VS Code')
  })

  it('uses the plural for more names', () => {
    expect(hiddenNamesNote(2)).toBe('2 names hidden: the app cannot use them; rename them in VS Code')
  })
})
