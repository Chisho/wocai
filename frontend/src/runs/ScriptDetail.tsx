import type { RunView } from '../api/runTypes'
import { hiddenNamesNote } from '../files/hiddenNames'
import { commandLine, scriptEnd } from './scriptRun'

/** A script run's detail (Phase 8C), in place of the stage list: what ran,
 *  how it ended, how many files it made, and how many of their names the
 *  app cannot use (SPEC §12). */
export function ScriptDetail({ script }: { script: NonNullable<RunView['script']> }) {
  const hidden = hiddenNamesNote(script.made_hidden)
  return (
    <div className="run-script-detail" data-testid="run-script-detail">
      <code>{commandLine(script)}</code>
      <span>{scriptEnd(script)}</span>
      {script.made.length > 0 && (
        <span>
          made {script.made.length}
          {script.made_truncated ? '+' : ''} file{script.made.length === 1 ? '' : 's'}
        </span>
      )}
      {hidden !== null && <span data-testid="run-script-hidden">{hidden}</span>}
    </div>
  )
}
