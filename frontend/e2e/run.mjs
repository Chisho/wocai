// `npm run e2e`: remove a container a killed previous run left behind (the
// name would otherwise block the next start), then run Playwright.
import { spawnSync } from 'node:child_process'

spawnSync('docker', ['rm', '-f', 'wocai-e2e'], { stdio: 'ignore' })
const result = spawnSync('npx', ['playwright', 'test', ...process.argv.slice(2)], { stdio: 'inherit', shell: true })
spawnSync('docker', ['rm', '-f', 'wocai-e2e'], { stdio: 'ignore' })
process.exit(result.status ?? 1)
