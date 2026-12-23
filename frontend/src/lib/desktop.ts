import React, { useCallback, useEffect, useState } from "react";

export type UpdateState =
  | "idle"
  | "checking"
  | "available"
  | "not-available"
  | "downloading"
  | "downloaded"
  | "installing"
  | "error"
  | "disabled";

export interface UpdateProgress {
  percent: number;
  bytesPerSecond: number;
  transferred: number;
  total: number;
}

export interface UpdateStatus {
  state: UpdateState;
  currentVersion: string | null;
  availableVersion: string | null;
  releaseName: string | null;
  releaseNotes: string;
  releaseUrl: string | null;
  publishedAt: string | null;
  progress: UpdateProgress | null;
  error: string | null;
  checkedAt: string | null;
}

export interface DesktopUpdatesBridge {
  checkForUpdates(): Promise<UpdateStatus>;
  getUpdateStatus(): Promise<UpdateStatus>;
  downloadUpdate(): Promise<UpdateStatus>;
  installUpdate(): Promise<UpdateStatus>;
  onStatus(callback: (status: UpdateStatus) => void): number | null;
  offStatus(id: number): void;
}

interface DesktopBridge {
  isDesktop?: boolean;
  updates?: DesktopUpdatesBridge;
}

declare global {
  interface Window {
    autonomousBrowserAgent?: DesktopBridge;
  }
}

const bridge: DesktopBridge | null =
  typeof window !== "undefined" ? window.autonomousBrowserAgent ?? null : null;

export const desktopUpdates: DesktopUpdatesBridge | null = bridge?.updates ?? null;
export const isDesktopApp = Boolean(bridge?.isDesktop) && Boolean(desktopUpdates);

export const RELEASES_URL = "https://github.com/ponnim05-arch/Autonomous-Browsing-Agent/releases/latest";

export const UPDATE_DISMISS_KEY = "aba_update_dismissed_version";

export function getDismissedUpdateVersion(): string | null {
  try {
    return localStorage.getItem(UPDATE_DISMISS_KEY);
  } catch {
    return null;
  }
}

export function dismissUpdateVersion(version: string): void {
  try {
    localStorage.setItem(UPDATE_DISMISS_KEY, version);
  } catch {
    /* storage unavailable */
  }
}

export function clearDismissedUpdateVersion(): void {
  try {
    localStorage.removeItem(UPDATE_DISMISS_KEY);
  } catch {
    /* storage unavailable */
  }
}

export const formatBytes = (value: number): string => {
  if (!Number.isFinite(value) || value <= 0) return "0 MB";
  const mb = value / (1024 * 1024);
  if (mb < 1) return `${Math.max(1, Math.round(value / 1024))} KB`;
  return `${mb.toFixed(1)} MB`;
};

export function useUpdater() {
  const [status, setStatus] = useState<UpdateStatus | null>(null);

  useEffect(() => {
    if (!desktopUpdates) return;
    let active = true;
    desktopUpdates
      .getUpdateStatus()
      .then((initial) => {
        if (active) setStatus(initial);
      })
      .catch(() => {});
    const id = desktopUpdates.onStatus((next) => {
      if (active) setStatus(next);
    });
    return () => {
      active = false;
      if (id !== null) desktopUpdates.offStatus(id);
    };
  }, []);

  const checkForUpdates = useCallback(async () => {
    if (!desktopUpdates) return null;
    try {
      const next = await desktopUpdates.checkForUpdates();
      setStatus(next);
      return next;
    } catch {
      return null;
    }
  }, []);

  const downloadUpdate = useCallback(async () => {
    if (!desktopUpdates) return null;
    try {
      const next = await desktopUpdates.downloadUpdate();
      setStatus(next);
      return next;
    } catch {
      return null;
    }
  }, []);

  const installUpdate = useCallback(async () => {
    if (!desktopUpdates) return null;
    try {
      const next = await desktopUpdates.installUpdate();
      setStatus(next);
      return next;
    } catch {
      return null;
    }
  }, []);

  return { status, checkForUpdates, downloadUpdate, installUpdate, available: Boolean(desktopUpdates) };
}
