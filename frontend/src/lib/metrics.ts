// What the dashboard and inspector show. A figure that was never measured is
// shown as a dash: never as a sample value, and never as a misleading zero.

const MISSING = "—";

const show = (value: number | null | undefined, suffix = "") =>
  value === null || value === undefined ? MISSING : `${value}${suffix}`;

export function dashboardData(metrics: any) {
  const overview = metrics?.overview ?? {};
  // With no runs the server reports zeros, which are not measurements
  const measured = overview.total_runs > 0 ? overview : {};
  return {
    successRate: show(measured.overall_success_rate, "%"),
    avgTime: show(measured.avg_completion_time_sec, "s"),
    avgTokens: show(measured.avg_tokens),
    avgRetries: show(measured.avg_retries),
    chartData: (metrics?.strategy_comparison ?? []).map((s: any) => ({
      name: s.strategy.replace("_", "-"),
      successRate: s.task_success_rate,
      avgTime: s.avg_completion_time_sec,
      avgTokens: s.avg_token_usage,
      retries: s.avg_retries,
    })),
  };
}

export function runStats(summary: any) {
  return {
    accuracy: show(summary?.action_accuracy, "%"),
    retries: show(summary?.avg_retries),
    tokens: show(summary?.avg_token_usage),
  };
}
