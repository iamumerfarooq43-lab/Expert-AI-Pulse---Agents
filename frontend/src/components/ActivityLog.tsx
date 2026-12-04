import clsx from "clsx";
import type { RunEvent } from "../api/types";
import { AGENT_LABEL, clockTime } from "../lib/format";
import { Empty } from "./ReportView";

/** What each agent said, in order, as the run happened. */
export function ActivityLog({ events, connected }: { events: RunEvent[]; connected: boolean }) {
  const lines = events.filter((e) => e.type !== "node");
  if (!lines.length)
    return <Empty text={connected ? "Waiting for the first message from the agents…" : "The live log is kept while the server runs. Open a run that's in progress to follow it here."} />;

  return (
    <div className="rounded-2xl border border-line bg-surface">
      <ol className="divide-y divide-line">
        {lines.map((e) => {
          const agent = e.type === "progress" ? AGENT_LABEL[e.agent] ?? e.agent : "Run";
          return (
            <li key={e.seq} className="grid grid-cols-[5.5rem_7rem_1fr] items-baseline gap-3 px-5 py-2.5 text-sm max-sm:grid-cols-[4.5rem_1fr]">
              <time className="tabular-nums text-ink-3">{clockTime(e.time)}</time>
              <span className={clsx("font-semibold max-sm:hidden", e.type === "status" ? "text-signal" : "text-ink")}>{agent}</span>
              <span className={clsx("text-ink-2", e.type === "status" && e.status === "failed" && "text-contradicted")}>{e.message}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
