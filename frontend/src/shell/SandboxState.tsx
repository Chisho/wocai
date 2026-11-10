import { ShieldCheck, ShieldOff } from 'lucide-react'

import { useAppStore } from '../store/appStore'

/** The sandbox mode in the toolbar (SPEC §4, §8; Toolbar.md): "Sandbox on"
 *  in the secondary text color, "Sandbox off" in the warning color. The
 *  icons are different, so the mode reads without color. Nothing shows
 *  until the runtime has loaded (`GET /api/runtime`). The tooltip names the
 *  Copilot CLI version that the app observed, when it has one. */
export function SandboxState() {
  const runtime = useAppStore((s) => s.runtime)
  if (!runtime) return null
  const version = runtime.copilot_version !== null ? ` Copilot CLI ${runtime.copilot_version}.` : ''
  const title = runtime.sandbox
    ? `Each stage and each Assistant turn runs in the sandbox of Copilot CLI.${version}`
    : `Copilot runs without its sandbox. This mode is for tests only.${version}`
  const Icon = runtime.sandbox ? ShieldCheck : ShieldOff
  return (
    <span
      className={`sandbox-state${runtime.sandbox ? '' : ' sandbox-state-off'}`}
      data-testid="sandbox-state"
      title={title}
    >
      <Icon aria-hidden="true" />
      {runtime.sandbox ? 'Sandbox on' : 'Sandbox off'}
    </span>
  )
}
