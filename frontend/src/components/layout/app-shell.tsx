"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { useChatStore, type Conversation } from "@/components/chat-store";
import { SystemStatus } from "@/components/system-status";

function historyGroup(timestamp: number) {
  const date = new Date(timestamp);
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  if (timestamp >= today) return "Today";
  if (timestamp >= today - 86400000) return "Yesterday";
  if (timestamp >= today - 7 * 86400000) return "Previous 7 days";
  return date.toLocaleDateString(undefined, { month: "long", year: "numeric" });
}

function groupConversations(items: Conversation[]) {
  const groups = new Map<string, Conversation[]>();
  for (const item of items) {
    const label = historyGroup(item.updatedAt);
    groups.set(label, [...(groups.get(label) ?? []), item]);
  }
  return Array.from(groups.entries());
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { conversations, activeId, newChat, selectChat } = useChatStore();
  const isChat = pathname === "/" || pathname === "/chat";
  const [historyOpen, setHistoryOpen] = useState(false);
  const [navCollapsed, setNavCollapsed] = useState(false);
  const [traceOpen, setTraceOpen] = useState(true);
  const [theme, setTheme] = useState<"light" | "dark">("light");

  useEffect(() => {
    const saved = window.localStorage.getItem("shopora-theme");
    const frame = window.requestAnimationFrame(() => {
      if (saved === "dark" || saved === "light") setTheme(saved);
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem("shopora-theme", theme);
  }, [theme]);

  function startChat() { newChat(); router.push("/chat"); }
  function openChat(id: string) { selectChat(id); router.push("/chat"); }

  return <div className={`app-shell ${navCollapsed ? "nav-collapsed" : ""} ${isChat && historyOpen ? "history-open" : ""}`}>
    <aside className="app-sidebar" aria-label="Main navigation">
      <div className="sidebar-header"><Link className="brand" href="/" aria-label="Shopora home" title="Shopora"><span className="brand-symbol">S</span><span className="sidebar-text">Shopora</span></Link><button className="icon-action nav-collapse-button" onClick={() => setNavCollapsed(!navCollapsed)} aria-label={navCollapsed ? "Expand navigation" : "Collapse navigation"} title={navCollapsed ? "Expand navigation" : "Collapse navigation"}>{navCollapsed ? "»" : "«"}</button></div>
      <div className="sidebar-label">WORKSPACE</div>
      <nav><button className={`sidebar-link ${isChat ? "active" : ""}`} onClick={() => { setHistoryOpen(true); router.push("/chat"); }} title="Chat"><span className="chat-glyph" aria-hidden="true">▤</span><span className="sidebar-text">Chat</span></button><Link className={`sidebar-link ${pathname === "/settings" ? "active" : ""}`} href="/settings" title="Settings"><span className="chat-glyph" aria-hidden="true">⚙</span><span className="sidebar-text">Settings</span></Link></nav>
      <div className="sidebar-spacer" />
    </aside>

    {isChat && historyOpen && <aside className="history-drawer" aria-label="Conversation history">
      <div className="drawer-heading"><strong>Conversations</strong><button className="icon-action" onClick={() => setHistoryOpen(false)} aria-label="Close conversation history" title="Close history">×</button></div>
      <button className="create-chat" onClick={startChat}><span aria-hidden="true">＋</span> New chat</button>
      <div className="history-scroll">{conversations.length === 0 ? <div className="history-empty"><strong>No conversations yet</strong><p>Start a chat and it will appear here.</p></div> : groupConversations(conversations).map(([label, chats]) => <section className="history-group" key={label}><h2>{label}</h2>{chats.map((chat) => <button className={`recent-chat ${chat.id === activeId ? "selected" : ""}`} key={chat.id} onClick={() => openChat(chat.id)} title={chat.title}><span>{chat.title}</span></button>)}</section>)}</div>
      <div className="drawer-footer">Your conversations are saved in this browser.</div>
    </aside>}

    <div className="app-content">
      <header className="app-header"><div className="header-heading">{isChat && !historyOpen && <button className="header-button drawer-open" onClick={() => setHistoryOpen(true)} aria-label="Open conversation history" title="Open history">☰</button>}<div><span className="header-overline">SHOPORA</span><h1>{pathname === "/settings" ? "Settings" : "Chat"}</h1></div></div><div className="header-actions"><button className="header-button theme-button" onClick={() => setTheme(theme === "light" ? "dark" : "light")} aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}><span aria-hidden="true">{theme === "light" ? "☾" : "☀"}</span><span>{theme === "light" ? "Dark mode" : "Light mode"}</span></button>{isChat && <button className="header-button trace-button" onClick={() => setTraceOpen(!traceOpen)} aria-expanded={traceOpen} aria-controls="agent-trace-panel"><span aria-hidden="true">▧</span><span>Agent traces</span></button>}<div className="account-pill" title="Account sign-in will be added with user profiles"><span className="account-avatar">G</span><span>Guest</span></div></div></header>
      <div className="app-body"><main className="main-area">{children}</main>{isChat && traceOpen && <aside className="trace-area" id="agent-trace-panel" aria-label="Agent traces"><div className="trace-header"><div><span className="panel-overline">ACTIVITY</span><h2>Agent traces</h2></div><button className="icon-action" onClick={() => setTraceOpen(false)} aria-label="Close agent traces">×</button></div><div className="trace-empty"><div className="trace-empty-symbol">▤</div><h3>No activity yet</h3><p>Agent steps will appear here when a connected chat is running.</p></div><div className="trace-health"><span className="panel-overline">SYSTEM STATUS</span><SystemStatus /></div></aside>}</div>
    </div>
  </div>;
}
