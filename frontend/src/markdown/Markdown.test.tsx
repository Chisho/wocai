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

describe('Markdown anchors', () => {
  it('slugify: lowercase, spaces to -, no punctuation', () => {
    expect(slugify('The Scope, in 3 Steps!')).toBe('the-scope-in-3-steps')
    expect(slugify('Über: café')).toBe('über-café')
    expect(slugify('???')).toBe('')
  })

  it('every heading has an id; a repeated heading gets -1, -2', () => {
    const { container } = render(<Markdown text={'# Intro\n\n## Intro\n\n### Intro\n\n## Intro 1\n\n## ???'} />)
    const ids = Array.from(container.querySelectorAll('h1, h2, h3')).map((heading) => heading.id)
    expect(ids).toEqual(['intro', 'intro-1', 'intro-2', 'intro-1-1', ''])
  })

  it('the text of the Markdown cannot set an id', () => {
    const { container } = render(<Markdown text={'<h1 id="x">a</h1>\n\n# b'} />)
    expect(container.querySelector('#x')).toBeNull()
    expect(container.querySelector('h1')?.id).toBe('b')
  })

  it('a #anchor link scrolls the scroll region to the heading, and the address stays', () => {
    window.location.hash = ''
    const { container } = render(
      <div className="wc-md-scroll" data-testid="scroller">
        <Markdown text={'[go](#the-end)\n\n# Start\n\n# The End'} />
      </div>,
    )
    const scroller = screen.getByTestId('scroller')
    const heading = container.querySelector('#the-end') as HTMLElement
    scroller.getBoundingClientRect = () => ({ top: 20 }) as DOMRect
    heading.getBoundingClientRect = () => ({ top: 320 }) as DOMRect
    scroller.scrollTop = 5
    const notPrevented = fireEvent.click(screen.getByRole('link', { name: 'go' }))
    expect(notPrevented).toBe(false)
    expect(scroller.scrollTop).toBe(305)
    expect(window.location.hash).toBe('')
  })

  it('an anchor finds a heading by a case-insensitive match, and one with no heading does nothing', () => {
    const { container } = render(
      <div className="wc-md-scroll" data-testid="scroller">
        <Markdown text={'[a](#THE-END) [b](#nowhere)\n\n# The End'} />
      </div>,
    )
    const scroller = screen.getByTestId('scroller')
    scroller.getBoundingClientRect = () => ({ top: 0 }) as DOMRect
    ;(container.querySelector('#the-end') as HTMLElement).getBoundingClientRect = () => ({ top: 50 }) as DOMRect
    fireEvent.click(screen.getByRole('link', { name: 'b' }))
    expect(scroller.scrollTop).toBe(0)
    fireEvent.click(screen.getByRole('link', { name: 'a' }))
    expect(scroller.scrollTop).toBe(50)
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
