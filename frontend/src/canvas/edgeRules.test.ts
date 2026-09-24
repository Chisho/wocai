import { expect, it } from 'vitest'

import { edgeTypeFor } from './edgeRules'

it('maps each legal pairing to its edge type', () => {
  expect(edgeTypeFor('input', 'agent')).toBe('data_in')
  expect(edgeTypeFor('output', 'agent')).toBe('chain')
  expect(edgeTypeFor('script', 'stage')).toBe('attach')
})

it('refuses pairings the server would reject', () => {
  expect(edgeTypeFor('agent', 'agent')).toBeNull()
  // D6: an Output is docked to its agent, not wired to it — nothing sources
  // an edge from an agent to its own Output.
  expect(edgeTypeFor('agent', 'output')).toBeNull()
  expect(edgeTypeFor('input', 'output')).toBeNull()
  expect(edgeTypeFor('stage', 'script')).toBeNull()
})
