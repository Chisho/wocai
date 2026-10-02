### Task 11: Markdown viewer

**Merge decisions that apply** (see the plan frame, `../phase-9-interface-redesign.md`): D7 (the raw/rendered choices are cleared when the project changes).

Contract note: this task reads `MARKDOWN_TOGGLE_KEY` and `matchesKey` from Task 8's `src/shell/shortcuts.ts` (the R19 probe result), so it runs after Task 8 (the frame lists Task 11 as needing only Task 1).
Contract note: R19's "in a maximized file window, Escape first restores, then closes" is built here, because this task changes the window's key handling; no other task touches `FileWindow.tsx`.
Contract note: the toggle keeps one accessible name, "Show raw Markdown", with `aria-pressed` for its state (a toggle button must not change its name); the tooltip changes as MarkdownViewer.md says ("Show raw Markdown (⌘E)" / "Show rendered (⌘E)").
Contract note: a link to a project file renders as a `<button class="wc-md-link">`, not an `<a>`: it has no URL that a browser could open in a new tab. A link that leaves the project (`../../..` past the root), or a project link where no `onOpenProjectFile` is given, renders as plain text.
Contract note: the Assistant's replies pass `onOpenProjectFile` too (`TurnItem.tsx`, `basePath` the project root), so a relative link in a reply opens the file in a window. The AssistantPanel test that expected such a link to open in a new browser tab changes.
Contract note: `windowStore.markdownView` is cleared by `reset()` (a project switch): a path names a file of one project only. It stays when a window closes.

**Agent:** frontend-developer.

**Files:**
- Create: `frontend/src/markdown/links.ts`, `frontend/src/markdown/meta.ts`, `frontend/src/markdown/MarkdownView.tsx`
- Move and rewrite: `frontend/src/assistant/Markdown.tsx` → `frontend/src/markdown/Markdown.tsx`
- Modify: `frontend/src/assistant/TurnItem.tsx:13, 115-119`
- Modify: `frontend/src/store/windowStore.ts:126-155, 157-158, 262`
- Modify: `frontend/src/windows/paths.ts` (`isMarkdownPath`), `frontend/src/windows/FileWindow.tsx:1-16, 59-78, 250-268, 281-465`
- Modify: `frontend/src/app.css` (section "Assistant chat panel": the `.assistant-markdown` rules; section "Floating file windows": new rules)
- Test: `frontend/src/markdown/Markdown.test.tsx` (new), `frontend/src/markdown/meta.test.ts` (new), `frontend/src/windows/FileWindow.test.tsx:65-68` and a new `describe`, `frontend/src/store/windowStore.test.ts` (extend), `frontend/src/windows/paths.test.ts` (extend), `frontend/src/assistant/AssistantPanel.test.tsx:85-94`

**Interfaces:**
- Consumes: Task 1 (`.wc-icon-btn`, `lucide-react`, the tokens the `.wc-md` styles read); Task 8 (`MARKDOWN_TOGGLE_KEY`, `matchesKey` in `src/shell/shortcuts.ts`, set by the R19 probe).
- Produces: `src/markdown/Markdown.tsx` `Markdown({ text, onOpenProjectFile?, basePath? })`; `src/markdown/MarkdownView.tsx` `MarkdownView({ path, text, readOnly })`; `src/markdown/links.ts` `safeUrl`, `resolveProjectPath`, `classifyLink`; `src/markdown/meta.ts` `writerOf`, `formatBytes`, `formatWhen`; `windowStore` `markdownView: Record<string, 'rendered' | 'raw'>`, `setMarkdownView(path, view)`, `type MarkdownMode`; `windows/paths.ts` `isMarkdownPath`; the one `.wc-md` style set.

- [ ] **Step 1: Write the failing tests**

`frontend/src/markdown/Markdown.test.tsx` (new):

```tsx
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { Markdown } from './Markdown'
import { classifyLink, resolveProjectPath, safeUrl } from './links'

afterEach(cleanup)

describe('Markdown', () => {
  it('renders in the one .wc-md style set', () => {
    const { container } = render(<Markdown text={'# Title\n\n| a | b |\n|---|--:|\n| 1 | 2 |'} />)
    expect(container.querySelector('.wc-md h1')?.textContent).toBe('Title')
    expect(container.querySelector('.wc-md table')).not.toBeNull()
  })

  it('shows HTML as text and never makes elements of it', () => {
    const { container } = render(<Markdown text={'Hello <b>bold</b> <img src=x onerror=alert(1)>'} />)
    expect(container.querySelector('b')).toBeNull()
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toContain('<b>bold</b>')
  })

  it('drops a javascript: link: its text stays, with no link', () => {
    render(<Markdown text="[click](javascript:alert(1))" onOpenProjectFile={vi.fn()} />)
    expect(screen.queryByRole('link', { name: 'click' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'click' })).toBeNull()
    expect(screen.getByText('click')).toBeTruthy()
  })

  it('opens a web link in a new tab with no opener', () => {
    render(<Markdown text="[docs](https://example.com/x)" />)
    const link = screen.getByRole('link', { name: 'docs' })
    expect(link.getAttribute('href')).toBe('https://example.com/x')
    expect(link.getAttribute('target')).toBe('_blank')
    expect(link.getAttribute('rel')).toBe('noopener noreferrer')
  })

  it('a relative link opens the project file, resolved against the folder of the file', () => {
    const open = vi.fn()
    render(
      <Markdown
        text="See [the check](../20-check/rules.md#scope)."
        basePath="agents/a/workflow/10-extract"
        onOpenProjectFile={open}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'the check' }))
    expect(open).toHaveBeenCalledWith('agents/a/workflow/20-check/rules.md')
  })

  it('a link out of the project opens nothing', () => {
    const open = vi.fn()
    render(<Markdown text="[up](../../x.md)" basePath="files" onOpenProjectFile={open} />)
    expect(screen.queryByRole('button', { name: 'up' })).toBeNull()
    expect(screen.getByText('up')).toBeTruthy()
  })

  it('with no onOpenProjectFile, a relative link is plain text', () => {
    render(<Markdown text="[report](files/report.md)" />)
    expect(screen.queryByRole('button', { name: 'report' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'report' })).toBeNull()
  })

  it('an image is a link to it, never an <img> that loads by itself', () => {
    const { container } = render(<Markdown text="![diagram](http://attacker.example/x.png?leak=1)" />)
    expect(container.querySelector('img')).toBeNull()
    expect(screen.getByRole('link', { name: 'image: diagram ↗' }).getAttribute('href')).toBe(
      'http://attacker.example/x.png?leak=1',
    )
  })
})

describe('links', () => {
  it('safeUrl keeps http, https, mailto and relative links, and empties every other scheme', () => {
    expect(safeUrl('https://a.b/c')).toBe('https://a.b/c')
    expect(safeUrl('mailto:x@y.z')).toBe('mailto:x@y.z')
    expect(safeUrl('../rules.md')).toBe('../rules.md')
    expect(safeUrl('#scope')).toBe('#scope')
    for (const bad of ['javascript:alert(1)', 'JavaScript:x', 'data:text/html,x', 'vbscript:x', '//evil.example/x']) {
      expect(safeUrl(bad)).toBe('')
    }
  })

  it('resolveProjectPath resolves . and .., refuses to leave the project, and drops ?query and #fragment', () => {
    expect(resolveProjectPath('agents/a/workflow/10-x', './notes.md')).toBe('agents/a/workflow/10-x/notes.md')
    expect(resolveProjectPath('agents/a', '../../files/data%20set.csv?x=1')).toBe('files/data set.csv')
    expect(resolveProjectPath('agents/a', '/files/x.md')).toBe('files/x.md')
    expect(resolveProjectPath('files', '../../x.md')).toBeNull()
    expect(resolveProjectPath('files', '%E0%A4%A')).toBeNull()
  })

  it('classifyLink names the kind of every link', () => {
    expect(classifyLink('https://a.b', '')).toEqual({ kind: 'web', href: 'https://a.b' })
    expect(classifyLink('#top', '')).toEqual({ kind: 'anchor', href: '#top' })
    expect(classifyLink('x.md', 'files')).toEqual({ kind: 'project', path: 'files/x.md' })
    expect(classifyLink('', 'files')).toEqual({ kind: 'none' })
    expect(classifyLink(undefined, 'files')).toEqual({ kind: 'none' })
  })
})
```

`frontend/src/markdown/meta.test.ts` (new):

```ts
import { describe, expect, it } from 'vitest'

import type { HistoryEntryView } from '../api/historyTypes'
import { formatBytes, formatWhen, writerOf } from './meta'

function entry(overrides: Partial<HistoryEntryView>): HistoryEntryView {
  return {
    at: '2026-10-01T09:00:00Z',
    author: { id: 'local', kind: 'user' },
    canvas: [],
    command: 'WriteFile',
    during_runs: [],
    failed: null,
    files: [],
    id: 'e1',
    paths: [],
    reason: null,
    reversible: true,
    seq: 1,
    skipped: [],
    state: 'live',
    summary: 'wrote a file',
    undo_of: [],
    ...overrides,
  }
}

describe('writerOf (R22)', () => {
  it('names the author of the newest entry that touches the path', () => {
    const entries = [
      entry({ id: 'e2', author: { id: 't7', kind: 'assistant' }, paths: ['files/notes.md'], at: '2026-10-01T10:00:00Z' }),
      entry({ id: 'e1', paths: ['files/notes.md'] }),
    ]
    expect(writerOf('files/notes.md', entries)).toEqual({ who: 'The Assistant', at: '2026-10-01T10:00:00Z' })
  })

  it('finds a file that an entry moved to the path', () => {
    const moved = entry({ files: [{ op: 'move', path: 'files/a.md', to: 'files/b.md', captured: false }] })
    expect(writerOf('files/b.md', [moved]).who).toBe('You')
  })

  it('says "A run" for a file under runs/, and nothing without an entry', () => {
    expect(writerOf('agents/a/runs/r1/report.md', []).who).toBe('A run')
    expect(writerOf('files/x.md', [])).toEqual({ who: null, at: null })
  })
})

describe('formatBytes', () => {
  it('writes bytes, KB and MB', () => {
    expect(formatBytes(30)).toBe('30 bytes')
    expect(formatBytes(2048)).toBe('2.0 KB')
    expect(formatBytes(3 * 1024 * 1024)).toBe('3.0 MB')
  })
})

describe('formatWhen', () => {
  it('says Today and Yesterday, else the date', () => {
    const now = new Date(2026, 9, 1, 15, 0)
    expect(formatWhen(new Date(2026, 9, 1, 9, 5).toISOString(), now)).toMatch(/^Today /)
    expect(formatWhen(new Date(2026, 8, 30, 9, 5).toISOString(), now)).toMatch(/^Yesterday /)
    expect(formatWhen(new Date(2026, 8, 20, 9, 5).toISOString(), now)).not.toMatch(/^(Today|Yesterday)/)
  })
})
```

`frontend/src/store/windowStore.test.ts` — add at the end:

```ts
describe('markdownView (R22)', () => {
  it('keeps the view of each path after its window closes, until a project switch', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().setMarkdownView('a.md', 'raw')
    useWindowStore.getState().close('a.md')
    expect(useWindowStore.getState().markdownView).toEqual({ 'a.md': 'raw' })
    useWindowStore.getState().reset()
    expect(useWindowStore.getState().markdownView).toEqual({})
  })
})
```

`frontend/src/windows/paths.test.ts` — extend the import with `isMarkdownPath` and add:

```ts
describe('isMarkdownPath', () => {
  it('is true for .md in any case, false for other files', () => {
    expect(isMarkdownPath('agents/a/soul.md')).toBe(true)
    expect(isMarkdownPath('files/README.MD')).toBe(true)
    expect(isMarkdownPath('files/notes.mdx')).toBe(false)
    expect(isMarkdownPath('files/md')).toBe(false)
  })
})
```

`frontend/src/windows/FileWindow.test.tsx`:

- Add `import { useHistoryStore } from '../store/historyStore'` and `import type { HistoryEntryView } from '../api/historyTypes'`.
- Replace the `beforeEach` at lines 65-68 with:

```ts
// The tests above the Markdown block read and edit the raw text, so their
// `.md` files start in the raw view; a `.md` file opens rendered by default.
const RAW_PATHS = ['agents/a/soul.md', 'a.md', 'b.md', 'agents/a/runs/r1/report.md']

beforeEach(() => {
  useWindowStore.getState().reset()
  useCanvasStore.getState().reset()
  useHistoryStore.getState().resetHistory()
  for (const path of RAW_PATHS) useWindowStore.getState().setMarkdownView(path, 'raw')
})
```

- Add at the end of the file:

```tsx
describe('FileWindow, a Markdown file (MarkdownViewer.md)', () => {
  const RULES = 'agents/a/workflow/10-extract/rules.md'
  const TOGGLE = { name: 'Show raw Markdown' }

  function openRules(text = '# Extract\n\nRead the **input**.') {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent({ path: RULES, text }))
    useWindowStore.getState().open(RULES, openArea())
    return render(<FileWindow projectId="demo" path={RULES} />)
  }

  // The key of the R19 probe (Task 8). With the Alt fallback, the titles below
  // read "(Alt+E)" and the key press is `{ key: 'e', code: 'KeyE', altKey: true }`.
  it('opens rendered, with a meta line, and the raw editor hidden', async () => {
    openRules()
    expect(await screen.findByRole('heading', { level: 1, name: 'Extract' })).toBeTruthy()
    expect(screen.getByTestId('markdown-view').textContent).toContain('30 bytes')
    expect(screen.getByTestId('editor-textarea').closest('[hidden]')).not.toBeNull()
    expect(screen.getByRole('button', TOGGLE).getAttribute('aria-pressed')).toBe('false')
    expect(screen.getByRole('button', TOGGLE).getAttribute('title')).toBe('Show raw Markdown (Ctrl+E)')
  })

  it('the toggle shows the raw editor and keeps the choice for this file; Ctrl+E switches back', async () => {
    openRules()
    await screen.findByRole('heading', { level: 1, name: 'Extract' })
    fireEvent.click(screen.getByRole('button', TOGGLE))
    expect(screen.getByRole('button', TOGGLE).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', TOGGLE).getAttribute('title')).toBe('Show rendered (Ctrl+E)')
    expect(screen.getByTestId('editor-textarea').closest('[hidden]')).toBeNull()
    expect(useWindowStore.getState().markdownView[RULES]).toBe('raw')

    fireEvent.keyDown(screen.getByTestId('editor-textarea'), { key: 'e', code: 'KeyE', ctrlKey: true })
    expect(useWindowStore.getState().markdownView[RULES]).toBe('rendered')
    expect(screen.getByRole('heading', { level: 1, name: 'Extract' })).toBeTruthy()
  })

  it('the rendered view shows the raw edits that are not saved yet', async () => {
    openRules()
    await screen.findByRole('heading', { level: 1, name: 'Extract' })
    fireEvent.click(screen.getByRole('button', TOGGLE))
    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: '# Changed' } })
    fireEvent.click(screen.getByRole('button', TOGGLE))
    expect(screen.getByRole('heading', { level: 1, name: 'Changed' })).toBeTruthy()
    expect(useWindowStore.getState().windows[RULES].dirty).toBe(true)
  })

  it('a run file is a record: read-only in both views', async () => {
    const report = 'agents/a/runs/r1/summary.md'
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent({ path: report, text: '# Done' }))
    useWindowStore.getState().open(report, openArea())
    render(<FileWindow projectId="demo" path={report} />)
    await screen.findByRole('heading', { level: 1, name: 'Done' })
    expect(screen.getByTestId('markdown-view').textContent).toContain('A run')
    expect(screen.getByTestId('markdown-view').textContent).toContain('Read-only')
    fireEvent.click(screen.getByRole('button', TOGGLE))
    expect((screen.getByTestId('editor-textarea') as HTMLTextAreaElement).readOnly).toBe(true)
    expect(screen.queryByRole('button', { name: 'Save' })).toBeNull()
  })

  it('a link to another project file opens it in a window', async () => {
    openRules('Then [the check](../20-check/rules.md).')
    fireEvent.click(await screen.findByRole('button', { name: 'the check' }))
    expect(useWindowStore.getState().windows['agents/a/workflow/20-check/rules.md']).toBeDefined()
  })

  it('names who wrote the file, from the history', async () => {
    const written: HistoryEntryView = {
      at: '2026-10-01T09:00:00Z',
      author: { id: 't1', kind: 'assistant' },
      canvas: [],
      command: 'WriteFile',
      during_runs: [],
      failed: null,
      files: [],
      id: 'e1',
      paths: [RULES],
      reason: null,
      reversible: true,
      seq: 1,
      skipped: [],
      state: 'live',
      summary: 'wrote rules.md',
      undo_of: [],
    }
    useHistoryStore.setState({ entries: [written] })
    openRules()
    await screen.findByRole('heading', { level: 1, name: 'Extract' })
    expect(screen.getByTestId('markdown-view').textContent).toContain('The Assistant')
  })

  it('Escape in a maximized window restores it first, then closes it (R19)', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')
    fireEvent.click(screen.getByRole('button', { name: 'Maximize' }))
    fireEvent.keyDown(screen.getByTestId('editor-textarea'), { key: 'Escape' })
    expect(useWindowStore.getState().windows['agents/a/soul.md'].restoreTo).toBeNull()
    fireEvent.keyDown(screen.getByTestId('editor-textarea'), { key: 'Escape' })
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeUndefined()
  })
})
```

`frontend/src/assistant/AssistantPanel.test.tsx` — replace the test `'opens a reply link in a new tab'` (lines 85-94) with:

```tsx
  it('opens a web link of a reply in a new tab', () => {
    seedTurns([turn({ turn_id: 't1', messages: ['See [the docs](https://example.com/docs).'] })], 1)
    render(<AssistantPanel projectId="demo" onOpenSettings={() => {}} />)
    const link = screen.getByRole('link', { name: 'the docs' })
    expect(link.getAttribute('target')).toBe('_blank')
    expect(link.getAttribute('rel')).toBe('noopener noreferrer')
  })

  it('opens a project file a reply links to in a file window', () => {
    seedTurns([turn({ turn_id: 't1', messages: ['See [the report](files/report.md).'] })], 1)
    render(<AssistantPanel projectId="demo" onOpenSettings={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'the report' }))
    expect(useWindowStore.getState().windows['files/report.md']).toBeDefined()
  })
```

- [ ] **Step 2: Run to see them fail**

Run: `cd frontend && npx vitest run src/markdown src/windows src/store/windowStore.test.ts src/assistant/AssistantPanel.test.tsx`
Expected: FAIL — `Cannot find module './Markdown'` (in `src/markdown`), `'./meta'`; `setMarkdownView is not a function`; `isMarkdownPath` is not exported; no "Show raw Markdown" button; the reply link to `files/report.md` is still an `<a>`.

- [ ] **Step 3: Implement the viewer**

Move the component: `git mv frontend/src/assistant/Markdown.tsx frontend/src/markdown/Markdown.tsx`.

`frontend/src/markdown/links.ts` (new):

```ts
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
 * when it names nothing, or when its encoding is broken. The server confines
 * every path again when the file is read.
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

export function classifyLink(href: string | undefined, basePath: string): LinkTarget {
  if (!href) return { kind: 'none' }
  if (href.startsWith('#')) return { kind: 'anchor', href }
  if (/^(https?|mailto):/i.test(href)) return { kind: 'web', href }
  const path = resolveProjectPath(basePath, href)
  return path ? { kind: 'project', path } : { kind: 'none' }
}
```

`frontend/src/markdown/Markdown.tsx` (replace the whole moved file):

```tsx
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
```

`frontend/src/markdown/meta.ts` (new):

```ts
import type { HistoryEntryView } from '../api/historyTypes'
import { isRunFile } from '../windows/paths'

export interface Writer {
  who: string | null
  at: string | null
}

const WHO: Readonly<Record<HistoryEntryView['author']['kind'], string>> = {
  user: 'You',
  assistant: 'The Assistant',
  agent_run: 'A run',
  disk_edit: 'Edited on disk',
}

/**
 * Who wrote a file, for the meta line (R22): a file under `runs/` is "A
 * run"; else the author of the newest loaded history entry that touches the
 * path (written, or moved to it). With no such entry, nobody is named.
 */
export function writerOf(path: string, entries: readonly HistoryEntryView[]): Writer {
  if (isRunFile(path)) return { who: 'A run', at: null }
  const entry = entries.find(
    (candidate) =>
      candidate.paths.includes(path) || candidate.files.some((op) => op.path === path || op.to === path),
  )
  return entry ? { who: WHO[entry.author.kind], at: entry.at } : { who: null, at: null }
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

/** "Today 14:32", "Yesterday 09:05", else the date and the time. */
export function formatWhen(iso: string, now: Date = new Date()): string {
  const at = new Date(iso)
  if (Number.isNaN(at.getTime())) return iso
  const time = at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  const day = (date: Date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
  const days = Math.round((day(now) - day(at)) / 86_400_000)
  if (days === 0) return `Today ${time}`
  if (days === 1) return `Yesterday ${time}`
  return `${at.toLocaleDateString()} ${time}`
}
```

`frontend/src/markdown/MarkdownView.tsx` (new):

```tsx
import { useMemo } from 'react'

import { useHistoryStore } from '../store/historyStore'
import { splitPath } from '../windows/paths'
import { useOpenWindow } from '../windows/useOpenWindow'
import { Markdown } from './Markdown'
import { formatBytes, formatWhen, writerOf } from './meta'

/**
 * The rendered view of a Markdown file window (MarkdownViewer.md): a meta
 * line (who wrote it, its size, when — R22; "Read-only" for a run file),
 * then the file in a 68-character column. Links to project files open them
 * in a file window. The view shows the file and nothing more.
 */
export function MarkdownView({ path, text, readOnly }: { path: string; text: string; readOnly: boolean }) {
  const openWindow = useOpenWindow()
  const entries = useHistoryStore((s) => s.entries)
  const writer = useMemo(() => writerOf(path, entries), [path, entries])
  const bytes = useMemo(() => new TextEncoder().encode(text).length, [text])

  return (
    <div className="wc-md-scroll" data-testid="markdown-view">
      <p className="wc-md-meta">
        {writer.who && <span>{writer.who}</span>}
        <span>{formatBytes(bytes)}</span>
        {writer.at && <time dateTime={writer.at}>{formatWhen(writer.at)}</time>}
        {readOnly && <span>Read-only</span>}
      </p>
      <Markdown text={text} basePath={splitPath(path).folder} onOpenProjectFile={openWindow} />
    </div>
  )
}
```

`frontend/src/assistant/TurnItem.tsx` — line 13 becomes `import { Markdown } from '../markdown/Markdown'`, and the reply (line 118) becomes:

```tsx
            <Markdown text={text} onOpenProjectFile={openWindow} />
```

(a reply names project-relative paths, so `basePath` stays the project root).

`frontend/src/windows/paths.ts` — add at the end:

```ts
/** A Markdown file: its window opens rendered (MarkdownViewer.md). */
export function isMarkdownPath(path: string): boolean {
  return /\.md$/i.test(path)
}
```

`frontend/src/store/windowStore.ts`:

- After the `FileWindowState` interface add:

```ts
/** How a Markdown file's window shows it (MarkdownViewer.md). */
export type MarkdownMode = 'rendered' | 'raw'
```

- In `WindowStoreState`, after `nextZ: number`:

```ts
  /** The last view of each Markdown file this session (R22); a path that is
   *  not here opens rendered. Kept when its window closes. */
  markdownView: Record<string, MarkdownMode>
  setMarkdownView: (path: string, view: MarkdownMode) => void
```

- In the store, after `nextZ: 1,`:

```ts
  markdownView: {},

  setMarkdownView: (path, view) =>
    set((state) =>
      state.markdownView[path] === view ? state : { markdownView: { ...state.markdownView, [path]: view } },
    ),
```

- `reset` (line 262) becomes `reset: () => set({ windows: {}, nextZ: 1, markdownView: {} }),` and its doc comment gains: "The Markdown views go too: a path names a file of one project only."

`frontend/src/windows/FileWindow.tsx`:

- Imports: add `import { Code } from 'lucide-react'`, `import { MarkdownView } from '../markdown/MarkdownView'`, `import { MARKDOWN_TOGGLE_KEY, matchesKey } from '../shell/shortcuts'`; line 11 becomes `import { topWindowPath, useWindowStore, type MarkdownMode } from '../store/windowStore'`; line 15 becomes `import { isEnvironmentLog, isImagePath, isMarkdownPath, isRunFile, scriptAgent, splitPath } from './paths'`.

- `FileWindowBody` gets one more prop. Its signature (lines 68-78) becomes:

```tsx
function FileWindowBody({
  projectId,
  path,
  dirtyRef,
  draftRef,
  view,
}: {
  projectId: string
  path: string
  dirtyRef: MutableRefObject<boolean>
  draftRef: MutableRefObject<string>
  /** For a Markdown file, the view that shows; null for any other file. */
  view: MarkdownMode | null
}) {
```

- Its final `return` (lines 250-268) becomes:

```tsx
  const readOnly = isRunFile(path) || isEnvironmentLog(path)
  return (
    <>
      {conflict && (
        <ConflictBar
          proactive={conflict.proactive}
          onReload={reload}
          onOverwrite={overwrite}
          onFetchDiff={fetchDiff}
        />
      )}
      {view === 'rendered' && (
        // The refs are read here on purpose: a toggle re-renders this body,
        // and the rendered view must show the draft the raw view holds,
        // saved or not ("edits happen in raw").
        <MarkdownView path={path} text={dirtyRef.current ? draftRef.current : content.text} readOnly={readOnly} />
      )}
      {/* The raw editor stays mounted while the rendered view shows, so its
          draft survives a round trip through the toggle. */}
      <div className="file-window-editor" hidden={view === 'rendered'}>
        <FileEditor path={path} initial={content.text} onSave={save} readOnly={readOnly} onDraftChange={onDraftChange} />
      </div>
    </>
  )
```

- Replace the `FileWindow` doc comment and function (lines 296-465) with:

```tsx
/**
 * One floating file window (D8): a `react-rnd` box — drag by its title bar,
 * resize, bounded to the browser window, brought to the front on any click
 * inside it. Maximize (the button, or a double-click on the title bar) fills
 * the shell under the toolbar. Escape restores a maximized window; else it
 * asks to close, as the close button does, so a dirty window only ever shows
 * its question (R19). A Markdown file opens rendered; the title bar's toggle
 * and MARKDOWN_TOGGLE_KEY switch to the raw editor and back, and the window
 * store keeps the last view of each file (R22). Rendered once for each open
 * path by `WindowLayer`, and kept mounted (only `hidden`) while minimized, so
 * an unsaved draft survives.
 */
export function FileWindow({ projectId, path }: { projectId: string; path: string }) {
  const win = useWindowStore((s) => s.windows[path])
  const focus = useWindowStore((s) => s.focus)
  const move = useWindowStore((s) => s.move)
  const resize = useWindowStore((s) => s.resize)
  const minimize = useWindowStore((s) => s.minimize)
  const toggleMaximize = useWindowStore((s) => s.toggleMaximize)
  const close = useWindowStore((s) => s.close)
  const markdown = isMarkdownPath(path) && !isImagePath(path)
  const view = useWindowStore((s) => (markdown ? (s.markdownView[path] ?? 'rendered') : null))
  const setMarkdownView = useWindowStore((s) => s.setMarkdownView)
  const openRunScript = useShellStore((s) => s.openRunScript)
  const focused = useWindowStore((s) => topWindowPath(s) === path)
  const dirtyRef = useRef(false)
  const draftRef = useRef('')
  const [confirmClose, setConfirmClose] = useState(false)
  // The discard question takes focus when it opens, so Tab and Enter act on
  // it rather than on the editor behind it; Cancel puts focus back here.
  const cancelRef = useRef<HTMLButtonElement>(null)
  const focusBeforeConfirm = useRef<HTMLElement | null>(null)
  useEffect(() => {
    if (confirmClose) cancelRef.current?.focus()
  }, [confirmClose])

  if (!win) return null

  const closeWindow = () => {
    close(path)
    focusAfterClose()
  }

  const requestClose = () => {
    if (dirtyRef.current) {
      focusBeforeConfirm.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
      setConfirmClose(true)
      return
    }
    closeWindow()
  }

  const cancelClose = () => {
    setConfirmClose(false)
    focusBeforeConfirm.current?.focus()
    focusBeforeConfirm.current = null
  }

  const toggleView = () => setMarkdownView(path, view === 'raw' ? 'rendered' : 'raw')
  const toggleTip = `${view === 'raw' ? 'Show rendered' : 'Show raw Markdown'} (${MARKDOWN_TOGGLE_KEY.label})`

  const maximized = win.restoreTo !== null
  const { folder, name } = splitPath(path)
  const scriptAgentOf = scriptAgent(path)

  return (
    <div
      className={`file-window-wrapper${focused ? ' file-window-focused' : ''}${maximized ? ' file-window-maximized' : ''}`}
      data-testid={`file-window-${path}`}
      hidden={win.minimized}
      style={{ zIndex: win.z }}
      onMouseDownCapture={() => focus(path)}
      onFocusCapture={() => {
        if (!focused) focus(path)
      }}
      onKeyDown={(event) => {
        // An editor that used the key itself (closing its search panel or a
        // completion list) has already called preventDefault.
        if (event.defaultPrevented) return
        if (markdown && matchesKey(event, MARKDOWN_TOGGLE_KEY)) {
          event.preventDefault()
          toggleView()
          return
        }
        if (event.key !== 'Escape') return
        event.preventDefault()
        if (confirmClose) cancelClose()
        else if (maximized) toggleMaximize(path, shellArea())
        else requestClose()
      }}
    >
      <Rnd
        className="file-window"
        // react-rnd's own default style hard-codes `display: 'inline-block'`
        // on this element and merges it after `.file-window`'s own
        // `display: flex`; an inline style wins, so without this the title
        // bar and the body are not flex siblings and a long file cannot
        // scroll.
        style={{ display: 'flex', flexDirection: 'column' }}
        position={win.position}
        size={win.size}
        bounds="window"
        minWidth={320}
        minHeight={200}
        disableDragging={maximized}
        enableResizing={!maximized}
        dragHandleClassName="file-window-titlebar"
        onDragStop={(_event, data) => move(path, { x: data.x, y: data.y })}
        onResizeStop={(_event, _direction, ref, _delta, position) =>
          resize(path, { width: ref.offsetWidth, height: ref.offsetHeight }, position)
        }
      >
        <div
          className="file-window-titlebar"
          onDoubleClick={(event) => {
            if ((event.target as HTMLElement).closest('button, a, input')) return
            toggleMaximize(path, shellArea())
          }}
        >
          <span className="file-window-title" title={path}>
            <span className="file-window-name">{name}</span>
            {folder && <span className="file-window-folder">{folder}</span>}
          </span>
          {scriptAgentOf && (
            <button
              type="button"
              // A run starts the file on disk: unsaved text would not run.
              disabled={win.dirty}
              title={win.dirty ? 'Save the file first' : `Run this script as a script run of agent ${scriptAgentOf}`}
              onClick={() => openRunScript({ agent: scriptAgentOf, path })}
            >
              Run
            </button>
          )}
          <OpenInVsCode projectId={projectId} relpath={path} kind="file" label="VS Code" />
          {markdown && (
            <button
              type="button"
              className="wc-icon-btn wc-md-toggle"
              aria-label="Show raw Markdown"
              aria-pressed={view === 'raw'}
              title={toggleTip}
              onClick={toggleView}
            >
              <Code aria-hidden="true" />
            </button>
          )}
          <button type="button" aria-label="Minimize" title="Minimize" onClick={() => minimize(path)}>
            —
          </button>
          <button
            type="button"
            aria-label={maximized ? 'Restore size' : 'Maximize'}
            title={maximized ? 'Restore size (Esc)' : 'Maximize'}
            onClick={() => toggleMaximize(path, shellArea())}
          >
            {maximized ? '❐' : '□'}
          </button>
          <button type="button" aria-label="Close" title="Close" onClick={requestClose}>
            ×
          </button>
        </div>
        {confirmClose && (
          <div className="file-window-confirm-close" role="alert">
            <span>Discard unsaved changes?</span>
            <button
              type="button"
              onClick={() => {
                setConfirmClose(false)
                closeWindow()
              }}
            >
              Discard &amp; close
            </button>
            <button type="button" ref={cancelRef} onClick={cancelClose}>
              Cancel
            </button>
          </div>
        )}
        <div className="file-window-body">
          {/* An image never goes through the text read (or its error toast). */}
          {isImagePath(path) ? (
            <ImagePane projectId={projectId} path={path} />
          ) : (
            <FileWindowBody projectId={projectId} path={path} dirtyRef={dirtyRef} draftRef={draftRef} view={view} />
          )}
        </div>
      </Rnd>
    </div>
  )
}
```

Delete the old file's leftovers: `grep -rn "assistant/Markdown\|assistant-markdown\|from './Markdown'" src` must print nothing except `src/markdown/MarkdownView.tsx`'s own `./Markdown` import (`grep -rn "assistant/Markdown\|assistant-markdown" src` prints nothing).

- [ ] **Step 4: Styles**

In `frontend/src/app.css`:

4a. In section "Assistant chat panel" delete the `.assistant-markdown p`, `.assistant-markdown p:last-child`, `.assistant-markdown ul, .assistant-markdown ol`, `.assistant-markdown code`, `.assistant-markdown pre`, `.assistant-markdown pre code` blocks and the comment above them, and add in their place:

```css
/* A reply uses the one Markdown style set (`.wc-md`, below), without the
   column and the page padding of a file window. */
.turn-reply .wc-md {
  max-width: none;
  margin: 0;
  padding: 0;
  line-height: 1.5;
}
```

4b. At the end of section "Floating file windows" (before `/* -- Reduced motion`) add:

```css
/* The raw editor of a Markdown file stays mounted, hidden, while the
   rendered view shows. */
.file-window-editor {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.file-window-editor[hidden] {
  display: none;
}

/* -- Markdown viewer (MarkdownViewer.md): file windows and Assistant replies */

.wc-md-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  background: var(--surface-2);
}

.wc-md-meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-4);
  max-width: 68ch;
  margin: 0 auto;
  padding: var(--space-6) var(--space-7) 0;
  font-size: var(--fs-caption);
  color: var(--text-tertiary);
  font-variant-numeric: tabular-nums;
}

.wc-md {
  max-width: 68ch;
  margin: 0 auto;
  padding: var(--space-6) var(--space-7) var(--space-8);
  font-size: var(--fs-body);
  line-height: 1.6;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.wc-md > :first-child {
  margin-top: 0;
}

.wc-md > :last-child {
  margin-bottom: 0;
}

.wc-md h1 {
  margin: 0 0 var(--space-5);
  font-family: var(--font-display);
  font-size: var(--fs-heading);
  line-height: 1.27;
}

.wc-md h2 {
  margin: var(--space-7) 0 var(--space-3);
  padding-bottom: var(--space-2);
  border-bottom: 1px solid var(--hairline);
  font-size: var(--fs-title);
  line-height: 1.33;
}

.wc-md h3 {
  margin: var(--space-6) 0 var(--space-2);
  font-size: var(--fs-body);
}

.wc-md p,
.wc-md ul,
.wc-md ol,
.wc-md table,
.wc-md pre,
.wc-md blockquote {
  margin: 0 0 var(--space-5);
}

.wc-md ul,
.wc-md ol {
  padding-left: 20px;
}

.wc-md li {
  margin: var(--space-1) 0;
}

.wc-md li::marker {
  color: var(--text-tertiary);
}

.wc-md a,
.wc-md .wc-md-link {
  color: var(--accent-text);
  text-decoration: underline;
  text-decoration-thickness: 1px;
  text-underline-offset: 2px;
}

/* A link to a project file is a button (it has no URL); it looks like a link. */
.wc-md .wc-md-link,
.wc-md .wc-md-link:hover:not(:disabled) {
  min-height: 0;
  padding: 0;
  border: 0;
  background: none;
  font: inherit;
  color: var(--accent-text);
  cursor: pointer;
}

.wc-md code {
  padding: 1px 4px;
  border-radius: 4px;
  background: var(--surface-3);
  font-family: var(--font-mono);
  font-size: 0.92em;
}

/* Code blocks scroll sideways and never wrap. */
.wc-md pre {
  overflow-x: auto;
  padding: var(--space-4) var(--space-5);
  border: 1px solid var(--hairline);
  border-radius: var(--radius-control);
  background: var(--surface-1);
  font-size: var(--fs-secondary);
  line-height: 1.55;
  white-space: pre;
  overflow-wrap: normal;
}

.wc-md pre code {
  padding: 0;
  background: none;
  font-size: inherit;
}

.wc-md blockquote {
  padding: var(--space-2) var(--space-5);
  border-left: 3px solid var(--hairline-strong);
  color: var(--text-secondary);
}

.wc-md table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--fs-secondary);
  font-variant-numeric: tabular-nums;
}

.wc-md th {
  padding: var(--space-2) var(--space-4);
  border-bottom: 1px solid var(--hairline-strong);
  color: var(--text-secondary);
  font-weight: 600;
  text-align: left;
}

.wc-md td {
  padding: var(--space-2) var(--space-4);
  border-bottom: 1px solid var(--hairline);
}

.wc-md hr {
  margin: var(--space-7) 0;
  border: 0;
  border-top: 1px solid var(--hairline);
}

/* Task lists: read-only check boxes in the accent. */
.wc-md input[type='checkbox'] {
  margin: 0 var(--space-3) 0 0;
  vertical-align: -2px;
  accent-color: var(--accent-fill);
}

.wc-md li:has(> input[type='checkbox']) {
  list-style: none;
  margin-left: -20px;
}
```

Checks (each prints nothing): `grep -n "assistant-markdown" src/app.css`; `grep -nE '#[0-9a-fA-F]{3,8}\b|\b(rgba?|hsla?)\s*\(' src/app.css`.

- [ ] **Step 5: Run the tests**

Run: `cd frontend && npx vitest run src/markdown src/windows src/store/windowStore.test.ts src/assistant/AssistantPanel.test.tsx` → PASS.
Then `npm test` → PASS, `npm run lint` → no error, `npm run build` → succeeds, `npm run e2e` → PASS (the happy path opens `report.md`, a run file: it now shows rendered, and the window still contains "report.md" and "Done.").

Manual check in `npm run dev`: open a stage's `rules.md` (rendered, 68-character column, the meta line); the toggle and Cmd/Ctrl+E (or the R19 fallback) switch to the raw editor; edit, switch back: the rendered view shows the edit and the window says it is not saved; a relative link opens the other file; a `<script>` line in the file shows as text; maximize, then Escape restores, a second Escape closes; Light and Dark both read well.

- [ ] **Step 6: Commit**

```bash
git add -A frontend/src
git commit -m "9: Markdown viewer: rendered .md windows with a raw toggle, safe links, one .wc-md style set" \
  -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
