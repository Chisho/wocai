import { describe, expect, it } from 'vitest'

import type { ModelView } from '../api/runTypes'
import { decideSetup, needsSetup, setupStep } from './setup'

const model: ModelView = { label: 'zai', base_url: 'https://x', model: 'glm', key_set: true, key_file: null, temperature: 0.2, max_tokens: 4096, context_window: null, prices: null, send_reasoning: false, reasoning_effort: null }

describe('needsSetup', () => {
  it('is true with no model, true with a model but no Assistant model of this user, false otherwise', () => {
    expect(needsSetup([], null)).toBe(true)
    expect(needsSetup([model], null)).toBe(true)
    expect(needsSetup([model], 'zai')).toBe(false)
  })
})

describe('decideSetup', () => {
  it('waits until the models and the user settings are loaded, then latches on what it finds', () => {
    expect(decideSetup('pending', false, [], null)).toBe('pending')
    expect(decideSetup('pending', true, [], null)).toBe('active')
    expect(decideSetup('pending', true, [model], 'zai')).toBe('done')
  })

  it('stays active once step 2 has made setup unnecessary (BUG-029)', () => {
    // Step 2's save flips needsSetup to false; the screen must stay for
    // step 3, "Create your first project".
    expect(decideSetup('active', true, [model], 'zai')).toBe('active')
  })

  it('never re-opens once the user has left it', () => {
    expect(decideSetup('done', true, [], null)).toBe('done')
  })
})

describe('setupStep', () => {
  it('walks add a model → choose the Assistant model → create a project', () => {
    expect(setupStep([], null)).toBe('model')
    expect(setupStep([model], null)).toBe('assistant')
    expect(setupStep([model], 'zai')).toBe('project')
  })

  it('a model exists and no Assistant model is chosen: setup starts at step 2 (SPEC §14)', () => {
    expect(setupStep([model], null)).toBe('assistant')
  })
})
