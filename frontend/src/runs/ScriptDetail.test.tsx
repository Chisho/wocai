import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import type { RunView } from '../api/runTypes'
import { ScriptDetail } from './ScriptDetail'

const script = (made_hidden: number): NonNullable<RunView['script']> => ({
  path: 'agents/a/workspace/tool.py',
  args: [],
  exit_code: 0,
  ended: 'exit',
  duration_s: 0.5,
  made: ['agents/a/runs/s1/out.csv'],
  made_truncated: false,
  made_hidden,
})

afterEach(cleanup)

describe('ScriptDetail: the made files whose names the app cannot use (SPEC §12)', () => {
  it('shows no note when no name is hidden', () => {
    render(<ScriptDetail script={script(0)} />)
    expect(screen.getByText('made 1 file')).toBeTruthy()
    expect(screen.queryByTestId('run-script-hidden')).toBeNull()
  })

  it('says one name is hidden', () => {
    render(<ScriptDetail script={script(1)} />)
    expect(screen.getByTestId('run-script-hidden').textContent).toBe('1 name hidden: the app cannot use it; rename it in VS Code')
  })

  it('says two names are hidden, also when no usable file was made', () => {
    render(<ScriptDetail script={{ ...script(2), made: [] }} />)
    expect(screen.getByTestId('run-script-hidden').textContent).toBe('2 names hidden: the app cannot use them; rename them in VS Code')
  })
})
