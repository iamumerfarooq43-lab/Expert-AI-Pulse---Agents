// Mirrors backend/src/ai_pulse/state.py and api.py

export type RunStatus = "running" | "awaiting_approval" | "completed" | "cancelled" | "no_results" | "failed";
export type Verdict = "verified" | "unverified" | "contradicted";
export type Platform = "linkedin" | "facebook" | "instagram" | "contra";
export const PLATFORMS: Platform[] = ["linkedin", "facebook", "instagram", "contra"];
/** "all": every chosen platform in one click. "single": one platform, then back to review. */
export type PublishMode = "all" | "single";

export interface Fact {
  claim: string;
  source_url: string;
  source_title: string;
  published_date: string | null;
  question: string;
}

export interface KeyPoint {
  point: string;
  fact_ids: number[];
}

export interface Report {
  headline: string;
  summary: string;
  key_points: KeyPoint[];
}

export interface FactCheck {
  fact_key: string;
  claim: string;
  source_url: string;
  verdict: Verdict;
  confidence: number;
  explanation: string;
}

export interface SocialDrafts {
  linkedin_post: string;
  instagram_caption: string;
  facebook_post?: string;
  contra_post?: string;
  hashtags: string[];
  image_prompt: string;
}

export interface Approval {
  status: "approved" | "rejected" | "cancelled" | "finished";
  mode?: PublishMode;
  linkedin_post: string | null;
  instagram_caption: string | null;
  facebook_post?: string | null;
  contra_post?: string | null;
  platforms: Platform[];
  image_url: string | null;
  feedback: string | null;
}

export interface PublishResult {
  platform: Platform;
  /** manual = no posting API (Contra): the text was copied for you to paste. */
  status: "published" | "dry_run" | "manual" | "skipped" | "failed";
  url: string | null;
  detail: string;
}

export interface PulseState {
  topic?: string;
  today?: string;
  /** Websites the researchers searched first, e.g. ["bbc.com"] */
  sources?: string[];
  questions?: string[];
  facts?: Fact[];
  errors?: string[];
  unique_facts?: Fact[];
  report?: Report;
  fact_checks?: Record<string, FactCheck>;
  rejected?: string[];
  verified_report?: Report;
  pass_rate?: number;
  retry_count?: number;
  retry_questions?: { question: string; original_question: string }[];
  drafts?: SocialDrafts;
  revision?: number;
  approval?: Approval;
  publish_results?: PublishResult[];
}

export interface ApprovalRequest {
  type: "approval";
  revision: number;
  linkedin_post: string;
  facebook_post: string;
  instagram_caption: string;
  contra_post: string;
  hashtags: string[];
  image_prompt: string;
  image_url: string | null;
  /** Results so far, when posting one platform at a time. */
  publish_results: PublishResult[];
}

export interface Run {
  id: string;
  topic: string;
  status: RunStatus;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface RunSnapshot extends Run {
  next: string[];
  interrupt: ApprovalRequest | null;
  state: PulseState;
  active: boolean;
}

export type RunEvent =
  | { seq: number; time: string; type: "status"; status: RunStatus; message: string }
  | { seq: number; time: string; type: "progress"; agent: string; message: string }
  | { seq: number; time: string; type: "node"; node: string; data: Record<string, unknown> };

export interface AppConfig {
  demo_mode: boolean;
  models: Record<string, string>;
  publish_mode: "dry_run" | "live";
  /** Which platforms can really be posted to. Contra is always true (copy and paste). */
  platforms: Record<Platform, boolean>;
  linkedin_configured: boolean;
  instagram_configured: boolean;
  search_configured: boolean;
  langsmith: { tracing: boolean; project: string };
  fact_check: { pass_threshold: number; max_retries: number };
  /** The news-source checkboxes on the New run page */
  preset_sources?: NewsSource[];
  max_sources?: number;
}

export interface NewsSource {
  domain: string;
  name: string;
  /** news = news outlets, tech = the AI companies' own blogs */
  group?: "news" | "tech";
}

export interface DecisionBody {
  action: "approve" | "reject" | "finish" | "cancel";
  mode?: PublishMode;
  linkedin_post?: string;
  facebook_post?: string;
  instagram_caption?: string;
  contra_post?: string;
  platforms?: Platform[];
  image_url?: string;
  feedback?: string;
}

export interface LinkedInStatus {
  connected: boolean;
  /** "connected" = via the Connect button, "env" = LINKEDIN_ACCESS_TOKEN in .env */
  source: "connected" | "env" | null;
  name: string | null;
  /** Unix seconds */
  expires_at: number | null;
  /** LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET are set */
  can_connect: boolean;
}
