# AppearanceSettings

The Settings > Appearance section: Appearance (Light / Dark / Automatic), Accent color (six swatches) and Text size (four steps).

## Use
- Appearance sets `data-theme` on `<html>`: "light", "dark", or none for Automatic (follows `prefers-color-scheme`).
- Accent color sets `data-accent` on `<html>`: blue (default), purple, pink, orange, green, graphite. The four `accent-*` tokens then point at that accent's fill, text, ring and tint.
- Text size sets `data-text-size`: small, default, large, larger. Every text style reads its size from the `text-<step>-<role>` tokens.
- The app keeps these values in the signed-in user's settings on the server, not only in the browser. A change applies at once, with no Save button.
