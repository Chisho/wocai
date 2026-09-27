import { describe, expect, it } from 'vitest'
import { splitArgs } from './splitArgs'

describe('splitArgs', () => {
  it('splits on spaces and keeps quoted groups', () => {
    expect(splitArgs(`a "b c" 'd e' f\\ g`)).toEqual(['a', 'b c', 'd e', 'f g'])
  })
  it('gives no argument for an empty line', () => {
    expect(splitArgs('   ')).toEqual([])
  })
  it('refuses an unclosed quote', () => {
    expect(() => splitArgs('"a')).toThrow('unclosed quote')
  })
  it('keeps an empty quoted argument', () => {
    expect(splitArgs(`a "" b`)).toEqual(['a', '', 'b'])
  })
  it('joins quoted and plain parts of one word', () => {
    expect(splitArgs(`--name="x y"`)).toEqual(['--name=x y'])
  })
})
