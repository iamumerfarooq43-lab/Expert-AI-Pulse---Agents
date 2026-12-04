import clsx from "clsx";
import type { RunStatus } from "../api/types";
import { STATUS_LABEL } from "../lib/format";

const DOT: Record<RunStatus, string> = {
  running: "bg-signal animate-pulse",
  awaiting_approval: "bg-highlight ring-2 ring-highlight/40",
  completed: "bg-verified",
  cancelled: "bg-ink-3",
  no_results: "bg-unverified",
  failed: "bg-contradicted",
};

export function StatusDot({ status }: { status: RunStatus }) {
  return <span aria-hidden className={clsx("inline-block size-2 shrink-0 rounded-full", DOT[status])} />;
}

export function StatusBadge({ status }: { status: RunStatus }) {
  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 text-sm font-medium text-ink">
      <StatusDot status={status} />
      {STATUS_LABEL[status]}
    </span>
  );
}
