# SegmentedControl

A row of two to five mutually exclusive choices on a `surface-3` track; the selected segment is a `surface-2` thumb with 600 text.

## Use
- Settings choices with few options: Appearance (Light / Dark / Automatic), Text size.
- Panel tabs: a panel group with more than one panel shows its tabs as a segmented control in the header (see PanelHeader). The tabs stay draggable.
- Segment labels are 12 px (`secondary` step). Keep them to one or two words.

## The consumer provides
`<div class="wc-seg" role="radiogroup|tablist">` with `<button role="radio|tab" aria-checked|aria-selected>` children.

## Keyboard
Arrow keys move the selection; Tab leaves the control. Focus shows the 2 px `accent-ring` on the focused segment.
