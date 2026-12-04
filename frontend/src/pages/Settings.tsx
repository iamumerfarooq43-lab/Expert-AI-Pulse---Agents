import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, CircleCheck, LogIn, X } from "lucide-react";
import { useSearchParams } from "react-router";
import { api } from "../api/client";
import type { Platform } from "../api/types";
import { PlatformLogo } from "../components/SiteIcon";
import { AGENT_LABEL } from "../lib/format";

/** Read-only view of the backend setup. Settings live in backend/.env. */
export function Settings() {
  const { data: c, error } = useQuery({ queryKey: ["config"], queryFn: api.config });

  return (
    <div className="mx-auto max-w-3xl px-5 py-10 sm:px-10">
      <h1 className="text-3xl font-bold tracking-tight text-ink">Setup</h1>
      <p className="mt-2 max-w-[65ch] text-ink-2">
        Everything here is set in <code className="rounded bg-surface px-1.5 py-0.5 text-sm">backend/.env</code>. Change a value there and
        restart the backend to apply it.
      </p>

      {error && <p className="mt-6 font-medium text-contradicted">{error.message}</p>}

      {c && (
        <div className="mt-8 space-y-6">
          {c.demo_mode && (
            <p className="rounded-2xl border border-signal/40 bg-signal/5 p-5 text-sm text-ink">
              <strong>Demo mode is on:</strong> scripted agents, fictional data, no API calls. Set DEMO_MODE=false to use the real agents.
            </p>
          )}
          <Card title="Connections">
            <Row label="Web search (Tavily)" ok={c.search_configured} hint="TAVILY_API_KEY" />
            <Row label="LangSmith tracing" ok={c.langsmith.tracing} hint="LANGSMITH_API_KEY, LANGSMITH_TRACING=true">
              {c.langsmith.tracing && (
                <a href="https://smith.langchain.com" target="_blank" rel="noreferrer" className="text-sm font-medium text-signal hover:underline">
                  Open project “{c.langsmith.project}”
                </a>
              )}
            </Row>
            <LinkedInRow />
            <Row label="Facebook Page" platform="facebook" ok={!!c.platforms?.facebook} hint="FACEBOOK_PAGE_ID, FACEBOOK_PAGE_ACCESS_TOKEN" />
            <Row label="Instagram" platform="instagram" ok={c.instagram_configured} hint="INSTAGRAM_USER_ID, INSTAGRAM_ACCESS_TOKEN" />
            <Row label="Contra" platform="contra" ok hint="">
              <span className="text-sm text-ink-3">Copy and paste: Contra has no posting API</span>
            </Row>
          </Card>

          <Card title="Publishing">
            <div className="px-5 py-4">
              <p className="font-semibold text-ink">{c.publish_mode === "live" ? "Live: approved posts go online" : "Dry run: approved posts are saved as files"}</p>
              <p className="mt-1 text-sm text-ink-2">
                {c.publish_mode === "live"
                  ? "Set PUBLISH_MODE=dry_run to practise without posting."
                  : "Set PUBLISH_MODE=live once a platform is connected. Files are saved in backend/output/posts."}
              </p>
            </div>
          </Card>

          <Card title="Models per agent">
            <dl className="divide-y divide-line">
              {Object.entries(c.models).map(([role, model]) => (
                <div key={role} className="flex items-center justify-between gap-4 px-5 py-3">
                  <dt className="font-medium text-ink">{AGENT_LABEL[role] ?? role}</dt>
                  <dd className="truncate text-sm text-ink-2">{model}</dd>
                </div>
              ))}
            </dl>
          </Card>

          <Card title="Fact-checking">
            <p className="px-5 py-4 text-ink-2">
              If fewer than <strong className="text-ink">{Math.round(c.fact_check.pass_threshold * 100)}%</strong> of claims are confirmed, the failed
              ones go back to the researchers, up to <strong className="text-ink">{c.fact_check.max_retries}</strong> times. Claims that are still not
              confirmed are left out of the posts.
            </p>
          </Card>
        </div>
      )}
    </div>
  );
}

/** LinkedIn: one-click connect (OAuth) instead of pasting a token. */
function LinkedInRow() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const { data: li } = useQuery({ queryKey: ["linkedin"], queryFn: api.linkedin });
  const disconnect = useMutation({
    mutationFn: api.disconnectLinkedIn,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["linkedin"] });
      qc.invalidateQueries({ queryKey: ["config"] });
    },
  });

  // Back from LinkedIn: ?linkedin=connected or ?linkedin=error&message=...
  const outcome = params.get("linkedin");
  const clearOutcome = () => setParams({}, { replace: true });

  const daysLeft = li?.expires_at ? Math.max(0, Math.round((li.expires_at * 1000 - Date.now()) / 86_400_000)) : null;

  return (
    <div className="px-5 py-3.5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className={clsx("grid size-6 place-items-center rounded-full", li?.connected ? "bg-verified-mark text-verified" : "bg-surface-2 text-ink-3")}>
            {li?.connected ? <Check className="size-3.5" strokeWidth={3} aria-label="Connected" /> : <X className="size-3.5" strokeWidth={3} aria-label="Not connected" />}
          </span>
          <div>
            <p className="flex items-center gap-2 font-medium text-ink">
              <PlatformLogo platform="linkedin" className="size-4" />
              LinkedIn
            </p>
            <p className="text-xs text-ink-3">
              {!li
                ? "Checking…"
                : li.source === "connected"
                  ? `Connected${li.name ? ` as ${li.name}` : ""}${daysLeft !== null ? `, ${daysLeft} day${daysLeft === 1 ? "" : "s"} left before you need to reconnect` : ""}`
                  : li.source === "env"
                    ? "Using LINKEDIN_ACCESS_TOKEN from .env"
                    : li.can_connect
                      ? "Not connected yet"
                      : "Add LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET to backend/.env, then restart the backend"}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {li?.can_connect && (
            <a
              href={api.linkedinConnectUrl}
              className="inline-flex items-center gap-2 rounded-xl bg-signal px-4 py-2 text-sm font-semibold text-signal-ink hover:opacity-90"
            >
              <LogIn className="size-4" aria-hidden />
              {li.source === "connected" ? "Reconnect" : "Connect LinkedIn"}
            </a>
          )}
          {li?.source === "connected" && (
            <button
              type="button"
              onClick={() => disconnect.mutate()}
              disabled={disconnect.isPending}
              className="rounded-xl px-3 py-2 text-sm font-medium text-ink-2 hover:bg-surface-2 hover:text-ink"
            >
              Disconnect
            </button>
          )}
        </div>
      </div>

      {outcome && (
        <p
          role={outcome === "error" ? "alert" : "status"}
          className={clsx(
            "mt-3 flex items-start gap-2 rounded-xl px-3 py-2.5 text-sm text-ink",
            outcome === "error" ? "bg-contradicted-mark/60" : "bg-verified-mark/60",
          )}
        >
          {outcome === "error" ? (
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-contradicted" aria-hidden />
          ) : (
            <CircleCheck className="mt-0.5 size-4 shrink-0 text-verified" aria-hidden />
          )}
          <span className="flex-1">
            {outcome === "error"
              ? `LinkedIn didn't connect: ${params.get("message") ?? "unknown error"}`
              : "LinkedIn is connected. Approved posts can now go straight to your profile (with PUBLISH_MODE=live)."}
          </span>
          <button type="button" onClick={clearOutcome} aria-label="Dismiss" className="text-ink-3 hover:text-ink">
            <X className="size-4" />
          </button>
        </p>
      )}
    </div>
  );
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-surface">
      <h2 className="border-b border-line px-5 py-3.5 font-semibold text-ink">{title}</h2>
      <div className="divide-y divide-line">{children}</div>
    </section>
  );
}

function Row({ label, ok, hint, platform, children }: { label: string; ok: boolean; hint: string; platform?: Platform; children?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
      <div className="flex items-center gap-3">
        <span className={clsx("grid size-6 place-items-center rounded-full", ok ? "bg-verified-mark text-verified" : "bg-surface-2 text-ink-3")}>
          {ok ? <Check className="size-3.5" strokeWidth={3} aria-label="Connected" /> : <X className="size-3.5" strokeWidth={3} aria-label="Not set" />}
        </span>
        <div>
          <p className="flex items-center gap-2 font-medium text-ink">
            {platform && <PlatformLogo platform={platform} className="size-4" />}
            {label}
          </p>
          {!ok && <p className="text-xs text-ink-3">Add {hint}</p>}
        </div>
      </div>
      {children}
    </div>
  );
}
