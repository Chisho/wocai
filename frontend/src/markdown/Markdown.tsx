import { useMemo, type ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

import { classifyLink, safeUrl } from './links'

function MarkdownLink({
  href,
  basePath,
  onOpenProjectFile,
  children,
}: {
  href: string | undefined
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
  if (target.kind === 'anchor') return <a href={target.href}>{children}</a>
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
 * links. A web link opens in a new tab with no opener. A relative link is
 * resolved against `basePath` (the folder of the file) and opens the project
 * file through `onOpenProjectFile`. An image never loads by itself (no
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
  const components = useMemo<Components>(
    () => ({
      a: ({ href, children }) => (
        <MarkdownLink href={href} basePath={basePath} onOpenProjectFile={onOpenProjectFile}>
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
    [basePath, onOpenProjectFile],
  )

  return (
    <div className="wc-md">
      <ReactMarkdown remarkPlugins={[remarkGfm]} urlTransform={safeUrl} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  )
}
