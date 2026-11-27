"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-store";
import { MarketingThemeToggle } from "@/components/marketing-theme-toggle";
import { ApiError } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const { login, register } = useAuth();
  const [mode, setMode] = useState<"signin" | "create">("signin");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mode === "create") {
        if (password.length < 8) throw new ApiError("Use a password of at least 8 characters.", 422);
        if (password !== confirm) throw new ApiError("The two passwords do not match.", 422);
        await register({ first_name: firstName.trim(), last_name: lastName.trim(), email: email.trim(), password, confirm_password: confirm });
      } else {
        await login(email.trim(), password);
      }
      router.push("/chat");
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not reach the Shopora server. Is the backend running?");
    } finally {
      setBusy(false);
    }
  }

  function switchMode(next: "signin" | "create") {
    setMode(next);
    setError("");
    setPassword("");
    setConfirm("");
  }

  const creating = mode === "create";

  return <main className="login-page"><Link className="login-back" href="/">← Back to Shopora</Link><div className="login-theme"><MarketingThemeToggle /></div><section className="login-story"><span className="marketing-kicker"><i /> SHOPORA WORKSPACE</span><h1>Your shopping agent is ready.</h1><p>Sign in to explore grounded catalog search, memory, missions, and a cart that only changes when you approve it.</p><div className="login-route-card"><span>ASK</span><i/><span>ROUTE</span><i/><span>SEARCH</span><i/><span>APPROVE</span></div><small>Explore the Shopora preview workspace</small></section><section className="login-panel"><div className="login-brand"><span>S</span><div><strong>Welcome to Shopora</strong><small>{creating ? "Create your account" : "Sign in to your workspace"}</small></div></div><form onSubmit={(event) => void submit(event)}>{creating && <div className="login-name-row"><label>First name<input value={firstName} onChange={(event) => setFirstName(event.target.value)} autoComplete="given-name" maxLength={60} required /></label><label>Last name<input value={lastName} onChange={(event) => setLastName(event.target.value)} autoComplete="family-name" maxLength={60} required /></label></div>}<label>Email address<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="username" required /></label><label>Password<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete={creating ? "new-password" : "current-password"} minLength={creating ? 8 : undefined} required /></label>{creating && <label>Confirm password<input type="password" value={confirm} onChange={(event) => setConfirm(event.target.value)} autoComplete="new-password" required /></label>}{error && <p className="login-error" role="alert">{error}</p>}<button type="submit" disabled={busy}>{busy ? (creating ? "Creating account…" : "Signing in…") : creating ? "Create account" : "Open workspace"} <span>→</span></button></form><p className="login-switch">{creating ? "Already have an account?" : "New to Shopora?"} <button type="button" onClick={() => switchMode(creating ? "signin" : "create")}>{creating ? "Sign in" : "Create account"}</button></p></section></main>;
}
