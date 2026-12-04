import type { Fact, FactCheck, PulseState, RunStatus, Verdict } from "../api/types";

/** Same as fact_key() in backend/src/ai_pulse/state.py */
export function factKey(f: Fact): string {
  const claim = f.claim.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  return `${claim}|${f.source_url.replace(/\/+$/, "").toLowerCase()}`;
}

export function checkFor(state: PulseState, f: Fact): FactCheck | undefined {
  return state.fact_checks?.[factKey(f)];
}

export function domain(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

export function timeAgo(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function clockTime(iso: string): string {
  return new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export const STATUS_LABEL: Record<RunStatus, string> = {
  running: "Working",
  awaiting_approval: "Needs your review",
  completed: "Done",
  cancelled: "Cancelled",
  no_results: "Nothing verified",
  failed: "Failed",
};

export const VERDICT_LABEL: Record<Verdict, string> = {
  verified: "Verified",
  unverified: "Not found in source",
  contradicted: "Contradicted",
};

export const AGENT_LABEL: Record<string, string> = {
  planner: "Planner",
  researcher: "Researcher",
  compiler: "Compiler",
  fact_checker: "Fact-checker",
  social: "Writer",
  approval: "You",
  publisher: "Publisher",
};

/** Turn a raw backend/provider error into a sentence that says what to do. */
export function explainError(raw: string): string {
  const text = raw.replace(/^Researcher failed on '.*?': /s, "");
  const wait = text.match(/try again in ([\dhms.]+)/i)?.[1]?.replace(/\.\d+s$/, "s");
  const later = wait ? ` Try again in about ${wait}.` : "";
  if (/tavily_api_key/i.test(text))
    return "Web search isn't set up: add TAVILY_API_KEY to backend/.env (get a free key at tavily.com), restart the backend, then start a new run.";
  if (/tokens per day|\(TPD\)|requests per day|\(RPD\)/i.test(text))
    return `Your Groq API key has used up today's free allowance for this model.${later} The limit frees up gradually over 24 hours, or you can switch models in backend/.env.`;
  if (/rate limit|\b429\b|tokens per minute|\(TPM\)/i.test(text))
    return `The AI model is busy (rate limit reached).${later || " Wait a minute and start a new run."}`;
  if (/invalid[_ ]api[_ ]key|\b401\b|unauthorized/i.test(text))
    return "An API key was rejected. Check the keys in backend/.env, restart the backend, then start a new run.";
  if (/model_not_found|model .* (does not exist|decommissioned)/i.test(text))
    return "The AI model set in backend/.env isn't available any more. Change the *_MODEL lines, restart the backend, then start a new run.";
  return text.slice(0, 300);
}
