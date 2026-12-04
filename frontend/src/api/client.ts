import type { AppConfig, DecisionBody, LinkedInStatus, Run, RunSnapshot } from "./types";

const BASE = import.meta.env.VITE_API_URL ?? "";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError(0, "Can't reach the backend. Start it with: uv run uvicorn ai_pulse.api:app --port 8000");
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail))
        message = body.detail.map((d: { msg: string }) => d.msg.replace(/^Value error, /, "")).join(". ");
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, message);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const api = {
  config: () => request<AppConfig>("/api/config"),
  runs: () => request<Run[]>("/api/runs"),
  run: (id: string) => request<RunSnapshot>(`/api/runs/${id}`),
  startRun: (topic: string, sources: string[] = []) =>
    request<{ id: string }>("/api/runs", { method: "POST", body: JSON.stringify({ topic, sources }) }),
  decide: (id: string, body: DecisionBody) =>
    request<{ ok: true }>(`/api/runs/${id}/decision`, { method: "POST", body: JSON.stringify(body) }),
  deleteRun: (id: string) => request<void>(`/api/runs/${id}`, { method: "DELETE" }),
  eventsUrl: (id: string) => `${BASE}/api/runs/${id}/events`,
  linkedin: () => request<LinkedInStatus>("/api/linkedin"),
  disconnectLinkedIn: () => request<void>("/api/linkedin", { method: "DELETE" }),
  /** A full-page navigation: the backend redirects to LinkedIn's sign-in. */
  linkedinConnectUrl: `${BASE}/api/linkedin/connect`,
};
