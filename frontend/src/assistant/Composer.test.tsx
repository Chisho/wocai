import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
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
