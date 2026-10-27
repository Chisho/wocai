// `npm run e2e`: start the e2e backend (backend/tests/e2e_backend.py: the app
// on 127.0.0.1:8701, a temporary root, the fake Copilot), wait until it
// answers, run Playwright (which starts Vite on 5174), then stop the backend.
// The backend stops when its standard input closes; if it has not stopped
// after STOP_GRACE_MS, its process tree is killed. This also occurs when
// Playwright fails and on Ctrl+C. The backend writes its log to BACKEND_LOG.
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
let exited = false
const ended = new Promise((done) =>
  backend.on('exit', () => {
    exited = true
    done()
  }),
)

async function stopBackend() {
  if (exited) return
  backend.stdin.end()
  await Promise.race([ended, sleep(STOP_GRACE_MS)])
  if (!exited) spawnSync('taskkill', ['/pid', String(backend.pid), '/T', '/F'], { stdio: 'ignore' })
}

process.on('SIGINT', () => {
  void stopBackend().then(() => process.exit(130))
})

let status = 1
try {
  const deadline = Date.now() + START_TIMEOUT_MS
  while (!(await answers())) {
    if (exited) throw new Error(`the e2e backend stopped before it answered. See ${BACKEND_LOG}.`)
    if (Date.now() > deadline) throw new Error(`the e2e backend did not answer in 60 s. See ${BACKEND_LOG}.`)
    await sleep(250)
  }
  const playwright = spawn('npx', ['playwright', 'test', ...process.argv.slice(2)], { stdio: 'inherit', shell: true })
  status = await new Promise((done) => playwright.on('exit', (code) => done(code ?? 1)))
  if (status !== 0) console.error(`e2e: the log of the backend is ${BACKEND_LOG}.`)
} catch (error) {
  console.error(`e2e: ${error.message}`)
} finally {
  await stopBackend()
}
process.exit(status)
