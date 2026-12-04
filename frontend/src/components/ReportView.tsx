import clsx from "clsx";
import { useState } from "react";
import type { Fact, PulseState, Report } from "../api/types";
import { checkFor, domain } from "../lib/format";

/** The compiled report. Citations are numbered and link to the sources list. */
export function ReportView({ state }: { state: PulseState }) {
  const hasVerified = !!state.verified_report;
  const [showVerified, setShowVerified] = useState(true);
  const facts = state.unique_facts ?? [];
  const report: Report | undefined = showVerified && hasVerified ? state.verified_report : state.report;

  if (!report) return <Empty text="The report appears here once the compiler has merged the researchers' facts." />;

  const removed = hasVerified && state.report ? state.report.key_points.length - state.verified_report!.key_points.length : 0;
  const cited = [...new Set(report.key_points.flatMap((kp) => kp.fact_ids))].sort((a, b) => a - b);
  const number = new Map(cited.map((id, n) => [id, n + 1]));

  return (
    <article className="rounded-2xl border border-line bg-surface p-6 sm:p-10">
      {hasVerified && (
        <div className="mb-8 flex flex-wrap items-center justify-between gap-3">
          <div role="group" aria-label="Report version" className="inline-flex rounded-full border border-line bg-surface-2 p-1 text-sm">
            {[
              { v: true, label: "Verified only" },
              { v: false, label: "Before fact-check" },
            ].map((o) => (
              <button
                key={o.label}
                type="button"
                aria-pressed={showVerified === o.v}
                onClick={() => setShowVerified(o.v)}
                className={clsx(
                  "rounded-full px-3.5 py-1.5 font-medium transition-colors",
                  showVerified === o.v ? "bg-ink text-paper" : "text-ink-2 hover:text-ink",
                )}
              >
                {o.label}
              </button>
            ))}
          </div>
          {removed > 0 && showVerified && (
            <p className="text-sm text-ink-3">
              {removed} point{removed > 1 ? "s" : ""} removed because no source confirmed {removed > 1 ? "them" : "it"}
            </p>
          )}
        </div>
      )}

      <h2 className="max-w-[24ch] text-balance text-3xl font-bold leading-[1.1] tracking-tight text-ink sm:text-4xl">
        {report.headline}
      </h2>
      <p className="prose-read mt-5 text-ink-2">{report.summary}</p>

      {report.key_points.length === 0 ? (
        <p className="mt-8 text-ink-2">No key points could be confirmed by their sources.</p>
      ) : (
        <ul className="prose-read mt-8 space-y-4">
          {report.key_points.map((kp, i) => (
            <li key={i} className="relative pl-6 text-ink">
              <span aria-hidden className="absolute left-0 top-[0.7em] h-0.5 w-3 bg-ink-3" />
              {kp.point}
              {kp.fact_ids.map((id) => (
                <a
                  key={id}
                  href={`#source-${id}`}
                  className="ml-0.5 align-super font-sans text-[0.7em] font-semibold text-signal hover:underline"
                  aria-label={`Source ${number.get(id)}`}
                >
                  [{number.get(id)}]
                </a>
              ))}
            </li>
          ))}
        </ul>
      )}

      {cited.length > 0 && (
        <footer className="mt-10 border-t border-line pt-6">
          <h3 className="text-sm font-semibold text-ink">Sources</h3>
          <ol className="mt-3 space-y-2.5 text-sm">
            {cited.map((id) => (
              <SourceItem key={id} id={id} n={number.get(id)!} fact={facts[id]} state={state} />
            ))}
          </ol>
        </footer>
      )}
    </article>
  );
}

function SourceItem({ id, n, fact, state }: { id: number; n: number; fact: Fact; state: PulseState }) {
  if (!fact) return null;
  const check = checkFor(state, fact);
  return (
    <li id={`source-${id}`} className="flex scroll-mt-24 gap-3">
      <span className="w-5 shrink-0 text-right font-semibold tabular-nums text-ink-3">{n}</span>
      <div className="min-w-0">
        <a href={fact.source_url} target="_blank" rel="noreferrer" className="font-medium text-ink underline decoration-line underline-offset-4 hover:decoration-signal">
          {fact.source_title}
        </a>
        <span className="text-ink-3">
          {" "}
          {domain(fact.source_url)}
          {fact.published_date && `, ${fact.published_date}`}
        </span>
        {check && (
          <span className={clsx("ml-2 text-xs font-medium", check.verdict === "verified" ? "text-verified" : check.verdict === "contradicted" ? "text-contradicted" : "text-unverified")}>
            {check.verdict}
          </span>
        )}
      </div>
    </li>
  );
}

export function Empty({ text }: { text: string }) {
  return <p className="rounded-2xl border border-dashed border-line px-6 py-12 text-center text-ink-3">{text}</p>;
}
