import { useUserSettingsReady, useUserStore } from '../store/userStore'
import { settingsWaitText } from './settingsWaitText'

/** The note under the controls of the user's settings. It shows nothing when
 *  the settings are there. After a failed load it names the error and offers
 *  "Try again". */
export function SettingsLoadNote() {
  const { ready, error } = useUserSettingsReady()
  const load = useUserStore((s) => s.load)
  if (ready) return null
  return (
    <>
      <p className={error === null ? 'form-note' : 'form-problem'} role="status">
        {settingsWaitText({ error })}
      </p>
      {error !== null && (
        <div className="form-actions">
          <button type="button" className="wc-btn" onClick={() => void load()}>
            Try again
          </button>
        </div>
      )}
    </>
  )
}
