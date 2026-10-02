import { HighlightStyle, syntaxHighlighting } from '@codemirror/language'
import type { Extension } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { tags as t } from '@lezer/highlight'

/**
 * The one CodeMirror theme (Phase 9): the editor chrome and the syntax
 * colours read the generated tokens through `var(--…)`, so the editor
 * follows the theme, the accent and the text size like everything else.
 * No `dark` flag: the chrome below sets every colour CodeMirror's base
 * theme would set, in both themes. Shared by the file window's editor
 * (`FileEditor`) and the stale-save diff (`DiffView`). The syntax colours
 * meet 4.5:1 on `surface-2` (the editor) and `surface-3` (the active line):
 * `theme.test.ts`.
 */
const chrome = EditorView.theme({
  '&': {
    color: 'var(--text-primary)',
    backgroundColor: 'var(--surface-2)',
    fontSize: 'var(--fs-mono)',
    height: '100%',
  },
  '.cm-scroller': { fontFamily: 'var(--font-mono)', lineHeight: '1.54' },
  '.cm-content': { caretColor: 'var(--accent-ring)', padding: 'var(--space-4) 0' },
  '.cm-cursor, .cm-dropCursor': { borderLeftColor: 'var(--accent-ring)', borderLeftWidth: '2px' },
  '&.cm-focused': { outline: 'none' },
  '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground, .cm-content ::selection':
    { backgroundColor: 'var(--accent-tint)' },
  '.cm-activeLine': { backgroundColor: 'var(--surface-3)' },
  '.cm-gutters': {
    backgroundColor: 'var(--surface-1)',
    color: 'var(--text-tertiary)',
    border: 'none',
    borderRight: '1px solid var(--hairline)',
  },
  '.cm-activeLineGutter': { backgroundColor: 'var(--surface-3)', color: 'var(--text-secondary)' },
  '.cm-foldPlaceholder': {
    backgroundColor: 'var(--surface-3)',
    border: '1px solid var(--hairline)',
    color: 'var(--text-secondary)',
  },
  '.cm-selectionMatch': { backgroundColor: 'var(--accent-tint)' },
  '&.cm-focused .cm-matchingBracket': {
    backgroundColor: 'var(--surface-4)',
    outline: '1px solid var(--hairline-strong)',
  },
  '.cm-searchMatch': { backgroundColor: 'var(--accent-tint)', outline: '1px solid var(--accent-ring)' },
  '.cm-panels': { backgroundColor: 'var(--surface-1)', color: 'var(--text-primary)' },
  '.cm-panels.cm-panels-top': { borderBottom: '1px solid var(--hairline)' },
  '.cm-panels.cm-panels-bottom': { borderTop: '1px solid var(--hairline)' },
  '.cm-textfield': {
    backgroundColor: 'var(--surface-2)',
    color: 'var(--text-primary)',
    border: '1px solid var(--hairline-strong)',
    borderRadius: 'var(--radius-control)',
  },
  '.cm-button': {
    backgroundImage: 'none',
    backgroundColor: 'var(--surface-3)',
    color: 'var(--text-primary)',
    border: '1px solid var(--hairline)',
    borderRadius: 'var(--radius-control)',
  },
  '.cm-tooltip': {
    backgroundColor: 'var(--surface-2)',
    color: 'var(--text-primary)',
    border: '1px solid var(--hairline)',
    borderRadius: 'var(--radius-control)',
    boxShadow: 'var(--shadow-menu)',
  },
  '.cm-tooltip-autocomplete > ul > li[aria-selected]': {
    backgroundColor: 'var(--accent-fill)',
    color: 'var(--text-on-accent)',
  },
  // @codemirror/merge's own base theme hard-codes its colours; these are its
  // markers on the token scale — side a (the file on disk) in the danger hue,
  // side b (the draft) in the success hue.
  '&.cm-merge-a .cm-changedLine, .cm-deletedChunk': {
    backgroundColor: 'color-mix(in srgb, var(--status-danger) 10%, transparent)',
  },
  '&.cm-merge-b .cm-changedLine': {
    backgroundColor: 'color-mix(in srgb, var(--status-success) 10%, transparent)',
  },
  '&.cm-merge-a .cm-changedText, .cm-deletedChunk .cm-deletedText': {
    background: 'color-mix(in srgb, var(--status-danger) 28%, transparent)',
  },
  '&.cm-merge-b .cm-changedText': {
    background: 'color-mix(in srgb, var(--status-success) 28%, transparent)',
  },
  '.cm-collapsedLines': { background: 'var(--surface-1)', color: 'var(--text-secondary)' },
  '&.cm-merge-a .cm-changedLineGutter, .cm-deletedLineGutter': { background: 'var(--status-danger)' },
  '&.cm-merge-b .cm-changedLineGutter': { background: 'var(--status-success)' },
})

const highlight = HighlightStyle.define([
  { tag: [t.keyword, t.operatorKeyword, t.modifier, t.controlKeyword], color: 'var(--syntax-keyword)' },
  { tag: [t.string, t.special(t.string), t.regexp], color: 'var(--syntax-string)' },
  { tag: [t.number, t.bool, t.null, t.atom], color: 'var(--syntax-number)' },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], color: 'var(--syntax-function)' },
  { tag: [t.className, t.typeName, t.definition(t.typeName)], color: 'var(--syntax-function)' },
  { tag: [t.propertyName, t.attributeName], color: 'var(--text-primary)' },
  { tag: [t.comment, t.lineComment, t.blockComment], color: 'var(--syntax-comment)', fontStyle: 'italic' },
  { tag: [t.operator, t.punctuation, t.bracket], color: 'var(--text-secondary)' },
  { tag: t.heading, color: 'var(--syntax-heading)', fontWeight: '600' },
  { tag: t.strong, fontWeight: '600' },
  { tag: t.emphasis, fontStyle: 'italic' },
  { tag: t.strikethrough, textDecoration: 'line-through' },
  { tag: [t.link, t.url], color: 'var(--syntax-link)', textDecoration: 'underline' },
  { tag: [t.monospace], color: 'var(--syntax-string)' },
  { tag: [t.quote], color: 'var(--text-secondary)', fontStyle: 'italic' },
  { tag: [t.processingInstruction, t.meta], color: 'var(--syntax-comment)' },
  { tag: t.invalid, color: 'var(--status-danger)' },
])

export const editorTheme: Extension = [chrome, syntaxHighlighting(highlight)]
