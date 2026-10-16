/** What a Markdown link points at, after `safeUrl`. */
export type LinkTarget =
  | { kind: 'web'; href: string }
  | { kind: 'anchor'; href: string }
  | { kind: 'project'; path: string }
  | { kind: 'none' }

const WEB_SCHEMES = new Set(['http', 'https', 'mailto'])

/**
 * react-markdown's `urlTransform`: http, https and mailto stay, a relative
 * link stays (it is resolved against the file's folder later), every other
 * scheme (`javascript:`, `data:`, `vbscript:` …) and a protocol-relative
 * `//host` become ''. Markdown is untrusted text (a model, a run, a user).
 */
export function safeUrl(url: string): string {
  const trimmed = url.trim()
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(trimmed)
  if (scheme) return WEB_SCHEMES.has(scheme[1].toLowerCase()) ? trimmed : ''
  return trimmed.startsWith('//') ? '' : trimmed
}

/**
 * A relative link as a project-relative path: resolved against `basePath`
 * (the folder of the file; `/` starts at the project root), percent-decoded,
 * `?query` and `#fragment` dropped. Null when it goes above the project root,
 * when it names nothing, when its encoding is broken, or when it has a
 * backslash (no file name has one, and a `..\` must never read as a folder
 * step). The server confines every path again when the file is read.
 */
export function resolveProjectPath(basePath: string, href: string): string | null {
  const bare = href.split(/[?#]/)[0]
  if (bare === '') return null
  let decoded: string
  try {
    decoded = decodeURIComponent(bare)
  } catch {
    return null
  }
  if (decoded.includes('\\')) return null
  const parts = decoded.startsWith('/') ? [] : basePath.split('/').filter(Boolean)
  for (const segment of decoded.split('/')) {
    if (segment === '' || segment === '.') continue
    if (segment === '..') {
      if (parts.length === 0) return null
      parts.pop()
      continue
    }
    parts.push(segment)
  }
  return parts.length > 0 ? parts.join('/') : null
}

/** What a link points at. The target goes through `safeUrl` first, so that
 *  this function alone never reads a `javascript:` target as a file. */
export function classifyLink(target: string | undefined, basePath: string): LinkTarget {
  const href = target ? safeUrl(target) : ''
  if (!href) return { kind: 'none' }
  if (href.startsWith('#')) return { kind: 'anchor', href }
  if (/^(https?|mailto):/i.test(href)) return { kind: 'web', href }
  const path = resolveProjectPath(basePath, href)
  return path ? { kind: 'project', path } : { kind: 'none' }
}
