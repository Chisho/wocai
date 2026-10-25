import { AppMemoryEditor } from '../assistant/MemoryDrawer'
import { useAppStore } from '../store/appStore'
import { useUserSettingsReady, useUserStore } from '../store/userStore'
import { SettingsLoadNote } from './SettingsLoadNote'

/** Settings → Assistant: this user's Assistant model (R2) and their app-wide
 *  memory (R1). Both are the user's own settings, not shared. The sheet needs
 *  to know when the memory draft has unsaved changes. */
export function AssistantSection({
  onManageModels,
  onMemoryDirtyChange,
}: {
  onManageModels: () => void
  onMemoryDirtyChange: (dirty: boolean) => void
}) {
  const models = useAppStore((s) => s.models)
  const assistantModel = useUserStore((s) => s.settings?.assistant_model ?? null)
  const patch = useUserStore((s) => s.patch)
  const { ready } = useUserSettingsReady()

  return (
    <>
      <h2 className="form-group-title">Model</h2>
      <div className="form-group">
        <label className="form-row">
          <span className="form-label">
            Assistant model
            <small className="form-help">You choose the model of your Assistant.</small>
          </span>
          <select
            value={assistantModel ?? ''}
            disabled={!ready}
            onChange={(event) => void patch({ assistant_model: event.target.value || null })}
          >
            <option value="">Not chosen</option>
            {models.map((model) => (
              <option key={model.label} value={model.label}>
                {model.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <SettingsLoadNote />
      {ready && assistantModel === null && (
        <p className="form-note">Choose a model. Until you do, the Assistant cannot start a turn.</p>
      )}
      <div className="form-actions">
        <button type="button" className="link" onClick={onManageModels}>
          Manage models…
        </button>
      </div>

      <h2 className="form-group-title">App-wide memory</h2>
      <p className="form-note">
        Facts that the Assistant keeps for you in all your projects: preferences, corrections, what worked.
        Plain Markdown, one dated bullet for each fact; you can edit it. Wocai refuses a text that holds a
        configured API key. The memory of one project is in its Assistant panel, under Memory.
      </p>
      <AppMemoryEditor onDirtyChange={onMemoryDirtyChange} />
    </>
  )
}
