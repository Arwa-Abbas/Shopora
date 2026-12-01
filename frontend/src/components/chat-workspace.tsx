"use client";

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import {
  useChatStore,
  type BudgetAssessment,
  type ChatCandidate,
  type ChatMessage,
  type Choice,
  type Comparison,
  type WebResult,
  type PendingApproval,
  type ApprovalResolution,
  type Recommendation,
  type ReviewAnalysis,
} from "@/components/chat-store";
import { describeTraceEvent, traceSummary } from "@/components/agent-trace";
import { ProductThumb } from "@/components/product-thumb";
import { RichText } from "@/components/rich-text";
import { SaveButton } from "@/components/save-button";
import { describePreview } from "@/components/cart-approval";
import { formatWhen } from "@/lib/format";

const prompts = [
  { eyebrow: "STYLE", title: "Build an outfit", detail: "Find pieces for an occasion or an everyday look", prompt: "Show me comfortable everyday sneakers" },
  { eyebrow: "BUDGET", title: "Shop smarter", detail: "Discover the best options within your price range", prompt: "Find summer dresses under $40 with good reviews" },
  { eyebrow: "ADVICE", title: "Let Shopora choose", detail: "Get a ranked shortlist weighed on reviews, budget and fit", prompt: "Which running shoes should I buy under $60?" },
];

const routeLabels: Record<string, string> = {
  search: "Catalog search",
  recommend: "Ranked recommendation",
  compare: "Comparison",
  cart: "Cart",
  web: "Live web search",
  ask_source: "Choose a source",
  clarify: "Needs detail",
  remember: "Memory",
  smalltalk: "Assistant",
};

function formatPrice(value: number | null) {
  return value == null
    ? "Price not recorded"
    : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
}

function WebResults({ results }: { results: WebResult[] }) {
  if (results.length === 0) return null;
  return (
    <div className="chat-results web">
      <span className="chat-results-label">
        {results.length} live {results.length === 1 ? "result" : "results"} from the web
      </span>
      <div className="chat-result-grid">
        {results.map((item) => (
          <a
            className="chat-result web-card"
            key={item.url}
            href={item.url}
            target="_blank"
            rel="noopener noreferrer nofollow"
            title={`Open ${item.store}`}
          >
            <div
              className="chat-result-image"
              style={item.image_url ? { backgroundImage: `url("${item.image_url.replaceAll('"', "%22")}")` } : undefined}
              role="img"
              aria-label={item.title}
            >
              {!item.image_url && <span>No image</span>}
            </div>
            <div className="chat-result-body">
              <strong title={item.title}>{item.title}</strong>
              <span className="chat-result-store">{item.store}</span>
              <div className="chat-result-meta">
                <span className={item.price == null ? "chat-result-price unknown" : "chat-result-price"}>
                  {item.price == null ? "See price on site" : formatPrice(item.price)}
                </span>
                <span className="web-visit">Visit site ↗</span>
              </div>
              <div className="web-chips">
                <span className="rec-chip">
                  {item.rating == null
                    ? "No rating found"
                    : `★ ${item.rating.toFixed(1)}${item.rating_number ? ` (${item.rating_number.toLocaleString()})` : ""}`}
                </span>
                {item.remaining_budget != null && <span className="rec-chip good">{formatPrice(item.remaining_budget)} under budget</span>}
                {item.price == null && <span className="rec-chip">Price not shown</span>}
              </div>
            </div>
          </a>
        ))}
      </div>
      <p className="chat-results-note">Live results from other websites. Prices come from search snippets; confirm on the store&apos;s page.</p>
    </div>
  );
}

function ComparisonTable({ comparison }: { comparison: Comparison }) {
  if (comparison.status !== "ok" || comparison.products.length < 2) return null;
  return (
    <div className="compare-card" role="table" aria-label="Product comparison">
      <div className="compare-row compare-head" role="row" style={{ gridTemplateColumns: `140px repeat(${comparison.products.length}, minmax(140px, 1fr))` }}>
        <span role="columnheader" />
        {comparison.products.map((product) => (
          <span role="columnheader" key={product.parent_asin ?? product.title} className="compare-product">
            <ProductThumb url={product.image_url} title={product.title} className="compare-thumb" />
            <strong>{product.title}</strong>
          </span>
        ))}
      </div>
      {comparison.rows.map((row) => (
        <div className="compare-row" role="row" key={row.label} style={{ gridTemplateColumns: `140px repeat(${comparison.products.length}, minmax(140px, 1fr))` }}>
          <span role="rowheader" className="compare-label">{row.label}</span>
          {row.values.map((value, index) => (
            <span role="cell" key={index} className={row.best === index ? "compare-best" : undefined}>
              {value}
              {row.best === index && <em className="compare-chip">Best</em>}
            </span>
          ))}
        </div>
      ))}
    </div>
  );
}

function ChoiceButtons({ choices }: { choices: Choice[] }) {
  const { sendMessage, sending } = useChatStore();
  return (
    <div className="choice-row" role="group" aria-label="Where to search">
      {choices.map((choice) => (
        <button key={choice.label} className="btn btn-primary" disabled={sending} onClick={() => sendMessage(choice.message)}>
          {choice.label}
        </button>
      ))}
    </div>
  );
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
            {item.image_url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img className="chat-result-image" src={item.image_url} alt={item.title} />
            ) : (
              <div className="chat-result-image" role="img" aria-label={item.title}>
                <span>No image</span>
              </div>
            )}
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
              <SaveButton asin={item.parent_asin} />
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

/** Human wording for the score components, in the order they are weighted. */
const componentLabels: Array<[string, string]> = [
  ["relevance", "Relevance"],
  ["review_quality", "Review quality"],
  ["affordability", "Affordability"],
  ["preference_match", "Preference fit"],
];

const labelCopy: Record<string, string> = {
  within_budget: "Within budget",
  price_unknown: "Price not recorded",
  no_review_evidence: "No review evidence",
  low_review_confidence: "Few reviews",
};

const exclusionCopy: Record<string, string> = {
  over_budget: "Over budget",
  below_minimum: "Below your minimum price",
  price_unknown_with_budget: "Price unknown, cannot confirm budget",
  below_min_rating: "Rated below your minimum",
};

const aspectCopy: Record<string, string> = {
  sizing: "sizing and fit",
  quality: "quality",
  durability: "durability",
  comfort: "comfort",
  value: "value",
  appearance: "look",
  accuracy: "matching the description",
  shipping: "shipping",
};

function percent(value: number) {
  return `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`;
}

function aspectList(items: Array<{ aspect: string }>) {
  return items.map((item) => aspectCopy[item.aspect] ?? item.aspect).join(", ");
}

/** Why this product ranked where it did, straight from the computed score. */
function ScoreBreakdown({ components }: { components: Record<string, number> }) {
  const present = componentLabels.filter(([key]) => components[key] != null);
  if (present.length === 0) return null;
  return (
    <dl className="rec-score">
      {present.map(([key, label]) => (
        <div className="rec-score-row" key={key}>
          <dt>{label}</dt>
          <dd>
            <span className="rec-score-bar" aria-hidden="true">
              <span style={{ width: percent(components[key]) }} />
            </span>
            <small>{percent(components[key])}</small>
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** What reviewers actually said, with the sample it came from. */
function ReviewSummary({ analysis }: { analysis: ReviewAnalysis }) {
  const sample =
    analysis.total_reviews > analysis.sampled_reviews
      ? `${analysis.sampled_reviews} of ${analysis.total_reviews.toLocaleString()} reviews`
      : `${analysis.sampled_reviews} ${analysis.sampled_reviews === 1 ? "review" : "reviews"}`;

  return (
    <div className="rec-reviews">
      <span className="rec-reviews-head">
        Reviews: {percent(analysis.quality_score)} quality score
        <small>
          read across {sample} · confidence {percent(analysis.confidence)}
        </small>
      </span>
      {analysis.aggregate_rating != null && analysis.bayesian_rating != null && (
        <p className="rec-reviews-rating">
          Catalog average ★ {analysis.aggregate_rating.toFixed(1)}; weighted for how many
          ratings back it, ★ {analysis.bayesian_rating.toFixed(2)}.
        </p>
      )}
      {analysis.pros.length > 0 && (
        <p className="rec-reviews-pro">Reviewers praise {aspectList(analysis.pros)}.</p>
      )}
      {analysis.cons.length > 0 && (
        <p className="rec-reviews-con">Reviewers raise concerns about {aspectList(analysis.cons)}.</p>
      )}
      {analysis.caveats.length > 0 && (
        <ul className="rec-caveats">
          {analysis.caveats.map((caveat) => (
            <li key={caveat}>{caveat}</li>
          ))}
        </ul>
      )}
      {analysis.sampled_reviews === 0 && (
        <p className="rec-reviews-con">No review text is available for this product.</p>
      )}
    </div>
  );
}

function BudgetBreakdown({ budget }: { budget: BudgetAssessment }) {
  const hasCeiling = budget.max_price != null;
  return (
    <div className="rec-budget">
      <span className="rec-budget-head">
        {hasCeiling ? `Budget ${formatPrice(budget.max_price)}` : "No budget set"}
      </span>
      <ul>
        <li>
          <strong>{budget.eligible_count}</strong> within budget
        </li>
        {budget.over_budget_count > 0 && (
          <li>
            <strong>{budget.over_budget_count}</strong> over budget
          </li>
        )}
        {budget.price_unknown_count > 0 && (
          <li>
            <strong>{budget.price_unknown_count}</strong> with no recorded price
          </li>
        )}
        {budget.cheapest_price != null && (
          <li>
            cheapest <strong>{formatPrice(budget.cheapest_price)}</strong>
            {budget.median_price != null && <> · median {formatPrice(budget.median_price)}</>}
          </li>
        )}
      </ul>
    </div>
  );
}

/** The ranked shortlist: order, the score behind it, and what was ruled out. */
function RecommendationResults({
  candidates,
  recommendation,
  budget,
  reviews,
}: {
  candidates: ChatCandidate[];
  recommendation: Recommendation;
  budget?: BudgetAssessment | null;
  reviews?: Record<string, ReviewAnalysis>;
}) {
  return (
    <div className="chat-results rec">
      <span className="chat-results-label">
        {candidates.length > 0
          ? `Ranked shortlist · ${candidates.length} ${candidates.length === 1 ? "pick" : "picks"}`
          : "No pick satisfied every requirement"}
        {recommendation.sort_method && <small> {recommendation.sort_method}</small>}
      </span>

      {budget && <BudgetBreakdown budget={budget} />}

      <ol className="rec-list">
        {candidates.map((item, index) => {
          const analysis = reviews?.[item.parent_asin];
          const money = budget?.candidates?.[item.parent_asin];
          return (
            <li className="rec-item" key={item.parent_asin}>
              <div className="rec-rank" aria-label={`Rank ${index + 1}`}>
                {index + 1}
              </div>
              <div className="rec-body">
                <strong title={item.title}>{item.title}</strong>
                <SaveButton asin={item.parent_asin} />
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
                  {money?.remaining_budget != null && (
                    <span className="rec-chip good">
                      {formatPrice(money.remaining_budget)} under budget
                    </span>
                  )}
                  {(item.labels ?? []).map((label) => (
                    <span className="rec-chip" key={label}>
                      {labelCopy[label] ?? label}
                    </span>
                  ))}
                </div>
                {item.score_components && <ScoreBreakdown components={item.score_components} />}
                {analysis && <ReviewSummary analysis={analysis} />}
                {(item.evidence_refs ?? []).length > 0 && (
                  <p className="rec-evidence">
                    Evidence: {(item.evidence_refs ?? []).length} cited review
                    {(item.evidence_refs ?? []).length === 1 ? "" : "s"}
                  </p>
                )}
              </div>
            </li>
          );
        })}
      </ol>

      {recommendation.excluded.length > 0 && (
        <details className="rec-excluded">
          <summary>
            Ruled out by your requirements <span>{recommendation.excluded.length}</span>
          </summary>
          <ul>
            {recommendation.excluded.map((entry) => (
              <li key={entry.parent_asin}>
                <strong>{entry.title ?? entry.parent_asin}</strong>
                <small>
                  {exclusionCopy[entry.reason] ?? entry.reason}
                  {entry.detail ? ` — ${entry.detail}` : ""}
                </small>
              </li>
            ))}
          </ul>
        </details>
      )}

      <p className="chat-results-note">
        {recommendation.data_freshness ||
          "Prices are historical values from the Amazon Reviews 2023 dataset, not live offers."}
      </p>
    </div>
  );
}

const resolutionCopy: Record<ApprovalResolution, string> = {
  approved: "Approved and applied",
  declined: "Declined, nothing changed",
  failed: "Could not be applied",
  lost: "No longer available, ask again",
};

/** The human-in-the-loop step: nothing touches the cart until Approve is pressed. */
function ApprovalCard({
  pending,
  resolution,
  live,
}: {
  pending: PendingApproval;
  resolution?: ApprovalResolution;
  live: boolean;
}) {
  const { decideApproval, sending } = useChatStore();
  const { preview } = pending;
  return (
    <div className={`approval-card${resolution ? " resolved" : ""}`} role="region" aria-label="Cart change awaiting approval">
      <span className="approval-kicker">{resolution ? resolutionCopy[resolution].toUpperCase() : "WAITING FOR YOUR APPROVAL"}</span>
      <strong className="approval-title">{describePreview({ ...preview, parent_asin: null, cart_item_count_after: 0 })}</strong>
      <p className="approval-detail">
        {preview.quantity_before} → {preview.quantity_after} in cart
        {preview.historical_price != null && <> · {formatPrice(preview.historical_price)} each (historical)</>}
        {preview.price_unknown && <> · price not recorded</>}
      </p>
      {!resolution && (
        <>
          <p className="approval-fine">Nothing changes until you approve. Expires {formatWhen(pending.expires_at)}. There is no checkout.</p>
          {live && (
            <div className="approval-actions">
              <button className="btn btn-primary" disabled={sending} onClick={() => decideApproval("approve")}>Approve</button>
              <button className="btn" disabled={sending} onClick={() => decideApproval("reject")}>Decline</button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Message({ message, live }: { message: ChatMessage; live: boolean }) {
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
        {isUser ? <p className="user-text">{message.text}</p> : <RichText text={message.text} />}
        {!isUser && live && message.choices && message.choices.length > 0 && <ChoiceButtons choices={message.choices} />}
        {!isUser && message.comparison && <ComparisonTable comparison={message.comparison} />}
        {!isUser && message.webResults && message.webResults.length > 0 && <WebResults results={message.webResults} />}
        {!isUser && message.pending && <ApprovalCard pending={message.pending} live={live} />}
        {!isUser && message.approval && <ApprovalCard pending={message.approval.pending} resolution={message.approval.resolution} live={false} />}
        {!isUser && message.trace && message.trace.length > 0 && <details className="chat-trace-details">
          <summary>
            <span>Agent trace</span>
            <small>{(() => {
              const summary = traceSummary(message.trace ?? []);
              return `${summary.steps} ${summary.steps === 1 ? "step" : "steps"} · ${Math.round(summary.totalMs)} ms`;
            })()}</small>
          </summary>
          <ol>{message.trace.map((event, index) => <li key={`${event.timestamp}-${index}`}><strong>{describeTraceEvent(event)}</strong><small>{event.agent}{event.duration_ms != null ? ` · ${Math.round(event.duration_ms)} ms` : ""}</small></li>)}</ol>
        </details>}
        {!isUser && message.route === "recommend" && message.recommendation ? (
          <RecommendationResults
            candidates={message.candidates ?? []}
            recommendation={message.recommendation}
            budget={message.budget}
            reviews={message.reviews}
          />
        ) : (
          !isUser && message.candidates && <ProductResults candidates={message.candidates} />
        )}
      </div>
    </article>
  );
}

export function ChatWorkspace() {
  const [draft, setDraft] = useState("");
  const { messages, sendMessage, sending, pendingId, activeId, error } = useChatStore();

  // Missions hand a ready-made request to the composer; read it once and clear it.
  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      try {
        const prefill = window.sessionStorage.getItem("shopora-prefill");
        if (prefill) {
          window.sessionStorage.removeItem("shopora-prefill");
          setDraft(prefill);
        }
      } catch {
        /* Optional convenience. */
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);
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
      {messages.length === 0 && (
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
      )}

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
              <Message message={message} live={index === messages.length - 1} key={`${message.runId ?? "m"}-${index}`} />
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
