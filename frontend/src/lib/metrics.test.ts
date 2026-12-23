import { describe, expect, it } from "vitest";
import { dashboardData, runStats } from "./metrics";

const NO_DATA = { successRate: "—", avgTime: "—", avgTokens: "—", avgRetries: "—", chartData: [] };

describe("dashboardData", () => {
  it("shows no numbers before metrics have loaded", () => {
    expect(dashboardData(null)).toEqual(NO_DATA);
  });

  it("shows no numbers when no runs are recorded, not zeros", () => {
    const empty = {
      overview: { total_runs: 0, overall_success_rate: 0, avg_completion_time_sec: 0, avg_tokens: 0, avg_retries: 0 },
      strategy_comparison: [],
    };
    expect(dashboardData(empty)).toEqual(NO_DATA);
  });

  it("shows no numbers when the server could not compute them", () => {
    expect(dashboardData({ overview: {}, strategy_comparison: [] })).toEqual(NO_DATA);
  });

  it("shows recorded values, including a real zero", () => {
    const data = dashboardData({
      overview: { total_runs: 2, overall_success_rate: 0, avg_completion_time_sec: 12.5, avg_tokens: 300, avg_retries: 0.5 },
      strategy_comparison: [
        { strategy: "failure_recovery", task_success_rate: 0, avg_completion_time_sec: 12.5, avg_token_usage: 300, avg_retries: 0.5 },
      ],
    });
    expect(data).toEqual({
      successRate: "0%",
      avgTime: "12.5s",
      avgTokens: "300",
      avgRetries: "0.5",
      chartData: [{ name: "failure-recovery", successRate: 0, avgTime: 12.5, avgTokens: 300, retries: 0.5 }],
    });
  });
});

describe("runStats", () => {
  it("does not invent values for a run without a summary", () => {
    expect(runStats({})).toEqual({ accuracy: "—", retries: "—", tokens: "—" });
  });

  it("shows recorded values, including zeros", () => {
    expect(runStats({ action_accuracy: 0, avg_retries: 0, avg_token_usage: 0 })).toEqual({
      accuracy: "0%",
      retries: "0",
      tokens: "0",
    });
  });
});
