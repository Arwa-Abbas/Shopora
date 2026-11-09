"use client";

import { useState, type FormEvent, type KeyboardEvent } from "react";

import { useChatStore } from "@/components/chat-store";

const prompts = [
  { eyebrow: "STYLE", title: "Build an outfit", detail: "Find pieces for an occasion or an everyday look", prompt: "Help me build a comfortable everyday outfit" },
  { eyebrow: "BUDGET", title: "Shop smarter", detail: "Discover the best options within your price range", prompt: "Help me shop for fashion within a budget" },
  { eyebrow: "COMPARE", title: "Choose confidently", detail: "See the important differences between a few items", prompt: "Help me compare a few fashion items" },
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
    <div className="conversation-heading"><div><span className="section-overline">YOUR PERSONAL SHOPPING COPILOT</span><h2>Find your next favorite, faster.</h2><p>Tell Shopora what you need. We’ll help narrow the options around your style, budget, and priorities.</p></div><span className="preview-badge"><span className="status-pulse" /> Preview workspace</span></div>
    <div className="conversation-scroll" aria-live="polite">
      {messages.length === 0 ? <div className="welcome-panel"><div className="welcome-icon">S</div><h3>How can I help today?</h3><p>Start with one of these ideas, or describe exactly what you’re looking for.</p><div className="prompt-grid">{prompts.map((item) => <button className="prompt-card" key={item.title} onClick={() => setDraft(item.prompt)}><span className="prompt-eyebrow">{item.eyebrow}</span><strong>{item.title}</strong><span>{item.detail}</span><span className="prompt-arrow" aria-hidden="true">→</span></button>)}</div></div> : <div className="message-list">{messages.map((message, index) => <article className={`message ${message.role}`} key={index}><div className="message-avatar">{message.role === "user" ? "G" : "S"}</div><div><strong>{message.role === "user" ? "You" : "Shopora"}</strong><p>{message.text}</p></div></article>)}</div>}
    </div>
    <div className="composer-area"><form className="composer" onSubmit={submit}><textarea aria-label="Message Shopora" placeholder="Describe what you’re shopping for..." value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={keyDown} rows={2} /><div className="composer-footer"><span>Press Enter to send · Shift + Enter for a new line</span><button type="submit" disabled={!draft.trim()} aria-label="Send message">Send <span aria-hidden="true">→</span></button></div></form><p className="composer-note">Shopora can make mistakes. Check important product details before buying.</p></div>
  </div>;
}
