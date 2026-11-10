"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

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
  failed?: boolean;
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
  trace: TraceEvent[];
  degraded: string[];
};

type ChatHistoryResponse = {
  messages: Array<{
    role: "user" | "assistant";
    content: string;
    run_id: string | null;
    route: string | null;
    candidates: ChatCandidate[];
    trace: TraceEvent[];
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
};

const Context = createContext<ChatStore | null>(null);
const storageKey = "shopora-chat-history-v2";

function titleFor(text: string) {
  return text.length > 36 ? `${text.slice(0, 36)}…` : text;
}

function persistable(conversations: Conversation[]) {
  return conversations.map((item) => ({
    ...item,
    messages: item.messages.map(({ role, text, route, runId, candidates, trace, degraded, failed }) => ({
      role,
      text,
      route,
      runId,
      candidates,
      trace,
      degraded,
      failed,
    })),
  }));
}

export function ChatStoreProvider({ children }: { children: ReactNode }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [sending, setSending] = useState(false);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      try {
        const saved = JSON.parse(window.localStorage.getItem(storageKey) ?? "[]") as Conversation[];
        if (Array.isArray(saved)) setConversations(saved);
      } catch {
        /* Ignore invalid local browser data. */
      }
      setReady(true);
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);

  useEffect(() => {
    if (ready) window.localStorage.setItem(storageKey, JSON.stringify(persistable(conversations)));
  }, [conversations, ready]);

  const newChat = useCallback(() => {
    setActiveId(null);
    setError(null);
  }, []);

  const selectChat = useCallback((id: string) => {
    setActiveId(id);
    setError(null);
    const conversation = conversations.find((item) => item.id === id);
    if (!conversation?.sessionId || !conversation.messages.some((item) => item.role === "assistant" && !item.trace?.length)) return;
    void fetch(`${apiBase}/api/chat/${conversation.sessionId}`).then(async (response) => {
      if (!response.ok) return;
      const history = (await response.json()) as ChatHistoryResponse;
      const stored = history.messages.map((item) => ({
        role: item.role,
        text: item.content,
        runId: item.run_id ?? undefined,
        route: item.route ?? undefined,
        candidates: item.candidates ?? [],
        trace: item.trace ?? [],
      }));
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
          const response = await fetch(`${apiBase}/api/chat`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ message: value, session_id: sessionId }),
          });

          if (!response.ok) {
            let detail = `The assistant service returned ${response.status}.`;
            try {
              const body = (await response.json()) as { detail?: string };
              if (body.detail) detail = body.detail;
            } catch {
              /* Keep the status-based message. */
            }
            throw new Error(detail);
          }

          const data = (await response.json()) as ChatResponse;
          if (!mounted.current) return;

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
