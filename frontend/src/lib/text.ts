// Turns what the server records into words a person reads.

export type Tone = "good" | "warn" | "bad" | "live" | "idle";

export const STRATEGIES = [
  { id: "plan_then_execute", name: "Plan, then execute", hint: "Makes one plan, then follows it. Asks the model the fewest questions." },
  { id: "dynamic", name: "Dynamic", hint: "Looks at the page and decides again after every action." },
  { id: "static", name: "Static", hint: "Uses a fixed prompt that ignores the page. The baseline for comparison." },
  { id: "self_reflective", name: "Self-reflective", hint: "Thinks about what changed on the page before each action." },
  { id: "failure_recovery", name: "Failure recovery", hint: "Finds out why a step failed and rewrites its own prompt." },
];

export const strategyName = (id: string): string =>
  STRATEGIES.find((s) => s.id === id)?.name ?? (id ?? "").replace(/_/g, " ");

/** Server messages start with an emoji; the interface shows an icon instead. */
export const plainMessage = (message: string): string =>
  message.replace(/^(?:\p{Extended_Pictographic}\uFE0F?\s*)+/u, "");

const STATUSES: Record<string, { label: string; tone: Tone }> = {
  success: { label: "Done", tone: "good" },
  partial: { label: "Partly done", tone: "warn" },
  failed: { label: "Failed", tone: "bad" },
  failure: { label: "Failed", tone: "bad" },
  cancelled: { label: "Stopped", tone: "idle" },
  running: { label: "Running", tone: "live" },
};

export const runStatus = (status: string): { label: string; tone: Tone } =>
  STATUSES[status] ?? { label: status, tone: "idle" };

/** A recorded action is stored as JSON. */
export function actionText(recorded: string | null | undefined): string {
  if (!recorded) return "";
  let act: any;
  try {
    act = JSON.parse(recorded);
  } catch {
    return recorded;
  }
  if (!act?.action) return recorded;
  switch (act.action) {
    case "computer": // the server already recorded it in words
      return act.value ?? "";
    case "navigate":
      return `Opened ${act.value ?? "a page"}`;
    case "click":
      return `Clicked ${act.selector ?? "the page"}`;
    case "type":
    case "fill":
      return `Typed “${act.value ?? ""}”`;
    case "extract":
      return "Read the page";
    case "scroll":
      return "Scrolled the page";
    default:
      return act.action.replace(/_/g, " ");
  }
}

/** The server stores UTC times without a zone, which a browser reads as local. */
export function startedAt(value: string | null | undefined): Date | null {
  if (!value) return null;
  const date = new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}
