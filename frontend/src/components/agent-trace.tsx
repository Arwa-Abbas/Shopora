"use client";

import { useChatStore, type TraceEvent } from "@/components/chat-store";

/** Human-readable label for one trace event, built only from what the backend sent. */
function describe(event: TraceEvent): string {
  const data = event.data ?? {};
  const text = (key: string) => (typeof data[key] === "string" ? (data[key] as string) : null);
  const count = (key: string) => (typeof data[key] === "number" ? (data[key] as number) : null);

  switch (event.event_type) {
    case "run_started":
      return "Run started";
    case "router_decision":
      return `Routed to ${text("route") ?? "a handler"}`;
    case "node_started":
      return `${event.node} started`;
    case "node_completed":
      return event.message ?? `${event.node} finished`;
    case "tool_called":
      return `Called ${text("tool") ?? "a tool"}`;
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
      return "Run complete";
    default:
      return event.event_type.replace(/_/g, " ");
  }
}

export function AgentTrace() {
  const { trace, sending, degraded } = useChatStore();

  if (sending && trace.length === 0) {
    return (
      <div className="trace-stream" aria-live="polite">
        <article className="trace-event pending">
          <span className="trace-dot" />
          <div>
            <strong>Working…</strong>
            <span className="trace-meta">Routing your request</span>
          </div>
        </article>
      </div>
    );
  }

  if (trace.length === 0) {
    return (
      <div className="trace-empty">
        <div className="trace-empty-symbol">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="4" y="4" width="16" height="16" rx="3" />
            <path d="M8 9h8M8 13h5M8 17h3" />
          </svg>
        </div>
        <h3>Ready when you are</h3>
        <p>Research steps, tool calls, and routing decisions will appear here as Shopora works.</p>
      </div>
    );
  }

  return (
    <div className="trace-stream" aria-live="polite">
      {degraded.length > 0 && (
        <p className="trace-degraded">
          Ran in degraded mode: {degraded.join(", ").replace(/_/g, " ")}
        </p>
      )}
      {trace.map((event, index) => (
        <article className={`trace-event ${event.status}`} key={`${event.timestamp}-${index}`}>
          <span className="trace-dot" />
          <div>
            <strong>{describe(event)}</strong>
            <span className="trace-meta">
              {event.agent}
              {event.duration_ms != null && ` · ${Math.round(event.duration_ms)} ms`}
            </span>
            {event.status !== "ok" && event.message && <p>{event.message}</p>}
          </div>
        </article>
      ))}
    </div>
  );
}
