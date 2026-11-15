const { app, BrowserWindow, ipcMain } = require("electron");
const { autoUpdater } = require("electron-updater");
const fs = require("node:fs");
const path = require("node:path");

const DEFAULT_CHECK_INTERVAL_MS = 30 * 60 * 1000;
const MIN_CHECK_INTERVAL_MS = 5 * 60 * 1000;
const MAX_CHECK_INTERVAL_MS = 24 * 60 * 60 * 1000;
const STARTUP_CHECK_DELAY_MS = 15 * 1000;
const PROGRESS_BROADCAST_INTERVAL_MS = 500;
const INSTALL_DISPATCH_DELAY_MS = 300;
const RELEASE_API_TIMEOUT_MS = 10 * 1000;

// Public, unauthenticated metadata checks. Publishing stays with electron-builder
// (GH_TOKEN, CI only); the packaged app never carries credentials.
const RELEASE_API_LATEST_URL =
  "https://api.github.com/repos/ponnim05-arch/Autonomous-Browsing-Agent/releases/latest";

const STATE = Object.freeze({
  IDLE: "idle",
  CHECKING: "checking",
  AVAILABLE: "available",
  NOT_AVAILABLE: "not-available",
  DOWNLOADING: "downloading",
  DOWNLOADED: "downloaded",
  INSTALLING: "installing",
  ERROR: "error",
  DISABLED: "disabled",
});

const IPC = Object.freeze({
  CHECK: "updates:check",
  STATUS: "updates:status",
  DOWNLOAD: "updates:download",
  INSTALL: "updates:install",
});

const DOWNLOADABLE_STATES = new Set([STATE.AVAILABLE, STATE.ERROR, STATE.DOWNLOADING]);

const VERSION_PATTERN = /^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$/;

function parseVersion(input) {
  if (typeof input !== "string") return null;
  const cleaned = input.trim().replace(/^[vV]/, "");
  const match = cleaned.match(VERSION_PATTERN);
  if (!match) return null;
  return {
    version: cleaned,
    major: Number(match[1]),
    minor: Number(match[2]),
    patch: Number(match[3]),
    prerelease: match[4] ?? null,
  };
}

function compareVersions(a, b) {
  const va = parseVersion(a);
  const vb = parseVersion(b);
  if (!va || !vb) return 0;
  if (va.major !== vb.major) return va.major - vb.major;
  if (va.minor !== vb.minor) return va.minor - vb.minor;
  if (va.patch !== vb.patch) return va.patch - vb.patch;
  if (va.prerelease === vb.prerelease) return 0;
  if (va.prerelease === null) return 1;
  if (vb.prerelease === null) return -1;
  return va.prerelease < vb.prerelease ? -1 : 1;
}

class UpdateManager {
  constructor() {
    this.state = STATE.IDLE;
    this.status = {
      state: STATE.IDLE,
      currentVersion: null,
      availableVersion: null,
      releaseName: null,
      releaseNotes: "",
      releaseUrl: null,
      publishedAt: null,
      progress: null,
      error: null,
      checkedAt: null,
    };
    this.trustedOrigins = new Set();
    this.enabled = false;
    this.allowPrerelease = false;
    this.channel = "latest";
    this.httpFetch = (url, options) => globalThis.fetch(url, options);
    this.checkTimer = null;
    this.startupTimer = null;
    this.checkInFlight = false;
    this.downloadInFlight = false;
    this.checkWasManual = false;
    this.lastProgressBroadcast = 0;
    this.logFile = null;
  }

  init({ intervalMs, disabled, allowPrerelease, channel, logDir } = {}) {
    this.status.currentVersion = app.getVersion();
    this.enabled = !disabled;
    this.allowPrerelease = allowPrerelease === true;
    this.channel = typeof channel === "string" && channel.trim() ? channel.trim().toLowerCase() : "latest";

    if (!this.enabled) {
      this.setState(STATE.DISABLED);
      return this.getStatus();
    }

    if (logDir) {
      this.logFile = path.join(logDir, "updater.log");
    }

    const interval = Math.min(
      Math.max(Number(intervalMs) || DEFAULT_CHECK_INTERVAL_MS, MIN_CHECK_INTERVAL_MS),
      MAX_CHECK_INTERVAL_MS,
    );

    autoUpdater.autoDownload = false;
    autoUpdater.autoInstallOnAppQuit = true;
    autoUpdater.allowDowngrade = false;
    autoUpdater.allowPrerelease = allowPrerelease === true;
    if (typeof channel === "string" && channel.trim()) {
      autoUpdater.channel = channel.trim();
    }
    autoUpdater.disableWebInstaller = true;
    autoUpdater.logger = this.buildLogger();

    this.attachAutoUpdaterEvents();
    this.registerIpcHandlers();

    this.startupTimer = setTimeout(() => {
      this.startupTimer = null;
      this.checkForUpdates({ manual: false }).catch(() => {});
    }, STARTUP_CHECK_DELAY_MS);
    if (typeof this.startupTimer.unref === "function") this.startupTimer.unref();

    this.checkTimer = setInterval(() => {
      this.checkForUpdates({ manual: false }).catch(() => {});
    }, interval);
    if (typeof this.checkTimer.unref === "function") this.checkTimer.unref();

    this.broadcast();
    return this.getStatus();
  }

  setTrustedOrigin(origin) {
    if (typeof origin === "string" && origin.startsWith("http")) {
      this.trustedOrigins.add(origin);
    }
  }

  getStatus() {
    return {
      ...this.status,
      progress: this.status.progress ? { ...this.status.progress } : null,
    };
  }

  assertTrustedSender(event) {
    let origin = null;
    try {
      origin = new URL(event.senderFrame?.url ?? "").origin;
    } catch {
      origin = null;
    }
    if (!origin || !this.trustedOrigins.has(origin)) {
      throw new Error("Update request rejected: untrusted sender.");
    }
  }

  registerIpcHandlers() {
    ipcMain.handle(IPC.CHECK, (event) => {
      this.assertTrustedSender(event);
      return this.checkForUpdates({ manual: true });
    });
    ipcMain.handle(IPC.STATUS, (event) => {
      this.assertTrustedSender(event);
      return this.getStatus();
    });
    ipcMain.handle(IPC.DOWNLOAD, (event) => {
      this.assertTrustedSender(event);
      return this.startDownload();
    });
    ipcMain.handle(IPC.INSTALL, (event) => {
      this.assertTrustedSender(event);
      return this.installUpdate();
    });
  }

  attachAutoUpdaterEvents() {
    autoUpdater.on("checking-for-update", () => {
      this.setState(STATE.CHECKING);
    });

    autoUpdater.on("update-available", (info) => {
      this.status.availableVersion = info?.version ?? this.status.availableVersion;
      this.status.releaseNotes = this.normalizeReleaseNotes(info?.releaseNotes);
      this.status.checkedAt = new Date().toISOString();
      this.setState(STATE.AVAILABLE);
    });

    autoUpdater.on("update-not-available", () => {
      this.status.availableVersion = null;
      this.status.releaseName = null;
      this.status.releaseNotes = "";
      this.status.releaseUrl = null;
      this.status.publishedAt = null;
      this.status.checkedAt = new Date().toISOString();
      this.setState(STATE.NOT_AVAILABLE);
    });

    autoUpdater.on("download-progress", (progress) => {
      this.status.progress = {
        percent: Math.min(100, Math.max(0, Number(progress?.percent) || 0)),
        bytesPerSecond: Number(progress?.bytesPerSecond) || 0,
        transferred: Number(progress?.transferred) || 0,
        total: Number(progress?.total) || 0,
      };
      this.setState(STATE.DOWNLOADING, { throttle: true });
    });

    autoUpdater.on("update-downloaded", (info) => {
      this.downloadInFlight = false;
      if (info?.version) this.status.availableVersion = info.version;
      this.status.progress = null;
      this.status.error = null;
      this.status.checkedAt = new Date().toISOString();
      this.setState(STATE.DOWNLOADED);
    });

    autoUpdater.on("error", (error) => {
      const message = error?.message ?? String(error);
      if (this.downloadInFlight) {
        this.downloadInFlight = false;
        this.fail(`Download failed: ${message}`);
        return;
      }
      if (this.state === STATE.CHECKING) {
        this.checkInFlight = false;
        if (this.checkWasManual) {
          this.fail(`Update check failed: ${message}`);
        } else {
          this.logError(`Background update check failed: ${message}`);
          this.state = STATE.IDLE;
          this.status.state = STATE.IDLE;
          this.broadcast();
        }
        return;
      }
      this.logError(`Updater error: ${message}`);
    });
  }

  shouldUseReleaseApi() {
    return !this.allowPrerelease && this.channel === "latest";
  }

  async fetchLatestRelease() {
    try {
      const response = await this.httpFetch(RELEASE_API_LATEST_URL, {
        headers: {
          Accept: "application/vnd.github+json",
          "User-Agent": "Autonomous-Browsing-Agent-Updater",
        },
        signal: AbortSignal.timeout(RELEASE_API_TIMEOUT_MS),
      });

      if (response.status === 404) {
        return { status: "no-releases" };
      }

      if (response.status === 403) {
        const remaining = response.headers?.get?.("x-ratelimit-remaining");
        return {
          status: remaining === "0" ? "rate-limited" : "error",
          error: `GitHub API returned 403 (rate limit remaining: ${remaining ?? "unknown"})`,
        };
      }

      if (!response.ok) {
        return { status: "error", error: `GitHub API returned HTTP ${response.status}` };
      }

      const contentType = response.headers?.get?.("content-type") ?? "";
      if (!contentType.includes("application/json")) {
        return { status: "error", error: `GitHub API returned unexpected content type: ${contentType || "none"}` };
      }

      const payload = await response.json();
      if (!payload || typeof payload !== "object" || typeof payload.tag_name !== "string") {
        return { status: "error", error: "GitHub API returned an invalid release payload" };
      }

      const parsed = parseVersion(payload.tag_name);
      if (!parsed) {
        return { status: "error", error: `GitHub API returned an invalid release tag: ${payload.tag_name}` };
      }

      const assets = Array.isArray(payload.assets) ? payload.assets : [];
      return {
        status: "ok",
        release: {
          version: parsed.version,
          name: typeof payload.name === "string" ? payload.name : "",
          body: typeof payload.body === "string" ? payload.body : "",
          publishedAt: typeof payload.published_at === "string" ? payload.published_at : null,
          url: typeof payload.html_url === "string" && payload.html_url.startsWith("https://") ? payload.html_url : null,
          hasUpdateMetadata: assets.some((asset) => asset && asset.name === "latest.yml"),
        },
      };
    } catch (error) {
      return { status: "error", error: error?.message ?? String(error) };
    }
  }

  applyReleaseResult(release) {
    const currentVersion = this.status.currentVersion ?? app.getVersion();
    const isNewer = compareVersions(release.version, currentVersion) > 0;
    this.status.checkedAt = new Date().toISOString();

    if (isNewer) {
      this.status.availableVersion = release.version;
      this.status.releaseName = release.name || null;
      this.status.releaseNotes = release.body || "";
      this.status.releaseUrl = release.url;
      this.status.publishedAt = release.publishedAt;
      this.setState(STATE.AVAILABLE);
      if (!release.hasUpdateMetadata) {
        this.logError(`Release ${release.version} has no latest.yml asset; download may fail.`);
      }
    } else {
      this.status.availableVersion = null;
      this.status.releaseName = null;
      this.status.releaseNotes = "";
      this.status.releaseUrl = null;
      this.status.publishedAt = null;
      this.setState(STATE.NOT_AVAILABLE);
    }
  }

  async checkForUpdates({ manual = true } = {}) {
    if (!this.enabled) return this.getStatus();
    if (
      this.checkInFlight ||
      this.downloadInFlight ||
      this.state === STATE.DOWNLOADING ||
      this.state === STATE.DOWNLOADED ||
      this.state === STATE.INSTALLING
    ) {
      if (manual) this.broadcast();
      return this.getStatus();
    }

    this.checkWasManual = manual;
    this.checkInFlight = true;
    this.status.error = null;
    this.setState(STATE.CHECKING);

    try {
      if (this.shouldUseReleaseApi()) {
        const result = await this.fetchLatestRelease();

        if (result.status === "ok") {
          this.applyReleaseResult(result.release);
          return this.getStatus();
        }

        if (result.status === "no-releases") {
          this.status.checkedAt = new Date().toISOString();
          this.status.availableVersion = null;
          this.status.releaseName = null;
          this.status.releaseNotes = "";
          this.status.releaseUrl = null;
          this.status.publishedAt = null;
          this.setState(STATE.NOT_AVAILABLE);
          return this.getStatus();
        }

        this.logError(
          `Release metadata check failed (${result.status}); falling back to electron-updater. ${result.error ?? ""}`,
        );
      }

      await autoUpdater.checkForUpdates();
      if (this.state === STATE.CHECKING) {
        this.checkInFlight = false;
        if (manual) {
          this.fail("Update service returned no result.");
        } else {
          this.logError("Background update check returned no result.");
          this.state = STATE.IDLE;
          this.status.state = STATE.IDLE;
          this.broadcast();
        }
      }
    } catch (error) {
      this.checkInFlight = false;
      const message = error?.message ?? String(error);
      if (manual) {
        this.fail(`Update check failed: ${message}`);
      } else {
        this.logError(`Background update check failed: ${message}`);
        if (this.state === STATE.CHECKING) {
          this.state = STATE.IDLE;
          this.status.state = STATE.IDLE;
          this.broadcast();
        }
      }
    } finally {
      this.checkInFlight = false;
    }
    return this.getStatus();
  }

  async startDownload() {
    if (!this.enabled) return this.getStatus();
    if (this.downloadInFlight) return this.getStatus();
    if (this.state === STATE.DOWNLOADED) return this.getStatus();

    const canDownload = Boolean(this.status.availableVersion) && DOWNLOADABLE_STATES.has(this.state);
    if (!canDownload) {
      this.fail("No update is available to download.");
      return this.getStatus();
    }

    this.downloadInFlight = true;
    this.status.error = null;
    this.status.progress = { percent: 0, bytesPerSecond: 0, transferred: 0, total: 0 };
    this.setState(STATE.DOWNLOADING);

    try {
      await autoUpdater.downloadUpdate();
    } catch (error) {
      this.downloadInFlight = false;
      this.fail(`Download failed: ${error?.message ?? String(error)}`);
    }
    return this.getStatus();
  }

  installUpdate() {
    if (!this.enabled) return this.getStatus();
    if (this.state !== STATE.DOWNLOADED) {
      this.fail("No downloaded update is ready to install.");
      return this.getStatus();
    }

    this.clearTimers();
    this.setState(STATE.INSTALLING);
    setTimeout(() => {
      try {
        autoUpdater.quitAndInstall(true, true);
      } catch (error) {
        this.fail(`Installation failed: ${error?.message ?? String(error)}`);
      }
    }, INSTALL_DISPATCH_DELAY_MS);
    return this.getStatus();
  }

  setState(nextState, { throttle = false } = {}) {
    if (this.state === nextState) {
      if (throttle) {
        const now = Date.now();
        if (now - this.lastProgressBroadcast < PROGRESS_BROADCAST_INTERVAL_MS) return;
        this.lastProgressBroadcast = now;
      }
      this.broadcast();
      return;
    }
    this.state = nextState;
    this.status.state = nextState;
    this.lastProgressBroadcast = Date.now();
    this.broadcast();
  }

  fail(message) {
    this.status.error = message;
    this.logError(message);
    this.setState(STATE.ERROR);
  }

  clearTimers() {
    if (this.startupTimer) {
      clearTimeout(this.startupTimer);
      this.startupTimer = null;
    }
    if (this.checkTimer) {
      clearInterval(this.checkTimer);
      this.checkTimer = null;
    }
  }

  broadcast() {
    const status = this.getStatus();
    for (const win of BrowserWindow.getAllWindows()) {
      try {
        if (!win.isDestroyed()) win.webContents.send(IPC.STATUS, status);
      } catch {
        continue;
      }
    }
  }

  normalizeReleaseNotes(notes) {
    if (typeof notes === "string") return notes;
    if (Array.isArray(notes)) {
      return notes.map((item) => (typeof item === "string" ? item : item?.note ?? "")).join("\n");
    }
    return "";
  }

  logError(message) {
    const line = `[${new Date().toISOString()}] ${message}\n`;
    if (this.logFile) {
      try {
        fs.appendFileSync(this.logFile, line);
      } catch {
        return;
      }
    }
    console.error(`[updater] ${message}`);
  }

  buildLogger() {
    const write = (level, message, args) => {
      const details = args
        .map((part) => (typeof part === "object" && part !== null ? JSON.stringify(part) : String(part)))
        .join(" ");
      const line = `[${new Date().toISOString()}] [${level}] ${message} ${details}`.trimEnd() + "\n";
      if (this.logFile) {
        try {
          fs.appendFileSync(this.logFile, line);
        } catch {
          return;
        }
      }
      const sink = level === "error" ? console.error : level === "warn" ? console.warn : console.log;
      sink(`[updater] ${line.trim()}`);
    };
    return {
      info: (message, ...args) => write("info", message, args),
      warn: (message, ...args) => write("warn", message, args),
      error: (message, ...args) => write("error", message, args),
      debug: () => {},
    };
  }
}

module.exports = new UpdateManager();
module.exports.UpdateManager = UpdateManager;
module.exports.STATE = STATE;
module.exports.IPC = IPC;
module.exports.compareVersions = compareVersions;
module.exports.parseVersion = parseVersion;
