import { useEffect, useRef, useState } from 'react'
import { Cpu, EyeOff, Gauge, History as HistoryIcon, Palette, Sparkles, X, type LucideIcon } from 'lucide-react'

import { AppearanceSection } from './AppearanceSection'
import { AssistantSection } from './AssistantSection'
import { ModelsSection } from './ModelsSection'
import { HistorySection, MaskingSection, RunDefaultsSection } from './SharedSections'
import { useSharedSettings } from './sharedSettings'

export type SectionId = 'appearance' | 'models' | 'assistant' | 'run-defaults' | 'masking' | 'history'

const SECTIONS: readonly { id: SectionId; label: string; icon: LucideIcon }[] = [
  { id: 'appearance', label: 'Appearance', icon: Palette },
  { id: 'models', label: 'Models', icon: Cpu },
  { id: 'assistant', label: 'Assistant', icon: Sparkles },
  { id: 'run-defaults', label: 'Run defaults', icon: Gauge },
  { id: 'masking', label: 'Masking', icon: EyeOff },
  { id: 'history', label: 'History', icon: HistoryIcon },
]

/** What the discard question waits to do: close the sheet, or show a section. */
type Leaving = 'close' | SectionId

/**
 * Settings as a sheet (SPEC §4, SettingsSheet.md): a sidebar of sections and
 * the chosen section as grouped rows. Appearance, the Assistant model and the
 * app-wide memory are the user's own; Models, Run defaults, Masking and
 * History are shared by every user. The bottom of the sidebar is the slot for
 * the signed-in user and Sign out (Phase 10, R24): empty in Phase 9. Close
 * with the close button or Escape. While the memory draft has unsaved
 * changes, leaving it (close, Escape, another section) asks first.
 */
export function SettingsSheet({
  initialSection = 'appearance',
  onClose,
}: {
  initialSection?: SectionId
  onClose: () => void
}) {
  const [section, setSection] = useState<SectionId>(initialSection)
  const [memoryDirty, setMemoryDirty] = useState(false)
  const [leaving, setLeaving] = useState<Leaving | null>(null)
  const cancelButton = useRef<HTMLButtonElement>(null)
  // The control that had the focus when the question opened: Cancel gives
  // the focus back to it.
  const asker = useRef<Element | null>(null)
  // One draft of the shared document for the three shared sections, kept
  // while the user moves between sections.
  const shared = useSharedSettings()
  const current = SECTIONS.find((candidate) => candidate.id === section) ?? SECTIONS[0]

  const leave = (target: Leaving) => {
    if (target === 'close') onClose()
    else setSection(target)
  }

  const ask = (target: Leaving) => {
    asker.current = document.activeElement
    setLeaving(target)
  }

  const requestLeave = (target: Leaving) => {
    if (target === section) return
    if (memoryDirty) ask(target)
    else leave(target)
  }

  // On the document, not on the sheet: when the sheet opens, App puts the
  // focus on the scrim around it (BUG-032), and a key pressed there does not
  // pass through the sheet.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      event.preventDefault()
      if (leaving !== null) setLeaving(null)
      else if (memoryDirty) ask('close')
      else onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [leaving, memoryDirty, onClose])

  // The safe choice has the focus: Enter must not throw a draft away. When
  // the question closes with Cancel, the focus goes back to its asker.
  useEffect(() => {
    if (leaving !== null) {
      cancelButton.current?.focus()
    } else if (asker.current instanceof HTMLElement) {
      asker.current.focus()
      asker.current = null
    }
  }, [leaving])

  const discard = () => {
    const target = leaving
    asker.current = null
    setLeaving(null)
    if (target !== null) leave(target)
  }

  return (
    <div className="settings-sheet">
      <nav className="settings-sidebar" aria-label="Settings sections" inert={leaving !== null}>
        <ul className="settings-nav">
          {SECTIONS.map(({ id, label, icon: Icon }) => (
            <li key={id}>
              <button
                type="button"
                className="settings-nav-item"
                aria-current={id === section ? 'true' : undefined}
                onClick={() => requestLeave(id)}
              >
                <Icon aria-hidden="true" />
                {label}
              </button>
            </li>
          ))}
        </ul>
        <div className="settings-sidebar-foot" data-slot="account" />
      </nav>
      <section className="settings-main" aria-labelledby="settings-heading" inert={leaving !== null}>
        <header className="settings-main-head">
          <h1 id="settings-heading">{current.label}</h1>
          <button
            type="button"
            className="wc-icon-btn"
            aria-label="Close settings"
            title="Close settings (Esc)"
            onClick={() => requestLeave('close')}
          >
            <X aria-hidden="true" />
          </button>
        </header>
        {section === 'appearance' && <AppearanceSection />}
        {section === 'models' && <ModelsSection />}
        {section === 'assistant' && (
          <AssistantSection onManageModels={() => requestLeave('models')} onMemoryDirtyChange={setMemoryDirty} />
        )}
        {section === 'run-defaults' && <RunDefaultsSection shared={shared} />}
        {section === 'masking' && <MaskingSection shared={shared} />}
        {section === 'history' && <HistorySection shared={shared} />}
      </section>
      {leaving !== null && (
        <div className="wc-scrim settings-discard">
          <div className="wc-float wc-dialog" role="alertdialog" aria-modal="true" aria-labelledby="discard-title">
            <h2 id="discard-title">Discard the changes to the memory?</h2>
            <p>The app-wide memory has changes that are not saved. If you leave now, Wocai drops them.</p>
            <div className="wc-actions">
              <button type="button" className="wc-btn lg" ref={cancelButton} onClick={() => setLeaving(null)}>
                Cancel
              </button>
              <button type="button" className="wc-btn danger lg" onClick={discard}>
                Discard
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
