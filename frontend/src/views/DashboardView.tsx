import React, { useEffect, useState } from "react";
import { apiUrl } from "@/lib/api";
import { BarChart3, TrendingUp, Clock, Zap, RotateCcw, Award, Layers } from "lucide-react";
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid, Legend } from "recharts";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { useTheme } from "@/lib/theme";
import { dashboardData } from "@/lib/metrics";

export const DashboardView: React.FC = () => {
  const { theme } = useTheme();
  const isLight = theme === "light";
  const [metrics, setMetrics] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchMetrics();
  }, []);

  const fetchMetrics = async () => {
    try {
      setLoading(true);
      const res = await fetch(apiUrl("/api/metrics"));
      if (res.ok) {
        const data = await res.json();
        setMetrics(data);
      }
    } catch (e) {
      console.error("Failed to load metrics", e);
    } finally {
      setLoading(false);
    }
  };

  const strategies = metrics?.strategy_comparison || [];
  const { successRate, avgTime, avgTokens, avgRetries, chartData } = dashboardData(metrics);
  const emptyNote = loading
    ? "Loading metrics…"
    : metrics?.overview?.total_runs === undefined
      ? "Could not load metrics. Check that the backend is running."
      : "No completed runs to compare yet.";
  const emptyChart = (
    <div className="flex h-full items-center justify-center text-sm text-zinc-500">{emptyNote}</div>
  );

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 space-y-8">
      {/* Header */}
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-white flex items-center gap-2">
          <BarChart3 className="h-6 w-6 text-emerald-400" />
          <span>Empirical Telemetry & Strategy Comparison</span>
        </h2>
        <p className="text-sm text-zinc-400 mt-1">
          Benchmarking Autonomous Prompt Engineering strategies across task success rates, latency, and token consumption.
        </p>
      </div>

      {/* KPI Overview Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="glass-card">
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-zinc-400">Success Rate</span>
              <Award className="h-4 w-4 text-emerald-400" />
            </div>
            <div className="mt-2 text-3xl font-extrabold text-white">
              {successRate}
            </div>
            <p className="mt-1 text-[11px] text-zinc-500">Across all recorded task runs</p>
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-zinc-400">Avg Execution Time</span>
              <Clock className="h-4 w-4 text-cyan-400" />
            </div>
            <div className="mt-2 text-3xl font-extrabold text-white">
              {avgTime}
            </div>
            <p className="mt-1 text-[11px] text-zinc-500">Wall-clock seconds per run</p>
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-zinc-400">Avg Token Usage</span>
              <Zap className="h-4 w-4 text-amber-400" />
            </div>
            <div className="mt-2 text-3xl font-extrabold text-white">
              {avgTokens}
            </div>
            <p className="mt-1 text-[11px] text-zinc-500">Tokens consumed per task</p>
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-zinc-400">Average Retries</span>
              <RotateCcw className="h-4 w-4 text-emerald-400" />
            </div>
            <div className="mt-2 text-3xl font-extrabold text-white">
              {avgRetries}
            </div>
            <p className="mt-1 text-[11px] text-zinc-500">Repeated attempts per run</p>
          </CardContent>
        </Card>
      </div>

      {/* Recharts Strategy Comparison Visualizations */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Task Success Rate Chart */}
        <Card className="glass-card">
          <CardHeader>
            <CardTitle className="text-base text-white">Task Success Rate by Strategy (%)</CardTitle>
            <CardDescription>Higher is better (empirical benchmark results)</CardDescription>
          </CardHeader>
          <CardContent className="h-72">
            {chartData.length === 0 ? (
              emptyChart
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 10, right: 10, left: -20, bottom: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={isLight ? "#e4e4e7" : "#27272a"} />
                  <XAxis dataKey="name" stroke="#71717a" tick={{ fontSize: 11 }} angle={-15} textAnchor="end" />
                  <YAxis stroke="#71717a" domain={[0, 100]} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: isLight ? "#ffffff" : "#18181b",
                      borderColor: isLight ? "#e4e4e7" : "#27272a",
                      borderRadius: "12px",
                      color: isLight ? "#18181b" : "#ffffff",
                      boxShadow: isLight ? "0 4px 20px -2px rgba(24, 24, 27, 0.08)" : undefined,
                    }}
                    itemStyle={{ color: isLight ? "#3b82f6" : "#10b981" }}
                  />
                  <Bar dataKey="successRate" fill={isLight ? "#3b82f6" : "#10b981"} radius={[6, 6, 0, 0]} name="Success Rate %" />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        {/* Latency Comparison Chart */}
        <Card className="glass-card">
          <CardHeader>
            <CardTitle className="text-base text-white">Mean Execution Time (Seconds)</CardTitle>
            <CardDescription>Lower is faster</CardDescription>
          </CardHeader>
          <CardContent className="h-72">
            {chartData.length === 0 ? (
              emptyChart
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 10, right: 10, left: -20, bottom: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={isLight ? "#e4e4e7" : "#27272a"} />
                  <XAxis dataKey="name" stroke="#71717a" tick={{ fontSize: 11 }} angle={-15} textAnchor="end" />
                  <YAxis stroke="#71717a" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: isLight ? "#ffffff" : "#18181b",
                      borderColor: isLight ? "#e4e4e7" : "#27272a",
                      borderRadius: "12px",
                      color: isLight ? "#18181b" : "#ffffff",
                      boxShadow: isLight ? "0 4px 20px -2px rgba(24, 24, 27, 0.08)" : undefined,
                    }}
                    itemStyle={{ color: "#06b6d4" }}
                  />
                  <Bar dataKey="avgTime" fill="#06b6d4" radius={[6, 6, 0, 0]} name="Avg Time (s)" />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Strategy Comparison Table */}
      <Card className="glass-card">
        <CardHeader>
          <CardTitle className="text-base text-white flex items-center gap-2">
            <Layers className="h-4 w-4 text-emerald-400" />
            <span>Benchmark Comparison Matrix</span>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-white/10 text-zinc-400 uppercase tracking-wider font-mono">
                <tr>
                  <th className="pb-3 pr-4">Strategy</th>
                  <th className="pb-3 px-4">Runs</th>
                  <th className="pb-3 px-4">Success Rate</th>
                  <th className="pb-3 px-4">Avg Retries</th>
                  <th className="pb-3 px-4">Avg Duration</th>
                  <th className="pb-3 px-4">Avg Tokens</th>
                  <th className="pb-3 pl-4">Action Accuracy</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5 font-mono">
                {strategies.length > 0 ? (
                  strategies.map((row: any, i: number) => (
                    <tr key={i} className="hover:bg-zinc-800/20 transition-colors">
                      <td className="py-3 pr-4 font-semibold text-white">{row.strategy}</td>
                      <td className="py-3 px-4 text-zinc-400">{row.total_runs}</td>
                      <td className="py-3 px-4">
                        <span className="text-emerald-400 font-bold">{row.task_success_rate}%</span>
                      </td>
                      <td className="py-3 px-4 text-zinc-300">{row.avg_retries}</td>
                      <td className="py-3 px-4 text-zinc-300">{row.avg_completion_time_sec}s</td>
                      <td className="py-3 px-4 text-zinc-300">{row.avg_token_usage}</td>
                      <td className="py-3 pl-4 text-zinc-300">{row.action_accuracy}%</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={7} className="py-6 text-center text-zinc-500">{emptyNote}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};
