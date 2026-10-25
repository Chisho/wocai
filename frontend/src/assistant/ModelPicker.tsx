import { useCallback, useEffect, useRef, useState } from 'react'
import { Check, ChevronDown } from 'lucide-react'

import { useAppStore } from '../store/appStore'
import { settingsWaitText } from '../settings/settingsWaitText'
import { useUserSettingsReady, useUserStore } from '../store/userStore'
import { focusFirstItem, onMenuKeyDown, useDismiss } from '../ui/menu'
import { providerOf } from './provider'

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
  const { ready, error } = useUserSettingsReady()
  // Until the settings are there, the user's model is not known: say so.
  const label = ready ? (current ?? 'Choose a model') : error === null ? 'Loading…' : 'Not loaded'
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
        aria-label={`Assistant model: ${ready ? (current ?? 'none') : label}`}
        disabled={!ready}
        title={ready ? 'The model of the Assistant' : settingsWaitText({ error })}
        onClick={() => setOpen((value) => !value)}
      >
        <span>{label}</span>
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
