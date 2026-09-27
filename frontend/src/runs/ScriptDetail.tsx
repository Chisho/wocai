import type { RunView } from '../api/runTypes'
import { commandLine, scriptEnd } from './scriptRun'

/** A script run's detail (Phase 8C), in place of the stage list: what ran,
 *  how it ended, and how many files it made. */
export function ScriptDetail({ script }: { script: NonNullable<RunView['script']> }) {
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
    </div>
  )
}
