import { configDefaults, defineConfig } from 'vitest/config'

// Kept separate from vite.config.ts: the root `vite` (8.x) and the `vite`
// vitest vendors internally (vitest 3.2.7 only supports vite 5-7) are
// different packages as far as TypeScript is concerned, so mixing
// `@vitejs/plugin-react`'s Plugin type (built against the root vite) into a
// `defineConfig` imported from `vitest/config` fails to typecheck. Test files
// are .tsx-capable without the plugin: esbuild applies the automatic JSX
// runtime from tsconfig's `jsx` option regardless.
export default defineConfig({
  test: {
    environment: 'jsdom',
    // The Playwright happy path (e2e/) has its own runner: `npm run e2e`.
    exclude: [...configDefaults.exclude, 'e2e/**'],
  },
})
