import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import 'reactflow/dist/style.css'
import './design/tokens.css'
import './app.css'
import { App } from './App.tsx'
import { DEFAULT_APPEARANCE, applyAppearance } from './design/appearance'

// The default until the user's settings load (`userStore.load`), so the first
// paint already has an accent and a text size.
applyAppearance(DEFAULT_APPEARANCE)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
