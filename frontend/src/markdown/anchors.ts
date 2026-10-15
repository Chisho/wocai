/** The part of a hast node that the heading ids need. */
interface HastNode {
  type: string
  tagName?: string
  properties?: Record<string, unknown>
  value?: string
  children?: HastNode[]
}

const HEADING = /^h[1-6]$/

/**
 * The id of a heading text: lowercase, each space a `-`, no punctuation.
 * Letters (with their combining marks), digits and `_` stay. The text is
 * NFC-normalised first. A text with none of them gives ''.
 */
export function slugify(text: string): string {
  return text
    .normalize('NFC')
    .toLowerCase()
    .trim()
    .replace(/[^\p{L}\p{M}\p{N}_\s-]/gu, '')
    .replace(/\s/g, '-')
}

function textOf(node: HastNode): string {
  if (node.type === 'text') return node.value ?? ''
  return (node.children ?? []).map(textOf).join('')
}

/**
 * A rehype plugin: gives each heading an id made by `slugify`, after
 * `options.prefix` (one prefix for each text, so two texts on one page never
 * share an id). A second heading with the same slug gets `-1`, a third `-2`,
 * and so on. Our own renderer makes the ids, so the text of the Markdown
 * cannot set one. A heading that has an id already keeps it; only the
 * heading of the footnote section gets the prefix.
 */
export function headingIds({ prefix }: { prefix: string }) {
  return (tree: HastNode) => {
    const used = new Set<string>()
    const walk = (node: HastNode) => {
      if (node.type === 'element' && node.tagName && HEADING.test(node.tagName) && node.properties?.id === 'footnote-label') {
        // The parser always gives the heading of the footnote section this
        // id. Nothing of ours refers to it, and it is the one id that two
        // texts would share.
        node.properties = { ...node.properties, id: `${prefix}footnote-label` }
      } else if (node.type === 'element' && node.tagName && HEADING.test(node.tagName) && !node.properties?.id) {
        const slug = slugify(textOf(node))
        if (slug !== '') {
          let id = `${prefix}${slug}`
          for (let n = 1; used.has(id); n += 1) id = `${prefix}${slug}-${n}`
          used.add(id)
          node.properties = { ...node.properties, id }
        }
      }
      node.children?.forEach(walk)
    }
    walk(tree)
  }
}

/** The fragment of a `#anchor` href, percent-decoded and NFC-normalised; null when the encoding is broken. */
function fragmentOf(href: string): string | null {
  try {
    return decodeURIComponent(href.slice(1)).normalize('NFC')
  } catch {
    return null
  }
}

/**
 * An anchor click: scrolls the scroll region that holds the link to the
 * element the anchor names, and nothing else. The element is a heading (its
 * id is the text's prefix and the fragment) or any element with exactly that
 * id (a footnote and its reference). The region is the file window
 * (`.wc-md-scroll`); a text outside a window scrolls its own nearest
 * container. Nothing changes `location.hash`. An anchor with no target does
 * nothing. The match is exact first, then case-insensitive.
 */
export function scrollToAnchor(link: HTMLElement, href: string): void {
  const fragment = fragmentOf(href)
  const root = link.closest<HTMLElement>('.wc-md')
  if (fragment === null || fragment === '' || !root) return
  const prefix = root.dataset.headingPrefix ?? ''
  const candidates = [
    `${prefix}${fragment}`,
    fragment,
    `${prefix}${fragment.toLowerCase()}`,
    fragment.toLowerCase(),
  ]
  const elements = Array.from(root.querySelectorAll<HTMLElement>('[id]'))
  let target: HTMLElement | undefined
  for (const candidate of candidates) {
    target = elements.find((element) => element.id === candidate)
    if (target) break
  }
  if (!target) return
  const scroller = link.closest<HTMLElement>('.wc-md-scroll')
  if (!scroller) {
    target.scrollIntoView?.({ block: 'start' })
    return
  }
  scroller.scrollTop += target.getBoundingClientRect().top - scroller.getBoundingClientRect().top
}
