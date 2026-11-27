"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

import { useAuth } from "@/components/auth-store";
import { useSaved } from "@/components/saved-store";
import { ApiError, apiBase, apiFetch } from "@/lib/api";

/** A cart change the assistant proposed and is waiting on the person to decide. */
export type PendingApproval = {
  action_id: string;
  preview: {
    action: string;
    title: string | null;
    quantity_before: number;
    quantity_after: number;
    historical_price: number | null;
    price_unknown?: boolean;
  };
  expires_at: string;
};

/** A product found on a live website; it links to the store, not to our catalog. */
export type WebResult = {
  title: string;
  url: string;
  store: string;
  image_url: string | null;
  price: number | null;
  rating?: number | null;
  rating_number?: number | null;
  snippet: string;
  labels?: string[];
  remaining_budget?: number | null;
};

/** A side-by-side comparison of products the shopper asked about. */
export type Comparison = {
  status: string;
  products: Array<{
    parent_asin: string | null;
    title: string;
    store?: string | null;
    image_url?: string | null;
    historical_price?: number | null;
    average_rating?: number | null;
  }>;
  rows: Array<{ label: string; values: string[]; best: number | null }>;
  winners?: Record<string, number>;
  notes?: string[];
};

/** A quick-reply button the assistant offers, e.g. "Search our catalog". */
export type Choice = { label: string; message: string };

export type ApprovalResolution = "approved" | "declined" | "failed" | "lost";

/** A grounded catalog candidate returned by the agent workflow. */
export type ChatCandidate = {
  parent_asin: string;
  title: string;
  store: string | null;
  main_category: string | null;
  historical_price: number | null;
  average_rating: number | null;
  rating_number: number | null;
  image_url: string | null;
  source: string | null;
  score: number;
  price_unknown: boolean;
  match_reasons: string[];
  /** Present on the recommend route: the components that produced the rank. */
  score_components?: Record<string, number>;
  labels?: string[];
  reasons?: string[];
  evidence_refs?: string[];
};

/** A candidate a hard constraint removed before ranking, and why. */
export type ExcludedCandidate = {
  parent_asin: string;
  title: string | null;
  reason: string;
  detail: string | null;
};

/** The ranking behind a recommend turn. */
export type Recommendation = {
  explanation: string;
  sort_method: string;
  weights: Record<string, number>;
  data_freshness: string;
  excluded: ExcludedCandidate[];
  notes: string[];
};

export type ReviewTheme = {
  aspect: string;
  mentions: number;
  sentiment: number;
  polarity: string;
  evidence_refs: string[];
};

/** Deterministic review intelligence for one product. */
export type ReviewAnalysis = {
  quality_score: number;
  confidence: number;
  aggregate_rating: number | null;
  sample_rating: number | null;
  bayesian_rating: number | null;
  helpful_weighted_rating: number | null;
  sentiment: number;
  verified_ratio: number;
  sampled_reviews: number;
  total_reviews: number;
  themes: ReviewTheme[];
  pros: Array<{ aspect: string; mentions: number; evidence_refs: string[] }>;
  cons: Array<{ aspect: string; mentions: number; evidence_refs: string[] }>;
  caveats: string[];
};

export type BudgetCandidate = {
  flag: string;
  price: number | null;
  remaining_budget: number | null;
  budget_gap: number | null;
  affordability: number;
};

/** Budget verdicts and value signals for the turn. */
export type BudgetAssessment = {
  currency: string;
  max_price: number | null;
  min_price: number | null;
  eligible_count: number;
  over_budget_count: number;
  price_unknown_count: number;
  cheapest_price: number | null;
  median_price: number | null;
  most_expensive_price: number | null;
  candidates: Record<string, BudgetCandidate>;
  notes: string[];
};

/** One agent trace event, rendered by the activity panel. */
export type TraceEvent = {
  run_id: string;
  node: string;
  agent: string;
  event_type: string;
  status: "ok" | "error" | "degraded" | "pending";
  timestamp: string;
  duration_ms: number | null;
  message: string | null;
  data: Record<string, unknown>;
};

export type ChatMessage = {
  role: "user" | "assistant";
  text: string;
  route?: string;
  runId?: string;
  candidates?: ChatCandidate[];
  trace?: TraceEvent[];
  degraded?: string[];
  recommendation?: Recommendation | null;
  budget?: BudgetAssessment | null;
  reviews?: Record<string, ReviewAnalysis>;
  failed?: boolean;
  webResults?: WebResult[];
  comparison?: Comparison | null;
  choices?: Choice[];
  /** A proposed cart change that still needs a decision. */
  pending?: PendingApproval | null;
  /** How a proposed change ended, once it did. */
  approval?: { pending: PendingApproval; resolution: ApprovalResolution } | null;
};

export type Conversation = {
  id: string;
  /** Server session id; also the agent checkpoint thread key. Null until the first reply. */
  sessionId: string | null;
  title: string;
  messages: ChatMessage[];
  updatedAt: number;
};

type ChatResponse = {
  session_id: string;
  run_id: string;
  route: string;
  reply: string;
  candidates: ChatCandidate[];
  candidate_total: number;
  recommendation: Recommendation | null;
  budget: BudgetAssessment | null;
  reviews: Record<string, ReviewAnalysis>;
  trace: TraceEvent[];
  degraded: string[];
  pending_approval: PendingApproval | null;
  web_results?: WebResult[];
  comparison?: Comparison | null;
  choices?: Choice[];
  approval_resolution: ApprovalResolution | null;
};

type ChatHistoryResponse = {
  messages: Array<{
    role: "user" | "assistant";
    content: string;
    run_id: string | null;
    route: string | null;
    candidates: ChatCandidate[];
    trace: TraceEvent[];
    recommendations: {
      recommendation?: Recommendation;
      budget?: BudgetAssessment;
      reviews?: Record<string, ReviewAnalysis>;
      pending_approval?: PendingApproval;
      web_results?: WebResult[];
      comparison?: Comparison;
      choices?: Choice[];
      approval?: PendingApproval & { resolution: ApprovalResolution };
    } | null;
  }>;
};

type ChatStore = {
  conversations: Conversation[];
  activeId: string | null;
  messages: ChatMessage[];
  sending: boolean;
  pendingId: string | null;
  error: string | null;
  trace: TraceEvent[];
  degraded: string[];
  newChat: () => void;
  selectChat: (id: string) => void;
  sendMessage: (text: string) => void;
  decideApproval: (decision: "approve" | "reject") => void;
};

const Context = createContext<ChatStore | null>(null);
const storageKey = "shopora-chat-history-v2";

function titleFor(text: string) {
  return text.length > 36 ? `${text.slice(0, 36)}…` : text;
}

function persistable(conversations: Conversation[]) {
  return conversations.map((item) => ({
    ...item,
    messages: item.messages.map(
      ({
        role,
        text,
        route,
        runId,
        candidates,
        trace,
        degraded,
        recommendation,
        budget,
        reviews,
        failed,
        pending,
        approval,
        webResults,
        choices,
      }) => ({
        role,
        text,
        route,
        runId,
        candidates,
        trace,
        degraded,
        recommendation,
        budget,
        reviews,
        failed,
        pending,
        approval,
        webResults,
        choices,
      }),
    ),
  }));
}

export function ChatStoreProvider({ children }: { children: ReactNode }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(true);
  const { ready: authReady, user } = useAuth();
  const { refresh: refreshSaved } = useSaved();
  const userId = user?.id ?? null;

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  // Each account (and the guest) has its own saved list, so nobody sees another person's chats.
  // The list is reloaded whenever the signed-in user changes.
  const owner = userId ?? "guest";
  const [loadedOwner, setLoadedOwner] = useState<string | null>(null);

  useEffect(() => {
    if (!authReady) return;
    const frame = window.requestAnimationFrame(() => {
      let saved: Conversation[] = [];
      try {
        const key = `${storageKey}:${owner}`;
        // The pre-accounts key held guest chats only.
        const raw = window.localStorage.getItem(key) ?? (owner === "guest" ? window.localStorage.getItem(storageKey) : null);
        const parsed = JSON.parse(raw ?? "[]") as Conversation[];
        if (Array.isArray(parsed)) saved = parsed;
      } catch {
        /* Ignore invalid local browser data. */
      }
      setConversations(saved);
      setActiveId(null);
      setError(null);
      setLoadedOwner(owner);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [authReady, owner]);

  const ready = loadedOwner === owner;
  useEffect(() => {
    if (ready) window.localStorage.setItem(`${storageKey}:${owner}`, JSON.stringify(persistable(conversations)));
  }, [conversations, ready, owner]);

  const newChat = useCallback(() => {
    setActiveId(null);
    setError(null);
  }, []);

  const selectChat = useCallback((id: string) => {
    setActiveId(id);
    setError(null);
    const conversation = conversations.find((item) => item.id === id);
    if (!conversation?.sessionId || !conversation.messages.some((item) => item.role === "assistant" && !item.trace?.length)) return;
    void apiFetch<ChatHistoryResponse>(`/api/chat/${conversation.sessionId}`).then((history) => {
      const stored: ChatMessage[] = history.messages.map((item) => ({
        role: item.role,
        text: item.content,
        runId: item.run_id ?? undefined,
        route: item.route ?? undefined,
        candidates: item.candidates ?? [],
        trace: item.trace ?? [],
        recommendation: item.recommendations?.recommendation ?? null,
        budget: item.recommendations?.budget ?? null,
        reviews: item.recommendations?.reviews ?? {},
        pending: null,
        webResults: item.recommendations?.web_results ?? [],
        comparison: item.recommendations?.comparison ?? null,
        choices: item.recommendations?.choices ?? [],
        approval: item.recommendations?.approval
          ? { pending: item.recommendations.approval, resolution: item.recommendations.approval.resolution }
          : null,
      }));
      // Only the newest proposal can still be decided; older ones are history.
      const last = stored[stored.length - 1];
      const waiting = history.messages[history.messages.length - 1]?.recommendations?.pending_approval;
      if (last && waiting && !last.approval) last.pending = waiting;
      if (!mounted.current) return;
      setConversations((current) => current.map((item) => item.id === id ? { ...item, messages: stored } : item));
    }).catch(() => { /* Keep the browser copy if the API is offline. */ });
  }, [conversations]);

  /** Append messages to a conversation, creating it when needed. */
  const appendTo = useCallback(
    (id: string, additions: ChatMessage[], patch: Partial<Conversation> = {}) => {
      setConversations((current) => {
        const previous = current.find((item) => item.id === id);
        const updated: Conversation = {
          id,
          sessionId: patch.sessionId ?? previous?.sessionId ?? null,
          title: previous?.title ?? titleFor(additions[0]?.text ?? "New conversation"),
          messages: [...(previous?.messages ?? []), ...additions],
          updatedAt: Date.now(),
        };
        return [updated, ...current.filter((item) => item.id !== id)];
      });
    },
    [],
  );

  const sendMessage = useCallback(
    (text: string) => {
      const value = text.trim();
      if (!value || sending) return;

      const id = activeId ?? crypto.randomUUID();
      const sessionId = conversations.find((item) => item.id === id)?.sessionId ?? null;

      setActiveId(id);
      setError(null);
      setSending(true);
      setPendingId(id);
      appendTo(id, [{ role: "user", text: value }]);

      void (async () => {
        try {
          const data = await apiFetch<ChatResponse>("/api/chat", {
            method: "POST",
            json: { message: value, session_id: sessionId },
          });
          if (!mounted.current) return;

          // Saving from chat changes the saved list the sidebar page reads.
          if (data.route === "cart" && userId) void refreshSaved();
          appendTo(
            id,
            [
              {
                role: "assistant",
                text: data.reply,
                route: data.route,
                runId: data.run_id,
                candidates: data.candidates ?? [],
                trace: data.trace ?? [],
                degraded: data.degraded ?? [],
                recommendation: data.recommendation ?? null,
                budget: data.budget ?? null,
                reviews: data.reviews ?? {},
                pending: data.pending_approval ?? null,
                webResults: data.web_results ?? [],
                comparison: data.comparison ?? null,
                choices: data.choices ?? [],
              },
            ],
            { sessionId: data.session_id },
          );
        } catch (reason: unknown) {
          if (!mounted.current) return;
          const detail =
            reason instanceof Error && reason.message
              ? reason.message
              : "Could not reach the assistant service.";
          setError(detail);
          appendTo(id, [
            {
              role: "assistant",
              text: `${detail} Check that the API is running on ${apiBase}.`,
              failed: true,
            },
          ]);
        } finally {
          if (mounted.current) {
            setSending(false);
            setPendingId(null);
          }
        }
      })();
    },
    [activeId, appendTo, conversations, sending, userId, refreshSaved],
  );

  const decideApproval = useCallback(
    (decision: "approve" | "reject") => {
      const conversation = conversations.find((item) => item.id === activeId);
      if (!conversation?.sessionId || sending) return;
      const id = conversation.id;
      const sessionId = conversation.sessionId;
      const waiting = conversation.messages.findLast((item) => item.pending)?.pending;
      if (!waiting) return;

      const settle = (resolution: ApprovalResolution) =>
        setConversations((current) =>
          current.map((item) =>
            item.id === id
              ? {
                  ...item,
                  messages: item.messages.map((message) =>
                    message.pending?.action_id === waiting.action_id
                      ? { ...message, pending: null, approval: { pending: waiting, resolution } }
                      : message,
                  ),
                }
              : item,
          ),
        );

      setError(null);
      setSending(true);
      setPendingId(id);
      void (async () => {
        try {
          const data = await apiFetch<ChatResponse>(`/api/chat/${sessionId}/approval`, {
            method: "POST",
            json: { decision },
          });
          if (!mounted.current) return;
          settle(data.approval_resolution ?? (decision === "approve" ? "approved" : "declined"));
          appendTo(id, [
            {
              role: "assistant",
              text: data.reply,
              route: data.route,
              runId: data.run_id,
              trace: data.trace ?? [],
              degraded: data.degraded ?? [],
            },
          ]);
        } catch (reason: unknown) {
          if (!mounted.current) return;
          const lost = reason instanceof ApiError && reason.status === 409;
          const detail = reason instanceof Error && reason.message ? reason.message : "Could not reach the assistant service.";
          settle(lost ? "lost" : "failed");
          setError(detail);
          appendTo(id, [{ role: "assistant", text: detail, failed: true }]);
        } finally {
          if (mounted.current) {
            setSending(false);
            setPendingId(null);
          }
        }
      })();
    },
    [activeId, appendTo, conversations, sending],
  );

  const messages = conversations.find((item) => item.id === activeId)?.messages ?? [];
  const trace = messages.flatMap((message) => message.trace ?? []);
  const degraded = messages.flatMap((message) => message.degraded ?? []);

  return (
    <Context.Provider
      value={{
        conversations,
        activeId,
        messages,
        sending,
        pendingId,
        error,
        trace,
        degraded,
        newChat,
        selectChat,
        sendMessage,
        decideApproval,
      }}
    >
      {children}
    </Context.Provider>
  );
}

export function useChatStore() {
  const value = useContext(Context);
  if (!value) throw new Error("ChatStoreProvider is missing");
  return value;
}
