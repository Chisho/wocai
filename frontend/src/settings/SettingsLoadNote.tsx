import { useUserSettingsReady, useUserStore } from '../store/userStore'
import { settingsWaitText } from './settingsWaitText'

/** The note under the controls of the user's settings. It is empty when the
 *  settings are there. After a failed load it names the error and offers
 *  "Try again", which is off while the retry runs. The live region stays in
 *  the page, so that a screen reader announces each change of its text. */
export function SettingsLoadNote() {
  const { ready, loading, error } = useUserSettingsReady()
  const load = useUserStore((s) => s.load)
  return (
    <>
      <p className={error === null ? 'form-note' : 'form-problem'} role="status">
        {ready ? '' : settingsWaitText({ error })}
      </p>
      {!ready && error !== null && (
        <div className="form-actions">
          <button type="button" className="wc-btn" disabled={loading} onClick={() => void load()}>
            Try again
          </button>
        </div>
      )}
    </>
  )
}
