import { create } from 'zustand'

/**
 * Where the Files panel stands: the folder it shows and its view. A store,
 * not panel state: the Runs panel opens a run folder in the Files panel
 * ("Show in Files"), and the panel keeps its folder when dockview moves it.
 * `App` resets the folder when the user opens a project.
 */
interface FilesState {
  folder: string
  view: 'grid' | 'list'
  openFolder: (folder: string) => void
  setView: (view: 'grid' | 'list') => void
  reset: () => void
}

export const useFilesStore = create<FilesState>((set) => ({
  folder: 'files',
  view: 'grid',
  openFolder: (folder) => set({ folder }),
  setView: (view) => set({ view }),
  reset: () => set({ folder: 'files' }),
}))
