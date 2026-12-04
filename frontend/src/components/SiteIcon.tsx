import clsx from "clsx";
import { Globe } from "lucide-react";
import { useState } from "react";
import type { Platform } from "../api/types";

/** A website's own small logo (its favicon), or a globe if it can't be loaded. */
export function SiteIcon({ domain, className = "size-4" }: { domain: string; className?: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <Globe className={clsx("shrink-0 text-ink-3", className)} aria-hidden />;
  return (
    <img
      src={`https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=64`}
      alt=""
      loading="lazy"
      onError={() => setFailed(true)}
      className={clsx("shrink-0 rounded", className)}
    />
  );
}

const PLATFORM_DOMAIN: Record<Platform, string> = {
  linkedin: "linkedin.com",
  facebook: "facebook.com",
  instagram: "instagram.com",
  contra: "contra.com",
};

/** The LinkedIn, Facebook, Instagram or Contra logo. */
export function PlatformLogo({ platform, className = "size-5" }: { platform: Platform; className?: string }) {
  return <SiteIcon domain={PLATFORM_DOMAIN[platform]} className={className} />;
}
