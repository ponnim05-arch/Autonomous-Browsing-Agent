# UPDATE_GUIDE.md — Automatic Update System for Autonomous Browsing Agent

Complete guide to the GitHub Releases auto-update system (electron-updater +
electron-builder). Follow the numbered sections; every step includes the exact
commands.

---

## 1. How the automatic updater works

```
GitHub Release v1.1.0                     Installed app v1.0.0
─────────────────────                     ─────────────────────────────────────
Autonomous Browser Agent                  Startup → check (15 s after launch)
 Setup 1.1.0.exe                             │ every 30 minutes while running
 Setup 1.1.0.exe.blockmap                    ▼
 latest.yml (version + sha512)            desktop/updater/updateManager.cjs
                                          (Electron main process)
                                          │ electron-updater GitHub provider
                                          │ HTTPS GET latest.yml → detects 1.1.0
                                          ▼
                                          In-app notification (bottom-right toast
                                          + Settings → Application Updates card
                                          + amber dot on the Settings tab)
                                          │ user clicks "Download and Install"
                                          ▼ HTTPS download, sha512 verified,
                                          │   delta (blockmap) when possible
                                          ▼
                                          "Update Ready!" → Restart and Install
                                          │ graceful backend shutdown
                                          ▼
                                          NSIS silent install → app relaunches
                                          User data in %APPDATA% preserved
```

Key behaviors:

- Checks run only in **packaged** builds. Development mode is disabled unless you
  explicitly set `ENABLE_DEV_UPDATE_TEST=1` (see §8).
- Downloads happen **only after user approval** (`autoDownload = false`).
- `autoInstallOnAppQuit = true`: if the user downloads but closes the app without
  restarting, the update is installed silently on the next quit.
- `allowDowngrade = false`: the app never rolls back to an older version automatically.
- All failures surface as State 5 (error toast with Retry); background check
  failures stay silent so an offline machine never gets nagged.

Files involved:

| File | Role |
| :-- | :-- |
| `desktop/updater/updateManager.cjs` | Update state machine, timers, IPC, logging |
| `desktop/preload.cjs` | `window.autonomousBrowserAgent.updates` bridge (contextBridge, fixed channels only) |
| `desktop/main.cjs` | Initializes the manager, registers the preload, validates origins |
| `frontend/src/lib/desktop.ts` | Typed bridge + `useUpdater()` hook |
| `frontend/src/components/UpdateNotification.tsx` | Floating toast (5 states) |
| `frontend/src/views/SettingsView.tsx` | Settings "Application Updates" card |
| `.github/workflows/desktop-release.yml` | CI build + publish on `v*` tags |

## 2. Configure the GitHub repository details

Already configured in `desktop/package.json`:

```json
"build": {
  "appId": "com.ponnim05.autonomousbrowseragent",
  "publish": {
    "provider": "github",
    "owner": "ponnim05-arch",
    "repo": "Autonomous-Browsing-Agent",
    "releaseType": "release"
  }
}
```

To point updates at a different repository, change `owner`/`repo` — nothing else
needs to change; the packaged app reads this configuration at build time.

## 3. Configure GitHub publishing credentials

No token is ever hardcoded or shipped inside the app.

- **GitHub Actions (recommended):** the workflow uses the built-in
  `secrets.GITHUB_TOKEN` (`GH_TOKEN` env, `permissions: contents: write`). Nothing
  to configure manually.
- **Local publishing:** create a personal access token with `repo` scope
  (GitHub → Settings → Developer settings → Personal access tokens) and export it
  for the command only:
  ```powershell
  $env:GH_TOKEN = "ghp_yourTokenHere"
  npx electron-builder --win --publish always
  Remove-Item Env:\GH_TOKEN
  ```

`electron-builder` publishes: the installer EXE, `*.exe.blockmap` (differential
updates) and **`latest.yml`** (update metadata). All three are required by
electron-updater.

## 4. Increase the application version

Edit **one** field — `version` in `desktop/package.json`:

```json
"version": "1.2.0"
```

Semver rules: `MAJOR.MINOR.PATCH`. The installer name, release tag and the
`latest.yml` version that clients compare against all derive from this field.
(Optional convenience: `npm version patch --prefix desktop --no-git-tag-version`.)

## 5. Build a new installer

Full local build (backend + frontend + Chromium + installer):

```powershell
.\scripts\build-desktop.ps1
```

Installer-only (requires `backend/dist/agent-backend`, `frontend/dist`,
`backend/build/ms-playwright` from the full build):

```powershell
npm --prefix desktop run dist:win
```

Output: `desktop\release\Autonomous Browser Agent Setup <version>.exe` plus
`.exe.blockmap` and `latest.yml`.

## 6. Publish a new GitHub Release

### Automated (tag push — recommended)

```bash
git add -A
git commit -m "Release v1.3.0"
git tag v1.3.0
git push origin <branch> --tags
```

The `Desktop Release` workflow builds on `windows-latest` and runs
`electron-builder --win nsis --publish always`, creating the GitHub Release
`v1.3.0` with all required assets. Verify the release page afterwards: EXE +
blockmap + `latest.yml` must be present.

### Automated (manual dispatch)

GitHub → Actions → **Desktop Release** → *Run workflow* → check **Publish**.

Either way the workflow uploads into a hidden draft and makes the release public
only when every file is there.

### Direct local publish

```powershell
$env:GH_TOKEN = "ghp_yourTokenHere"
npx electron-builder --win --publish always
```

### Manual fallback (no token / no CI)

1. Build locally (§5).
2. On GitHub → Releases → **Draft a new release** → tag `v1.3.0` (create the tag
   on the release commit first: `git tag v1.3.0 && git push origin v1.3.0`).
3. Upload **all three** artifacts: the `.exe`, the `.exe.blockmap`, and
   `latest.yml` from `desktop\release`. Uploading only the EXE breaks updates —
   clients need `latest.yml` for discovery and integrity.
4. Write release notes (plain text; they are shown in the in-app update card).
5. **Publish release.** Clients pick it up at the next check.

> Do not assume that pushing a tag alone publishes anything — without the
> workflow run completing (or a manual upload), no release exists.

## 7. Test automatic updates

### Real end-to-end test (1.0.0 → 1.1.0)

1. Temporarily set `desktop/package.json` version to `1.0.0`, build
   (`.\scripts\build-desktop.ps1`) and install `Setup 1.0.0.exe`.
2. Restore version to `1.1.0`, commit, tag `v1.1.0`, push → CI publishes the
   release (or publish locally per §6).
3. Launch the installed app. Within ~15 s it checks, shows "New Update Available!
   v1.0.0 → v1.1.0", click **Download and Install**, watch progress, then
   **Restart and Install**. The app exits, installs, and relaunches at 1.1.0 with
   all settings and data intact (`%APPDATA%\Autonomous Browser Agent`).

### Local feed test (no GitHub needed)

Serve a fake feed on localhost and point a dev build at it:

1. Create `desktop\dev-app-update.yml`:
   ```yaml
   provider: generic
   url: http://127.0.0.1:8080
   channel: latest
   ```
2. Copy `latest.yml`, the installer and the blockmap into a folder and serve it:
   ```powershell
   python -m http.server 8080 --directory C:\update-feed
   ```
3. Run with `ENABLE_DEV_UPDATE_TEST=1` in `%APPDATA%\Autonomous Browser Agent\.env`
   (or as env var) and `npm --prefix desktop start`. In dev the updater reads
   `dev-app-update.yml`; the version in `desktop/package.json` must be LOWER than
   the feed version to trigger detection.

### Covered test matrix

| # | Case | Result |
| :-- | :-- | :-- |
| 1 | Installed = latest (1.0.0 vs 1.0.0) | `update-not-available` → no notification, "You are using the latest version." in settings |
| 2 | New release available (1.0.0 → 1.1.0) | Toast + settings card + navbar dot appear |
| 3 | Download and Install clicked | Progress toast + card progress bar with % and MB |
| 4 | Download completes | "Update Ready!" with Restart and Install |
| 5 | Restart and Install clicked | Graceful backend stop → NSIS install → relaunch on new version |
| 6 | No internet | App unaffected; background failures silent; manual check shows error + Retry |
| 7 | Release/feed unavailable | Error state with Retry + manual GitHub fallback link |
| 8 | "Later" clicked | Version remembered (localStorage), not re-nagged; still visible in settings |
| 9 | Agent task running | Checks and downloads are background; UI never blocks; install only happens after explicit user action (or on quit) |
| 10 | Two checks triggered simultaneously | Guarded (`checkInFlight`); only one executes |
| 11 | Development mode | Updates disabled unless `ENABLE_DEV_UPDATE_TEST=1` |
| 12 | Already latest | No unnecessary notification |

The state machine is additionally covered by a mocked-updater unit suite
(47 assertions: dedup, failure recovery, silent install args, untrusted IPC
rejection, payload shape).

## 8. Stable and beta release channels

Channel is configurable per user via the app's `.env`
(`%APPDATA%\Autonomous Browser Agent\.env`):

| Setting | Values | Effect |
| :-- | :-- | :-- |
| `UPDATE_CHANNEL` | `latest` (default) / `beta` | `latest` reads `latest.yml` (stable releases); `beta` reads `beta.yml` |
| `UPDATE_ALLOW_PRERELEASE` | `0`/`1` | `1` lets the client accept releases marked *pre-release* on GitHub |

Publishing a beta: bump to a prerelease version (e.g. `1.3.0-beta.1`), build, and
publish — electron-builder generates `beta.yml` for prerelease versions. Users on
the stable channel never see betas; opt-in users set `UPDATE_CHANNEL=beta`.

Staged rollout alternative: set `"releaseType": "draft"` in
`desktop/package.json → build.publish` (or draft the release manually) — draft
assets are invisible to update clients until you press *Publish release*.

## 9. Troubleshooting update failures

Log file: `%APPDATA%\Autonomous Browser Agent\updater.log`.

| Symptom | Likely cause | Fix |
| :-- | :-- | :-- |
| Never detects a release | `latest.yml` missing on the release | Re-upload it (§6 manual) |
| "Update check failed: HttpError 404" | Tag/version mismatch | Release tag must match `v<version>` from `desktop/package.json` |
| Download fails mid-way | Network interruption | Retry (auto-cleans partial state); delta download falls back to full EXE |
| "Download failed: ... sha512 checksum mismatch" | Corrupted upload | Re-upload the EXE + blockmap + latest.yml |
| Install does nothing | App or backend still running | The app stops the backend on quit; check `backend.log` |
| Update loops between versions | Someone re-published an older version | `allowDowngrade=false` prevents this; republish a higher version |
| Dev build shows "Updates are disabled" | Expected | Set `ENABLE_DEV_UPDATE_TEST=1` (§7 local feed test) |
| GitHub rate limit (403) | Too many checks | Raise `AUTO_UPDATE_INTERVAL_MS` in the app `.env` |

Security notes: downloads are HTTPS-only from the configured GitHub repository;
every downloaded installer is verified against the SHA-512 checksum published in
`latest.yml` and differential downloads are SHA-256-verified via the blockmap.
The app is currently **not code-signed** (no certificate configured), so
Windows SmartScreen may warn on first run. To add signing later, provide
`CSC_LINK` + `CSC_KEY_PASSWORD` environment variables at build time and set
`build.win.publisherName` — electron-updater then additionally verifies the
authenticode signature. Until then, integrity rests on the checksums above
(no stronger claim is made).
