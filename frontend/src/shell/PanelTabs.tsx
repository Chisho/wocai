import type { IDockviewPanelHeaderProps } from 'dockview-react'

/**
 * The tab of every panel (PanelHeader.md): its title only. In a group with
 * more panels the tab strip is a segmented control; in a group with one
 * panel the tab is the panel's title (both in app.css, `.shell
 * .dv-tabs-container`). Tabs stay dockview's own, so they stay draggable. A
 * panel closes from the View menu, so a tab has no close button.
 */
export function PanelTab({ api }: IDockviewPanelHeaderProps) {
  return <span className="panel-tab">{api.title}</span>
}
