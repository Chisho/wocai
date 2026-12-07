# FirstRunSetup

The Copilot check page ("Set up Wocai"), shown only when the first check does not find Copilot CLI or a stored account (SPEC §14): three numbered steps on one screen, because they are a real sequence. Step 1, "Install Copilot CLI": the message of the check, the two install commands (`winget install GitHub.Copilot`, `npm install -g @github/copilot`), "Check again" and a link to Settings > Copilot (the path). Step 2, "Sign in to Copilot": the sign-in panel (below), when a check finds Copilot. Step 3, "Create your first project", when a check finds a stored account. When the first check finds Copilot and a stored account, the project picker opens at once and this page never shows.

## Use
- Each step is a `surface-2` card with `radius-node`. The number is in a 22 px circle: `text-tertiary` ring (later), `accent-ring` (current), filled `status-success` with a check (done).
- Only the current step shows its controls. A done step shows a one-line summary (step 2: "Signed in as <login>"). A later step is plain text with no card fill.
- At the end, two plain buttons: "Skip setup" (to the project picker) and "Open Settings → Copilot".

## The sign-in panel (`CopilotSignIn`)
The same panel is in step 2 and in Settings > Copilot (group "Sign-in"). It follows SPEC §8, "The sign-in to Copilot", with its exact texts.
- The account line: "Signed in as <login>" or "Not signed in", in `font-weight` 600; after a sign-in, "Signed in as <login>. Make sure that this is your account." in `status-success`. A `signed_in` with no stored account shows its message as a failure (below), not in the success style.
- The button "Sign in to Copilot" (`wc-btn primary`), "Sign in again" when an account is stored. It shows after the first read of the state. While the start waits for Copilot's code, the button is disabled and "Starting the sign-in…" shows beside it.
- While the state is `waiting`: the code in large letters (`font-mono`, `fs-heading`, weight 600, letter spacing 0.12em, on `surface-3` with `hairline` and `radius-node`) with **Copy code** (`wc-btn`); the link **Open the sign-in page** (a new tab, `rel="noopener noreferrer"`) with the URL as text beside it (`font-mono`, `fs-secondary`, `text-secondary`); the hint, "Do not show this code to another person." and "Waiting for you to finish in the browser…" (`fs-secondary`, `text-secondary`); **Cancel** (`wc-btn`).
- The panel reads the state every 2 s, only while it is `waiting` and no start or Cancel is open. Only the answer of its newest request changes the panel. A `signed_in` after a wait runs the check again; while that check runs, the check page keeps its last result, so it stays at step 2.
- A failure (the message of the server, or a request that failed) is one line in `status-danger` with `role="alert"`, above the button.
