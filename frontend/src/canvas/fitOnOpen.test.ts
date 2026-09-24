import { describe, expect, it } from 'vitest'

import { shouldFitView, type FitState } from './fitOnOpen'

const ready: FitState = { fitted: false, width: 900, height: 600, nodeCount: 3, nodesMeasured: true }

describe('shouldFitView', () => {
  it('fits once the panel has a size and every node is measured', () => {
    expect(shouldFitView(ready)).toBe(true)
  })

  it('waits for the dockview panel to have a non-zero size', () => {
    expect(shouldFitView({ ...ready, width: 0 })).toBe(false)
    expect(shouldFitView({ ...ready, height: 0 })).toBe(false)
  })

  it('waits for a node, and for React Flow to have measured the nodes', () => {
    expect(shouldFitView({ ...ready, nodeCount: 0 })).toBe(false)
    expect(shouldFitView({ ...ready, nodesMeasured: false })).toBe(false)
  })

  it('fits only once per opened project', () => {
    expect(shouldFitView({ ...ready, fitted: true })).toBe(false)
  })
})
