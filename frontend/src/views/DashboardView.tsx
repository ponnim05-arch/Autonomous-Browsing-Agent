import React, { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { dashboardData } from "@/lib/metrics";
import { STRATEGIES, strategyName } from "@/lib/text";
import { Button } from "@/components/ui/button";

const order = (id: string) => {
  const index = STRATEGIES.findIndex((s) => s.id === id);
  return index === -1 ? STRATEGIES.length : index;
};

export const DashboardView: React.FC = () => {
  const [metrics, setMetrics] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  const fetchMetrics = async () => {
    setLoading(true);
    try {
      const res = await apiFetch("/api/metrics");
      if (res.ok) setMetrics(await res.json());
    } catch (e) {
      console.error("Could not load metrics", e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchMetrics();
  }, []);

  const totalRuns = metrics?.overview?.total_runs;
  const { successRate, avgTime, avgTokens, avgRetries } = dashboardData(metrics);
  // A strategy keeps its place however the numbers change
  const rows = [...(metrics?.strategy_comparison ?? [])].sort((a: any, b: any) => order(a.strategy) - order(b.strategy));
  const longest = Math.max(1, ...rows.map((r: any) => r.avg_completion_time_sec ?? 0));

  return (
    <div className="mx-auto max-w-5xl px-4 pt-8 sm:px-6 sm:pt-12">
      <h1 className="text-2xl font-medium tracking-tight">Compare strategies</h1>
      <p className="mt-1.5 text-muted">
        {totalRuns > 0
          ? `Measured from ${totalRuns} ${totalRuns === 1 ? "run" : "runs"} on this server.`
          : "How well and how fast each way of prompting the agent works."}
      </p>

      {rows.length === 0 ? (
        <div className="mt-10 border-y border-line py-16 text-center">
          <p className="text-muted">
            {loading
              ? "Loading metrics…"
              : totalRuns === undefined
                ? "Could not load metrics. Check that the server is running."
                : "No finished runs yet. Run the same task with two strategies to compare them here."}
          </p>
          {!loading && totalRuns === undefined && (
            <Button variant="secondary" size="sm" className="mt-4" onClick={fetchMetrics}>
              Try again
            </Button>
          )}
        </div>
      ) : (
        <>
          <dl className="mt-10 grid grid-cols-2 gap-y-8 border-y border-line py-7 sm:grid-cols-4 sm:divide-x sm:divide-line">
            <Figure label="Tasks completed" value={successRate} />
            <Figure label="Average time" value={avgTime} />
            <Figure label="Average tokens" value={avgTokens} />
            <Figure label="Average retries" value={avgRetries} />
          </dl>

          <div className="mt-12 grid gap-x-16 gap-y-12 md:grid-cols-2">
            <Bars
              title="Tasks completed"
              note="Higher is better"
              rows={rows.map((r: any) => ({
                id: r.strategy,
                value: `${r.task_success_rate}%`,
                share: r.task_success_rate / 100,
                runs: r.total_runs,
              }))}
            />
            <Bars
              title="Average time"
              note="Shorter is faster"
              rows={rows.map((r: any) => ({
                id: r.strategy,
                value: `${r.avg_completion_time_sec}s`,
                share: r.avg_completion_time_sec / longest,
                runs: r.total_runs,
              }))}
            />
          </div>

          <h2 className="mt-14 text-lg font-medium">All figures</h2>
          <div className="mt-3 overflow-x-auto border-y border-line">
            <table className="w-full min-w-[42rem] text-sm">
              <thead className="text-muted">
                <tr className="border-b border-line [&>th]:py-3 [&>th]:pr-6 [&>th]:text-right [&>th]:font-normal">
                  <th scope="col" className="!text-left">Strategy</th>
                  <th scope="col">Runs</th>
                  <th scope="col">Completed</th>
                  <th scope="col">Time</th>
                  <th scope="col">Tokens</th>
                  <th scope="col">Retries</th>
                  <th scope="col" className="!pr-0">Steps that worked</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line tabular-nums">
                {rows.map((r: any) => (
                  <tr key={r.strategy} className="[&>td]:py-3 [&>td]:pr-6 [&>td]:text-right">
                    <th scope="row" className="py-3 pr-6 text-left font-medium">{strategyName(r.strategy)}</th>
                    <td>{r.total_runs}</td>
                    <td>{r.task_success_rate}%</td>
                    <td>{r.avg_completion_time_sec}s</td>
                    <td>{r.avg_token_usage?.toLocaleString("en-US")}</td>
                    <td>{r.avg_retries}</td>
                    <td className="!pr-0">{r.action_accuracy}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
};

const Figure = ({ label, value }: { label: string; value: string }) => (
  <div className="sm:px-6 sm:first:pl-0">
    <dt className="text-sm text-muted">{label}</dt>
    <dd className="mt-1 text-3xl font-medium tracking-tight">{value}</dd>
  </div>
);

interface BarRow {
  id: string;
  value: string;
  share: number;
  runs: number;
}

/** One measure per strategy. Every bar carries its name and value in text. */
const Bars = ({ title, note, rows }: { title: string; note: string; rows: BarRow[] }) => (
  <section>
    <div className="flex items-baseline justify-between gap-4">
      <h2 className="text-lg font-medium">{title}</h2>
      <p className="text-sm text-muted">{note}</p>
    </div>
    <ul className="mt-5 space-y-5">
      {rows.map((row) => (
        <li key={row.id} title={`${strategyName(row.id)}: ${row.value} over ${row.runs} ${row.runs === 1 ? "run" : "runs"}`}>
          <div className="flex justify-between gap-4 text-sm">
            <span>{strategyName(row.id)}</span>
            <span className="font-medium tabular-nums">{row.value}</span>
          </div>
          <div className="mt-2 h-2.5 rounded-r bg-raised">
            <div className="h-full rounded-r bg-bar" style={{ width: `${Math.min(100, Math.max(0, row.share * 100))}%` }} />
          </div>
        </li>
      ))}
    </ul>
  </section>
);
