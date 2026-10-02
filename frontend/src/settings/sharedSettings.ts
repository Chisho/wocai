import { useEffect, useState } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { AppSettings } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { maskingDraftFrom, maskingProblem, toMasking, type MaskingDraft } from './masking'

/** The shared settings as the three sections edit them: one draft of
 *  `config/app.json`, the Masking block as strings (`masking.ts`). */
export interface SharedSettings {
  draft: AppSettings | null
  setDraft: (next: AppSettings) => void
  masking: MaskingDraft | null
  setMasking: (next: MaskingDraft) => void
  /** Why the Masking block cannot be saved, or null. */
  problem: string | null
  dirty: boolean
  save: () => Promise<void>
}

/**
 * The shared settings (Run defaults, Masking, History caps — one document
 * for every user, R18), loaded once when the sheet opens and edited as one
 * draft, so a change in one section survives a visit to another. The PUT
 * replaces the whole document; the copies after a save come from the
 * server's answer, which is authoritative.
 */
export function useSharedSettings(): SharedSettings {
  const [saved, setSaved] = useState<AppSettings | null>(null)
  const [draft, setDraft] = useState<AppSettings | null>(null)
  const [masking, setMasking] = useState<MaskingDraft | null>(null)
  const pushToast = useToastStore((s) => s.push)

  useEffect(() => {
    api.getAppSettings().then(
      (settings) => {
        setSaved(settings)
        setDraft(settings)
        setMasking(maskingDraftFrom(settings.defaults.masking))
      },
      (failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }),
    )
  }, [pushToast])

  const problem = masking ? maskingProblem(masking) : null
  const toSave =
    draft && masking && problem === null
      ? { ...draft, defaults: { ...draft.defaults, masking: toMasking(masking) } }
      : draft
  const dirty =
    saved !== null && toSave !== null && (problem !== null || JSON.stringify(saved) !== JSON.stringify(toSave))

  const save = async () => {
    if (!toSave || problem !== null) return
    try {
      const result = await api.saveAppSettings(toSave)
      setSaved(result)
      setDraft(result)
      setMasking(maskingDraftFrom(result.defaults.masking))
      useAppStore.getState().setSettings(result)
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  return { draft, setDraft, masking, setMasking, problem, dirty, save }
}
