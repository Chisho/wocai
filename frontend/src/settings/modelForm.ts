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
  /** The model's context window in tokens, as typed. Blank means none: the
   *  backend then uses its flat trigger for masking (Phase 8D, R12). */
  contextWindow: string
  /** The three prices as typed, USD per million tokens (R3). All blank: no
   *  prices; the cost then shows `—`. A blank cached price uses the input price. */
  priceInput: string
  priceCached: string
  priceOutput: string
  /** Send the model's reasoning back in the request (CR-014). */
  sendReasoning: boolean
  /** The reasoning effort as typed: one short lowercase word the provider
   *  knows. Blank means none: nothing is sent. */
  reasoningEffort: string
}

/** The shape the server accepts for a reasoning effort. */
const REASONING_EFFORT_PATTERN = /^[a-z]{1,16}$/

/** The smallest context window the server accepts. */
export const MIN_CONTEXT_WINDOW = 1024

export const EMPTY_DRAFT: ModelDraft = {
  label: '',
  base_url: '',
  model: '',
  keySource: 'inline',
  key: '',
  keyFile: '',
  temperature: '',
  maxTokens: '',
  contextWindow: '',
  priceInput: '',
  priceCached: '',
  priceOutput: '',
  sendReasoning: false,
  reasoningEffort: '',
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
    contextWindow: view.context_window === null ? '' : String(view.context_window),
    priceInput: view.prices ? String(view.prices.input) : '',
    priceCached: view.prices?.cached_input == null ? '' : String(view.prices.cached_input),
    priceOutput: view.prices ? String(view.prices.output) : '',
    sendReasoning: view.send_reasoning,
    reasoningEffort: view.reasoning_effort ?? '',
  }
}

export function toModelPayload(draft: ModelDraft, mode: 'create' | 'edit'): ModelPayload {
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

  // The context window, by the PATCH rule the server applies to it: an
  // absent member keeps the stored value, an explicit null clears it. On an
  // edit the form shows the stored value, so a blank field is a clear. On a
  // create there is nothing to clear, and the member is left out.
  const contextWindow = draft.contextWindow.trim()
  if (contextWindow !== '') payload.context_window = Number(contextWindow)
  else if (mode === 'edit') payload.context_window = null

  // The prices, by the same PATCH rule as the context window: absent keeps,
  // null clears. All three blank on an edit is a clear.
  const prices = pricesOf(draft)
  if (prices) payload.prices = prices
  else if (mode === 'edit') payload.prices = null

  payload.send_reasoning = draft.sendReasoning
  // The effort, by the same PATCH rule: absent keeps, null clears. A blank
  // field on an edit is a clear; on a create the member is left out.
  const effort = draft.reasoningEffort.trim()
  if (effort !== '') payload.reasoning_effort = effort
  else if (mode === 'edit') payload.reasoning_effort = null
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
  const contextWindow = draft.contextWindow.trim()
  if (contextWindow !== '') {
    const value = Number(contextWindow)
    if (!Number.isInteger(value) || value < MIN_CONTEXT_WINDOW) {
      return `Context window must be a whole number, at least ${MIN_CONTEXT_WINDOW}, or blank.`
    }
  }
  const fields = [
    ['input price', draft.priceInput],
    ['cached input price', draft.priceCached],
    ['output price', draft.priceOutput],
  ] as const
  const typed = fields.map(([, text]) => parsePrice(text))
  const bad = typed.findIndex((price) => Number.isNaN(price))
  if (bad !== -1) {
    const [name, text] = fields[bad]
    return `The ${name} must be a number of 0 or more, or blank. You typed "${text.trim()}".`
  }
  const [input, cached, output] = typed
  if ((input === null) !== (output === null) || (cached !== null && input === null)) {
    return 'Give the input and the output price, or leave all three prices blank.'
  }
  const effort = draft.reasoningEffort.trim()
  if (effort !== '' && !REASONING_EFFORT_PATTERN.test(effort)) {
    return 'Reasoning effort must be one word of 1 to 16 lowercase letters, or blank.'
  }
  return null
}

/** A typed price: null when blank, NaN when it is not a number of 0 or more. */
function parsePrice(text: string): number | null {
  const trimmed = text.trim()
  if (trimmed === '') return null
  const value = Number(trimmed)
  return Number.isFinite(value) && value >= 0 ? value : Number.NaN
}

/** The prices to send, or null when all three fields are blank. Call it only
 *  on a draft `draftProblem` accepts. */
function pricesOf(draft: ModelDraft): NonNullable<ModelPayload['prices']> | null {
  const input = parsePrice(draft.priceInput)
  const output = parsePrice(draft.priceOutput)
  if (input === null || output === null) return null
  return { input, cached_input: parsePrice(draft.priceCached), output }
}

/** The host of a base URL (`api.z.ai`): where a model is served (R20). The
 *  text itself when it is not a URL. */
export function hostOf(baseUrl: string): string {
  try {
    return new URL(baseUrl).host
  } catch {
    return baseUrl
  }
}
