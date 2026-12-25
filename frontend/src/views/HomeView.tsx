import React, { useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { STRATEGIES } from "@/lib/text";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/status";

interface HomeViewProps {
  onStartRun: (params: {
    goal: string;
    strategy: string;
    model: string;
    browser_mode: string;
    plan?: any;
  }) => void;
  config: any;
}

const DEFAULT_MODEL = { id: "nvidia/nemotron-3.5-super-vl-120b-a12b", name: "Nemotron 3.5 Super VL" };

const EXAMPLES = [
  "Find the cheapest laptop under Rs.60,000 with 16GB RAM on Flipkart",
  "Search Wikipedia for quantum computing and summarise the page",
  "Find the top trending repositories on GitHub today",
  "Search Hacker News for the latest AI agent discussions",
];

const COMPUTER_EXAMPLES = [
  "Open Spotify and play my favourite songs",
  "Write a leave letter in Word and save it in Documents",
  "Move all the images from Downloads to Pictures",
  "Play Shape of You on YouTube",
];

export const HomeView: React.FC<HomeViewProps> = ({ onStartRun, config }) => {
  const [goal, setGoal] = useState("");
  const [strategy, setStrategy] = useState(STRATEGIES[0].id);
  const [model, setModel] = useState(DEFAULT_MODEL.id);
  const [browserMode, setBrowserMode] = useState("visible");
  const [isPlanning, setIsPlanning] = useState(false);
  const [plan, setPlan] = useState<any>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const planRequestRef = useRef(0);
  const goalRef = useRef<HTMLTextAreaElement>(null);

  // A plan only fits the task it was made for
  const invalidatePlan = () => {
    planRequestRef.current += 1;
    setIsPlanning(false);
    setPlan(null);
    setPlanError(null);
  };

  const previewPlan = async () => {
    if (!goal.trim()) return;
    const requestId = ++planRequestRef.current;
    setIsPlanning(true);
    setPlan(null);
    setPlanError(null);
    try {
      const res = await apiFetch("/api/plan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ goal: goal.trim(), model, strategy }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "The plan could not be made.");
      }
      const data = await res.json();
      if (requestId === planRequestRef.current) setPlan(data);
    } catch (err: any) {
      if (requestId === planRequestRef.current) setPlanError(err.message);
    } finally {
      if (requestId === planRequestRef.current) setIsPlanning(false);
    }
  };

  const run = () => {
    if (!goal.trim() || isPlanning) return;
    onStartRun({ goal: goal.trim(), strategy, model, browser_mode: browserMode, plan });
  };

  const isRemote = config?.browser_is_remote;
  const steps = plan?.steps ?? [];
  const canUseComputer = Boolean(config?.can_use_computer);

  return (
    <div className="mx-auto max-w-3xl px-4 pt-[clamp(2.5rem,14vh,9rem)] sm:px-6">
      <h1 className="text-center text-3xl font-medium tracking-tight text-balance sm:text-[2.75rem] sm:leading-tight">
        {canUseComputer ? "What should your computer do?" : "What should the browser do?"}
      </h1>

      <form
        className="stage mt-8 rounded-[20px] border border-line-strong bg-surface shadow-lift transition-colors duration-200 focus-within:border-muted sm:mt-10"
        onSubmit={(e) => {
          e.preventDefault();
          run();
        }}
      >
        <label htmlFor="goal" className="sr-only">
          Your task
        </label>
        <textarea
          id="goal"
          ref={goalRef}
          value={goal}
          rows={3}
          autoFocus
          placeholder="Describe the task in your own words"
          onChange={(e) => {
            invalidatePlan();
            setGoal(e.target.value);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              run();
            }
          }}
          className="block max-h-72 w-full resize-none bg-transparent px-5 pt-5 pb-2 text-lg leading-relaxed outline-none field-sizing-content placeholder:text-muted"
        />

        <div className="flex flex-wrap items-center gap-1 p-3">
          <Choice
            label="Strategy"
            value={strategy}
            onChange={(value) => {
              invalidatePlan();
              setStrategy(value);
            }}
            options={STRATEGIES}
          />
          <Choice
            label="Model"
            value={model}
            onChange={(value) => {
              invalidatePlan();
              setModel(value);
            }}
            options={config?.available_models ?? [DEFAULT_MODEL]}
          />
          <Choice
            label="Browser"
            value={browserMode}
            onChange={setBrowserMode}
            options={[
              { id: "visible", name: isRemote ? "Live view" : "Visible" },
              { id: "headless", name: "Background" },
              ...(isRemote ? [] : [{ id: "cdp", name: "My browser" }]),
            ]}
          />
          <div className="ml-auto flex items-center gap-2 max-sm:mt-2 max-sm:w-full">
            <Button
              variant="ghost"
              className="max-sm:flex-1"
              onClick={previewPlan}
              disabled={!goal.trim() || isPlanning}
            >
              {isPlanning ? "Planning…" : "Preview plan"}
            </Button>
            <Button type="submit" className="px-5 max-sm:flex-1" disabled={!goal.trim() || isPlanning}>
              Run task
            </Button>
          </div>
        </div>
      </form>

      <p className="mt-3 px-5 text-sm text-muted">{STRATEGIES.find((s) => s.id === strategy)?.hint}</p>

      {planError && (
        <div className="mt-6">
          <Notice tone="bad">{planError}</Notice>
        </div>
      )}

      {plan ? (
        <section className="mt-10">
          <div className="flex items-center justify-between gap-4">
            <h2 className="text-lg font-medium">
              Plan with {steps.length} {steps.length === 1 ? "step" : "steps"}
            </h2>
            <Button variant="secondary" size="sm" onClick={run}>
              Run this plan
            </Button>
          </div>
          <ol className="mt-3 divide-y divide-line border-y border-line">
            {steps.map((step: any, i: number) => (
              <li key={i} className="flex gap-4 py-3">
                <span className="w-5 shrink-0 text-right text-muted tabular-nums">{i + 1}</span>
                <span className="min-w-0 break-words">{step.description || step.value || step.selector || step.action}</span>
              </li>
            ))}
          </ol>
        </section>
      ) : (
        <section className="mt-12">
          <h2 className="px-5 text-sm text-muted">Try an example</h2>
          <ul className="mt-1">
            {(canUseComputer ? COMPUTER_EXAMPLES : EXAMPLES).map((example) => (
              <li key={example}>
                <button
                  type="button"
                  onClick={() => {
                    invalidatePlan();
                    setGoal(example);
                    goalRef.current?.focus();
                  }}
                  className="w-full rounded-xl px-5 py-2.5 text-left transition-colors duration-150 hover:bg-raised"
                >
                  {example}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
};

/** A native select, dressed down to sit quietly in the task box. */
const Choice = ({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: Array<{ id: string; name: string }>;
}) => (
  <span className="relative inline-flex min-w-0 items-center text-muted hover:text-ink">
    <select
      aria-label={label}
      title={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="h-9 max-w-44 field-sizing-content appearance-none truncate rounded-[10px] bg-transparent pr-7 pl-2.5 text-sm transition-colors duration-150 hover:bg-raised"
    >
      {options.map((option) => (
        <option key={option.id} value={option.id}>
          {option.name}
        </option>
      ))}
    </select>
    <ChevronDown aria-hidden className="pointer-events-none absolute right-2 size-3.5" />
  </span>
);
