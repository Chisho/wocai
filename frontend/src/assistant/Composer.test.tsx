import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import { INDEX_TRUNCATED_NOTE } from '../files/useScopeIndex'
import { useAppStore } from '../store/appStore'
import { useAssistantStore } from '../store/assistantStore'
import { useUserStore } from '../store/userStore'
import { Composer, type ComposerProps } from './Composer'

function renderComposer(props: Partial<ComposerProps> = {}) {
  const handlers = {
    onSend: vi.fn().mockResolvedValue(undefined),
    onCancel: vi.fn(),
    onOpenMemory: vi.fn(),
    onManageModels: vi.fn(),
  }
  render(
    <>
      <section data-assistant-panel>
        <Composer projectId="demo" canSend busy={false} {...handlers} {...props} />
      </section>
      <button type="button">Outside</button>
    </>,
  )
  return { ...handlers, textarea: screen.getByPlaceholderText('Ask the Assistant') as HTMLTextAreaElement }
}

beforeEach(() => {
  useAppStore.setState({ models: [] })
  useAssistantStore.getState().resetTurns()
  useUserStore.setState({
    settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model: 'glm', pins: [] },
  })
  vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => ({
    root,
    truncated: false,
    paths: root === 'files' ? ['files/plan.md', 'files/data.csv'] : ['agents/a/soul.md'],
  }))
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('Composer', () => {
  it('@ lists the files of files/ and agents/; Enter attaches the chosen one and does not send', async () => {
    const { textarea, onSend } = renderComposer()
    fireEvent.change(textarea, { target: { value: 'use @pl', selectionStart: 7 } })
    expect(await screen.findByRole('option', { name: /plan\.md/ })).toBeTruthy()
    expect(screen.queryByRole('option', { name: /data\.csv/ })).toBeNull()
    expect(api.fileIndex).toHaveBeenCalledWith('demo', 'files')
    expect(api.fileIndex).toHaveBeenCalledWith('demo', 'agents')
    fireEvent.keyDown(textarea, { key: 'Enter' })
    expect(screen.getByRole('button', { name: 'Remove plan.md' })).toBeTruthy()
    expect(textarea.value).toBe('use ')
    expect(onSend).not.toHaveBeenCalled()
  })

  it('a caret that moves out of the @word closes the list; a caret that stays keeps it', async () => {
    const { textarea } = renderComposer()
    fireEvent.change(textarea, { target: { value: 'use @pl', selectionStart: 7 } })
    await screen.findByRole('option', { name: /plan\.md/ })
    textarea.setSelectionRange(7, 7)
    fireEvent.keyUp(textarea, { key: 'ArrowRight' })
    expect(screen.getByRole('listbox', { name: 'Project files' })).toBeTruthy()
    textarea.setSelectionRange(2, 2)
    fireEvent.select(textarea)
    expect(screen.queryByRole('listbox', { name: 'Project files' })).toBeNull()
  })

  it('a caret that moves to another @word puts the selection back on the first match', async () => {
    const { textarea } = renderComposer()
    fireEvent.change(textarea, { target: { value: '@p and @d', selectionStart: 9 } })
    await screen.findByRole('option', { name: /data\.csv/ })
    fireEvent.keyDown(textarea, { key: 'ArrowDown' })
    expect(screen.getByRole('option', { name: /data\.csv/ }).getAttribute('aria-selected')).toBe('true')
    // The second row was selected; the first word has one match only.
    textarea.setSelectionRange(2, 2)
    fireEvent.select(textarea)
    const options = await screen.findAllByRole('option')
    expect(options[0].getAttribute('aria-selected')).toBe('true')
    expect(options.slice(1).every((option) => option.getAttribute('aria-selected') === 'false')).toBe(true)
  })

  it('the key-up of Esc does not open the list again', async () => {
    const { textarea } = renderComposer()
    fireEvent.change(textarea, { target: { value: '@', selectionStart: 1 } })
    await screen.findByRole('listbox', { name: 'Project files' })
    fireEvent.keyDown(textarea, { key: 'Escape' })
    fireEvent.keyUp(textarea, { key: 'Escape' })
    expect(screen.queryByRole('listbox', { name: 'Project files' })).toBeNull()
  })

  it('a blur closes the list, unless the focus goes into the list', async () => {
    const { textarea } = renderComposer()
    fireEvent.change(textarea, { target: { value: '@', selectionStart: 1 } })
    const list = await screen.findByRole('listbox', { name: 'Project files' })
    fireEvent.blur(textarea, { relatedTarget: list })
    expect(screen.getByRole('listbox', { name: 'Project files' })).toBeTruthy()
    fireEvent.blur(textarea, { relatedTarget: screen.getByRole('button', { name: 'Outside' }) })
    expect(screen.queryByRole('listbox', { name: 'Project files' })).toBeNull()
  })

  it('a pick puts the caret where the @word was', async () => {
    const { textarea } = renderComposer()
    fireEvent.change(textarea, { target: { value: 'use @pl more', selectionStart: 7 } })
    fireEvent.click(await screen.findByRole('option', { name: /plan\.md/ }))
    expect(textarea.value).toBe('use  more')
    expect(textarea.selectionStart).toBe(4)
    expect(textarea.selectionEnd).toBe(4)
  })

  it('shows a failed index and a cut index in the list, and the notes are not options', async () => {
    vi.mocked(api.fileIndex).mockRejectedValue(new ApiError(500, 'boom', 'the disk is gone'))
    const { textarea } = renderComposer()
    fireEvent.change(textarea, { target: { value: '@', selectionStart: 1 } })
    expect(await screen.findByText("Couldn't load the file list.")).toBeTruthy()
    expect(screen.queryByText('No file matches.')).toBeNull()
    fireEvent.keyDown(textarea, { key: 'Escape' })

    vi.mocked(api.fileIndex).mockImplementation(async (_p, root) => ({ root, truncated: true, paths: [`${root}/plan.md`] }))
    fireEvent.change(textarea, { target: { value: '@p', selectionStart: 2 } })
    expect(await screen.findByText(INDEX_TRUNCATED_NOTE)).toBeTruthy()
    const list = screen.getByRole('listbox', { name: 'Project files' })
    expect(screen.getAllByRole('option')).toHaveLength(2)
    for (const row of Array.from(list.querySelectorAll('li:not([role="option"])'))) {
      expect(row.getAttribute('role')).toBe('presentation')
    }
  })

  it('a list that opens again does not show the old index', async () => {
    const { textarea } = renderComposer()
    fireEvent.change(textarea, { target: { value: '@', selectionStart: 1 } })
    await screen.findByRole('option', { name: /plan\.md/ })
    fireEvent.keyDown(textarea, { key: 'Escape' })
    vi.mocked(api.fileIndex).mockReturnValue(new Promise(() => {}))
    fireEvent.change(textarea, { target: { value: '@p', selectionStart: 2 } })
    expect(await screen.findByText('Loading…')).toBeTruthy()
    expect(screen.queryByRole('option')).toBeNull()
  })

  it('the + menu opens the same file list, and the memory', async () => {
    const { onOpenMemory } = renderComposer()
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Attach a project file…' }))
    expect(await screen.findByRole('listbox', { name: 'Project files' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Open memory' }))
    expect(onOpenMemory).toHaveBeenCalled()
  })

  it('Esc stops the turn only when focus is in the Assistant panel (R19)', () => {
    const { textarea, onCancel } = renderComposer({ busy: true })
    textarea.focus()
    fireEvent.keyDown(textarea, { key: 'Escape' })
    expect(onCancel).toHaveBeenCalledTimes(1)
    const outside = screen.getByRole('button', { name: 'Outside' })
    outside.focus()
    fireEvent.keyDown(outside, { key: 'Escape' })
    expect(onCancel).toHaveBeenCalledTimes(1)
  })

  it('Esc closes the @ list first, and does not stop the turn', async () => {
    const { textarea, onCancel } = renderComposer({ busy: true })
    textarea.focus()
    fireEvent.change(textarea, { target: { value: '@', selectionStart: 1 } })
    await screen.findByRole('listbox', { name: 'Project files' })
    fireEvent.keyDown(textarea, { key: 'Escape' })
    expect(screen.queryByRole('listbox', { name: 'Project files' })).toBeNull()
    expect(onCancel).not.toHaveBeenCalled()
  })

  it('closes the @ list after a message is sent', async () => {
    const { textarea, onSend } = renderComposer()
    fireEvent.change(textarea, { target: { value: 'use @pl', selectionStart: 7 } })
    await screen.findByRole('listbox', { name: 'Project files' })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(onSend).toHaveBeenCalled())
    await waitFor(() => expect(textarea.value).toBe(''))
    expect(screen.queryByRole('listbox', { name: 'Project files' })).toBeNull()
  })

  it('Send becomes Stop during a turn', () => {
    const { onCancel } = renderComposer({ busy: true })
    expect(screen.queryByRole('button', { name: 'Send' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(onCancel).toHaveBeenCalled()
  })

  it('the user can type the next message during a turn, but not send it', () => {
    const { textarea, onSend } = renderComposer({ busy: true })
    expect(textarea.disabled).toBe(false)
    fireEvent.change(textarea, { target: { value: 'next' } })
    fireEvent.keyDown(textarea, { key: 'Enter' })
    expect(onSend).not.toHaveBeenCalled()
    expect(textarea.value).toBe('next')
  })

  it('Send is disabled while no model is chosen', () => {
    const { textarea } = renderComposer({ canSend: false })
    fireEvent.change(textarea, { target: { value: 'hi' } })
    const send = screen.getByRole('button', { name: 'Send' }) as HTMLButtonElement
    expect(send.disabled).toBe(true)
    expect(send.title).toBe('Choose a model first')
  })
})
