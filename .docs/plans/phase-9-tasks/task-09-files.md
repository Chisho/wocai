### Task 9: Files panel and import

**Merge decisions that apply** (see the plan frame, `../phase-9-interface-redesign.md`): D5 (a delete removes any node that shows the file, Input or Script), D8 (move `shell/Toasts.tsx` to `.wc-toast` and delete the `.toast*` rules).

Contract note: `isRecord` (`src/files/fileScopes.ts`) replaces `isRunFile` (`src/windows/paths.ts`), because the two functions do the same check. `isRunFile` and its tests are deleted, and `FileWindow.tsx` imports `isRecord`.

Contract note: `src/files/FileManager.tsx` keeps the current folder and the view in a small store, `src/files/filesStore.ts` (`folder`, `view`, `openFolder`, `setView`, `reset`). The Runs panel (Task 10) uses `openFolder` to show a run folder in the Files panel. This is an added module, not a changed name.

Contract note: `MutationResponse.renamed` maps each WRITTEN path to the path that was asked for (Task 4: two files of one import can ask for the same path); `renamedMessage` reads it that way. `FileRange` has `end` (Task 3). `GET /listing` takes only paths under `files/`, `agents/` and `environment/`; the panel lists only those.

Contract note: `api.importFiles` changes its signature to `(projectId, uploads: ImportUpload[], options: { into?: string; place?: XY })`. Every caller changes in this task.

**Agent:** frontend-developer.

**Interfaces:**
- Consumes: Task 3 (`GET /projects/{p}/listing` → `FolderListing`, `GET /projects/{p}/index?root=` → `FileIndex`, `GET /projects/{p}/file/range` → `FileRange`, `/raw?v=`, `ProjectView.not_on_canvas`, `ProjectView.not_declared`), Task 4 (`POST /projects/{p}/files` with `into`, `x`, `y`; `POST /projects/{p}/import`; `POST /projects/{p}/move`; `AgentSettingsBody.append_output`; `MutationResponse.renamed`), Task 8 (`PanelId` `'files'`, the `components` map in `src/shell/Layout.tsx`, the Palette's Input click that imports files).
- Produces:
  - `src/files/fileScopes.ts`: `type Scope = 'inputs' | 'workflow'`; `scopeRoots: Record<Scope, string[]>`; `SCOPE_LABELS`; `MARK_LABELS`; `scopeOf(path): Scope | null`; `isScopeRoot(path): boolean`; `canImportInto(path): boolean`; `isImportSource(path): boolean`; `isRecord(path): boolean`; `crumbs(folder)`.
  - `src/files/transfer.ts`: `FILE_DRAG_TYPE = 'application/x-wocai-file'`; `IMPORT_FILE_MAX_BYTES`, `IMPORT_TOTAL_MAX_BYTES`, `IMPORT_MAX_FILES`; `filesToUploads(files)`; `collectDroppedFiles(data)`; `checkImportCaps(uploads)`; `renamedMessage(renamed)`; `importedMessage(count, into, renamed)`.
  - `src/time.ts`: `formatClock(iso)`, `formatDay(iso, now)`, `formatWhen(iso, now)`, `formatDuration(ms)` (Tasks 10, 12 and 13 use them).
  - `src/ui/menu.ts`: `menuItems`, `focusFirstItem`, `onMenuKeyDown(event, menu, close)`, `useDismiss(ref, open, onDismiss)`; `src/ui/dialog.ts`: `onDialogKeyDown(event, dialog, onEscape)`; `src/ui/Segmented.tsx`: `Segmented<T>` (Tasks 10, 12 and 13 use them).
  - `src/api/client.ts`: `RANGE_MAX_BYTES`, `listFolder`, `fileIndex`, `readRange`, `rawUrl`, `importFiles` (new signature), `importFromProject`, `moveFile`, `deleteFile`.
  - `src/api/types.ts`: `ListingEntry`, `FolderListing`, `FileIndex`, `FileRange`, `ImportFromProjectBody`, `ImportUpload`; `ProjectSummary`, `ProjectStatus` (Task 13 uses them).
  - `src/store/canvasStore.ts`: `notOnCanvas: string[]`, `notDeclared: string[]` (in place of `unplaced`), `dirChanges`, `reveal`, `revealNode(id)`, selector `folderChangeSeq(folder)`.
  - `src/files/filesStore.ts`, `FileManager.tsx`, `FileTree.tsx`, `FileTiles.tsx` (`THUMBNAIL_MAX_BYTES = 5_242_880`, `TEXT_HEAD_BYTES = 2_048`), `FileMenu.tsx`, `FileImport.tsx`, `useFolderListing.ts`, `useScopeIndex.ts`, `canvasLinks.ts`, `format.ts`.

The task is two commits: 9a (the data layer, the canvas, the deletion of the tray) and 9b (the panel).


#### Task 9a: The data layer, the canvas drop and the deletion of the tray

**Files:**
- Create: `frontend/src/files/fileScopes.ts`, `frontend/src/files/transfer.ts`, `frontend/src/files/canvasLinks.ts`, `frontend/src/time.ts`, `frontend/src/ui/menu.ts`, `frontend/src/ui/dialog.ts`, `frontend/src/ui/Segmented.tsx`
- Modify: `frontend/src/api/types.ts:44-64` (new types), `frontend/src/api/client.ts:1-11, 203-225, 239-248` (imports; new calls; `importFiles`), `frontend/src/store/canvasStore.ts:1-125` (`unplaced` out; marks, `dirChanges`, `reveal`), `frontend/src/canvas/Canvas.tsx:16-33, 66-80, 318-394` (drop, reveal), `frontend/src/canvas/nodes/AgentNode.tsx:12, 186-201` (promote sends `append_output`), `frontend/src/assistant/Composer.tsx:16, 22, 168-176, 361-370` (drag type, `importFiles`), the Palette's Input click that Task 8 wrote (`grep -rn "importFiles(" frontend/src/canvas`), `frontend/src/windows/paths.ts:1-16` (`isRunFile` out), `frontend/src/windows/FileWindow.tsx:15, 264` (`isRecord`), `frontend/src/runPath.ts:1-14` (comment), `frontend/src/inspector/Inspector.tsx:148-154` (comment), `frontend/src/app.css` (the tray rules out)
- Modify (fixtures): `frontend/src/api/ws.test.ts:62-74`, `frontend/src/store/canvasStore.test.ts:19-23`, `frontend/src/store/runStore.test.ts:112`, `frontend/src/assistant/AssistantPanel.test.tsx:268-282`, `frontend/src/canvas/nodes/AgentNode.test.tsx:169-186, 215-233`, `frontend/src/canvas/UndrawableEdges.test.tsx:17-21`, `frontend/src/inspector/OutputsEditor.test.tsx:11-15`, `frontend/src/windows/FileWindow.test.tsx:55-59`, `frontend/src/windows/paths.test.ts:1-16`
- Delete: `frontend/src/canvas/UnplacedTray.tsx`, `frontend/src/canvas/unplaced.ts`, `frontend/src/canvas/unplaced.test.ts`
- Test: `frontend/src/files/fileScopes.test.ts`, `frontend/src/files/transfer.test.ts`, `frontend/src/time.test.ts`, `frontend/src/store/canvasStore.test.ts`, `frontend/src/api/client.test.ts`

- [ ] **Step 1: Write the failing tests**

`frontend/src/files/fileScopes.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import { canImportInto, crumbs, isImportSource, isRecord, isScopeRoot, scopeOf } from './fileScopes'

describe('scopeOf', () => {
  it('puts files/ in Inputs, agents/ and environment/ in Workflow, and nothing else in a scope', () => {
    expect(scopeOf('files')).toBe('inputs')
    expect(scopeOf('files/notes/a.md')).toBe('inputs')
    expect(scopeOf('agents/a/workspace/x.py')).toBe('workflow')
    expect(scopeOf('environment/requirements.in')).toBe('workflow')
    expect(scopeOf('canvas.json')).toBeNull()
    expect(scopeOf('stray/x.txt')).toBeNull()
  })

  it('knows the three scope roots', () => {
    expect(isScopeRoot('files')).toBe(true)
    expect(isScopeRoot('agents')).toBe(true)
    expect(isScopeRoot('environment')).toBe(true)
    expect(isScopeRoot('agents/a')).toBe(false)
  })
})

describe('canImportInto (R9)', () => {
  it('takes files/, its sub-folders, and an agent workspace or workflow folder', () => {
    expect(canImportInto('files')).toBe(true)
    expect(canImportInto('files/notes/old')).toBe(true)
    expect(canImportInto('agents/a/workspace')).toBe(true)
    expect(canImportInto('agents/a/workspace/data')).toBe(true)
    expect(canImportInto('agents/a/workflow/10-extract')).toBe(true)
  })

  it('refuses every other folder', () => {
    expect(canImportInto('agents')).toBe(false)
    expect(canImportInto('agents/a')).toBe(false)
    expect(canImportInto('agents/a/runs/r1')).toBe(false)
    expect(canImportInto('environment')).toBe(false)
    expect(canImportInto('')).toBe(false)
    expect(canImportInto('files//x')).toBe(false)
  })
})

describe('isImportSource (R9)', () => {
  it('takes files/**, an agent workspace and a run folder', () => {
    expect(isImportSource('files/a.csv')).toBe(true)
    expect(isImportSource('agents/a/workspace/tool.py')).toBe(true)
    expect(isImportSource('agents/a/runs/r1/report.md')).toBe(true)
    expect(isImportSource('agents/a/runs/r1/out/table.csv')).toBe(true)
  })

  it('refuses run.json, a soul, a stage rule, the environment and the store-owned files', () => {
    expect(isImportSource('agents/a/runs/r1/run.json')).toBe(false)
    expect(isImportSource('agents/a/soul.md')).toBe(false)
    expect(isImportSource('agents/a/workflow/10-x/rules.md')).toBe(false)
    expect(isImportSource('environment/requirements.in')).toBe(false)
    expect(isImportSource('canvas.json')).toBe(false)
    expect(isImportSource('history/log.jsonl')).toBe(false)
  })
})

describe('isRecord', () => {
  it('is true for a run folder and every path in it', () => {
    expect(isRecord('agents/a/runs/r1')).toBe(true)
    expect(isRecord('agents/a/runs/r1/report.md')).toBe(true)
    expect(isRecord('agents/a/runs/r1/sub/nested.csv')).toBe(true)
  })

  it('is false everywhere else', () => {
    expect(isRecord('agents/a/runs')).toBe(false)
    expect(isRecord('files/a.csv')).toBe(false)
    expect(isRecord('agents/a/soul.md')).toBe(false)
    expect(isRecord('agents/a/workspace/runs/x.txt')).toBe(false)
  })
})

describe('crumbs', () => {
  it('gives each folder from the top down', () => {
    expect(crumbs('agents/a/runs')).toEqual([
      { name: 'agents', path: 'agents' },
      { name: 'a', path: 'agents/a' },
      { name: 'runs', path: 'agents/a/runs' },
    ])
  })
})
```

`frontend/src/files/transfer.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import {
  IMPORT_FILE_MAX_BYTES,
  IMPORT_MAX_FILES,
  checkImportCaps,
  collectDroppedFiles,
  filesToUploads,
  importedMessage,
  renamedMessage,
} from './transfer'

const sized = (name: string, size: number): File => {
  const file = new File(['x'], name)
  Object.defineProperty(file, 'size', { value: size })
  return file
}

/** A DataTransfer as a desktop folder drop gives it: one directory entry. */
function folderDrop(): DataTransfer {
  const a = new File(['a'], 'a.md')
  const b = new File(['b'], 'b.md')
  const fileEntry = (file: File) => ({ isFile: true, isDirectory: false, name: file.name, file: (ok: (f: File) => void) => ok(file) })
  const sub = {
    isFile: false,
    isDirectory: true,
    name: 'sub',
    createReader: () => {
      let done = false
      return { readEntries: (ok: (e: unknown[]) => void) => { ok(done ? [] : [fileEntry(b)]); done = true } }
    },
  }
  const notes = {
    isFile: false,
    isDirectory: true,
    name: 'notes',
    createReader: () => {
      let done = false
      return { readEntries: (ok: (e: unknown[]) => void) => { ok(done ? [] : [fileEntry(a), sub]); done = true } }
    },
  }
  return {
    files: [] as unknown as FileList,
    items: [{ kind: 'file', webkitGetAsEntry: () => notes }],
  } as unknown as DataTransfer
}

describe('collectDroppedFiles', () => {
  it('keeps the structure of a dropped folder', async () => {
    const uploads = await collectDroppedFiles(folderDrop())
    expect(uploads.map((u) => u.path)).toEqual(['notes/a.md', 'notes/sub/b.md'])
  })

  it('takes the plain file list when the browser gives no entries', async () => {
    const file = new File(['x'], 'data.csv')
    const data = { files: [file], items: [{ kind: 'file' }] } as unknown as DataTransfer
    expect(await collectDroppedFiles(data)).toEqual([{ file, path: 'data.csv' }])
  })
})

describe('checkImportCaps (R9)', () => {
  it('says nothing for an import in the caps', () => {
    expect(checkImportCaps(filesToUploads([sized('a.csv', 10)]))).toBeNull()
  })

  it('refuses an empty drop, too many files, a file too large and a total too large', () => {
    expect(checkImportCaps([])).toBe('The drop holds no files.')
    const many = filesToUploads(Array.from({ length: IMPORT_MAX_FILES + 1 }, (_, i) => sized(`f${i}`, 1)))
    expect(checkImportCaps(many)).toBe('An import takes at most 1,000 files. This one has 1,001.')
    expect(checkImportCaps(filesToUploads([sized('big.zip', IMPORT_FILE_MAX_BYTES + 1)]))).toBe(
      'big.zip is larger than 100 MiB. An import takes files up to 100 MiB.',
    )
    const three = filesToUploads([1, 2, 3].map((i) => sized(`p${i}.bin`, IMPORT_FILE_MAX_BYTES)))
    expect(checkImportCaps(three)).toBe('This import is larger than 256 MiB. Import fewer files at a time.')
  })
})

describe('the import messages', () => {
  it('names each renamed file', () => {
    expect(renamedMessage({})).toBeNull()
    // The server maps each written path to the path that was asked for.
    expect(renamedMessage({ 'files/notes (2).md': 'files/notes.md', 'files/notes (3).md': 'files/notes.md' })).toBe(
      'Renamed: files/notes.md → files/notes (2).md, files/notes.md → files/notes (3).md.',
    )
  })

  it('says how many files went where', () => {
    expect(importedMessage(1, 'files', {})).toBe('Imported 1 file into files/.')
    expect(importedMessage(3, 'files/notes', { 'files/notes/a (2).md': 'files/notes/a.md' })).toBe(
      'Imported 3 files into files/notes/. Renamed: files/notes/a.md → files/notes/a (2).md.',
    )
  })
})
```

`frontend/src/time.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import { formatClock, formatDay, formatDuration, formatWhen } from './time'

// Local times, so the tests do not depend on the time zone of the machine.
const at = (y: number, m: number, d: number, h = 0, min = 0, s = 0) => new Date(y, m - 1, d, h, min, s)
const now = at(2026, 10, 1, 15, 30)

describe('time', () => {
  it('formatClock gives hours, minutes and seconds', () => {
    expect(formatClock(at(2026, 10, 1, 9, 5, 7).toISOString())).toBe('09:05:07')
    expect(formatClock('not a time')).toBe('')
  })

  it('formatDay says Today, Yesterday, or the date', () => {
    expect(formatDay(at(2026, 10, 1, 8).toISOString(), now)).toBe('Today')
    expect(formatDay(at(2026, 9, 30, 17, 48).toISOString(), now)).toBe('Yesterday')
    expect(formatDay(at(2026, 9, 12).toISOString(), now)).toBe('12 Sep')
    expect(formatDay(at(2025, 9, 12).toISOString(), now)).toBe('12 Sep 2025')
  })

  it('formatWhen adds the time today and yesterday', () => {
    expect(formatWhen(at(2026, 10, 1, 10, 42).toISOString(), now)).toBe('10:42')
    expect(formatWhen(at(2026, 9, 30, 17, 48).toISOString(), now)).toBe('Yesterday 17:48')
    expect(formatWhen(at(2026, 9, 12, 17, 48).toISOString(), now)).toBe('12 Sep')
  })

  it('formatDuration gives seconds, then minutes, then hours', () => {
    expect(formatDuration(-5)).toBe('0 s')
    expect(formatDuration(12_400)).toBe('12 s')
    expect(formatDuration(65_000)).toBe('1 min')
    expect(formatDuration(3_600_000)).toBe('1 h')
    expect(formatDuration(3_900_000)).toBe('1 h 5 min')
  })
})
```

Add to `frontend/src/store/canvasStore.test.ts` (add `folderChangeSeq` to the import from `'./canvasStore'` at :3, and change the `view` helper at :19-23 to `not_on_canvas: [], not_declared: []`):

```ts
const fileChanged = (seq: number, path: string) => ({
  type: 'file.changed' as const,
  seq,
  payload: { path },
  author: { kind: 'user' as const, id: 'local' },
})

describe('canvasStore — Phase 9', () => {
  it('takes the two file marks from the server', () => {
    useCanvasStore.getState().replaceFromServer({
      id: 'demo',
      canvas: { nodes: [], edges: [] },
      not_on_canvas: ['files/a.csv'],
      not_declared: ['agents/a/runs/r1/x.py'],
    })
    expect(useCanvasStore.getState().notOnCanvas).toEqual(['files/a.csv'])
    expect(useCanvasStore.getState().notDeclared).toEqual(['agents/a/runs/r1/x.py'])
  })

  it('moves the counter of a folder when a file in it or under it changes', () => {
    const files = () => folderChangeSeq('files')(useCanvasStore.getState())
    const notes = () => folderChangeSeq('files/notes')(useCanvasStore.getState())
    const before = [files(), notes()]
    useCanvasStore.getState().applyEvent(fileChanged(1, 'files/notes/a.md'))
    expect(files()).toBeGreaterThan(before[0])
    expect(notes()).toBeGreaterThan(before[1])
    const other = folderChangeSeq('agents')(useCanvasStore.getState())
    expect(other).toBe(0)
  })

  it('moves the counter of a folder when the folder above it is deleted', () => {
    const run = () => folderChangeSeq('agents/a/runs/r1/out')(useCanvasStore.getState())
    const before = run()
    useCanvasStore.getState().applyEvent(fileChanged(1, 'agents/a/runs/r1'))
    expect(run()).toBeGreaterThan(before)
  })

  it('reveals a stage on the canvas through its agent, and selects the stage', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a1'), { ...node('s1'), type: 'stage', parent: 'a1' }]))
    useCanvasStore.getState().revealNode('s1')
    const state = useCanvasStore.getState()
    expect(state.selectedNodeId).toBe('s1')
    expect(state.reveal).toMatchObject({ nodeId: 's1', centerId: 'a1' })
  })
})
```

Add to `frontend/src/api/client.test.ts`:

```ts
it('sends an import with its target folder, the drop point and each relative path', async () => {
  const fetchSpy = vi.fn(async () => new Response(JSON.stringify({}), { status: 200 }))
  vi.stubGlobal('fetch', fetchSpy)
  const file = new File(['x'], 'a.md')
  await api.importFiles('demo', [{ file, path: 'notes/a.md' }], { into: 'files/in', place: { x: 1, y: 2 } })
  const [url, init] = fetchSpy.mock.calls[0] as unknown as [string, RequestInit]
  expect(url).toBe('/api/projects/demo/files')
  const form = init.body as FormData
  expect(form.get('into')).toBe('files/in')
  expect(form.get('x')).toBe('1')
  expect(form.get('y')).toBe('2')
  expect((form.get('uploads') as File).name).toBe('notes/a.md')
})

it('sends no drop point for an import from the Files panel', async () => {
  const fetchSpy = vi.fn(async () => new Response(JSON.stringify({}), { status: 200 }))
  vi.stubGlobal('fetch', fetchSpy)
  await api.importFiles('demo', [{ file: new File(['x'], 'a.md'), path: 'a.md' }], { into: 'files' })
  const form = (fetchSpy.mock.calls[0] as unknown as [string, RequestInit])[1].body as FormData
  expect(form.has('x')).toBe(false)
})

it('builds the range read and the cached raw URL', async () => {
  const fetchSpy = vi.fn(async () => new Response(JSON.stringify({ path: 'a', offset: 0, end: 1, size: 1, text: 'a' }), { status: 200 }))
  vi.stubGlobal('fetch', fetchSpy)
  await api.readRange('demo', 'agents/a/runs/r 1/run.log', -262144)
  expect((fetchSpy.mock.calls[0] as unknown as [string])[0]).toBe(
    '/api/projects/demo/file/range?path=agents%2Fa%2Fruns%2Fr%201%2Frun.log&offset=-262144&length=262144',
  )
  expect(api.rawUrl('demo', 'files/a b.png', '2026-10-01T10:00:00Z')).toBe(
    '/api/projects/demo/raw?path=files%2Fa%20b.png&v=2026-10-01T10%3A00%3A00Z',
  )
})
```

In `frontend/src/canvas/nodes/AgentNode.test.tsx:183-185`, the promote expectation becomes:

```ts
    expect(updateSpy).toHaveBeenCalledWith('demo', 'a', {
      append_output: { name: 'report.md', description: '', pin: null },
    })
```

In `frontend/src/api/ws.test.ts:69-73`, the frame and the check become:

```ts
      payload: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: ['files/x.txt'], not_declared: [] },
      author: { kind: 'user', id: 'local' },
    }),
  })
  expect(useCanvasStore.getState().notOnCanvas).toEqual(['files/x.txt'])
```

`frontend/src/windows/paths.test.ts`: delete the `describe('isRunFile', …)` block (:5-16) and `isRunFile` from the import at :3; the `isRecord` cases in `fileScopes.test.ts` replace them.

The fixtures (Task 3 removes `ProjectView.unplaced`, Task 4 adds `MutationResponse.renamed`; the regenerated `generated.ts` makes both required in the test literals):

```bash
cd frontend
sed -i -e 's/unplaced: \[\]/not_on_canvas: [], not_declared: []/' \
  -e 's/edge_id: null,$/edge_id: null, renamed: {},/' \
  -e 's/edge_id: null, node_id: null }/edge_id: null, node_id: null, renamed: {} }/' \
  src/store/runStore.test.ts src/assistant/AssistantPanel.test.tsx src/canvas/nodes/AgentNode.test.tsx \
  src/canvas/UndrawableEdges.test.tsx src/inspector/OutputsEditor.test.tsx src/windows/FileWindow.test.tsx
```

- [ ] **Step 2: Run to see them fail**

Run: `cd frontend && npx vitest run src/files src/time.test.ts src/store/canvasStore.test.ts src/api/client.test.ts src/canvas/nodes/AgentNode.test.tsx src/api/ws.test.ts`
Expected: FAIL (`Cannot find module './fileScopes'`, `'./transfer'`, `'./time'`; `folderChangeSeq` is not exported; `api.readRange is not a function`; the promote is sent as `outputs`; `notOnCanvas` is `undefined`).

- [ ] **Step 3: Implement**

`frontend/src/api/types.ts` — add after `DirListing` (:46-47):

```ts
/** `GET /projects/{p}/listing` (Phase 9): the visible entries of one folder.
 *  A store-owned path never shows (R13). */
export type ListingEntry = Wire<components['schemas']['ListingEntry']>
export type FolderListing = Wire<components['schemas']['FolderListing']>

/** `GET /projects/{p}/index`: every file under one root, sorted, capped. */
export type FileIndex = components['schemas']['FileIndex']

/** `GET /projects/{p}/file/range`: a part of a text file. `offset` and
 *  `end` are the bytes where `text` starts and ends; `size` is the size of
 *  the file now. */
export type FileRange = components['schemas']['FileRange']

/** `POST /projects/{p}/import`: files of another project of the user. */
export type ImportFromProjectBody = components['schemas']['ImportFromProjectBody']

/** One file of an import from this computer: the file, and its path in the
 *  target folder (`a.csv`, or `notes/sub/a.md` from a dropped folder). */
export interface ImportUpload {
  file: File
  path: string
}
```

`frontend/src/api/client.ts` — add `FileIndex`, `FileRange`, `FolderListing`, `ImportFromProjectBody`, `ImportUpload` to the type import at :1-11; add after `const seg = encodeURIComponent` (:120):

```ts
/** The most bytes one range read gives (the server's `RANGE_MAX_BYTES`). */
export const RANGE_MAX_BYTES = 262_144
```

Replace `importFiles` (:219-225) and add the new calls after `readRaw` (:218):

```ts
  /** The URL of a raster image for an `<img>` (R10). `version` is the
   *  file's `modified_at`: a new version is a new URL, so the browser keeps
   *  a thumbnail for 5 minutes and never shows an old one. */
  rawUrl: (p: string, path: string, version: string) =>
    `/api/projects/${seg(p)}/raw?path=${encodeURIComponent(path)}&v=${encodeURIComponent(version)}`,
  listFolder: (p: string, path: string) =>
    request<FolderListing>(`/api/projects/${seg(p)}/listing?path=${encodeURIComponent(path)}`),
  /** `root` is `files`, `agents` or `environment`. */
  fileIndex: (p: string, root: string) => request<FileIndex>(`/api/projects/${seg(p)}/index?root=${encodeURIComponent(root)}`),
  /** A negative `offset` reads the last `-offset` bytes. */
  readRange: (p: string, path: string, offset: number, length: number = RANGE_MAX_BYTES) =>
    request<FileRange>(`/api/projects/${seg(p)}/file/range?path=${encodeURIComponent(path)}&offset=${offset}&length=${length}`),
  /**
   * Files from this computer (R9). `into` is the target folder (`files` by
   * default). `place` is a canvas drop: the server makes one Input node for
   * each file, from that point. An import from the Files panel sends no
   * `place` and makes no node. Each upload's file name carries its path in
   * the target folder, so a dropped folder keeps its structure.
   */
  importFiles: (p: string, uploads: ImportUpload[], options: { into?: string; place?: XY } = {}) => {
    const form = new FormData()
    form.append('into', options.into ?? 'files')
    if (options.place) {
      form.append('x', String(options.place.x))
      form.append('y', String(options.place.y))
    }
    uploads.forEach(({ file, path }) => form.append('uploads', file, path))
    return request<MutationResponse>(`/api/projects/${seg(p)}/files`, { method: 'POST', body: form })
  },
  importFromProject: (p: string, body: ImportFromProjectBody) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/import`, json(body)),
  moveFile: (p: string, path: string, to: string) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/move`, json({ path, to })),
  deleteFile: (p: string, path: string) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/file?path=${encodeURIComponent(path)}`, { method: 'DELETE' }),
```

`frontend/src/files/fileScopes.ts`:

```ts
import { parseRunPath } from '../runPath'

/**
 * The two scopes of the Files panel (SPEC §4). Inputs: the files that the
 * user brought into the project. Workflow: what the agents and the app use —
 * rules, scripts, scratch files, run records and the environment. A file in
 * another top-level folder does not show (R13).
 */
export type Scope = 'inputs' | 'workflow'

export const scopeRoots: Record<Scope, string[]> = {
  inputs: ['files'],
  workflow: ['agents', 'environment'],
}

export const SCOPE_LABELS: Record<Scope, string> = { inputs: 'Inputs', workflow: 'Workflow' }

/** The mark of each scope, and the name of its filter. */
export const MARK_LABELS: Record<Scope, string> = { inputs: 'Not on canvas', workflow: 'Not declared' }

/** The scope of `path`, or null for a path outside the two scopes. */
export function scopeOf(path: string): Scope | null {
  const head = path.split('/')[0]
  if (scopeRoots.inputs.includes(head)) return 'inputs'
  if (scopeRoots.workflow.includes(head)) return 'workflow'
  return null
}

export function isScopeRoot(path: string): boolean {
  return scopeRoots.inputs.includes(path) || scopeRoots.workflow.includes(path)
}

/**
 * True when an import can write into the folder `path` (R9): `files` and
 * its sub-folders, and the `workspace` or `workflow` folder of an agent and
 * their sub-folders. The server applies the same rule
 * (`assert_import_target`); this only disables Import where it would fail.
 */
export function canImportInto(path: string): boolean {
  const parts = path.split('/')
  if (parts.some((part) => part === '')) return false
  if (parts[0] === 'files') return true
  return parts.length >= 3 && parts[0] === 'agents' && (parts[2] === 'workspace' || parts[2] === 'workflow')
}

/**
 * True when a file of another project can be imported (R9): a file under
 * `files/`, under the `workspace/` of an agent, or in a run folder, but not
 * the `run.json` of a run. The server applies the same rule
 * (`assert_import_source`).
 */
export function isImportSource(path: string): boolean {
  const parts = path.split('/')
  if (parts.some((part) => part === '')) return false
  if (parts[0] === 'files') return parts.length >= 2
  if (parts[0] !== 'agents' || parts.length < 4) return false
  if (parts[2] === 'workspace') return true
  return parts[2] === 'runs' && parts.length >= 5 && parts[parts.length - 1] !== 'run.json'
}

/**
 * True for a run folder and for each path in it (`agents/<a>/runs/<r>/…`):
 * the record of a run. Its files open read-only. A user does not rename or
 * delete them one by one; the Runs panel deletes a run as a whole.
 */
export function isRecord(path: string): boolean {
  return parseRunPath(path) !== null
}

/** Each folder from the top of `folder` down to it, for the breadcrumb. */
export function crumbs(folder: string): { name: string; path: string }[] {
  const parts = folder.split('/').filter(Boolean)
  return parts.map((name, index) => ({ name, path: parts.slice(0, index + 1).join('/') }))
}
```

`frontend/src/files/transfer.ts`:

```ts
import type { ImportUpload } from '../api/types'

/** The drag type of a project file that the user drags from the Files
 *  panel. The data is its project-relative path. */
export const FILE_DRAG_TYPE = 'application/x-wocai-file'

// The caps of one import (R9). The server applies them too
// (`api/files.py`). The panel checks them first, so it does not send a large
// drop that the server will refuse.
export const IMPORT_FILE_MAX_BYTES = 104_857_600
export const IMPORT_TOTAL_MAX_BYTES = 268_435_456
export const IMPORT_MAX_FILES = 1_000

const MIB = 1_048_576

/** The files from a file picker: each file goes in with its own name. */
export function filesToUploads(files: File[]): ImportUpload[] {
  return files.map((file) => ({ file, path: file.name }))
}

/**
 * The files of a drop. A dropped folder keeps its structure (`notes/a.md`,
 * `notes/sub/b.md`). This function reads the drop before its first `await`,
 * because the browser empties a `DataTransfer` when the drop event ends.
 * When the browser gives no file-system entries, the plain file list is
 * used.
 */
export function collectDroppedFiles(data: DataTransfer): Promise<ImportUpload[]> {
  const files = Array.from(data.files)
  const entries = Array.from(data.items ?? [])
    .filter((item) => item.kind === 'file')
    .map((item) => (typeof item.webkitGetAsEntry === 'function' ? item.webkitGetAsEntry() : null))
  if (entries.length === 0 || entries.some((entry) => entry === null)) {
    return Promise.resolve(filesToUploads(files))
  }
  return walkAll(entries as FileSystemEntry[])
}

async function walkAll(entries: FileSystemEntry[]): Promise<ImportUpload[]> {
  const uploads: ImportUpload[] = []
  for (const entry of entries) await walk(entry, '', uploads)
  return uploads
}

async function walk(entry: FileSystemEntry, folder: string, uploads: ImportUpload[]): Promise<void> {
  const path = folder ? `${folder}/${entry.name}` : entry.name
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject))
    uploads.push({ file, path })
    return
  }
  if (!entry.isDirectory) return
  const reader = (entry as FileSystemDirectoryEntry).createReader()
  // `readEntries` gives a part of the folder at each call, and an empty
  // list at the end.
  for (;;) {
    const batch = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject))
    if (batch.length === 0) return
    for (const child of batch) await walk(child, path, uploads)
  }
}

/** Why an import cannot go, or null when it is in the caps. */
export function checkImportCaps(uploads: ImportUpload[]): string | null {
  if (uploads.length === 0) return 'The drop holds no files.'
  if (uploads.length > IMPORT_MAX_FILES) {
    return (
      `An import takes at most ${IMPORT_MAX_FILES.toLocaleString('en-US')} files. ` +
      `This one has ${uploads.length.toLocaleString('en-US')}.`
    )
  }
  const large = uploads.find(({ file }) => file.size > IMPORT_FILE_MAX_BYTES)
  if (large) {
    const cap = IMPORT_FILE_MAX_BYTES / MIB
    return `${large.path} is larger than ${cap} MiB. An import takes files up to ${cap} MiB.`
  }
  const total = uploads.reduce((sum, { file }) => sum + file.size, 0)
  if (total > IMPORT_TOTAL_MAX_BYTES) {
    return `This import is larger than ${IMPORT_TOTAL_MAX_BYTES / MIB} MiB. Import fewer files at a time.`
  }
  return null
}

/**
 * The files that the server gave a new name, or null when there are none.
 * `renamed` maps each WRITTEN path to the path that was asked for (Task 4):
 * two files of one import can ask for the same path.
 */
export function renamedMessage(renamed: Record<string, string>): string | null {
  const pairs = Object.entries(renamed)
  if (pairs.length === 0) return null
  return `Renamed: ${pairs.map(([written, asked]) => `${asked} → ${written}`).join(', ')}.`
}

/** The toast after an import into the folder `into`. */
export function importedMessage(count: number, into: string, renamed: Record<string, string>): string {
  const head = `Imported ${count} file${count === 1 ? '' : 's'} into ${into}/.`
  const names = renamedMessage(renamed)
  return names ? `${head} ${names}` : head
}
```

`frontend/src/files/canvasLinks.ts`:

```ts
import type { NodeView } from '../api/types'
import { primaryFilePath } from '../inspector/displayPath'

/** The node that shows the file `path`: an Input or a Script on the file, an
 *  agent on its `soul.md`, a stage on its `rules.md`, an Output on the file
 *  it resolves to. Undefined when no node shows it. */
export function nodeForPath(nodes: NodeView[], path: string): NodeView | undefined {
  return nodes.find((node) => primaryFilePath(node) === path)
}

/** The Input node on `path` (R12: deleting its file removes it too). */
export function inputNodeFor(nodes: NodeView[], path: string): NodeView | undefined {
  return nodes.find((node) => node.type === 'input' && node.path === path)
}
```

`frontend/src/time.ts`:

```ts
// Times as the panels show them: local time, the 24-hour clock, English
// month names. One module, so the Files panel, the Runs panel, the Console
// and the project status say a time the same way.

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

const two = (value: number) => String(value).padStart(2, '0')

function parse(iso: string): Date | null {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? null : date
}

function sameDay(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate()
}

function dayBefore(now: Date): Date {
  const day = new Date(now)
  day.setDate(day.getDate() - 1)
  return day
}

/** "09:05:07": the time column of the Console. */
export function formatClock(iso: string): string {
  const date = parse(iso)
  return date ? `${two(date.getHours())}:${two(date.getMinutes())}:${two(date.getSeconds())}` : ''
}

/** "Today", "Yesterday", "12 Sep", or "12 Sep 2025" in another year. */
export function formatDay(iso: string, now: Date): string {
  const date = parse(iso)
  if (!date) return ''
  if (sameDay(date, now)) return 'Today'
  if (sameDay(date, dayBefore(now))) return 'Yesterday'
  const day = `${date.getDate()} ${MONTHS[date.getMonth()]}`
  return date.getFullYear() === now.getFullYear() ? day : `${day} ${date.getFullYear()}`
}

/** "10:42" today, "Yesterday 17:48", else the day as `formatDay` says it. */
export function formatWhen(iso: string, now: Date): string {
  const date = parse(iso)
  if (!date) return ''
  const time = `${two(date.getHours())}:${two(date.getMinutes())}`
  if (sameDay(date, now)) return time
  if (sameDay(date, dayBefore(now))) return `Yesterday ${time}`
  return formatDay(iso, now)
}

/** "12 s", "4 min", "1 h 5 min". */
export function formatDuration(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000))
  if (seconds < 60) return `${seconds} s`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes} min`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest === 0 ? `${hours} h` : `${hours} h ${rest} min`
}
```

`frontend/src/ui/menu.ts`:

```ts
import { useEffect, type KeyboardEvent, type RefObject } from 'react'

// The keyboard of a menu (Menu.md): the arrow keys, Home and End move,
// Escape closes and gives focus back, Tab closes. An item with
// `aria-disabled="true"` keeps its tooltip and gets no focus.
const ITEM = [
  '[role="menuitem"]:not([aria-disabled="true"])',
  '[role="menuitemradio"]:not([aria-disabled="true"])',
].join(', ')

export function menuItems(menu: HTMLElement | null): HTMLElement[] {
  return Array.from(menu?.querySelectorAll<HTMLElement>(ITEM) ?? [])
}

export function focusFirstItem(menu: HTMLElement | null): void {
  menuItems(menu)[0]?.focus()
}

/**
 * `close(true)`: Escape, so the caller gives focus back to the button that
 * opened the menu. `close(false)`: Tab, and focus goes on as usual. A key
 * that this function uses does not go further, so a document listener
 * (the Esc of the Assistant panel) does not also see it.
 */
export function onMenuKeyDown(
  event: KeyboardEvent<HTMLElement>,
  menu: HTMLElement | null,
  close: (restoreFocus: boolean) => void,
): void {
  const items = menuItems(menu)
  const at = items.indexOf(document.activeElement as HTMLElement)
  const moveTo = (index: number) => items[(index + items.length) % items.length]?.focus()
  switch (event.key) {
    case 'ArrowDown':
      moveTo(at + 1)
      break
    case 'ArrowUp':
      moveTo(at < 0 ? items.length - 1 : at - 1)
      break
    case 'Home':
      moveTo(0)
      break
    case 'End':
      moveTo(items.length - 1)
      break
    case 'Escape':
      close(true)
      break
    case 'Tab':
      close(false)
      return
    default:
      return
  }
  event.preventDefault()
  event.stopPropagation()
}

/** Closes a menu or a popover when the user presses outside it. */
export function useDismiss(ref: RefObject<HTMLElement | null>, open: boolean, onDismiss: () => void): void {
  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: PointerEvent) => {
      if (!ref.current?.contains(event.target as Node)) onDismiss()
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [ref, open, onDismiss])
}
```

`frontend/src/ui/dialog.ts`:

```ts
import type { KeyboardEvent } from 'react'

const FOCUSABLE = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

/** The keyboard of a dialog (Dialog.md): Escape is the safe choice, and Tab
 *  keeps focus in the dialog. */
export function onDialogKeyDown(event: KeyboardEvent<HTMLElement>, dialog: HTMLElement | null, onEscape: () => void): void {
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    onEscape()
    return
  }
  if (event.key !== 'Tab' || !dialog) return
  const items = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE))
  if (items.length === 0) return
  const first = items[0]
  const last = items[items.length - 1]
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}
```

`frontend/src/ui/Segmented.tsx`:

```tsx
import { useRef, type KeyboardEvent, type ReactNode } from 'react'

export interface SegmentOption<T extends string> {
  value: T
  label: ReactNode
  /** The tooltip and the accessible name of a segment that shows only an icon. */
  title?: string
}

/**
 * A segmented control (SegmentedControl.md): two to five choices, one
 * selected. The arrow keys move the choice; Tab leaves the control.
 */
export function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: T
  options: SegmentOption<T>[]
  onChange: (value: T) => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const step =
      event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : event.key === 'ArrowLeft' || event.key === 'ArrowUp' ? -1 : 0
    if (step === 0) return
    event.preventDefault()
    const at = options.findIndex((option) => option.value === value)
    const next = (at + step + options.length) % options.length
    onChange(options[next].value)
    ref.current?.querySelectorAll<HTMLButtonElement>('button')[next]?.focus()
  }
  return (
    <div ref={ref} className="wc-seg" role="radiogroup" aria-label={label} onKeyDown={onKeyDown}>
      {options.map((option) => {
        const checked = option.value === value
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={checked}
            aria-label={option.title}
            title={option.title}
            tabIndex={checked ? 0 : -1}
            onClick={() => onChange(option.value)}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}
```

`frontend/src/store/canvasStore.ts` — the changed parts:

```ts
interface CanvasState {
  projectId: string | null
  nodes: NodeView[]
  edges: EdgeView[]
  /** Files under `files/` that no node shows: the "Not on canvas" mark. */
  notOnCanvas: string[]
  /** Files of the latest run of each kind that nothing declared: the
   *  "Not declared" mark. */
  notDeclared: string[]
  seq: number
  connection: Connection
  dragPositions: Record<string, XY>
  selectedNodeId: string | null
  fileChanges: Record<string, number>
  /**
   * A counter for each folder, moved by each `file.changed` frame for a
   * path under it (at any depth). The Files panel reads one folder's
   * counter (`folderChangeSeq`), so a write in another folder does not
   * read that folder again. A folder that appears deep in a tree moves the
   * counters of the folders above it too.
   */
  dirChanges: Record<string, number>
  fileTick: number
  /** The last "Show on canvas": the node to select, and the top-level node
   *  to bring into view (an agent for a stage or an Output row). */
  reveal: { nodeId: string; centerId: string; tick: number } | null
  reset: () => void
  replaceFromServer: (view: ProjectView, seq?: number) => void
  resync: (view: ProjectView) => void
  applyEvent: (event: WsEvent) => void
  setDragPosition: (id: string, position: XY) => void
  setConnection: (connection: Connection) => void
  select: (id: string | null) => void
  revealNode: (id: string) => void
}

const EMPTY = {
  projectId: null,
  nodes: [] as NodeView[],
  edges: [] as EdgeView[],
  notOnCanvas: [] as string[],
  notDeclared: [] as string[],
  seq: 0,
  connection: 'closed' as Connection,
  dragPositions: {} as Record<string, XY>,
  selectedNodeId: null as string | null,
  fileChanges: {} as Record<string, number>,
  dirChanges: {} as Record<string, number>,
  fileTick: 0,
  reveal: null as CanvasState['reveal'],
}

/** The folders above `path`, nearest first, the project root ('') last. */
function foldersAbove(path: string): string[] {
  const folders: string[] = []
  for (let slash = path.lastIndexOf('/'); slash > 0; slash = path.lastIndexOf('/', slash - 1)) {
    folders.push(path.slice(0, slash))
  }
  folders.push('')
  return folders
}
```

In the store body, `reset` becomes `set({ ...EMPTY, dragPositions: {}, fileChanges: {}, dirChanges: {} })`; `replaceFromServer` sets `notOnCanvas: view.not_on_canvas, notDeclared: view.not_declared` in place of `unplaced: view.unplaced`; the `file.changed` branch of `applyEvent` becomes:

```ts
    } else if (event.type === 'file.changed') {
      const { path } = event.payload as FileChangedPayload
      set((state) => {
        const tick = state.fileTick + 1
        const dirChanges = { ...state.dirChanges }
        for (const folder of foldersAbove(path)) dirChanges[folder] = tick
        return { seq: event.seq, fileTick: tick, fileChanges: { ...state.fileChanges, [path]: tick }, dirChanges }
      })
```

and add the action and the selector:

```ts
  revealNode: (id) =>
    set((state) => {
      const node = state.nodes.find((candidate) => candidate.id === id)
      if (!node) return state
      const row = (node.type === 'stage' || node.type === 'output') && node.parent
      return {
        selectedNodeId: id,
        reveal: { nodeId: id, centerId: row ? (node.parent as string) : id, tick: (state.reveal?.tick ?? 0) + 1 },
      }
    }),
```

```ts
/**
 * The selector of the Files panel: a number that moves when something in
 * `folder` (at any depth) changed, or when `folder` or a folder above it
 * was written or deleted. A primitive, so a change elsewhere does not
 * render the panel again.
 */
export const folderChangeSeq =
  (folder: string) =>
  (state: CanvasState): number => {
    let sum = state.dirChanges[folder] ?? 0
    const parts = folder.split('/').filter(Boolean)
    for (let depth = 1; depth <= parts.length; depth += 1) sum += state.fileChanges[parts.slice(0, depth).join('/')] ?? 0
    return sum
  }
```

`frontend/src/canvas/Canvas.tsx` — add the imports:

```ts
import { scopeOf } from '../files/fileScopes'
import { checkImportCaps, collectDroppedFiles, FILE_DRAG_TYPE, renamedMessage } from '../files/transfer'
```

Add after `const liveAgents = …` (:79):

```ts
  // "Show on canvas" from the Files panel: select the node and bring its
  // top-level node into view. The tick makes a second request for the same
  // node move the view again.
  const reveal = useCanvasStore((s) => s.reveal)
  useEffect(() => {
    if (!reveal) return
    rf.fitView({ nodes: [{ id: reveal.centerId }], duration: 200, maxZoom: 1.2, padding: 0.4 })
  }, [reveal, rf])
```

Replace the start of `onDrop` (:326-344) with:

```ts
      const position = rf.screenToFlowPosition({ x: event.clientX, y: event.clientY })

      // Files or folders from the desktop: they go into files/, and each
      // file gets an Input node (SPEC §4, R9). `collectDroppedFiles` reads
      // the drop before it waits, as the browser empties it after this event.
      if (event.dataTransfer.files.length > 0) {
        collectDroppedFiles(event.dataTransfer)
          .then((uploads) => {
            const refusal = checkImportCaps(uploads)
            if (refusal) {
              pushToast({ kind: 'error', message: refusal })
              return
            }
            return api.importFiles(projectId, uploads, { place: position }).then((res) => {
              replaceFromServer(res.project)
              const renamed = renamedMessage(res.renamed)
              if (renamed) pushToast({ kind: 'info', message: renamed })
            })
          })
          .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
        return
      }

      // A file from the Files panel: a file under files/ gets an Input node.
      const filePath = event.dataTransfer.getData(FILE_DRAG_TYPE)
      if (filePath) {
        if (scopeOf(filePath) !== 'inputs') {
          pushToast({ kind: 'error', message: 'Only a file under files/ can become an Input node.' })
          return
        }
        submit(api.placeFile(projectId, filePath, position))
        return
      }
```

and add `replaceFromServer` to the dependency list of `onDrop` (:393).

`frontend/src/canvas/nodes/AgentNode.tsx` — the promote sends one entry; the server appends it under its lock (R11). Replace :12 with `import { nameInRun } from '../outputs'` and the call at :190-194 with:

```ts
    api
      .updateAgentSettings(projectId, slug, { append_output: { name, description: '', pin: null } })
```

and change the comment at :169-171 to: `// One promote at a time: a second click before the answer would add the same name again, and the server refuses a name that is in the template.`

`frontend/src/assistant/Composer.tsx` — delete `UNPLACED_DRAG_TYPE` (:22); import `FILE_DRAG_TYPE` and `filesToUploads` from `'../files/transfer'`; the upload call (:172) becomes `api.importFiles(projectId, filesToUploads(files), { place: { x: 80, y: 80 } })`; the drop (:368-369) becomes:

```ts
    const path = event.dataTransfer.getData(FILE_DRAG_TYPE)
    if (path) addAttachments([path])
```

The Palette's Input click (Task 8, R21): change its `api.importFiles(projectId, files, center)` to `api.importFiles(projectId, filesToUploads(files), { place: center })`.

`frontend/src/windows/paths.ts` — delete `isRunFile` and its comment (:1-16) and the `parseRunPath` import. `frontend/src/windows/FileWindow.tsx:15` imports `isRecord` from `'../files/fileScopes'` in place of `isRunFile`, and :264 becomes `readOnly={isRecord(path) || isEnvironmentLog(path)}`.

Comments: `frontend/src/runPath.ts:4-6` names `canvas/outputs.ts`'s `nameInRun` and `files/fileScopes.ts`'s `isRecord` (not `runFileEntry` and `isRunFile`). `frontend/src/inspector/Inspector.tsx:153` ends "(stage outputs, the Files panel, run links)". `frontend/src/runs/RunLinks.tsx:14` names `isRecord`.

Delete `frontend/src/canvas/UnplacedTray.tsx`, `frontend/src/canvas/unplaced.ts`, `frontend/src/canvas/unplaced.test.ts`. In `frontend/src/app.css` delete the block "Unplaced-files tray (SPEC §12)" (`.unplaced-tray`, `.unplaced-tray-hint`, `.unplaced-tray-list`, `.unplaced-tray-list li`, `.unplaced-tray-list li:hover`, `.unplaced-tray-list li[draggable='true']`, `.unplaced-tray-run-file`) and the selector `.unplaced-tray-empty` from the two lists of empty states (`.inspector-empty, .history-empty, …` and their `::before`).

- [ ] **Step 4: Run the tests**

Run: `cd frontend && npx vitest run src/files src/time.test.ts src/store/canvasStore.test.ts src/api/client.test.ts src/canvas/nodes/AgentNode.test.tsx src/api/ws.test.ts src/windows/paths.test.ts`
Expected: PASS.

Then: `cd frontend && npm test && npm run lint && npm run build` → PASS, and this grep returns nothing:

```bash
cd frontend && grep -rn -i "unplaced\|UnplacedTray\|wocai-unplaced\|runFileEntry\|isRunFile" src e2e
```

- [ ] **Step 5: Commit**

```bash
git add -A frontend
git commit -m "9: data layer of the Files panel; canvas drop and promote by append_output; the tray goes

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```


#### Task 9b: The Files panel, its menu and the import from another project

**Files:**
- Create: `frontend/src/files/filesStore.ts`, `frontend/src/files/format.ts`, `frontend/src/files/useFolderListing.ts`, `frontend/src/files/useScopeIndex.ts`, `frontend/src/files/FileTree.tsx`, `frontend/src/files/FileTiles.tsx`, `frontend/src/files/FileMenu.tsx`, `frontend/src/files/FileImport.tsx`, `frontend/src/files/FileManager.tsx`
- Modify: `frontend/src/api/types.ts:42-44` (`ProjectSummary`, `ProjectStatus`), `frontend/src/shell/Layout.tsx` (the `files` entry of the `components` map), `frontend/src/App.tsx:53-138` (reset the Files store with the project), `frontend/src/app.css` (Files panel rules; design-system primitives)
- Test: `frontend/src/files/FileManager.test.tsx`, `frontend/src/files/FileMenu.test.tsx`, `frontend/src/files/FileImport.test.tsx`

- [ ] **Step 1: Write the failing tests**

`frontend/src/files/FileManager.test.tsx`:

```tsx
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { ListingEntry, MutationResponse } from '../api/types'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { FileManager } from './FileManager'
import { useFilesStore } from './filesStore'
import { FILE_DRAG_TYPE } from './transfer'

const entry = (path: string, kind: 'file' | 'dir' = 'file'): ListingEntry => ({
  name: path.slice(path.lastIndexOf('/') + 1),
  path,
  kind,
  size: kind === 'file' ? 2048 : null,
  modified_at: '2026-10-01T10:00:00Z',
  items: kind === 'dir' ? 1 : null,
})

const listings: Record<string, ListingEntry[]> = {
  files: [entry('files/data.csv'), entry('files/placed.txt'), entry('files/notes', 'dir')],
  'files/notes': [entry('files/notes/deep.md')],
  agents: [entry('agents/a', 'dir')],
  'agents/a': [entry('agents/a/runs', 'dir')],
  'agents/a/runs': [entry('agents/a/runs/r1', 'dir')],
  'agents/a/runs/r1': [entry('agents/a/runs/r1/report.md'), entry('agents/a/runs/r1/scratch.py')],
  environment: [],
}

const mutation = (renamed: Record<string, string> = {}): MutationResponse => ({
  project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_declared: [] },
  edge_id: null,
  node_id: null,
  renamed,
})

const tile = (name: string) => screen.getByText(name).closest('[role="option"]') as HTMLElement

beforeEach(() => {
  vi.spyOn(api, 'listFolder').mockImplementation(async (_p, path) => {
    const entries = listings[path]
    if (!entries) throw new ApiError(404, 'not_found', `${path} does not exist`)
    return { path, entries }
  })
  vi.spyOn(api, 'readRange').mockResolvedValue({ path: 'x', offset: 0, end: 4, size: 4, text: 'a,b\n' })
  useCanvasStore.getState().reset()
  useCanvasStore.setState({
    projectId: 'demo',
    notOnCanvas: ['files/data.csv', 'files/notes/deep.md'],
    notDeclared: ['agents/a/runs/r1/scratch.py'],
  })
  useFilesStore.getState().reset()
  useToastStore.getState().reset()
  useAppStore.setState({ runtime: null })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FileManager', () => {
  it('shows the two scopes and opens on files/', async () => {
    render(<FileManager projectId="demo" />)
    expect(await screen.findByText('data.csv')).toBeTruthy()
    expect(screen.getByText('Inputs')).toBeTruthy()
    expect(screen.getByText('Workflow')).toBeTruthy()
    expect(api.listFolder).toHaveBeenCalledWith('demo', 'files')
  })

  it('marks a file under files/ that no node shows: Not on canvas', async () => {
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    expect(within(tile('data.csv')).getByTitle('Not on canvas')).toBeTruthy()
    expect(within(tile('placed.txt')).queryByTitle('Not on canvas')).toBeNull()
  })

  it('the filter "Not on canvas" lists only those files, from every folder of the scope', async () => {
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    fireEvent.click(screen.getByRole('radio', { name: 'Not on canvas' }))
    expect(screen.getByText('data.csv')).toBeTruthy()
    expect(screen.getByText('deep.md')).toBeTruthy()
    expect(screen.queryByText('placed.txt')).toBeNull()
  })

  it('search stays inside the scope', async () => {
    const indexSpy = vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => ({
      root,
      truncated: false,
      paths: root === 'files' ? ['files/data.csv', 'files/notes/report.md'] : ['agents/a/report.md'],
    }))
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search Inputs' }), { target: { value: 'report' } })
    expect(await screen.findByText('report.md')).toBeTruthy()
    expect(screen.getAllByText('report.md')).toHaveLength(1)
    expect(indexSpy).toHaveBeenCalledWith('demo', 'files')
    expect(indexSpy).not.toHaveBeenCalledWith('demo', 'agents')
  })

  it('a run folder is a record: Import, Rename and Delete are disabled; a file nothing declared is marked', async () => {
    useFilesStore.setState({ folder: 'agents/a/runs/r1' })
    render(<FileManager projectId="demo" />)
    await screen.findByText('report.md')
    expect(screen.getByRole('button', { name: 'Import' }).getAttribute('aria-disabled')).toBe('true')
    expect(within(tile('scratch.py')).getByTitle('Not declared')).toBeTruthy()
    fireEvent.contextMenu(tile('report.md'))
    const menu = screen.getByRole('menu')
    expect(within(menu).getByRole('menuitem', { name: 'Rename…' }).getAttribute('aria-disabled')).toBe('true')
    expect(within(menu).getByRole('menuitem', { name: 'Delete' }).getAttribute('aria-disabled')).toBe('true')
  })

  it('a tile drags its project-relative path', async () => {
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    const setData = vi.fn()
    fireEvent.dragStart(tile('data.csv'), { dataTransfer: { setData, effectAllowed: '' } })
    expect(setData).toHaveBeenCalledWith(FILE_DRAG_TYPE, 'files/data.csv')
  })

  it('files from this computer go into the current folder, and the toast names a renamed file', async () => {
    const importSpy = vi.spyOn(api, 'importFiles').mockResolvedValue(mutation({ 'files/data (2).csv': 'files/data.csv' }))
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    const file = new File(['x'], 'data.csv')
    fireEvent.change(screen.getByLabelText('Import files from this computer'), { target: { files: [file] } })
    await waitFor(() => expect(importSpy).toHaveBeenCalledWith('demo', [{ file, path: 'data.csv' }], { into: 'files' }))
    await waitFor(() =>
      expect(useToastStore.getState().toasts[0]?.message).toBe(
        'Imported 1 file into files/. Renamed: files/data.csv → files/data (2).csv.',
      ),
    )
  })

  it('goes up to the nearest folder when its folder is deleted', async () => {
    useFilesStore.setState({ folder: 'agents/a/runs/gone' })
    render(<FileManager projectId="demo" />)
    await waitFor(() => expect(useFilesStore.getState().folder).toBe('agents/a/runs'))
    expect(await screen.findByRole('option', { name: /r1/ })).toBeTruthy()
  })
})
```

`frontend/src/files/FileMenu.test.tsx`:

```tsx
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { MutationResponse, NodeView } from '../api/types'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { FileMenu } from './FileMenu'

const mutation: MutationResponse = {
  project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_declared: [] },
  edge_id: null,
  node_id: null,
  renamed: {},
}

const input: NodeView = {
  id: 'n1',
  type: 'input',
  label: 'data.csv',
  path: 'files/data.csv',
  status: 'ok',
  description: null,
  parent: null,
  pin: null,
  position: { x: 0, y: 0 },
  resolved_path: null,
  template_error: null,
}

const target = (path: string) => ({ path, kind: 'file' as const, x: 10, y: 10 })

beforeEach(() => {
  useCanvasStore.getState().reset()
  useCanvasStore.setState({ projectId: 'demo', nodes: [input], notDeclared: ['agents/a/runs/r1/out/report.md'] })
  useAppStore.setState({ runtime: null })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FileMenu', () => {
  it('promotes a file that nothing declared: it sends append_output (R11)', () => {
    const spy = vi.spyOn(api, 'updateAgentSettings').mockResolvedValue(mutation)
    render(<FileMenu projectId="demo" target={target('agents/a/runs/r1/out/report.md')} onClose={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Promote to output template' }))
    expect(spy).toHaveBeenCalledWith('demo', 'a', {
      append_output: { name: 'out/report.md', description: '', pin: null },
    })
  })

  it('offers no promote for a file that is declared', () => {
    render(<FileMenu projectId="demo" target={target('agents/a/runs/r1/final.md')} onClose={() => {}} />)
    expect(screen.queryByRole('menuitem', { name: 'Promote to output template' })).toBeNull()
  })

  it('deletes a file that an Input node shows together with its node: delete_backing (R12)', () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const remove = vi.spyOn(api, 'removeNode').mockResolvedValue(mutation)
    const deleteFile = vi.spyOn(api, 'deleteFile')
    render(<FileMenu projectId="demo" target={target('files/data.csv')} onClose={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Delete' }))
    expect(window.confirm).toHaveBeenCalledWith('Delete data.csv? Its Input node goes too. You can undo this.')
    expect(remove).toHaveBeenCalledWith('demo', 'n1', true)
    expect(deleteFile).not.toHaveBeenCalled()
  })

  it('deletes a file with no node through the file route', () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const deleteFile = vi.spyOn(api, 'deleteFile').mockResolvedValue(mutation)
    render(<FileMenu projectId="demo" target={target('files/other.txt')} onClose={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Delete' }))
    expect(deleteFile).toHaveBeenCalledWith('demo', 'files/other.txt')
  })

  it('renames a file in its folder', () => {
    vi.spyOn(window, 'prompt').mockReturnValue('new.csv')
    const move = vi.spyOn(api, 'moveFile').mockResolvedValue(mutation)
    render(<FileMenu projectId="demo" target={target('files/data.csv')} onClose={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Rename…' }))
    expect(move).toHaveBeenCalledWith('demo', 'files/data.csv', 'files/new.csv')
  })

  it('shows the node of a file on the canvas, and is disabled when no node shows it', () => {
    const { unmount } = render(<FileMenu projectId="demo" target={target('files/data.csv')} onClose={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Show on canvas' }))
    expect(useCanvasStore.getState().reveal).toMatchObject({ nodeId: 'n1', centerId: 'n1' })
    unmount()
    render(<FileMenu projectId="demo" target={target('files/other.txt')} onClose={() => {}} />)
    expect(screen.getByRole('menuitem', { name: 'Show on canvas' }).getAttribute('aria-disabled')).toBe('true')
  })

  it('closes on Escape and asks to give focus back', () => {
    const onClose = vi.fn()
    render(<FileMenu projectId="demo" target={target('files/data.csv')} onClose={onClose} />)
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    expect(onClose).toHaveBeenCalledWith(true)
  })
})
```

`frontend/src/files/FileImport.test.tsx`:

```tsx
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { MutationResponse, ProjectSummary } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { FileImport } from './FileImport'

const summary = (id: string): ProjectSummary => ({
  id,
  changed_at: null,
  status: {
    kind: 'idle',
    run_kind: null,
    agent: null,
    stage: null,
    stage_index: null,
    stage_count: null,
    started_at: null,
    ended_at: null,
    assistant_working: false,
  },
})

const mutation: MutationResponse = {
  project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_declared: [] },
  edge_id: null,
  node_id: null,
  renamed: {},
}

beforeEach(() => {
  useCanvasStore.getState().reset()
  vi.spyOn(api, 'listProjects').mockResolvedValue({ projects: [summary('demo'), summary('other')] })
  vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => ({
    root,
    truncated: false,
    paths:
      root === 'files'
        ? ['files/a.csv']
        : ['agents/x/soul.md', 'agents/x/runs/r1/run.json', 'agents/x/runs/r1/out.md', 'agents/x/workspace/t.py'],
  }))
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FileImport', () => {
  it('lists only the other projects, and only the files that can be imported', async () => {
    render(<FileImport projectId="demo" folder="files" onClose={() => {}} />)
    fireEvent.click(await screen.findByRole('button', { name: 'other' }))
    expect(screen.queryByRole('button', { name: 'demo' })).toBeNull()
    expect(await screen.findByRole('checkbox', { name: /a\.csv/ })).toBeTruthy()
    expect(screen.getByRole('checkbox', { name: /out\.md/ })).toBeTruthy()
    expect(screen.getByRole('checkbox', { name: /t\.py/ })).toBeTruthy()
    expect(screen.queryByRole('checkbox', { name: /soul\.md/ })).toBeNull()
    expect(screen.queryByRole('checkbox', { name: /run\.json/ })).toBeNull()
  })

  it('imports the checked files into the chosen folder, in one call', async () => {
    const spy = vi.spyOn(api, 'importFromProject').mockResolvedValue(mutation)
    const onClose = vi.fn()
    render(<FileImport projectId="demo" folder="files" onClose={onClose} />)
    fireEvent.click(await screen.findByRole('button', { name: 'other' }))
    fireEvent.click(await screen.findByRole('checkbox', { name: /a\.csv/ }))
    fireEvent.click(screen.getByRole('checkbox', { name: /out\.md/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Import 2 files' }))
    expect(spy).toHaveBeenCalledWith('demo', {
      source: 'other',
      paths: ['files/a.csv', 'agents/x/runs/r1/out.md'],
      into: 'files',
    })
    await waitFor(() => expect(onClose).toHaveBeenCalled())
  })

  it('takes the current folder as the target when it can take an import', async () => {
    render(<FileImport projectId="demo" folder="agents/a/workspace" onClose={() => {}} />)
    expect((screen.getByLabelText('Into') as HTMLSelectElement).value).toBe('agents/a/workspace')
    render(<FileImport projectId="demo" folder="agents/a/runs/r1" onClose={() => {}} />)
    expect((screen.getAllByLabelText('Into')[1] as HTMLSelectElement).value).toBe('files')
  })
})
```

Note: `ProjectSummary` has `status` and `changed_at` from Task 6. This task adds the `ProjectSummary` and `ProjectStatus` exports to `frontend/src/api/types.ts` (Step 3); Task 13 uses them.

- [ ] **Step 2: Run to see them fail**

Run: `cd frontend && npx vitest run src/files/FileManager.test.tsx src/files/FileMenu.test.tsx src/files/FileImport.test.tsx`
Expected: FAIL (`Cannot find module './FileManager'`, `'./FileMenu'`, `'./FileImport'`, `'./filesStore'`).

- [ ] **Step 3: Implement**

`frontend/src/api/types.ts` — replace the comment and the aliases of `ProjectListView` and `ProjectIdView` (:42-44) with:

```ts
/** `GET /projects`: each project with its status and its last change
 *  (Phase 9, R14), and the `{id}` a create or rename answers with. */
export type ProjectListView = Wire<components['schemas']['ProjectListView']>
export type ProjectSummary = Wire<components['schemas']['ProjectSummary']>
export type ProjectStatus = Wire<components['schemas']['ProjectStatus']>
export type ProjectIdView = components['schemas']['ProjectIdView']
```

`frontend/src/files/filesStore.ts`:

```ts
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
```

`frontend/src/files/format.ts`:

```ts
/** "812 B", "2.0 KB", "14 MB". */
export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB']
  let value = bytes / 1024
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`
}

/** The lower-case extension of a name, or '' (a dot file has none). */
export function extensionOf(name: string): string {
  const dot = name.lastIndexOf('.')
  return dot <= 0 ? '' : name.slice(dot + 1).toLowerCase()
}

export function itemsLabel(count: number): string {
  return `${count} item${count === 1 ? '' : 's'}`
}
```

`frontend/src/files/useFolderListing.ts`:

```ts
import { useEffect, useRef, useState } from 'react'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { FolderListing } from '../api/types'
import { folderChangeSeq, useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'

/** A burst of writes (a run, an import) makes one read of the folder. */
export const LISTING_DEBOUNCE_MS = 250

interface Result {
  key: string
  listing: FolderListing | null
  missing: boolean
  failed: boolean
}

export interface FolderState {
  listing: FolderListing | null
  /** The folder is not there (404): it was deleted, or not made yet. */
  missing: boolean
  failed: boolean
  reload: () => void
}

/**
 * One folder of the project, read again after each change under it. The
 * last listing stays on the screen while the next one loads, so the panel
 * does not flash. The first read of a folder goes at once; a read after a
 * change waits 250 ms.
 */
export function useFolderListing(projectId: string, folder: string): FolderState {
  const changes = useCanvasStore(folderChangeSeq(folder))
  const pushToast = useToastStore((s) => s.push)
  const [tick, setTick] = useState(0)
  const [result, setResult] = useState<Result | null>(null)
  const lastKey = useRef<string | null>(null)
  const key = `${projectId}\n${folder}`

  useEffect(() => {
    let cancelled = false
    const delay = lastKey.current === key ? LISTING_DEBOUNCE_MS : 0
    lastKey.current = key
    const timer = setTimeout(() => {
      api.listFolder(projectId, folder).then(
        (listing) => {
          if (!cancelled) setResult({ key, listing, missing: false, failed: false })
        },
        (failure: unknown) => {
          if (cancelled) return
          if (failure instanceof ApiError && failure.status === 404) {
            setResult({ key, listing: null, missing: true, failed: false })
            return
          }
          pushToast({ kind: 'error', message: errorMessage(failure) })
          setResult((previous) => ({
            key,
            listing: previous?.key === key ? previous.listing : null,
            missing: false,
            failed: true,
          }))
        },
      )
    }, delay)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [projectId, folder, key, changes, tick, pushToast])

  const current = result?.key === key ? result : null
  return {
    listing: current?.listing ?? null,
    missing: current?.missing ?? false,
    failed: current?.failed ?? false,
    reload: () => setTick((value) => value + 1),
  }
}
```

`frontend/src/files/useScopeIndex.ts`:

```ts
import { useEffect, useRef, useState } from 'react'

import { api } from '../api/client'
import { useCanvasStore } from '../store/canvasStore'
import { scopeRoots, type Scope } from './fileScopes'
import { LISTING_DEBOUNCE_MS } from './useFolderListing'

/**
 * Every file of a scope, for the search of the Files panel: the server's
 * file index of each root of the scope (at most 5,000 paths each). Read only
 * while `enabled` (a search is typed), and read again after a change in the
 * project while the search stays.
 */
export function useScopeIndex(
  projectId: string,
  scope: Scope,
  enabled: boolean,
): { paths: string[] | null; truncated: boolean } {
  const tick = useCanvasStore((s) => (enabled ? s.fileTick : 0))
  const [result, setResult] = useState<{ key: string; paths: string[]; truncated: boolean } | null>(null)
  const lastKey = useRef<string | null>(null)
  const key = `${projectId}\n${scope}`

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    const delay = lastKey.current === key ? LISTING_DEBOUNCE_MS : 0
    lastKey.current = key
    const timer = setTimeout(() => {
      Promise.all(
        scopeRoots[scope].map((root) =>
          api.fileIndex(projectId, root).catch(() => ({ root, paths: [] as string[], truncated: false })),
        ),
      ).then((indexes) => {
        if (cancelled) return
        setResult({ key, paths: indexes.flatMap((index) => index.paths), truncated: indexes.some((index) => index.truncated) })
      })
    }, delay)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [enabled, projectId, scope, key, tick])

  return result?.key === key ? { paths: result.paths, truncated: result.truncated } : { paths: null, truncated: false }
}
```

`frontend/src/files/FileTree.tsx`:

```tsx
import { useState } from 'react'
import { ChevronDown, ChevronRight, Folder } from 'lucide-react'

import { SCOPE_LABELS, scopeRoots } from './fileScopes'
import { useFolderListing } from './useFolderListing'

/**
 * The folder tree on the left of the Files panel (FileManager.md): the
 * Inputs scope, a separator, the Workflow scope. A folder shows its
 * sub-folders when it is open, or when the current folder is in it.
 */
export function FileTree({
  projectId,
  folder,
  onOpenFolder,
}: {
  projectId: string
  folder: string
  onOpenFolder: (folder: string) => void
}) {
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set(['files', 'agents']))
  const toggle = (path: string) =>
    setOpen((current) => {
      const next = new Set(current)
      if (next.has(path)) next.delete(path)
      else next.add(path)
      return next
    })
  const isOpen = (path: string) => open.has(path) || folder.startsWith(`${path}/`)
  const node = (path: string) => (
    <TreeNode
      key={path}
      projectId={projectId}
      path={path}
      depth={0}
      current={folder}
      isOpen={isOpen}
      onToggle={toggle}
      onOpenFolder={onOpenFolder}
    />
  )
  return (
    <nav className="wc-files-tree" aria-label="Folders">
      <div className="wc-tree-label">{SCOPE_LABELS.inputs}</div>
      <ul>{scopeRoots.inputs.map(node)}</ul>
      <div className="wc-tree-sep" role="separator" />
      <div className="wc-tree-label">{SCOPE_LABELS.workflow}</div>
      <ul>{scopeRoots.workflow.map(node)}</ul>
    </nav>
  )
}

interface TreeProps {
  projectId: string
  path: string
  depth: number
  current: string
  isOpen: (path: string) => boolean
  onToggle: (path: string) => void
  onOpenFolder: (folder: string) => void
}

function TreeNode(props: TreeProps) {
  const { path, depth, current, isOpen, onToggle, onOpenFolder } = props
  const expanded = isOpen(path)
  const name = path.slice(path.lastIndexOf('/') + 1)
  const Chevron = expanded ? ChevronDown : ChevronRight
  return (
    <li>
      <div className="wc-list-row wc-tree-row" aria-current={current === path ? 'true' : undefined} style={{ paddingLeft: 4 + depth * 12 }}>
        <button
          type="button"
          className="wc-tree-toggle"
          aria-expanded={expanded}
          aria-label={`${expanded ? 'Close' : 'Open'} the folder ${name}`}
          title={`${expanded ? 'Close' : 'Open'} the folder ${name}`}
          onClick={() => onToggle(path)}
        >
          <Chevron className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
        </button>
        <button type="button" className="wc-tree-name" title={path} onClick={() => onOpenFolder(path)}>
          <Folder className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
          <span>{name}</span>
        </button>
      </div>
      {expanded && <TreeChildren {...props} />}
    </li>
  )
}

function TreeChildren(props: TreeProps) {
  const { listing } = useFolderListing(props.projectId, props.path)
  const folders = listing?.entries.filter((entry) => entry.kind === 'dir') ?? []
  if (folders.length === 0) return null
  return (
    <ul>
      {folders.map((entry) => (
        <TreeNode key={entry.path} {...props} path={entry.path} depth={props.depth + 1} />
      ))}
    </ul>
  )
}
```

`frontend/src/files/FileTiles.tsx`:

```tsx
import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent, type MouseEvent, type ReactNode, type RefObject } from 'react'
import { File as FileIcon, FileCode, FileSpreadsheet, FileText, Folder, Image as ImageIcon } from 'lucide-react'

import { api } from '../api/client'
import type { ListingEntry } from '../api/types'
import { formatWhen } from '../time'
import { isImagePath, splitPath } from '../windows/paths'
import { extensionOf, formatSize, itemsLabel } from './format'
import { FILE_DRAG_TYPE } from './transfer'

/** A larger image shows a glyph, not a thumbnail (R10). */
export const THUMBNAIL_MAX_BYTES = 5_242_880
/** A text thumbnail shows the first 2 KiB of the file (R10). */
export const TEXT_HEAD_BYTES = 2_048

const TEXT_EXTENSIONS = new Set(['py', 'md', 'csv', 'txt', 'json'])
const HEAD_CACHE_LIMIT = 500

// The text heads read in this session, by project, path and version. A
// new version of a file is a new key, so a changed file is read again.
const heads = new Map<string, string>()

function rememberHead(key: string, text: string) {
  if (heads.size >= HEAD_CACHE_LIMIT) heads.delete(heads.keys().next().value as string)
  heads.set(key, text)
}

export interface Marks {
  notOnCanvas: ReadonlySet<string>
  notDeclared: ReadonlySet<string>
}

export interface TileHandlers {
  onSelect: (path: string, additive: boolean) => void
  onOpen: (entry: ListingEntry) => void
  onMenu: (entry: ListingEntry, x: number, y: number, opener: HTMLElement) => void
}

/** The current folder (or the search results) as tiles or as a list. */
export function FileTiles({
  projectId,
  entries,
  view,
  marks,
  selected,
  showFolder,
  handlers,
}: {
  projectId: string
  entries: ListingEntry[]
  view: 'grid' | 'list'
  marks: Marks
  selected: ReadonlySet<string>
  /** Search results come from many folders: the meta line names the folder. */
  showFolder: boolean
  handlers: TileHandlers
}) {
  // eslint-disable-next-line react/purity -- read once per render, not stored
  const now = new Date()
  if (view === 'list') {
    return (
      <ul className="wc-list wc-files-list" role="listbox" aria-label="Files" aria-multiselectable="true">
        {entries.map((entry) => (
          <li key={entry.path} {...itemProps(entry, selected, handlers)} className="wc-list-row">
            <EntryIcon entry={entry} />
            <span className="wc-name">{entry.name}</span>
            <Mark path={entry.path} marks={marks} />
            <span className="wc-meta">{showFolder ? splitPath(entry.path).folder : sizeOf(entry)}</span>
            <span className="wc-meta">{entry.modified_at ? formatWhen(entry.modified_at, now) : ''}</span>
          </li>
        ))}
      </ul>
    )
  }
  return (
    <div className="wc-tiles" role="listbox" aria-label="Files" aria-multiselectable="true">
      {entries.map((entry) => (
        <div key={entry.path} {...itemProps(entry, selected, handlers)} className="wc-asset">
          <Thumb projectId={projectId} entry={entry}>
            <Mark path={entry.path} marks={marks} />
          </Thumb>
          <span className="wc-asset-name">{entry.name}</span>
          <span className="wc-asset-meta">{showFolder ? splitPath(entry.path).folder : sizeOf(entry)}</span>
        </div>
      ))}
    </div>
  )
}

function sizeOf(entry: ListingEntry): string {
  if (entry.kind === 'dir') return entry.items === null ? '' : itemsLabel(entry.items)
  return entry.size === null ? '' : formatSize(entry.size)
}

function itemProps(entry: ListingEntry, selected: ReadonlySet<string>, handlers: TileHandlers) {
  const openMenuAt = (element: HTMLElement) => {
    const box = element.getBoundingClientRect()
    handlers.onMenu(entry, box.left + 8, box.bottom, element)
  }
  return {
    role: 'option',
    'aria-selected': selected.has(entry.path),
    tabIndex: 0,
    title: entry.path,
    draggable: entry.kind === 'file',
    onDragStart: (event: DragEvent<HTMLElement>) => {
      event.dataTransfer.setData(FILE_DRAG_TYPE, entry.path)
      event.dataTransfer.effectAllowed = 'copy'
    },
    onClick: (event: MouseEvent<HTMLElement>) => handlers.onSelect(entry.path, event.shiftKey || event.metaKey || event.ctrlKey),
    onDoubleClick: () => handlers.onOpen(entry),
    onContextMenu: (event: MouseEvent<HTMLElement>) => {
      event.preventDefault()
      handlers.onSelect(entry.path, false)
      handlers.onMenu(entry, event.clientX, event.clientY, event.currentTarget)
    },
    onKeyDown: (event: KeyboardEvent<HTMLElement>) => {
      if (event.key === 'Enter') {
        event.preventDefault()
        handlers.onOpen(entry)
      } else if (event.key === ' ') {
        event.preventDefault()
        handlers.onSelect(entry.path, event.shiftKey || event.metaKey || event.ctrlKey)
      } else if (event.key === 'ContextMenu' || (event.key === 'F10' && event.shiftKey)) {
        event.preventDefault()
        openMenuAt(event.currentTarget)
      }
    },
  } as const
}

function Mark({ path, marks }: { path: string; marks: Marks }) {
  if (marks.notOnCanvas.has(path)) return <span className="wc-mark input" title="Not on canvas" role="img" aria-label="Not on canvas" />
  if (marks.notDeclared.has(path)) return <span className="wc-mark output" title="Not declared" role="img" aria-label="Not declared" />
  return null
}

function EntryIcon({ entry }: { entry: ListingEntry }) {
  const Icon = entry.kind === 'dir' ? Folder : iconFor(extensionOf(entry.name))
  return <Icon className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
}

function iconFor(extension: string) {
  if (extension === 'py' || extension === 'json') return FileCode
  if (extension === 'csv' || extension === 'xlsx') return FileSpreadsheet
  if (extension === 'md' || extension === 'txt' || extension === 'pdf') return FileText
  if (['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg'].includes(extension)) return ImageIcon
  return FileIcon
}

function Thumb({ projectId, entry, children }: { projectId: string; entry: ListingEntry; children: ReactNode }) {
  if (entry.kind === 'dir') {
    return (
      <div className="wc-thumb folder">
        <Folder className="wc-icon" aria-hidden="true" strokeWidth={1.25} />
        {children}
      </div>
    )
  }
  const extension = extensionOf(entry.name)
  const chip = extension ? <span className="wc-ext">{extension.toUpperCase()}</span> : null
  if (isImagePath(entry.path) && entry.size !== null && entry.size <= THUMBNAIL_MAX_BYTES && entry.modified_at) {
    return (
      <div className="wc-thumb">
        <img src={api.rawUrl(projectId, entry.path, entry.modified_at)} alt="" loading="lazy" />
        {chip}
        {children}
      </div>
    )
  }
  if (TEXT_EXTENSIONS.has(extension) && entry.modified_at) {
    return (
      <TextThumb projectId={projectId} entry={entry} extension={extension}>
        {chip}
        {children}
      </TextThumb>
    )
  }
  const Icon = iconFor(extension)
  return (
    <div className="wc-thumb">
      <Icon className="wc-icon" aria-hidden="true" strokeWidth={1.25} />
      {chip}
      {children}
    </div>
  )
}

function lineClass(extension: string, line: string): string | undefined {
  if (extension === 'py') {
    if (/^\s*#/.test(line)) return 'syn-comment'
    if (/^\s*(def|class|import|from)\b/.test(line)) return 'syn-keyword'
  }
  if (extension === 'md' && /^#/.test(line)) return 'syn-keyword'
  return undefined
}

function TextThumb({
  projectId,
  entry,
  extension,
  children,
}: {
  projectId: string
  entry: ListingEntry
  extension: string
  children: ReactNode
}) {
  const ref = useRef<HTMLDivElement>(null)
  const text = useTextHead(projectId, entry.path, entry.modified_at, ref)
  const lines = (text ?? '').split('\n').slice(0, 12)
  return (
    <div className="wc-thumb wc-thumb-text" ref={ref}>
      <pre aria-hidden="true">
        {lines.map((line, index) => (
          <span key={index} className={lineClass(extension, line)}>
            {line}
            {'\n'}
          </span>
        ))}
      </pre>
      {children}
    </div>
  )
}

/** The first 2 KiB of a text file, read once the tile is in view. */
function useTextHead(projectId: string, path: string, version: string, ref: RefObject<HTMLElement | null>): string | null {
  const key = `${projectId}\n${path}\n${version}`
  const [loaded, setLoaded] = useState<{ key: string; text: string } | null>(null)
  useEffect(() => {
    if (heads.has(key)) return
    let cancelled = false
    const load = () =>
      api.readRange(projectId, path, 0, TEXT_HEAD_BYTES).then(
        (range) => {
          rememberHead(key, range.text)
          if (!cancelled) setLoaded({ key, text: range.text })
        },
        () => undefined,
      )
    const element = ref.current
    if (typeof IntersectionObserver === 'undefined' || !element) {
      void load()
      return () => {
        cancelled = true
      }
    }
    const observer = new IntersectionObserver((items) => {
      if (!items.some((item) => item.isIntersecting)) return
      observer.disconnect()
      void load()
    })
    observer.observe(element)
    return () => {
      cancelled = true
      observer.disconnect()
    }
  }, [key, projectId, path, ref])
  return heads.get(key) ?? (loaded?.key === key ? loaded.text : null)
}
```

`frontend/src/files/FileMenu.tsx`:

```tsx
import { useCallback, useEffect, useRef, type ReactNode } from 'react'
import { ArrowUpRight, Crosshair, ExternalLink, FolderOpen, Pencil, PackagePlus, Trash2 } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { MutationResponse } from '../api/types'
import { parseRunPath } from '../runPath'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { focusFirstItem, onMenuKeyDown, useDismiss } from '../ui/menu'
import { vscodeUrl } from '../vscode'
import { splitPath } from '../windows/paths'
import { useOpenWindow } from '../windows/useOpenWindow'
import { inputNodeFor, nodeForPath } from './canvasLinks'
import { isRecord } from './fileScopes'
import { useFilesStore } from './filesStore'

export interface MenuTarget {
  path: string
  kind: 'file' | 'dir'
  /** Where the menu opens, in window coordinates. */
  x: number
  y: number
}

const RECORD = 'A run’s files are records. Delete the run in the Runs panel.'
const FOLDER = 'You cannot rename or delete a folder here.'
const MENU_WIDTH = 240
const MENU_HEIGHT = 260

/**
 * The menu of one file or folder in the Files panel (FileManager.md):
 * Open, Open in VS Code, Show on canvas, Rename, Promote to output
 * template, Delete. Each edit goes through the API, and a user's edit is
 * undoable (one history entry each).
 */
export function FileMenu({
  projectId,
  target,
  onClose,
}: {
  projectId: string
  target: MenuTarget
  /** `true` when focus must go back to the item that opened the menu. */
  onClose: (restoreFocus: boolean) => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const nodes = useCanvasStore((s) => s.nodes)
  const notDeclared = useCanvasStore((s) => s.notDeclared)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const revealNode = useCanvasStore((s) => s.revealNode)
  const runtime = useAppStore((s) => s.runtime)
  const pushToast = useToastStore((s) => s.push)
  const openFolder = useFilesStore((s) => s.openFolder)
  const openWindow = useOpenWindow()
  const dismiss = useCallback(() => onClose(false), [onClose])
  useDismiss(ref, true, dismiss)
  useEffect(() => focusFirstItem(ref.current), [])

  const { path, kind } = target
  const { folder, name } = splitPath(path)
  const record = isRecord(path)
  const node = kind === 'file' ? nodeForPath(nodes, path) : undefined
  const input = kind === 'file' ? inputNodeFor(nodes, path) : undefined
  const run = parseRunPath(path)
  const promotable = kind === 'file' && run !== null && run.rest.length > 0 && notDeclared.includes(path)
  const editBlocked = kind === 'dir' ? FOLDER : record ? RECORD : null
  const vscode = runtime?.container_name
    ? vscodeUrl({ containerName: runtime.container_name, projectsRoot: runtime.projects_root }, projectId, path, kind === 'dir' ? 'folder' : 'file')
    : null

  const submit = (call: Promise<MutationResponse>) => {
    onClose(false)
    call
      .then((res) => replaceFromServer(res.project))
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  const open = () => {
    onClose(false)
    if (kind === 'dir') openFolder(path)
    else openWindow(path)
  }

  const rename = () => {
    const next = window.prompt(`New name for ${name}:`, name)?.trim()
    if (!next || next === name) return
    if (next.includes('/')) {
      pushToast({ kind: 'error', message: 'A name cannot hold "/".' })
      return
    }
    submit(api.moveFile(projectId, path, folder ? `${folder}/${next}` : next))
  }

  const remove = () => {
    const question = input
      ? `Delete ${name}? Its Input node goes too. You can undo this.`
      : `Delete ${name}? You can undo this.`
    if (!window.confirm(question)) return
    submit(input ? api.removeNode(projectId, input.id, true) : api.deleteFile(projectId, path))
  }

  const promote = () => {
    if (!run) return
    submit(api.updateAgentSettings(projectId, run.agent, { append_output: { name: run.rest.join('/'), description: '', pin: null } }))
  }

  const show = () => {
    if (!node) return
    onClose(false)
    revealNode(node.id)
  }

  const left = Math.max(0, Math.min(target.x, window.innerWidth - MENU_WIDTH))
  const top = Math.max(0, Math.min(target.y, window.innerHeight - MENU_HEIGHT))

  return (
    <div
      ref={ref}
      className="wc-menu wc-float wc-file-menu"
      role="menu"
      aria-label={`Actions for ${name}`}
      style={{ left, top }}
      onKeyDown={(event) => onMenuKeyDown(event, ref.current, onClose)}
    >
      <Item icon={<FolderOpen className="wc-icon" aria-hidden="true" strokeWidth={1.5} />} label="Open" onSelect={open} />
      {vscode ? (
        <a className="wc-menu-item" role="menuitem" href={vscode} onClick={() => onClose(false)}>
          <ExternalLink className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
          Open in VS Code
        </a>
      ) : (
        <Item
          icon={<ExternalLink className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
          label="Open in VS Code"
          disabled="Open in VS Code needs the app to run in Docker"
          onSelect={() => undefined}
        />
      )}
      {kind === 'file' && (
        <Item
          icon={<Crosshair className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
          label="Show on canvas"
          disabled={node ? null : 'No node shows this file.'}
          onSelect={show}
        />
      )}
      <Item icon={<Pencil className="wc-icon" aria-hidden="true" strokeWidth={1.5} />} label="Rename…" disabled={editBlocked} onSelect={rename} />
      {promotable && (
        <Item
          icon={<PackagePlus className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
          label="Promote to output template"
          onSelect={promote}
        />
      )}
      <div className="wc-menu-sep" role="separator" />
      <Item
        icon={<Trash2 className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
        label="Delete"
        danger
        disabled={editBlocked}
        onSelect={remove}
      />
      {record && kind === 'file' && (
        <p className="wc-menu-label">
          <ArrowUpRight className="wc-icon sm" aria-hidden="true" strokeWidth={1.5} /> Opens read-only
        </p>
      )}
    </div>
  )
}

function Item({
  icon,
  label,
  disabled = null,
  danger = false,
  onSelect,
}: {
  icon: ReactNode
  label: string
  /** The reason the item is disabled, as its tooltip; null when it works. */
  disabled?: string | null
  danger?: boolean
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      role="menuitem"
      className={`wc-menu-item${danger ? ' danger' : ''}`}
      aria-disabled={disabled ? 'true' : undefined}
      title={disabled ?? undefined}
      onClick={() => {
        if (!disabled) onSelect()
      }}
    >
      {icon}
      {label}
    </button>
  )
}
```

`frontend/src/files/FileImport.tsx`:

```tsx
import { useEffect, useMemo, useRef, useState } from 'react'
import { Check } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { onDialogKeyDown } from '../ui/dialog'
import { splitPath } from '../windows/paths'
import { canImportInto, isImportSource } from './fileScopes'
import { importedMessage } from './transfer'

const SHOWN_LIMIT = 500

/**
 * Import > From another project (FileImport.md): the other projects of the
 * user on the left, the files of the chosen one on the right, with check
 * marks, and the target folder. One import is one history entry. An import
 * copies; the source project does not change.
 */
export function FileImport({ projectId, folder, onClose }: { projectId: string; folder: string; onClose: () => void }) {
  const pushToast = useToastStore((s) => s.push)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const [projects, setProjects] = useState<string[] | null>(null)
  const [source, setSource] = useState<string | null>(null)
  const [checked, setChecked] = useState<ReadonlySet<string>>(() => new Set())
  const [into, setInto] = useState(() => (canImportInto(folder) ? folder : 'files'))
  const [busy, setBusy] = useState(false)
  const dialogRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let cancelled = false
    api.listProjects().then(
      (listing) => {
        if (!cancelled) setProjects(listing.projects.map((project) => project.id).filter((id) => id !== projectId))
      },
      (failure: unknown) => {
        if (cancelled) return
        pushToast({ kind: 'error', message: errorMessage(failure) })
        setProjects([])
      },
    )
    return () => {
      cancelled = true
    }
  }, [projectId, pushToast])

  useEffect(() => {
    dialogRef.current?.querySelector<HTMLElement>('button')?.focus()
  }, [projects])

  const targets = canImportInto(folder) && folder !== 'files' ? ['files', folder] : ['files']

  const pick = (id: string) => {
    setSource(id)
    setChecked(new Set())
  }

  const toggle = (path: string) =>
    setChecked((current) => {
      const next = new Set(current)
      if (next.has(path)) next.delete(path)
      else next.add(path)
      return next
    })

  const submit = () => {
    if (!source || checked.size === 0) return
    setBusy(true)
    const count = checked.size
    api
      .importFromProject(projectId, { source, paths: [...checked], into })
      .then((res) => {
        replaceFromServer(res.project)
        pushToast({ kind: 'info', message: importedMessage(count, into, res.renamed) })
        onClose()
      })
      .catch((failure) => {
        pushToast({ kind: 'error', message: errorMessage(failure) })
        setBusy(false)
      })
  }

  return (
    <div className="wc-scrim wc-import-scrim">
      <div
        ref={dialogRef}
        className="wc-dialog wc-float wc-import"
        role="dialog"
        aria-modal="true"
        aria-labelledby="file-import-title"
        onKeyDown={(event) => onDialogKeyDown(event, dialogRef.current, onClose)}
      >
        <h2 id="file-import-title">Import from another project</h2>
        <p>The files are copied. The other project does not change. Undo removes the copies.</p>
        <div className="wc-import-body">
          <ul className="wc-list wc-import-projects" aria-label="Projects">
            {projects === null && <li className="wc-menu-label">Loading…</li>}
            {projects?.length === 0 && <li className="wc-menu-label">You have no other project.</li>}
            {projects?.map((id) => (
              <li key={id}>
                <button type="button" className="wc-list-row wc-import-project" aria-current={id === source ? 'true' : undefined} onClick={() => pick(id)}>
                  {id}
                </button>
              </li>
            ))}
          </ul>
          {source ? (
            <SourceFiles key={source} source={source} checked={checked} onToggle={toggle} />
          ) : (
            <p className="wc-files-empty">Choose a project.</p>
          )}
        </div>
        <div className="wc-actions">
          <label className="wc-import-into">
            <span>Into</span>
            <select className="wc-field" aria-label="Into" value={into} onChange={(event) => setInto(event.target.value)}>
              {targets.map((path) => (
                <option key={path} value={path}>
                  {path}/
                </option>
              ))}
            </select>
          </label>
          <span className="wc-spacer" />
          <button type="button" className="wc-btn lg" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="wc-btn lg primary" disabled={busy || checked.size === 0} onClick={submit}>
            {`Import ${checked.size} file${checked.size === 1 ? '' : 's'}`}
          </button>
        </div>
      </div>
    </div>
  )
}

/** The importable files of one project, keyed by the project at the call
 *  site, so a new project starts with an empty list (no reset in an effect). */
function SourceFiles({
  source,
  checked,
  onToggle,
}: {
  source: string
  checked: ReadonlySet<string>
  onToggle: (path: string) => void
}) {
  const [paths, setPaths] = useState<string[] | null>(null)
  const [filter, setFilter] = useState('')

  useEffect(() => {
    let cancelled = false
    Promise.all(
      ['files', 'agents'].map((root) =>
        api.fileIndex(source, root).then(
          (index) => index.paths,
          () => [] as string[],
        ),
      ),
    ).then((lists) => {
      if (!cancelled) setPaths(lists.flat().filter(isImportSource))
    })
    return () => {
      cancelled = true
    }
  }, [source])

  const shown = useMemo(() => {
    const needle = filter.trim().toLowerCase()
    return (paths ?? []).filter((path) => path.toLowerCase().includes(needle))
  }, [paths, filter])

  if (paths === null) return <p className="wc-files-empty">Loading…</p>
  return (
    <div className="wc-import-files">
      <input
        type="search"
        className="wc-field"
        placeholder="Filter"
        aria-label="Filter the files"
        value={filter}
        onChange={(event) => setFilter(event.target.value)}
      />
      {shown.length === 0 && <p className="wc-files-empty">No file to import.</p>}
      <div className="wc-tiles" role="group" aria-label={`Files of ${source}`}>
        {shown.slice(0, SHOWN_LIMIT).map((path) => {
          const { folder, name } = splitPath(path)
          const on = checked.has(path)
          return (
            <button key={path} type="button" role="checkbox" aria-checked={on} className="wc-asset" title={path} onClick={() => onToggle(path)}>
              <span className="wc-thumb">
                <span className={`wc-check-badge${on ? ' on' : ''}`} aria-hidden="true">
                  {on && <Check className="wc-icon" strokeWidth={2.5} />}
                </span>
              </span>
              <span className="wc-asset-name">{name}</span>
              <span className="wc-asset-meta">{folder}</span>
            </button>
          )
        })}
      </div>
      {shown.length > SHOWN_LIMIT && (
        <p className="wc-menu-label">{`The list shows ${SHOWN_LIMIT} of ${shown.length} files. Filter it to see the others.`}</p>
      )}
    </div>
  )
}
```

`frontend/src/files/FileManager.tsx`:

```tsx
import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type DragEvent } from 'react'
import { ChevronRight, LayoutGrid, List, Search, Upload } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ImportUpload, ListingEntry } from '../api/types'
import { LoadFailed } from '../shell/LoadFailed'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { focusFirstItem, onMenuKeyDown, useDismiss } from '../ui/menu'
import { Segmented } from '../ui/Segmented'
import { OpenInVsCode } from '../vscode/OpenInVsCode'
import { splitPath } from '../windows/paths'
import { useOpenWindow } from '../windows/useOpenWindow'
import { FileImport } from './FileImport'
import { FileMenu, type MenuTarget } from './FileMenu'
import { canImportInto, crumbs, isScopeRoot, MARK_LABELS, SCOPE_LABELS, scopeOf } from './fileScopes'
import { useFilesStore } from './filesStore'
import { FileTiles, type Marks } from './FileTiles'
import { FileTree } from './FileTree'
import { checkImportCaps, collectDroppedFiles, filesToUploads, importedMessage } from './transfer'
import { useFolderListing } from './useFolderListing'
import { useScopeIndex } from './useScopeIndex'

const IMPORT_REFUSED = 'An import goes into files/, or into the workspace or workflow folder of an agent.'

const asEntries = (paths: string[]): ListingEntry[] =>
  paths.map((path) => ({ name: splitPath(path).name, path, kind: 'file', size: null, modified_at: '', items: null }))

/**
 * The Files panel (SPEC §4, FileManager.md): the folder tree in two
 * scopes, and the current folder as tiles or as a list. It shows the
 * server's listing and marks; it keeps no file state of its own.
 */
export function FileManager({ projectId }: { projectId: string }) {
  const folder = useFilesStore((s) => s.folder)
  const view = useFilesStore((s) => s.view)
  const setView = useFilesStore((s) => s.setView)
  const openFolder = useFilesStore((s) => s.openFolder)
  const notOnCanvas = useCanvasStore((s) => s.notOnCanvas)
  const notDeclared = useCanvasStore((s) => s.notDeclared)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const openWindow = useOpenWindow()
  const scope = scopeOf(folder) ?? 'inputs'
  const [filter, setFilter] = useState<'all' | 'marked'>('all')
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set())
  const [menu, setMenu] = useState<MenuTarget | null>(null)
  const [sheetOpen, setSheetOpen] = useState(false)
  const [dropCount, setDropCount] = useState<number | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const menuOpener = useRef<HTMLElement | null>(null)

  const listing = useFolderListing(projectId, folder)
  const searching = query.trim() !== ''
  const index = useScopeIndex(projectId, scope, searching)
  const importable = canImportInto(folder)

  const marks = useMemo<Marks>(() => ({ notOnCanvas: new Set(notOnCanvas), notDeclared: new Set(notDeclared) }), [notOnCanvas, notDeclared])
  const marked = scope === 'inputs' ? notOnCanvas : notDeclared.filter((path) => scopeOf(path) === 'workflow')

  // The folder went away (a deleted run, a moved file): go up to the
  // nearest folder that exists. The listing of the parent answers next.
  useEffect(() => {
    if (listing.missing && !isScopeRoot(folder)) openFolder(splitPath(folder).folder)
  }, [listing.missing, folder, openFolder])

  const entries = useMemo<ListingEntry[] | null>(() => {
    if (searching) {
      if (index.paths === null) return null
      const needle = query.trim().toLowerCase()
      const markedSet = new Set(marked)
      const hits = index.paths.filter((path) => path.toLowerCase().includes(needle))
      return asEntries(filter === 'marked' ? hits.filter((path) => markedSet.has(path)) : hits)
    }
    if (filter === 'marked') return asEntries(marked)
    if (listing.missing) return []
    return listing.listing?.entries ?? null
  }, [searching, index.paths, query, filter, marked, listing.missing, listing.listing])

  const importUploads = (uploads: ImportUpload[]) => {
    const refusal = checkImportCaps(uploads)
    if (refusal) {
      pushToast({ kind: 'error', message: refusal })
      return
    }
    api
      .importFiles(projectId, uploads, { into: folder })
      .then((res) => {
        replaceFromServer(res.project)
        pushToast({ kind: 'info', message: importedMessage(uploads.length, folder, res.renamed) })
        listing.reload()
      })
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  const onPicked = (event: ChangeEvent<HTMLInputElement>) => {
    const files = event.target.files
    if (files && files.length > 0) importUploads(filesToUploads(Array.from(files)))
    event.target.value = ''
  }

  const carriesFiles = (event: DragEvent<HTMLElement>) => event.dataTransfer.types.includes('Files')

  const onDragOver = (event: DragEvent<HTMLElement>) => {
    if (!carriesFiles(event)) return
    event.preventDefault()
    if (!importable) {
      event.dataTransfer.dropEffect = 'none'
      return
    }
    event.dataTransfer.dropEffect = 'copy'
    setDropCount(event.dataTransfer.items.length)
  }

  const onDragLeave = (event: DragEvent<HTMLElement>) => {
    if (event.currentTarget.contains(event.relatedTarget as Node | null)) return
    setDropCount(null)
  }

  const onDrop = (event: DragEvent<HTMLElement>) => {
    if (!carriesFiles(event)) return
    event.preventDefault()
    setDropCount(null)
    if (!importable) {
      pushToast({ kind: 'error', message: IMPORT_REFUSED })
      return
    }
    collectDroppedFiles(event.dataTransfer)
      .then(importUploads)
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  const handlers = {
    onSelect: (path: string, additive: boolean) =>
      setSelected((current) => {
        if (!additive) return new Set([path])
        const next = new Set(current)
        if (next.has(path)) next.delete(path)
        else next.add(path)
        return next
      }),
    onOpen: (entry: ListingEntry) => {
      if (entry.kind === 'dir') {
        setQuery('')
        openFolder(entry.path)
      } else {
        openWindow(entry.path)
      }
    },
    onMenu: (entry: ListingEntry, x: number, y: number, opener: HTMLElement) => {
      menuOpener.current = opener
      setMenu({ path: entry.path, kind: entry.kind, x, y })
    },
  }

  const closeMenu = useCallback((restoreFocus: boolean) => {
    setMenu(null)
    if (restoreFocus) menuOpener.current?.focus()
  }, [])

  const emptyText = searching
    ? 'No file matches.'
    : filter === 'marked'
      ? scope === 'inputs'
        ? 'Each file is on the canvas.'
        : 'Each file is declared.'
      : 'This folder is empty.'

  return (
    <section className="wc-files" aria-label="Files" data-testid="files-panel">
      <FileTree projectId={projectId} folder={folder} onOpenFolder={openFolder} />
      <div className="wc-files-main" onDragEnter={onDragOver} onDragOver={onDragOver} onDragLeave={onDragLeave} onDrop={onDrop}>
        <div className="wc-files-bar">
          <nav className="wc-crumbs" aria-label="Folder">
            {crumbs(folder).map((crumb, position, all) => (
              <span key={crumb.path} className="wc-crumb">
                {position > 0 && <ChevronRight className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
                {position === all.length - 1 ? (
                  <b aria-current="page">{crumb.name}</b>
                ) : (
                  <button type="button" className="wc-crumb-link" onClick={() => openFolder(crumb.path)}>
                    {crumb.name}
                  </button>
                )}
              </span>
            ))}
          </nav>
          <label className="wc-search">
            <Search className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            <input
              type="search"
              className="wc-field"
              placeholder={`Search ${SCOPE_LABELS[scope]}`}
              aria-label={`Search ${SCOPE_LABELS[scope]}`}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <Segmented
            label="Filter"
            value={filter}
            options={[
              { value: 'all', label: 'All' },
              { value: 'marked', label: MARK_LABELS[scope] },
            ]}
            onChange={setFilter}
          />
          <Segmented
            label="View"
            value={view}
            options={[
              { value: 'grid', label: <LayoutGrid className="wc-icon sm" aria-hidden="true" strokeWidth={1.5} />, title: 'Grid' },
              { value: 'list', label: <List className="wc-icon sm" aria-hidden="true" strokeWidth={1.5} />, title: 'List' },
            ]}
            onChange={setView}
          />
          <ImportButton disabled={!importable} onComputer={() => fileInputRef.current?.click()} onProject={() => setSheetOpen(true)} />
          <OpenInVsCode projectId={projectId} relpath={folder} kind="folder" label="Open in VS Code" />
          <input ref={fileInputRef} type="file" multiple hidden aria-label="Import files from this computer" onChange={onPicked} />
        </div>
        {entries === null ? (
          listing.failed ? (
            <LoadFailed what="this folder" onRetry={listing.reload} />
          ) : (
            <p className="wc-files-empty">Loading…</p>
          )
        ) : entries.length === 0 ? (
          <p className="wc-files-empty">{emptyText}</p>
        ) : (
          <FileTiles
            projectId={projectId}
            entries={entries}
            view={view}
            marks={marks}
            selected={selected}
            showFolder={searching || filter === 'marked'}
            handlers={handlers}
          />
        )}
        {searching && index.truncated && (
          <p className="wc-menu-label">The search reads the first 5,000 files of each folder only.</p>
        )}
        {dropCount !== null && (
          <div className="wc-dropzone" role="status">
            <Upload className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            {`Drop to import into ${folder}/`}
            <span>{`${dropCount} item${dropCount === 1 ? '' : 's'}`}</span>
          </div>
        )}
      </div>
      {menu && <FileMenu projectId={projectId} target={menu} onClose={closeMenu} />}
      {sheetOpen && <FileImport projectId={projectId} folder={folder} onClose={() => setSheetOpen(false)} />}
    </section>
  )
}

function ImportButton({ disabled, onComputer, onProject }: { disabled: boolean; onComputer: () => void; onProject: () => void }) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const close = useCallback(() => setOpen(false), [])
  useDismiss(rootRef, open, close)
  useEffect(() => {
    if (open) focusFirstItem(menuRef.current)
  }, [open])

  const choose = (action: () => void) => {
    setOpen(false)
    action()
  }

  return (
    <div className="wc-menu-anchor" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="wc-btn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-disabled={disabled ? 'true' : undefined}
        title={disabled ? IMPORT_REFUSED : 'Import files into this folder'}
        onClick={() => {
          if (!disabled) setOpen((value) => !value)
        }}
      >
        <Upload className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
        Import
      </button>
      {open && (
        <div
          ref={menuRef}
          className="wc-menu wc-float wc-menu-below"
          role="menu"
          aria-label="Import"
          onKeyDown={(event) =>
            onMenuKeyDown(event, menuRef.current, (restore) => {
              setOpen(false)
              if (restore) buttonRef.current?.focus()
            })
          }
        >
          <button type="button" role="menuitem" className="wc-menu-item" onClick={() => choose(onComputer)}>
            From this computer…
          </button>
          <button type="button" role="menuitem" className="wc-menu-item" onClick={() => choose(onProject)}>
            From another project…
          </button>
        </div>
      )}
    </div>
  )
}
```

`frontend/src/shell/Layout.tsx` — the `files` entry of the `components` map (Task 8 gave it a first entry; this replaces it) and its import:

```tsx
import { FileManager } from '../files/FileManager'
// …
      files: () => <FileManager projectId={projectId} />,
```

`frontend/src/App.tsx` — reset the folder of the Files panel when a project opens. Add `import { useFilesStore } from './files/filesStore'`, then `const resetFiles = useFilesStore((s) => s.reset)` beside `resetWindows` (:63), call `resetFiles()` after `resetWindows()` (:130), and add `resetFiles` to the dependency list (:138).

`frontend/src/app.css`:

1. Design-system primitives. If `grep -c "^\.wc-menu " frontend/src/app.css` prints `0`, add a section `/* -- Design-system primitives (.docs/design-system/components.css) -- */` with these lines of `.docs/design-system/components.css`, without each `[data-demo=…]` selector: 30, 36-37 (`.wc-num`, `.wc-muted`, `.wc-faint`), 48-49 (`.wc-icon`), 57-90 (button, icon button), 92-120 (field, select, segmented control), 137-142 (dots), 155-171 (list rows), 173-188 (float, menu), 199-204 (scrim, dialog), 253 (`.wc-badge`). Then add:

```css
.wc-menu-item {
  border: 0;
  background: transparent;
  width: 100%;
  text-align: left;
  font: inherit;
  text-decoration: none;
}
.wc-menu-item:focus-visible { outline: none; background: var(--accent-fill); color: var(--text-on-accent); }
.wc-menu-item:focus-visible .wc-icon,
.wc-menu-item:focus-visible .wc-key,
.wc-menu-item:focus-visible .wc-sub { color: var(--text-on-accent); }
.wc-menu-item.danger { color: var(--status-danger); }
.wc-menu-anchor { position: relative; display: inline-flex; }
.wc-menu-anchor > .wc-menu { position: absolute; z-index: 20; }
.wc-menu-below { top: calc(100% + var(--space-2)); right: 0; }
.wc-menu-above { bottom: calc(100% + var(--space-2)); left: 0; }
.wc-spacer { flex: 1; }
```

2. The Files panel:

```css
/* -- Files panel (SPEC §4, FileManager.md, FileImport.md) ------------------ */
.wc-files { display: grid; grid-template-columns: 150px minmax(0, 1fr); height: 100%; min-height: 0; background: var(--surface-1); }
.wc-files-tree { border-right: 1px solid var(--hairline); padding: var(--space-2); overflow: auto; display: flex; flex-direction: column; }
.wc-files-tree ul { list-style: none; margin: 0; padding: 0; }
.wc-files-tree .wc-list-row { height: 24px; gap: var(--space-2); padding-right: var(--space-2); }
.wc-files-tree .wc-list-row[aria-current='true'] { background: var(--surface-4); }
.wc-tree-toggle,
.wc-tree-name { font: inherit; display: inline-flex; align-items: center; gap: var(--space-2); border: 0; padding: 0; background: transparent; color: inherit; min-width: 0; }
.wc-tree-toggle { width: var(--size-icon-small); justify-content: center; color: var(--text-tertiary); flex: none; }
.wc-tree-toggle .wc-icon { width: 12px; height: 12px; }
.wc-tree-name { flex: 1; overflow: hidden; white-space: nowrap; text-align: left; }
.wc-tree-name span { overflow: hidden; text-overflow: ellipsis; }
.wc-tree-name .wc-icon { width: var(--size-icon-small); height: var(--size-icon-small); color: var(--text-secondary); }
.wc-tree-label { font-size: var(--fs-caption); color: var(--text-tertiary); padding: var(--space-3) var(--space-4) var(--space-2); }
.wc-tree-label:first-child { padding-top: var(--space-1); }
.wc-tree-sep { height: 1px; background: var(--hairline); margin: var(--space-3) var(--space-4) var(--space-1); flex: none; }
.wc-files-main { display: flex; flex-direction: column; min-width: 0; min-height: 0; position: relative; }
.wc-files-bar { display: flex; align-items: center; gap: var(--space-3); padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--hairline); flex-wrap: wrap; }
.wc-crumbs { display: flex; align-items: center; gap: var(--space-1); flex: 1; min-width: 0; font-size: var(--fs-secondary); color: var(--text-secondary); white-space: nowrap; overflow: hidden; }
.wc-crumbs b { color: var(--text-primary); font-weight: 600; }
.wc-crumbs .wc-icon { width: 12px; height: 12px; color: var(--text-tertiary); }
.wc-crumb { display: inline-flex; align-items: center; gap: var(--space-1); }
.wc-crumb-link { font: inherit; border: 0; padding: 0 var(--space-1); background: transparent; color: var(--text-secondary); border-radius: var(--radius-control); }
.wc-crumb-link:hover { background: var(--surface-3); color: var(--text-primary); }
.wc-search { display: inline-flex; align-items: center; gap: var(--space-2); }
.wc-search .wc-icon { width: var(--size-icon-small); height: var(--size-icon-small); color: var(--text-tertiary); }
.wc-search .wc-field { width: 160px; }
.wc-files-bar .wc-seg button { padding: 0 var(--space-3); }
.wc-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: var(--space-3); padding: var(--space-4); overflow: auto; align-content: start; flex: 1; min-height: 0; }
.wc-asset { font: inherit; color: inherit; border: 0; background: transparent; display: flex; flex-direction: column; align-items: center; gap: var(--space-2); padding: var(--space-3); border-radius: var(--radius-node); cursor: default; min-width: 0; }
.wc-asset:hover { background: var(--surface-3); }
.wc-asset[aria-selected='true'] { background: var(--surface-4); }
.wc-asset[aria-selected='true'] .wc-asset-name { background: var(--accent-fill); color: var(--text-on-accent); }
.wc-asset:focus-visible { outline: var(--focus-width) solid var(--accent-ring); outline-offset: 0; }
.wc-thumb { position: relative; width: 100%; aspect-ratio: 4 / 3; border-radius: var(--radius-control); background: var(--surface-3); border: 1px solid var(--hairline); display: grid; place-items: center; overflow: hidden; box-sizing: border-box; }
.wc-thumb.folder { background: transparent; border-color: transparent; }
.wc-thumb.folder > .wc-icon { width: 48px; height: 48px; color: var(--text-secondary); }
.wc-thumb > .wc-icon { width: 32px; height: 32px; color: var(--text-secondary); }
.wc-thumb img { width: 100%; height: 100%; object-fit: cover; }
.wc-thumb-text pre { margin: 0; align-self: start; justify-self: stretch; padding: 6px 7px; font: 8px/1.35 var(--font-mono); color: var(--text-secondary); white-space: pre; overflow: hidden; }
.wc-thumb-text .syn-comment { color: var(--syntax-comment); }
.wc-thumb-text .syn-keyword { color: var(--syntax-keyword); }
.wc-ext { position: absolute; left: 5px; bottom: 5px; height: 14px; padding: 0 4px; border-radius: 4px; background: var(--surface-2); border: 1px solid var(--hairline); font-size: 9px; font-weight: 600; line-height: 14px; color: var(--text-secondary); }
.wc-mark { position: absolute; right: 5px; top: 5px; width: var(--size-dot); height: var(--size-dot); border-radius: 50%; }
.wc-mark.input { background: var(--type-input); }
.wc-mark.output { background: var(--type-output); }
.wc-files-list .wc-mark { position: static; flex: none; }
.wc-files-list { overflow: auto; flex: 1; min-height: 0; }
.wc-asset-name { max-width: 100%; box-sizing: border-box; padding: 1px 6px; border-radius: 4px; font-size: var(--fs-secondary); text-align: center; line-height: 1.33; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.wc-asset-meta { font-size: var(--fs-caption); color: var(--text-tertiary); font-variant-numeric: tabular-nums; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wc-check-badge { position: absolute; left: 5px; top: 5px; width: 16px; height: 16px; border-radius: 50%; border: 1.5px solid var(--hairline-strong); background: var(--surface-2); box-sizing: border-box; display: grid; place-items: center; color: var(--text-on-accent); }
.wc-check-badge.on { background: var(--accent-fill); border-color: var(--accent-fill); }
.wc-check-badge .wc-icon { width: 10px; height: 10px; }
.wc-dropzone { position: absolute; inset: var(--space-3); border: 2px dashed var(--accent-ring); border-radius: var(--radius-node); background: var(--accent-tint); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--space-3); color: var(--text-primary); font-size: var(--fs-body); text-align: center; z-index: 1; pointer-events: none; }
.wc-dropzone .wc-icon { width: 24px; height: 24px; color: var(--accent-text); }
.wc-dropzone span { font-size: var(--fs-secondary); color: var(--text-secondary); }
.wc-files-empty { margin: var(--space-7) auto; color: var(--text-tertiary); font-size: var(--fs-secondary); text-align: center; }
.wc-file-menu { position: fixed; z-index: 30; }
.wc-import-scrim { position: fixed; inset: 0; z-index: 40; }
.wc-import { width: 760px; max-height: 80vh; }
.wc-import-body { display: grid; grid-template-columns: 180px minmax(0, 1fr); gap: var(--space-5); min-height: 320px; overflow: hidden; }
.wc-import-projects { overflow: auto; border-right: 1px solid var(--hairline); padding-right: var(--space-3); }
.wc-import-project { font: inherit; width: 100%; border: 0; background: transparent; color: inherit; text-align: left; }
.wc-import-project[aria-current='true'] { background: var(--surface-4); font-weight: 600; }
.wc-import-files { display: flex; flex-direction: column; gap: var(--space-3); min-height: 0; overflow: hidden; }
.wc-import-files .wc-tiles { padding: 0; }
.wc-import-into { display: inline-flex; align-items: center; gap: var(--space-3); font-size: var(--fs-secondary); color: var(--text-secondary); }
```

- [ ] **Step 4: Run the tests**

Run: `cd frontend && npx vitest run src/files`
Expected: PASS.

Then: `cd frontend && npm test && npm run lint && npm run build` → PASS.

- [ ] **Step 5: Commit**

```bash
git add -A frontend
git commit -m "9: the Files panel, its menu and the import from another project

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
