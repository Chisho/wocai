import type { AppSettings } from '../api/runTypes'
import { TRIGGER_MAX } from './masking'
import type { SharedSettings } from './sharedSettings'

const SHARED_NOTE = 'These settings are shared: they apply to every user and every project.'

// The two loop rails are optional: a blank field is null, "no limit". The
// script caps always hold a number.
type RailKey =
  | 'stage_token_budget'
  | 'max_iterations'
  | 'script_timeout_s'
  | 'script_memory_cap_mb'
  | 'script_output_cap_bytes'

const RUN_FIELDS: readonly { key: RailKey; label: string; hint: string; optional?: boolean }[] = [
  {
    key: 'stage_token_budget',
    label: 'Stage token budget',
    hint: 'The prompt and completion tokens one stage can use before the run stops. Blank: no limit.',
    optional: true,
  },
  {
    key: 'max_iterations',
    label: 'Max loop iterations',
    hint: 'The model calls one stage can make before the run stops. Blank: no limit.',
    optional: true,
  },
  { key: 'script_timeout_s', label: 'Script timeout (s)', hint: 'For each script run.' },
  { key: 'script_memory_cap_mb', label: 'Script memory cap (MB)', hint: 'For each script run.' },
  {
    key: 'script_output_cap_bytes',
    label: 'Script output cap (bytes)',
    hint: 'How much stdout and stderr goes back to the loop.',
  },
]

type HistoryKey = 'history_max_entries' | 'history_max_bytes' | 'history_blob_cap_bytes' | 'history_mirror_cap_bytes'

const HISTORY_FIELDS: readonly { key: HistoryKey; label: string; hint: string }[] = [
  { key: 'history_max_entries', label: 'Max entries', hint: 'The entries a project keeps. The oldest go first.' },
  { key: 'history_max_bytes', label: 'Max content (bytes)', hint: 'The file contents the history of a project keeps, in total.' },
  {
    key: 'history_blob_cap_bytes',
    label: 'Per-file capture cap (bytes)',
    hint: 'A larger file is recorded without its content: you cannot undo its change.',
  },
  {
    key: 'history_mirror_cap_bytes',
    label: 'Per-file watcher cap (bytes)',
    hint: 'The file watcher keeps no copy of a larger file.',
  },
]

function SaveBar({ shared }: { shared: SharedSettings }) {
  return (
    <div className="form-actions">
      {shared.dirty && <span className="form-note">Not saved</span>}
      <button
        type="button"
        className="wc-btn primary"
        disabled={!shared.dirty || shared.problem !== null}
        onClick={() => void shared.save()}
      >
        Save shared settings
      </button>
    </div>
  )
}

function Loading() {
  return <p className="form-note">Loading…</p>
}

export function RunDefaultsSection({ shared }: { shared: SharedSettings }) {
  const { draft, setDraft } = shared
  if (!draft) return <Loading />
  const setField = (key: RailKey, raw: string, optional: boolean) =>
    setDraft({
      ...draft,
      defaults: { ...draft.defaults, [key]: optional && raw.trim() === '' ? null : Number(raw) },
    } as AppSettings)
  return (
    <>
      <p className="form-note">{SHARED_NOTE}</p>
      <div className="form-group">
        {RUN_FIELDS.map((field) => (
          <label className="form-row" key={field.key}>
            <span className="form-label">
              {field.label}
              <small className="form-help">{field.hint}</small>
            </span>
            <input
              type="number"
              min={1}
              value={draft.defaults[field.key] ?? ''}
              placeholder={field.optional ? 'No limit' : undefined}
              onChange={(event) => setField(field.key, event.target.value, field.optional ?? false)}
            />
          </label>
        ))}
      </div>
      <SaveBar shared={shared} />
    </>
  )
}

export function MaskingSection({ shared }: { shared: SharedSettings }) {
  const { masking, setMasking, problem } = shared
  if (!masking) return <Loading />
  return (
    <>
      <p className="form-note">
        In a long stage or Assistant turn, old tool results fill the context. Masking replaces the old ones
        with a short note in the request to the model. The stored messages do not change. {SHARED_NOTE}
      </p>
      <div className="form-group">
        <label className="form-row">
          <span className="form-label">Clear old tool results</span>
          <input
            type="checkbox"
            checked={masking.enabled}
            onChange={(event) => setMasking({ ...masking, enabled: event.target.checked })}
          />
        </label>
        <label className="form-row">
          <span className="form-label">
            Clear when the context is this full
            <small className="form-help">
              A share of the model's context window, above 0 and at most {TRIGGER_MAX}. A model with no
              context window set clears at 100,000 tokens.
            </small>
          </span>
          <input
            type="number"
            step="any"
            min={0}
            max={TRIGGER_MAX}
            value={masking.triggerRatio}
            onChange={(event) => setMasking({ ...masking, triggerRatio: event.target.value })}
          />
        </label>
        <label className="form-row">
          <span className="form-label">
            Keep the last N results
            <small className="form-help">The newest tool results always stay in full.</small>
          </span>
          <input
            type="number"
            min={1}
            step={1}
            value={masking.keepRecent}
            onChange={(event) => setMasking({ ...masking, keepRecent: event.target.value })}
          />
        </label>
        <label className="form-row">
          <span className="form-label">
            Clear only when at least this many tokens can go
            <small className="form-help">
              Each clearing changes the start of the context, so the provider's cache must fill again. A
              small clearing can cost more than it saves.
            </small>
          </span>
          <input
            type="number"
            min={0}
            step={1}
            value={masking.minClearTokens}
            onChange={(event) => setMasking({ ...masking, minClearTokens: event.target.value })}
          />
        </label>
      </div>
      {problem && <p className="form-problem">{problem}</p>}
      <SaveBar shared={shared} />
    </>
  )
}

export function HistorySection({ shared }: { shared: SharedSettings }) {
  const { draft, setDraft } = shared
  if (!draft) return <Loading />
  return (
    <>
      <p className="form-note">
        History is kept by the app and has caps; it is not version control. Put the project folder in git to
        keep its versions. {SHARED_NOTE}
      </p>
      <div className="form-group">
        {HISTORY_FIELDS.map((field) => (
          <label className="form-row" key={field.key}>
            <span className="form-label">
              {field.label}
              <small className="form-help">{field.hint}</small>
            </span>
            <input
              type="number"
              min={1}
              step={1}
              value={draft.defaults[field.key]}
              onChange={(event) =>
                setDraft({ ...draft, defaults: { ...draft.defaults, [field.key]: Number(event.target.value) } })
              }
            />
          </label>
        ))}
      </div>
      <SaveBar shared={shared} />
    </>
  )
}
