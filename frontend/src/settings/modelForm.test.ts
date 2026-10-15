import { describe, expect, it } from 'vitest'

import { EMPTY_DRAFT, draftFromView, draftProblem, hostOf, toModelPayload } from './modelForm'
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
  context_window: null,
  prices: null,
  send_reasoning: false,
  reasoning_effort: null,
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
    const payload = toModelPayload(draft({ key: 'sk-typed-value' }), 'create')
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
    const payload = toModelPayload(draft({ key: '' }), 'create')
    expect('api_key' in payload).toBe(false)
    expect(JSON.stringify(payload)).not.toContain('api_key')
  })

  it('treats a whitespace-only key field as untouched', () => {
    expect('api_key' in toModelPayload(draft({ key: '   ' }), 'create')).toBe(false)
  })

  it('trims the key it does send, so a pasted trailing newline cannot break auth', () => {
    expect(toModelPayload(draft({ key: '  sk-pasted\n' }), 'create').api_key).toBe('sk-pasted')
  })

  it('sends the key file name instead of a key when the source is a file', () => {
    const payload = toModelPayload(draft({ keySource: 'file', keyFile: 'zai.key' }), 'create')
    expect(payload.api_key_file).toBe('zai.key')
    expect('api_key' in payload).toBe(false)
  })

  it('omits both key members when a file-backed entry names no file', () => {
    const payload = toModelPayload(draft({ keySource: 'file', keyFile: '' }), 'create')
    expect('api_key' in payload).toBe(false)
    expect('api_key_file' in payload).toBe(false)
  })

  it('omits blank sampling fields so the server keeps its own defaults', () => {
    const payload = toModelPayload(draft({ temperature: '', maxTokens: '' }), 'create')
    expect('temperature' in payload).toBe(false)
    expect('max_tokens' in payload).toBe(false)
  })

  it('sends sampling fields as numbers, not strings', () => {
    const payload = toModelPayload(draft({ temperature: '0.2', maxTokens: '4096' }), 'create')
    expect(payload.temperature).toBe(0.2)
    expect(payload.max_tokens).toBe(4096)
  })

  it('trims the label, base url and model name', () => {
    const payload = toModelPayload(draft({ label: ' glm ', base_url: ' http://x/v1 ', model: ' m ' }), 'create')
    expect(payload).toMatchObject({ label: 'glm', base_url: 'http://x/v1', model: 'm' })
  })
})

describe('the context window', () => {
  it('omits the field on create when it is blank', () => {
    expect('context_window' in toModelPayload(draft({ contextWindow: '' }), 'create')).toBe(false)
    expect('context_window' in toModelPayload(draft({ contextWindow: '  ' }), 'create')).toBe(false)
  })

  it('sends null on edit when it is blank, so a cleared field clears the stored value', () => {
    const payload = toModelPayload(draft({ contextWindow: '' }), 'edit')
    expect('context_window' in payload).toBe(true)
    expect(payload.context_window).toBeNull()
  })

  it('sends a number when one is typed', () => {
    expect(toModelPayload(draft({ contextWindow: ' 32768 ' }), 'create').context_window).toBe(32_768)
    expect(toModelPayload(draft({ contextWindow: '1024' }), 'edit').context_window).toBe(1_024)
  })

  it('round-trips a stored value, and a stored none as blank', () => {
    expect(draftFromView({ ...STORED, context_window: 131_072 }).contextWindow).toBe('131072')
    expect(draftFromView(STORED).contextWindow).toBe('')
    expect(toModelPayload(draftFromView({ ...STORED, context_window: 131_072 }), 'edit').context_window).toBe(131_072)
  })

  it.each(['1023', '0', '-5', '4096.5', 'big'])('refuses %j', (value) => {
    expect(draftProblem(draft({ key: 'sk-x', contextWindow: value }), 'create')).toMatch(/Context window/)
  })

  it('accepts blank and the minimum', () => {
    expect(draftProblem(draft({ key: 'sk-x', contextWindow: '' }), 'create')).toBeNull()
    expect(draftProblem(draft({ key: 'sk-x', contextWindow: '1024' }), 'create')).toBeNull()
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
    expect('api_key' in toModelPayload(draftFromView(STORED), 'edit')).toBe(false)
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

describe('the prices', () => {
  const priced = { ...STORED, prices: { input: 0.3, cached_input: null, output: 1.2 } }

  it('round-trips stored prices; a missing cached price shows blank', () => {
    const d = draftFromView(priced)
    expect([d.priceInput, d.priceCached, d.priceOutput]).toEqual(['0.3', '', '1.2'])
    expect(toModelPayload(d, 'edit').prices).toEqual({ input: 0.3, cached_input: null, output: 1.2 })
  })

  it('omits prices on create when all three are blank, and sends null on edit', () => {
    expect('prices' in toModelPayload(draft(), 'create')).toBe(false)
    expect(toModelPayload(draft(), 'edit').prices).toBeNull()
  })

  it('accepts 0, refuses a negative number or text', () => {
    expect(draftProblem(draft({ key: 'k', priceInput: '0', priceOutput: '0' }), 'create')).toBeNull()
    expect(draftProblem(draft({ key: 'k', priceInput: '-1', priceOutput: '1' }), 'create')).toMatch(/price must be a number/)
    expect(draftProblem(draft({ key: 'k', priceInput: 'cheap', priceOutput: '1' }), 'create')).toMatch(/price must be a number/)
  })

  it('names the field and the typed value in the message', () => {
    expect(draftProblem(draft({ key: 'k', priceInput: 'cheap', priceOutput: '1' }), 'create')).toBe(
      'The input price must be a number of 0 or more, or blank. You typed "cheap".',
    )
    expect(draftProblem(draft({ key: 'k', priceInput: '1', priceCached: '-2', priceOutput: '1' }), 'create')).toBe(
      'The cached input price must be a number of 0 or more, or blank. You typed "-2".',
    )
    expect(draftProblem(draft({ key: 'k', priceInput: '1', priceOutput: ' x ' }), 'create')).toBe(
      'The output price must be a number of 0 or more, or blank. You typed "x".',
    )
  })

  it('needs the input and the output price together; a cached price alone is refused', () => {
    expect(draftProblem(draft({ key: 'k', priceInput: '1' }), 'create')).toMatch(/Give the input and the output price/)
    expect(draftProblem(draft({ key: 'k', priceCached: '1' }), 'create')).toMatch(/Give the input and the output price/)
  })
})

describe('the reasoning fields (CR-014)', () => {
  it('sends the flag, and the trimmed effort when typed, on a create', () => {
    const payload = toModelPayload(draft({ sendReasoning: true, reasoningEffort: ' high ' }), 'create')
    expect(payload.send_reasoning).toBe(true)
    expect(payload.reasoning_effort).toBe('high')
  })

  it('leaves the effort out on a create when it is blank', () => {
    const payload = toModelPayload(draft(), 'create')
    expect(payload.send_reasoning).toBe(false)
    expect('reasoning_effort' in payload).toBe(false)
  })

  it('sends an explicit null on an edit when the effort is blank', () => {
    const payload = toModelPayload(draft({ reasoningEffort: '  ' }), 'edit')
    expect('reasoning_effort' in payload).toBe(true)
    expect(payload.reasoning_effort).toBeNull()
  })

  it('round-trips the stored values', () => {
    const edited = draftFromView({ ...STORED, send_reasoning: true, reasoning_effort: 'max' })
    expect(edited).toMatchObject({ sendReasoning: true, reasoningEffort: 'max' })
    expect(toModelPayload(edited, 'edit')).toMatchObject({ send_reasoning: true, reasoning_effort: 'max' })
    expect(draftFromView(STORED)).toMatchObject({ sendReasoning: false, reasoningEffort: '' })
  })

  it.each(['High', 'a b', 'abcdefghijklmnopq', 'low1'])('names the field for the effort %j', (value) => {
    expect(draftProblem(draft({ key: 'sk-x', reasoningEffort: value }), 'create')).toMatch(/Reasoning effort/)
  })

  it.each(['low', 'max', 'abcdefghijklmnop', ''])('accepts the effort %j', (value) => {
    expect(draftProblem(draft({ key: 'sk-x', reasoningEffort: value }), 'create')).toBeNull()
  })
})

describe('hostOf', () => {
  it('gives the host of a base URL, and the text itself when it is not a URL', () => {
    expect(hostOf('https://api.z.ai/api/coding/paas/v4')).toBe('api.z.ai')
    expect(hostOf('http://localhost:8711/v1')).toBe('localhost:8711')
    expect(hostOf('not a url')).toBe('not a url')
  })
})
