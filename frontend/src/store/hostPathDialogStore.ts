import { create } from 'zustand'

/**
 * Which "Open in VS Code" button's host-path dialog is open (Phase 7): one
 * at a time across the whole page. Opening another closes the first —
 * unless the first is saving, which cannot be walked away from
 * (`OpenInVsCode.tsx`): then the press on the other button is ignored, and
 * the saving dialog stays in view as the reason.
 */
interface HostPathDialogState {
  /** The owning button's `useId`, or null when no dialog is open. */
  openId: string | null
  /** True while the open dialog's save is in flight. */
  saving: boolean
  open: (id: string) => void
  close: (id: string) => void
  setSaving: (id: string, saving: boolean) => void
}

export const useHostPathDialogStore = create<HostPathDialogState>((set) => ({
  openId: null,
  saving: false,
  open: (id) => set((state) => (state.saving && state.openId !== id ? state : { openId: id, saving: false })),
  close: (id) => set((state) => (state.openId === id ? { openId: null, saving: false } : state)),
  setSaving: (id, saving) => set((state) => (state.openId === id ? { saving } : state)),
}))
