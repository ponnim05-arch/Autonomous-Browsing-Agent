import React, { useState } from "react";
import { BarChart3, History, Moon, PenLine, AppWindow, Settings, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Status } from "@/components/ui/status";
import { useTheme } from "@/lib/theme";
import { useUpdater } from "@/lib/desktop";
import { cn } from "@/lib/utils";

interface NavbarProps {
  activeTab: string;
  setActiveTab: (tab: string) => void;
  agentStatus: "idle" | "running" | "completed" | "error";
  backendConnected: boolean;
  config: any;
}

const TABS = [
  { id: "home", label: "New task", icon: PenLine },
  { id: "agent", label: "Live run", icon: AppWindow },
  { id: "dashboard", label: "Compare", icon: BarChart3 },
  { id: "inspector", label: "History", icon: History },
  { id: "settings", label: "Settings", icon: Settings },
];

const PROVIDERS: Record<string, string> = {
  nvidia: "NVIDIA",
  openai: "OpenAI",
  anthropic: "Anthropic",
  gemini: "Gemini",
};

export const Navbar: React.FC<NavbarProps> = ({ activeTab, setActiveTab, agentStatus, backendConnected, config }) => {
  const [showSystem, setShowSystem] = useState(false);
  const { theme, toggleTheme } = useTheme();
  const { status } = useUpdater();
  const updateReady = status?.state === "downloaded" || status?.state === "available";

  const dotFor = (id: string) =>
    id === "agent" && agentStatus === "running" ? (
      <span className="size-1.5 rounded-full bg-accent motion-safe:animate-pulse">
        <span className="sr-only">Running</span>
      </span>
    ) : id === "settings" && updateReady ? (
      <span className="size-1.5 rounded-full bg-warn">
        <span className="sr-only">Update available</span>
      </span>
    ) : null;

  return (
    <>
      <header className="sticky top-0 z-30 border-b border-line bg-canvas">
        <div className="mx-auto flex h-15 max-w-6xl items-center gap-6 px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <img src="/logo.svg" alt="" className="size-8" />
            <span className="font-semibold tracking-tight">Browser Agent</span>
          </div>

          <nav aria-label="Main" className="hidden flex-1 items-center gap-1 md:flex">
            {TABS.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                aria-current={activeTab === tab.id ? "page" : undefined}
                className={cn(
                  "relative flex h-9 items-center rounded-[10px] px-3.5 text-sm transition-colors duration-150",
                  activeTab === tab.id ? "bg-raised text-ink" : "text-muted hover:text-ink"
                )}
              >
                {tab.label}
                <span className="absolute top-2 right-1.5 flex">{dotFor(tab.id)}</span>
              </button>
            ))}
          </nav>

          <div className="ml-auto flex items-center gap-1">
            <Button variant="ghost" size="sm" onClick={() => setShowSystem(true)} title="Show what this app is connected to">
              <span className={cn("size-1.5 rounded-full", backendConnected ? "bg-good" : "bg-bad")} />
              {backendConnected ? "Connected" : "Offline"}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={toggleTheme}
              aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
            >
              {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
            </Button>
          </div>
        </div>
      </header>

      {/* Phones get the same five places as a bar at the bottom, in thumb reach */}
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-line bg-canvas pb-[env(safe-area-inset-bottom)] md:hidden"
      >
        {TABS.map((tab) => {
          const Icon = tab.icon;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              aria-current={activeTab === tab.id ? "page" : undefined}
              className={cn(
                "relative flex h-15 flex-col items-center justify-center gap-1 text-xs",
                activeTab === tab.id ? "text-ink" : "text-muted"
              )}
            >
              <Icon aria-hidden className="size-5" strokeWidth={activeTab === tab.id ? 2.2 : 1.7} />
              {tab.label}
              <span className="absolute top-2 left-1/2 ml-3 flex">{dotFor(tab.id)}</span>
            </button>
          );
        })}
      </nav>

      {showSystem && (
        <Dialog title="System" onClose={() => setShowSystem(false)}>
          <dl className="divide-y divide-line text-sm">
            <Row label="Server">
              <Status tone={backendConnected ? "good" : "bad"} label={backendConnected ? "Connected" : "Offline"} />
            </Row>
            {config ? (
              <>
                <Row label="Fast model">{config.fast_model}</Row>
                <Row label="Reasoning model">{config.reasoning_model}</Row>
                <Row label="Browser">
                  {config.browser_type}, {config.browser_mode}
                </Row>
                <Row label="Run history">{config.storage_backend}</Row>
                {Object.entries(config.api_keys_present ?? {}).map(([provider, present]) => (
                  <Row key={provider} label={`${PROVIDERS[provider] ?? provider} key`}>
                    <Status tone={present ? "good" : "idle"} label={present ? "Set" : "Not set"} />
                  </Row>
                ))}
              </>
            ) : (
              <p className="py-3 text-muted">The rest appears once the server answers.</p>
            )}
          </dl>
        </Dialog>
      )}
    </>
  );
};

const Row = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="flex items-center justify-between gap-6 py-2.5">
    <dt className="shrink-0 text-muted">{label}</dt>
    <dd className="min-w-0 text-right break-words">{children}</dd>
  </div>
);
