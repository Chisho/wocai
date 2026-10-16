/**
 * SPEC §12: a file or folder whose name the app cannot use (not UTF-8, or a
 * character Windows does not allow) is not listed; the list says how many
 * names it hides. The same words as the backend (`runtime/tools.py`).
 * `null` when no name is hidden: the caller shows nothing.
 */
export function hiddenNamesNote(count: number): string | null {
  if (count <= 0) return null
  if (count === 1) return '1 name hidden: the app cannot use it; rename it in VS Code'
  return `${count} names hidden: the app cannot use them; rename them in VS Code`
}
