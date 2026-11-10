"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { MarketingThemeToggle } from "@/components/marketing-theme-toggle";

const DEMO_EMAIL = "guestlocal@gmail.com";
const DEMO_PASSWORD = "guest1234";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (email.trim().toLowerCase() !== DEMO_EMAIL || password !== DEMO_PASSWORD) {
      setError("Email or password is incorrect.");
      return;
    }
    window.localStorage.setItem("shopora-demo-user", JSON.stringify({ email: DEMO_EMAIL, name: "Guest shopper" }));
    router.push("/chat");
  }

  return <main className="login-page"><Link className="login-back" href="/">← Back to Shopora</Link><div className="login-theme"><MarketingThemeToggle /></div><section className="login-story"><span className="marketing-kicker"><i /> SHOPORA WORKSPACE</span><h1>Your shopping agent is ready.</h1><p>Sign in to explore grounded catalog search, persistent follow-ups, and a live trace of every agent turn.</p><div className="login-route-card"><span>ASK</span><i/><span>ROUTE</span><i/><span>SEARCH</span><i/><span>ANSWER</span></div><small>Explore the Shopora preview workspace</small></section><section className="login-panel"><div className="login-brand"><span>S</span><div><strong>Welcome to Shopora</strong><small>Sign in to your workspace</small></div></div><form onSubmit={submit}><label>Email address<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="username" required /></label><label>Password<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required /></label>{error && <p className="login-error" role="alert">{error}</p>}<button type="submit">Open workspace <span>→</span></button></form><p className="login-disclaimer">Preview sign-in is stored in this browser.</p></section></main>;
}
