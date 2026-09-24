import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/**
 * Renders one assistant reply as Markdown (SPEC §6, TASK-057). A reply is
 * untrusted model output, so there is no `rehype-raw` — raw HTML in the
 * source is shown as literal text, never parsed into elements — and the
 * library's own `defaultUrlTransform` stands (only `http:`, `https:`,
 * `mailto:` and a bare fragment survive; anything else, e.g. `javascript:`,
 * comes back neutralized). `a` is overridden so every link opens in a new
 * tab with `rel="noopener noreferrer"`, so following one never navigates the
 * canvas itself away.
 *
 * `img` is overridden too (fix round 1, Important 1): `urlTransform` permits
 * `http:`/`https:`, so an `<img>` left as one would make the browser fetch an
 * attacker-controlled URL — query string and all — the instant the reply
 * renders, with no click and no confirmation. Rendered as a plain link
 * instead (`src` is already the transformed, safe value by the time this
 * component sees it — `urlTransform` runs on the tree before component
 * mapping): nothing loads until the user follows it on purpose. Code blocks
 * and inline code keep the browser's plain monospace rendering — the visual
 * pass is TASK-059's.
 */
export function Markdown({ text }: { text: string }) {
  return (
    <div className="assistant-markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ node: _node, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer" />,
          img: ({ src, alt }) => (
            <a href={typeof src === 'string' ? src : undefined} target="_blank" rel="noopener noreferrer">
              image: {alt || 'untitled'} ↗
            </a>
          ),
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
}
