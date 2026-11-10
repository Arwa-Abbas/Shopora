"use client";

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { useChatStore, type ChatCandidate, type ChatMessage } from "@/components/chat-store";
import { describeTraceEvent } from "@/components/agent-trace";

const prompts = [
  { eyebrow: "STYLE", title: "Build an outfit", detail: "Find pieces for an occasion or an everyday look", prompt: "Show me comfortable everyday sneakers" },
  { eyebrow: "BUDGET", title: "Shop smarter", detail: "Discover the best options within your price range", prompt: "Find summer dresses under $40 with good reviews" },
  { eyebrow: "COMPARE", title: "Choose confidently", detail: "See the important differences between a few items", prompt: "Compare the first two" },
];

const routeLabels: Record<string, string> = {
  search: "Catalog search",
  compare: "Comparison",
  cart: "Cart",
  clarify: "Needs detail",
  smalltalk: "Assistant",
};

function formatPrice(value: number | null) {
  return value == null
    ? "Price not recorded"
    : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
}

function ProductResults({ candidates }: { candidates: ChatCandidate[] }) {
  if (candidates.length === 0) return null;
  return (
    <div className="chat-results">
      <span className="chat-results-label">
        {candidates.length} grounded {candidates.length === 1 ? "match" : "matches"} from the catalog
      </span>
      <div className="chat-result-grid">
        {candidates.map((item) => (
          <article className="chat-result" key={item.parent_asin}>
            <div
              className="chat-result-image"
              style={item.image_url ? { backgroundImage: `url(${item.image_url})` } : undefined}
              role="img"
              aria-label={item.title}
            >
              {!item.image_url && <span>No image</span>}
            </div>
            <div className="chat-result-body">
              <strong title={item.title}>{item.title}</strong>
              {item.store && <span className="chat-result-store">{item.store}</span>}
              <div className="chat-result-meta">
                <span className={item.price_unknown ? "chat-result-price unknown" : "chat-result-price"}>
                  {formatPrice(item.historical_price)}
                </span>
                <span className="chat-result-rating">
                  {item.average_rating == null
                    ? "Unrated"
                    : `★ ${item.average_rating.toFixed(1)}${
                        item.rating_number ? ` (${item.rating_number.toLocaleString()})` : ""
                      }`}
                </span>
              </div>
            </div>
          </article>
        ))}
      </div>
      <p className="chat-results-note">
        Prices are historical values from the Amazon Reviews 2023 dataset, not live offers or stock.
      </p>
    </div>
  );
}

function Message({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";
  return (
    <article className={`message ${message.role}${message.failed ? " failed" : ""}`}>
      <div className="message-avatar">{isUser ? "G" : "S"}</div>
      <div>
        <strong>
          {isUser ? "You" : "Shopora"}
          {!isUser && message.route && (
            <span className="chat-route-badge">{routeLabels[message.route] ?? message.route}</span>
          )}
        </strong>
        <p>{message.text}</p>
        {!isUser && message.trace && message.trace.length > 0 && <details className="chat-trace-details">
          <summary>View agent steps <span>{message.trace.length} events</span></summary>
          <ol>{message.trace.map((event, index) => <li key={`${event.timestamp}-${index}`}><strong>{describeTraceEvent(event)}</strong><small>{event.agent}{event.duration_ms != null ? ` · ${Math.round(event.duration_ms)} ms` : ""}</small></li>)}</ol>
        </details>}
        {!isUser && message.candidates && <ProductResults candidates={message.candidates} />}
      </div>
    </article>
  );
}

export function ChatWorkspace() {
  const [draft, setDraft] = useState("");
  const { messages, sendMessage, sending, pendingId, activeId, error } = useChatStore();
  const sendingHere = sending && pendingId === activeId;
  const scrollRef = useRef<HTMLDivElement>(null);

  // Keep the newest turn in view as the conversation grows.
  useEffect(() => {
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messages, sending]);

  function send(value: string) {
    const text = value.trim();
    if (!text || sending) return;
    sendMessage(text);
    setDraft("");
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    send(draft);
  }

  function keyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send(draft);
    }
  }

  return (
    <div className="conversation">
      <div className="conversation-heading">
        <div>
          <span className="section-overline">YOUR PERSONAL SHOPPING COPILOT</span>
          <h2>Find your next favorite, faster.</h2>
          <p>
            Tell Shopora what you need. We’ll help narrow the options around your style, budget,
            and priorities.
          </p>
        </div>
      </div>

      <div className="conversation-scroll" aria-live="polite" ref={scrollRef}>
        {messages.length === 0 ? (
          <div className="welcome-panel">
            <div className="welcome-icon">S</div>
            <h3>How can I help today?</h3>
            <p>Start with one of these ideas, or describe exactly what you’re looking for.</p>
            <div className="prompt-grid">
              {prompts.map((item) => (
                <button className="prompt-card" key={item.title} onClick={() => setDraft(item.prompt)}>
                  <span className="prompt-eyebrow">{item.eyebrow}</span>
                  <strong>{item.title}</strong>
                  <span>{item.detail}</span>
                  <span className="prompt-arrow" aria-hidden="true">→</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="message-list">
            {messages.map((message, index) => (
              <Message message={message} key={`${message.runId ?? "m"}-${index}`} />
            ))}
            {sendingHere && (
              <article className="message assistant">
                <div className="message-avatar">S</div>
                <div>
                  <strong>Shopora</strong>
                  <p className="chat-thinking">
                    <span className="chat-dot" />
                    <span className="chat-dot" />
                    <span className="chat-dot" />
                    <span className="chat-thinking-text">Shopora is thinking… The agent workflow is running.</span>
                  </p>
                </div>
              </article>
            )}
          </div>
        )}
      </div>

      <div className="composer-area">
        {error && (
          <p className="chat-error" role="alert">
            {error}
          </p>
        )}
        <form className="composer" onSubmit={submit}>
          <textarea
            aria-label="Message Shopora"
            placeholder="Describe what you’re shopping for..."
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={keyDown}
            rows={2}
            disabled={sending}
          />
          <div className="composer-footer">
            <span>Press Enter to send · Shift + Enter for a new line</span>
            <button type="submit" disabled={!draft.trim() || sending} aria-label="Send message">
              {sending ? "Working…" : "Send"} <span aria-hidden="true">→</span>
            </button>
          </div>
        </form>
        <p className="composer-note">
          Shopora can make mistakes. Check important product details before buying.
        </p>
      </div>
    </div>
  );
}
