import React, { useEffect, useRef, useState } from "react";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { runStats } from "@/lib/metrics";
import { actionText, runStatus, startedAt, strategyName } from "@/lib/text";
import { Button } from "@/components/ui/button";
import { Notice, Status, StatusIcon } from "@/components/ui/status";
import { cn } from "@/lib/utils";

const when = (value: string) =>
  startedAt(value)?.toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) ?? "";

export const InspectorView: React.FC = () => {
  const [runs, setRuns] = useState<any[] | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [details, setDetails] = useState<any>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // On a phone the list and the run take turns
  const [openOnPhone, setOpenOnPhone] = useState(false);
  const wantedRef = useRef<string | null>(null);

  const select = async (runId: string | null) => {
    wantedRef.current = runId;
    setSelectedId(runId);
    setDetails(null);
    if (!runId) return;
    try {
      const res = await apiFetch(`/api/runs/${runId}`);
      if (!res.ok) throw new Error();
      const data = await res.json();
      if (wantedRef.current === runId) setDetails(data);
    } catch {
      if (wantedRef.current === runId) setProblem("This run could not be loaded.");
    }
  };

  const fetchRuns = async () => {
    setProblem(null);
    try {
      const res = await apiFetch("/api/runs?limit=50");
      if (!res.ok) throw new Error();
      const data = await res.json();
      setRuns(data);
      select(data[0]?.run_id ?? null);
    } catch {
      setRuns((current) => current ?? []);
      setProblem("Past runs could not be loaded. Check that the server is running.");
    }
  };

  useEffect(() => {
    fetchRuns();
  }, []);

  const remove = async (path: string, question: string) => {
    if (!window.confirm(question)) return;
    setBusy(true);
    try {
      const res = await apiFetch(path, { method: "DELETE" });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail);
      }
      setOpenOnPhone(false);
      await fetchRuns();
    } catch (err: any) {
      setProblem(err.message || "Nothing was deleted. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const run = runs?.find((r) => r.run_id === selectedId);
  const stats = runStats(details?.summary);
  const status = runStatus(run?.status ?? "");
  const screenshot = details?.latest_screenshot_base64 || details?.latest_screenshot;

  const onComputer = details?.steps?.[0]?.sub_task_type === "computer";

  return (
    <div className="mx-auto max-w-6xl px-4 pt-8 sm:px-6 sm:pt-12">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-medium tracking-tight">History</h1>
        {runs && runs.length > 0 && (
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            className="hover:text-bad"
            onClick={() =>
              remove("/api/runs", "Delete every recorded run, with its steps and screenshots? This cannot be undone.")
            }
          >
            Delete all
          </Button>
        )}
      </div>

      {problem && (
        <div className="mt-6">
          <Notice
            tone="bad"
            action={
              <Button variant="secondary" size="sm" onClick={() => fetchRuns()}>
                Try again
              </Button>
            }
          >
            {problem}
          </Notice>
        </div>
      )}

      {runs === null ? (
        <p className="mt-10 text-muted">Loading runs…</p>
      ) : runs.length === 0 ? (
        !problem && <p className="mt-10 border-y border-line py-16 text-center text-muted">Finished tasks are listed here.</p>
      ) : (
        <div className="mt-6 grid gap-10 lg:grid-cols-[20rem_minmax(0,1fr)]">
          <ul className={cn("-mx-3 space-y-0.5 self-start lg:max-h-[calc(100dvh-12rem)] lg:overflow-y-auto", openOnPhone && "max-lg:hidden")}>
            {runs.map((r) => {
              const { tone, label } = runStatus(r.status);
              const selected = r.run_id === selectedId;
              return (
                <li key={r.run_id}>
                  <button
                    type="button"
                    aria-current={selected ? "true" : undefined}
                    onClick={() => {
                      setOpenOnPhone(true);
                      if (!selected) select(r.run_id);
                    }}
                    className={cn(
                      "flex w-full gap-3 rounded-xl p-3 text-left transition-colors duration-150 hover:bg-raised",
                      selected && "lg:bg-raised"
                    )}
                  >
                    <StatusIcon tone={tone} className="mt-0.5" />
                    <span className="min-w-0">
                      <span className="sr-only">{label}: </span>
                      <span className="line-clamp-2 text-sm leading-snug">{r.task_goal}</span>
                      <span className="mt-1 block text-sm text-muted">{when(r.started_at)}</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>

          <article className={cn("min-w-0", !openOnPhone && "max-lg:hidden")}>
            <Button variant="ghost" size="sm" className="mb-4 -ml-3 lg:hidden" onClick={() => setOpenOnPhone(false)}>
              <ArrowLeft className="size-4" />
              All runs
            </Button>

            {run && (
              <>
                <div className="flex items-start justify-between gap-6">
                  <h2 className="min-w-0 text-xl font-medium tracking-tight text-pretty break-words">{run.task_goal}</h2>
                  <Button
                    variant="danger"
                    size="sm"
                    disabled={busy}
                    onClick={() =>
                      remove(`/api/runs/${run.run_id}`, "Delete this run, with its steps and screenshots? This cannot be undone.")
                    }
                  >
                    Delete
                  </Button>
                </div>
                <Status tone={status.tone} label={status.label} className="mt-2" />

                <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-5 border-y border-line py-5 text-sm sm:grid-cols-5">
                  <Fact label={onComputer ? "Where" : "Strategy"}>{onComputer ? "On this computer" : strategyName(run.strategy)}</Fact>
                  <Fact label="Time">{run.completion_time_sec ? `${run.completion_time_sec.toFixed(1)}s` : "—"}</Fact>
                  <Fact label="Steps that worked">{stats.accuracy}</Fact>
                  <Fact label="Retries">{stats.retries}</Fact>
                  <Fact label="Tokens">{stats.tokens}</Fact>
                </dl>

                {!details ? (
                  !problem && <p className="mt-8 text-muted">Loading steps…</p>
                ) : (
                  <RunDetails details={details} screenshot={screenshot} />
                )}
              </>
            )}
          </article>
        </div>
      )}
    </div>
  );
};

const Fact = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div>
    <dt className="text-muted">{label}</dt>
    <dd className="mt-0.5 font-medium">{children}</dd>
  </div>
);

const RunDetails = ({ details, screenshot }: { details: any; screenshot?: string }) => {
  const steps = details.steps ?? [];
  const repairs = details.repairs ?? [];
  return (
    <>
      <h3 className="mt-8 font-medium">Steps</h3>
      {steps.length === 0 ? (
        <p className="mt-3 text-sm text-muted">No steps were recorded for this run.</p>
      ) : (
        <ol className="mt-2 divide-y divide-line">
          {steps.map((step: any, i: number) => {
            const { tone, label } = runStatus(step.verification_status);
            const action = actionText(step.action_taken);
            const title = step.prompt_used || (step.sub_task_type === "computer" ? action : step.sub_task_type);
            // A retried step is recorded again under the same number
            const isFirstTry = steps.findIndex((s: any) => s.step_index === step.step_index) === i;
            const fixes = isFirstTry ? repairs.filter((r: any) => r.step_index === step.step_index) : [];
            return (
              <li key={i} className="flex gap-3 py-3.5">
                <StatusIcon tone={tone} className="mt-1" />
                <div className="min-w-0 flex-1">
                  <p className="break-words">
                    <span className="sr-only">{label}: </span>
                    {title}
                  </p>
                  {action !== title && <p className="mt-1 text-sm break-words text-muted">{action}</p>}
                  {step.verification_status !== "success" && step.verification_reason && (
                    <p className="mt-1 text-sm break-words text-muted">{step.verification_reason}</p>
                  )}
                  {fixes.map((fix: any, k: number) => (
                    <p key={k} className="mt-2 rounded-lg bg-raised px-3 py-2 text-sm break-words">
                      <span className="font-medium">The agent changed its approach: </span>
                      {fix.repaired_prompt || fix.failure_reason}
                    </p>
                  ))}
                </div>
              </li>
            );
          })}
        </ol>
      )}

      {screenshot && (
        <>
          <h3 className="mt-8 font-medium">Last page</h3>
          <img src={screenshot} alt={details.final_title || "The last page of this run"} className="mt-3 w-full rounded-xl border border-line" />
          {details.final_url && (
            <a
              href={details.final_url}
              target="_blank"
              rel="noreferrer"
              className="mt-3 inline-flex max-w-full items-center gap-1.5 text-sm text-accent hover:underline"
            >
              <span className="truncate">{details.final_title || details.final_url}</span>
              <ExternalLink aria-hidden className="size-3.5 shrink-0" />
            </a>
          )}
        </>
      )}
    </>
  );
};
