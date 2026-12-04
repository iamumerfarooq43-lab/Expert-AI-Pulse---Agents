import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  CircleCheck,
  ClipboardCopy,
  Copy,
  ExternalLink,
  FileText,
  Heart,
  Image as ImageIcon,
  Layers,
  ListChecks,
  MessageCircle,
  Repeat2,
  Send,
  Share2,
  ThumbsUp,
} from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { PLATFORMS } from "../api/types";
import type { AppConfig, ApprovalRequest, DecisionBody, Platform, PublishMode, PublishResult, RunSnapshot, SocialDrafts } from "../api/types";
import { Empty } from "./ReportView";
import { PlatformLogo } from "./SiteIcon";

// Mirrors backend/src/ai_pulse/agents/social.py and api.py
const LIMITS: Record<Platform, number> = { linkedin: 3000, facebook: 5000, instagram: 2200, contra: 3000 };
const NAME: Record<Platform, string> = { linkedin: "LinkedIn", facebook: "Facebook", instagram: "Instagram", contra: "Contra" };
const TITLE: Record<Platform, string> = {
  linkedin: "LinkedIn post",
  facebook: "Facebook Page post",
  instagram: "Instagram caption",
  contra: "Contra post",
};
const FIELD = { linkedin: "linkedin_post", facebook: "facebook_post", instagram: "instagram_caption", contra: "contra_post" } as const;
const CONTRA_URL = "https://contra.com/";

type Texts = Record<Platform, string>;

/** Statuses that mean "this platform is done for this draft". */
const isPosted = (r?: PublishResult) => !!r && ["published", "manual", "dry_run"].includes(r.status);

const joinNames = (ps: Platform[]) =>
  ps.length <= 1 ? ps.map((p) => NAME[p]).join("") : `${ps.slice(0, -1).map((p) => NAME[p]).join(", ")} and ${NAME[ps[ps.length - 1]]}`;

function textsFrom(source: Partial<Record<(typeof FIELD)[Platform], string | null | undefined>>, fallback: string): Texts {
  // Drafts written before Facebook/Contra existed fall back to the LinkedIn post.
  return Object.fromEntries(PLATFORMS.map((p) => [p, source[FIELD[p]] || fallback])) as Texts;
}

export function DraftsPanel({ run }: { run: RunSnapshot }) {
  const s = run.state;
  const pending = run.status === "awaiting_approval" && run.interrupt && !run.active;

  if (!s.drafts && !pending) {
    return <Empty text="The writer drafts your posts after the fact-check. Only verified claims make it in." />;
  }
  return (
    <div className="space-y-5">
      {!pending && s.publish_results?.length ? <PublishResults results={s.publish_results} texts={approvedTexts(run)} /> : null}
      {pending ? <ReviewForm key={run.interrupt!.revision} run={run} /> : <ReadOnlyDrafts run={run} />}
    </div>
  );
}

// ---------------------------------------------------------------- review form

function ReviewForm({ run }: { run: RunSnapshot }) {
  const req = run.interrupt as ApprovalRequest;
  const qc = useQueryClient();
  const { data: config } = useQuery({ queryKey: ["config"], queryFn: api.config });

  const [texts, setTexts] = useState<Texts>(() => textsFrom(req, req.linkedin_post));
  const [imageUrl, setImageUrl] = useState(req.image_url ?? "");
  const results = Object.fromEntries((req.publish_results ?? []).map((r) => [r.platform, r])) as Partial<Record<Platform, PublishResult>>;
  const anyPosted = PLATFORMS.some((p) => isPosted(results[p]));
  // Already posted one? Stay in one-at-a-time mode.
  const [publishMode, setPublishMode] = useState<PublishMode>(anyPosted ? "single" : "all");
  const [mode, setMode] = useState<"review" | "changes" | "cancel">("review");
  const [feedback, setFeedback] = useState("");
  const [sending, setSending] = useState<Platform | "all" | null>(null);

  const decide = useMutation({
    mutationFn: (body: DecisionBody) => api.decide(run.id, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["run", run.id] });
      qc.invalidateQueries({ queryKey: ["runs"] });
    },
    onError: () => setSending(null),
  });

  const live = config?.publish_mode === "live";
  const image = imageUrl.trim();
  const blocker = (p: Platform): string | null => blockReason(p, { live, config, texts, image, results });
  const allTargets = PLATFORMS.filter((p) => !blocker(p));
  const leftOut = PLATFORMS.filter((p) => !isPosted(results[p]) && blocker(p));

  const send = (platforms: Platform[], how: PublishMode) => {
    if (decide.isPending || !platforms.length) return;
    // Contra has no posting API: copy the text and open Contra while we still
    // have the click (browsers only allow both inside a user action).
    if (live && platforms.includes("contra")) {
      navigator.clipboard?.writeText(texts.contra).catch(() => {});
      window.open(CONTRA_URL, "_blank", "noopener");
    }
    setSending(how === "all" ? "all" : platforms[0]);
    decide.mutate({
      action: "approve",
      mode: how,
      platforms,
      linkedin_post: texts.linkedin,
      facebook_post: texts.facebook,
      instagram_caption: texts.instagram,
      contra_post: texts.contra,
      image_url: image || undefined,
    });
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (decide.isPending) return;
        if (mode === "changes") {
          if (feedback.trim()) decide.mutate({ action: "reject", feedback });
        } else if (mode === "review" && publishMode === "all") send(allTargets, "all");
      }}
      className="space-y-5"
    >
      <div className="rounded-2xl border-2 border-highlight bg-surface p-5 sm:p-6">
        <h2 className="text-xl font-bold tracking-tight text-ink">
          {anyPosted ? `Draft ${req.revision}: post to the next platform` : `Draft ${req.revision} is ready for your review`}
        </h2>
        <p className="mt-1.5 max-w-[70ch] text-ink-2">
          Edit the text if you like, then choose how to publish. Nothing is posted until you press a Post button.
          {!live && " Publishing is in dry-run mode, so the posts are saved as files instead of going online."}
        </p>

        <fieldset className="mt-5" disabled={anyPosted}>
          <legend className="text-sm font-semibold text-ink">How do you want to publish?</legend>
          <div className="mt-2.5 grid gap-3 sm:grid-cols-2">
            <ModeOption
              checked={publishMode === "all"}
              onSelect={() => setPublishMode("all")}
              icon={Layers}
              title="Post everywhere at once"
              text="One click sends the post to every connected platform."
              disabled={anyPosted}
            />
            <ModeOption
              checked={publishMode === "single"}
              onSelect={() => setPublishMode("single")}
              icon={ListChecks}
              title="Post to each platform separately"
              text="Use the Post button on each card, in any order. Press Finish when you're done."
            />
          </div>
        </fieldset>
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        {PLATFORMS.map((p) => (
          <Editor
            key={p}
            platform={p}
            value={texts[p]}
            onChange={(v) => setTexts((cur) => ({ ...cur, [p]: v }))}
            imageUrl={image}
            result={results[p]}
            blocker={blocker(p)}
            included={publishMode === "all" && allTargets.includes(p)}
            action={
              publishMode === "single" && !isPosted(results[p]) ? (
                <button
                  type="button"
                  onClick={() => send([p], "single")}
                  disabled={!!blocker(p) || decide.isPending}
                  className={clsx(primaryBtn, "px-4 py-2 text-sm")}
                >
                  {p === "contra" && live ? <ClipboardCopy className="size-4" aria-hidden /> : <Send className="size-4" aria-hidden />}
                  {sending === p ? "Posting…" : p === "contra" && live ? "Copy & open Contra" : `Post to ${NAME[p]}`}
                </button>
              ) : null
            }
          />
        ))}
      </div>

      <div className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
        <label htmlFor="image-url" className="block font-semibold text-ink">
          Image
        </label>
        <p className="mt-1 text-sm text-ink-2">
          Needed for Instagram, optional for Facebook (it turns the post into a photo post). Use a public https link, for example from Cloudinary or
          Imgur.
        </p>
        <input
          id="image-url"
          type="url"
          inputMode="url"
          placeholder="https://…"
          value={imageUrl}
          onChange={(e) => setImageUrl(e.target.value)}
          className="mt-3 w-full rounded-xl border border-line bg-surface-2 px-4 py-2.5 text-ink placeholder:text-ink-3 focus:border-signal focus:outline-none"
        />
        <ImagePrompt prompt={req.image_prompt} />
      </div>

      {mode === "changes" && (
        <div className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
          <label htmlFor="feedback" className="block font-semibold text-ink">
            What should the writer change?
          </label>
          <textarea
            id="feedback"
            autoFocus
            rows={3}
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            placeholder="For example: shorter, more personal, lead with the open-source release"
            className="mt-3 w-full resize-y rounded-xl border border-line bg-surface-2 px-4 py-3 text-ink placeholder:text-ink-3 focus:border-signal focus:outline-none"
          />
          {anyPosted && <p className="mt-2 text-sm text-ink-3">Posts you already published stay online; the new draft is for the remaining platforms.</p>}
        </div>
      )}

      {decide.error && (
        <p role="alert" className="rounded-xl bg-contradicted-mark px-4 py-3 text-sm font-medium text-ink">
          {decide.error.message}
        </p>
      )}

      <div className="sticky bottom-4 z-10 flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-surface/95 p-3 shadow-lg shadow-ink/5 backdrop-blur">
        {mode === "changes" ? (
          <>
            <button type="submit" disabled={!feedback.trim() || decide.isPending} className={primaryBtn}>
              <Send className="size-4" aria-hidden />
              {decide.isPending ? "Sending…" : "Send feedback to the writer"}
            </button>
            <button type="button" onClick={() => setMode("review")} className={ghostBtn}>
              Back
            </button>
          </>
        ) : mode === "cancel" ? (
          <>
            <p className="px-2 text-sm text-ink">Cancel this run? The drafts won't be posted.</p>
            <button type="button" onClick={() => decide.mutate({ action: "cancel" })} className={clsx(ghostBtn, "text-contradicted")}>
              Yes, cancel run
            </button>
            <button type="button" onClick={() => setMode("review")} className={ghostBtn}>
              Keep reviewing
            </button>
          </>
        ) : (
          <>
            {publishMode === "all" ? (
              <button type="submit" disabled={!allTargets.length || decide.isPending} className={primaryBtn}>
                <Share2 className="size-4" aria-hidden />
                {sending === "all" ? "Publishing…" : allTargets.length ? `Post to all: ${joinNames(allTargets)}` : "No platform is ready"}
              </button>
            ) : anyPosted ? (
              <button type="button" onClick={() => decide.mutate({ action: "finish" })} disabled={decide.isPending} className={primaryBtn}>
                <Check className="size-4" aria-hidden />
                Finish
              </button>
            ) : (
              <p className="px-2 text-sm text-ink-2">Press Post on the card of each platform you want.</p>
            )}
            <button type="button" onClick={() => setMode("changes")} className={ghostBtn}>
              Request changes
            </button>
            {!anyPosted && (
              <button type="button" onClick={() => setMode("cancel")} className={clsx(ghostBtn, "sm:ml-auto")}>
                Cancel run
              </button>
            )}
            {publishMode === "all" && leftOut.length > 0 && (
              <p className="w-full px-2 text-sm text-unverified">
                Left out: {leftOut.map((p) => `${NAME[p]} (${blocker(p)})`).join(", ")}.
              </p>
            )}
          </>
        )}
      </div>
    </form>
  );
}

interface BlockContext {
  live: boolean;
  config?: AppConfig;
  texts: Texts;
  image: string;
  results: Partial<Record<Platform, PublishResult>>;
}

/** Why a platform can't be posted right now, or null if it can. */
function blockReason(p: Platform, { live, config, texts, image, results }: BlockContext): string | null {
  if (isPosted(results[p])) return "already posted";
  if (live && config && !config.platforms?.[p]) return "not connected";
  if (!texts[p].trim()) return "no text";
  if (texts[p].length > LIMITS[p]) return "too long";
  if (p === "instagram" && !image) return "needs an image";
  return null;
}

const primaryBtn =
  "inline-flex items-center gap-2 rounded-xl bg-signal px-5 py-2.5 font-semibold text-signal-ink transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40";
const ghostBtn = "rounded-xl px-4 py-2.5 font-medium text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink";

function ModeOption({
  checked,
  onSelect,
  icon: Icon,
  title,
  text,
  disabled,
}: {
  checked: boolean;
  onSelect: () => void;
  icon: typeof Layers;
  title: string;
  text: string;
  disabled?: boolean;
}) {
  return (
    <label
      className={clsx(
        "flex cursor-pointer gap-3 rounded-xl border-2 p-4 transition-colors",
        checked ? "border-signal bg-signal/5" : "border-line hover:border-ink-3",
        disabled && "cursor-not-allowed opacity-50",
      )}
    >
      <input type="radio" name="publish-mode" checked={checked} onChange={onSelect} disabled={disabled} className="sr-only" />
      <Icon className={clsx("mt-0.5 size-5 shrink-0", checked ? "text-signal" : "text-ink-3")} aria-hidden />
      <span>
        <span className="block font-semibold text-ink">{title}</span>
        <span className="mt-0.5 block text-sm text-ink-2">{text}</span>
      </span>
    </label>
  );
}

// ---------------------------------------------------------------- editor

interface EditorProps {
  platform: Platform;
  value: string;
  onChange: (v: string) => void;
  imageUrl?: string;
  result?: PublishResult;
  blocker: string | null;
  included: boolean;
  action: React.ReactNode;
}

function Editor({ platform, value, onChange, imageUrl, result, blocker, included, action }: EditorProps) {
  const [view, setView] = useState<"edit" | "preview">("edit");
  const limit = LIMITS[platform];
  const over = value.length > limit;
  const posted = isPosted(result);
  const title = TITLE[platform];

  return (
    <section className={clsx("flex flex-col rounded-2xl border bg-surface", included || posted ? "border-ink" : "border-line")}>
      <header className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
        <div className="flex min-w-0 items-center gap-2.5">
          <PlatformLogo platform={platform} />
          <h3 className="font-semibold text-ink">{title}</h3>
          {result && <ResultChip result={result} />}
          {!result && included && <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs font-medium text-ink-2">Included</span>}
        </div>
        <div role="group" aria-label={`${title} view`} className="inline-flex rounded-lg bg-surface-2 p-0.5 text-sm">
          {(["edit", "preview"] as const).map((v) => (
            <button
              key={v}
              type="button"
              aria-pressed={view === v}
              onClick={() => setView(v)}
              className={clsx("rounded-md px-2.5 py-1 font-medium capitalize", view === v ? "bg-surface text-ink shadow-sm" : "text-ink-3 hover:text-ink")}
            >
              {v}
            </button>
          ))}
        </div>
      </header>

      {view === "edit" ? (
        <textarea
          aria-label={title}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          readOnly={posted}
          rows={14}
          className={clsx(
            "prose-read min-h-72 w-full max-w-none flex-1 resize-y bg-transparent px-5 py-4 text-[0.95rem] text-ink focus:outline-none",
            posted && "text-ink-2",
          )}
        />
      ) : platform === "instagram" ? (
        <InstagramPreview text={value} imageUrl={imageUrl} />
      ) : (
        <FeedPreview platform={platform} text={value} imageUrl={platform === "facebook" ? imageUrl : undefined} />
      )}

      {result && result.status !== "dry_run" && (result.url || result.status === "failed" || result.status === "skipped") && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-5 py-2.5 text-sm">
          {result.status === "failed" || result.status === "skipped" ? <span className="text-contradicted">{result.detail}</span> : null}
          {result.status === "manual" && <CopyButton text={value} label="Copy again" />}
          {result.url && <ResultLink result={result} />}
        </div>
      )}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-2.5 text-xs">
        <span className={clsx("tabular-nums", over ? "font-semibold text-contradicted" : "text-ink-3")}>
          {value.length.toLocaleString()} / {limit.toLocaleString()}
          {blocker && !posted && blocker !== "too long" && <span className="ml-3 font-medium text-unverified">{hint(platform, blocker)}</span>}
        </span>
        {action}
      </footer>
    </section>
  );
}

function hint(p: Platform, reason: string) {
  if (reason === "not connected")
    return p === "linkedin" ? "LinkedIn isn't connected: press Connect LinkedIn on the Setup page" : `${NAME[p]} isn't connected yet, see the README`;
  if (reason === "needs an image") return "Add an image link below to post here";
  return reason;
}

function ResultChip({ result }: { result: PublishResult }) {
  const label = {
    published: "Published",
    dry_run: "Saved (dry run)",
    manual: "Copied, paste on Contra",
    failed: "Couldn't publish",
    skipped: "Skipped",
  }[result.status];
  const good = isPosted(result);
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold",
        good ? "bg-verified-mark text-verified" : "bg-contradicted-mark text-contradicted",
      )}
    >
      {good && <CircleCheck className="size-3.5" aria-hidden />}
      {label}
    </span>
  );
}

function ResultLink({ result }: { result: PublishResult }) {
  return (
    <a href={result.url!} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 font-semibold text-signal hover:underline">
      <ExternalLink className="size-3.5" aria-hidden />
      {result.status === "manual" ? "Open Contra" : "View post"}
    </a>
  );
}

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={() => {
        navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        });
      }}
      className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-sm text-ink-2 hover:bg-surface-2 hover:text-ink"
    >
      {copied ? <Check className="size-3.5" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
      {copied ? "Copied" : label}
    </button>
  );
}

const FEED_ACTIONS: Record<Exclude<Platform, "instagram">, [typeof ThumbsUp, string][]> = {
  linkedin: [
    [ThumbsUp, "Like"],
    [MessageCircle, "Comment"],
    [Repeat2, "Repost"],
    [Send, "Send"],
  ],
  facebook: [
    [ThumbsUp, "Like"],
    [MessageCircle, "Comment"],
    [Share2, "Share"],
  ],
  contra: [
    [Heart, "Like"],
    [MessageCircle, "Comment"],
    [Share2, "Share"],
  ],
};

function FeedPreview({ platform, text, imageUrl }: { platform: Exclude<Platform, "instagram">; text: string; imageUrl?: string }) {
  const [expanded, setExpanded] = useState(false);
  const cut = platform === "facebook" ? 480 : 280;
  const short = text.length > cut && !expanded;
  return (
    <div className="flex-1 bg-surface-2 p-4">
      <div className="mx-auto max-w-[555px] overflow-hidden rounded-lg border border-line bg-surface font-sans">
        <div className="flex items-center gap-3 p-4 pb-2">
          <div className="grid size-12 place-items-center rounded-full bg-ink text-lg font-bold text-paper">{platform === "facebook" ? "P" : "Y"}</div>
          <div>
            <p className="text-sm font-semibold text-ink">{platform === "facebook" ? "Your Page" : "You"}</p>
            <p className="text-xs text-ink-3">Now</p>
          </div>
        </div>
        <p className="whitespace-pre-wrap break-words px-4 pb-3 text-sm leading-relaxed text-ink">
          {short ? text.slice(0, cut) : text}
          {short && (
            <button type="button" onClick={() => setExpanded(true)} className="text-ink-3 hover:text-signal">
              …see more
            </button>
          )}
        </p>
        {imageUrl && <img src={imageUrl} alt="Post image preview" className="max-h-80 w-full object-cover" />}
        <div className="flex justify-around border-t border-line px-2 py-1.5 text-xs font-medium text-ink-3">
          {FEED_ACTIONS[platform].map(([I, label]) => (
            <span key={label} className="flex items-center gap-1.5 px-2 py-2">
              <I className="size-4" aria-hidden />
              {label}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

function InstagramPreview({ text, imageUrl }: { text: string; imageUrl?: string }) {
  return (
    <div className="flex-1 bg-surface-2 p-4">
      <div className="mx-auto max-w-[400px] overflow-hidden rounded-lg border border-line bg-surface">
        <div className="flex items-center gap-2.5 px-3 py-2.5">
          <div className="size-8 rounded-full bg-gradient-to-tr from-highlight to-contradicted p-[2px]">
            <div className="size-full rounded-full bg-surface" />
          </div>
          <p className="text-sm font-semibold text-ink">your_account</p>
        </div>
        <div className="grid aspect-square place-items-center bg-surface-2 text-ink-3">
          {imageUrl ? (
            <img src={imageUrl} alt="Post image preview" className="size-full object-cover" />
          ) : (
            <span className="flex flex-col items-center gap-2 text-sm">
              <ImageIcon className="size-8" aria-hidden />
              Add an image link below
            </span>
          )}
        </div>
        <div className="flex gap-4 px-3 pt-3 text-ink">
          <Heart className="size-6" aria-hidden />
          <MessageCircle className="size-6" aria-hidden />
          <Send className="size-6" aria-hidden />
        </div>
        <p className="whitespace-pre-wrap break-words px-3 pb-4 pt-2 text-sm leading-relaxed text-ink">
          <span className="font-semibold">your_account</span> {text}
        </p>
      </div>
    </div>
  );
}

function ImagePrompt({ prompt }: { prompt: string }) {
  if (!prompt) return null;
  return (
    <div className="mt-4 rounded-xl bg-surface-2 p-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm font-medium text-ink">Suggested image prompt</p>
        <CopyButton text={prompt} />
      </div>
      <p className="mt-1.5 text-sm leading-relaxed text-ink-2">{prompt}</p>
    </div>
  );
}

// ---------------------------------------------------------------- after the decision

function approvedTexts(run: RunSnapshot): Texts {
  const s = run.state;
  const a = s.approval;
  const drafts: Partial<SocialDrafts> = s.drafts ?? {};
  const fromDrafts = textsFrom(drafts, drafts.linkedin_post ?? "");
  if (a && (a.status === "approved" || a.status === "finished")) {
    const fromApproval = textsFrom(a, "");
    return Object.fromEntries(PLATFORMS.map((p) => [p, fromApproval[p] || fromDrafts[p]])) as Texts;
  }
  return fromDrafts;
}

function ReadOnlyDrafts({ run }: { run: RunSnapshot }) {
  const s = run.state;
  const a = s.approval;
  const texts = approvedTexts(run);
  const busy = run.status === "running";
  const posted = (s.publish_results ?? []).filter(isPosted).map((r) => r.platform);
  return (
    <>
      <p className="text-ink-2">
        {busy
          ? s.approval?.status === "approved"
            ? "Publishing…"
            : "The writer is working on a new draft…"
          : a?.status === "approved" || a?.status === "finished"
            ? posted.length
              ? `You posted draft ${s.revision} to ${joinNames(posted)}.`
              : `You approved draft ${s.revision}, but nothing was posted.`
            : a?.status === "cancelled"
              ? "You cancelled this run, so nothing was posted."
              : `Draft ${s.revision ?? 1}`}
      </p>
      <div className={clsx("grid gap-5 xl:grid-cols-2", busy && "opacity-50")}>
        {PLATFORMS.map((p) => (
          <section key={p} className="rounded-2xl border border-line bg-surface">
            <h3 className="flex items-center gap-2.5 border-b border-line px-5 py-3.5 font-semibold text-ink">
              <PlatformLogo platform={p} />
              {TITLE[p]}
            </h3>
            <p className="prose-read max-w-none whitespace-pre-wrap px-5 py-4 text-[0.95rem] text-ink">{texts[p]}</p>
          </section>
        ))}
      </div>
    </>
  );
}

function PublishResults({ results, texts }: { results: PublishResult[]; texts: Texts }) {
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      {results.map((r) => (
        <li
          key={r.platform}
          className={clsx(
            "rounded-2xl border p-5",
            isPosted(r) ? "border-verified/40 bg-verified-mark/40" : r.status === "failed" ? "border-contradicted/40 bg-contradicted-mark/40" : "border-line bg-surface",
          )}
        >
          <p className="flex items-center gap-2 font-semibold text-ink">
            <PlatformLogo platform={r.platform} />
            {NAME[r.platform]}:{" "}
            {
              {
                published: "Published",
                dry_run: "Saved (dry run)",
                manual: "Ready to paste on Contra",
                failed: "Couldn't publish",
                skipped: "Skipped",
              }[r.status]
            }
          </p>
          <p className="mt-1 break-words text-sm text-ink-2">{r.detail}</p>
          <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
            {r.status === "manual" && <CopyButton text={texts[r.platform]} label="Copy post" />}
            {r.url && <ResultLink result={r} />}
          </div>
          {r.status === "dry_run" && (
            <p className="mt-3 inline-flex items-center gap-1.5 text-xs text-ink-3">
              <FileText className="size-3.5" aria-hidden />
              Set PUBLISH_MODE=live in backend/.env to post for real
            </p>
          )}
        </li>
      ))}
    </ul>
  );
}
