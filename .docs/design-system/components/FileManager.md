# FileManager

The Files panel: the project's files as large tiles, as in the asset browser of a video editor or a game engine. One per project.

## Anatomy
- Header: "Files", Open in VS Code, the panel menu.
- Left: the folder tree (150 px), 24 px rows, in two scopes with a `hairline` separator and a small label (`caption`, `text-tertiary`) on each:
  - **Inputs**: `files/` and its sub-folders. The files the user brought into the project (dropped, uploaded or imported). Only these can become Input nodes, and only these get the "Not on canvas" dot.
  - **Workflow**: `agents/` with each agent's `workflow`, `workspace` and `runs`. What the agents and the app work with: rules, scripts, scratch files and run records.
    A file in an agent's latest run of each kind (agent and script) that neither the output template nor any stage declared gets an 8 px `type-output` dot (tooltip "Not declared"), and its context menu has "Promote to output template". In this scope the filter reads "Not declared".
- Store-owned files (`canvas.json`, `history/`, `assistant/`) do not show.
- Search and the "Not on canvas" filter stay inside the current scope. The breadcrumb starts at the scope's folder.
- Bar: the breadcrumb (the current folder in 600), search, the "All / Not on canvas" filter, Grid / List, and Import (a menu, see FileImport).
- Tiles: a 4:3 thumbnail on `surface-3` (`radius-control`), the name in `secondary` (two lines at most), and the size or item count in `caption`. Folders are a large folder icon in `text-secondary`, with no thumbnail card.

## Thumbnails
Images show the image. Documents show a page; spreadsheets and CSV files show a grid; Python and Markdown show their first lines in the syntax colors. A small extension chip (PDF, CSV, PY) sits in the lower left.

## States
- Hover `surface-3`; selected `surface-4` with the name on `accent-fill` in `text-on-accent` (as in the macOS Finder); focus the 2 px `accent-ring`.
- A file under `files/` with no node on the canvas has an 8 px `type-input` dot in the upper right, with the tooltip "Not on canvas". The "Not on canvas" filter shows only these files. With the "Not declared" mark of the Workflow scope, this replaces the unplaced-files tray.
- An agent folder with no agent node has the same dot in the Workflow scope, on its tile or list row. The folder tree on the left has no mark. The "Not declared" filter is a list of files and does not list agent folders.

## Actions
- Drag a tile of a file under `files/` onto the canvas to make an Input node. A tile is not dropped onto a stage.
- Double-click opens the file in a file window; a folder opens in the panel.
- Shift and Cmd/Ctrl select more than one tile. The context menu: Open, Open in VS Code, Show on canvas, Rename, Delete. A delete is undoable, as every user edit.
- Run folders are records: their files open read-only, and a run is deleted as a whole from the Runs list.

## The consumer provides
`.wc-files` with `.wc-files-tree` and `.wc-files-main` (`.wc-files-bar`, `.wc-tiles` of `.wc-asset`). `.wc-tiles.lg` for 136 px tiles.
