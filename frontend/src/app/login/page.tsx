"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

const DEMO_EMAIL = "guestlocal@gmail.com";
const DEMO_PASSWORD = "guest1234";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState(DEMO_EMAIL);
  const [password, setPassword] = useState(DEMO_PASSWORD);
  const [error, setError] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (email.trim().toLowerCase() !== DEMO_EMAIL || password !== DEMO_PASSWORD) {
      setError("Use the sample credentials shown below to open the local workspace.");
      return;
    }
    window.localStorage.setItem("shopora-demo-user", JSON.stringify({ email: DEMO_EMAIL, name: "Guest shopper" }));
    router.push("/chat");
  }

  return <main className="login-page"><Link className="login-back" href="/">← Back to Shopora</Link><section className="login-story"><span className="marketing-kicker"><i /> LOCAL DEMO WORKSPACE</span><h1>Your shopping agent is ready.</h1><p>Sign in to explore grounded catalog search, persistent follow-ups, and a live trace of every agent turn.</p><div className="login-route-card"><span>ASK</span><i/><span>ROUTE</span><i/><span>SEARCH</span><i/><span>ANSWER</span></div><small>Sample access only · no production account is created</small></section><section className="login-panel"><div className="login-brand"><span>S</span><div><strong>Welcome to Shopora</strong><small>Sign in to your workspace</small></div></div><form onSubmit={submit}><label>Email address<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="username" /></label><label>Password<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" /></label>{error && <p className="login-error" role="alert">{error}</p>}<button type="submit">Open workspace <span>→</span></button></form><div className="demo-credentials"><strong>Sample user</strong><p><span>Email</span><code>{DEMO_EMAIL}</code></p><p><span>Password</span><code>{DEMO_PASSWORD}</code></p></div><p className="login-disclaimer">This is local preview authentication stored in your browser. It is not suitable for production.</p></section></main>;
}
