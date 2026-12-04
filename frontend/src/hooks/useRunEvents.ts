import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { RunEvent } from "../api/types";

/**
 * Subscribes to the run's Server-Sent Events stream. Each event is added to
 * the activity log, and the run snapshot is refetched (throttled) so the
 * pipeline, report and drafts update live.
 */
export function useRunEvents(runId: string) {
  const qc = useQueryClient();
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const pending = useRef<number | null>(null);

  useEffect(() => {
    setEvents([]);
    const source = new EventSource(api.eventsUrl(runId));

    const refresh = (alsoList: boolean) => {
      if (alsoList) qc.invalidateQueries({ queryKey: ["runs"] });
      if (pending.current !== null) return;
      pending.current = window.setTimeout(() => {
        pending.current = null;
        qc.invalidateQueries({ queryKey: ["run", runId] });
      }, 250);
    };

    source.onopen = () => setConnected(true);
    source.onerror = () => setConnected(false);
    source.onmessage = (msg) => {
      const event = JSON.parse(msg.data) as RunEvent;
      setEvents((prev) => (prev.some((e) => e.seq === event.seq) ? prev : [...prev, event]));
      if (event.type !== "progress") refresh(event.type === "status");
    };

    return () => {
      source.close();
      if (pending.current !== null) window.clearTimeout(pending.current);
      pending.current = null;
    };
  }, [runId, qc]);

  return { events, connected };
}
