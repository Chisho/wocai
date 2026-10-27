import { useEffect, useState } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { AppSettings, Defaults } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { railsDraftFrom, railsProblem, toRails, type RailsDraft } from './rails'

/** The most characters a Copilot model name can have
 *  (`COPILOT_MODEL_MAX_CHARS` in `store/config.py`). */
export const COPILOT_MODEL_MAX_CHARS = 100

type CopilotTextKey = 'copilot_path' | 'agent_model' | 'assistant_model'

/** The three text fields of the Copilot section while they are edited. A
 *  blank field is null on the server: `copilot` on the PATH, or the default
 *  model of Copilot. */
export type CopilotDraft = Record<CopilotTextKey, string>

const MODEL_LABELS: Readonly<Record<'agent_model' | 'assistant_model', string>> = {
  agent_model: 'Model for agents',
  assistant_model: 'Model for the Assistant',
}

export function copilotDraftFrom(defaults: Defaults): CopilotDraft {
  return {
    copilot_path: defaults.copilot_path ?? '',
    agent_model: defaults.agent_model ?? '',
    assistant_model: defaults.assistant_model ?? '',
  }
}

/** The first model name the server would refuse, named, or null. */
export function copilotProblem(draft: CopilotDraft): string | null {
  for (const key of ['agent_model', 'assistant_model'] as const) {
    if (draft[key].trim().length > COPILOT_MODEL_MAX_CHARS) {
      return `"${MODEL_LABELS[key]}" can have at most ${COPILOT_MODEL_MAX_CHARS} characters.`
    }
  }
  return null
}

/** The draft as the server stores it: trimmed, and null when blank. */
export function toCopilot(draft: CopilotDraft): Pick<Defaults, CopilotTextKey> {
  const value = (text: string) => (text.trim() === '' ? null : text.trim())
  return {
    copilot_path: value(draft.copilot_path),
    agent_model: value(draft.agent_model),
    assistant_model: value(draft.assistant_model),
  }
}

/** The shared settings as the three sections edit them: one draft of
 *  `config/app.json`, with the rails and the Copilot text fields as strings
 *  (`rails.ts`, above), so a blank number field is never a number. */
export interface SharedSettings {
  /** The rails of Copilot, Scripts and History; null while the settings load. */
  rails: RailsDraft | null
  setRails: (next: RailsDraft) => void
  copilot: CopilotDraft | null
  setCopilot: (next: CopilotDraft) => void
  /** Why the draft cannot be saved (the first field the server would
   *  refuse, named), or null. */
  problem: string | null
  dirty: boolean
  save: () => Promise<void>
}

/**
 * The shared settings (Copilot, Scripts, History caps — one document for
 * every project, R18), loaded once when the sheet opens and edited as one
 * draft, so a change in one section survives a visit to another. The PUT
 * replaces the whole document; the copies after a save come from the
 * server's answer, which is authoritative.
 */
export function useSharedSettings(): SharedSettings {
  const [saved, setSaved] = useState<AppSettings | null>(null)
  const [rails, setRails] = useState<RailsDraft | null>(null)
  const [copilot, setCopilot] = useState<CopilotDraft | null>(null)
  const pushToast = useToastStore((s) => s.push)

  useEffect(() => {
    api.getAppSettings().then(
      (settings) => {
        setSaved(settings)
        setRails(railsDraftFrom(settings.defaults))
        setCopilot(copilotDraftFrom(settings.defaults))
      },
      (failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }),
    )
  }, [pushToast])

  const problem = rails && copilot ? (railsProblem(rails) ?? copilotProblem(copilot)) : null
  const toSave =
    saved && rails && copilot && problem === null
      ? { ...saved, defaults: { ...saved.defaults, ...toRails(rails), ...toCopilot(copilot) } }
      : null
  const dirty =
    saved !== null && (problem !== null || (toSave !== null && JSON.stringify(saved) !== JSON.stringify(toSave)))

  const save = async () => {
    if (!toSave) return
    try {
      const result = await api.saveAppSettings(toSave)
      setSaved(result)
      setRails(railsDraftFrom(result.defaults))
      setCopilot(copilotDraftFrom(result.defaults))
      useAppStore.getState().setSettings(result)
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  return { rails, setRails, copilot, setCopilot, problem, dirty, save }
}
