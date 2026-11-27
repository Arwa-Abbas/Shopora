"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/components/auth-store";
import { apiFetch } from "@/lib/api";

function notify() {
  window.dispatchEvent(new Event("shopora-prefs"));
}

export default function SettingsPage() {
  const { user, logout } = useAuth();
  const router = useRouter();
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [trace, setTrace] = useState(true);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      setTheme(window.localStorage.getItem("shopora-theme") === "dark" ? "dark" : "light");
      setTrace(window.localStorage.getItem("shopora-trace") !== "off");
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);

  function chooseTheme(next: "light" | "dark") {
    setTheme(next);
    window.localStorage.setItem("shopora-theme", next);
    document.documentElement.dataset.theme = next;
    notify();
  }

  function chooseTrace(next: boolean) {
    setTrace(next);
    window.localStorage.setItem("shopora-trace", next ? "on" : "off");
    notify();
  }

  async function clearMemory() {
    if (!window.confirm("Forget everything Shopora has saved about you?")) return;
    try {
      await apiFetch("/api/memory", { method: "DELETE" });
      setMessage("Saved preferences cleared.");
    } catch {
      setMessage("Could not clear preferences. Try again.");
    }
  }

  return (
    <div className="settings-page">
      <span className="section-overline">SETTINGS</span>
      <h2>Settings</h2>
      <section className="settings-card">
        <span className="card-kicker">DISPLAY</span>
        <h3>Appearance</h3>
        <div className="settings-row">
          <span>Theme</span>
          <div className="segmented" role="group" aria-label="Theme">
            <button className={theme === "light" ? "active" : ""} onClick={() => chooseTheme("light")}>Light</button>
            <button className={theme === "dark" ? "active" : ""} onClick={() => chooseTheme("dark")}>Dark</button>
          </div>
        </div>
        <div className="settings-row">
          <span>Show the agent trace panel in chat</span>
          <div className="segmented" role="group" aria-label="Agent trace panel">
            <button className={trace ? "active" : ""} onClick={() => chooseTrace(true)}>On</button>
            <button className={!trace ? "active" : ""} onClick={() => chooseTrace(false)}>Off</button>
          </div>
        </div>
      </section>
      <section className="settings-card">
        <span className="card-kicker">ACCOUNT</span>
        <h3>{user ? (user.display_name ?? user.email) : "Guest"}</h3>
        {user ? (
          <>
            <dl className="account-details">
              <div><dt>First name</dt><dd>{user.first_name || user.display_name?.split(" ")[0] || "—"}</dd></div>
              <div><dt>Last name</dt><dd>{user.last_name || user.display_name?.split(" ").slice(1).join(" ") || "—"}</dd></div>
              <div><dt>Email</dt><dd>{user.email}</dd></div>
              {user.created_at && <div><dt>Member since</dt><dd>{new Date(user.created_at).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" })}</dd></div>}
            </dl>
            <p>Your cart, saved items, missions, memory and chats are private to this account.</p>
            <div className="settings-actions">
              <button className="settings-button" onClick={clearMemory}>Clear saved preferences</button>
              <button className="settings-button" onClick={() => { logout(); router.push("/login"); }}>Sign out</button>
            </div>
            {message && <p role="status">{message}</p>}
          </>
        ) : (
          <>
            <p>Guests can search and chat. Sign in to use the cart, saved items, missions and memory.</p>
            <div className="settings-actions"><Link className="settings-button" href="/login">Sign in</Link></div>
          </>
        )}
      </section>
    </div>
  );
}
