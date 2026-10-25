/** The words that say why a control of the user's settings is off: the
 *  settings are still loading, or the load failed (BUG-045). */
export function settingsWaitText({ error }: { error: string | null }): string {
  return error === null ? 'Loading your settings…' : `Your settings could not be loaded: ${error}.`
}
