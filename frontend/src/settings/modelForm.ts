import type { ModelPayload, ModelView } from '../api/runTypes'

/** Where a model entry's key comes from: typed inline, or a file in the config folder. */
export type KeySource = 'inline' | 'file'

export interface ModelDraft {
  label: string
  base_url: string
  model: string
  keySource: KeySource
  /**
   * ALWAYS starts empty, including when editing an existing entry: the server
   * never returns a key, in any form. An empty field therefore cannot mean
   * "the key is blank" — it means "leave the stored key alone", and
   * `toModelPayload` encodes that by omitting `api_key` entirely.
   */
  key: string
  keyFile: string
  /** Sampling settings are strings while editing so that "blank" stays
   *  distinguishable from 0 — blank means "let the server decide". */
  temperature: string
  maxTokens: string
}

export const EMPTY_DRAFT: ModelDraft = {
  label: '',
  base_url: '',
  model: '',
  keySource: 'inline',
  key: '',
  keyFile: '',
  temperature: '',
  maxTokens: '',
}

export function draftFromView(view: ModelView): ModelDraft {
  return {
    label: view.label,
    base_url: view.base_url,
    model: view.model,
    keySource: view.key_file ? 'file' : 'inline',
    // Not `view.key`: there is no such field, by design.
    key: '',
    // The file NAME is not a secret — the server returns it in `key_file` —
    // so it round-trips. The key itself never can, which is why `key` above
    // does not.
    keyFile: view.key_file ?? '',
    temperature: String(view.temperature),
    maxTokens: String(view.max_tokens),
  }
}

export function toModelPayload(draft: ModelDraft): ModelPayload {
  const payload: ModelPayload = {
    label: draft.label.trim(),
    base_url: draft.base_url.trim(),
    model: draft.model.trim(),
  }

  // The write-only key rule, in one place:
  //   inline + something typed -> send it (trimmed: a pasted key often drags
  //                               a trailing newline that breaks auth)
  //   inline + nothing typed   -> send NO api_key member at all, so a PATCH
  //                               keeps the key already stored
  //   file                     -> send the file name, which is not a secret
  // Sending `api_key: ''` instead of omitting it would silently destroy a
  // working key every time a user edited a temperature. That is the bug this
  // function exists to make impossible.
  if (draft.keySource === 'inline') {
    const typed = draft.key.trim()
    if (typed) payload.api_key = typed
  } else {
    const file = draft.keyFile.trim()
    if (file) payload.api_key_file = file
  }

  const temperature = Number(draft.temperature.trim())
  if (draft.temperature.trim() !== '' && Number.isFinite(temperature)) {
    payload.temperature = temperature
  }
  const maxTokens = Number(draft.maxTokens.trim())
  if (draft.maxTokens.trim() !== '' && Number.isInteger(maxTokens)) {
    payload.max_tokens = maxTokens
  }
  return payload
}

export function draftProblem(draft: ModelDraft, mode: 'create' | 'edit'): string | null {
  if (!draft.label.trim()) return 'A label is required — agents reference a model by its label.'
  if (!draft.base_url.trim()) return 'A base URL is required (the OpenAI-compatible endpoint root).'
  if (!draft.model.trim()) return 'A model name is required.'
  // Only on create: an edit with a blank key field is the normal case, and it
  // means "keep the stored key".
  if (mode === 'create') {
    const hasKey = draft.keySource === 'inline' ? draft.key.trim() !== '' : draft.keyFile.trim() !== ''
    if (!hasKey) return 'A new model needs a key: paste one, or name a key file in the config folder.'
  }
  if (draft.temperature.trim() !== '' && !Number.isFinite(Number(draft.temperature.trim()))) {
    return 'Temperature must be a number.'
  }
  if (draft.maxTokens.trim() !== '' && !Number.isInteger(Number(draft.maxTokens.trim()))) {
    return 'Max tokens must be a whole number.'
  }
  return null
}
