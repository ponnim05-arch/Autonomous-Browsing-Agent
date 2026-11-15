const { contextBridge, ipcRenderer } = require("electron");

const STATUS_CHANNEL = "updates:status";

const INVOKE_CHANNELS = Object.freeze({
  check: "updates:check",
  status: "updates:status",
  download: "updates:download",
  install: "updates:install",
});

const statusListeners = new Map();
let nextListenerId = 0;

ipcRenderer.on(STATUS_CHANNEL, (_event, status) => {
  for (const callback of statusListeners.values()) {
    try {
      callback(status);
    } catch {
      continue;
    }
  }
});

contextBridge.exposeInMainWorld("autonomousBrowserAgent", {
  isDesktop: true,
  updates: {
    checkForUpdates: () => ipcRenderer.invoke(INVOKE_CHANNELS.check),
    getUpdateStatus: () => ipcRenderer.invoke(INVOKE_CHANNELS.status),
    downloadUpdate: () => ipcRenderer.invoke(INVOKE_CHANNELS.download),
    installUpdate: () => ipcRenderer.invoke(INVOKE_CHANNELS.install),
    onStatus: (callback) => {
      if (typeof callback !== "function") return null;
      nextListenerId += 1;
      const id = nextListenerId;
      statusListeners.set(id, callback);
      return id;
    },
    offStatus: (id) => {
      statusListeners.delete(id);
    },
  },
});
