import { HighlightStyle, syntaxHighlighting } from '@codemirror/language'
import type { Extension } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { tags as t } from '@lezer/highlight'

/**
 * The one CodeMirror theme (D13, TASK-059): the editor chrome and the syntax
 * colours both read `app.css`'s `:root` tokens through `var(--…)`, so no
 * colour value lives here — CodeMirror writes these into a generated
 * stylesheet, where custom properties resolve like anywhere else. Shared by
 * the file window's editor (`FileEditor`) and the stale-save diff
 * (`DiffView`), so the two never drift apart.
 *
 * Every syntax colour is one the contrast test (`theme.test.ts`) already
 * checks as text on `--surface-2`, the editor's background.
 */
const chrome = EditorView.theme(
  {
    '&': {
      color: 'var(--ink-1)',
      backgroundColor: 'var(--surface-2)',
      fontSize: 'var(--text-m)',
      height: '100%',
    },
    '.cm-scroller': { fontFamily: 'var(--font-mono)', lineHeight: '1.55' },
    '.cm-content': { caretColor: 'var(--accent)', padding: 'var(--space-s) 0' },
    '.cm-cursor, .cm-dropCursor': { borderLeftColor: 'var(--accent)', borderLeftWidth: '2px' },
    '&.cm-focused': { outline: 'none' },
    '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground, .cm-content ::selection':
      { backgroundColor: 'var(--accent-muted)' },
    '.cm-activeLine': { backgroundColor: 'var(--line-1)' },
    '.cm-gutters': {
      backgroundColor: 'var(--surface-1)',
      color: 'var(--ink-3)',
      border: 'none',
      borderRight: '1px solid var(--line-1)',
    },
    '.cm-activeLineGutter': { backgroundColor: 'var(--surface-3)', color: 'var(--ink-2)' },
    '.cm-foldPlaceholder': {
      backgroundColor: 'var(--surface-3)',
      border: '1px solid var(--line-2)',
      color: 'var(--ink-2)',
    },
    '.cm-selectionMatch': { backgroundColor: 'var(--accent-muted)' },
    '&.cm-focused .cm-matchingBracket': { backgroundColor: 'var(--surface-4)', outline: '1px solid var(--line-3)' },
    '.cm-searchMatch': { backgroundColor: 'var(--accent-muted)', outline: '1px solid var(--accent)' },
    '.cm-panels': { backgroundColor: 'var(--surface-1)', color: 'var(--ink-1)' },
    '.cm-panels.cm-panels-top': { borderBottom: '1px solid var(--line-1)' },
    '.cm-panels.cm-panels-bottom': { borderTop: '1px solid var(--line-1)' },
    '.cm-tooltip': {
      backgroundColor: 'var(--surface-4)',
      color: 'var(--ink-1)',
      border: '1px solid var(--line-2)',
      borderRadius: 'var(--radius-s)',
    },
    '.cm-tooltip-autocomplete > ul > li[aria-selected]': {
      backgroundColor: 'var(--accent-muted)',
      color: 'var(--ink-1)',
    },
    // @codemirror/merge's own base theme hard-codes its colours; these are
    // its markers restated on the token scale — side a (the file on disk)
    // in the error hue, side b (the draft) in the ok hue.
    '&.cm-merge-a .cm-changedLine, .cm-deletedChunk': {
      backgroundColor: 'color-mix(in srgb, var(--state-error) 10%, transparent)',
    },
    '&.cm-merge-b .cm-changedLine': {
      backgroundColor: 'color-mix(in srgb, var(--state-ok) 10%, transparent)',
    },
    '&.cm-merge-a .cm-changedText, .cm-deletedChunk .cm-deletedText': {
      background: 'color-mix(in srgb, var(--state-error) 28%, transparent)',
    },
    '&.cm-merge-b .cm-changedText': {
      background: 'color-mix(in srgb, var(--state-ok) 28%, transparent)',
    },
    '.cm-collapsedLines': { background: 'var(--surface-1)', color: 'var(--ink-2)' },
    '&.cm-merge-a .cm-changedLineGutter, .cm-deletedLineGutter': { background: 'var(--state-error)' },
    '&.cm-merge-b .cm-changedLineGutter': { background: 'var(--state-ok)' },
  },
  { dark: true },
)

const highlight = HighlightStyle.define([
  { tag: [t.keyword, t.operatorKeyword, t.modifier, t.controlKeyword], color: 'var(--accent-text)' },
  { tag: [t.string, t.special(t.string), t.regexp], color: 'var(--accent-stage)' },
  { tag: [t.number, t.bool, t.null, t.atom], color: 'var(--accent-input)' },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], color: 'var(--accent-agent)' },
  { tag: [t.className, t.typeName, t.definition(t.typeName)], color: 'var(--accent-output)' },
  { tag: [t.propertyName, t.attributeName], color: 'var(--accent-script)' },
  { tag: [t.comment, t.lineComment, t.blockComment], color: 'var(--ink-3)', fontStyle: 'italic' },
  { tag: [t.operator, t.punctuation, t.bracket], color: 'var(--ink-2)' },
  { tag: t.heading, color: 'var(--ink-1)', fontWeight: '700' },
  { tag: t.strong, fontWeight: '700' },
  { tag: t.emphasis, fontStyle: 'italic' },
  { tag: t.strikethrough, textDecoration: 'line-through' },
  { tag: [t.link, t.url], color: 'var(--accent-text)', textDecoration: 'underline' },
  { tag: [t.monospace], color: 'var(--accent-stage)' },
  { tag: [t.quote], color: 'var(--ink-2)', fontStyle: 'italic' },
  { tag: [t.processingInstruction, t.meta], color: 'var(--ink-3)' },
  { tag: t.invalid, color: 'var(--state-error)' },
])

export const editorTheme: Extension = [chrome, syntaxHighlighting(highlight)]
