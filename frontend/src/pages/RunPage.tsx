import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, ApiError } from "../api/client";
import type { RunSnapshot } from "../api/types";
import { ActivityLog } from "../components/ActivityLog";
import { DraftsPanel } from "../components/DraftsPanel";
import { FactCheckView } from "../components/FactCheckView";
import { PipelineTrack } from "../components/PipelineTrack";
import { ReportView } from "../components/ReportView";
import { StatusBadge } from "../components/StatusBadge";
import { useRunEvents } from "../hooks/useRunEvents";
import { explainError, timeAgo } from "../lib/format";
import { sourceName } from "../lib/sources";

type Tab = "drafts" | "report" | "facts" | "activity";

export function RunPage() {
  const { id = "" } = useParams();
  const { data: run, error, isLoading } = useQuery({
    queryKey: ["run", id],
    queryFn: () => api.run(id),
    // Events trigger refetches; polling is a fallback if the stream drops.
    refetchInterval: (q) => (q.state.data?.status === "running" ? 5000 : false),
  });
  const { events, connected } = useRunEvents(id);

  if (isLoading) return <PageShell><p className="text-ink-3">Loading run…</p></PageShell>;
  if (error || !run)
    return (
      <PageShell>
        <p className="text-lg text-ink">
          {error instanceof ApiError && error.status === 404 ? "This run doesn't exist anymore." : error?.message}
        </p>
        <Link to="/" className="mt-4 inline-block font-semibold text-signal hover:underline">
          Start a new research run
        </Link>
      </PageShell>
    );

  return <RunView run={run} events={events} connected={connected} />;
}

function RunView({ run, events, connected }: { run: RunSnapshot; events: ReturnType<typeof useRunEvents>["events"]; connected: boolean }) {
  const s = run.state;
  const [tab, setTab] = useState<Tab>("report");
  const lastStatus = useRef(run.status);
  // No facts at all and every researcher errored: the problem is search, not fact-checking.
  const allResearchFailed = run.status !== "running" && (s.errors?.length ?? 0) > 0 && !(s.facts?.length ?? 0);

  // Jump to the drafts when the run starts waiting for you.
  useEffect(() => {
    if (run.status === "awaiting_approval" && lastStatus.current !== "awaiting_approval") setTab("drafts");
    lastStatus.current = run.status;
  }, [run.status]);
  useEffect(() => {
    if (run.status === "awaiting_approval") setTab("drafts");
  }, [run.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const tabs: { id: Tab; label: string; count?: number; dot?: boolean }[] = [
    { id: "drafts", label: "Posts", dot: run.status === "awaiting_approval" },
    { id: "report", label: "Report", count: (s.verified_report ?? s.report)?.key_points.length },
    { id: "facts", label: "Fact-check", count: Object.keys(s.fact_checks ?? {}).length || undefined },
    { id: "activity", label: "Activity" },
  ];

  return (
    <PageShell>
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="max-w-[30ch] text-balance text-2xl font-bold leading-tight tracking-tight text-ink sm:text-3xl">{run.topic}</h1>
          <p className="mt-2 text-sm text-ink-3">
            Started {timeAgo(run.created_at)}
            {s.today && `, researched as of ${s.today}`}
          </p>
          {!!s.sources?.length && (
            <p className="mt-1 text-sm text-ink-3">
              Searched first: <span className="text-ink-2">{s.sources.map((d) => sourceName(d)).join(", ")}</span>
            </p>
          )}
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={run.status} />
          <DeleteButton run={run} />
        </div>
      </header>

      {run.status === "failed" && (
        <Notice tone="error">
          The run stopped. {run.error ? explainError(run.error) : "Check the backend terminal and your API keys, then start a new run."}
        </Notice>
      )}
      {allResearchFailed ? (
        <Notice tone="error">
          Every researcher failed, so there was nothing to fact-check. {explainError(s.errors![0])}
        </Notice>
      ) : (
        run.status === "no_results" && (
          <Notice tone="warn">
            The fact-checker couldn't confirm any claim with its source, so nothing was drafted. {whyNothingVerified(s)}
          </Notice>
        )
      )}
      {!allResearchFailed && (s.errors?.length ?? 0) > 0 && (
        <Notice tone="warn">
          {s.errors!.length} researcher{s.errors!.length > 1 ? "s" : ""} failed. The run continued with the others.
        </Notice>
      )}

      <div className="mt-6">
        <PipelineTrack run={run} />
      </div>

      <div role="tablist" aria-label="Run details" className="mt-8 flex gap-1 overflow-x-auto border-b border-line">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            id={`tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls={`panel-${t.id}`}
            onClick={() => setTab(t.id)}
            className={clsx(
              "relative -mb-px flex shrink-0 items-center gap-2 border-b-2 px-4 py-3 font-medium transition-colors",
              tab === t.id ? "border-ink text-ink" : "border-transparent text-ink-3 hover:text-ink",
            )}
          >
            {t.label}
            {t.count !== undefined && <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs tabular-nums text-ink-2">{t.count}</span>}
            {t.dot && <span className="size-2 rounded-full bg-highlight ring-2 ring-highlight/40" aria-label="needs your review" />}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="mt-6">
        {tab === "drafts" && <DraftsPanel run={run} />}
        {tab === "report" && <ReportView state={s} />}
        {tab === "facts" && <FactCheckView state={s} />}
        {tab === "activity" && <ActivityLog events={events} connected={connected} />}
      </div>
    </PageShell>
  );
}

/** Explain a "nothing verified" run from the fact-checker's own verdicts. */
function whyNothingVerified(s: RunSnapshot["state"]): string {
  const checks = Object.values(s.fact_checks ?? {});
  if (!checks.length) return "Try a broader topic, or tick fewer sources.";
  const count = (test: (e: string) => boolean) => checks.filter((c) => c.verdict !== "verified" && test(c.explanation)).length;
  const errored = checks.find((c) => c.explanation.startsWith("Check failed"));
  const parts = [
    [count((e) => e.includes("could not be downloaded")), "source page couldn't be downloaded", "source pages couldn't be downloaded"],
    [count((e) => e.startsWith("Check failed")), "check failed with an error", "checks failed with an error"],
    [checks.filter((c) => c.verdict === "contradicted").length, "was contradicted by its source", "were contradicted by their sources"],
    [count((e) => !e.includes("could not be downloaded") && !e.startsWith("Check failed")) - checks.filter((c) => c.verdict === "contradicted").length, "wasn't stated in its source", "weren't stated in their sources"],
  ] as const;
  const summary = parts
    .filter(([n]) => n > 0)
    .map(([n, one, many]) => `${n} ${n === 1 ? one : many}`)
    .join(", ");
  const hint = errored ? ` ${explainError(errored.explanation.replace(/^Check failed: /, ""))}` : " Try a broader topic, or tick fewer sources.";
  return `Of ${checks.length} claims: ${summary}.${hint}`;
}

function DeleteButton({ run }: { run: RunSnapshot }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const del = useMutation({
    mutationFn: () => api.deleteRun(run.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["runs"] });
      navigate("/");
    },
  });
  if (["running", "awaiting_approval"].includes(run.status)) return null;
  return confirm ? (
    <span className="flex items-center gap-1 text-sm">
      <button type="button" onClick={() => del.mutate()} className="rounded-lg px-2.5 py-1.5 font-medium text-contradicted hover:bg-surface">
        Delete run
      </button>
      <button type="button" onClick={() => setConfirm(false)} className="rounded-lg px-2.5 py-1.5 text-ink-2 hover:bg-surface">
        Keep
      </button>
    </span>
  ) : (
    <button type="button" onClick={() => setConfirm(true)} aria-label="Delete run from history" className="rounded-lg p-2 text-ink-3 hover:bg-surface hover:text-ink">
      <Trash2 className="size-4" />
    </button>
  );
}

function Notice({ tone, children }: { tone: "warn" | "error"; children: React.ReactNode }) {
  return (
    <p
      role={tone === "error" ? "alert" : "status"}
      className={clsx(
        "mt-5 flex gap-3 rounded-2xl border p-4 text-sm text-ink",
        tone === "error" ? "border-contradicted/40 bg-contradicted-mark/40" : "border-unverified/40 bg-unverified-mark/40",
      )}
    >
      <AlertTriangle className={clsx("mt-0.5 size-4 shrink-0", tone === "error" ? "text-contradicted" : "text-unverified")} aria-hidden />
      <span>{children}</span>
    </p>
  );
}

function PageShell({ children }: { children: React.ReactNode }) {
  return <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-10">{children}</div>;
}
