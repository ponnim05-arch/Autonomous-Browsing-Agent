import React, { useEffect, useRef, useState } from "react";
import { Check, ChevronRight, Copy, ExternalLink, Maximize2, MousePointer2 } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { runStatus, strategyName } from "@/lib/text";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Status, StatusIcon } from "@/components/ui/status";
import { cn } from "@/lib/utils";

export interface RunOutcome {
  status: string;
  message: string;
  answer?: string | null;
}

interface AgentViewProps {
  runId: string | null;
  goal: string;
  strategy: string;
  status: "idle" | "running" | "completed" | "error";
  outcome: RunOutcome | null;
  /** Where the task is done; null until the server has read it */
  place: "browser" | "computer" | null;
  currentUrl: string | null;
  pageTitle: string | null;
  currentScreenshot: string | null;
  logs: Array<{ type: string; message: string }>;
  steps: any[];
  currentStepIndex: number;
  totalSteps: number;
  extractedItems: any[];
  onStopRun: () => void;
  onClearRun: () => void;
  onNavigateHome: () => void;
  onSendInteraction?: (interaction: any) => void;
}

interface RelatedVideo {
  videoId: string;
  title: string;
  url: string;
  thumbnail: string;
  duration?: string;
}

const youTubeId = (url: string | null): string | null =>
  url?.match(/(?:youtu\.be\/|youtube\.com\/(?:embed\/|v\/|watch\?v=|watch\?.+&v=))([a-zA-Z0-9_-]{11})/)?.[1] ?? null;

const openInTab = (url: string) => window.open(url, "_blank", "noopener");

export const AgentView: React.FC<AgentViewProps> = ({
  runId,
  goal,
  strategy,
  status,
  outcome,
  place,
  currentUrl,
  pageTitle,
  currentScreenshot,
  logs,
  steps,
  currentStepIndex,
  totalSteps,
  extractedItems,
  onStopRun,
  onClearRun,
  onNavigateHome,
  onSendInteraction,
}) => {
  const [showVideo, setShowVideo] = useState(false);
  const [takeControl, setTakeControl] = useState(false);
  const [copied, setCopied] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const [relatedVideos, setRelatedVideos] = useState<RelatedVideo[]>([]);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [imageFailed, setImageFailed] = useState(false);
  const openedUrlRef = useRef<string | null>(null);
  const logRef = useRef<HTMLOListElement>(null);

  const url = previewUrl || (currentUrl === "about:blank" ? null : currentUrl);
  const videoId = youTubeId(url);
  const isRunning = status === "running";
  const onComputer = place === "computer";
  const canControl = isRunning && !onComputer && Boolean(onSendInteraction);
  const controlling = canControl && takeControl;

  useEffect(() => setImageFailed(false), [currentScreenshot]);

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [logs]);

  useEffect(() => {
    setRelatedVideos([]);
    setPreviewUrl(null);
    setShowVideo(false);
    if (!goal?.trim() || place !== "browser") return;
    let current = true;
    apiFetch(`/api/related-videos?query=${encodeURIComponent(goal.trim())}`)
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => current && setRelatedVideos(Array.isArray(data) ? data : []))
      .catch((err) => console.error("Could not load related videos:", err));
    return () => {
      current = false;
    };
  }, [goal, runId, place]);

  // Opens the page the agent ended on in a new tab
  useEffect(() => {
    const arrived = status === "completed" || (totalSteps > 0 && currentStepIndex >= totalSteps - 1);
    if (arrived && currentUrl && openedUrlRef.current !== currentUrl) {
      openedUrlRef.current = currentUrl;
      window.open(currentUrl, "_blank");
    }
  }, [status, currentUrl, currentStepIndex, totalSteps]);

  const copyUrl = async () => {
    if (!url) return;
    await navigator.clipboard.writeText(url);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  if (!goal) {
    return (
      <div className="mx-auto flex max-w-md flex-col items-center px-4 pt-[22vh] text-center">
        <h1 className="text-2xl font-medium tracking-tight">Nothing is running</h1>
        <p className="mt-2 text-muted">Give the agent a task and you can watch it work here.</p>
        <Button className="mt-6" onClick={onNavigateHome}>
          New task
        </Button>
      </div>
    );
  }

  const stepCount = totalSteps || steps.length;
  const progress = !isRunning && status !== "error"
    ? 100
    : stepCount > 0
      ? Math.min(100, Math.round(((currentStepIndex + 0.5) / stepCount) * 100))
      : 4;
  const state = isRunning
    ? {
        tone: "live" as const,
        label: stepCount > 0 ? `Step ${Math.min(currentStepIndex + 1, stepCount)} of ${stepCount}` : "Getting ready",
      }
    : runStatus(outcome?.status ?? "success");

  return (
    <div className="mx-auto max-w-6xl px-4 pt-6 sm:px-6 sm:pt-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <h1 className="text-xl font-medium tracking-tight text-pretty break-words">{goal}</h1>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
            <Status tone={state.tone} label={state.label} />
            <span>{onComputer ? "On this computer" : strategyName(strategy)}</span>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {isRunning ? (
            <Button key="stop" variant="danger" size="sm" onClick={onStopRun}>
              Stop
            </Button>
          ) : (
            <Button key="new" variant="secondary" size="sm" onClick={onNavigateHome}>
              New task
            </Button>
          )}
          <Button variant="ghost" size="sm" onClick={onClearRun} title="End this run and empty this screen">
            Clear
          </Button>
        </div>
      </div>

      {/* What the person came for: the answer, not the machinery */}
      {outcome && (
        <section aria-live="polite" className="mt-6 rounded-[20px] border border-line-strong bg-surface p-5 sm:p-6">
          <div className="flex items-start gap-3.5">
            <StatusIcon tone={state.tone} className="mt-1 size-5" />
            <div className="min-w-0 flex-1">
              <p className="max-w-[68ch] text-lg leading-relaxed break-words whitespace-pre-line">
                {outcome.answer || outcome.message}
              </p>
              {currentUrl && (
                <a
                  href={currentUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-3 inline-flex max-w-full items-center gap-1.5 text-sm text-accent hover:underline"
                >
                  <span className="truncate">{pageTitle || currentUrl}</span>
                  <ExternalLink aria-hidden className="size-3.5 shrink-0" />
                </a>
              )}
            </div>
          </div>
        </section>
      )}

      <div className="mt-6 grid gap-8 lg:grid-cols-[minmax(0,1fr)_19rem]">
        {/* The agent's browser, or this computer's screen */}
        <section className="stage self-start overflow-hidden rounded-[20px] border border-line-strong bg-surface shadow-lift">
          <div className="flex h-13 items-center gap-1 px-3">
            <span className="min-w-0 flex-1 truncate rounded-full bg-raised px-4 py-1.5 text-sm select-all" title={url ?? undefined}>
              {url || <span className="text-muted">{onComputer ? "Your screen after each action" : "No page open yet"}</span>}
            </span>
            {url && (
              <>
                <Button variant="ghost" size="icon" onClick={copyUrl} aria-label="Copy address" title="Copy address">
                  {copied ? <Check className="size-4 text-good" /> : <Copy className="size-4" />}
                </Button>
                <Button variant="ghost" size="icon" onClick={() => openInTab(url)} aria-label="Open page in a new tab" title="Open page in a new tab">
                  <ExternalLink className="size-4" />
                </Button>
              </>
            )}
            {currentScreenshot && (
              <Button variant="ghost" size="icon" onClick={() => setZoomed(true)} aria-label="Enlarge the picture" title="Enlarge the picture">
                <Maximize2 className="size-4" />
              </Button>
            )}
          </div>

          {/* The run's progress is the browser's own loading line */}
          <div
            role="progressbar"
            aria-label="Run progress"
            aria-valuenow={progress}
            aria-valuemin={0}
            aria-valuemax={100}
            className="h-0.5 bg-line"
          >
            {isRunning && (
              <div className="h-full bg-bar transition-[width] duration-500 ease-out" style={{ width: `${progress}%` }} />
            )}
          </div>

          <div className="relative aspect-[1366/768] bg-canvas">
            {showVideo && videoId ? (
              <iframe
                src={`https://www.youtube-nocookie.com/embed/${videoId}?autoplay=1&rel=0`}
                title={pageTitle || "Video"}
                className="size-full"
                allow="autoplay; clipboard-write; encrypted-media; picture-in-picture; web-share"
                allowFullScreen
              />
            ) : currentScreenshot && !imageFailed ? (
              <img
                src={currentScreenshot}
                alt={onComputer ? "The agent's view of this computer" : pageTitle ? `The agent's browser showing ${pageTitle}` : "The agent's browser"}
                className={cn("size-full object-contain object-top", controlling ? "cursor-crosshair" : "cursor-zoom-in")}
                onClick={(e) => {
                  if (!controlling || !onSendInteraction) return setZoomed(true);
                  const box = e.currentTarget.getBoundingClientRect();
                  onSendInteraction({
                    type: "click",
                    x: Math.round(((e.clientX - box.left) / box.width) * 1366),
                    y: Math.round(((e.clientY - box.top) / box.height) * 768),
                  });
                }}
                onWheel={(e) => {
                  if (controlling) onSendInteraction?.({ type: "scroll", deltaY: e.deltaY, deltaX: e.deltaX });
                }}
                onError={() => setImageFailed(true)}
              />
            ) : (
              <p className="flex size-full items-center justify-center px-6 text-center text-muted">
                {imageFailed
                  ? "This picture could not be loaded."
                  : isRunning
                    ? place === null
                      ? "Reading the task…"
                      : onComputer
                        ? "Starting on this computer…"
                        : "Opening the browser…"
                    : onComputer
                      ? "There is no picture of this run."
                      : "This run did not open a page."}
              </p>
            )}
          </div>

          {(videoId || canControl) && (
            <div className="flex flex-wrap items-center gap-2 border-t border-line px-3 py-2">
              {canControl && (
                <Button
                  variant={takeControl ? "primary" : "ghost"}
                  size="sm"
                  aria-pressed={takeControl}
                  onClick={() => setTakeControl(!takeControl)}
                >
                  <MousePointer2 className="size-4" />
                  {takeControl ? "Stop controlling" : "Take control"}
                </Button>
              )}
              {controlling && <span className="text-sm text-muted">Click or scroll on the page above.</span>}
              {videoId && (
                <Button variant="ghost" size="sm" className="ml-auto" onClick={() => setShowVideo(!showVideo)}>
                  {showVideo ? "Show the page" : "Play the video"}
                </Button>
              )}
            </div>
          )}
        </section>

        <aside className="min-w-0 space-y-8">
          <section>
            <h2 className="font-medium">Steps</h2>
            {steps.length > 0 ? (
              <ol className="mt-3 space-y-3 lg:max-h-[26rem] lg:overflow-y-auto">
                {steps.map((step, i) => {
                  const done = step.done ?? (i < currentStepIndex || status === "completed");
                  const current = i === currentStepIndex && isRunning;
                  return (
                    <li key={i} aria-current={current ? "step" : undefined} className="flex gap-3 text-sm leading-relaxed">
                      <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center">
                        {done ? (
                          <Check aria-label="Done" className="size-4 text-muted" />
                        ) : (
                          <span className={cn("size-2 rounded-full", current ? "bg-accent motion-safe:animate-pulse" : "border border-muted")} />
                        )}
                      </span>
                      <span className={cn("min-w-0 break-words", current ? "text-ink" : "text-muted")}>
                        {step.description || step.value || step.selector || step.action}
                      </span>
                    </li>
                  );
                })}
              </ol>
            ) : (
              <p className="mt-3 text-sm text-muted">
                {isRunning ? "Steps appear here as the agent decides them." : "No steps were recorded."}
              </p>
            )}
          </section>

          <Disclosure title="Activity log">
            <ol ref={logRef} className="mt-3 max-h-72 space-y-2 overflow-y-auto text-sm leading-relaxed">
              {logs.map((log, i) => (
                <li key={i} className={cn("break-words", log.type === "error" ? "text-bad" : "text-muted")}>
                  {log.message}
                </li>
              ))}
            </ol>
          </Disclosure>
        </aside>
      </div>

      {extractedItems.length > 0 && (
        <section className="mt-12">
          <h2 className="text-lg font-medium">
            Found on the page <span className="text-muted">({extractedItems.length})</span>
          </h2>
          <ul className="mt-3 max-h-[28rem] divide-y divide-line overflow-y-auto border-y border-line">
            {extractedItems.map((item, i) => (
              <li key={i} className="flex items-baseline gap-4 py-3">
                <span className="min-w-0 flex-1 break-words">
                  {item.url ? (
                    <a href={item.url} target="_blank" rel="noreferrer" className="hover:text-accent hover:underline">
                      {item.title || item.name || item.url}
                    </a>
                  ) : (
                    item.title || item.name || "Item"
                  )}
                  {item.path && <span className="block text-sm text-muted">{item.path}</span>}
                </span>
                {item.rating && <span className="shrink-0 text-sm text-muted">Rated {item.rating}</span>}
                {item.price && <span className="shrink-0 font-medium tabular-nums">{item.price}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}

      {relatedVideos.length > 0 && (
        <div className="mt-12">
          <Disclosure title={`Related videos (${relatedVideos.length})`}>
            <ul className="mt-4 grid grid-cols-2 gap-x-4 gap-y-6 sm:grid-cols-3 lg:grid-cols-5">
              {relatedVideos.map((video) => (
                <li key={video.videoId}>
                  <button
                    type="button"
                    className="group block w-full text-left"
                    onClick={() => {
                      setPreviewUrl(video.url);
                      setShowVideo(true);
                      window.scrollTo({ top: 0, behavior: "smooth" });
                    }}
                  >
                    <span className="relative block aspect-video overflow-hidden rounded-xl bg-raised">
                      <img src={video.thumbnail} alt="" loading="lazy" className="size-full object-cover" />
                      {video.duration && (
                        <span className="absolute right-1.5 bottom-1.5 rounded bg-black/75 px-1.5 text-xs text-white">{video.duration}</span>
                      )}
                    </span>
                    <span className="mt-2 line-clamp-2 text-sm group-hover:text-accent">{video.title}</span>
                  </button>
                  <a
                    href={video.url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-1 inline-flex items-center gap-1 text-sm text-muted hover:text-ink"
                  >
                    Open in a new tab
                    <ExternalLink aria-hidden className="size-3" />
                  </a>
                </li>
              ))}
            </ul>
          </Disclosure>
        </div>
      )}

      {zoomed && currentScreenshot && (
        <Dialog title={pageTitle || "Page"} onClose={() => setZoomed(false)} className="w-[min(86rem,calc(100vw-2rem))]">
          <img src={currentScreenshot} alt={pageTitle || "The agent's browser"} className="w-full rounded-lg" />
        </Dialog>
      )}
    </div>
  );
};

const Disclosure = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <details className="group/details">
    <summary className="inline-flex items-center gap-1.5 rounded font-medium text-muted transition-colors duration-150 hover:text-ink">
      <ChevronRight aria-hidden className="size-4 transition-transform duration-150 group-open/details:rotate-90" />
      {title}
    </summary>
    {children}
  </details>
);
