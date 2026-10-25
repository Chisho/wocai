import type { StaleNote } from '../api/runTypes'
import { formatWhen } from '../time'

/**
 * The sentence of a stale Output (Pass 8, SPEC §7): the title of the
 * "stale" badge on its row and the text of its inspector pane. The words
 * are the ones of the backend's `stale_sentence` (`store/outputs.py`); the
 * times are said as the panels say them. It says "this file", so it needs
 * no file name.
 */
export function staleSentence(note: StaleNote): string {
  const now = new Date()
  return (
    `Stale. Run ${note.run} made this file in stage ${note.made_by} from the results of ` +
    `${note.stage} of ${formatWhen(note.based_on, now)}. Stage run ${note.stage_run} made new results of ` +
    `${note.stage} on ${formatWhen(note.since, now)}. To make this file again, run stage ${note.made_by} ` +
    'alone, or run the agent.'
  )
}
