import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AlertTriangle, Check, Plus, Search, X } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../api/client";
import type { NewsSource } from "../api/types";
import { SiteIcon } from "../components/SiteIcon";
import { DEFAULT_SOURCES, toDomain } from "../lib/sources";

const SUGGESTIONS = [
  "The biggest AI model launches this week",
  "Open-source LLM releases this month",
  "New AI coding tools and agent frameworks",
  "AI regulation news from the last two weeks",
  "AI adoption statistics published this year",
];

const STEPS = [
  ["Planner", "breaks your topic into focused questions"],
  ["Researchers", "search the web at the same time, one per question"],
  ["Compiler", "merges what they found into one report"],
  ["Fact-checker", "reads every source again and drops claims it can't confirm"],
  ["Writer", "drafts posts for LinkedIn, Facebook, Instagram and Contra"],
  ["You", "edit, approve or ask for changes"],
  ["Publisher", "posts only what you approved"],
];

export function NewRun() {
  const [topic, setTopic] = useState("");
  const [sources, setSources] = useState<string[]>([]);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { data: config, error: configError } = useQuery({ queryKey: ["config"], queryFn: api.config });

  const start = useMutation({
    mutationFn: (t: string) => api.startRun(t, sources),
    onSuccess: ({ id }) => {
      qc.invalidateQueries({ queryKey: ["runs"] });
      navigate(`/runs/${id}`);
    },
  });

  const submit = () => {
    if (topic.trim().length >= 3 && !start.isPending) start.mutate(topic.trim());
  };

  return (
    <div className="mx-auto max-w-4xl px-5 py-10 sm:px-10 sm:py-16">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <label htmlFor="topic" className="block text-2xl font-bold tracking-tight text-ink sm:text-3xl">
          What should the team look into?
        </label>
        <p id="topic-hint" className="mt-2 text-ink-3">
          Write any topic in your own words, then press Enter or Start research.
        </p>
        <textarea
          id="topic"
          rows={3}
          autoFocus
          aria-describedby="topic-hint"
          value={topic}
          maxLength={300}
          onChange={(e) => setTopic(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          placeholder="e.g. How hospitals are using AI to read X-rays in 2026"
          className="mt-4 w-full resize-y rounded-2xl border-2 border-line bg-surface px-5 py-4 text-lg leading-snug text-ink shadow-sm placeholder:text-ink-3/70 focus:border-signal focus:outline-none focus:ring-4 focus:ring-signal/15 sm:text-xl"
        />
        <div className="mt-1.5 flex justify-end text-xs tabular-nums text-ink-3">{topic.length}/300</div>

        <p className="mt-3 text-sm font-medium text-ink-3">Need an idea? Click one to fill the box, then edit it if you like:</p>
        <div className="mt-2 flex flex-wrap gap-2">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => {
                setTopic(s);
                document.getElementById("topic")?.focus();
              }}
              className="rounded-full border border-line bg-surface px-3.5 py-1.5 text-sm text-ink-2 transition-colors hover:border-ink-3 hover:text-ink"
            >
              {s}
            </button>
          ))}
        </div>

        <SourcePicker
          presets={config?.preset_sources ?? DEFAULT_SOURCES}
          max={config?.max_sources ?? 15}
          value={sources}
          onChange={setSources}
        />

        <div className="mt-8 flex flex-wrap items-center gap-4">
          <button
            type="submit"
            disabled={topic.trim().length < 3 || start.isPending}
            className="inline-flex items-center gap-2 rounded-xl bg-signal px-6 py-3 text-lg font-semibold text-signal-ink transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Search className="size-5" aria-hidden />
            {start.isPending ? "Starting…" : "Start research"}
          </button>
          <p className="text-sm text-ink-3">A run takes a few minutes.</p>
        </div>
        {start.error && (
          <p role="alert" className="mt-4 text-sm font-medium text-contradicted">
            {start.error.message}
          </p>
        )}
      </form>

      {config?.demo_mode && (
        <p className="mt-10 rounded-2xl border border-signal/40 bg-signal/5 p-5 text-sm text-ink">
          <strong>Demo mode is on.</strong> The agents are scripted and use fictional companies, so you can try the whole flow
          without API keys. Set DEMO_MODE=false in backend/.env to research the real web.
        </p>
      )}

      {(configError || (config && !config.search_configured)) && (
        <div className="mt-10 flex gap-3 rounded-2xl border border-unverified/40 bg-unverified-mark/40 p-5 text-sm text-ink">
          <AlertTriangle className="mt-0.5 size-5 shrink-0 text-unverified" aria-hidden />
          <p>
            {configError
              ? configError.message
              : "Web search isn't set up yet: add TAVILY_API_KEY to backend/.env and restart the backend."}{" "}
            <Link to="/settings" className="font-semibold underline underline-offset-4">
              Check setup
            </Link>
          </p>
        </div>
      )}

      <section aria-labelledby="how" className="mt-16 border-t border-line pt-8">
        <h2 id="how" className="text-lg font-semibold text-ink">
          How a run works
        </h2>
        <ol className="mt-5 grid gap-x-10 gap-y-4 sm:grid-cols-2">
          {STEPS.map(([who, what], i) => (
            <li key={who} className="flex gap-4">
              <span className="w-5 shrink-0 text-right font-semibold tabular-nums text-ink-3">{i + 1}</span>
              <p className="text-ink-2">
                <span className={who === "You" ? "mark font-semibold text-ink" : "font-semibold text-ink"}>{who}</span> {what}
              </p>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

const GROUPS = [
  { id: "news", label: "News" },
  { id: "tech", label: "Tech companies" },
] as const;

/** Checkboxes for well-known news sites, plus a box to add any other website. */
function SourcePicker({
  presets,
  max,
  value,
  onChange,
}: {
  presets: NewsSource[];
  max: number;
  value: string[];
  onChange: (domains: string[]) => void;
}) {
  const [typed, setTyped] = useState("");
  const [error, setError] = useState("");
  const custom = value.filter((d) => !presets.some((p) => p.domain === d));
  const full = value.length >= max;

  const toggle = (domain: string) =>
    onChange(value.includes(domain) ? value.filter((d) => d !== domain) : full ? value : [...value, domain]);

  const add = () => {
    const domain = toDomain(typed);
    if (!domain) return setError("Type a website address, like techcrunch.com");
    if (value.includes(domain)) return setError(`${domain} is already in the list`);
    if (full) return setError(`You can choose up to ${max} sources`);
    onChange([...value, domain]);
    setTyped("");
    setError("");
  };

  return (
    <fieldset className="mt-8">
      <legend className="font-semibold text-ink">
        Search these sources first <span className="font-normal text-ink-3">(optional)</span>
      </legend>
      <p className="mt-1 text-sm text-ink-3">
        The researchers look on the sites you choose before the rest of the web. Leave all unticked to search everywhere.
      </p>

      {GROUPS.map((g) => {
        const items = presets.filter((s) => (s.group ?? "news") === g.id);
        if (!items.length) return null;
        return (
          <div key={g.id} className="mt-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-ink-3">{g.label}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {items.map((s) => {
                const on = value.includes(s.domain);
                return (
                  <label
                    key={s.domain}
                    className={clsx(
                      "inline-flex cursor-pointer select-none items-center gap-2 rounded-xl border px-3.5 py-2 text-sm font-medium transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-signal",
                      on ? "border-signal bg-signal/10 text-ink" : "border-line bg-surface text-ink-2 hover:border-ink-3 hover:text-ink",
                      !on && full && "cursor-not-allowed opacity-50",
                    )}
                  >
                    <input
                      type="checkbox"
                      className="sr-only"
                      checked={on}
                      disabled={!on && full}
                      onChange={() => toggle(s.domain)}
                    />
                    <span
                      aria-hidden
                      className={clsx(
                        "flex size-4 items-center justify-center rounded border",
                        on ? "border-signal bg-signal text-signal-ink" : "border-ink-3",
                      )}
                    >
                      {on && <Check className="size-3" strokeWidth={3} />}
                    </span>
                    <SiteIcon domain={s.domain} />
                    {s.name}
                  </label>
                );
              })}
            </div>
          </div>
        );
      })}

      {custom.length > 0 && (
        <div className="mt-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-ink-3">Your websites</p>
          <div className="mt-2 flex flex-wrap gap-2">
        {custom.map((d) => (
          <span key={d} className="inline-flex items-center gap-2 rounded-xl border border-signal bg-signal/10 py-2 pl-3.5 pr-2 text-sm font-medium text-ink">
            <SiteIcon domain={d} />
            {d}
            <button
              type="button"
              onClick={() => onChange(value.filter((v) => v !== d))}
              aria-label={`Remove ${d}`}
              className="rounded p-0.5 text-ink-3 hover:bg-surface hover:text-ink"
            >
              <X className="size-3.5" />
            </button>
          </span>
        ))}
          </div>
        </div>
      )}

      <div className="mt-3 flex max-w-lg gap-2">
        <label htmlFor="custom-source" className="sr-only">
          Add another website
        </label>
        <input
          id="custom-source"
          type="text"
          inputMode="url"
          autoComplete="off"
          value={typed}
          onChange={(e) => {
            setTyped(e.target.value);
            setError("");
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault(); // don't start the run
              add();
            }
          }}
          placeholder="Add any other website, e.g. techcrunch.com"
          aria-invalid={!!error}
          aria-describedby={error ? "custom-source-error" : undefined}
          className="min-w-0 flex-1 rounded-xl border border-line bg-surface px-3.5 py-2 text-sm text-ink placeholder:text-ink-3 focus:border-ink focus:outline-none"
        />
        <button
          type="button"
          onClick={add}
          disabled={!typed.trim()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink hover:border-ink-3 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Plus className="size-4" aria-hidden />
          Add
        </button>
      </div>
      {error && (
        <p id="custom-source-error" role="alert" className="mt-2 text-sm font-medium text-contradicted">
          {error}
        </p>
      )}
    </fieldset>
  );
}
