import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { Menu, Moon, Plus, Settings, Sun, X } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { api } from "../api/client";
import { useTheme } from "../hooks/useTheme";
import { timeAgo } from "../lib/format";
import { StatusDot } from "./StatusBadge";

export function Layout() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[18rem_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-surface focus:px-4 focus:py-2">
        Skip to content
      </a>

      {/* Mobile top bar */}
      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-paper/90 px-4 py-3 backdrop-blur lg:hidden">
        <Brand />
        <button type="button" onClick={() => setOpen(true)} aria-label="Open menu" className="rounded-lg p-2 text-ink hover:bg-surface">
          <Menu className="size-5" />
        </button>
      </header>

      {open && <div className="fixed inset-0 z-40 bg-ink/30 lg:hidden" onClick={() => setOpen(false)} aria-hidden />}
      <aside
        className={clsx(
          "fixed inset-y-0 left-0 z-50 flex w-72 flex-col border-r border-line bg-paper transition-transform lg:sticky lg:top-0 lg:h-dvh lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex items-center justify-between px-5 pb-4 pt-5">
          <Brand />
          <button type="button" onClick={() => setOpen(false)} aria-label="Close menu" className="rounded-lg p-2 text-ink hover:bg-surface lg:hidden">
            <X className="size-5" />
          </button>
        </div>
        <div className="px-4">
          <NavLink
            to="/"
            end
            className="flex items-center justify-center gap-2 rounded-xl bg-ink px-4 py-2.5 font-semibold text-paper transition-opacity hover:opacity-90"
          >
            <Plus className="size-4" aria-hidden />
            New research
          </NavLink>
        </div>
        <RunHistory />
        <Footer />
      </aside>

      <main id="main" className="min-w-0">
        <Outlet />
      </main>
    </div>
  );
}

function Brand() {
  return (
    <NavLink to="/" className="flex items-center gap-2.5" aria-label="AI Pulse home">
      <img src="/favicon.svg" alt="" className="size-8" />
      <span className="text-lg font-bold tracking-tight text-ink">AI Pulse</span>
    </NavLink>
  );
}

function RunHistory() {
  const { data: runs, error } = useQuery({
    queryKey: ["runs"],
    queryFn: api.runs,
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "running") ? 4000 : 20000),
  });

  return (
    <nav aria-label="Past runs" className="mt-6 min-h-0 flex-1 overflow-y-auto px-3">
      <p className="px-2 pb-2 text-sm font-medium text-ink-3">Your runs</p>
      {error ? (
        <p className="px-2 text-sm text-contradicted">Backend not reachable</p>
      ) : !runs?.length ? (
        <p className="px-2 text-sm text-ink-3">Your research runs will be listed here.</p>
      ) : (
        <ul className="space-y-0.5">
          {runs.map((r) => (
            <li key={r.id}>
              <NavLink
                to={`/runs/${r.id}`}
                className={({ isActive }) =>
                  clsx("block rounded-lg px-2.5 py-2 transition-colors", isActive ? "bg-surface shadow-sm" : "hover:bg-surface/60")
                }
              >
                <span className="line-clamp-2 text-sm leading-snug text-ink">{r.topic}</span>
                <span className="mt-1 flex items-center gap-2 text-xs text-ink-3">
                  <StatusDot status={r.status} />
                  {r.status === "awaiting_approval" ? "Needs your review" : timeAgo(r.created_at)}
                </span>
              </NavLink>
            </li>
          ))}
        </ul>
      )}
    </nav>
  );
}

function Footer() {
  const { theme, toggle } = useTheme();
  return (
    <div className="flex items-center gap-1 border-t border-line px-3 py-3">
      <NavLink
        to="/settings"
        className={({ isActive }) =>
          clsx("flex flex-1 items-center gap-2 rounded-lg px-2.5 py-2 text-sm font-medium", isActive ? "bg-surface text-ink" : "text-ink-2 hover:text-ink")
        }
      >
        <Settings className="size-4" aria-hidden />
        Setup
      </NavLink>
      <button
        type="button"
        onClick={toggle}
        aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
        className="rounded-lg p-2 text-ink-2 hover:bg-surface hover:text-ink"
      >
        {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
      </button>
    </div>
  );
}
