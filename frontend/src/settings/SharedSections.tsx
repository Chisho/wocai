import { COMPACTION_MAX_PER_ATTEMPT } from './compaction'
import { TRIGGER_MAX } from './masking'
import { HISTORY_FIELDS, RUN_FIELDS, railInput, railText, type RailField, type RailKey } from './rails'
import type { SharedSettings } from './sharedSettings'

const SHARED_NOTE = 'These settings apply to every project.'

function SaveBar({ shared }: { shared: SharedSettings }) {
  return (
    <>
      {shared.problem && <p className="form-problem">{shared.problem}</p>}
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
    </>
  )
}

function Loading() {
  return <p className="form-note">Loading…</p>
}

/** The number fields of one section: each keeps its text, so a blank field
 *  stays blank and `SaveBar` names it. */
function RailFields({ shared, fields }: { shared: SharedSettings; fields: readonly RailField[] }) {
  const { rails, setRails } = shared
  if (!rails) return <Loading />
  const setField = (key: RailKey, text: string) => setRails({ ...rails, [key]: text })
  return (
    <div className="form-group">
      {fields.map((field) => (
        <label className="form-row" key={field.key}>
          <span className="form-label">
            {field.label}
            <small className="form-help">{field.hint}</small>
          </span>
          <input
            type="number"
            min={field.min}
            step={1}
            value={railText(rails[field.key])}
            placeholder={field.optional ? 'No limit' : undefined}
            onChange={(event) => setField(field.key, railInput(event.target))}
          />
        </label>
      ))}
    </div>
  )
}

export function RunDefaultsSection({ shared }: { shared: SharedSettings }) {
  if (!shared.rails) return <Loading />
  return (
    <>
      <p className="form-note">{SHARED_NOTE}</p>
      <RailFields shared={shared} fields={RUN_FIELDS} />
      <SaveBar shared={shared} />
    </>
  )
}

export function MaskingSection({ shared }: { shared: SharedSettings }) {
  const { masking, setMasking, compaction, setCompaction } = shared
  if (!masking || !compaction) return <Loading />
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
      <h2 className="form-group-title">Compaction</h2>
      <div className="form-group">
        <label className="form-row">
          <span className="form-label">Summarize older messages when masking is not enough</span>
          <input
            type="checkbox"
            checked={compaction.enabled}
            onChange={(event) => setCompaction({ ...compaction, enabled: event.target.checked })}
          />
        </label>
        <label className="form-row">
          <span className="form-label">
            Summarize when the context is this full
            <small className="form-help">
              A share of the model's context window, above 0 and at most {TRIGGER_MAX}. It must be at least
              the value of "Clear when the context is this full".
            </small>
          </span>
          <input
            type="number"
            step={0.05}
            min={0.05}
            max={TRIGGER_MAX}
            value={compaction.triggerRatio}
            onChange={(event) => setCompaction({ ...compaction, triggerRatio: event.target.value })}
          />
        </label>
        <label className="form-row">
          <span className="form-label">
            Keep the last N steps
            <small className="form-help">The newest steps always stay in full.</small>
          </span>
          <input
            type="number"
            min={1}
            step={1}
            value={compaction.keepRecent}
            onChange={(event) => setCompaction({ ...compaction, keepRecent: event.target.value })}
          />
        </label>
        <label className="form-row">
          <span className="form-label">
            At most N summaries per stage attempt or turn
            <small className="form-help">
              Each summary is one more model call. It needs the model's context window, or it starts only
              when the provider refuses a request.
            </small>
          </span>
          <input
            type="number"
            min={1}
            max={COMPACTION_MAX_PER_ATTEMPT}
            step={1}
            value={compaction.maxPerAttempt}
            onChange={(event) => setCompaction({ ...compaction, maxPerAttempt: event.target.value })}
          />
        </label>
      </div>
      <SaveBar shared={shared} />
    </>
  )
}

export function HistorySection({ shared }: { shared: SharedSettings }) {
  if (!shared.rails) return <Loading />
  return (
    <>
      <p className="form-note">
        History is kept by the app and has caps; it is not version control. Put the project folder in git to
        keep its versions. {SHARED_NOTE}
      </p>
      <RailFields shared={shared} fields={HISTORY_FIELDS} />
      <SaveBar shared={shared} />
    </>
  )
}
