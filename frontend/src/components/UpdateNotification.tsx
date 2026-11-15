import React, { useState } from "react";
import {
  Download,
  Loader2,
  AlertCircle,
  Sparkles,
  RotateCcw,
  ExternalLink,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  useUpdater,
  getDismissedUpdateVersion,
  dismissUpdateVersion,
  RELEASES_URL,
} from "@/lib/desktop";

const formatBytes = (value: number): string => {
  if (!Number.isFinite(value) || value <= 0) return "0 MB";
  const mb = value / (1024 * 1024);
  if (mb < 1) return `${Math.max(1, Math.round(value / 1024))} KB`;
  return `${mb.toFixed(1)} MB`;
};

export const UpdateNotification: React.FC = () => {
  const { status, checkForUpdates, downloadUpdate, installUpdate } = useUpdater();
  const [dismissedVersion, setDismissedVersion] = useState<string | null>(() =>
    getDismissedUpdateVersion(),
  );
  const [dismissedError, setDismissedError] = useState<string | null>(null);

  if (!status) return null;

  const { state } = status;

  if (
    state === "idle" ||
    state === "checking" ||
    state === "not-available" ||
    state === "disabled" ||
    state === "installing"
  ) {
    return null;
  }

  const shell =
    "fixed bottom-6 right-6 z-50 w-80 rounded-2xl border bg-zinc-900/95 backdrop-blur-xl shadow-2xl animate-in slide-in-from-bottom-4 fade-in zoom-in-95 duration-200";

  if (state === "available") {
    const version = status.availableVersion ?? "";
    if (dismissedVersion !== null && dismissedVersion === version) return null;
    return (
      <div className={`${shell} border-amber-500/30 p-5`}>
        <div className="flex items-start gap-3">
          <div className="h-9 w-9 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-center justify-center flex-shrink-0">
            <Download className="h-4 w-4 text-amber-400" />
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold text-white">New Update Available!</p>
            <p className="text-[11px] text-zinc-400 mt-0.5">
              Version <span className="font-mono">v{status.currentVersion}</span>
              {" → "}
              <span className="font-mono text-amber-300">v{version}</span>
            </p>
            <p className="text-xs text-zinc-400 mt-1.5 leading-relaxed">
              A new version of Autonomous Browsing Agent is available.
            </p>
            <div className="flex items-center gap-2 mt-3.5">
              <Button size="sm" variant="default" onClick={downloadUpdate} className="gap-1.5">
                <Download className="h-3.5 w-3.5" />
                Download and Install
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  if (version) {
                    dismissUpdateVersion(version);
                    setDismissedVersion(version);
                  }
                }}
              >
                Later
              </Button>
            </div>
            {status.releaseUrl && (
              <a
                href={status.releaseUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 mt-2.5 text-[11px] text-zinc-500 hover:text-zinc-300 transition-colors"
              >
                <ExternalLink className="h-3 w-3" />
                View release on GitHub
              </a>
            )}
          </div>
        </div>
      </div>
    );
  }

  if (state === "downloading" && status.progress) {
    const { percent, transferred, total, bytesPerSecond } = status.progress;
    return (
      <div className={`${shell} border-white/10 p-5`}>
        <div className="flex items-center gap-3">
          <Loader2 className="h-4 w-4 text-cyan-400 animate-spin flex-shrink-0" />
          <p className="text-sm font-semibold text-white">Downloading Update…</p>
        </div>
        <div className="mt-3 space-y-2">
          <div className="h-1.5 w-full rounded-full bg-zinc-800 overflow-hidden">
            <div
              className="h-full rounded-full bg-gradient-to-r from-cyan-500 to-emerald-400 transition-all duration-300"
              style={{ width: `${Math.max(3, percent)}%` }}
            />
          </div>
          <div className="flex items-center justify-between text-[11px] text-zinc-500">
            <span>
              <span className="text-zinc-300 font-mono">{percent.toFixed(0)}%</span>
              {bytesPerSecond > 0 ? ` · ${formatBytes(bytesPerSecond)}/s` : ""}
            </span>
            <span className="font-mono">
              {formatBytes(transferred)} / {formatBytes(total)}
            </span>
          </div>
        </div>
      </div>
    );
  }

  if (state === "downloaded") {
    return (
      <div className={`${shell} border-emerald-500/30 p-5`}>
        <div className="flex items-start gap-3">
          <div className="h-9 w-9 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center flex-shrink-0">
            <Sparkles className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold text-white">Update Ready!</p>
            <p className="text-xs text-zinc-400 mt-1 leading-relaxed">
              The latest version
              {status.availableVersion ? (
                <>
                  {" "}
                  (<span className="font-mono text-emerald-300">v{status.availableVersion}</span>)
                </>
              ) : null}{" "}
              has been downloaded successfully.
            </p>
            <div className="flex items-center gap-2 mt-3.5">
              <Button
                size="sm"
                variant="default"
                onClick={installUpdate}
                className="gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Restart and Install
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  if (status.availableVersion) {
                    dismissUpdateVersion(status.availableVersion);
                    setDismissedVersion(status.availableVersion);
                  }
                }}
              >
                Later
              </Button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (state === "error") {
    if (dismissedError !== null && dismissedError === status.error) return null;
    const checkFailed = !status.availableVersion;
    return (
      <div className={`${shell} border-red-500/30 p-5`}>
        <div className="flex items-start gap-3">
          <div className="h-9 w-9 rounded-xl bg-red-500/10 border border-red-500/30 flex items-center justify-center flex-shrink-0">
            <AlertCircle className="h-4 w-4 text-red-400" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-start justify-between gap-2">
              <p className="text-sm font-semibold text-white">
                {checkFailed ? "Unable to Check for Updates." : "Download Failed."}
              </p>
              <button
                type="button"
                onClick={() => setDismissedError(status.error ?? "")}
                className="text-zinc-500 hover:text-zinc-300 transition-colors"
                aria-label="Dismiss update notification"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <p className="text-xs text-zinc-400 mt-1 leading-relaxed break-words">
              {status.error || "An unknown error occurred."}
            </p>
            <div className="flex items-center gap-2 mt-3.5">
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  setDismissedError(null);
                  checkForUpdates();
                }}
                className="gap-1.5"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Retry
              </Button>
              <a
                href={status.releaseUrl ?? RELEASES_URL}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-[11px] text-zinc-500 hover:text-zinc-300 transition-colors"
              >
                <ExternalLink className="h-3 w-3" />
                Download manually
              </a>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return null;
};
