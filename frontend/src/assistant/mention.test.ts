import { describe, expect, it } from 'vitest'

import { MENTION_LIMIT, matchFiles, mentionAt, withoutMention } from './mention'

describe('mentionAt', () => {
  it('finds the @word that ends at the caret', () => {
    expect(mentionAt('use @pl', 7)).toEqual({ start: 4, query: 'pl' })
    expect(mentionAt('@', 1)).toEqual({ start: 0, query: '' })
  })

  it('ignores an @ inside a word, such as an e-mail address', () => {
    expect(mentionAt('mail me@example.com', 19)).toBeNull()
  })

  it('ignores a word that the caret has left', () => {
    expect(mentionAt('use @plan now', 13)).toBeNull()
  })
})

describe('matchFiles', () => {
  it('matches case-insensitive and stops at the limit', () => {
    expect(matchFiles(['files/Plan.md', 'files/data.csv'], 'pl')).toEqual(['files/Plan.md'])
    const many = Array.from({ length: MENTION_LIMIT + 5 }, (_, i) => `files/f${i}.md`)
    expect(matchFiles(many, '')).toHaveLength(MENTION_LIMIT)
  })
})

describe('withoutMention', () => {
  it('cuts the @word out of the text', () => {
    expect(withoutMention('use @pl now', { start: 4, query: 'pl' })).toBe('use  now')
  })
})
