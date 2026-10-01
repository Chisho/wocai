import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef } from 'react'
import {
  DockviewDefaultTab,
  DockviewReact,
  type DockviewApi,
  type DockviewIDisposable,
  type DockviewReadyEvent,
  type DockviewTheme,
  type IDockviewPanelHeaderProps,
  type IDockviewPanelProps,
} from 'dockview-react'
import 'dockview-react/dist/styles/dockview.css'

import { AssistantPanel } from '../assistant/AssistantPanel'
import { Canvas } from '../canvas/Canvas'
import { Palette } from '../canvas/Palette'
import { EnvironmentPanel } from '../environment/EnvironmentPanel'
import { UnplacedTray } from '../canvas/UnplacedTray'
import { HistoryPanel } from '../history/HistoryPanel'
import { Inspector } from '../inspector/Inspector'
import { RunMonitor } from '../runs/RunMonitor'
import type { SectionId } from '../settings/SettingsSheet'
import { useShellStore } from '../store/shellStore'
import {
  CANVAS_PANEL_ID,
  canvasMinimumWidth,
  clearLayout,
  DEFAULT_PLACEMENTS,
  defaultRowWidths,
  loadLayout,
  missingPanelIds,
  resolvePosition,
  saveLayout,
  type DefaultPlacement,
  type PanelId,
} from './layout.ts'

export interface LayoutHandle {
  /** Reopens a closed panel in its default position, or focuses it if it is
   *  already open (the View menu, D7). */
  openPanel: (id: PanelId) => void
}

interface LayoutProps {
  projectId: string
  onOpenSettings: (section?: SectionId) => void
}

const SAVE_DEBOUNCE_MS = 500

/** The shell's dockview theme (Phase 9): dockview's light theme supplies the
 *  values that are not colours; `.shell .wocai-dock` in app.css sets every
 *  colour from a token, so the shell follows the user's appearance. `gap`
 *  is `--space-2` (4 px), the space between panel cards (Workspace.md). */
const DOCK_THEME: DockviewTheme = { name: 'wocai', className: 'dockview-theme-light wocai-dock', gap: 4 }

/** The canvas's own tab: no close affordance (SPEC §4 — the canvas is fixed
 *  at the centre of the shell, unlike every other panel). */
function LockedTab(props: IDockviewPanelHeaderProps) {
  return <DockviewDefaultTab {...props} hideClose />
}

const TAB_COMPONENTS = { locked: LockedTab }

/**
 * Adds one placement to the shell, docked wherever `resolvePosition` says
 * given what already exists. Shared by the from-scratch default layout and
 * the View menu's "reopen a closed panel".
 *
 * `inactive` matters only for a `group` placement: dockview makes a newly
 * added panel its group's active (visible) tab by default, so joining
 * `environment`, `unplaced` and `history` onto `runs` without it would leave Runs — the one
 * a user most wants to see first — hidden behind whichever joined last.
 */
function addPlacement(
  api: DockviewApi,
  placement: DefaultPlacement,
  present: ReadonlySet<string>,
  inactive = false,
): void {
  api.addPanel({
    id: placement.id,
    component: placement.id,
    title: placement.title,
    position: resolvePosition(placement, present),
    inactive,
    ...(placement.kind === 'split'
      ? {
          initialWidth: placement.initialWidth,
          initialHeight: placement.initialHeight,
          minimumWidth: placement.minimumWidth,
          minimumHeight: placement.minimumHeight,
        }
      : {}),
  })
}

/**
 * The per-panel floors (TASK-059 fix round 1), the canvas's own included
 * (Phase 7) — which depends on the shell's width, so this runs again on
 * every resize of the shell and after a panel is reopened; true when the
 * canvas's floor changed (dockview applies a new floor only at its next
 * layout). Set on whichever group holds each panel now — after a restored layout as much as after the default one,
 * since a group's constraints are not part of what `toJSON` saves.
 */
function applyConstraints(api: DockviewApi, shellWidth = api.width): boolean {
  const present = new Set(api.panels.map((panel) => panel.id))
  const canvasGroup = api.getPanel(CANVAS_PANEL_ID)?.group
  const floor = canvasMinimumWidth(shellWidth, present)
  const floorChanged = canvasGroup !== undefined && canvasGroup.minimumWidth !== floor
  canvasGroup?.api.setConstraints({ minimumWidth: floor })
  for (const placement of DEFAULT_PLACEMENTS) {
    if (placement.kind !== 'split') continue
    const panel = api.getPanel(placement.id)
    if (!panel) continue
    panel.group.api.setConstraints({
      minimumWidth: placement.minimumWidth,
      minimumHeight: placement.minimumHeight,
    })
  }
  return floorChanged
}

/**
 * The default proportions, applied once every default panel is in:
 * `initialWidth`/`initialHeight` alone are only hints — the Assistant, split
 * off the inspector after it, used to leave the inspector ~100 px wide.
 * Dockview resizes a group against its right-hand neighbour, so the row is
 * sized left to right, the canvas included (it gets what the side panels do
 * not take), and the last side panel ends up with its own width.
 */
function applyDefaultSizes(api: DockviewApi): void {
  for (const { id, width } of defaultRowWidths(api.width)) api.getPanel(id)?.group.api.setSize({ width })
  for (const placement of DEFAULT_PLACEMENTS) {
    if (placement.kind !== 'split' || placement.initialHeight === undefined) continue
    api.getPanel(placement.id)?.group.api.setSize({ height: placement.initialHeight })
  }
}

/** The shell's default arrangement, built fresh: the canvas first (every
 *  other placement may dock relative to it), then each of `DEFAULT_PLACEMENTS`
 *  in order — `runs` first among the bottom group's four, so it is the one
 *  left showing. */
function addDefaultPanels(api: DockviewApi): void {
  api.addPanel({ id: CANVAS_PANEL_ID, component: CANVAS_PANEL_ID, title: 'Canvas', tabComponent: 'locked' })
  const present = new Set<string>([CANVAS_PANEL_ID])
  for (const placement of DEFAULT_PLACEMENTS) {
    addPlacement(api, placement, present, placement.kind === 'group')
    present.add(placement.id)
  }
  applyDefaultSizes(api)
}

/**
 * The dockview shell (SPEC §4, D7): the canvas is the fixed centre panel —
 * not closable, and not draggable out of its own group — while every other
 * panel is resizable, movable and closable, and the layout persists in
 * `localStorage` (`shell/layout.ts`) across a reload.
 *
 * A React component is registered once per panel id and reads `projectId`/
 * `onOpenSettings` from this closure; dockview itself never sees those
 * values; it only ever knows the fixed set of `component` ids passed to
 * `addPanel`.
 */
export const Layout = forwardRef<LayoutHandle, LayoutProps>(function Layout(
  { projectId, onOpenSettings },
  ref,
) {
  const apiRef = useRef<DockviewApi | null>(null)
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const disposables = useRef<DockviewIDisposable[]>([])
  const shellRef = useRef<HTMLDivElement>(null)

  // The canvas's floor depends on the shell's width (`canvasMinimumWidth`):
  // set again whenever the shell is resized — a narrowed browser window must
  // not leave a 480 px floor that pushes the Assistant off the edge.
  useEffect(() => {
    const shell = shellRef.current
    if (!shell) return
    const observer = new ResizeObserver((entries) => {
      const api = apiRef.current
      const box = entries[0]?.contentRect
      if (!api || !box) return
      // The observed size, not `api.width`: dockview may not have taken the
      // new size yet. A changed floor is laid out at once, forced — dockview
      // skips a layout to a size it already has.
      if (applyConstraints(api, box.width)) api.layout(box.width, box.height, true)
    })
    observer.observe(shell)
    return () => observer.disconnect()
  }, [])

  const components = useMemo<Record<string, React.FunctionComponent<IDockviewPanelProps>>>(
    () => ({
      [CANVAS_PANEL_ID]: () => <Canvas projectId={projectId} />,
      palette: () => <Palette />,
      inspector: () => <Inspector projectId={projectId} onOpenSettings={onOpenSettings} />,
      assistant: () => <AssistantPanel projectId={projectId} onOpenSettings={onOpenSettings} />,
      runs: () => <RunMonitor projectId={projectId} />,
      environment: () => <EnvironmentPanel projectId={projectId} />,
      unplaced: () => <UnplacedTray />,
      history: () => <HistoryPanel />,
    }),
    [projectId, onOpenSettings],
  )

  const openPanel = useCallback((id: PanelId, options?: { inactive?: boolean }) => {
    const api = apiRef.current
    if (!api) return
    const existing = api.getPanel(id)
    if (existing) {
      existing.api.setActive()
      return
    }
    const placement: DefaultPlacement | undefined = DEFAULT_PLACEMENTS.find((p) => p.id === id)
    if (!placement) return
    const present = new Set(api.panels.map((p) => p.id))
    addPlacement(api, placement, present, options?.inactive ?? false)
    applyConstraints(api)
  }, [])

  useImperativeHandle(ref, () => ({ openPanel }), [openPanel])

  // The same opener for the components the shell does not render directly
  // (a canvas node, a file window, the Run dialog): `shellStore`.
  const setOpener = useShellStore((s) => s.setOpener)
  useEffect(() => {
    setOpener((id) => openPanel(id))
    return () => setOpener(null)
  }, [openPanel, setOpener])

  const scheduleSave = useCallback(() => {
    if (saveTimer.current) clearTimeout(saveTimer.current)
    saveTimer.current = setTimeout(() => {
      const api = apiRef.current
      if (api) saveLayout(api.toJSON())
    }, SAVE_DEBOUNCE_MS)
  }, [])

  const onReady = useCallback(
    (event: DockviewReadyEvent) => {
      const api = event.api
      apiRef.current = api

      const restored = loadLayout()
      if (restored) {
        try {
          api.fromJSON(restored)
          // A layout saved by an older build of this app can predate a panel
          // this build added — give each one its default spot instead of it
          // silently never showing again (D7: "unknown/missing panels are
          // handled"). `inactive`: this runs on load, not a user's click, so
          // it must not steal focus from whatever tab the restored layout
          // had active.
          for (const id of missingPanelIds(restored)) openPanel(id, { inactive: true })
        } catch {
          // An incompatible or corrupt layout (D7): start clean rather than
          // leave the shell in whatever partial state `fromJSON` reached.
          api.clear()
          addDefaultPanels(api)
        }
      } else {
        addDefaultPanels(api)
      }

      // Defensive fallback (fix round 1, Critical): `isCompatibleLayout`
      // already refuses a layout that never named the canvas panel before
      // it reaches `fromJSON`, but this is the second gate regardless of
      // why the canvas might still be missing here — a shell with no
      // canvas and no way to get one back from the UI is worse than
      // discarding whatever the restored layout was. Clears the stored
      // value too, so a layout that keeps reaching this branch does not
      // keep reproducing the same broken shell on every reload.
      if (!api.getPanel(CANVAS_PANEL_ID)) {
        api.clear()
        clearLayout()
        addDefaultPanels(api)
      }

      // The canvas stays exclusively the centre: nothing else may dock into
      // its group, and dragging its own tab is refused outright (SPEC §4 —
      // "locked ... not movable out of the center").
      applyConstraints(api)

      const canvasPanel = api.getPanel(CANVAS_PANEL_ID)
      if (canvasPanel) canvasPanel.group.locked = 'no-drop-target'
      const dragGuard = api.onWillDragPanel((dragEvent) => {
        if (dragEvent.panel.id === CANVAS_PANEL_ID) dragEvent.nativeEvent.preventDefault()
      })
      const layoutSub = api.onDidLayoutChange(scheduleSave)
      disposables.current.push(dragGuard, layoutSub)
    },
    [openPanel, scheduleSave],
  )

  useEffect(
    () => () => {
      if (saveTimer.current) clearTimeout(saveTimer.current)
      for (const disposable of disposables.current) disposable.dispose()
      disposables.current = []
    },
    [],
  )

  return (
    <div className="shell" ref={shellRef}>
      <DockviewReact className="shell-dockview" components={components} tabComponents={TAB_COMPONENTS} theme={DOCK_THEME} onReady={onReady} />
    </div>
  )
})
