import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import type { ModelView } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useUserStore } from '../store/userStore'
import { Setup } from './Setup.tsx'

const MODEL: ModelView = { label: 'zai', base_url: 'https://x', model: 'glm', key_set: true, key_file: null, temperature: 0.2, max_tokens: 4096, context_window: null, prices: null, send_reasoning: false, reasoning_effort: null }

beforeEach(() => {
  useAppStore.setState({ models: [MODEL] })
})

afterEach(() => cleanup())

describe('Setup, the Assistant model step', () => {
  it('is disabled before the user settings load, with the note', () => {
    useUserStore.setState({ settings: null, loaded: false, loadError: null })
    render(<Setup onOpen={() => {}} onSkip={() => {}} />)
    expect((screen.getByLabelText('Assistant model') as HTMLSelectElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: 'Use this model' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText('Loading your settings…')).toBeTruthy()
  })

  it('is on once the settings are there', () => {
    useUserStore.setState({
      settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model: null, pins: [] },
      loaded: true,
      loadError: null,
    })
    render(<Setup onOpen={() => {}} onSkip={() => {}} />)
    expect((screen.getByLabelText('Assistant model') as HTMLSelectElement).disabled).toBe(false)
    expect((screen.getByRole('button', { name: 'Use this model' }) as HTMLButtonElement).disabled).toBe(false)
    expect(screen.queryByText('Loading your settings…')).toBeNull()
  })
})
