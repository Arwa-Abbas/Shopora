"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { AgentTrace } from "@/components/agent-trace";
import { useChatStore, type Conversation } from "@/components/chat-store";
import { SystemStatus } from "@/components/system-status";

function Icon({ name }: { name: "brand" | "chat" | "discover" | "settings" | "history" | "theme" | "trace" }) {
  const paths = {
    brand: <><path d="M6.7 8.1 12 5l5.3 3.1v7.8L12 19l-5.3-3.1Z"/><path d="m6.9 8.3 5.1 3 5.1-3M12 11.3V19"/></>,
    chat: <><path d="M5 6.8A2.8 2.8 0 0 1 7.8 4h8.4A2.8 2.8 0 0 1 19 6.8v5.4a2.8 2.8 0 0 1-2.8 2.8H11l-4.5 3v-3.4A2.8 2.8 0 0 1 5 12.2Z"/><path d="M8.5 8.5h7M8.5 11.5h4.5"/></>,
    discover: <><circle cx="11" cy="11" r="6"/><path d="m16 16 4 4M11 8v6M8 11h6"/></>,
    settings: <><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4V21a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.6v-.2h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z"/></>,
    history: <><path d="M4 6h16M4 12h16M4 18h10"/></>,
    theme: <path d="M20 15.2A8 8 0 1 1 8.8 4 6.2 6.2 0 0 0 20 15.2Z"/>,
    trace: <><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8M8 13h5M8 17h3"/></>,
  };
  return <svg className="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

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
  const isPublic = pathname === "/" || pathname === "/login";
  const isChat = pathname === "/chat";
  const isDiscover = pathname === "/discover";
  const [historyOpen, setHistoryOpen] = useState(false);
  const [navCollapsed, setNavCollapsed] = useState(false);
  const [traceOpen, setTraceOpen] = useState(true);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [themeReady, setThemeReady] = useState(false);
  const [profileEmail, setProfileEmail] = useState("Local preview");

  useEffect(() => {
    const saved = window.localStorage.getItem("shopora-theme");
    const frame = window.requestAnimationFrame(() => {
      if (saved === "dark" || saved === "light") setTheme(saved);
      setThemeReady(true);
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);
  useEffect(() => {
    if (!themeReady) return;
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem("shopora-theme", theme);
  }, [theme, themeReady]);
  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      try {
        const user = JSON.parse(window.localStorage.getItem("shopora-demo-user") ?? "null") as { email?: string } | null;
        if (user?.email) setProfileEmail(user.email);
      } catch {
        /* Ignore malformed local preview state. */
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [pathname]);

  function startChat() { newChat(); router.push("/chat"); }
  function openChat(id: string) { selectChat(id); router.push("/chat"); }

  if (isPublic) return <>{children}</>;

  return <div className={`app-shell ${navCollapsed ? "nav-collapsed" : ""} ${isChat && historyOpen ? "history-open" : ""}`}>
    <aside className="app-sidebar" aria-label="Main navigation">
      <div className="sidebar-header"><Link className="brand" href="/" aria-label="Shopora home" title="Shopora"><span className="brand-symbol"><Icon name="brand" /></span><span className="brand-copy sidebar-text"><strong>Shopora</strong><small>Personal shopping</small></span></Link><button className="icon-action nav-collapse-button" onClick={() => setNavCollapsed(!navCollapsed)} aria-label={navCollapsed ? "Expand navigation" : "Collapse navigation"} title={navCollapsed ? "Expand navigation" : "Collapse navigation"}>{navCollapsed ? "›" : "‹"}</button></div>
      <div className="sidebar-label">WORKSPACE</div>
      <nav><button className={`sidebar-link ${isChat ? "active" : ""}`} onClick={() => { setHistoryOpen(true); router.push("/chat"); }} title="Shopping chat"><Icon name="chat" /><span className="sidebar-text"><strong>Shopping chat</strong><small>Ask, discover and compare</small></span></button><Link className={`sidebar-link ${isDiscover ? "active" : ""}`} href="/discover" title="Discover"><Icon name="discover" /><span className="sidebar-text"><strong>Discover</strong><small>Search the fashion catalog</small></span></Link><Link className={`sidebar-link ${pathname === "/settings" ? "active" : ""}`} href="/settings" title="Settings"><Icon name="settings" /><span className="sidebar-text"><strong>Settings</strong><small>Preferences and status</small></span></Link></nav>
      <div className="sidebar-spacer" />
      <div className="sidebar-profile"><span className="account-avatar">G</span><span className="sidebar-text"><strong>Guest shopper</strong><small>{profileEmail}</small></span></div>
    </aside>

    {isChat && historyOpen && <aside className="history-drawer" aria-label="Conversation history">
      <div className="drawer-heading"><strong>Conversations</strong><button className="icon-action" onClick={() => setHistoryOpen(false)} aria-label="Close conversation history" title="Close history">×</button></div>
      <button className="create-chat" onClick={startChat}><span aria-hidden="true">＋</span> New chat</button>
      <div className="history-scroll">{conversations.length === 0 ? <div className="history-empty"><strong>No conversations yet</strong><p>Start a chat and it will appear here.</p></div> : groupConversations(conversations).map(([label, chats]) => <section className="history-group" key={label}><h2>{label}</h2>{chats.map((chat) => <button className={`recent-chat ${chat.id === activeId ? "selected" : ""}`} key={chat.id} onClick={() => openChat(chat.id)} title={chat.title}><span>{chat.title}</span></button>)}</section>)}</div>
      <div className="drawer-footer">Your conversations are saved in this browser.</div>
    </aside>}

    <div className="app-content">
      <header className="app-header"><div className="header-heading">{isChat && !historyOpen && <button className="header-button drawer-open" onClick={() => setHistoryOpen(true)} aria-label="Open conversation history" title="Open history"><Icon name="history" /></button>}<div><span className="header-overline">{pathname === "/settings" ? "PREFERENCES" : isDiscover ? "CATALOG" : "SHOPPING WORKSPACE"}</span><h1>{pathname === "/settings" ? "Settings" : isDiscover ? "Discover" : "Assistant"}</h1></div></div><div className="header-actions"><button className="header-button theme-button" onClick={() => setTheme(theme === "light" ? "dark" : "light")} aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}><Icon name="theme" /><span>{theme === "light" ? "Dark mode" : "Light mode"}</span></button>{isChat && <button className="header-button trace-button" onClick={() => setTraceOpen(!traceOpen)} aria-expanded={traceOpen} aria-controls="agent-trace-panel"><Icon name="trace" /><span>Activity</span></button>}<div className="account-pill" title={profileEmail}><span className="account-avatar">G</span><span>Guest</span></div></div></header>
      <div className="app-body"><main className="main-area">{children}</main>{isChat && traceOpen && <aside className="trace-area" id="agent-trace-panel" aria-label="Agent activity"><div className="trace-header"><div><span className="panel-overline">LIVE WORKFLOW</span><h2>Agent activity</h2></div><button className="icon-action" onClick={() => setTraceOpen(false)} aria-label="Close agent activity">×</button></div><AgentTrace /><div className="trace-health"><span className="panel-overline">CONNECTION</span><SystemStatus /></div></aside>}</div>
    </div>
  </div>;
}
