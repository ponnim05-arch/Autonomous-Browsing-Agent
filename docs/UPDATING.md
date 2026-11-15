# Automatic Update System — Operations Guide

This document explains how the Autonomous Browser Agent desktop application receives
automatic updates, how to publish a new release, how to run staged rollouts, how to
roll back, and what is guaranteed about user data and update integrity.

---

## 1. Architecture

```
 Developer workflow                    User machine
 ───────────────────                   ─────────────────────────────────────────────
 1. Edit code                          desktop/updater/updateManager.cjs
 2. Bump desktop/package.json            Electron main process (state machine)
 3. Commit + tag vX.Y.Z                  │ electron-updater (autoUpdater)
 4. Push tag                             │ GitHub Releases feed (latest.yml)
 5. GitHub Actions builds               preload.cjs
    └─ PyInstaller backend                 contextBridge → window.autonomousBrowserAgent
    └─ Vite React build                  │
    └─ Playwright Chromium bundle        React UI (Settings → Application Updates)
    └─ electron-builder NSIS               7 update states + progress + install
    └─ --publish always → Release
```

Components:

| Component | Path | Role |
| :-- | :-- | :-- |
| Update controller | `desktop/updater/updateManager.cjs` | State machine (`idle → checking → available → downloading → downloaded → installing`), event handling, IPC registration, updater log |
| Preload bridge | `desktop/preload.cjs` | Exposes a minimal, fixed-channel API (`window.autonomousBrowserAgent.updates`) to React; no Node APIs leak into the renderer |
| React hook | `frontend/src/lib/desktop.ts` | `useUpdater()` — status subscription + actions |
| Settings UI | `frontend/src/views/SettingsView.tsx` | "Application Updates" card with all 7 states |
| Release pipeline | `.github/workflows/desktop-release.yml` | Windows runner: builds backend + frontend + installer, publishes to GitHub Releases |

Update feed configuration (owner/repo) is baked into the packaged app by
electron-builder from `desktop/package.json → build.publish`. The renderer cannot
influence the feed, URLs, or commands — IPC handlers accept **no renderer arguments**
and reject senders whose origin is not the app's own loopback UI origin.

---

## 2. Publishing a release (full workflow)

1. Make your changes and verify them locally:
   ```powershell
   .\scripts\build-desktop.ps1
   ```
   (or press "Check for updates" will not work locally — unpackaged builds have
   updates disabled; see §7.)

2. Bump the version in **`desktop/package.json`** (semver, e.g. `1.2.0` → `1.3.0`).
   This single field drives the installer version, the release tag and the
   `latest.yml` that clients compare against.

3. Commit and tag:
   ```bash
   git add -A
   git commit -m "Release v1.3.0"
   git tag v1.3.0
   git push origin main --tags        # adjust branch as appropriate
   ```

4. GitHub Actions (`Desktop Release`) runs on `windows-latest`:
   - Python 3.13 + `backend/requirements-desktop.txt` (PyInstaller)
   - `npm ci --prefix frontend` + production build
   - Playwright Chromium into `backend/build/ms-playwright`
   - `npm ci --prefix desktop` + `electron-builder --win nsis --publish always`
   - Publishes `Autonomous Browser Agent Setup 1.3.0.exe`, `*.exe.blockmap`,
     `latest.yml` to the GitHub Release `v1.3.0`.

5. Verify the release assets on GitHub: the `.exe`, the `.exe.blockmap`
   (enables delta downloads) and **`latest.yml`** are all required.

Installed clients detect the new release automatically (startup check + 30-minute
interval; downloads start only after the user approves) and show
"Update Ready! → Restart and Install".

---

## 3. Manual CI run (no release)

Actions → **Desktop Release** → *Run workflow* → leave *Publish* unchecked.
The installer is built and uploaded as a workflow artifact without creating a
release. Tick *Publish* to publish a release for the version currently in
`desktop/package.json`.

---

## 4. Staged rollout

Update clients only ever see **published** releases — `latest.yml` inside a draft
release is not publicly accessible, which makes drafts a natural staging area:

1. Set `"releaseType": "draft"` in `desktop/package.json → build.publish`
   (or keep `release` and manually unpublish later — drafts are cleaner).
2. Publish via CI as usual; the release appears as a **draft**.
3. Test by installing the draft's `.exe` manually (the updater cannot see it,
   so this does not affect production users).
4. When satisfied, edit the release on GitHub and press **Publish release**.
   All installed clients will pick it up at their next check.

Prerelease testing: setting `UPDATE_ALLOW_PRERELEASE=1` in the user's
`%APPDATA%\Autonomous Browser Agent\.env` makes a client accept releases marked
as *pre-release* on GitHub (used with `"releaseType": "release"` + semver
prerelease tags such as `1.3.0-beta.1`).

---

## 5. Rollback

`autoUpdater.allowDowngrade = false` prevents installed clients from
"downgrading" to an older version automatically (this also protects against
rollback/downgrade attacks). To roll users back:

1. Restore the version in `desktop/package.json` **and bump the patch digit**
   (e.g. rollback to `1.2.1`) so it is greater than the bad release, then publish
   a release containing the reverted code.
2. Alternatively, keep the bad release unpublished/draft and let users reinstall
   an older installer manually from GitHub Releases — user data in
   `%APPDATA%\Autonomous Browser Agent` survives any reinstall.

---

## 6. User data & integrity guarantees

- **User data:** NSIS upgrades install in place and never touch
  `%APPDATA%\Autonomous Browser Agent` (the app's `userData`: `.env` API keys,
  `data/experiments.db`, `logs/`, `backend.log`, `updater.log`).
  `nsis.deleteAppDataOnUninstall` is explicitly `false`.
- **Integrity:** electron-updater verifies every downloaded update against the
  SHA-512 checksum published in `latest.yml`, and uses the `.exe.blockmap` for
  SHA-256-verified differential (delta) downloads. A corrupted or tampered
  installer is rejected and surfaces as STATE 7 (error) in the UI.
- **Backend safety:** clicking *Restart and Install* quits the app; the existing
  `before-quit` handler gracefully stops the spawned `agent-backend.exe` before
  the NSIS update runs, then the app relaunches automatically.

---

## 7. Local development behavior

| Situation | Behavior |
| :-- | :-- |
| `npm start` / unpackaged dev build | Updater disabled (STATE *disabled*): "Updates are disabled in development builds." |
| `DISABLE_AUTO_UPDATE=1` in the app's `.env` | Updates disabled at runtime |
| `AUTO_UPDATE_INTERVAL_MS` in the app's `.env` | Overrides the 30-minute check interval (clamped to 5 min – 24 h) |
| First release with the updater (`v1.2.0`) | Users on `v1.1.0` must install `v1.2.0` manually **once** — 1.1.0 has no updater. Every release after that is automatic. |

The updater writes `%APPDATA%\Autonomous Browser Agent\updater.log` for support
diagnostics.

---

## 8. Dependency security posture (documented, reproducible)

- `npm audit --omit=dev` → **0 vulnerabilities** in both `desktop/` and the deploy root.
- Desktop: `electron@^45.3.2` (security-supported major; 41.x was EOL with 8 high
  advisories), `electron-builder@^26.18.0`, `electron-updater@^6.8.11`.
- One scoped npm override in `desktop/package.json`:
  `"minimatch@>=7.0.0 <11.0.1": "^11.0.8"` — patches GHSA-g3hv-75wg-m249 for the
  two build-time consumers (`app-builder-lib`, `@electron/universal`) while leaving
  `glob@7`/`rimraf@2` on their required minimatch 3/5 (unaffected).
  Verified against electron-builder's real filter/fileMatcher code paths and
  `@electron/asar` packaging.
- `undici` (6.29.1 / 7.30.2) and `fast-uri` (3.1.9) were updated in-range.
- The deploy root `package.json` no longer carries `electron-builder` /
  `electron-updater` (unused there; they were the source of its audit findings).
- CI runs `npm audit --omit=dev` on both projects as a non-blocking report step.
