import { useEffect, useState } from 'react'
import { FileCode, History as HistoryIcon, Palette, Sparkles, X, type LucideIcon } from 'lucide-react'

import { selectScriptRuns, useAppStore } from '../store/appStore'
import { AppearanceSection } from './AppearanceSection'
import { CopilotSection } from './CopilotSection'
import { HistorySection, ScriptsSection } from './SharedSections'
import { useSharedSettings } from './sharedSettings'

export type SectionId = 'appearance' | 'copilot' | 'scripts' | 'history'

const SECTIONS: readonly { id: SectionId; label: string; icon: LucideIcon }[] = [
  { id: 'appearance', label: 'Appearance', icon: Palette },
  { id: 'copilot', label: 'Copilot', icon: Sparkles },
  { id: 'scripts', label: 'Scripts', icon: FileCode },
  { id: 'history', label: 'History', icon: HistoryIcon },
]

/**
 * Settings as a sheet (SPEC §4, SettingsSheet.md): a sidebar of sections and
 * the chosen section as grouped rows. Appearance is the user's own; Copilot,
 * Scripts and History are shared by the whole app (copilot-local design
 * §9.1). Scripts shows in mode off only: in sandbox mode no script run
 * exists, so its rails do nothing (SPEC §4). The bottom of the sidebar is the account slot (R24): empty, because
 * Wocai has one user and no sign-in. Close with the close button or Escape.
 */
export function SettingsSheet({
  initialSection = 'appearance',
  onClose,
}: {
  initialSection?: SectionId
  onClose: () => void
}) {
  const [section, setSection] = useState<SectionId>(initialSection)
  // One draft of the shared document for the shared sections, kept
  // while the user moves between sections.
  const shared = useSharedSettings()
  const scriptRuns = useAppStore(selectScriptRuns)
  const sections = scriptRuns ? SECTIONS : SECTIONS.filter((candidate) => candidate.id !== 'scripts')
  // A section that is not in the sidebar does not show: the sheet opens on
  // the first section instead.
  const current = sections.find((candidate) => candidate.id === section) ?? sections[0]

  // On the document, not on the sheet: when the sheet opens, App puts the
  // focus on the scrim around it (BUG-032), and a key pressed there does not
  // pass through the sheet.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      event.preventDefault()
      onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return (
    <div className="settings-sheet">
      <nav className="settings-sidebar" aria-label="Settings sections">
        <ul className="settings-nav">
          {sections.map(({ id, label, icon: Icon }) => (
            <li key={id}>
              <button
                type="button"
                className="settings-nav-item"
                aria-current={id === current.id ? 'true' : undefined}
                onClick={() => setSection(id)}
              >
                <Icon aria-hidden="true" />
                {label}
              </button>
            </li>
          ))}
        </ul>
        <div className="settings-sidebar-foot" data-slot="account" />
      </nav>
      <section className="settings-main" aria-labelledby="settings-heading">
        <header className="settings-main-head">
          <h1 id="settings-heading">{current.label}</h1>
          <button
            type="button"
            className="wc-icon-btn"
            aria-label="Close settings"
            title="Close settings (Esc)"
            onClick={onClose}
          >
            <X aria-hidden="true" />
          </button>
        </header>
        {current.id === 'appearance' && <AppearanceSection />}
        {current.id === 'copilot' && <CopilotSection shared={shared} />}
        {current.id === 'scripts' && <ScriptsSection shared={shared} />}
        {current.id === 'history' && <HistorySection shared={shared} />}
      </section>
    </div>
  )
}
