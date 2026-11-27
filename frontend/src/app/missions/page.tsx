"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-store";
import { RequireAuth } from "@/components/require-auth";
import { ApiError, apiFetch } from "@/lib/api";

type Mission = { id: string; title: string; brief: string | null; status: string; constraints: Record<string, unknown>; created_at: string };
const STATUSES = ["draft", "active", "paused", "done"];

function chips(constraints: Record<string, unknown>): string[] {
  return Object.entries(constraints).map(([key, value]) => `${key.replace("_", " ")}: ${Array.isArray(value) ? value.join(", ") : String(value)}`);
}

function MissionsView() {
  const router = useRouter();
  const [missions, setMissions] = useState<Mission[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [brief, setBrief] = useState("");
  const [minPrice, setMinPrice] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [minRating, setMinRating] = useState("");

  const load = useCallback(async () => {
    try {
      setMissions(await apiFetch<Mission[]>("/api/missions"));
      setError(null);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not load missions.");
    }
  }, []);
  useEffect(() => {
    const frame = window.requestAnimationFrame(() => void load());
    return () => window.cancelAnimationFrame(frame);
  }, [load]);

  async function create(event: FormEvent) {
    event.preventDefault();
    const constraints: Record<string, number> = {};
    if (minPrice) constraints.min_price = Number(minPrice);
    if (maxPrice) constraints.max_price = Number(maxPrice);
    if (minRating) constraints.min_rating = Number(minRating);
    try {
      await apiFetch("/api/missions", { method: "POST", json: { title, brief: brief || null, status: "active", constraints } });
      setTitle(""); setBrief(""); setMinPrice(""); setMaxPrice(""); setMinRating("");
      await load();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not create the mission.");
    }
  }

  async function setStatus(mission: Mission, status: string) {
    try {
      await apiFetch(`/api/missions/${mission.id}`, { method: "PATCH", json: { status } });
      await load();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not update the mission.");
    }
  }

  async function remove(mission: Mission) {
    try {
      await apiFetch(`/api/missions/${mission.id}`, { method: "DELETE" });
      await load();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not delete the mission.");
    }
  }

  function searchInChat(mission: Mission) {
    const c = mission.constraints;
    const brief = mission.brief?.trim() ?? "";
    const title = mission.title.trim();
    // Keep the title (it names the item, e.g. "Summer dress") and add the brief unless it repeats it.
    const parts = [brief.toLowerCase().includes(title.toLowerCase()) ? brief : [title, brief].filter(Boolean).join(", ")];
    if (typeof c.min_price === "number" && typeof c.max_price === "number") parts.push(`between $${c.min_price} and $${c.max_price}`);
    else if (typeof c.max_price === "number") parts.push(`under $${c.max_price}`);
    else if (typeof c.min_price === "number") parts.push(`over $${c.min_price}`);
    if (typeof c.min_rating === "number") parts.push(`${c.min_rating}+ stars`);
    try { window.sessionStorage.setItem("shopora-prefill", parts.join(" ")); } catch { /* optional convenience */ }
    router.push("/chat");
  }

  return (
    <div className="page-wrap">
      <header className="page-head"><h2>Missions</h2><p className="muted-line">Shopping goals with a brief and hard limits. Missions are your own notes; the assistant never changes them.</p></header>
      {error && <p className="notice error" role="alert">{error}</p>}
      <form className="field-list mission-form" onSubmit={(event) => void create(event)}>
        <div className="field"><label htmlFor="m-title">Title</label><input id="m-title" value={title} onChange={(event) => setTitle(event.target.value)} required maxLength={200} placeholder="Summer wedding outfit" /></div>
        <div className="field"><label htmlFor="m-brief">Brief</label><input id="m-brief" value={brief} onChange={(event) => setBrief(event.target.value)} maxLength={2000} placeholder="Light linen dress, neutral colors" /></div>
        <div className="field-row">
          <div className="field"><label htmlFor="m-min">Min price</label><input id="m-min" type="number" min="0" value={minPrice} onChange={(event) => setMinPrice(event.target.value)} /></div>
          <div className="field"><label htmlFor="m-max">Max price</label><input id="m-max" type="number" min="0" value={maxPrice} onChange={(event) => setMaxPrice(event.target.value)} /></div>
          <div className="field"><label htmlFor="m-rating">Min rating</label><input id="m-rating" type="number" min="1" max="5" step="0.5" value={minRating} onChange={(event) => setMinRating(event.target.value)} /></div>
        </div>
        <button className="btn btn-primary" type="submit">Create mission</button>
      </form>
      {missions.length === 0 && !error && <div className="empty-state"><span className="state-glyph" aria-hidden="true">🎯</span><strong>No missions yet</strong><p>Create one above to keep a goal and its limits in one place.</p></div>}
      <ul className="row-list">
        {missions.map((mission) => (
          <li className="row-card column" key={mission.id}>
            <div className="row-main"><strong>{mission.title}</strong>{mission.brief && <small>{mission.brief}</small>}<div className="pill-row">{chips(mission.constraints).map((chip) => <span className="pill" key={chip}>{chip}</span>)}</div></div>
            <div className="row-actions">
              <select aria-label={`Status of ${mission.title}`} value={mission.status} onChange={(event) => void setStatus(mission, event.target.value)}>{STATUSES.map((status) => <option key={status}>{status}</option>)}</select>
              <button className="btn btn-primary" onClick={() => searchInChat(mission)}>Search in chat</button>
              <button className="btn btn-danger" onClick={() => void remove(mission)}>Delete</button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function MissionsPage() {
  const { ready } = useAuth();
  if (!ready) return null;
  return <RequireAuth title="missions"><MissionsView /></RequireAuth>;
}
