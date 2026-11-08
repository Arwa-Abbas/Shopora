"use client";

import { useState, type FormEvent, type KeyboardEvent } from "react";

import { useChatStore } from "@/components/chat-store";

const prompts = [
  { title: "Find an outfit", detail: "For an occasion or everyday wear", prompt: "Help me find a comfortable everyday outfit" },
  { title: "Shop within a budget", detail: "Tell us your price range", prompt: "Help me shop for fashion within a budget" },
  { title: "Compare options", detail: "Understand the tradeoffs", prompt: "Help me compare a few fashion items" },
];

export function ChatWorkspace() {
  const [draft, setDraft] = useState("");
  const { messages, sendMessage } = useChatStore();

  function send(value: string) {
    const text = value.trim();
    if (!text) return;
    sendMessage(text);
    setDraft("");
  }

  function submit(event: FormEvent<HTMLFormElement>) { event.preventDefault(); send(draft); }
  function keyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); send(draft); }
  }

  return <div className="conversation">
    <div className="conversation-heading"><div><span className="section-overline">PERSONAL SHOPPING ASSISTANT</span><h2>What can I help you find?</h2><p>Explore fashion with a clear sense of your style, needs, and budget.</p></div></div>
    <div className="conversation-scroll" aria-live="polite">
      {messages.length === 0 ? <div className="welcome-panel"><h3>Start a conversation</h3><p>Choose a topic below or write your own message.</p><div className="prompt-grid">{prompts.map((item) => <button className="prompt-card" key={item.title} onClick={() => setDraft(item.prompt)}><strong>{item.title}</strong><span>{item.detail}</span><span className="prompt-arrow" aria-hidden="true">↗</span></button>)}</div></div> : <div className="message-list">{messages.map((message, index) => <article className={`message ${message.role}`} key={index}><div className="message-avatar">{message.role === "user" ? "G" : "S"}</div><div><strong>{message.role === "user" ? "You" : "Shopora"}</strong><p>{message.text}</p></div></article>)}</div>}
    </div>
    <div className="composer-area"><form className="composer" onSubmit={submit}><textarea aria-label="Message Shopora" placeholder="Message Shopora..." value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={keyDown} rows={2} /><div className="composer-footer"><span>Enter to send · Shift+Enter for a new line</span><button type="submit" disabled={!draft.trim()} aria-label="Send message">Send <span aria-hidden="true">↗</span></button></div></form><p className="composer-note">Preview only. Product recommendations become available after catalog and chat integration.</p></div>
  </div>;
}
