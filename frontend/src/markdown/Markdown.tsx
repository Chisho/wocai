import { useId, useMemo, type ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

import { headingIds, scrollToAnchor } from './anchors'
import { classifyLink, safeUrl } from './links'

function MarkdownLink({
  href,
  id,
  basePath,
  onOpenProjectFile,
  children,
}: {
  href: string | undefined
  id?: string
  basePath: string
  onOpenProjectFile?: (path: string) => void
  children: ReactNode
}) {
  const target = classifyLink(href, basePath)
  if (target.kind === 'web') {
    return (
      <a href={target.href} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    )
  }
  if (target.kind === 'anchor') {
    const anchor = target.href
    return (
      <a
        href={anchor}
        id={id}
        onClick={(event) => {
          // The click scrolls inside the window; the address stays.
          event.preventDefault()
          scrollToAnchor(event.currentTarget, anchor)
        }}
      >
        {children}
      </a>
    )
  }
  if (target.kind === 'project' && onOpenProjectFile) {
    const path = target.path
    return (
      <button type="button" className="wc-md-link" title={`Open ${path}`} onClick={() => onOpenProjectFile(path)}>
        {children}
      </button>
    )
  }
  return <span className="wc-md-dead-link">{children}</span>
}

/**
 * Markdown, for a file window and for the Assistant's replies (SPEC §4, §6,
 * MarkdownViewer.md): one `.wc-md` style set, so a report reads the same in
 * both. The text is untrusted: there is no `rehype-raw`, so HTML shows as
 * text and never runs; `safeUrl` keeps only http, https, mailto and relative
 * links. Each heading has an id made by our own renderer (`headingIds`, one
 * prefix for each text), and a `#anchor` link scrolls the window to its
 * heading or footnote (the address stays; the footnote ids carry the prefix
 * too). A web link opens in a new tab with
 * no opener. A relative link is resolved against
 * `basePath` (the folder of the file) and opens the project file or folder
 * through `onOpenProjectFile`. An image never loads by itself (no
 * request leaves the page with no click): it is a link to the image.
 */
export function Markdown({
  text,
  onOpenProjectFile,
  basePath = '',
}: {
  text: string
  onOpenProjectFile?: (path: string) => void
  basePath?: string
}) {
  // One prefix for each text: two texts on a page (the Assistant's replies)
  // never share a heading id or a footnote id.
  const prefix = `${useId().replace(/[^a-zA-Z0-9_-]/g, '')}-`

  const components = useMemo<Components>(
    () => ({
      // The footnote reference keeps its id (the parser gives it, with the
      // prefix of the text): the back-reference of its note points at it. No
      // other link keeps an id.
      a: ({ href, id, children }) => (
        <MarkdownLink href={href} id={id?.startsWith(`${prefix}fnref-`) ? id : undefined} basePath={basePath} onOpenProjectFile={onOpenProjectFile}>
          {children}
        </MarkdownLink>
      ),
      img: ({ src, alt }) => (
        <MarkdownLink
          href={typeof src === 'string' ? src : undefined}
          basePath={basePath}
          onOpenProjectFile={onOpenProjectFile}
        >
          image: {alt || 'untitled'} ↗
        </MarkdownLink>
      ),
    }),
    [basePath, onOpenProjectFile, prefix],
  )

  return (
    <div className="wc-md" data-heading-prefix={prefix}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        remarkRehypeOptions={{ clobberPrefix: prefix }}
        rehypePlugins={[[headingIds, { prefix }]]}
        urlTransform={safeUrl}
        components={components}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
}
