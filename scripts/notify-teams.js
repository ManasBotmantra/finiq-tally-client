// Runs after `npm run dist` (npm "postdist" hook):
//   1. copies the new exe into the shared OneDrive "Tally Client" folder, then
//   2. posts a release message to Teams.
// The folder is RELEASE_COPY_DIR if set, else <OneDrive for work>\Tally Client.
// The webhook URL is a secret, so it is NOT stored in git. Provide it either as the
// TEAMS_WEBHOOK_URL environment variable or in a git-ignored file named .teams-webhook
// in the repo root. Without it the step is skipped and the build still succeeds.
const fs = require('fs')
const path = require('path')

const { version } = require('../package.json')
const exeName = `BM-Agents-${version}.exe`
const MESSAGE = `New Tally Client just released!!! v${version}`

// Copies the freshly built exe to the shared OneDrive folder. Returns true on success.
function publishExe() {
  const source = path.join(__dirname, '..', 'release', exeName)
  const base = process.env.OneDriveCommercial || process.env.OneDrive
  const dir = process.env.RELEASE_COPY_DIR || (base && path.join(base, 'Tally Client'))
  if (!fs.existsSync(source)) {
    console.warn(`[publish] ${source} not found - nothing to upload.`)
    return false
  }
  if (!dir) {
    console.warn('[publish] No OneDrive folder found (set RELEASE_COPY_DIR) - not uploading.')
    return false
  }
  fs.mkdirSync(dir, { recursive: true })
  fs.copyFileSync(source, path.join(dir, exeName))
  console.log(`[publish] Copied ${exeName} to ${dir} (OneDrive syncs it from there).`)
  return true
}

async function main() {
  // Do not announce a release that people cannot download.
  if (!publishExe()) {
    console.warn('[notify-teams] Upload did not happen - not posting to Teams.')
    return
  }
  let url = process.env.TEAMS_WEBHOOK_URL
  const file = path.join(__dirname, '..', '.teams-webhook')
  if (!url && fs.existsSync(file)) url = fs.readFileSync(file, 'utf8').trim()
  if (!url) {
    console.log('[notify-teams] No webhook configured (TEAMS_WEBHOOK_URL or .teams-webhook) - skipping.')
    return
  }
  // Adaptive-card envelope, the format Teams "Workflows" webhooks expect.
  const body = {
    type: 'message',
    attachments: [
      {
        contentType: 'application/vnd.microsoft.card.adaptive',
        content: {
          $schema: 'http://adaptivecards.io/schemas/adaptive-card.json',
          type: 'AdaptiveCard',
          version: '1.4',
          body: [{ type: 'TextBlock', text: MESSAGE, wrap: true, weight: 'Bolder', size: 'Medium' }],
        },
      },
    ],
  }
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error(`Teams returned ${res.status} ${res.statusText}`)
  console.log('[notify-teams] Posted to Teams.')
}

// A failed notification must never fail the build.
main().catch((e) => console.warn('[notify-teams] Could not post:', e.message))
