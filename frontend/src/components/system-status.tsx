"use client";

import { useEffect, useState } from "react";

type Health = { status: "ok" | "degraded"; components: Record<string, { status: "ok" | "error"; detail: string }> };
const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function SystemStatus() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch(`${baseUrl}/api/health`, { signal: controller.signal, cache: "no-store" })
      .then((response) => { if (!response.ok) throw new Error("Unavailable"); return response.json() as Promise<Health>; })
      .then(setHealth)
      .catch((reason: unknown) => { if (!(reason instanceof DOMException && reason.name === "AbortError")) setError(true); });
    return () => controller.abort();
  }, []);
  const connected = health?.status === "ok";
  return <div className="connection-card"><div className="connection-heading"><span className={`connection-dot ${connected ? "connected" : ""}`} /><strong>{error ? "Backend offline" : health ? connected ? "Connected" : "Needs attention" : "Checking connection"}</strong></div><p>{error ? "Start the FastAPI server on port 8000." : health ? Object.values(health.components).map((item) => item.detail).join(" · ") : "Contacting the local API..."}</p></div>;
}
