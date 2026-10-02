import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { X } from 'lucide-react'

import { api } from '../api/client'
import type { SectionId } from '../settings/SettingsSheet'
import { liveTurn, orderedTurns, useAssistantStore } from '../store/assistantStore'
import { useToastStore } from '../store/toastStore'
import { useUserStore } from '../store/userStore'
import { Composer } from './Composer'
import { Greeting } from './Greeting'
import { MemoryDrawer } from './MemoryDrawer'
import { isNearTop, isPinnedToBottom, scrollTopAfterPrepend } from './scroll'
import { TurnItem } from './TurnItem'

/**
 * The chat beside the canvas (SPEC §6, §4). Reads `assistant.changed` state
 * out of the store; sends through the same routes anything else would.
 * Canvas changes the Assistant makes arrive through `canvas.changed` like
 * any other mutation — this component never touches the canvas store.
 *
 * Docked, resized and closed by the shell (`shell/Layout.tsx`, D7) like
 * every other panel — this component no longer tracks its own position.
 */
export function AssistantPanel({ projectId, onOpenSettings }: {
  projectId: string
  onOpenSettings: (section?: SectionId) => void
}) {
  const turns = useAssistantStore((s) => s.turns)
  const hasMore = useAssistantStore((s) => s.hasMore)
  const loadOlder = useAssistantStore((s) => s.loadOlder)
  const upsertTurn = useAssistantStore((s) => s.upsertTurn)
  const modelConfigured = useUserStore((s) => s.settings?.assistant_model != null)
  const pushToast = useToastStore((s) => s.push)
  const [memoryOpen, setMemoryOpen] = useState(false)
  const [loadingOlder, setLoadingOlder] = useState(false)

  const ordered = useMemo(() => orderedTurns(turns), [turns])
  const live = liveTurn(turns)

  // Pin-to-bottom (D10): a ref, not state — every incoming frame while a
  // turn runs would otherwise re-render the panel just to track this. Starts
  // pinned, matching a list that opens already scrolled to its newest turn.
  const listRef = useRef<HTMLOListElement | null>(null)
  const pinnedRef = useRef(true)
  // Non-null exactly while an older-page fetch is in flight: the scrollHeight
  // captured just before it, so the layout effect below can shift scrollTop
  // by exactly what the prepend added instead of auto-scrolling to it.
  const prependAnchorRef = useRef<number | null>(null)
  // Whether the list currently has anything to scroll — when it does not,
  // scrolling to the top can never fire, so "Load older" needs a button
  // instead (carried from TASK-050's review).
  const [overflowing, setOverflowing] = useState(false)

  useLayoutEffect(() => {
    const el = listRef.current
    if (!el) return
    setOverflowing(el.scrollHeight > el.clientHeight)
    if (prependAnchorRef.current !== null) {
      el.scrollTop = scrollTopAfterPrepend(el.scrollTop, prependAnchorRef.current, el.scrollHeight)
      prependAnchorRef.current = null
      return
    }
    if (pinnedRef.current) el.scrollTop = el.scrollHeight
  }, [ordered])

  const fetchOlder = () => {
    if (loadingOlder || !hasMore || ordered.length === 0) return
    setLoadingOlder(true)
    prependAnchorRef.current = listRef.current?.scrollHeight ?? null
    api
      .listTurns(projectId, ordered[0].turn_id)
      .then((page) => loadOlder(page.turns, page.has_more))
      .catch(() => {
        // Leaves hasMore as it was; trying again retries.
        prependAnchorRef.current = null
      })
      .finally(() => setLoadingOlder(false))
  }

  const onScroll = () => {
    const el = listRef.current
    if (!el) return
    pinnedRef.current = isPinnedToBottom(el.scrollTop, el.scrollHeight, el.clientHeight)
    if (isNearTop(el.scrollTop)) fetchOlder()
  }

  const send = (text: string, attachments: string[]) =>
    api
      .startTurn(projectId, text, attachments)
      .then((turn) => {
        upsertTurn(turn)
      })
      .catch((failure: Error) => {
        pushToast({ kind: 'error', message: failure.message })
        throw failure
      })
  const cancel = () => {
    if (!live) return
    api
      .cancelTurn(projectId, live.turn_id)
      .then(upsertTurn)
      .catch((failure: Error) => pushToast({ kind: 'error', message: failure.message }))
  }

  return (
    <section className="assistant" aria-label="Assistant" data-assistant-panel>
      {memoryOpen && (
        <div className="assistant-memory">
          <div className="assistant-memory-head">
            <span>Memory</span>
            <button
              type="button"
              className="wc-icon-btn"
              aria-label="Close the memory"
              title="Close the memory"
              onClick={() => setMemoryOpen(false)}
            >
              <X className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            </button>
          </div>
          <MemoryDrawer projectId={projectId} />
        </div>
      )}
      {ordered.length === 0 ? (
        <Greeting modelConfigured={modelConfigured} onOpenSettings={onOpenSettings} />
      ) : (
        <>
          {/* Scrolling to the top loads an older page, but a list too short
              to scroll can never reach it — this button is the only way in
              then (carried from TASK-050's review). */}
          {hasMore && !overflowing && (
            <button type="button" className="assistant-load-older" disabled={loadingOlder} onClick={fetchOlder}>
              {loadingOlder ? 'Loading…' : 'Load older'}
            </button>
          )}
          <ol className="assistant-turns" ref={listRef} onScroll={onScroll}>
            {ordered.map((turn) => <TurnItem key={turn.turn_id} turn={turn} projectId={projectId} />)}
          </ol>
        </>
      )}
      <Composer
        projectId={projectId}
        canSend={modelConfigured}
        busy={live !== undefined}
        onSend={send}
        onCancel={cancel}
        onOpenMemory={() => setMemoryOpen(true)}
        onManageModels={() => onOpenSettings('models')}
      />
    </section>
  )
}
