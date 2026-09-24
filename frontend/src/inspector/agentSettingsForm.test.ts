import { describe, expect, it } from 'vitest'

import { budgetsPatch, modelPatch } from './agentSettingsForm'

describe('modelPatch', () => {
  it('sends only the model', () => {
    const patch = modelPatch('glm')
    expect(patch).toEqual({ model: 'glm' })
    expect(Object.keys(patch)).toEqual(['model'])
  })

  it('clears the model with null, not an empty string', () => {
    expect(modelPatch(null)).toEqual({ model: null })
  })
})

describe('budgetsPatch', () => {
  const current = { stage_token_budget: 4000, max_iterations: 10 }

  it('replaces the whole budgets object, keeping the field it does not touch at its current value', () => {
    expect(budgetsPatch(current, 'max_iterations', 20)).toEqual({
      budgets: { stage_token_budget: 4000, max_iterations: 20 },
    })
  })

  it('never sends model or outputs alongside a budget change', () => {
    const patch = budgetsPatch(current, 'max_iterations', 20)
    expect(Object.keys(patch)).toEqual(['budgets'])
  })

  it('clears one field to the app default (null) without touching the other', () => {
    expect(budgetsPatch(current, 'stage_token_budget', null)).toEqual({
      budgets: { stage_token_budget: null, max_iterations: 10 },
    })
  })

  it('does not mutate the current budgets object it was given', () => {
    budgetsPatch(current, 'max_iterations', 99)
    expect(current).toEqual({ stage_token_budget: 4000, max_iterations: 10 })
  })
})
