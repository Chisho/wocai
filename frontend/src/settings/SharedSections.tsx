import { HISTORY_FIELDS, SCRIPT_FIELDS, railInput, railText, type RailField, type RailKey } from './rails'
import type { SharedSettings } from './sharedSettings'

export const SHARED_NOTE = 'These settings apply to every project.'

export function SaveBar({ shared }: { shared: SharedSettings }) {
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

export function Loading() {
  return <p className="form-note">Loading…</p>
}

/** The number fields of one section: each keeps its text, so a blank field
 *  stays blank and `SaveBar` names it. */
export function RailFields({ shared, fields }: { shared: SharedSettings; fields: readonly RailField[] }) {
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
            min={1}
            max={field.max}
            step={1}
            value={railText(rails[field.key])}
            onChange={(event) => setField(field.key, railInput(event.target))}
          />
        </label>
      ))}
    </div>
  )
}

/** The script rails (SPEC §11): the time and the output of one script run. */
export function ScriptsSection({ shared }: { shared: SharedSettings }) {
  if (!shared.rails) return <Loading />
  return (
    <>
      <p className="form-note">{SHARED_NOTE}</p>
      <RailFields shared={shared} fields={SCRIPT_FIELDS} />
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
