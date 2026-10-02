/** A `@word` that ends at the caret: `start` is the index of the `@`. */
export interface Mention {
  start: number
  query: string
}

/** The `@` list shows at most this many files. */
export const MENTION_LIMIT = 50

/** The `@word` before the caret, or null. The `@` starts the text or comes
 *  after a space, so an e-mail address does not open the list. */
export function mentionAt(text: string, caret: number): Mention | null {
  const match = /(^|\s)@([^\s@]*)$/.exec(text.slice(0, caret))
  if (!match) return null
  return { start: caret - match[2].length - 1, query: match[2] }
}

/** The paths that hold the query, case-insensitive, at most MENTION_LIMIT. */
export function matchFiles(paths: string[], query: string): string[] {
  const needle = query.toLowerCase()
  return paths.filter((path) => path.toLowerCase().includes(needle)).slice(0, MENTION_LIMIT)
}

/** The text without the `@word` of `mention`. */
export function withoutMention(text: string, mention: Mention): string {
  return text.slice(0, mention.start) + text.slice(mention.start + 1 + mention.query.length)
}
