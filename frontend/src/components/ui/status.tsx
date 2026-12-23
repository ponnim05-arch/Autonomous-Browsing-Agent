import { AlertCircle, AlertTriangle, CheckCircle2, CircleDashed, Loader2 } from "lucide-react";
import type { Tone } from "@/lib/text";
import { cn } from "@/lib/utils";

const LOOK = {
  good: { icon: CheckCircle2, color: "text-good" },
  warn: { icon: AlertTriangle, color: "text-warn" },
  bad: { icon: AlertCircle, color: "text-bad" },
  live: { icon: Loader2, color: "text-accent" },
  idle: { icon: CircleDashed, color: "text-muted" },
} as const;

/** The icon carries the state together with its colour, never colour alone. */
export function StatusIcon({ tone, className }: { tone: Tone; className?: string }) {
  const { icon: Icon, color } = LOOK[tone];
  return <Icon aria-hidden className={cn("size-4 shrink-0", color, tone === "live" && "animate-spin", className)} />;
}

export function Status({ tone, label, className }: { tone: Tone; label: string; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-sm whitespace-nowrap", LOOK[tone].color, className)}>
      <StatusIcon tone={tone} />
      {label}
    </span>
  );
}

/** A message that needs attention, with an optional action beside it. */
export function Notice({ tone, children, action }: { tone: Tone; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div
      role={tone === "bad" || tone === "warn" ? "alert" : "status"}
      className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border border-line bg-surface px-4 py-3 text-sm"
    >
      <StatusIcon tone={tone} />
      <div className="min-w-0 flex-1 break-words">{children}</div>
      {action}
    </div>
  );
}
