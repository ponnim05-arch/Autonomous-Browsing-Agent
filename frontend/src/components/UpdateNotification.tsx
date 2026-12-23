import React, { useState } from "react";
import { ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { StatusIcon } from "@/components/ui/status";
import { ProgressBar } from "@/views/SettingsView";
import type { Tone } from "@/lib/text";
import { dismissUpdateVersion, formatBytes, getDismissedUpdateVersion, RELEASES_URL, useUpdater } from "@/lib/desktop";

export const UpdateNotification: React.FC = () => {
  const { status, checkForUpdates, downloadUpdate, installUpdate } = useUpdater();
  const [dismissedVersion, setDismissedVersion] = useState<string | null>(getDismissedUpdateVersion);
  const [installLater, setInstallLater] = useState(false);
  const [dismissedError, setDismissedError] = useState<string | null>(null);

  if (!status) return null;
  const { state, availableVersion: version } = status;

  const releaseLink = (label: string) => (
    <a
      href={status.releaseUrl ?? RELEASES_URL}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-ink hover:underline"
    >
      {label}
      <ExternalLink aria-hidden className="size-3.5" />
    </a>
  );

  if (state === "available" && (!version || dismissedVersion !== version)) {
    return (
      <Toast tone="idle" title={`Version ${version ?? ""} is available`}>
        <p className="text-sm text-muted">You have {status.currentVersion}.</p>
        <Actions>
          <Button size="sm" onClick={downloadUpdate}>
            Download update
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              if (!version) return;
              dismissUpdateVersion(version);
              setDismissedVersion(version);
            }}
          >
            Later
          </Button>
        </Actions>
        {status.releaseUrl && releaseLink("View on GitHub")}
      </Toast>
    );
  }

  if (state === "downloading" && status.progress) {
    const { percent, transferred, total } = status.progress;
    return (
      <Toast tone="live" title="Downloading the update">
        <ProgressBar percent={percent} />
        <p className="flex justify-between text-sm text-muted tabular-nums">
          <span>{percent.toFixed(0)}%</span>
          <span>
            {formatBytes(transferred)} of {formatBytes(total)}
          </span>
        </p>
      </Toast>
    );
  }

  if (state === "downloaded" && !installLater) {
    return (
      <Toast tone="good" title={`Version ${version ?? ""} is ready`}>
        <p className="text-sm text-muted">The app restarts to finish the update.</p>
        <Actions>
          <Button size="sm" onClick={installUpdate}>
            Restart and install
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setInstallLater(true)}>
            Later
          </Button>
        </Actions>
      </Toast>
    );
  }

  if (state === "error" && (dismissedError === null || dismissedError !== status.error)) {
    return (
      <Toast tone="bad" title={version ? "The update did not download" : "Could not check for updates"}>
        <p className="text-sm break-words text-muted">{status.error || "The reason is unknown."}</p>
        <Actions>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => {
              setDismissedError(null);
              checkForUpdates();
            }}
          >
            Try again
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setDismissedError(status.error ?? "")}>
            Dismiss
          </Button>
        </Actions>
        {releaseLink("Download from GitHub")}
      </Toast>
    );
  }

  return null;
};

const Toast = ({ tone, title, children }: { tone: Tone; title: string; children: React.ReactNode }) => (
  <div
    role="status"
    className="fixed right-4 bottom-19 z-40 w-[min(21rem,calc(100vw-2rem))] rounded-2xl border border-line-strong bg-surface p-5 shadow-lift md:right-6 md:bottom-6"
  >
    <div className="flex gap-3">
      <StatusIcon tone={tone} className="mt-1" />
      <div className="min-w-0 flex-1 space-y-2.5">
        <p className="font-medium">{title}</p>
        {children}
      </div>
    </div>
  </div>
);

const Actions = ({ children }: { children: React.ReactNode }) => <div className="flex items-center gap-2 pt-1">{children}</div>;
