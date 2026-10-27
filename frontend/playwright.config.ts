import { defineConfig } from '@playwright/test'

const BACKEND = 'http://127.0.0.1:8701'
const UI = 'http://localhost:5174'

export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  retries: 0,
  use: { baseURL: UI, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
  // The backend under test (backend/tests/e2e_backend.py: a temporary root
  // and the fake Copilot, never the repo's config/ or projects/) is started
  // and stopped by e2e/run.mjs: run the specs with `npm run e2e`.
  webServer: [
    {
      command: 'npx vite --port 5174 --strictPort',
      url: UI,
      env: { WOCAI_BACKEND: BACKEND },
      timeout: 60_000,
      reuseExistingServer: false,
    },
  ],
})
