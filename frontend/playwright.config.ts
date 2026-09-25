import { defineConfig } from '@playwright/test'

const BACKEND = 'http://127.0.0.1:8701'
const UI = 'http://localhost:5174'

export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  retries: 0,
  use: { baseURL: UI, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
  webServer: [
    {
      // The backend under test, inside the dev container, on a temporary
      // root (see backend/tests/e2e_backend.py). Never the repo's config/.
      command:
        'docker compose -f ../docker-compose.dev.yml run --rm --no-deps --name wocai-e2e ' +
        '-p 127.0.0.1:8701:8701 -e WOCAI_PROJECTS_ROOT=/tmp/e2e/projects ' +
        '-e WOCAI_CONFIG_ROOT=/tmp/e2e/config -e WOCAI_CONTAINER_NAME=wocai-e2e ' +
        'backend python -m tests.e2e_backend',
      url: `${BACKEND}/api/health`,
      timeout: 180_000,
      reuseExistingServer: false,
    },
    {
      command: 'npx vite --port 5174 --strictPort',
      url: UI,
      env: { WOCAI_BACKEND: BACKEND },
      timeout: 60_000,
      reuseExistingServer: false,
    },
  ],
})
