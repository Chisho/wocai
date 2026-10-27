# Wocai design system

The visual reference for Phase 9 (interface redesign) and Phase 10 (users),
SPEC §4, §6 and §14. On the `copilot-local` branch, Phase 10 is not built
(`components/SignIn.md`, `components/AccountMenu.md`), and the components
say what this branch shows. `Wocai/SPEC.md` stays authoritative for behavior; this
folder says how it looks. CR-010 in `.docs/todo_done.md` records why.

The live version, with a rendered preview of every component in light and
dark, is the Design System artifact
<https://claude.ai/artifact/G8C5xBeZgWTonLesAZJw8o> (private to its owner).
This folder is a copy of its text, so the build does not depend on the link.
When the two differ, change the artifact first, then copy again.

The files in this folder changed after that copy (Phase 9, CR-011: the hover tokens, the corrected component notes, `brand.md`, `components.css`). The Design System artifact must get the same changes.

| File | What it is |
|---|---|
| `brand.md` | The brand book: principles, content, color, type, layout, depth, motion, focus, icons, accessibility. Read it first. |
| `tokens.json` | Every token: 65 colors in two themes (surfaces, text, hairlines, six accents, type and status colors, syntax), type styles, spacing, radius, shadows, sizes, durations, easings, blur, opacity, text-size steps, z-index. |
| `tokens.css` | `tokens.json` as CSS custom properties, generated. It adds the Automatic theme (`prefers-color-scheme`) for a root with no `data-theme`. |
| `components.css` | The reference stylesheet of the previews (`.wc-*` classes). It reads only tokens; it is a reference for `frontend/src/app.css`, not a file to import as is. It selects the accent with `data-accent` and the text size with `data-text-size` on `<html>`. |
| `components/<Name>.md` | One guideline per component: anatomy, states, behavior, keyboard, rules. |

Rules for the build:

- Every color comes from a token. `src/colorLiterals.test.ts` keeps that true
  in the app; `src/theme.test.ts` must check the AA pairs that `brand.md`
  names, in both themes and with all six accents.
- Icons are `lucide-react`, 1.5 px stroke. The previews draw the same icons
  from inline SVG.
- `components/LargerPurple.md` is a check of the user options, not a
  component.
