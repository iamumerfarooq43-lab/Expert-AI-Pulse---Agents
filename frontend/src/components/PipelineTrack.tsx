import clsx from "clsx";
import { AlertTriangle, Check, Hand, Loader2, Minus } from "lucide-react";
import type { RunSnapshot } from "../api/types";
import { derivePipeline, type Lane, type Step, type StepState } from "../lib/pipeline";

/**
 * The live pipeline: six agents and your review on one track. The research
 * step fans out into one lane per question, because those researchers run
 * at the same time.
 */
export function PipelineTrack({ run }: { run: RunSnapshot }) {
  const { steps, lanes } = derivePipeline(run);

  return (
    <section aria-label="Agent pipeline" className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
      {/* Desktop: horizontal track */}
      <ol className="hidden grid-cols-7 lg:grid">
        {steps.map((step, i) => (
          <li key={step.id} className="relative flex min-w-0 flex-col items-center px-1 text-center">
            {i < steps.length - 1 && <Connector active={steps[i + 1].state === "active"} done={step.state === "done"} />}
            <Node state={step.state} />
            <p className="mt-2.5 text-sm font-semibold leading-tight text-ink">{step.label}</p>
            <p className={clsx("mt-1 text-xs leading-snug", step.state === "attention" ? "font-medium text-ink" : "text-ink-3")}>
              {step.note ?? step.role}
            </p>
          </li>
        ))}
      </ol>

      {/* Mobile: vertical track */}
      <ol className="space-y-3 lg:hidden">
        {steps.map((step) => (
          <li key={step.id} className="flex items-center gap-3">
            <Node state={step.state} small />
            <div className="min-w-0">
              <p className="text-sm font-semibold text-ink">{step.label}</p>
              <p className="truncate text-xs text-ink-3">{step.note ?? step.role}</p>
            </div>
          </li>
        ))}
      </ol>

      {lanes.length > 0 && <Lanes lanes={lanes} />}
    </section>
  );
}

function Lanes({ lanes }: { lanes: Lane[] }) {
  return (
    <div className="mt-6 border-t border-line pt-5">
      <p className="mb-3 text-sm font-medium text-ink-2">Research questions, each with its own researcher</p>
      <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {lanes.map((lane, i) => (
          <li
            key={i}
            className={clsx(
              "flex items-start gap-3 rounded-xl border px-3.5 py-3 text-sm",
              lane.state === "active" ? "border-signal/50 bg-signal/5" : "border-line bg-surface-2",
            )}
          >
            <Node state={lane.state} small />
            <div className="min-w-0">
              <p className="leading-snug text-ink">{lane.question}</p>
              <p className="mt-1 text-xs text-ink-3">
                {lane.state === "failed"
                  ? "Search failed"
                  : lane.facts
                    ? `${lane.facts} facts found`
                    : lane.state === "active"
                      ? "Searching…"
                      : lane.state === "done"
                        ? "No facts found"
                        : "Queued"}
              </p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Connector({ active, done }: { active: boolean; done: boolean }) {
  return (
    <div
      aria-hidden
      className="absolute left-[calc(50%+26px)] right-[calc(-50%+26px)] top-[17px] h-0.5 overflow-hidden rounded-full bg-line"
    >
      <div className={clsx("absolute inset-0 origin-left bg-ink transition-transform duration-700", done ? "scale-x-100" : "scale-x-0")} />
      {active && <div className="signal-travel absolute inset-y-0 left-0 w-1/4 rounded-full bg-signal" />}
    </div>
  );
}

const NODE_LABEL: Record<StepState, string> = {
  waiting: "Waiting",
  active: "Working",
  done: "Done",
  failed: "Failed",
  skipped: "Skipped",
  attention: "Needs you",
};

function Node({ state, small }: { state: StepState; small?: boolean }) {
  const size = small ? "size-7" : "size-9";
  const icon = small ? "size-3.5" : "size-4";
  return (
    <span
      role="img"
      aria-label={NODE_LABEL[state]}
      className={clsx(
        "grid shrink-0 place-items-center rounded-full border-2 transition-colors",
        size,
        state === "done" && "border-ink bg-ink text-paper",
        state === "active" && "node-active border-signal bg-surface text-signal",
        state === "attention" && "border-highlight bg-highlight text-[#1b2433]",
        state === "failed" && "border-contradicted bg-contradicted text-white",
        (state === "waiting" || state === "skipped") && "border-line bg-surface text-ink-3",
      )}
    >
      {state === "done" && <Check className={icon} strokeWidth={3} />}
      {state === "active" && <Loader2 className={clsx(icon, "animate-spin")} strokeWidth={2.5} />}
      {state === "attention" && <Hand className={icon} strokeWidth={2.5} />}
      {state === "failed" && <AlertTriangle className={icon} strokeWidth={2.5} />}
      {state === "skipped" && <Minus className={icon} />}
    </span>
  );
}

export type { Step };
