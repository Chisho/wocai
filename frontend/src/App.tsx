import { useCallback, useEffect, useRef, useState } from 'react'
import { ChevronLeft, Settings as SettingsIcon } from 'lucide-react'

import { api } from './api/client'
import { connectCanvasSocket, connectUserSocket } from './api/ws'
import { useEnvironmentStore } from './environment/environmentStore'
import { useFilesStore } from './files/filesStore'
import { HistoryControls } from './history/HistoryControls'
import { ExportProjectButton } from './projects/ExportProject'
import { ProjectPicker } from './projects/ProjectPicker'
import { ProjectSwitcher } from './projects/ProjectSwitcher'
import { RunScriptHost } from './runs/RunScriptDialog'
import { SettingsSheet, type SectionId } from './settings/SettingsSheet'
import { ConnectionState } from './shell/ConnectionState'
import { Layout, type LayoutHandle } from './shell/Layout.tsx'
import { Toasts } from './shell/Toasts'
import { ViewMenu } from './shell/ViewMenu'
// Explicit extension, the same reason `ModelsSection.tsx` imports `ModelForm.tsx`
// with one: this folder holds both `Setup.tsx` (the component) and
// `setup.ts` (the pure logic), names differing only in casing. Extensionless
// resolution tries `.ts` before `.tsx`, so on a case-insensitive filesystem
// `./setup/Setup` would silently resolve to the logic module.
import { Setup } from './setup/Setup.tsx'
import { decideSetup, type SetupPhase } from './setup/setup'
import { useAppStore } from './store/appStore'
import { useAssistantStore } from './store/assistantStore'
import { useCanvasStore } from './store/canvasStore'
import { useHistoryStore } from './store/historyStore'
import { useProjectsStore } from './store/projectsStore'
import { useRunStore } from './store/runStore'
import { useShellStore } from './store/shellStore'
import { useUserStore } from './store/userStore'
import { hasDirtyWindow, useWindowStore } from './store/windowStore'
import { OpenInVsCode } from './vscode/OpenInVsCode'
import { WindowLayer } from './windows/WindowLayer'

/** D8: unsaved edits ask before the file windows go. */
function confirmLeave(): boolean {
  return !hasDirtyWindow(useWindowStore.getState()) || window.confirm('Discard unsaved changes in the open file windows?')
}

export function App() {
  const [projectId, setProjectId] = useState<string | null>(null)
  const [showSettings, setShowSettings] = useState(false)
  const [exportOpen, setExportOpen] = useState(false)
  const [settingsSection, setSettingsSection] = useState<SectionId>('appearance')
  const [setupPhase, setSetupPhase] = useState<SetupPhase>('pending')
  const connection = useCanvasStore((s) => s.connection)
  const reset = useCanvasStore((s) => s.reset)
  const resyncFromServer = useCanvasStore((s) => s.resync)
  const resetRuns = useRunStore((s) => s.resetRuns)
  const resetTurns = useAssistantStore((s) => s.resetTurns)
  const resetHistory = useHistoryStore((s) => s.resetHistory)
  const resetWindows = useWindowStore((s) => s.reset)
  const resetFiles = useFilesStore((s) => s.reset)
  const closeRunScript = useShellStore((s) => s.closeRunScript)
  const forgetEnvironment = useEnvironmentStore((s) => s.forget)
  const scriptDialogOpen = useShellStore((s) => s.runScript !== null)
  const loadApp = useAppStore((s) => s.load)
  const models = useAppStore((s) => s.models)
  const appLoaded = useAppStore((s) => s.loaded)
  const loadUser = useUserStore((s) => s.load)
  const userSettings = useUserStore((s) => s.settings)
  const userLoaded = useUserStore((s) => s.loaded)
  const layoutRef = useRef<LayoutHandle>(null)
  const settingsRef = useRef<HTMLDivElement>(null)
  // Where focus was when Settings opened, so closing it can put focus back.
  const settingsOpener = useRef<HTMLElement | null>(null)
  // Stable across renders (`setShowSettings` itself is, per React's own
  // guarantee) so `Layout`'s `components` map — memoized on this — is not
  // rebuilt, and every dockview panel's content remounted, on every render
  // of `App` (fix round 1, Minor).
  const openSettings = useCallback((section: SectionId = 'appearance') => {
    settingsOpener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setSettingsSection(section)
    setShowSettings(true)
  }, [])

  // BUG-032: focus goes into the overlay when it opens — everything under it
  // is `inert` — and back to where it was when it closes (after the shell is
  // no longer inert, or the focus call would be refused).
  useEffect(() => {
    if (showSettings) {
      settingsRef.current?.focus()
      return
    }
    const opener = settingsOpener.current
    settingsOpener.current = null
    if (opener?.isConnected) opener.focus()
  }, [showSettings])

  useEffect(() => {
    void loadApp()
    void loadUser()
  }, [loadApp, loadUser])

  // BUG-029: a latch, not a derivation. Derived from `needsSetup` alone,
  // the screen vanished the moment step 2 saved the Assistant's model and
  // the picker took its place before step 3, "Create your first project".
  // `decideSetup` moves `pending` → `active`/`done` once the store has
  // loaded and never moves `active` on its own; `onOpen` and `onSkip` do.
  // Adjusted during render (React's pattern for state that follows a
  // store value), not in an effect: no extra commit, no lint warning.
  const decided = decideSetup(
    setupPhase,
    appLoaded && userSettings !== null,
    models,
    userSettings?.assistant_model ?? null,
  )
  if (decided !== setupPhase) setSetupPhase(decided)

  // `resync`, not `replaceFromServer`: this runs on every fresh socket, and a
  // fresh socket may be talking to a restarted backend whose sequence has gone
  // back to 1. Only resync clears the old high-water mark.
  const resync = useCallback(async () => {
    if (!projectId) return
    resyncFromServer(await api.getProject(projectId))
  }, [projectId, resyncFromServer])

  useEffect(() => {
    if (!projectId) return
    reset()
    // Runs are per project too. Without this, switching projects would show
    // the previous project's runs until the socket's resync landed.
    resetRuns()
    resetTurns()
    resetHistory()
    // Window geometry is session state, never persisted (D8) — a leftover
    // window from the last project would show a path that project has never
    // heard of.
    resetWindows()
    // The Files panel starts on files/ in each project.
    resetFiles()
    // A Run dialog is for a script of the project it was opened in.
    closeRunScript()
    // The environment view and lines of an earlier visit are old: the
    // panel and the socket load the view again.
    forgetEnvironment(projectId)
    const dispose = connectCanvasSocket(projectId, () => { void resync() })
    return dispose
  }, [projectId, reset, resetRuns, resetTurns, resetHistory, resetWindows, resetFiles, closeRunScript, forgetEnvironment, resync])

  // The project status of the picker and the switcher (R14): one socket for
  // the user, open on the picker and in a project.
  useEffect(
    () =>
      connectUserSocket(
        (event) => useProjectsStore.getState().apply(event),
        () => {
          useProjectsStore
            .getState()
            .load()
            .catch(() => {
              // The next open reads the list again.
            })
        },
      ),
    [],
  )

  // D8: unsaved edits ask before close — and closing the browser tab (or
  // reloading it) closes every window at once. The browser shows its own
  // generic prompt; the text is not ours to set.
  useEffect(() => {
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      if (!hasDirtyWindow(useWindowStore.getState())) return
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [])

  // Leaving or switching the project unmounts every file window, so a dirty
  // one asks first (D8), the way its own close button does.
  const leaveProject = useCallback(() => {
    if (confirmLeave()) setProjectId(null)
  }, [])
  const switchProject = useCallback((id: string) => {
    if (confirmLeave()) setProjectId(id)
  }, [])

  // Settings is a sheet over a scrim, never a screen of its own: the shell,
  // the file windows (and any unsaved draft in one) and the socket all stay
  // mounted beneath it, so closing it finds everything exactly as it was.
  // What lies beneath is `inert` (BUG-032): no Tab stop, no click, so the
  // header's Undo/Redo cannot change the project behind it.
  const settingsOverlay = showSettings && (
    <div ref={settingsRef} className="settings-scrim" role="dialog" aria-modal="true" aria-label="Settings" tabIndex={-1}>
      <SettingsSheet
        initialSection={settingsSection}
        onClose={() => {
          setShowSettings(false)
          void loadApp()
        }}
      />
    </div>
  )

  if (!projectId) {
    // SPEC §14: a config reset on a used install re-shows setup even with
    // projects on disk; "Open an existing project instead" (`onSkip`) covers
    // that case for the rest of the session.
    if (setupPhase === 'active') {
      return (
        <>
          <Setup
            onOpen={(id) => {
              setSetupPhase('done')
              setProjectId(id)
            }}
            onSkip={() => setSetupPhase('done')}
          />
          {settingsOverlay}
          <Toasts />
        </>
      )
    }
    return (
      <>
        <div className="picker-shell" inert={showSettings}>
          <ProjectPicker onOpen={setProjectId} onOpenSettings={openSettings} />
        </div>
        {settingsOverlay}
        <Toasts />
      </>
    )
  }

  // The canvas fits its first view at the text size on <html> (`currentTextSize`),
  // so the user's saved appearance must be there before it mounts. A failed
  // load also ends the wait; the defaults then stay.
  if (!userLoaded) {
    return (
      <>
        <p className="app-loading" role="status">
          Loading your settings…
        </p>
        <Toasts />
      </>
    )
  }

  return (
    <>
      <div className="app-shell" inert={showSettings || scriptDialogOpen || exportOpen}>
        <header className="toolbar">
          <button type="button" className="toolbar-back" onClick={leaveProject}>
            <ChevronLeft aria-hidden="true" />
            Projects
          </button>
          <span className="toolbar-sep" aria-hidden="true" />
          <ProjectSwitcher projectId={projectId} onOpen={switchProject} onAllProjects={leaveProject} />
          <span className="toolbar-spacer" />
          <ConnectionState connection={connection} />
          <OpenInVsCode projectId={projectId} kind="folder" label="Open in VS Code" />
          <ExportProjectButton projectId={projectId} variant="toolbar" onOpenChange={setExportOpen} />
          <span className="toolbar-sep" aria-hidden="true" />
          <HistoryControls
            projectId={projectId}
            shortcuts={!showSettings && !scriptDialogOpen && !exportOpen}
            onOpenHistory={() => layoutRef.current?.openPanel('history')}
          />
          <span className="toolbar-sep" aria-hidden="true" />
          <ViewMenu layout={layoutRef} />
          <button type="button" className="wc-icon-btn" aria-label="Settings" title="Settings" onClick={() => openSettings()}>
            <SettingsIcon aria-hidden="true" />
          </button>
        </header>
        <Layout ref={layoutRef} projectId={projectId} onOpenSettings={openSettings} />
      </div>
      <WindowLayer projectId={projectId} inert={showSettings || scriptDialogOpen || exportOpen} />
      <RunScriptHost projectId={projectId} />
      {settingsOverlay}
      <Toasts />
    </>
  )
}
