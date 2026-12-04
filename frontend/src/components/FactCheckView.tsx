import clsx from "clsx";
import { ExternalLink } from "lucide-react";
import { useMemo, useState } from "react";
import type { Fact, FactCheck, PulseState, Verdict } from "../api/types";
import { domain, factKey, VERDICT_LABEL } from "../lib/format";
import { Empty } from "./ReportView";

const MARK: Record<Verdict, string> = {
  verified: "var(--verified-mark)",
  unverified: "var(--unverified-mark)",
  contradicted: "var(--contradicted-mark)",
};
const TEXT: Record<Verdict, string> = {
  verified: "text-verified",
  unverified: "text-unverified",
  contradicted: "text-contradicted",
};

type Filter = "all" | Verdict;

/**
 * Every claim the report cites, marked with a highlighter in the colour of
 * its verdict, the way a human fact-checker marks up a printout.
 */
export function FactCheckView({ state }: { state: PulseState }) {
  const [filter, setFilter] = useState<Filter>("all");

  // Every claim that was checked, including ones dropped in a re-check round.
  const rows = useMemo(() => {
    const byKey = new Map((state.facts ?? []).map((f) => [factKey(f), f]));
    const order: Record<Verdict, number> = { contradicted: 0, unverified: 1, verified: 2 };
    return Object.values(state.fact_checks ?? {})
      .map((check) => ({ check, fact: byKey.get(check.fact_key) }))
      .filter((r): r is { fact: Fact; check: FactCheck } => !!r.fact)
      .sort((a, b) => order[a.check.verdict] - order[b.check.verdict]);
  }, [state]);

  if (!rows.length) return <Empty text="Claims appear here as the fact-checker reads each source and compares it with the claim." />;

  const counts = rows.reduce<Record<Verdict, number>>(
    (acc, r) => ({ ...acc, [r.check.verdict]: acc[r.check.verdict] + 1 }),
    { verified: 0, unverified: 0, contradicted: 0 },
  );
  const shown = filter === "all" ? rows : rows.filter((r) => r.check.verdict === filter);

  return (
    <div className="space-y-5">
      <div className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-4xl font-bold tabular-nums tracking-tight text-ink">
              {counts.verified}
              <span className="text-ink-3">/{rows.length}</span>
            </p>
            <p className="mt-1 max-w-[52ch] text-sm text-ink-2">
              claims confirmed by their own source
              {state.retry_count ? `, after ${state.retry_count} round${state.retry_count > 1 ? "s" : ""} of re-research` : ""}.
              {rows.length > counts.verified && " The others are left out of the report and the posts."}
            </p>
          </div>
          <div role="group" aria-label="Filter claims" className="flex flex-wrap gap-2">
            {(["all", "verified", "contradicted", "unverified"] as Filter[]).map((f) => (
              <button
                key={f}
                type="button"
                aria-pressed={filter === f}
                onClick={() => setFilter(f)}
                className={clsx(
                  "rounded-full border px-3 py-1.5 text-sm font-medium transition-colors",
                  filter === f ? "border-ink bg-ink text-paper" : "border-line text-ink-2 hover:border-ink-3 hover:text-ink",
                )}
              >
                {f === "all" ? `All ${rows.length}` : `${VERDICT_LABEL[f]} ${counts[f]}`}
              </button>
            ))}
          </div>
        </div>
        <div aria-hidden className="mt-5 flex h-2 overflow-hidden rounded-full bg-surface-2">
          <div className="bg-verified" style={{ width: `${(counts.verified / rows.length) * 100}%` }} />
          <div className="bg-unverified" style={{ width: `${(counts.unverified / rows.length) * 100}%` }} />
          <div className="bg-contradicted" style={{ width: `${(counts.contradicted / rows.length) * 100}%` }} />
        </div>
      </div>

      <ul className="space-y-3">
        {shown.map(({ fact, check }) => (
          <li key={check.fact_key} className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
              <span className={clsx("font-semibold", TEXT[check.verdict])}>{VERDICT_LABEL[check.verdict]}</span>
              <Confidence value={check.confidence} verdict={check.verdict} />
              {check.verdict !== "verified" ? (
                <span className="text-ink-3">Left out of the posts</span>
              ) : (
                check.confidence < 0.6 && <span className="text-ink-3">Confidence too low, left out of the posts</span>
              )}
            </div>
            <p className="prose-read mt-3 text-ink">
              <span className="mark" style={{ ["--mark-color" as string]: MARK[check.verdict] }}>
                {fact.claim}
              </span>
            </p>
            <p className="mt-3 max-w-[72ch] text-sm leading-relaxed text-ink-2">{check.explanation}</p>
            <a
              href={fact.source_url}
              target="_blank"
              rel="noreferrer"
              className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-ink-2 hover:text-signal"
            >
              <ExternalLink className="size-3.5" aria-hidden />
              {fact.source_title}
              <span className="font-normal text-ink-3">({domain(fact.source_url)})</span>
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Confidence({ value, verdict }: { value: number; verdict: Verdict }) {
  const pct = Math.round(value * 100);
  return (
    <span className="inline-flex items-center gap-2 text-ink-3">
      <span aria-hidden className="h-1.5 w-16 overflow-hidden rounded-full bg-surface-2">
        <span
          className={clsx("block h-full rounded-full", verdict === "verified" ? "bg-verified" : verdict === "contradicted" ? "bg-contradicted" : "bg-unverified")}
          style={{ width: `${pct}%` }}
        />
      </span>
      {pct}% confident
    </span>
  );
}
