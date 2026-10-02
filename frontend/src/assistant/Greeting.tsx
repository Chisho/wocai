import type { SectionId } from '../settings/SettingsSheet'

export function Greeting({ modelConfigured, onOpenSettings }: {
  modelConfigured: boolean
  onOpenSettings: (section?: SectionId) => void
}) {
  return (
    <div className="assistant-greeting">
      <p>
        I am the Wocai Assistant. Drop a file on the canvas, or tell me what to
        build — for example: <em>“Add an extractor agent wired to this PDF and run it.”</em>
      </p>
      {!modelConfigured && (
        <p className="assistant-greeting-hint">
          No Assistant model is configured yet.{' '}
          <button type="button" className="link" onClick={() => onOpenSettings('assistant')}>Choose one in Settings</button>
        </p>
      )}
    </div>
  )
}
