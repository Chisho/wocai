### Task 12: Message box, working spark, turn footer

**Merge decisions that apply** (see the plan frame, `../phase-9-interface-redesign.md`): D1 (the removal of `GET /dir` regenerates the schema in the same commit), D3 (`providerOf` calls `hostOf` from `settings/modelForm.ts`), D4 (the meter uses the `context_window` of the last turn's model; the tooltip names it when it differs from the chosen model).

Contract note: "Manage models…" must open Settings at Models. `AssistantPanel`'s `onOpenSettings` becomes `(section?: 'models') => void`, and this task gives `App.tsx`'s `openSettings` the optional section and `SettingsSheet` (Task 7) the prop `initialSection?: 'models'`. A caller that sends no section still opens the first section.

Contract note: the `@` list, the `+` menu and the model picker use the menu helpers of Task 9 (`src/ui/menu.ts`); the turn footer uses `costLabel` and `pricesFor` of Task 10 (`src/money.ts`) and `formatDuration` of Task 9 (`src/time.ts`). So this task needs Tasks 9 and 10 too.

Contract note: `api.listDir`, the `DirListing` type and the route `GET /projects/{p}/dir` have no caller after this task (Task 10 moved the run links to the Files panel; this task removes the attach picker). Task 3 says this task deletes them: the backend route, its test and its schema go here.

**Agent:** frontend-developer (the deletion of `GET /dir` in Step 3 is a small backend change in the same commit).

**Needs:** Tasks 2, 5, 8, 9 and 10.

**Files:**
- Create: `frontend/src/useNow.ts`, `frontend/src/assistant/mention.ts`, `frontend/src/assistant/ModelPicker.tsx`, `frontend/src/assistant/ContextMeter.tsx`, `frontend/src/assistant/WorkingIndicator.tsx`, `frontend/src/assistant/TurnFooter.tsx`
- Modify: `frontend/src/assistant/Composer.tsx` (rewrite), `frontend/src/assistant/AssistantPanel.tsx:1-140`, `frontend/src/assistant/TurnItem.tsx:1-141`, `frontend/src/assistant/AttachmentChip.tsx:1-35`, `frontend/src/assistant/format.ts:1-92`, `frontend/src/App.tsx:55-82, 169-185` (`openSettings(section?)`), `frontend/src/settings/SettingsSheet.tsx` (`initialSection`), `frontend/src/api/client.ts:316-317` (`listDir` out), `frontend/src/api/types.ts:46-47` (`DirListing` out), `frontend/src/app.css`, `frontend/e2e/happy-path.spec.ts:242-243`
- Modify (backend): `backend/wocai/api/files.py:51-67` (`DirListing` and `GET /dir` out), `backend/tests/test_api.py:134-155` (its test out), `backend/openapi.json`, `frontend/src/api/generated.ts`
- Modify (tests): `frontend/src/assistant/AssistantPanel.test.tsx`, `frontend/src/assistant/format.test.ts`, `frontend/src/store/assistantStore.test.ts:10-25` (the turn fixture)
- Test: `frontend/src/assistant/ContextMeter.test.ts`, `frontend/src/assistant/ModelPicker.test.tsx`, `frontend/src/assistant/Composer.test.tsx`, `frontend/src/assistant/WorkingIndicator.test.tsx`, `frontend/src/assistant/TurnFooter.test.tsx`

**Interfaces:**
- Consumes: Task 2 (`useUserStore`: `settings.assistant_model`, `patch({ assistant_model })`), Task 3 (`api.fileIndex`), Task 5 (`TurnView.model`, `TurnView.context_tokens`, `ModelView.prices`, `ModelView.context_window`), Task 8 (the Assistant panel in the shell), Task 9 (`src/ui/menu.ts`, `src/time.ts`, `FILE_DRAG_TYPE`, `filesToUploads`), Task 10 (`src/money.ts`).
- Produces:
  - `src/assistant/Composer.tsx`: `Composer(props: ComposerProps)` with `ComposerProps { projectId; canSend; busy; onSend; onCancel; onOpenMemory; onManageModels }`.
  - `src/assistant/ModelPicker.tsx`: `ModelPicker({ onManageModels })`, `providerOf(baseUrl): string`.
  - `src/assistant/ContextMeter.tsx`: `ContextMeter()`, `meterState(contextTokens, window)`, `type MeterState`, `AMBER_SHARE = 0.8`.
  - `src/assistant/WorkingIndicator.tsx`: `WorkingIndicator({ turn })`, `Spark({ done })`, `workingState(turn): 'waiting' | 'working' | 'done'`, `stepWords(turn)`.
  - `src/assistant/TurnFooter.tsx`: `TurnFooter({ turn, projectId })`.
  - `src/assistant/format.ts`: `formatTokens(n)`, `footerLine(turn, prices)`; `turnStatusLabel` and `visibleAttachEntries` are deleted.
  - `src/assistant/mention.ts`: `Mention`, `mentionAt(text, caret)`, `matchFiles(paths, query)`, `withoutMention(text, mention)`, `MENTION_LIMIT = 50`.
  - `src/useNow.ts`: `useNow(intervalMs, active = true): number` (Task 13 uses it).

- [ ] **Step 1: Write the failing tests**

`frontend/src/assistant/ContextMeter.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import { AMBER_SHARE, meterState } from './ContextMeter'

describe('meterState (R6)', () => {
  it('shows nothing before the first turn, or when no call reported usage', () => {
    expect(meterState(null, 128_000)).toEqual({ kind: 'none' })
  })

  it('shows the token count only when the model has no context window', () => {
    expect(meterState(12_000, null)).toEqual({ kind: 'count', tokens: 12_000 })
    expect(meterState(12_000, 0)).toEqual({ kind: 'count', tokens: 12_000 })
  })

  it('shows the share of the context window, amber from 80 %', () => {
    expect(meterState(64_000, 128_000)).toEqual({ kind: 'share', tokens: 64_000, share: 0.5, amber: false })
    expect(meterState(102_400, 128_000)).toEqual({ kind: 'share', tokens: 102_400, share: AMBER_SHARE, amber: true })
    expect(meterState(200_000, 128_000)).toMatchObject({ amber: true })
  })
})
```

`frontend/src/assistant/ModelPicker.test.tsx`:

```tsx
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ModelView } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useUserStore } from '../store/userStore'
import { ModelPicker, providerOf } from './ModelPicker'

const model = (label: string, base_url: string): ModelView =>
  ({ label, base_url, model: label, key_set: true, key_file: null, temperature: 0, max_tokens: 1, context_window: null, prices: null }) as ModelView

const patch = vi.fn().mockResolvedValue(undefined)

beforeEach(() => {
  patch.mockClear()
  useAppStore.setState({ models: [model('glm', 'https://api.z.ai/api/coding/paas/v4'), model('local', 'http://127.0.0.1:11434/v1')] })
  useUserStore.setState({
    settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model: 'glm', pins: [] },
    patch,
  })
})

afterEach(() => cleanup())

describe('ModelPicker', () => {
  it('names the provider by the host of the base URL (R20)', () => {
    expect(providerOf('https://api.z.ai/api/coding/paas/v4')).toBe('api.z.ai')
    expect(providerOf('not a url')).toBe('not a url')
  })

  it('lists the models with their provider and a check on the current one', () => {
    render(<ModelPicker onManageModels={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'Assistant model: glm' }))
    const current = screen.getByRole('menuitemradio', { name: /glm/ })
    expect(current.getAttribute('aria-checked')).toBe('true')
    expect(current.textContent).toContain('api.z.ai')
    expect(screen.getByRole('menuitemradio', { name: /local/ }).textContent).toContain('127.0.0.1:11434')
  })

  it("sets the user's Assistant model", () => {
    render(<ModelPicker onManageModels={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'Assistant model: glm' }))
    fireEvent.click(screen.getByRole('menuitemradio', { name: /local/ }))
    expect(patch).toHaveBeenCalledWith({ assistant_model: 'local' })
    expect(screen.queryByRole('menu')).toBeNull()
  })

  it('"Manage models…" opens Settings', () => {
    const onManageModels = vi.fn()
    render(<ModelPicker onManageModels={onManageModels} />)
    fireEvent.click(screen.getByRole('button', { name: 'Assistant model: glm' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Manage models…' }))
    expect(onManageModels).toHaveBeenCalled()
  })
})
```

`frontend/src/assistant/Composer.test.tsx`:

```tsx
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import { useAppStore } from '../store/appStore'
import { useAssistantStore } from '../store/assistantStore'
import { useUserStore } from '../store/userStore'
import { Composer, type ComposerProps } from './Composer'

function renderComposer(props: Partial<ComposerProps> = {}) {
  const handlers = {
    onSend: vi.fn().mockResolvedValue(undefined),
    onCancel: vi.fn(),
    onOpenMemory: vi.fn(),
    onManageModels: vi.fn(),
  }
  render(
    <>
      <section data-assistant-panel>
        <Composer projectId="demo" canSend busy={false} {...handlers} {...props} />
      </section>
      <button type="button">Outside</button>
    </>,
  )
  return { ...handlers, textarea: screen.getByPlaceholderText('Ask the Assistant') as HTMLTextAreaElement }
}

beforeEach(() => {
  useAppStore.setState({ models: [] })
  useAssistantStore.getState().resetTurns()
  useUserStore.setState({
    settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model: 'glm', pins: [] },
  })
  vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => ({
    root,
    truncated: false,
    paths: root === 'files' ? ['files/plan.md', 'files/data.csv'] : ['agents/a/soul.md'],
  }))
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('Composer', () => {
  it('@ lists the files of files/ and agents/; Enter attaches the chosen one and does not send', async () => {
    const { textarea, onSend } = renderComposer()
    fireEvent.change(textarea, { target: { value: 'use @pl', selectionStart: 7 } })
    expect(await screen.findByRole('option', { name: /plan\.md/ })).toBeTruthy()
    expect(screen.queryByRole('option', { name: /data\.csv/ })).toBeNull()
    expect(api.fileIndex).toHaveBeenCalledWith('demo', 'files')
    expect(api.fileIndex).toHaveBeenCalledWith('demo', 'agents')
    fireEvent.keyDown(textarea, { key: 'Enter' })
    expect(screen.getByRole('button', { name: 'Remove plan.md' })).toBeTruthy()
    expect(textarea.value).toBe('use ')
    expect(onSend).not.toHaveBeenCalled()
  })

  it('the + menu opens the same file list, and the memory', async () => {
    const { onOpenMemory } = renderComposer()
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Attach a project file…' }))
    expect(await screen.findByRole('listbox', { name: 'Project files' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Open memory' }))
    expect(onOpenMemory).toHaveBeenCalled()
  })

  it('Esc stops the turn only when focus is in the Assistant panel (R19)', () => {
    const { textarea, onCancel } = renderComposer({ busy: true })
    textarea.focus()
    fireEvent.keyDown(textarea, { key: 'Escape' })
    expect(onCancel).toHaveBeenCalledTimes(1)
    const outside = screen.getByRole('button', { name: 'Outside' })
    outside.focus()
    fireEvent.keyDown(outside, { key: 'Escape' })
    expect(onCancel).toHaveBeenCalledTimes(1)
  })

  it('Esc closes the @ list first, and does not stop the turn', async () => {
    const { textarea, onCancel } = renderComposer({ busy: true })
    textarea.focus()
    fireEvent.change(textarea, { target: { value: '@', selectionStart: 1 } })
    await screen.findByRole('listbox', { name: 'Project files' })
    fireEvent.keyDown(textarea, { key: 'Escape' })
    expect(screen.queryByRole('listbox', { name: 'Project files' })).toBeNull()
    expect(onCancel).not.toHaveBeenCalled()
  })

  it('Send becomes Stop during a turn', () => {
    const { onCancel } = renderComposer({ busy: true })
    expect(screen.queryByRole('button', { name: 'Send' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(onCancel).toHaveBeenCalled()
  })

  it('the user can type the next message during a turn, but not send it', () => {
    const { textarea, onSend } = renderComposer({ busy: true })
    expect(textarea.disabled).toBe(false)
    fireEvent.change(textarea, { target: { value: 'next' } })
    fireEvent.keyDown(textarea, { key: 'Enter' })
    expect(onSend).not.toHaveBeenCalled()
    expect(textarea.value).toBe('next')
  })

  it('Send is disabled while no model is chosen', () => {
    const { textarea } = renderComposer({ canSend: false })
    fireEvent.change(textarea, { target: { value: 'hi' } })
    const send = screen.getByRole('button', { name: 'Send' }) as HTMLButtonElement
    expect(send.disabled).toBe(true)
    expect(send.title).toBe('Choose a model first')
  })
})
```

`frontend/src/assistant/WorkingIndicator.test.tsx`:

```tsx
import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Step, TurnView } from '../api/assistantTypes'
import { WorkingIndicator, stepWords, workingState } from './WorkingIndicator'

const turn = (steps: Step[], overrides: Partial<TurnView> = {}): TurnView => ({
  turn_id: 't1',
  project: 'demo',
  status: 'running',
  created_at: '2026-10-01T10:00:00Z',
  finished_at: null,
  requested_by: { kind: 'user', id: 'local' },
  user_text: 'fix it',
  attachments: [],
  reply_text: null,
  messages: [],
  changes: [],
  changelog: '',
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  iterations: 0,
  reason: null,
  model: 'glm',
  context_tokens: null,
  steps,
  ...overrides,
})

const call = (text: string, tool: string): Step => ({ kind: 'tool_call', iteration: 1, text, tool, is_error: false })

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-10-01T10:00:18Z'))
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('WorkingIndicator (R7)', () => {
  it('says Thinking… while it waits for the model', () => {
    expect(workingState(turn([]))).toBe('waiting')
    expect(stepWords(turn([]))).toEqual({ lead: 'Thinking', target: null })
  })

  it('names the tool and the file of a call', () => {
    const reading = turn([call('read_file {"path": "agents/a/runs/r1/stderr.txt"}', 'read_file')])
    expect(workingState(reading)).toBe('working')
    expect(stepWords(reading)).toEqual({ lead: 'Reading', target: 'stderr.txt' })
    // The text of a step is cut at 200 characters: the JSON may not parse.
    const cut = turn([call('run_script {"path": "agents/a/workspace/check_totals.py", "args": ["--very-lo', 'run_script')])
    expect(stepWords(cut)).toEqual({ lead: 'Running', target: 'check_totals.py' })
    expect(stepWords(turn([call('add_node {"type": "agent"}', 'add_node')]))).toEqual({ lead: 'Calling', target: 'add_node' })
  })

  it('goes back to Thinking… after a result, and is done when the turn ends', () => {
    const result: Step = { kind: 'tool_result', iteration: 1, text: 'read_file: ok — x', tool: 'read_file', is_error: false }
    expect(stepWords(turn([call('read_file {}', 'read_file'), result]))).toEqual({ lead: 'Thinking', target: null })
    expect(workingState(turn([], { status: 'finished' }))).toBe('done')
  })

  it('shows the elapsed time, then the tokens; before the first tokens it says Esc to stop', () => {
    const { rerender } = render(<WorkingIndicator turn={turn([])} />)
    expect(screen.getByText('18 s · Esc to stop')).toBeTruthy()
    rerender(<WorkingIndicator turn={turn([], { usage: { prompt_tokens: 2_000, completion_tokens: 100, cached_tokens: 0 } })} />)
    expect(screen.getByText('18 s · 2.1k tokens')).toBeTruthy()
    act(() => {
      vi.advanceTimersByTime(2_000)
    })
    expect(screen.getByText('20 s · 2.1k tokens')).toBeTruthy()
  })

  it('under reduced motion the line still changes; screen readers hear the verb, not the timer', () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('reduce'), media: query, addEventListener() {}, removeEventListener() {} }))
    const { rerender } = render(<WorkingIndicator turn={turn([])} />)
    const status = screen.getByRole('status')
    expect(status.getAttribute('aria-live')).toBe('polite')
    expect(status.textContent).toBe('Thinking…')
    rerender(<WorkingIndicator turn={turn([call('read_file {"path": "files/a.csv"}', 'read_file')])} />)
    expect(screen.getByRole('status').textContent).toBe('Reading a.csv…')
    expect(screen.getByRole('status').textContent).not.toContain(' s')
  })
})
```

`frontend/src/assistant/TurnFooter.test.tsx`:

```tsx
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { TurnView } from '../api/assistantTypes'
import type { ModelView } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { TurnFooter } from './TurnFooter'

const turn = (overrides: Partial<TurnView> = {}): TurnView => ({
  turn_id: 't1',
  project: 'demo',
  status: 'finished',
  created_at: '2026-10-01T10:00:00Z',
  finished_at: '2026-10-01T10:00:30Z',
  requested_by: { kind: 'user', id: 'local' },
  user_text: 'add an agent',
  attachments: [],
  reply_text: null,
  messages: ['First part.', '', 'Second part.'],
  changes: [],
  changelog: 'added Agent "a"',
  usage: { prompt_tokens: 900, completion_tokens: 100, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  iterations: 3,
  reason: null,
  model: 'glm',
  context_tokens: 900,
  steps: [],
  ...overrides,
})

const glm = (prices: ModelView['prices']): ModelView =>
  ({ label: 'glm', base_url: 'https://x', model: 'glm', key_set: true, key_file: null, temperature: 0, max_tokens: 1, context_window: null, prices }) as ModelView

beforeEach(() => {
  useAppStore.setState({ models: [glm({ input: 2, cached_input: null, output: 10 })] })
  useCanvasStore.getState().reset()
  vi.spyOn(api, 'turnRange').mockResolvedValue({ undoable: true, count: 1, later: 0, undone: false })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('TurnFooter', () => {
  it('gives the time, the tokens and the cost of the turn', () => {
    render(<TurnFooter turn={turn()} projectId="demo" />)
    // 900 × $2 + 100 × $10 per million tokens.
    expect(screen.getByText('30 s · 1,000 tokens · $0.003')).toBeTruthy()
  })

  it('adds the cache hit rate when the provider reported it, and a dash without prices', () => {
    useAppStore.setState({ models: [glm(null)] })
    render(<TurnFooter turn={turn({ cache_reported: true, usage: { prompt_tokens: 900, completion_tokens: 100, cached_tokens: 450 } })} projectId="demo" />)
    expect(screen.getByText('30 s · 1,000 tokens · 50% cached · —')).toBeTruthy()
  })

  it('says that a turn failed, or that the user stopped it', () => {
    const { unmount } = render(<TurnFooter turn={turn({ status: 'failed', reason: 'budget used up' })} projectId="demo" />)
    expect(screen.getByText('Failed after 30 s: budget used up · 1,000 tokens · $0.003')).toBeTruthy()
    unmount()
    render(<TurnFooter turn={turn({ status: 'cancelled' })} projectId="demo" />)
    expect(screen.getByText('Stopped after 30 s · 1,000 tokens · $0.003')).toBeTruthy()
  })

  it('Undo this turn reverts the turn', async () => {
    const undo = vi.spyOn(api, 'undoTurn').mockResolvedValue({
      project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_declared: [] },
    } as Awaited<ReturnType<typeof api.undoTurn>>)
    render(<TurnFooter turn={turn()} projectId="demo" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Undo this turn' }))
    expect(undo).toHaveBeenCalledWith('demo', 't1', false)
  })

  it('Copy copies the replies of the turn', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    render(<TurnFooter turn={turn()} projectId="demo" />)
    fireEvent.click(screen.getByRole('button', { name: 'Copy the reply' }))
    await waitFor(() => expect(writeText).toHaveBeenCalledWith('First part.\n\nSecond part.'))
    vi.unstubAllGlobals()
  })
})
```

`frontend/src/assistant/format.test.ts` — delete `describe('turnStatusLabel', …)` (:35-53) and `describe('visibleAttachEntries', …)` (:100-112) with their imports, and add:

```ts
describe('formatTokens', () => {
  it('gives small counts whole and large ones in thousands', () => {
    expect(formatTokens(950)).toBe('950')
    expect(formatTokens(2_100)).toBe('2.1k')
    expect(formatTokens(18_400)).toBe('18k')
  })
})
```

`frontend/src/assistant/AssistantPanel.test.tsx`:
- `beforeEach` (:59-65) also sets the user's model: `useUserStore.setState({ settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model: 'zai', pins: [] } })` (import `useUserStore` from `'../store/userStore'`).
- the `turn` helper (:32-51) gets `model: null, context_tokens: null`.
- each `getByPlaceholderText('Tell the Assistant what to build…')` becomes `getByPlaceholderText('Ask the Assistant')`.
- the two footer tests (:113-123) become:

```tsx
  it('shows the footer of a finished turn: time, tokens, cost', () => {
    seedTurns([turn({ turn_id: 't1' })], 1)
    render(<AssistantPanel projectId="demo" onOpenSettings={() => {}} />)
    expect(screen.getByText('30 s · 1,000 tokens · —')).toBeTruthy()
  })

  it('says the tokens are not known when the provider reported none', () => {
    seedTurns([turn({ turn_id: 't1', usage_known: false })], 1)
    render(<AssistantPanel projectId="demo" onOpenSettings={() => {}} />)
    expect(screen.getByText('30 s · tokens unknown · —')).toBeTruthy()
  })
```

- the attach test (:204-218) becomes:

```tsx
  it('attaches a project file from the + menu, and sends it with the turn', async () => {
    vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => ({
      root,
      truncated: false,
      paths: root === 'files' ? ['files/plan.md'] : [],
    }))
    const startSpy = vi.spyOn(api, 'startTurn').mockResolvedValue(turn({ turn_id: 't1' }))
    render(<AssistantPanel projectId="demo" onOpenSettings={() => {}} />)

    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Attach a project file…' }))
    fireEvent.click(await screen.findByRole('option', { name: /plan\.md/ }))
    expect(screen.getByRole('button', { name: /Remove plan.md/ })).toBeTruthy()

    const textarea = screen.getByPlaceholderText('Ask the Assistant')
    fireEvent.change(textarea, { target: { value: 'use this' } })
    fireEvent.keyDown(textarea, { key: 'Enter' })

    expect(startSpy).toHaveBeenCalledWith('demo', 'use this', ['files/plan.md'])
  })
```

- delete the test 'hides store-owned entries at the project root in the attach picker' (:239-253): the `@` list reads the file index of `files/` and `agents/`, which holds no store-owned file.
- add:

```tsx
  it('Manage models… opens Settings at Models', () => {
    const onOpenSettings = vi.fn()
    useAppStore.setState({ models: [] })
    render(<AssistantPanel projectId="demo" onOpenSettings={onOpenSettings} />)
    fireEvent.click(screen.getByRole('button', { name: /Assistant model/ }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Manage models…' }))
    expect(onOpenSettings).toHaveBeenCalledWith('models')
  })

  it('shows the working spark at the end of a running turn', () => {
    seedTurns([turn({ turn_id: 't1', status: 'running', finished_at: null })], 1)
    render(<AssistantPanel projectId="demo" onOpenSettings={() => {}} />)
    expect(screen.getByTestId('working-indicator')).toBeTruthy()
    expect(screen.queryByTestId('turn-footer')).toBeNull()
  })
```

`frontend/src/store/assistantStore.test.ts` — the `turn` helper (:10-25) gets `model: null, context_tokens: null` (Task 5 adds both fields to `TurnRecord`).

- [ ] **Step 2: Run to see them fail**

Run: `cd frontend && npx vitest run src/assistant`
Expected: FAIL (`Cannot find module './ContextMeter'`, `'./ModelPicker'`, `'./WorkingIndicator'`, `'./TurnFooter'`; no element with the placeholder `Ask the Assistant`; `formatTokens` is not exported).

- [ ] **Step 3: Implement**

`frontend/src/useNow.ts`:

```ts
import { useEffect, useState } from 'react'

/** The time now, read again each `intervalMs` while `active`. One timer for
 *  each user of the hook: only a clock that shows moves. */
export function useNow(intervalMs: number, active = true): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!active) return
    const timer = setInterval(() => setNow(Date.now()), intervalMs)
    return () => clearInterval(timer)
  }, [intervalMs, active])
  return now
}
```

`frontend/src/assistant/mention.ts`:

```ts
/** A `@word` that ends at the caret: `start` is the index of the `@`. */
export interface Mention {
  start: number
  query: string
}

/** The `@` list shows at most this many files. */
export const MENTION_LIMIT = 50

/** The `@word` before the caret, or null. The `@` starts the text or comes
 *  after a space, so an e-mail address does not open the list. */
export function mentionAt(text: string, caret: number): Mention | null {
  const match = /(^|\s)@([^\s@]*)$/.exec(text.slice(0, caret))
  if (!match) return null
  return { start: caret - match[2].length - 1, query: match[2] }
}

/** The paths that hold the query, case-insensitive, at most MENTION_LIMIT. */
export function matchFiles(paths: string[], query: string): string[] {
  const needle = query.toLowerCase()
  return paths.filter((path) => path.toLowerCase().includes(needle)).slice(0, MENTION_LIMIT)
}

/** The text without the `@word` of `mention`. */
export function withoutMention(text: string, mention: Mention): string {
  return text.slice(0, mention.start) + text.slice(mention.start + 1 + mention.query.length)
}
```

`frontend/src/assistant/format.ts` — delete `turnStatusLabel` (:160-172), `STORE_OWNED_AT_ROOT` and `visibleAttachEntries` (:206-223) with their comments; change the import of `runStore` to `import { hitRateLabel } from '../store/runStore'`; add:

```ts
import type { Prices } from '../api/runTypes'
import { costLabel } from '../money'
import { formatDuration } from '../time'

/** "950", "2.1k", "18k". */
export function formatTokens(count: number): string {
  if (count < 1_000) return String(count)
  if (count < 10_000) return `${(count / 1_000).toFixed(1)}k`
  return `${Math.round(count / 1_000)}k`
}

export type FooterTone = 'done' | 'failed' | 'stopped'

/**
 * The one line of a turn that ended (WorkingIndicator.md "Done"): the time,
 * the tokens, the cache hit rate (only when it is known, R13 of Phase 8D)
 * and the cost. A failed or stopped turn says so first.
 */
export function footerLine(turn: TurnView, prices: Prices | null): { tone: FooterTone; text: string } {
  const took = turn.finished_at ? formatDuration(Date.parse(turn.finished_at) - Date.parse(turn.created_at)) : null
  const total = turn.usage.prompt_tokens + turn.usage.completion_tokens
  const facts = [
    turn.usage_known ? `${total.toLocaleString('en-US')} tokens` : 'tokens unknown',
    hitRateLabel(turn.usage, turn.usage_known, turn.cache_reported),
    costLabel(turn.usage, turn.usage_known, prices),
  ].filter((fact): fact is string => fact !== null)
  const after = took ? ` after ${took}` : ''
  switch (turn.status) {
    case 'failed':
      return { tone: 'failed', text: [`Failed${after}: ${turn.reason ?? 'no reason recorded'}`, ...facts].join(' · ') }
    case 'cancelled':
      return { tone: 'stopped', text: [`Stopped${after}`, ...facts].join(' · ') }
    case 'interrupted':
      return { tone: 'stopped', text: [`Interrupted${after}: the backend stopped`, ...facts].join(' · ') }
    default:
      return { tone: 'done', text: [...(took ? [took] : []), ...facts].join(' · ') }
  }
}
```

`frontend/src/assistant/ContextMeter.tsx`:

```tsx
import { costLabel, pricesFor } from '../money'
import { useAppStore } from '../store/appStore'
import { orderedTurns, useAssistantStore } from '../store/assistantStore'
import { hitRateLabel } from '../store/runStore'
import { useUserStore } from '../store/userStore'
import { formatTokens } from './format'

/** From this share of the context window the meter is amber (R6). */
export const AMBER_SHARE = 0.8

export type MeterState =
  | { kind: 'none' }
  | { kind: 'count'; tokens: number }
  | { kind: 'share'; tokens: number; share: number; amber: boolean }

/**
 * R6: `contextTokens` is the `prompt_tokens` of the last request of the last
 * turn; `window` is the `context_window` of the model. With no tokens:
 * nothing. With no window: the count only, no ring and no amber.
 */
export function meterState(contextTokens: number | null, window: number | null): MeterState {
  if (contextTokens === null) return { kind: 'none' }
  if (window === null || window <= 0) return { kind: 'count', tokens: contextTokens }
  const share = contextTokens / window
  return { kind: 'share', tokens: contextTokens, share, amber: share >= AMBER_SHARE }
}

const RADIUS = 5.5
const CIRCLE = 2 * Math.PI * RADIUS

/** The context meter of the message box (Composer.md). Its tooltip gives
 *  the tokens, the cache hit rate and the cost of the last turn. */
export function ContextMeter() {
  const turn = useAssistantStore((s) => orderedTurns(s.turns).at(-1))
  const label = useUserStore((s) => s.settings?.assistant_model ?? null)
  const models = useAppStore((s) => s.models)
  const contextWindow = models.find((model) => model.label === label)?.context_window ?? null
  const state = meterState(turn?.context_tokens ?? null, contextWindow)
  if (state.kind === 'none' || !turn) return null

  const tokens = state.tokens.toLocaleString('en-US')
  const tip = [
    state.kind === 'share' && contextWindow !== null
      ? `${tokens} of ${contextWindow.toLocaleString('en-US')} tokens in the last request`
      : `${tokens} tokens in the last request`,
    hitRateLabel(turn.usage, turn.usage_known, turn.cache_reported),
    `last turn ${costLabel(turn.usage, turn.usage_known, pricesFor(models, turn.model))}`,
  ]
    .filter(Boolean)
    .join(' · ')

  return (
    <span className={`wc-ctx${state.kind === 'share' && state.amber ? ' high' : ''}`} title={tip} role="img" aria-label={`Context: ${tip}`}>
      {state.kind === 'share' && (
        <svg viewBox="0 0 14 14" aria-hidden="true">
          <circle className="track" cx="7" cy="7" r={RADIUS} />
          <circle className="value" cx="7" cy="7" r={RADIUS} strokeDasharray={`${(CIRCLE * Math.min(state.share, 1)).toFixed(2)} ${CIRCLE.toFixed(2)}`} />
        </svg>
      )}
      <span aria-hidden="true">{state.kind === 'share' ? `${Math.round(state.share * 100)}%` : `${formatTokens(state.tokens)} tokens`}</span>
    </span>
  )
}
```

`frontend/src/assistant/ModelPicker.tsx`:

```tsx
import { useCallback, useEffect, useRef, useState } from 'react'
import { Check, ChevronDown } from 'lucide-react'

import { useAppStore } from '../store/appStore'
import { useUserStore } from '../store/userStore'
import { focusFirstItem, onMenuKeyDown, useDismiss } from '../ui/menu'

/** The provider of a model entry, as the picker names it: the host of its
 *  base URL (R20). */
export function providerOf(baseUrl: string): string {
  try {
    return new URL(baseUrl).host
  } catch {
    return baseUrl
  }
}

/**
 * The model picker of the message box (Composer.md): the configured models
 * with their provider, a check on the current one, and "Manage models…".
 * It sets the user's Assistant model, the same value as Settings →
 * Assistant (R2).
 */
export function ModelPicker({ onManageModels }: { onManageModels: () => void }) {
  const models = useAppStore((s) => s.models)
  const current = useUserStore((s) => s.settings?.assistant_model ?? null)
  const patch = useUserStore((s) => s.patch)
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const close = useCallback(() => setOpen(false), [])
  useDismiss(rootRef, open, close)
  useEffect(() => {
    if (open) focusFirstItem(menuRef.current)
  }, [open])

  const choose = (label: string) => {
    setOpen(false)
    if (label !== current) void patch({ assistant_model: label })
  }

  return (
    <div className="wc-menu-anchor" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="wc-model-btn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Assistant model: ${current ?? 'none'}`}
        title="The model of the Assistant"
        onClick={() => setOpen((value) => !value)}
      >
        <span>{current ?? 'Choose a model'}</span>
        <ChevronDown className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      </button>
      {open && (
        <div
          ref={menuRef}
          className="wc-menu wc-float wc-menu-above"
          role="menu"
          aria-label="Assistant model"
          onKeyDown={(event) =>
            onMenuKeyDown(event, menuRef.current, (restore) => {
              setOpen(false)
              if (restore) buttonRef.current?.focus()
            })
          }
        >
          {models.length === 0 && <div className="wc-menu-label">No model is configured.</div>}
          {models.map((model) => (
            <button
              key={model.label}
              type="button"
              role="menuitemradio"
              aria-checked={model.label === current}
              className="wc-menu-item"
              onClick={() => choose(model.label)}
            >
              <span className="wc-check" aria-hidden="true">
                {model.label === current && <Check className="wc-icon" strokeWidth={1.5} />}
              </span>
              <span>{model.label}</span>
              <span className="wc-sub">{providerOf(model.base_url)}</span>
            </button>
          ))}
          <div className="wc-menu-sep" role="separator" />
          <button
            type="button"
            role="menuitem"
            className="wc-menu-item"
            onClick={() => {
              setOpen(false)
              onManageModels()
            }}
          >
            Manage models…
          </button>
        </div>
      )}
    </div>
  )
}
```

`frontend/src/assistant/WorkingIndicator.tsx`:

```tsx
import type { TurnView } from '../api/assistantTypes'
import { formatDuration } from '../time'
import { useNow } from '../useNow'
import { formatTokens } from './format'

export type WorkingState = 'waiting' | 'working' | 'done'

/** R7: Waiting (the model thinks), Working (a tool call runs), Done. */
export function workingState(turn: TurnView): WorkingState {
  if (turn.status !== 'running') return 'done'
  return turn.steps.at(-1)?.kind === 'tool_call' ? 'working' : 'waiting'
}

const VERBS: Record<string, string> = {
  read_file: 'Reading',
  list_files: 'Listing',
  run_script: 'Running',
  write_file: 'Saving',
}

/** The file name of the main argument of a call: its `path`, else its
 *  `agent`. The text of a step is cut at 200 characters, so the JSON can be
 *  cut; then the `"path"` is found by a pattern. */
function mainArgument(args: string): string | null {
  let value: unknown = null
  try {
    const parsed = JSON.parse(args) as Record<string, unknown>
    value = parsed.path ?? parsed.agent ?? null
  } catch {
    value = /"path"\s*:\s*"([^"]*)"/.exec(args)?.[1] ?? null
  }
  if (typeof value !== 'string' || value === '') return null
  return value.slice(value.lastIndexOf('/') + 1)
}

/** The words of the step line: "Thinking…", "Reading `x`…", "Running `x`…",
 *  "Calling `tool`…". The verb comes from the current step, never from a
 *  list of random words. */
export function stepWords(turn: TurnView): { lead: string; target: string | null } {
  const last = turn.steps.at(-1)
  if (!last || last.kind !== 'tool_call') return { lead: 'Thinking', target: null }
  const tool = last.tool ?? last.text.split(' ', 1)[0]
  if (tool === 'sync_environment') return { lead: 'Syncing the environment', target: null }
  const lead = VERBS[tool]
  if (!lead) return { lead: 'Calling', target: tool }
  return { lead, target: mainArgument(last.text.slice(tool.length).trim()) }
}

const RAYS = [0, 1, 2, 3, 4, 5].map((index) => {
  const angle = (index * Math.PI) / 3 - Math.PI / 2
  const at = (radius: number) => ({ x: (8 + radius * Math.cos(angle)).toFixed(2), y: (8 + radius * Math.sin(angle)).toFixed(2) })
  return { index, from: at(2.5), to: at(7) }
})

/** Wocai's spark: six rays; each second ray grows and gets smaller. The
 *  CSS moves it (`.wc-spark`); with reduce motion it does not move. */
export function Spark({ done = false }: { done?: boolean }) {
  return (
    <svg className={`wc-spark${done ? ' done' : ''}`} viewBox="0 0 16 16" aria-hidden="true">
      {RAYS.map(({ index, from, to }) => (
        <line key={index} className={index % 2 === 1 ? 'odd' : undefined} x1={from.x} y1={from.y} x2={to.x} y2={to.y} />
      ))}
    </svg>
  )
}

/**
 * The working indicator at the end of a running turn (SPEC §6,
 * WorkingIndicator.md): the spark, the line of the current step, and the
 * elapsed time with the tokens. Screen readers hear the line when the step
 * changes, not the timer.
 */
export function WorkingIndicator({ turn }: { turn: TurnView }) {
  const now = useNow(1_000)
  const { lead, target } = stepWords(turn)
  const tokens = turn.usage_known ? turn.usage.prompt_tokens + turn.usage.completion_tokens : 0
  return (
    <div className="wc-thinking" data-testid="working-indicator" data-state={workingState(turn)}>
      <Spark />
      <span className="wc-verb" role="status" aria-live="polite">
        {target ? (
          <>
            {lead} <code>{target}</code>…
          </>
        ) : (
          `${lead}…`
        )}
      </span>
      <span className="wc-elapsed">
        {`${formatDuration(now - Date.parse(turn.created_at))} · ${tokens > 0 ? `${formatTokens(tokens)} tokens` : 'Esc to stop'}`}
      </span>
    </div>
  )
}
```

`frontend/src/assistant/TurnFooter.tsx` (the undo of a turn moves here from `TurnItem.tsx`, with its comments):

```tsx
import { useEffect, useState } from 'react'
import { Copy } from 'lucide-react'

import { ApiError, api } from '../api/client'
import type { TurnView } from '../api/assistantTypes'
import type { HistoryConflict } from '../api/historyTypes'
import { ConflictDialog } from '../history/ConflictDialog'
import { pricesFor } from '../money'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useHistoryStore } from '../store/historyStore'
import { useToastStore } from '../store/toastStore'
import { footerLine } from './format'
import { Spark } from './WorkingIndicator'

type TurnRange = { undoable: boolean; count: number; later: number; undone: boolean }

/**
 * The footer of a turn that ended (SPEC §6): the time, the tokens, the cache
 * hit rate, the cost, Copy and "Undo this turn". A failed or stopped turn
 * says so.
 */
export function TurnFooter({ turn, projectId }: { turn: TurnView; projectId: string }) {
  const models = useAppStore((s) => s.models)
  const cursor = useHistoryStore((s) => s.cursor)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const [conflicts, setConflicts] = useState<HistoryConflict[] | null>(null)
  const [range, setRange] = useState<TurnRange | null>(null)

  // What "Undo this turn" would revert, from the server's own range
  // (BUG-021): the history store keeps the newest 200 entries only, so an
  // older turn that the server can still revert keeps its button. Asked
  // again when the cursor moves: an undo or a later write changes the answer.
  useEffect(() => {
    let stale = false
    api
      .turnRange(projectId, turn.turn_id)
      .then((res) => {
        if (!stale) setRange(res)
      })
      .catch(() => {
        if (!stale) setRange(null)
      })
    return () => {
      stale = true
    }
  }, [projectId, turn.turn_id, cursor])

  const undoTurn = (force: boolean) => {
    api
      .undoTurn(projectId, turn.turn_id, force)
      .then((res) => {
        replaceFromServer(res.project)
        setConflicts(null)
      })
      .catch((failure: ApiError) => {
        if (failure.code === 'history_conflict' && failure.detail) {
          setConflicts(JSON.parse(failure.detail) as HistoryConflict[])
          return
        }
        setConflicts(null)
        pushToast({ kind: 'error', message: failure.message })
      })
  }

  const reply = turn.messages.filter((text) => text.trim() !== '').join('\n\n')
  const copy = () => {
    if (!navigator.clipboard) {
      pushToast({ kind: 'error', message: 'The browser does not let Wocai copy here.' })
      return
    }
    navigator.clipboard.writeText(reply).then(
      () => pushToast({ kind: 'info', message: 'Copied the reply.' }),
      () => pushToast({ kind: 'error', message: 'The browser did not let Wocai copy the reply.' }),
    )
  }

  const line = footerLine(turn, pricesFor(models, turn.model))
  return (
    <div className={`wc-turn-meta ${line.tone}`} data-testid="turn-footer">
      {line.tone === 'done' && <Spark done />}
      <span className="wc-turn-summary">{line.text}</span>
      <button type="button" className="wc-icon-btn" aria-label="Copy the reply" title="Copy the reply" disabled={reply === ''} onClick={copy}>
        <Copy className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      </button>
      {range?.undoable && (
        <button type="button" className="wc-btn plain wc-turn-undo" onClick={() => undoTurn(false)}>
          {`Undo this turn${range.later > 0 ? ` and the ${range.later} change${range.later === 1 ? '' : 's'} made after it` : ''}`}
        </button>
      )}
      {range?.undone && <span className="wc-turn-undone">Undone</span>}
      {conflicts && <ConflictDialog conflicts={conflicts} onForce={() => undoTurn(true)} onCancel={() => setConflicts(null)} />}
    </div>
  )
}
```

`frontend/src/assistant/TurnItem.tsx` — delete the undo state, the `turnRange` effect, `undoTurn`, the `turn-status` line, the undo button, the "Undone" label and the conflict dialog (:32-75, :128-138), with the imports that only they used (`useEffect`, `ApiError`, `api`, `HistoryConflict`, `ConflictDialog`, `useCanvasStore`, `useHistoryStore`, `useToastStore`, `turnStatusLabel`). Import `TurnFooter` and `WorkingIndicator`. Keep the `Markdown` import and its use as Task 11 left them. The end of the item, after the changelog, becomes:

```tsx
      {live ? <WorkingIndicator turn={turn} /> : <TurnFooter turn={turn} projectId={projectId} />}
    </li>
```

`frontend/src/assistant/AttachmentChip.tsx` — a capsule (Composer.md), the same component for the draft and for a sent turn:

```tsx
import { File as FileIcon, Image as ImageIcon, X } from 'lucide-react'

import { isImagePath } from '../windows/paths'

/**
 * One attachment as a capsule (D11, Composer.md): the draft of the message
 * box (`onRemove`) and the record of a sent turn (`onOpen` opens the file in
 * a window). The adapter is text-only, so the capsule of an image says that
 * the model sees the name, not the image.
 */
export function AttachmentChip({ path, onOpen, onRemove }: { path: string; onOpen?: () => void; onRemove?: () => void }) {
  const name = path.split('/').pop() || path
  const image = isImagePath(path)
  const Icon = image ? ImageIcon : FileIcon
  return (
    <span className="wc-capsule" title={path}>
      <Icon className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      {onOpen ? (
        <button type="button" className="wc-capsule-name" onClick={onOpen}>
          {name}
        </button>
      ) : (
        <span className="wc-capsule-name">{name}</span>
      )}
      {image && <span className="wc-capsule-note">the model sees the file name, not the image</span>}
      {onRemove && (
        <button type="button" className="wc-chip-x" aria-label={`Remove ${name}`} title={`Remove ${name}`} onClick={onRemove}>
          <X className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
        </button>
      )}
    </span>
  )
}
```

`frontend/src/assistant/Composer.tsx` — replace the whole file:

```tsx
import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type KeyboardEvent,
} from 'react'
import { ArrowUp, Plus, Square } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { FILE_DRAG_TYPE, filesToUploads } from '../files/transfer'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { focusFirstItem, onMenuKeyDown, useDismiss } from '../ui/menu'
import { splitPath } from '../windows/paths'
import { AttachmentChip } from './AttachmentChip'
import { ContextMeter } from './ContextMeter'
import { ATTACHMENTS_CAP, attachmentCapMessage, newlyImportedPaths, uploadCapMessage } from './format'
import { matchFiles, mentionAt, withoutMention, type Mention } from './mention'
import { ModelPicker } from './ModelPicker'

export interface ComposerProps {
  projectId: string
  /** False while the user has no Assistant model: the user can type, not send. */
  canSend: boolean
  /** A turn runs: Send becomes Stop, and Esc stops it. */
  busy: boolean
  onSend: (text: string, attachments: string[]) => Promise<void>
  onCancel: () => void
  onOpenMemory: () => void
  onManageModels: () => void
}

/**
 * The message box of the Assistant (SPEC §6, Composer.md): the attachments
 * as capsules, the text field (Enter sends, Shift+Enter adds a line, `@`
 * lists the project files), the + menu, the model picker, the context
 * meter, and Send, which becomes Stop during a turn. During a turn the user
 * can type the next message but not send it.
 */
export function Composer({ projectId, canSend, busy, onSend, onCancel, onOpenMemory, onManageModels }: ComposerProps) {
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const [text, setText] = useState('')
  const [attachments, setAttachments] = useState<string[]>([])
  const [sending, setSending] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [mention, setMention] = useState<Mention | null>(null)
  const [index, setIndex] = useState<string[] | null>(null)
  const [active, setActive] = useState(0)
  const [plusOpen, setPlusOpen] = useState(false)
  const formRef = useRef<HTMLFormElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const plusRef = useRef<HTMLDivElement>(null)
  const plusMenuRef = useRef<HTMLDivElement>(null)
  const plusButtonRef = useRef<HTMLButtonElement>(null)
  const caretRef = useRef<number | null>(null)
  const listId = useId()

  // The field grows with its text; the CSS stops it at ten lines, then it
  // scrolls. A caret that the + menu asked for is set after the new text.
  useLayoutEffect(() => {
    const element = textareaRef.current
    if (!element) return
    element.style.height = 'auto'
    element.style.height = `${element.scrollHeight}px`
    if (caretRef.current !== null) {
      element.focus()
      element.setSelectionRange(caretRef.current, caretRef.current)
      caretRef.current = null
    }
  }, [text])

  // The `@` list reads the file index of files/ and agents/ each time it
  // opens (R9 of Task 3: the index holds no store-owned file).
  const listOpen = mention !== null
  useEffect(() => {
    if (!listOpen) return
    let cancelled = false
    Promise.all(
      ['files', 'agents'].map((root) =>
        api.fileIndex(projectId, root).then(
          (result) => result.paths,
          () => [] as string[],
        ),
      ),
    ).then((lists) => {
      if (!cancelled) setIndex(lists.flat())
    })
    return () => {
      cancelled = true
    }
  }, [listOpen, projectId])
  const matches = mention && index ? matchFiles(index, mention.query) : []

  // Esc stops the turn, but only when focus is in the Assistant panel (R19).
  // A menu or the `@` list that used the key first marks it as handled.
  useEffect(() => {
    if (!busy) return
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      const panel = formRef.current?.closest('[data-assistant-panel]')
      if (!panel || !panel.contains(document.activeElement)) return
      onCancel()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [busy, onCancel])

  const closePlus = useCallback(() => setPlusOpen(false), [])
  useDismiss(plusRef, plusOpen, closePlus)
  useEffect(() => {
    if (plusOpen) focusFirstItem(plusMenuRef.current)
  }, [plusOpen])

  const addAttachments = (paths: string[]) => {
    setAttachments((current) => {
      const message = attachmentCapMessage(current.length, paths.length)
      if (message) pushToast({ kind: 'info', message })
      const room = Math.max(0, ATTACHMENTS_CAP - current.length)
      const fresh = paths.filter((path) => !current.includes(path)).slice(0, room)
      return fresh.length > 0 ? [...current, ...fresh] : current
    })
  }

  const removeAttachment = (path: string) => setAttachments((current) => current.filter((p) => p !== path))

  // The cap is checked before anything is imported: an upload writes the
  // file, makes an Input node and a history entry (SPEC §6: an upload from
  // the chat becomes an Input).
  const uploadOsFiles = async (files: File[]) => {
    const capMessage = uploadCapMessage(attachments.length, files.length)
    if (capMessage) {
      pushToast({ kind: 'info', message: capMessage })
      return
    }
    setUploading(true)
    const beforeIds = new Set(useCanvasStore.getState().nodes.map((node) => node.id))
    try {
      const res = await api.importFiles(projectId, filesToUploads(files), { place: { x: 80, y: 80 } })
      replaceFromServer(res.project)
      addAttachments(newlyImportedPaths(beforeIds, res.project.canvas.nodes))
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    } finally {
      setUploading(false)
    }
  }

  const pick = (path: string) => {
    if (mention) setText((current) => withoutMention(current, mention))
    setMention(null)
    addAttachments([path])
    textareaRef.current?.focus()
  }

  // "Attach a project file…": the same list as `@`.
  const startMention = () => {
    const caret = textareaRef.current?.selectionStart ?? text.length
    const before = text.slice(0, caret)
    const glue = before === '' || /\s$/.test(before) ? '@' : ' @'
    const at = before.length + glue.length
    caretRef.current = at
    setText(before + glue + text.slice(caret))
    setMention({ start: at - 1, query: '' })
    setActive(0)
  }

  const send = () => {
    const trimmed = text.trim()
    if (!trimmed || !canSend || busy || sending) return
    setSending(true)
    onSend(trimmed, attachments)
      .then(() => {
        setText('')
        setAttachments([])
      })
      .catch(() => {
        // The caller shows the failure; the draft stays as it was.
      })
      .finally(() => setSending(false))
  }

  const onChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    const value = event.target.value
    setText(value)
    setMention(mentionAt(value, event.target.selectionStart ?? value.length))
    setActive(0)
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    const composing = event.nativeEvent.isComposing
    if (mention !== null) {
      if (event.key === 'ArrowDown') {
        event.preventDefault()
        setActive((at) => Math.min(at + 1, Math.max(matches.length - 1, 0)))
        return
      }
      if (event.key === 'ArrowUp') {
        event.preventDefault()
        setActive((at) => Math.max(at - 1, 0))
        return
      }
      if (event.key === 'Enter' && !composing && matches[active]) {
        event.preventDefault()
        pick(matches[active])
        return
      }
      if (event.key === 'Escape') {
        event.preventDefault()
        setMention(null)
        return
      }
    }
    // `isComposing`: an IME commits its text with an Enter that must not send.
    if (event.key === 'Enter' && !event.shiftKey && !composing) {
      event.preventDefault()
      send()
    }
  }

  const choose = (action: () => void) => {
    setPlusOpen(false)
    action()
  }

  const onFilePicked = (event: ChangeEvent<HTMLInputElement>) => {
    const files = event.target.files
    if (files && files.length > 0) void uploadOsFiles(Array.from(files))
    event.target.value = ''
  }

  const onDragOver = (event: DragEvent<HTMLFormElement>) => {
    event.preventDefault()
    event.dataTransfer.dropEffect = 'copy'
  }

  const onDrop = (event: DragEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (event.dataTransfer.files.length > 0) {
      void uploadOsFiles(Array.from(event.dataTransfer.files))
      return
    }
    const path = event.dataTransfer.getData(FILE_DRAG_TYPE)
    if (path) addAttachments([path])
  }

  return (
    <form
      ref={formRef}
      className="wc-composer-wrap"
      onDragOver={onDragOver}
      onDrop={onDrop}
      onSubmit={(event) => {
        event.preventDefault()
        send()
      }}
    >
      {mention && (
        <ul id={listId} className="wc-menu wc-float wc-mention" role="listbox" aria-label="Project files">
          {index === null && <li className="wc-menu-label">Loading…</li>}
          {index !== null && matches.length === 0 && <li className="wc-menu-label">No file matches.</li>}
          {matches.map((path, position) => {
            const { folder, name } = splitPath(path)
            return (
              <li
                key={path}
                id={`${listId}-${position}`}
                role="option"
                aria-selected={position === active}
                className="wc-menu-item"
                title={path}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => pick(path)}
              >
                <span className="wc-mention-name">{name}</span>
                <span className="wc-sub">{folder}</span>
              </li>
            )
          })}
        </ul>
      )}
      <div className="wc-composer">
        {attachments.length > 0 && (
          <div className="wc-attachments">
            {attachments.map((path) => (
              <AttachmentChip key={path} path={path} onRemove={() => removeAttachment(path)} />
            ))}
          </div>
        )}
        <textarea
          ref={textareaRef}
          value={text}
          rows={2}
          placeholder="Ask the Assistant"
          aria-label="Message to the Assistant"
          aria-autocomplete="list"
          aria-controls={mention ? listId : undefined}
          aria-activedescendant={mention && matches[active] ? `${listId}-${active}` : undefined}
          onChange={onChange}
          onKeyDown={onKeyDown}
        />
        <div className="wc-composer-row">
          <div className="wc-menu-anchor" ref={plusRef}>
            <button
              ref={plusButtonRef}
              type="button"
              className="wc-icon-btn"
              aria-label="Add"
              title="Attach a file, upload one, or open the memory"
              aria-haspopup="menu"
              aria-expanded={plusOpen}
              onClick={() => setPlusOpen((value) => !value)}
            >
              <Plus className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            </button>
            {plusOpen && (
              <div
                ref={plusMenuRef}
                className="wc-menu wc-float wc-menu-above"
                role="menu"
                aria-label="Add"
                onKeyDown={(event) =>
                  onMenuKeyDown(event, plusMenuRef.current, (restore) => {
                    setPlusOpen(false)
                    if (restore) plusButtonRef.current?.focus()
                  })
                }
              >
                <button type="button" role="menuitem" className="wc-menu-item" onClick={() => choose(startMention)}>
                  Attach a project file…
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="wc-menu-item"
                  aria-disabled={uploading ? 'true' : undefined}
                  title={uploading ? 'An upload runs now.' : undefined}
                  onClick={() => {
                    if (!uploading) choose(() => fileInputRef.current?.click())
                  }}
                >
                  Upload from this computer…
                </button>
                <button type="button" role="menuitem" className="wc-menu-item" onClick={() => choose(onOpenMemory)}>
                  Open memory
                </button>
              </div>
            )}
          </div>
          <input ref={fileInputRef} type="file" multiple hidden onChange={onFilePicked} aria-label="Upload a file" />
          <ModelPicker onManageModels={onManageModels} />
          <span className="wc-spacer" />
          <ContextMeter />
          {busy ? (
            <button type="button" className="wc-send stop" aria-label="Stop" title="Stop the turn (Esc)" onClick={onCancel}>
              <Square className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            </button>
          ) : (
            <button
              type="submit"
              className="wc-send"
              aria-label="Send"
              title={canSend ? 'Send (Enter)' : 'Choose a model first'}
              disabled={!canSend || sending || !text.trim()}
            >
              <ArrowUp className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            </button>
          )}
        </div>
      </div>
    </form>
  )
}
```

`frontend/src/assistant/AssistantPanel.tsx` — the changed parts. The prop `onOpenSettings` becomes `(section?: 'models') => void`; `modelConfigured` reads `useUserStore((s) => s.settings?.assistant_model != null)` (as Task 7 left it); delete the `assistant-bar` header with its Memory button (:106-118); the section and the memory become:

```tsx
    <section className="assistant" aria-label="Assistant" data-assistant-panel>
      {memoryOpen && (
        <div className="assistant-memory">
          <div className="assistant-memory-head">
            <span>Memory</span>
            <button
              type="button"
              className="wc-icon-btn"
              aria-label="Close the memory"
              title="Close the memory"
              onClick={() => setMemoryOpen(false)}
            >
              <X className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            </button>
          </div>
          <MemoryDrawer projectId={projectId} />
        </div>
      )}
```

(`import { X } from 'lucide-react'`), the greeting gets `onOpenSettings={() => onOpenSettings()}`, and the Composer:

```tsx
      <Composer
        projectId={projectId}
        canSend={modelConfigured}
        busy={live !== undefined}
        onSend={send}
        onCancel={cancel}
        onOpenMemory={() => setMemoryOpen(true)}
        onManageModels={() => onOpenSettings('models')}
      />
```

`frontend/src/App.tsx` — `openSettings` takes the optional section (:79-82):

```tsx
  const [settingsSection, setSettingsSection] = useState<'models' | undefined>(undefined)
  // A button that passes this function as its `onClick` sends its click
  // event as the first argument: only the string 'models' names a section.
  const openSettings = useCallback((section?: unknown) => {
    settingsOpener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setSettingsSection(section === 'models' ? 'models' : undefined)
    setShowSettings(true)
  }, [])
```

and the overlay gives it to the sheet: `<SettingsSheet initialSection={settingsSection} … />`. In `frontend/src/settings/SettingsSheet.tsx` (Task 7), add the prop `initialSection?: 'models'`; the state of the selected section starts at `initialSection ?? 'appearance'`.

Delete `api.listDir` (`frontend/src/api/client.ts:316-317`) and `DirListing` with its comment (`frontend/src/api/types.ts:46-47`, and from the import at `client.ts:2`).

Backend: in `backend/wocai/api/files.py` delete `class DirListing` (:51-52) and the route `list_dir` (:62-67); in `backend/tests/test_api.py` delete `test_dir_lists_a_folder_and_stays_inside_the_project` (:134-155); `ProjectStore.list_dir` stays (the agent and Assistant tools use it). Then:

```bash
docker compose -f docker-compose.dev.yml run --rm --no-deps -T backend python -m wocai.api.schema > backend/openapi.json
cd frontend && npm run gen:api
```

`frontend/src/app.css` — delete `.assistant-bar`, `.assistant-bar button`, `.assistant-composer`, `.assistant-composer textarea`, `.assistant-composer-actions`, `.assistant-composer-attach`, `.assistant-composer-attach button`, `.composer-attachments`, `.attach-picker`, `.attach-picker-path`, `.attach-picker-path .link`, `.attach-picker-current`, `.attach-picker-list`, `.attachment-chip`, `.attachment-chip-name`, `.attachment-chip-note`, `.attachment-chip-remove`, `.turn-status`, `.turn-failed .turn-status`, `.turn-undo`, `.turn-undone`, and `.assistant-composer-actions button` from the `white-space: nowrap` list; add:

```css
/* -- The message box, the spark, the turn footer (SPEC §6, Composer.md,
      WorkingIndicator.md) ---------------------------------------------------- */
.assistant-memory { border-bottom: 1px solid var(--hairline); padding: var(--space-3) var(--space-5) var(--space-4); }
.assistant-memory-head { display: flex; align-items: center; justify-content: space-between; font-size: var(--fs-secondary); font-weight: 600; margin-bottom: var(--space-2); }
.wc-composer-wrap { position: relative; padding: var(--space-4) var(--space-5) var(--space-5); }
.wc-composer { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--hairline-strong); border-radius: 14px; background: var(--surface-2); }
.wc-composer:focus-within { outline: var(--focus-width) solid var(--accent-ring); outline-offset: 0; border-color: transparent; }
.wc-composer textarea { border: 0; resize: none; background: transparent; color: var(--text-primary); font: inherit; font-size: var(--fs-body); line-height: 1.38; padding: var(--space-2) var(--space-3); min-height: 38px; max-height: calc(1.38em * 10 + 2 * var(--space-2)); overflow-y: auto; outline: none; }
.wc-composer textarea::placeholder { color: var(--text-tertiary); }
.wc-composer-row { display: flex; align-items: center; gap: var(--space-1); }
.wc-composer-row .wc-icon-btn { border-radius: var(--radius-capsule); }
.wc-composer-row .wc-icon-btn[aria-expanded='true'] { background: var(--surface-3); color: var(--text-primary); }
.wc-attachments { display: flex; flex-wrap: wrap; gap: var(--space-2); padding: 0 var(--space-1); }
.wc-capsule { display: inline-flex; align-items: center; gap: var(--space-2); height: 22px; padding: 0 var(--space-2) 0 var(--space-3); border-radius: var(--radius-capsule); background: var(--surface-1); border: 1px solid var(--hairline); font-size: var(--fs-secondary); color: var(--text-primary); max-width: 100%; }
.wc-capsule .wc-icon { width: var(--size-icon-small); height: var(--size-icon-small); color: var(--text-secondary); }
.wc-capsule-name { font: inherit; border: 0; padding: 0; background: transparent; color: inherit; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
button.wc-capsule-name:hover { color: var(--accent-text); }
.wc-capsule-note { color: var(--text-secondary); font-size: var(--fs-caption); }
.wc-chip-x { width: 16px; height: 16px; border: 0; padding: 0; border-radius: 50%; background: transparent; color: var(--text-tertiary); display: inline-grid; place-items: center; }
.wc-chip-x:hover { background: var(--surface-4); color: var(--text-primary); }
.wc-chip-x .wc-icon { width: 12px; height: 12px; color: inherit; }
.wc-model-btn { font: inherit; font-size: var(--fs-secondary); display: inline-flex; align-items: center; gap: var(--space-2); height: var(--size-control); max-width: 160px; padding: 0 var(--space-3) 0 var(--space-4); border: 0; border-radius: var(--radius-capsule); background: transparent; color: var(--text-secondary); white-space: nowrap; transition: background var(--duration-fast) var(--ease-standard); }
.wc-model-btn span { overflow: hidden; text-overflow: ellipsis; }
.wc-model-btn .wc-icon { width: 12px; height: 12px; flex: none; }
.wc-model-btn:hover,
.wc-model-btn[aria-expanded='true'] { background: var(--surface-3); color: var(--text-primary); }
.wc-menu-item .wc-sub { margin-left: auto; font-size: var(--fs-caption); color: var(--text-tertiary); }
.wc-menu-item .wc-check { width: var(--size-icon); color: var(--accent-text); display: inline-grid; place-items: center; }
.wc-mention { position: absolute; left: var(--space-5); right: var(--space-5); bottom: calc(100% - var(--space-3)); max-height: 240px; overflow: auto; z-index: 2; list-style: none; margin: 0; }
.wc-mention .wc-menu-item[aria-selected='true'] { background: var(--accent-fill); color: var(--text-on-accent); }
.wc-mention .wc-menu-item[aria-selected='true'] .wc-sub { color: var(--text-on-accent); }
.wc-mention-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wc-ctx { display: inline-flex; align-items: center; gap: var(--space-2); height: var(--size-control); padding: 0 var(--space-3); border-radius: var(--radius-capsule); font-size: var(--fs-caption); color: var(--text-tertiary); font-variant-numeric: tabular-nums; }
.wc-ctx svg { width: 14px; height: 14px; transform: rotate(-90deg); }
.wc-ctx .track { fill: none; stroke: var(--hairline-strong); stroke-width: 2.5; }
.wc-ctx .value { fill: none; stroke: var(--text-secondary); stroke-width: 2.5; stroke-linecap: round; }
.wc-ctx.high { color: var(--status-warning); }
.wc-ctx.high .value { stroke: var(--status-warning); }
.wc-send { width: 28px; height: 28px; border-radius: 50%; border: 0; display: grid; place-items: center; background: var(--accent-fill); color: var(--text-on-accent); flex: none; transition: background var(--duration-fast) var(--ease-standard); }
.wc-send:hover { background: var(--accent-fill-hover); }
.wc-send:disabled { opacity: var(--opacity-disabled); background: var(--accent-fill); }
.wc-send.stop { background: var(--text-primary); color: var(--surface-2); }
.wc-send.stop .wc-icon { width: 12px; height: 12px; fill: currentColor; }
.wc-thinking { display: flex; align-items: center; gap: var(--space-3); min-height: var(--size-control); font-size: var(--fs-body); color: var(--text-primary); margin-top: var(--space-3); }
.wc-thinking .wc-verb { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wc-thinking .wc-verb code { font-family: var(--font-mono); font-size: var(--fs-secondary); }
.wc-thinking .wc-elapsed { font-size: var(--fs-caption); color: var(--text-tertiary); font-variant-numeric: tabular-nums; white-space: nowrap; }
.wc-spark { width: 16px; height: 16px; flex: none; color: var(--accent-text); overflow: visible; animation: wc-wiggle var(--duration-wiggle) var(--ease-pulse) infinite; }
.wc-spark line { stroke: currentColor; stroke-width: 2.2; stroke-linecap: round; }
.wc-spark .odd { transform-box: view-box; transform-origin: 50% 50%; animation: wc-ray calc(var(--duration-wiggle) / 2) var(--ease-pulse) infinite alternate; }
.wc-spark.done { animation: none; color: var(--text-tertiary); width: 12px; height: 12px; }
.wc-spark.done .odd { animation: none; }
@keyframes wc-wiggle { 0% { transform: rotate(0deg) scale(1); } 20% { transform: rotate(-16deg) scale(0.86); } 45% { transform: rotate(10deg) scale(1.1); } 70% { transform: rotate(-6deg) scale(0.95); } 100% { transform: rotate(0deg) scale(1); } }
@keyframes wc-ray { from { transform: scale(0.62); } to { transform: scale(1); } }
@media (prefers-reduced-motion: reduce) { .wc-spark, .wc-spark .odd { animation: none; } }
.wc-turn-meta { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-3); margin-top: var(--space-3); font-size: var(--fs-caption); color: var(--text-tertiary); font-variant-numeric: tabular-nums; }
.wc-turn-meta.failed .wc-turn-summary { color: var(--status-danger); }
.wc-turn-meta.stopped .wc-turn-summary { color: var(--text-secondary); }
.wc-turn-meta .wc-icon-btn { width: 20px; height: 20px; }
.wc-turn-meta .wc-icon-btn .wc-icon { width: 12px; height: 12px; }
.wc-turn-undo { height: 20px; font-size: var(--fs-caption); }
.wc-turn-undone { color: var(--text-tertiary); }
```

`frontend/e2e/happy-path.spec.ts:242` — the Assistant test types into the new box:

```ts
  await page.getByPlaceholder('Ask the Assistant').fill('Say hi')
  await page.getByRole('button', { name: 'Send' }).click()
```

- [ ] **Step 4: Run the tests**

Run: `cd frontend && npx vitest run src/assistant src/store/assistantStore.test.ts`
Expected: PASS.

Then the backend suite: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest` → PASS; and `cd frontend && npm test && npm run lint && npm run build && npm run e2e` → PASS. These greps return nothing:

```bash
grep -rn "listDir\|DirListing\|turnStatusLabel\|visibleAttachEntries\|attach-picker\|assistant-composer\|assistant-bar\|attachment-chip\|turn-status" frontend/src frontend/e2e
grep -rn "DirListing\|/dir\"" backend/wocai backend/tests
```

- [ ] **Step 5: Commit**

```bash
git add -A frontend backend
git commit -m "9: the message box with @, the model picker and the context meter; the working spark; the turn footer

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
