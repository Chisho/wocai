import { describe, expect, it } from 'vitest'

import { FAILED, LOADING, ready } from './loadState'

describe('loadState', () => {
  it('wraps a value in the ready state', () => {
    expect(ready('x')).toEqual({ status: 'ready', value: 'x' })
  })

  it('wraps a falsy value without losing it', () => {
    // The bug this guards against: `!state.value` or `state.value ?? …`
    // reading an empty string or a zero as "nothing yet".
    expect(ready('')).toEqual({ status: 'ready', value: '' })
    expect(ready(0)).toEqual({ status: 'ready', value: 0 })
  })

  it('LOADING and FAILED carry no value', () => {
    expect(LOADING).toEqual({ status: 'loading' })
    expect(FAILED).toEqual({ status: 'failed' })
  })
})
