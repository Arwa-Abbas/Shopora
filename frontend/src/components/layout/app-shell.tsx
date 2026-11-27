"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { AgentTrace } from "@/components/agent-trace";
import { useAuth } from "@/components/auth-store";
import { useChatStore, type Conversation } from "@/components/chat-store";

function Icon({ name }: { name: "brand" | "chat" | "discover" | "settings" | "history" | "theme" | "trace" | "cart" | "memory" | "missions" | "saved" }) {
  const paths = {
    brand: <><path d="M6.7 8.1 12 5l5.3 3.1v7.8L12 19l-5.3-3.1Z"/><path d="m6.9 8.3 5.1 3 5.1-3M12 11.3V19"/></>,
    chat: <><path d="M5 6.8A2.8 2.8 0 0 1 7.8 4h8.4A2.8 2.8 0 0 1 19 6.8v5.4a2.8 2.8 0 0 1-2.8 2.8H11l-4.5 3v-3.4A2.8 2.8 0 0 1 5 12.2Z"/><path d="M8.5 8.5h7M8.5 11.5h4.5"/></>,
    discover: <><circle cx="11" cy="11" r="6"/><path d="m16 16 4 4M11 8v6M8 11h6"/></>,
    settings: <><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4V21a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.6v-.2h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z"/></>,
    history: <><path d="M4 6h16M4 12h16M4 18h10"/></>,
    theme: <path d="M20 15.2A8 8 0 1 1 8.8 4 6.2 6.2 0 0 0 20 15.2Z"/>,
    cart: <><path d="M4 5h2l2 10h9l2-7H7"/><circle cx="10" cy="19" r="1.2"/><circle cx="17" cy="19" r="1.2"/></>,
    memory: <><path d="M12 4a5 5 0 0 0-5 5c0 2 1 3 2 4v3h6v-3c1-1 2-2 2-4a5 5 0 0 0-5-5Z"/><path d="M10 20h4"/></>,
    missions: <><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="0.8"/></>,
    saved: <path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10Z"/>,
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

const pages = [
  { href: "/cart", icon: "cart", label: "Cart", hint: "Changes need your approval" },
  { href: "/saved", icon: "saved", label: "Saved", hint: "Products you kept" },
  { href: "/missions", icon: "missions", label: "Missions", hint: "Goals and limits" },
  { href: "/memory", icon: "memory", label: "Memory", hint: "What Shopora remembers" },
] as const;

const titles: Record<string, [string, string]> = {
  "/settings": ["PREFERENCES", "Settings"],
  "/discover": ["CATALOG", "Discover"],
  "/cart": ["YOUR ACCOUNT", "Cart"],
  "/saved": ["YOUR ACCOUNT", "Saved items"],
  "/missions": ["YOUR ACCOUNT", "Missions"],
  "/memory": ["YOUR ACCOUNT", "Memory"],
};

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
  const [menuOpen, setMenuOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const { user, logout } = useAuth();
  const profileEmail = user?.email ?? "Browsing as a guest";
  const profileName = user?.display_name ?? (user ? user.email.split("@")[0] : "Guest");
  const initial = profileName.charAt(0).toUpperCase() || "G";

  useEffect(() => {
    const saved = window.localStorage.getItem("shopora-theme");
    const frame = window.requestAnimationFrame(() => {
      if (saved === "dark" || saved === "light") setTheme(saved);
      if (window.localStorage.getItem("shopora-trace") === "off") setTraceOpen(false);
      setThemeReady(true);
    });
    // The Settings page changes the theme and the default trace panel through this event.
    const onPrefs = () => {
      const next = window.localStorage.getItem("shopora-theme");
      if (next === "dark" || next === "light") setTheme(next);
      setTraceOpen(window.localStorage.getItem("shopora-trace") !== "off");
    };
    window.addEventListener("shopora-prefs", onPrefs);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("shopora-prefs", onPrefs);
    };
  }, []);
  useEffect(() => {
    if (!themeReady) return;
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem("shopora-theme", theme);
  }, [theme, themeReady]);

  function startChat() { newChat(); router.push("/chat"); }
  function openChat(id: string) { selectChat(id); router.push("/chat"); }

  if (isPublic) return <>{children}</>;

  return <div className={`app-shell ${navCollapsed ? "nav-collapsed" : ""} ${isChat && historyOpen ? "history-open" : ""}`}>
    <aside className="app-sidebar" aria-label="Main navigation">
      <div className="sidebar-header"><Link className="brand" href="/" aria-label="Shopora home" title="Shopora"><span className="brand-symbol"><Icon name="brand" /></span><span className="brand-copy sidebar-text"><strong>Shopora</strong><small>Personal shopping</small></span></Link><button className="icon-action nav-collapse-button" onClick={() => setNavCollapsed(!navCollapsed)} aria-label={navCollapsed ? "Expand navigation" : "Collapse navigation"} title={navCollapsed ? "Expand navigation" : "Collapse navigation"}>{navCollapsed ? "›" : "‹"}</button></div>
      <div className="sidebar-label">WORKSPACE</div>
      <nav><button className={`sidebar-link ${isChat ? "active" : ""}`} onClick={() => { setHistoryOpen(true); router.push("/chat"); }} title="Shopping chat"><Icon name="chat" /><span className="sidebar-text"><strong>Shopping chat</strong><small>Ask, discover and compare</small></span></button><Link className={`sidebar-link ${isDiscover ? "active" : ""}`} href="/discover" title="Discover"><Icon name="discover" /><span className="sidebar-text"><strong>Discover</strong><small>Search the fashion catalog</small></span></Link>{pages.map(({ href, icon, label, hint }) => <Link key={href} className={`sidebar-link ${pathname === href ? "active" : ""}`} href={href} title={label}><Icon name={icon} /><span className="sidebar-text"><strong>{label}</strong><small>{hint}</small></span></Link>)}<Link className={`sidebar-link ${pathname === "/settings" ? "active" : ""}`} href="/settings" title="Settings"><Icon name="settings" /><span className="sidebar-text"><strong>Settings</strong><small>Preferences and status</small></span></Link></nav>
      <div className="sidebar-spacer" />
      <div className="sidebar-profile"><button className="profile-button" onClick={() => setMenuOpen((open) => !open)} aria-haspopup="menu" aria-expanded={menuOpen} title={profileName}><span className="account-avatar">{initial}</span><span className="sidebar-text"><strong>{profileName}</strong><small>{profileEmail}</small></span></button>{menuOpen && <div className="profile-menu" role="menu"><div className="profile-menu-head"><strong>{profileName}</strong><small>{profileEmail}</small></div><Link role="menuitem" href="/settings" onClick={() => setMenuOpen(false)}>Settings</Link>{user ? <button role="menuitem" onClick={() => { setMenuOpen(false); logout(); router.push("/login"); }}>Sign out</button> : <Link role="menuitem" href="/login" onClick={() => setMenuOpen(false)}>Sign in</Link>}</div>}</div>
    </aside>

    {isChat && historyOpen && <aside className="history-drawer" aria-label="Conversation history">
      <div className="drawer-heading"><strong>Conversations</strong><button className="icon-action" onClick={() => setHistoryOpen(false)} aria-label="Close conversation history" title="Close history">×</button></div>
      <button className="create-chat" onClick={startChat}><span aria-hidden="true">＋</span> New chat</button>
      <div className="history-scroll">{conversations.length === 0 ? <div className="history-empty"><strong>No conversations yet</strong><p>Start a chat and it will appear here.</p></div> : groupConversations(conversations).map(([label, chats]) => <section className="history-group" key={label}><h2>{label}</h2>{chats.map((chat) => <button className={`recent-chat ${chat.id === activeId ? "selected" : ""}`} key={chat.id} onClick={() => openChat(chat.id)} title={chat.title}><span>{chat.title}</span></button>)}</section>)}</div>
      <div className="drawer-footer">Your conversations are saved in this browser.</div>
    </aside>}

    <div className="app-content">
      <header className="app-header"><div className="header-heading">{isChat && !historyOpen && <button className="header-button drawer-open" onClick={() => setHistoryOpen(true)} aria-label="Open conversation history" title="Open history"><Icon name="history" /></button>}<div><span className="header-overline">{(titles[pathname] ?? ["SHOPPING WORKSPACE", "Assistant"])[0]}</span><h1>{(titles[pathname] ?? ["SHOPPING WORKSPACE", "Assistant"])[1]}</h1></div></div><div className="header-actions"><button className="header-button theme-button" onClick={() => setTheme(theme === "light" ? "dark" : "light")} aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}><Icon name="theme" /><span>{theme === "light" ? "Dark mode" : "Light mode"}</span></button>{isChat && <button className="header-button trace-button" onClick={() => setTraceOpen(!traceOpen)} aria-expanded={traceOpen} aria-controls="agent-trace-panel"><Icon name="trace" /><span>Traces</span></button>}<div className="account-menu-wrap"><button className="account-pill" onClick={() => setAccountOpen((open) => !open)} aria-haspopup="menu" aria-expanded={accountOpen} title={profileEmail}><span className="account-avatar">{initial}</span><span>{profileName}</span><span aria-hidden="true">▾</span></button>{accountOpen && <div className="account-dropdown" role="menu"><div className="profile-menu-head"><strong>{profileName}</strong><small>{profileEmail}</small></div><Link role="menuitem" href="/settings" onClick={() => setAccountOpen(false)}>Settings</Link>{user ? <button role="menuitem" onClick={() => { setAccountOpen(false); logout(); router.push("/login"); }}>Sign out</button> : <Link role="menuitem" href="/login" onClick={() => setAccountOpen(false)}>Sign in</Link>}</div>}</div></div></header>
      <div className="app-body"><main className="main-area">{children}</main>{isChat && traceOpen && <aside className="trace-area" id="agent-trace-panel" aria-label="Agent traces"><div className="trace-header"><div><span className="panel-overline">CONVERSATION HISTORY</span><h2>Agent traces</h2></div><button className="icon-action" onClick={() => setTraceOpen(false)} aria-label="Close agent traces">×</button></div><AgentTrace /></aside>}</div>
    </div>
  </div>;
}
