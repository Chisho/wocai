# Palette

The objects the user can add: Input, Agent, Stage and Script. It has two modes: expanded (the left panel) and collapsed (an icon capsule on the canvas).

## Expanded
- The left panel, right of the Inspector and left of the canvas: one row per object with the icon in its type color, the name in `body`, and a one-line hint in `secondary`, `text-secondary`.
- Rows are draggable (Agent, Stage, Script). Input is not draggable: its hint says to drop files on the canvas.
- Hover `surface-3`. Keyboard: Enter on a focused row adds the object at the canvas center. Enter on Stage or Script adds it to the selected agent; with no agent selected, the row is disabled and its tooltip says why. A click on Input opens the file picker and imports the files with a node at the canvas center.
- The header has a "Collapse palette" icon button (`panel-left-close`).

## Collapsed
- The left panel closes and the canvas gets its width. The objects stay as a small capsule in the top-left corner of the canvas card, `space-5` (12 px) from its edges, next to where the panel was.
- The capsule: `surface-2`, `hairline`, `radius-capsule`, 2 px padding, no shadow (it sits on the canvas, as the zoom controls do). First "Expand palette" (`panel-left-open`), on the side the panel opens, then a separator, then one 24 px icon button per object in the palette order, the icon in its type color.
- Each icon has a tooltip with the name and the hint ("Agent: drag onto empty canvas"), and the same text as `aria-label`. The tooltip uses `surface-float`, `shadow-menu` and shows below the capsule.
- Drag works as in the panel: drag an icon onto the canvas or onto an Agent node. Input is not draggable; its tooltip says to drop files.
- Keyboard: the capsule is one toolbar (`role="toolbar"`). Arrow keys move between icons; Enter adds the object at the canvas center.
- Collapsed is the default in a new project. The mode is kept with the panel layout. The capsule cannot be hidden: the View menu switches the Palette between collapsed and expanded.

## Do not
- Do not put other controls in the capsule. The top-left corner is for the collapsed palette only.
- Do not use an icon with no tooltip.
