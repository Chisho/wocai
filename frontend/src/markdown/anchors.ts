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
 * Letters and digits of any script stay. A text with none of them gives ''.
 */
export function slugify(text: string): string {
  return text
    .toLowerCase()
    .trim()
    .replace(/[^\p{L}\p{N}_\s-]/gu, '')
    .replace(/\s/g, '-')
}

function textOf(node: HastNode): string {
  if (node.type === 'text') return node.value ?? ''
  return (node.children ?? []).map(textOf).join('')
}

/**
 * A rehype plugin: gives each heading an id made by `slugify`. A second
 * heading with the same slug gets `-1`, a third `-2`, and so on. Our own
 * renderer makes the ids, so the text of the Markdown cannot set one.
 */
export function headingIds() {
  return (tree: HastNode) => {
    const used = new Set<string>()
    const walk = (node: HastNode) => {
      if (node.type === 'element' && node.tagName && HEADING.test(node.tagName)) {
        const base = slugify(textOf(node))
        if (base !== '') {
          let id = base
          for (let n = 1; used.has(id); n += 1) id = `${base}-${n}`
          used.add(id)
          node.properties = { ...node.properties, id }
        }
      }
      node.children?.forEach(walk)
    }
    walk(tree)
  }
}

/** The fragment of a `#anchor` href, percent-decoded; null when the encoding is broken. */
function fragmentOf(href: string): string | null {
  try {
    return decodeURIComponent(href.slice(1))
  } catch {
    return null
  }
}

/**
 * An anchor click: scrolls the scroll region that holds the link to the
 * heading the anchor names, and nothing else. The region is the file window
 * (`.wc-md-scroll`); a text outside a window scrolls its own nearest
 * container. Nothing changes `location.hash`. An anchor with no heading does
 * nothing. The match is exact first, then case-insensitive.
 */
export function scrollToAnchor(link: HTMLElement, href: string): void {
  const fragment = fragmentOf(href)
  const root = link.closest('.wc-md')
  if (fragment === null || fragment === '' || !root) return
  const headings = Array.from(root.querySelectorAll<HTMLElement>('h1[id], h2[id], h3[id], h4[id], h5[id], h6[id]'))
  const wanted = fragment.toLowerCase()
  const target = headings.find((heading) => heading.id === fragment) ?? headings.find((heading) => heading.id === wanted)
  if (!target) return
  const scroller = link.closest<HTMLElement>('.wc-md-scroll')
  if (!scroller) {
    target.scrollIntoView?.({ block: 'start' })
    return
  }
  scroller.scrollTop += target.getBoundingClientRect().top - scroller.getBoundingClientRect().top
}
