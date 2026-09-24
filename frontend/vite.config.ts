import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// WOCAI_BACKEND lets `npm run e2e` point the dev server at the e2e backend
// on 8701 instead of the dev container on 8700 (TASK-046).
const backend = process.env.WOCAI_BACKEND ?? 'http://localhost:8700'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': backend,
      '/ws': { target: backend.replace(/^http/, 'ws'), ws: true },
    },
  },
})
