"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type ChatMessage = { role: "user" | "assistant"; text: string };
export type Conversation = { id: string; title: string; messages: ChatMessage[]; updatedAt: number };
type ChatStore = {
  conversations: Conversation[];
  activeId: string | null;
  messages: ChatMessage[];
  newChat: () => void;
  selectChat: (id: string) => void;
  sendMessage: (text: string) => void;
};

const Context = createContext<ChatStore | null>(null);
const storageKey = "shopora-chat-history";

export function ChatStoreProvider({ children }: { children: ReactNode }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      try {
        const saved = JSON.parse(window.localStorage.getItem(storageKey) ?? "[]") as Conversation[];
        if (Array.isArray(saved)) setConversations(saved);
      } catch { /* Ignore invalid local browser data. */ }
      setReady(true);
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);

  useEffect(() => { if (ready) window.localStorage.setItem(storageKey, JSON.stringify(conversations)); }, [conversations, ready]);

  function newChat() { setActiveId(null); }
  function selectChat(id: string) { setActiveId(id); }
  function sendMessage(text: string) {
    const value = text.trim();
    if (!value) return;
    const id = activeId ?? crypto.randomUUID();
    const additions: ChatMessage[] = [
      { role: "user", text: value },
      { role: "assistant", text: "Your message has been captured in this preview. Catalog search and agent responses will be connected in the next implementation phases." },
    ];
    setConversations((current) => {
      const previous = current.find((item) => item.id === id);
      const updated: Conversation = {
        id,
        title: previous?.title ?? (value.length > 36 ? `${value.slice(0, 36)}…` : value),
        messages: [...(previous?.messages ?? []), ...additions],
        updatedAt: Date.now(),
      };
      return [updated, ...current.filter((item) => item.id !== id)];
    });
    setActiveId(id);
  }

  const messages = conversations.find((item) => item.id === activeId)?.messages ?? [];
  return <Context.Provider value={{ conversations, activeId, messages, newChat, selectChat, sendMessage }}>{children}</Context.Provider>;
}

export function useChatStore() {
  const value = useContext(Context);
  if (!value) throw new Error("ChatStoreProvider is missing");
  return value;
}
