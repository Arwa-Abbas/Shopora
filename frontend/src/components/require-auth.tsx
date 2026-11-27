"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { useAuth } from "@/components/auth-store";

/** Renders its children only for a signed-in user; otherwise explains why and offers sign-in. */
export function RequireAuth({ title, children }: { title: string; children: ReactNode }) {
  const { ready, user } = useAuth();
  if (!ready) return <div className="page-wrap"><p className="muted-line">Loading…</p></div>;
  if (!user) {
    return (
      <div className="page-wrap">
        <div className="empty-state">
          <div className="state-glyph" aria-hidden="true">🔒</div>
          <h2>Sign in to use {title}</h2>
          <p>
            This part of Shopora belongs to your account, so it stays private to you. You can still search
            and chat as a guest.
          </p>
          <Link className="btn btn-primary" href="/login">Sign in</Link>
        </div>
      </div>
    );
  }
  return <>{children}</>;
}
