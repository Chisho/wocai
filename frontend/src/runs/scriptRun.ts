import type { RunView } from '../api/runTypes'

/** The command line of a script run, as one line: the path and its
 *  arguments, an argument with a space in quotes. */
export function commandLine(script: NonNullable<RunView['script']>): string {
  return [script.path, ...script.args.map((arg) => (/\s/.test(arg) || arg === '' ? JSON.stringify(arg) : arg))].join(' ')
}

/** How a script run ended, in words: the exit code when it exited. */
export function scriptEnd(script: NonNullable<RunView['script']>): string {
  const took = script.duration_s !== null ? ` after ${script.duration_s.toFixed(1)} s` : ''
  switch (script.ended) {
    case null:
      return 'running'
    case 'exit':
      return `exit code ${script.exit_code ?? '?'}${took}`
    case 'timeout':
      return `stopped at the time limit${took}`
    case 'killed':
      // The script exited, but a process it started was still running.
      return `exit code ${script.exit_code ?? '?'}, a process it started was killed${took}`
    case 'cancelled':
      return `cancelled${took}`
    case 'infrastructure':
      return 'the worker did not answer'
  }
}
