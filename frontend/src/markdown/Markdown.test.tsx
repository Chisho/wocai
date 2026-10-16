import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { slugify } from './anchors'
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

  it('a percent-encoded ../ that leaves the project is plain text', () => {
    const open = vi.fn()
    render(<Markdown text="[up](%2e%2e/%2E%2E/x.md)" basePath="files" onOpenProjectFile={open} />)
    expect(screen.queryByRole('button', { name: 'up' })).toBeNull()
    expect(screen.getByText('up')).toBeTruthy()
    expect(open).not.toHaveBeenCalled()
  })

  it('an HTML entity in a link target is decoded by the parser, then checked like any target', () => {
    const open = vi.fn()
    render(
      <Markdown
        text={'[dots](&#46;&#46;/&#x2e;&#x2e;/x.md) [script](java&#x73;cript:alert(1)) [ok](&#x66;iles/a.md)'}
        basePath="files"
        onOpenProjectFile={open}
      />,
    )
    // Out of the project, and a script scheme: both plain text.
    expect(screen.queryByRole('button', { name: 'dots' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'script' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'script' })).toBeNull()
    expect(screen.getByText('dots')).toBeTruthy()
    expect(screen.getByText('script')).toBeTruthy()
    // An entity that spells an ordinary name is that name.
    fireEvent.click(screen.getByRole('button', { name: 'ok' }))
    expect(open).toHaveBeenCalledTimes(1)
    expect(open).toHaveBeenCalledWith('files/files/a.md')
  })

  it('a backslash path is plain text: no file name has a backslash', () => {
    const open = vi.fn()
    render(<Markdown text={'[win](<..\\..\\x.md>) [dir](<sub\\x.md>)'} basePath="files" onOpenProjectFile={open} />)
    expect(screen.queryByRole('button', { name: 'win' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'dir' })).toBeNull()
    expect(screen.getByText('win')).toBeTruthy()
    expect(open).not.toHaveBeenCalled()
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

/** The element with this id inside `root` (no selector is built from an id). */
function byId(root: ParentNode, id: string): HTMLElement {
  const found = Array.from(root.querySelectorAll<HTMLElement>('[id]')).find((element) => element.id === id)
  if (!found) throw new Error(`no element with the id ${id}`)
  return found
}

/** A text's heading ids, without the prefix of the text. */
function headingIdsOf(root: HTMLElement): string[] {
  const prefix = (root.querySelector('.wc-md') as HTMLElement).dataset.headingPrefix ?? ''
  return Array.from(root.querySelectorAll('h1, h2, h3')).map((heading) => (heading.id ? heading.id.slice(prefix.length) : ''))
}

/** A scroll region at the top of the page, and the top of each element in it. */
function placeAt(scroller: HTMLElement, tops: Record<string, [HTMLElement, number]>) {
  scroller.getBoundingClientRect = () => ({ top: 20 }) as DOMRect
  for (const [element, top] of Object.values(tops)) element.getBoundingClientRect = () => ({ top }) as DOMRect
}

describe('Markdown anchors', () => {
  it('slugify: lowercase, spaces to -, no punctuation, marks and NFC kept', () => {
    expect(slugify('The Scope, in 3 Steps!')).toBe('the-scope-in-3-steps')
    expect(slugify('Über: café')).toBe('über-café')
    expect(slugify('???')).toBe('')
    // A combining mark stays, and the same text in NFD gives the same id.
    expect(slugify('cafe' + String.fromCharCode(0x301) + ' au lait')).toBe('caf' + String.fromCharCode(0xe9) + '-au-lait')
    expect(slugify('हिन्दी')).toBe('हिन्दी')
  })

  it('every heading has an id; a repeated heading gets -1, -2', () => {
    const { container } = render(<Markdown text={'# Intro\n\n## Intro\n\n### Intro\n\n## Intro 1\n\n## ???'} />)
    expect(headingIdsOf(container)).toEqual(['intro', 'intro-1', 'intro-2', 'intro-1-1', ''])
  })

  it('the text of the Markdown cannot set an id', () => {
    const { container } = render(<Markdown text={'<h1 id="x">a</h1>\n\n# b'} />)
    expect(container.querySelector('#x')).toBeNull()
    expect(headingIdsOf(container)).toEqual(['b'])
  })

  it('two texts on one page share no heading id, and each anchor scrolls its own text', () => {
    const { container } = render(
      <>
        <div className="wc-md-scroll" data-testid="first">
          <Markdown text={'[go](#summary)\n\n## Summary'} />
        </div>
        <div className="wc-md-scroll" data-testid="second">
          <Markdown text={'[go](#summary)\n\n## Summary'} />
        </div>
      </>,
    )
    const ids = Array.from(container.querySelectorAll('h2')).map((heading) => heading.id)
    expect(ids).toHaveLength(2)
    expect(new Set(ids).size).toBe(2)
    for (const [name, top] of [['first', 300], ['second', 500]] as const) {
      const scroller = screen.getByTestId(name)
      placeAt(scroller, { h: [scroller.querySelector('h2') as HTMLElement, top] })
      fireEvent.click(scroller.querySelector('a') as HTMLElement)
      expect(scroller.scrollTop).toBe(top - 20)
    }
  })

  it('a #anchor link scrolls the scroll region to the heading, and the address stays', () => {
    window.location.hash = ''
    const { container } = render(
      <div className="wc-md-scroll" data-testid="scroller">
        <Markdown text={'[go](#the-end)\n\n# Start\n\n# The End'} />
      </div>,
    )
    const scroller = screen.getByTestId('scroller')
    placeAt(scroller, { h: [container.querySelectorAll('h1')[1] as HTMLElement, 320] })
    scroller.scrollTop = 5
    const notPrevented = fireEvent.click(screen.getByRole('link', { name: 'go' }))
    expect(notPrevented).toBe(false)
    expect(scroller.scrollTop).toBe(305)
    expect(window.location.hash).toBe('')
  })

  it('an anchor finds a heading by a case-insensitive match, and one with no heading does nothing', () => {
    render(
      <div className="wc-md-scroll" data-testid="scroller">
        <Markdown text={'[a](#THE-END) [b](#nowhere)\n\n# The End'} />
      </div>,
    )
    const scroller = screen.getByTestId('scroller')
    placeAt(scroller, { h: [scroller.querySelector('h1') as HTMLElement, 70] })
    fireEvent.click(screen.getByRole('link', { name: 'b' }))
    expect(scroller.scrollTop).toBe(0)
    fireEvent.click(screen.getByRole('link', { name: 'a' }))
    expect(scroller.scrollTop).toBe(50)
  })

  it('a footnote: its reference scrolls to the note, the back-reference to the reference, and the ids carry the prefix', () => {
    const { container } = render(
      <div className="wc-md-scroll" data-testid="scroller">
        <Markdown text={'A claim[^1].\n\n# Heading\n\n[^1]: The source.'} />
      </div>,
    )
    const scroller = screen.getByTestId('scroller')
    const prefix = (container.querySelector('.wc-md') as HTMLElement).dataset.headingPrefix as string
    const note = byId(container, `${prefix}fn-1`)
    const reference = byId(container, `${prefix}fnref-1`)
    placeAt(scroller, { note: [note, 420], reference: [reference, 60] })
    expect(container.querySelector('section h2')?.id).toBe(`${prefix}footnote-label`)

    fireEvent.click(reference)
    expect(scroller.scrollTop).toBe(400)
    fireEvent.click(note.querySelector('a') as HTMLElement)
    expect(scroller.scrollTop).toBe(440)
  })

  it('two texts that both have [^1] share no id, and each footnote link scrolls its own text', () => {
    const text = 'A claim[^1].\n\n[^1]: The source.'
    const { container } = render(
      <>
        <div className="wc-md-scroll" data-testid="first">
          <Markdown text={text} />
        </div>
        <div className="wc-md-scroll" data-testid="second">
          <Markdown text={text} />
        </div>
      </>,
    )
    const ids = Array.from(container.querySelectorAll('[id]')).map((element) => element.id)
    expect(ids).toHaveLength(6)
    expect(new Set(ids).size).toBe(6)
    for (const name of ['first', 'second']) {
      const scroller = screen.getByTestId(name)
      const note = scroller.querySelector('li') as HTMLElement
      placeAt(scroller, { note: [note, 220] })
      fireEvent.click(scroller.querySelector('sup a') as HTMLElement)
      expect(scroller.scrollTop).toBe(200)
    }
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

  it('resolveProjectPath refuses an encoded .., and a backslash in any form', () => {
    expect(resolveProjectPath('files', '%2e%2e/%2e%2e/x.md')).toBeNull()
    expect(resolveProjectPath('files', '%2E%2E%2F%2E%2E%2Fx.md')).toBeNull()
    expect(resolveProjectPath('files/sub', '%2e%2e/x.md')).toBe('files/x.md')
    expect(resolveProjectPath('files', '..\\..\\x.md')).toBeNull()
    expect(resolveProjectPath('files', 'sub\\x.md')).toBeNull()
    expect(resolveProjectPath('files', '..%5C..%5Cx.md')).toBeNull()
  })

  it('classifyLink alone does not let a javascript: or data: target through', () => {
    expect(classifyLink('javascript:x', 'files')).toEqual({ kind: 'none' })
    expect(classifyLink('JavaScript:alert(1)', 'files')).toEqual({ kind: 'none' })
    expect(classifyLink(' javascript:x', 'files')).toEqual({ kind: 'none' })
    expect(classifyLink('data:text/html,x', 'files')).toEqual({ kind: 'none' })
    expect(classifyLink('vbscript:x', 'files')).toEqual({ kind: 'none' })
  })

  it('classifyLink names the kind of every link', () => {
    expect(classifyLink('https://a.b', '')).toEqual({ kind: 'web', href: 'https://a.b' })
    expect(classifyLink('#top', '')).toEqual({ kind: 'anchor', href: '#top' })
    expect(classifyLink('x.md', 'files')).toEqual({ kind: 'project', path: 'files/x.md' })
    expect(classifyLink('', 'files')).toEqual({ kind: 'none' })
    expect(classifyLink(undefined, 'files')).toEqual({ kind: 'none' })
  })
})
