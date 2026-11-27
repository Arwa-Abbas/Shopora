"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { useAuth } from "@/components/auth-store";
import { ApiError, apiFetch } from "@/lib/api";

export type SavedItem = {
  parent_asin: string;
  title: string;
  store: string | null;
  main_category: string | null;
  historical_price: number | null;
  price_unknown: boolean;
  average_rating: number | null;
  rating_number: number | null;
  image_url: string | null;
  saved_at: string;
};

type SavedState = {
  items: SavedItem[];
  ids: Set<string>;
  loading: boolean;
  error: string | null;
  toggle: (asin: string) => Promise<void>;
  refresh: () => Promise<void>;
};

const Context = createContext<SavedState | null>(null);

export function SavedProvider({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth();
  const [items, setItems] = useState<SavedItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setItems(await apiFetch<SavedItem[]>("/api/saved"));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not load saved items.");
    } finally {
      setLoading(false);
    }
  }, []);

  const userId = user?.id ?? null;
  useEffect(() => {
    if (!ready) return;
    const frame = window.requestAnimationFrame(() => {
      if (userId) void refresh();
      else setItems([]);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [ready, userId, refresh]);

  const ids = useMemo(() => new Set(items.map((item) => item.parent_asin)), [items]);

  const toggle = useCallback(
    async (asin: string) => {
      setError(null);
      try {
        if (ids.has(asin)) {
          await apiFetch(`/api/saved/${asin}`, { method: "DELETE" });
          setItems((current) => current.filter((item) => item.parent_asin !== asin));
        } else {
          const saved = await apiFetch<SavedItem>(`/api/saved/${asin}`, { method: "PUT" });
          setItems((current) => [saved, ...current.filter((item) => item.parent_asin !== asin)]);
        }
      } catch (reason) {
        setError(reason instanceof ApiError ? reason.message : "Could not update saved items.");
      }
    },
    [ids],
  );

  return <Context.Provider value={{ items, ids, loading, error, toggle, refresh }}>{children}</Context.Provider>;
}

export function useSaved() {
  const value = useContext(Context);
  if (!value) throw new Error("SavedProvider is missing");
  return value;
}
