"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-store";
import { MarketingThemeToggle } from "@/components/marketing-theme-toggle";
import { ApiError } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await login(email.trim(), password);
      router.push("/chat");
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not reach the Shopora server. Is the backend running?");
    } finally {
      setBusy(false);
    }
  }

  return <main className="login-page"><Link className="login-back" href="/">← Back to Shopora</Link><div className="login-theme"><MarketingThemeToggle /></div><section className="login-story"><span className="marketing-kicker"><i /> SHOPORA WORKSPACE</span><h1>Your shopping agent is ready.</h1><p>Sign in to explore grounded catalog search, memory, missions, and a cart that only changes when you approve it.</p><div className="login-route-card"><span>ASK</span><i/><span>ROUTE</span><i/><span>SEARCH</span><i/><span>APPROVE</span></div><small>Explore the Shopora preview workspace</small></section><section className="login-panel"><div className="login-brand"><span>S</span><div><strong>Welcome to Shopora</strong><small>Sign in to your workspace</small></div></div><form onSubmit={(event) => void submit(event)}><label>Email address<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="username" required /></label><label>Password<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required /></label>{error && <p className="login-error" role="alert">{error}</p>}<button type="submit" disabled={busy}>{busy ? "Signing in…" : "Open workspace"} <span>→</span></button></form><p className="login-disclaimer">Demo accounts: arwa@gmail.com / arwa1234, or guestlocal@gmail.com / guest1234.</p></section></main>;
}
