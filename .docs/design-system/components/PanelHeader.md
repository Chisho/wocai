# PanelHeader

The header row of a panel card. A group with one panel shows only its title; a group with more panels shows its tabs as a compact segmented control.

## Use
- Panel cards are `surface-1`, a `hairline` border, `radius-panel`, with `space-2` (4 px) gaps between cards and around the window edge.
- Single panel: the title in `body` 600 ("Palette", "Inspector", "Assistant").
- Tab group: the tabs as SegmentedControl with `role="tab"`. Tabs stay draggable (dockview); while a tab is dragged, the segment follows the pointer.
- A count (Runs: the runs in progress) is a Badge inside the tab.
- The panel menu (`ellipsis`) is on the right.

## The consumer provides
`.wc-panel` > `.wc-panel-head` + `.wc-panel-body`.
