/** The words that say why a control of the user's settings is off: the
 *  settings are still loading, or the load failed (BUG-045). A server message
 *  ends in a full stop already; the text adds none a second time. */
export function settingsWaitText({ error }: { error: string | null }): string {
  return error === null ? 'Loading your settings…' : `Your settings could not be loaded: ${error.replace(/\.$/, '')}.`
}
