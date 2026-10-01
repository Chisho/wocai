# FileImport

How files come into a project: from this computer, or from another project. An import always copies; the source does not change.

## From this computer
- Import > "From this computer…" opens the system file picker. The user can also drag files or folders from the desktop onto the Files panel or the canvas.
- While files are over the panel, the drop zone shows: a 2 px dashed `accent-ring` border on `accent-tint`, the target folder ("Drop to import into files/") and the count.
- Files go into the current folder. A name that exists gets a number ("notes (2).md"); the toast names the files that were renamed.

## From another project
- Import > "From another project…" opens a sheet: the projects on the left, the selected project's files as tiles on the right, each with a check badge.
- "Into" chooses the target folder (the current folder by default). The primary button counts the files: "Import 3 files".
- The list shows only the signed-in user's own projects. A user can never import from another user's projects.
- Only files under the other project's `files/`, `agents/*/workspace/` and run folders can be imported. Keys and store-owned files never move.

## After an import
- The new files show in the Files panel with the "Not on canvas" dot. A toast says "Imported 3 files into files/" with "Show on canvas".
- An import is one history entry, so Undo removes the copied files.
