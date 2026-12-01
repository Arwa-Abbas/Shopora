"use client";

import { useChatStore, type TraceEvent } from "@/components/chat-store";

/** Friendly names for the tools an agent may call. */
const toolLabels: Record<string, string> = {
  search_catalog: "catalog search",
  fetch_product: "product lookup",
  get_product_reviews: "review lookup",
  get_rating_summary: "rating summary",
  search_web: "live web search",
  cart_request_parsed: "cart request reading",
};

/** Human-readable label for one trace event, built only from what the backend sent. */
export function describeTraceEvent(event: TraceEvent): string {
  const data = event.data ?? {};
  const text = (key: string) => (typeof data[key] === "string" ? (data[key] as string) : null);
  const count = (key: string) => (typeof data[key] === "number" ? (data[key] as number) : null);
  const list = (key: string) => (Array.isArray(data[key]) ? (data[key] as unknown[]) : null);
  const tool = () => {
    const name = text("tool");
    return name ? (toolLabels[name] ?? name) : null;
  };

  switch (event.event_type) {
    case "run_started":
      return "Shopora started thinking";
    case "router_decision": {
      const route = text("route") ?? "a handler";
      const source = text("source");
      const how =
        source === "llm"
          ? " (model)"
          : source === "llm_repaired"
            ? " (model output repaired)"
            : source === "rules"
              ? " (deterministic rules)"
              : source === "ask_source"
                ? " (asked catalog or web)"
                : source === "cart_followup"
                  ? " (answer to a cart question)"
                  : "";
      return `Routed to ${route}${how}`;
    }

    case "node_started":
      return `${event.agent} started`;
    case "node_completed":
      return `${event.agent} finished`;
    case "tool_called": {
      const products = list("products");
      if (products) {
        return `Reading reviews for ${products.length} product${products.length === 1 ? "" : "s"}`;
      }
      const query = text("query");
      return query
        ? `Calling ${tool() ?? "a tool"} for “${query}”`
        : `Calling ${tool() ?? "a tool"}`;
    }
    case "tool_succeeded": {
      const returned = count("returned");
      const total = count("total_matches");
      if (returned != null && total != null) return `Found ${returned} of ${total} matches`;
      const reviewsRead = count("reviews_read");
      const analyzed = count("products_analyzed");
      if (reviewsRead != null && analyzed != null) {
        return `Read ${reviewsRead} reviews across ${analyzed} product${analyzed === 1 ? "" : "s"}`;
      }
      return `${tool() ?? "Tool"} succeeded`;
    }
    case "tool_failed":
      return `${tool() ?? "Tool"} failed`;
    case "budget_assessed": {
      const within = count("eligible") ?? 0;
      const over = count("over_budget") ?? 0;
      const unknown = count("price_unknown") ?? 0;
      const ceiling = count("max_price");
      const parts = [`${within} within budget`];
      if (over) parts.push(`${over} over`);
      if (unknown) parts.push(`${unknown} unpriced`);
      const money = new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
        maximumFractionDigits: ceiling != null && Number.isInteger(ceiling) ? 0 : 2,
      });
      return ceiling != null
        ? `Checked budget ${money.format(ceiling)}: ${parts.join(", ")}`
        : `Checked prices: ${parts.join(", ")}`;
    }
    case "recommendation_ranked": {
      const ranked = count("ranked") ?? 0;
      const excluded = count("excluded") ?? 0;
      const base = `Ranked ${ranked} pick${ranked === 1 ? "" : "s"}`;
      return excluded ? `${base}, ruled out ${excluded}` : base;
    }
    case "llm_called":
      return `Asked ${text("model") ?? "the model"}`;
    case "llm_succeeded":
      return event.status === "degraded" ? "Model output repaired" : "Model responded";
    case "llm_failed": {
      const fallback = text("fallback");
      return fallback ? `Model call failed, used ${fallback}` : "Model call failed";
    }
    case "run_completed": {
      const agents = list("agents");
      return agents ? `Answer ready · ${agents.length} agents ran` : "Answer ready";
    }
    default:
      return event.event_type.replace(/_/g, " ");
  }
}

export function traceSummary(trace: TraceEvent[]): { steps: number; totalMs: number } {
  return {
    steps: trace.length,
    totalMs: trace.reduce((total, event) => total + (event.duration_ms ?? 0), 0),
  };
}

/** The small grey line under each event: who did it, on what, how long. */
function traceMeta(event: TraceEvent): string {
  const data = event.data ?? {};
  const toolName = typeof data.tool === "string" ? data.tool : null;
  const parts = [event.agent];
  if (event.node && event.node !== "graph") parts.push(event.node);
  if (toolName) parts.push(toolName);
  if (event.duration_ms != null) parts.push(`${Math.round(event.duration_ms)} ms`);
  return parts.join(" · ");
}

/** The agents this turn actually activated, in the order they first appear.
 *  Makes the Router's choice visible: a smalltalk turn shows two agents, a
 *  recommendation shows the full pipeline. */
function AgentChain({ trace }: { trace: TraceEvent[] }) {
  const seen: string[] = [];
  for (const event of trace) {
    if (event.agent && event.agent !== "ShoppingGraph" && !seen.includes(event.agent)) {
      seen.push(event.agent);
    }
  }
  if (seen.length === 0) return null;
  return <p className="trace-run-agents">{seen.join(" → ")}</p>;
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
      {runs.map(({ message, prompt }, runIndex) => <section className="trace-run" key={`${message.runId ?? "run"}-${runIndex}`}>
        <div className="trace-run-heading"><span>TURN {runIndex + 1}</span><strong title={prompt}>{prompt}</strong><small>{message.route ?? "assistant"}</small><AgentChain trace={message.trace ?? []} /></div>
        {message.degraded && message.degraded.length > 0 && <p className="trace-degraded">Fallback: {message.degraded.join(", ").replace(/_/g, " ")}</p>}
        {message.trace?.map((event, index) => <article className={`trace-event ${event.status}`} key={`${event.timestamp}-${index}`}>
          <span className="trace-dot" /><div><strong>{describeTraceEvent(event)}</strong><span className="trace-meta">{traceMeta(event)}</span>{event.status !== "ok" && event.message && <p>{event.message}</p>}</div>
        </article>)}
      </section>)}
      {isPendingHere && <article className="trace-event pending"><span className="trace-dot" /><div><strong>Shopora is thinking…</strong><span className="trace-meta">This turn’s trace will appear when the run completes.</span></div></article>}
    </div>
  );
}
