import { describe, expect, it } from 'vitest'

import type { AppSettings, ModelView } from '../api/runTypes'
import { decideSetup, needsSetup, setupStep } from './setup'

const model: ModelView = { label: 'zai', base_url: 'https://x', model: 'glm', key_set: true, key_file: null, temperature: 0.2, max_tokens: 4096, context_window: null }
const settings = (assistant: string | null): AppSettings => ({
  version: 1,
  assistant_model: assistant,
  defaults: { stage_token_budget: 1, max_iterations: 1, script_timeout_s: 1, script_memory_cap_mb: 1, script_output_cap_bytes: 1, history_max_entries: 1, history_max_bytes: 1, history_blob_cap_bytes: 1, history_mirror_cap_bytes: 1, masking: { enabled: true, trigger_ratio: 0.6, keep_recent: 5, min_clear_tokens: 20000 } },
})

describe('needsSetup', () => {
  it('is true with no model, true with a model but no Assistant model, false otherwise', () => {
    expect(needsSetup([], settings(null))).toBe(true)
    expect(needsSetup([model], settings(null))).toBe(true)
    expect(needsSetup([model], settings('zai'))).toBe(false)
  })
})

describe('decideSetup', () => {
  it('waits for the app store, then latches on what it finds', () => {
    expect(decideSetup('pending', false, [], settings(null))).toBe('pending')
    expect(decideSetup('pending', true, [], settings(null))).toBe('active')
    expect(decideSetup('pending', true, [model], settings('zai'))).toBe('done')
  })

  it('stays active once step 2 has made setup unnecessary (BUG-029)', () => {
    // Step 2's save flips needsSetup to false; the screen must stay for
    // step 3, "Create your first project".
    expect(decideSetup('active', true, [model], settings('zai'))).toBe('active')
  })

  it('never re-opens once the user has left it', () => {
    expect(decideSetup('done', true, [], settings(null))).toBe('done')
  })
})

describe('setupStep', () => {
  it('walks add-model → assistant-model → project', () => {
    expect(setupStep([], settings(null))).toBe('model')
    expect(setupStep([model], settings(null))).toBe('assistant')
    expect(setupStep([model], settings('zai'))).toBe('project')
  })
})
