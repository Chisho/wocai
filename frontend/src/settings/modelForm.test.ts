import { describe, expect, it } from 'vitest'

import { EMPTY_DRAFT, draftFromView, draftProblem, toModelPayload } from './modelForm'
import type { ModelDraft } from './modelForm'
import type { ModelView } from '../api/runTypes'

const STORED: ModelView = {
  label: 'glm',
  base_url: 'https://api.z.ai/api/paas/v4',
  model: 'GLM-5.3-Flash',
  key_set: true,
  key_file: null,
  temperature: 0.2,
  max_tokens: 4096,
}

const draft = (overrides: Partial<ModelDraft> = {}): ModelDraft => ({
  ...EMPTY_DRAFT,
  label: 'glm',
  base_url: 'https://api.z.ai/api/paas/v4',
  model: 'GLM-5.3-Flash',
  ...overrides,
})

describe('toModelPayload', () => {
  it('sends a typed key', () => {
    const payload = toModelPayload(draft({ key: 'sk-typed-value' }))
    expect(payload.api_key).toBe('sk-typed-value')
    expect(payload).toMatchObject({
      label: 'glm',
      base_url: 'https://api.z.ai/api/paas/v4',
      model: 'GLM-5.3-Flash',
    })
  })

  it('sends NO api_key member when the key field was not touched', () => {
    // The whole point of this module. An empty string would overwrite a
    // working key with nothing; an absent member tells the server to keep the
    // key it already stores.
    const payload = toModelPayload(draft({ key: '' }))
    expect('api_key' in payload).toBe(false)
    expect(JSON.stringify(payload)).not.toContain('api_key')
  })

  it('treats a whitespace-only key field as untouched', () => {
    expect('api_key' in toModelPayload(draft({ key: '   ' }))).toBe(false)
  })

  it('trims the key it does send, so a pasted trailing newline cannot break auth', () => {
    expect(toModelPayload(draft({ key: '  sk-pasted\n' })).api_key).toBe('sk-pasted')
  })

  it('sends the key file name instead of a key when the source is a file', () => {
    const payload = toModelPayload(draft({ keySource: 'file', keyFile: 'zai.key' }))
    expect(payload.api_key_file).toBe('zai.key')
    expect('api_key' in payload).toBe(false)
  })

  it('omits both key members when a file-backed entry names no file', () => {
    const payload = toModelPayload(draft({ keySource: 'file', keyFile: '' }))
    expect('api_key' in payload).toBe(false)
    expect('api_key_file' in payload).toBe(false)
  })

  it('omits blank sampling fields so the server keeps its own defaults', () => {
    const payload = toModelPayload(draft({ temperature: '', maxTokens: '' }))
    expect('temperature' in payload).toBe(false)
    expect('max_tokens' in payload).toBe(false)
  })

  it('sends sampling fields as numbers, not strings', () => {
    const payload = toModelPayload(draft({ temperature: '0.2', maxTokens: '4096' }))
    expect(payload.temperature).toBe(0.2)
    expect(payload.max_tokens).toBe(4096)
  })

  it('trims the label, base url and model name', () => {
    const payload = toModelPayload(draft({ label: ' glm ', base_url: ' http://x/v1 ', model: ' m ' }))
    expect(payload).toMatchObject({ label: 'glm', base_url: 'http://x/v1', model: 'm' })
  })
})

describe('draftFromView', () => {
  it('never carries a key, because the server never sent one', () => {
    expect(draftFromView(STORED).key).toBe('')
  })

  it('round-trips the key file name, which is not a secret', () => {
    const fileBacked = { ...STORED, key_file: 'zai.key' }
    const result = draftFromView(fileBacked)
    expect(result.keySource).toBe('file')
    expect(result.keyFile).toBe('zai.key')
  })

  it('round-trips the sampling settings as editable strings', () => {
    expect(draftFromView(STORED)).toMatchObject({ temperature: '0.2', maxTokens: '4096' })
  })

  it('produces a payload that keeps the stored key when nothing is edited', () => {
    expect('api_key' in toModelPayload(draftFromView(STORED))).toBe(false)
  })
})

describe('draftProblem', () => {
  it('accepts a complete new entry', () => {
    expect(draftProblem(draft({ key: 'sk-x' }), 'create')).toBeNull()
  })

  it('requires a key source on a new entry', () => {
    expect(draftProblem(draft(), 'create')).toMatch(/key/i)
  })

  it('does not require a key when editing — blank means keep the stored one', () => {
    expect(draftProblem(draft(), 'edit')).toBeNull()
  })

  it.each(['label', 'base_url', 'model'] as const)('requires %s', (field) => {
    expect(draftProblem(draft({ [field]: '', key: 'sk-x' }), 'create')).not.toBeNull()
  })

  it('rejects sampling values that are not numbers', () => {
    expect(draftProblem(draft({ key: 'sk-x', temperature: 'warm' }), 'create')).toMatch(/Temperature/)
    expect(draftProblem(draft({ key: 'sk-x', maxTokens: '2.5' }), 'create')).toMatch(/whole number/)
  })
})
