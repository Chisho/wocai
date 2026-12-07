import { useCallback, useEffect, useRef, useState } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { CopilotLoginState } from '../api/runTypes'
import { useToastStore } from '../store/toastStore'

/** How often the panel reads the state while the sign-in waits (SPEC §8). */
export const LOGIN_POLL_MS = 2000

export const SIGN_IN_HINT =
  'On the sign-in page, type your full username. A managed account has a short code at its end, for example name_VNE. Then enter the code.'

export const KEEP_CODE_PRIVATE = 'Do not show this code to another person.'

/** What the panel knows: nothing yet, a state of the server, or a request
 *  that failed. `busy` is a start or a cancel that has not answered. */
type Known = { state: CopilotLoginState | null; busy: boolean; problem: string | null }

/** The account line (SPEC §8): the stored account, or none. For
 *  `signed_in` with an account it is the end of the sign-in. */
function accountLine(state: CopilotLoginState): string {
  if (state.status === 'signed_in' && state.account) {
    return `Signed in as ${state.account}. Make sure that this is your account.`
  }
  return state.account ? `Signed in as ${state.account}` : 'Not signed in'
}

/** The message of the server that the panel shows as a problem: a failure,
 *  or a `signed_in` with no stored account. */
function problemOf(state: CopilotLoginState | null): string | null {
  if (!state?.message) return null
  if (state.status === 'failed') return state.message
  if (state.status === 'signed_in' && !state.account) return state.message
  return null
}

/**
 * The sign-in to Copilot (SPEC §8, "The sign-in to Copilot"), in Settings →
 * Copilot and on the Copilot check page. "Sign in to Copilot" starts
 * Copilot's own `copilot login --device-code` on the server; the panel shows
 * the code and the link that Copilot printed, and reads the state every
 * 2 s while it waits. Only the answer of the newest request changes the
 * panel. The user types the username and the code in the browser: Wocai
 * never does. `onSignedIn` runs when a sign-in ends with `signed_in` (the
 * caller runs the check again).
 */
export function CopilotSignIn({ onSignedIn }: { onSignedIn?: () => void }) {
  const pushToast = useToastStore((s) => s.push)
  const [known, setKnown] = useState<Known>({ state: null, busy: false, problem: null })
  // The answer of a request that comes after the panel has gone changes nothing.
  const mounted = useRef(true)
  // The number of the newest request: an older answer changes nothing.
  const latest = useRef(0)
  const signedInRef = useRef(onSignedIn)
  useEffect(() => {
    signedInRef.current = onSignedIn
  }, [onSignedIn])
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  /** Send one request; its answer counts only while it is the newest. */
  const send = useCallback((call: () => Promise<CopilotLoginState>, previous: CopilotLoginState | null) => {
    const id = ++latest.current
    call().then(
      (next) => {
        if (!mounted.current || id !== latest.current) return
        setKnown({ state: next, busy: false, problem: null })
        if (next.status === 'signed_in' && previous?.status === 'waiting') signedInRef.current?.()
      },
      (failure: unknown) => {
        if (!mounted.current || id !== latest.current) return
        setKnown((k) => ({ ...k, busy: false, problem: errorMessage(failure) }))
      },
    )
  }, [])

  useEffect(() => {
    send(api.getCopilotLogin, null)
  }, [send])

  // Read the state every 2 s, only while the sign-in waits and no start or
  // Cancel is open. Each answer (a new `known`) starts the next timer: one
  // read at a time, 2 s apart.
  const state = known.state
  const waiting = state?.status === 'waiting'
  useEffect(() => {
    if (!waiting || known.busy) return
    const timer = window.setTimeout(() => send(api.getCopilotLogin, known.state), LOGIN_POLL_MS)
    return () => window.clearTimeout(timer)
  }, [waiting, known, send])

  const start = () => {
    setKnown((k) => ({ ...k, busy: true, problem: null }))
    // The POST answers when Copilot showed the code. A sign-in that ends at
    // once (a failure) is no `signed_in` of this click.
    send(api.startCopilotLogin, null)
  }

  const cancel = () => {
    setKnown((k) => ({ ...k, busy: true }))
    send(api.cancelCopilotLogin, null)
  }

  const copy = (code: string) => {
    if (!navigator.clipboard) {
      pushToast({ kind: 'error', message: 'The browser does not let Wocai copy here.' })
      return
    }
    navigator.clipboard.writeText(code).then(
      () => pushToast({ kind: 'info', message: 'Copied the code.' }),
      () => pushToast({ kind: 'error', message: 'The browser did not let Wocai copy the code.' }),
    )
  }

  const problem = problemOf(state)
  const done = state?.status === 'signed_in' && Boolean(state.account)
  return (
    <div className="copilot-signin" data-testid="copilot-signin">
      {state && <p className={`copilot-signin-account${done ? ' done' : ''}`}>{accountLine(state)}</p>}
      {waiting ? (
        <>
          {state.code && (
            <div className="copilot-signin-code-row">
              <code className="copilot-signin-code" aria-label="The sign-in code">
                {state.code}
              </code>
              <button type="button" className="wc-btn" onClick={() => copy(state.code as string)}>
                Copy code
              </button>
            </div>
          )}
          {state.url && (
            <p className="copilot-signin-page">
              <a className="copilot-signin-link" href={state.url} target="_blank" rel="noopener noreferrer">
                Open the sign-in page
              </a>
              <span className="copilot-signin-url">{state.url}</span>
            </p>
          )}
          <p className="copilot-signin-hint">{SIGN_IN_HINT}</p>
          <p className="copilot-signin-hint">{KEEP_CODE_PRIVATE}</p>
          <p className="copilot-signin-wait">Waiting for you to finish in the browser…</p>
          <div className="copilot-signin-actions">
            <button type="button" className="wc-btn" disabled={known.busy} onClick={cancel}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <>
          {problem && (
            <p className="copilot-signin-problem" role="alert">
              {problem}
            </p>
          )}
          {/* The button comes with the first state: its label follows the
              stored account. */}
          {(state || known.problem) && (
            <div className="copilot-signin-actions">
              <button type="button" className="wc-btn primary" disabled={known.busy} onClick={start}>
                {state?.account ? 'Sign in again' : 'Sign in to Copilot'}
              </button>
              {known.busy && <span className="copilot-signin-wait">Starting the sign-in…</span>}
            </div>
          )}
        </>
      )}
      {known.problem && (
        <p className="copilot-signin-problem" role="alert">
          Wocai could not reach the sign-in: {known.problem}
        </p>
      )}
    </div>
  )
}
