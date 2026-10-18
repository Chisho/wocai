import { useEffect, useState } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { AppSettings } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { compactionDraftFrom, compactionProblem, toCompaction, type CompactionDraft } from './compaction'
import { maskingDraftFrom, maskingProblem, toMasking, type MaskingDraft } from './masking'
import { railsDraftFrom, railsProblem, toRails, type RailsDraft } from './rails'

/** The shared settings as the three sections edit them: one draft of
 *  `config/app.json`, with the rails and the Masking and Compaction blocks
 *  as strings (`rails.ts`, `masking.ts`, `compaction.ts`), so a blank field
 *  is never a number. */
export interface SharedSettings {
  /** The rails of Run defaults and History; null while the settings load. */
  rails: RailsDraft | null
  setRails: (next: RailsDraft) => void
  masking: MaskingDraft | null
  setMasking: (next: MaskingDraft) => void
  compaction: CompactionDraft | null
  setCompaction: (next: CompactionDraft) => void
  /** Why the draft cannot be saved (the first field the server would
   *  refuse, named), or null. */
  problem: string | null
  dirty: boolean
  save: () => Promise<void>
}

/**
 * The shared settings (Run defaults, Masking, History caps — one document
 * for every project, R18), loaded once when the sheet opens and edited as one
 * draft, so a change in one section survives a visit to another. The PUT
 * replaces the whole document; the copies after a save come from the
 * server's answer, which is authoritative.
 */
export function useSharedSettings(): SharedSettings {
  const [saved, setSaved] = useState<AppSettings | null>(null)
  const [rails, setRails] = useState<RailsDraft | null>(null)
  const [masking, setMasking] = useState<MaskingDraft | null>(null)
  const [compaction, setCompaction] = useState<CompactionDraft | null>(null)
  const pushToast = useToastStore((s) => s.push)

  useEffect(() => {
    api.getAppSettings().then(
      (settings) => {
        setSaved(settings)
        setRails(railsDraftFrom(settings.defaults))
        setMasking(maskingDraftFrom(settings.defaults.masking))
        setCompaction(compactionDraftFrom(settings.defaults.compaction))
      },
      (failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }),
    )
  }, [pushToast])

  const problem =
    rails && masking && compaction
      ? (railsProblem(rails) ?? maskingProblem(masking) ?? compactionProblem(compaction, masking.triggerRatio))
      : null
  const toSave =
    saved && rails && masking && compaction && problem === null
      ? {
          ...saved,
          defaults: {
            ...saved.defaults,
            ...toRails(rails),
            masking: toMasking(masking),
            compaction: toCompaction(compaction),
          },
        }
      : null
  const dirty =
    saved !== null && (problem !== null || (toSave !== null && JSON.stringify(saved) !== JSON.stringify(toSave)))

  const save = async () => {
    if (!toSave) return
    try {
      const result = await api.saveAppSettings(toSave)
      setSaved(result)
      setRails(railsDraftFrom(result.defaults))
      setMasking(maskingDraftFrom(result.defaults.masking))
      setCompaction(compactionDraftFrom(result.defaults.compaction))
      useAppStore.getState().setSettings(result)
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  return { rails, setRails, masking, setMasking, compaction, setCompaction, problem, dirty, save }
}
