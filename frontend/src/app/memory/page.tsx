"use client";

import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/components/auth-store";
import { RequireAuth } from "@/components/require-auth";
import { ApiError, apiFetch } from "@/lib/api";
import { formatWhen } from "@/lib/format";

type Item = { key: string; value: unknown; source: string; updated_at: string };
type MemoryData = { allowed_keys: string[]; items: Item[] };

const LIST_KEYS = ["categories", "stores", "avoid", "sizes", "colors"];
const NUMBER_KEYS = ["max_price", "min_rating"];
const LABELS: Record<string, string> = {
  categories: "Categories", stores: "Stores", avoid: "Avoid", sizes: "Sizes", colors: "Colors",
  max_price: "Max price (USD)", min_rating: "Min rating (1-5)", style_notes: "Style notes",
};

function show(value: unknown): string {
  return Array.isArray(value) ? value.join(", ") : String(value ?? "");
}

function MemoryView() {
  const [data, setData] = useState<MemoryData | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const result = await apiFetch<MemoryData>("/api/memory");
      setData(result);
      setDrafts(Object.fromEntries(result.items.map((item) => [item.key, show(item.value)])));
      setError(null);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not load memory.");
    }
  }, []);
  useEffect(() => {
    const frame = window.requestAnimationFrame(() => void load());
    return () => window.cancelAnimationFrame(frame);
  }, [load]);

  async function save(key: string) {
    const raw = (drafts[key] ?? "").trim();
    let value: unknown = raw;
    if (LIST_KEYS.includes(key)) value = raw.split(",").map((part) => part.trim()).filter(Boolean);
    if (NUMBER_KEYS.includes(key)) {
      value = Number(raw);
      if (raw === "" || Number.isNaN(value)) { setError(`${LABELS[key]} must be a number.`); return; }
    }
    setSaving(key);
    setError(null);
    try {
      await apiFetch(`/api/memory/${key}`, { method: "PUT", json: { value } });
      await load();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not save.");
    } finally {
      setSaving(null);
    }
  }

  async function forget(key: string) {
    try {
      await apiFetch(`/api/memory/${key}`, { method: "DELETE" });
      await load();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not forget that.");
    }
  }

  async function forgetAll() {
    if (!window.confirm("Forget everything Shopora remembers about you?")) return;
    try {
      await apiFetch("/api/memory", { method: "DELETE" });
      await load();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not clear memory.");
    }
  }

  const stored = new Map((data?.items ?? []).map((item) => [item.key, item]));
  return (
    <div className="page-wrap">
      <header className="page-head">
        <h2>Memory</h2>
        <p className="muted-line">Only these preferences are remembered. They quietly fill in a price or rating limit for catalog searches, and anything you say in a message wins.</p>
      </header>
      {error && <p className="notice error" role="alert">{error}</p>}
      {data && (
        <div className="field-list">
          {data.allowed_keys.map((key) => {
            const item = stored.get(key);
            return (
              <div className="field" key={key}>
                <label htmlFor={`pref-${key}`}>{LABELS[key] ?? key}</label>
                <input
                  id={`pref-${key}`}
                  value={drafts[key] ?? ""}
                  maxLength={key === "style_notes" ? 300 : undefined}
                  placeholder={LIST_KEYS.includes(key) ? "comma, separated" : ""}
                  onChange={(event) => setDrafts({ ...drafts, [key]: event.target.value })}
                />
                <div className="row-actions">
                  <button className="btn btn-primary" disabled={saving === key} onClick={() => void save(key)}>Save</button>
                  {item && <button className="btn" onClick={() => void forget(key)}>Forget</button>}
                </div>
                {item && <small className="muted-line">Remembered from {item.source} · {formatWhen(item.updated_at)}</small>}
              </div>
            );
          })}
        </div>
      )}
      {data && data.items.length > 0 && <button className="btn btn-danger" onClick={() => void forgetAll()}>Forget everything</button>}
    </div>
  );
}

export default function MemoryPage() {
  const { ready } = useAuth();
  if (!ready) return null;
  return <RequireAuth title="memory"><MemoryView /></RequireAuth>;
}
