import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react'
import { DockviewReact, type DockviewApi, type DockviewTheme, type IDockviewPanelProps } from 'dockview-react'
import 'dockview-react/dist/styles/dockview.css'

import { AssistantPanel } from '../assistant/AssistantPanel'
import { Canvas } from '../canvas/Canvas'
// Explicit extension: `canvas/` holds `Palette.tsx` (the panel) and `palette.ts`
// (the logic both modes share), names that differ only in casing.
import { Palette } from '../canvas/Palette.tsx'
import { Console } from '../console/Console'
import { EnvironmentPanel } from '../environment/EnvironmentPanel'
import { FileManager } from '../files/FileManager'
import { HistoryPanel } from '../history/HistoryPanel'
import { Inspector } from '../inspector/Inspector'
import { RunsPanel } from '../runs/RunsPanel'
import type { SectionId } from '../settings/SettingsSheet'
import { useShellStore } from '../store/shellStore'
import { addPlacement, applyConstraints, closePalette, presentIds } from './dockLayout'
import { CANVAS_PANEL_ID, PALETTE_PLACEMENT, placementOf, type PanelId } from './layout.ts'
import { PanelTab } from './PanelTabs'
import { useLayoutPersistence } from './useLayoutPersistence'

export interface LayoutHandle {
  /** Opens a panel in its default place, or brings it to the front. The
   *  Palette: expands it. */
  openPanel: (id: PanelId) => void
  /** The View menu: closes an open panel, opens a closed one. The Palette:
   *  switches between the panel and the capsule. */
  togglePanel: (id: PanelId) => void
  /** Open now; for the Palette, expanded now. */
  isOpen: (id: PanelId) => boolean
  /** "Reset layout": forgets the saved layout and opens the default. */
  resetLayout: () => Promise<void>
}

interface LayoutProps {
  projectId: string
  onOpenSettings: (section?: SectionId) => void
}

/** The shell's dockview theme (Phase 9): dockview's light theme supplies the
 *  values that are not colours; `.shell .wocai-dock` in app.css sets every
 *  colour from a token, so the shell follows the user's appearance. `gap`
 *  is `--space-2` (4 px), the space between panel cards (Workspace.md). */
const DOCK_THEME: DockviewTheme = { name: 'wocai', className: 'dockview-theme-light wocai-dock', gap: 4 }

/**
 * The dockview shell (SPEC §4): the canvas is the fixed centre card; every
 * other panel can be resized, moved and closed; the layout is kept per user
 * and project on the server (`useLayoutPersistence`). A component is
 * registered once for each panel id and reads `projectId`/`onOpenSettings`
 * from this closure.
 */
export const Layout = forwardRef<LayoutHandle, LayoutProps>(function Layout({ projectId, onOpenSettings }, ref) {
  const [dock, setDock] = useState<DockviewApi | null>(null)
  const shellRef = useRef<HTMLDivElement>(null)
  const { ready, reset } = useLayoutPersistence(projectId, dock)
  const paletteMode = useShellStore((s) => s.paletteMode)
  const setPaletteMode = useShellStore((s) => s.setPaletteMode)
  const setOpener = useShellStore((s) => s.setOpener)

  // The canvas's floor depends on the shell's width (`canvasMinimumWidth`):
  // set again whenever the shell is resized.
  useEffect(() => {
    const shell = shellRef.current
    if (!shell || !dock) return
    const observer = new ResizeObserver((entries) => {
      const box = entries[0]?.contentRect
      if (!box) return
      // The observed size, not `dock.width`: dockview may not have taken the
      // new size yet. A changed floor is laid out at once, forced.
      if (applyConstraints(dock, box.width)) dock.layout(box.width, box.height, true)
    })
    observer.observe(shell)
    return () => observer.disconnect()
  }, [dock])

  const components = useMemo<Record<string, React.FunctionComponent<IDockviewPanelProps>>>(
    () => ({
      [CANVAS_PANEL_ID]: () => <Canvas projectId={projectId} />,
      palette: () => <Palette projectId={projectId} />,
      inspector: () => <Inspector projectId={projectId} onOpenSettings={onOpenSettings} />,
      assistant: () => <AssistantPanel projectId={projectId} onOpenSettings={onOpenSettings} />,
      files: () => <FileManager projectId={projectId} />,
      console: () => <Console projectId={projectId} />,
      runs: () => <RunsPanel projectId={projectId} />,
      environment: () => <EnvironmentPanel projectId={projectId} />,
      history: () => <HistoryPanel />,
    }),
    [projectId, onOpenSettings],
  )

  // The Palette's mode decides whether its panel is in the shell (R21).
  useEffect(() => {
    if (!dock || !ready) return
    const panel = dock.getPanel('palette')
    if (paletteMode === 'expanded' && !panel) {
      addPlacement(dock, PALETTE_PLACEMENT, presentIds(dock))
      applyConstraints(dock)
    } else if (paletteMode === 'collapsed' && panel) {
      closePalette(dock)
    }
  }, [dock, ready, paletteMode])

  const openPanel = useCallback(
    (id: PanelId) => {
      if (id === 'palette') {
        setPaletteMode('expanded')
        return
      }
      if (!dock) return
      const existing = dock.getPanel(id)
      if (existing) {
        existing.api.setActive()
        return
      }
      addPlacement(dock, placementOf(id), presentIds(dock))
      applyConstraints(dock)
    },
    [dock, setPaletteMode],
  )

  const togglePanel = useCallback(
    (id: PanelId) => {
      if (id === 'palette') {
        setPaletteMode(useShellStore.getState().paletteMode === 'expanded' ? 'collapsed' : 'expanded')
        return
      }
      const existing = dock?.getPanel(id)
      if (existing) existing.api.close()
      else openPanel(id)
    },
    [dock, openPanel, setPaletteMode],
  )

  const isOpen = useCallback(
    (id: PanelId) =>
      id === 'palette' ? useShellStore.getState().paletteMode === 'expanded' : dock?.getPanel(id) !== undefined,
    [dock],
  )

  useImperativeHandle(ref, () => ({ openPanel, togglePanel, isOpen, resetLayout: reset }), [
    openPanel,
    togglePanel,
    isOpen,
    reset,
  ])

  // The same opener for what the shell does not render directly (a canvas
  // node, a file window, the Run dialog): `shellStore`.
  useEffect(() => {
    setOpener(openPanel)
    return () => setOpener(null)
  }, [openPanel, setOpener])

  return (
    <div className="shell" ref={shellRef}>
      <DockviewReact
        className="shell-dockview"
        components={components}
        defaultTabComponent={PanelTab}
        theme={DOCK_THEME}
        onReady={(event) => setDock(event.api)}
      />
    </div>
  )
})
