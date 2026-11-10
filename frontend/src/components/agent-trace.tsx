"use client";

import { useChatStore, type TraceEvent } from "@/components/chat-store";

/** Human-readable label for one trace event, built only from what the backend sent. */
export function describeTraceEvent(event: TraceEvent): string {
  const data = event.data ?? {};
  const text = (key: string) => (typeof data[key] === "string" ? (data[key] as string) : null);
  const count = (key: string) => (typeof data[key] === "number" ? (data[key] as number) : null);

  switch (event.event_type) {
    case "run_started":
      return "Shopora started thinking";
    case "router_decision":
      return `Routed to ${text("route") ?? "a handler"}`;
    case "node_started":
      return `${event.agent} started`;
    case "node_completed":
      return `${event.agent} finished`;
    case "tool_called":
      return `Calling ${text("tool") ?? "a tool"}`;
    case "tool_succeeded": {
      const returned = count("returned");
      const total = count("total_matches");
      if (returned != null && total != null) return `Returned ${returned} of ${total} matches`;
      return `${text("tool") ?? "Tool"} succeeded`;
    }
    case "tool_failed":
      return `${text("tool") ?? "Tool"} failed`;
    case "llm_called":
      return `Asked ${text("model") ?? "the model"}`;
    case "llm_succeeded":
      return event.status === "degraded" ? "Model output repaired" : "Model responded";
    case "llm_failed":
      return "Model unavailable, used fallback";
    case "run_completed":
      return "Answer ready";
    default:
      return event.event_type.replace(/_/g, " ");
  }
}

export function AgentTrace() {
  const { messages, sending, pendingId, activeId } = useChatStore();
  const runs = messages.flatMap((message, index) => message.role === "assistant" && message.trace?.length
    ? [{ message, prompt: [...messages.slice(0, index)].reverse().find((entry) => entry.role === "user")?.text ?? "Shopping request" }]
    : []);
  const isPendingHere = sending && pendingId === activeId;

  if (runs.length === 0 && isPendingHere) {
    return (
      <div className="trace-stream" aria-live="polite">
        <article className="trace-event pending">
          <span className="trace-dot" />
          <div>
            <strong>Shopora is thinking…</strong>
            <span className="trace-meta">Waiting for the agent workflow</span>
          </div>
        </article>
      </div>
    );
  }

  if (runs.length === 0) {
    return (
      <div className="trace-empty">
        <div className="trace-empty-symbol">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="4" y="4" width="16" height="16" rx="3" />
            <path d="M8 9h8M8 13h5M8 17h3" />
          </svg>
        </div>
        <h3>Ready when you are</h3>
        <p>Each prompt’s agent and tool trace will stay with this conversation.</p>
      </div>
    );
  }

  return (
    <div className="trace-stream" aria-live="polite">
      {runs.map(({ message, prompt }, runIndex) => <section className="trace-run" key={message.runId ?? runIndex}>
        <div className="trace-run-heading"><span>TURN {runIndex + 1}</span><strong title={prompt}>{prompt}</strong><small>{message.route ?? "assistant"}</small></div>
        {message.degraded && message.degraded.length > 0 && <p className="trace-degraded">Fallback: {message.degraded.join(", ").replace(/_/g, " ")}</p>}
        {message.trace?.map((event, index) => <article className={`trace-event ${event.status}`} key={`${event.timestamp}-${index}`}>
          <span className="trace-dot" /><div><strong>{describeTraceEvent(event)}</strong><span className="trace-meta">{event.agent}{event.duration_ms != null && ` · ${Math.round(event.duration_ms)} ms`}</span>{event.status !== "ok" && event.message && <p>{event.message}</p>}</div>
        </article>)}
      </section>)}
      {isPendingHere && <article className="trace-event pending"><span className="trace-dot" /><div><strong>Shopora is thinking…</strong><span className="trace-meta">This turn’s trace will appear when the run completes.</span></div></article>}
    </div>
  );
}
