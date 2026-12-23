import React, { useCallback, useEffect, useState } from "react";
import { ExternalLink, Eye, EyeOff } from "lucide-react";
import { apiFetch, getApiToken, setApiToken } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Notice, Status } from "@/components/ui/status";
import {
  clearDismissedUpdateVersion,
  dismissUpdateVersion,
  formatBytes,
  getDismissedUpdateVersion,
  isDesktopApp,
  RELEASES_URL,
  useUpdater,
} from "@/lib/desktop";

interface Provider {
  id: string;
  name: string;
  description: string;
  link: string;
  link_label: string;
  env_var: string;
  category: "llm" | "search";
}

interface SettingsData {
  keys: Record<string, string>;
  providers: Provider[];
}

const inputClass =
  "h-10 w-full min-w-0 rounded-[10px] border border-line-strong bg-surface px-3 text-sm outline-none transition-colors duration-150 placeholder:text-muted focus:border-accent";

export const SettingsView: React.FC<{ onTokenSaved?: () => void }> = ({ onTokenSaved }) => {
  const [data, setData] = useState<SettingsData | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [token, setToken] = useState(getApiToken);
  const [tokenSaved, setTokenSaved] = useState(false);

  const fetchKeys = useCallback(async () => {
    try {
      const res = await apiFetch("/api/settings/keys");
      if (!res.ok) {
        const refusal = await res.json().catch(() => ({}));
        throw new Error(refusal.detail || "The keys could not be loaded.");
      }
      const json: SettingsData = await res.json();
      setData(json);
      setValues(json.keys);
      setLoadError("");
    } catch (err: any) {
      setLoadError(err.message);
    }
  }, []);

  useEffect(() => {
    fetchKeys();
  }, [fetchKeys]);

  const save = async () => {
    setSaving(true);
    setSaveError("");
    try {
      const res = await apiFetch("/api/settings/keys", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(values),
      });
      if (!res.ok) {
        const refusal = await res.json().catch(() => ({}));
        throw new Error(refusal.detail || "The keys could not be saved.");
      }
      setSaved(true);
      // Read them back, masked
      await fetchKeys();
    } catch (err: any) {
      setSaveError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const saveToken = async () => {
    setApiToken(token);
    setTokenSaved(true);
    onTokenSaved?.();
    await fetchKeys();
  };

  const hasChanges = data ? Object.entries(values).some(([id, value]) => value !== data.keys[id]) : false;

  const keyRows = (category: Provider["category"]) =>
    data?.providers
      .filter((p) => p.category === category)
      .map((provider) => (
        <KeyRow
          key={provider.id}
          provider={provider}
          value={values[provider.id] || ""}
          isSet={Boolean(data.keys[provider.id])}
          onChange={(value) => {
            setValues((prev) => ({ ...prev, [provider.id]: value }));
            setSaved(false);
            setSaveError("");
          }}
        />
      ));

  return (
    <div className="mx-auto max-w-3xl px-4 pt-8 pb-16 sm:px-6 sm:pt-12">
      <h1 className="text-2xl font-medium tracking-tight">Settings</h1>

      {/* The desktop app talks to its own computer and needs no token */}
      {!isDesktopApp && (
        <Section
          title={<label htmlFor="access-token">Access token</label>}
          note="Only needed when the server runs on another computer or a hosting service. Enter the value of API_TOKEN set there. It stays in this browser."
        >
          <form
            className="mt-4 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              saveToken();
            }}
          >
            <input
              id="access-token"
              type="password"
              autoComplete="off"
              value={token}
              onChange={(e) => {
                setToken(e.target.value);
                setTokenSaved(false);
              }}
              className={inputClass}
            />
            <Button type="submit" variant="secondary">
              {tokenSaved ? "Saved" : "Save token"}
            </Button>
          </form>
        </Section>
      )}

      {isDesktopApp && <AppUpdates />}

      {loadError && (
        <div className="mt-10">
          <Notice
            tone="bad"
            action={
              <Button variant="secondary" size="sm" onClick={fetchKeys}>
                Try again
              </Button>
            }
          >
            {loadError}
          </Notice>
        </div>
      )}

      {!data ? (
        !loadError && <p className="mt-10 text-muted">Loading keys…</p>
      ) : (
        <>
          <Section title="Model keys" note="The agent needs at least one. Keys are kept in the server's .env file and sent only to their provider.">
            <ul className="mt-2 divide-y divide-line">{keyRows("llm")}</ul>
          </Section>
          <Section title="Search keys" note="Optional. Without one, the agent searches with DuckDuckGo, which needs no key.">
            <ul className="mt-2 divide-y divide-line">{keyRows("search")}</ul>
          </Section>
        </>
      )}

      {(hasChanges || saved || saveError) && (
        <div className="fixed inset-x-0 bottom-15 z-20 px-4 pb-4 md:bottom-0">
          <div className="mx-auto flex max-w-3xl items-center justify-between gap-4 rounded-2xl border border-line-strong bg-surface py-3 pr-3 pl-5 shadow-lift">
            <span role="status" className="min-w-0 text-sm break-words">
              {saveError ? (
                <span className="text-bad">{saveError}</span>
              ) : hasChanges ? (
                "You have unsaved keys"
              ) : (
                "Keys saved. New runs use them."
              )}
            </span>
            {hasChanges ? (
              <Button size="sm" onClick={save} disabled={saving}>
                {saving ? "Saving…" : "Save keys"}
              </Button>
            ) : (
              <Button variant="ghost" size="sm" onClick={() => setSaved(false)}>
                Dismiss
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

const Section = ({ title, note, children }: { title: React.ReactNode; note?: string; children: React.ReactNode }) => (
  <section className="mt-10">
    <h2 className="text-lg font-medium">{title}</h2>
    {note && <p className="mt-1 max-w-[62ch] text-sm leading-relaxed text-muted">{note}</p>}
    {children}
  </section>
);

const KeyRow = ({
  provider,
  value,
  isSet,
  onChange,
}: {
  provider: Provider;
  value: string;
  isSet: boolean;
  onChange: (value: string) => void;
}) => {
  const [visible, setVisible] = useState(false);
  return (
    <li className="grid items-center gap-x-8 gap-y-3 py-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-x-3">
          <label htmlFor={`key-${provider.id}`} className="font-medium">
            {provider.name}
          </label>
          {isSet && <Status tone="good" label="Set" />}
        </div>
        <a
          href={provider.link}
          target="_blank"
          rel="noopener noreferrer"
          title={provider.description}
          className="mt-0.5 inline-flex items-center gap-1.5 text-sm text-muted hover:text-accent hover:underline"
        >
          {provider.link_label}
          <ExternalLink aria-hidden className="size-3.5" />
        </a>
      </div>
      <div className="relative">
        <input
          id={`key-${provider.id}`}
          type={visible ? "text" : "password"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder="Paste a key"
          spellCheck={false}
          autoComplete="off"
          className={`${inputClass} pr-11`}
        />
        <Button
          variant="ghost"
          size="icon"
          className="absolute top-0.5 right-0.5"
          onClick={() => setVisible(!visible)}
          aria-label={visible ? `Hide the ${provider.name} key` : `Show the ${provider.name} key`}
        >
          {visible ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
        </Button>
      </div>
    </li>
  );
};

const AppUpdates: React.FC = () => {
  const { status, checkForUpdates, downloadUpdate, installUpdate } = useUpdater();
  const [dismissed, setDismissed] = useState<string | null>(getDismissedUpdateVersion);

  if (!status) return <Section title="App updates" note="Loading update status…">{null}</Section>;

  const { state, availableVersion } = status;
  const isDismissed = state === "available" && availableVersion !== null && dismissed === availableVersion;
  const checkButton = (label = "Check for updates") => (
    <Button size="sm" variant="secondary" onClick={checkForUpdates}>
      {label}
    </Button>
  );
  const releaseLink = (label: string) => (
    <a
      href={status.releaseUrl ?? RELEASES_URL}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1.5 text-sm text-accent hover:underline"
    >
      {label}
      <ExternalLink aria-hidden className="size-3.5" />
    </a>
  );
  const checked = status.checkedAt ? ` Last checked ${new Date(status.checkedAt).toLocaleString()}.` : "";

  return (
    <Section title="App updates" note={status.currentVersion ? `This is version ${status.currentVersion}.${checked}` : undefined}>
      <div className="mt-4 space-y-4 text-sm">
        {state === "disabled" && <p className="text-muted">Development builds do not update themselves.</p>}
        {state === "idle" && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-muted">The app looks for updates when it starts and every 30 minutes.</p>
            {checkButton()}
          </div>
        )}
        {state === "checking" && <Status tone="live" label="Checking for updates…" />}
        {state === "not-available" && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Status tone="good" label="You have the latest version" />
            {checkButton()}
          </div>
        )}
        {state === "available" && (
          <>
            <p>Version {availableVersion} is available.</p>
            {!isDismissed && status.releaseNotes && (
              <div className="max-h-40 overflow-y-auto rounded-xl border border-line p-4 leading-relaxed whitespace-pre-wrap text-muted">
                {status.releaseNotes}
              </div>
            )}
            <div className="flex flex-wrap items-center gap-3">
              <Button size="sm" onClick={downloadUpdate}>
                Download update
              </Button>
              {isDismissed ? (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    clearDismissedUpdateVersion();
                    setDismissed(null);
                  }}
                >
                  What's new
                </Button>
              ) : (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    if (!availableVersion) return;
                    dismissUpdateVersion(availableVersion);
                    setDismissed(availableVersion);
                  }}
                >
                  Later
                </Button>
              )}
              {releaseLink("View on GitHub")}
            </div>
          </>
        )}
        {state === "downloading" && status.progress && (
          <>
            <ProgressBar percent={status.progress.percent} />
            <p className="flex justify-between text-muted tabular-nums">
              <span>Downloading, {status.progress.percent.toFixed(0)}%</span>
              <span>
                {formatBytes(status.progress.transferred)} of {formatBytes(status.progress.total)}
              </span>
            </p>
          </>
        )}
        {state === "downloaded" && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Status tone="good" label={`Version ${availableVersion ?? ""} is ready`} />
            <Button size="sm" onClick={installUpdate}>
              Restart and install
            </Button>
          </div>
        )}
        {state === "installing" && <Status tone="live" label="Installing the update…" />}
        {state === "error" && (
          <>
            <Notice tone="bad" action={checkButton("Try again")}>
              The update failed. {status.error}
            </Notice>
            {releaseLink("Download from GitHub")}
          </>
        )}
      </div>
    </Section>
  );
};

export const ProgressBar = ({ percent }: { percent: number }) => (
  <div className="h-1 overflow-hidden rounded-full bg-raised">
    <div className="h-full bg-bar transition-[width] duration-300" style={{ width: `${Math.max(3, percent)}%` }} />
  </div>
);
