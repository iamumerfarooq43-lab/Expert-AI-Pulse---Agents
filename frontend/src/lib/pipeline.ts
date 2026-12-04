import type { RunSnapshot } from "../api/types";

export type StepState = "waiting" | "active" | "done" | "failed" | "skipped" | "attention";

export interface Lane {
  question: string;
  state: StepState;
  facts: number;
}

export interface Step {
  id: "planner" | "researcher" | "compiler" | "fact_checker" | "social" | "approval" | "publisher";
  label: string;
  role: string;
  state: StepState;
  note?: string;
}

/** Works out each agent's state from the checkpointed run state. */
export function derivePipeline(run: RunSnapshot): { steps: Step[]; lanes: Lane[] } {
  const s = run.state;
  const running = run.status === "running";
  const failed = run.status === "failed";

  const done = {
    planner: !!s.questions?.length,
    researcher: !!s.report,
    compiler: !!s.report,
    fact_checker: !!s.verified_report,
    social: !!s.drafts,
    approval: s.approval?.status === "approved" || (s.approval?.status === "finished" && !!s.publish_results?.length),
    publisher: !!s.publish_results?.length,
  };

  // Re-research after a failed fact check: researchers and compiler run again.
  const retrying = running && !!s.retry_questions?.length;
  if (retrying) {
    done.researcher = false;
    done.compiler = false;
    done.fact_checker = false;
  }

  const order = ["planner", "researcher", "compiler", "fact_checker", "social", "approval", "publisher"] as const;
  const firstOpen = order.find((id) => !done[id]);

  const stateOf = (id: (typeof order)[number]): StepState => {
    // Posting one platform at a time comes back to your review: it needs you again.
    if (id === "approval" && run.status === "awaiting_approval") return "attention";
    if (done[id]) return "done";
    if (id === firstOpen) {
      if (running) return "active";
      if (failed) return "failed";
    }
    if (["cancelled", "no_results", "completed", "failed"].includes(run.status)) return "skipped";
    return "waiting";
  };

  // Every claim checked so far, including ones dropped in a re-check round
  // (same numbers as the Fact-check tab).
  const checks = Object.values(s.fact_checks ?? {});
  const verified = checks.filter((c) => c.verdict === "verified").length;

  const steps: Step[] = [
    { id: "planner", label: "Planner", role: "Splits the topic", state: stateOf("planner"), note: s.questions ? `${s.questions.length} questions` : undefined },
    { id: "researcher", label: "Researchers", role: "Search in parallel", state: stateOf("researcher"), note: s.facts ? `${s.facts.length} facts` : undefined },
    { id: "compiler", label: "Compiler", role: "Merges the facts", state: stateOf("compiler"), note: s.report ? `${s.report.key_points.length} key points` : undefined },
    {
      id: "fact_checker",
      label: "Fact-checker",
      role: "Checks each claim",
      state: stateOf("fact_checker"),
      note: checks.length
        ? `${verified}/${checks.length} verified${s.retry_count ? `, ${s.retry_count} re-check${s.retry_count > 1 ? "s" : ""}` : ""}`
        : undefined,
    },
    { id: "social", label: "Writer", role: "Drafts the posts", state: stateOf("social"), note: s.revision ? `Draft ${s.revision}` : undefined },
    { id: "approval", label: "Your review", role: "Approve or edit", state: stateOf("approval"), note: run.status === "awaiting_approval" ? "Waiting for you" : done.approval ? "Approved" : undefined },
    { id: "publisher", label: "Publisher", role: "Posts for you", state: stateOf("publisher"), note: s.publish_results?.map((r) => r.platform).join(", ") || undefined },
  ];

  const researcherState = steps[1].state;
  // Errors read "Researcher failed on '<question>': <error>"; the error text has quotes too.
  const failedOn = (q: string) =>
    (s.errors ?? []).some((e) => e.startsWith(`Researcher failed on '${q}'`) || e.startsWith(`Researcher failed on "${q}"`));
  const lanes: Lane[] = (s.questions ?? []).map((q) => {
    const facts = (s.facts ?? []).filter((f) => f.question === q).length;
    let state: StepState = researcherState === "done" ? "done" : researcherState;
    if (researcherState === "active" && facts > 0 && !retrying) state = "done";
    if (failedOn(q) && facts === 0) state = "failed";
    return { question: q, state, facts };
  });

  return { steps, lanes };
}
