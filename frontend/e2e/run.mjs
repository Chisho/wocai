// `npm run e2e`: start the e2e backend (backend/tests/e2e_backend.py: the app
// on 127.0.0.1:8701, a temporary root, the fake Copilot), wait until it
// answers, run Playwright (which starts Vite on 5174), then stop the backend.
// The backend stops when its standard input closes; if it has not stopped
// after STOP_GRACE_MS, its process tree is killed. This also occurs when
// Playwright fails and on Ctrl+C. On Ctrl+C, Playwright (and the Vite that it
// started) gets STOP_GRACE_MS to end, then its process tree is killed too.
// The backend writes its log to BACKEND_LOG.
import { spawn, spawnSync } from 'node:child_process'
import { existsSync, openSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const HEALTH = 'http://127.0.0.1:8701/api/health'
const START_TIMEOUT_MS = 60_000
const STOP_GRACE_MS = 15_000
const BACKEND_LOG = join(tmpdir(), 'wocai-e2e-backend.log')

const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..')
const python = join(repo, '.venv', 'Scripts', 'python.exe')

async function answers() {
  try {
    return (await fetch(HEALTH)).ok
  } catch {
    return false
  }
}

const sleep = (ms) => new Promise((done) => setTimeout(done, ms))

if (!existsSync(python)) {
  console.error(`e2e: ${python} is missing. Run setup.ps1 first.`)
  process.exit(1)
}
if (await answers()) {
  console.error('e2e: a server already answers on 127.0.0.1:8701. Stop it, then run npm run e2e again.')
  process.exit(1)
}

const log = openSync(BACKEND_LOG, 'w')
const backend = spawn(python, [join('tests', 'e2e_backend.py')], {
  cwd: join(repo, 'backend'),
  stdio: ['pipe', log, log],
  windowsHide: true,
})
// The backend can stop before run.mjs closes its stdin: the write then fails
// (EPIPE), and the exit handler below already knows that it stopped.
backend.stdin.on('error', () => {})
let exited = false
const ended = new Promise((done) =>
  backend.on('exit', () => {
    exited = true
    done()
  }),
)

const killTree = (pid) => spawnSync('taskkill', ['/pid', String(pid), '/T', '/F'], { stdio: 'ignore' })

let stopping = null
/** Stop the backend one time; each caller waits for the same stop. */
function stopBackend() {
  stopping ??= (async () => {
    if (exited) return
    backend.stdin.end()
    await Promise.race([ended, sleep(STOP_GRACE_MS)])
    if (!exited) killTree(backend.pid)
  })()
  return stopping
}

// Set while Playwright runs: its process (a shell, with shell: true) and
// the promise of its exit.
let playwright = null
let playwrightEnded = null
let interrupted = false

process.on('SIGINT', () => {
  interrupted = true
  void (async () => {
    if (playwright && playwright.exitCode === null) {
      await Promise.race([playwrightEnded, sleep(STOP_GRACE_MS)])
      if (playwright.exitCode === null) killTree(playwright.pid)
    }
    await stopBackend()
    process.exit(130)
  })()
})

let status = 1
try {
  const deadline = Date.now() + START_TIMEOUT_MS
  while (!(await answers())) {
    if (exited) throw new Error(`the e2e backend stopped before it answered. See ${BACKEND_LOG}.`)
    if (Date.now() > deadline) throw new Error(`the e2e backend did not answer in 60 s. See ${BACKEND_LOG}.`)
    await sleep(250)
  }
  if (interrupted) throw new Error('stopped by Ctrl+C before the tests started.')
  playwright = spawn('npx', ['playwright', 'test', ...process.argv.slice(2)], { stdio: 'inherit', shell: true })
  playwrightEnded = new Promise((done) => playwright.on('exit', (code) => done(code ?? 1)))
  status = await playwrightEnded
  if (status !== 0) console.error(`e2e: the log of the backend is ${BACKEND_LOG}.`)
} catch (error) {
  console.error(`e2e: ${error.message}`)
} finally {
  await stopBackend()
}
process.exit(interrupted ? 130 : status)
