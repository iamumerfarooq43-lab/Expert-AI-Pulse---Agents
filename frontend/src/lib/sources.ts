import type { NewsSource } from "../api/types";

/** Same list as backend/src/ai_pulse/sources.py, used until /api/config loads. */
const NEWS: NewsSource[] = [
  { domain: "cnn.com", name: "CNN" },
  { domain: "bbc.com", name: "BBC News" },
  { domain: "news.sky.com", name: "Sky News" },
  { domain: "theguardian.com", name: "The Guardian" },
  { domain: "aljazeera.com", name: "Al Jazeera" },
].map((s) => ({ ...s, group: "news" as const }));

const TECH: NewsSource[] = [
  { domain: "blog.google", name: "Google" },
  { domain: "nvidia.com", name: "NVIDIA" },
  { domain: "anthropic.com", name: "Claude (Anthropic)" },
  { domain: "openai.com", name: "OpenAI" },
  { domain: "ai.meta.com", name: "Meta AI" },
].map((s) => ({ ...s, group: "tech" as const }));
export const DEFAULT_SOURCES: NewsSource[] = [...NEWS, ...TECH];

const DOMAIN = /^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/;

/** "https://www.TechCrunch.com/ai" -> "techcrunch.com"; null if it isn't a website. */
export function toDomain(value: string): string | null {
  const text = value.trim().toLowerCase();
  if (!text) return null;
  try {
    const host = new URL(text.includes("://") ? text : `https://${text}`).hostname.replace(/^www\./, "");
    return DOMAIN.test(host) ? host : null;
  } catch {
    return null;
  }
}

/** A friendly name for a domain: "BBC News" for bbc.com, else the domain itself. */
export function sourceName(domain: string, presets: NewsSource[] = DEFAULT_SOURCES): string {
  return presets.find((s) => s.domain === domain)?.name ?? domain;
}
