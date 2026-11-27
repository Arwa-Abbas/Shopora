"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { apiFetch, clearSession, readSession, saveSession, subscribeSession, type SessionUser } from "@/lib/api";

type AuthState = {
  /** False until the browser's stored session has been read (avoids a signed-out flash). */
  ready: boolean;
  user: SessionUser | null;
  login: (email: string, password: string) => Promise<void>;
  register: (details: RegisterDetails) => Promise<void>;
  logout: () => void;
};

export type RegisterDetails = {
  first_name: string;
  last_name: string;
  email: string;
  password: string;
  confirm_password: string;
};

const Context = createContext<AuthState | null>(null);

type LoginResponse = { token: string; expires_in: number; user: SessionUser };

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<SessionUser | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const sync = () => setUser(readSession()?.user ?? null);
    const frame = window.requestAnimationFrame(() => {
      sync();
      setReady(true);
    });
    const unsubscribe = subscribeSession(sync);
    return () => {
      window.cancelAnimationFrame(frame);
      unsubscribe();
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const result = await apiFetch<LoginResponse>("/api/auth/login", { method: "POST", json: { email, password } });
    saveSession(result.token, result.user, result.expires_in);
  }, []);

  const register = useCallback(async (details: RegisterDetails) => {
    const result = await apiFetch<LoginResponse>("/api/auth/register", { method: "POST", json: details });
    saveSession(result.token, result.user, result.expires_in);
  }, []);

  const logout = useCallback(() => clearSession(), []);

  return <Context.Provider value={{ ready, user, login, register, logout }}>{children}</Context.Provider>;
}

export function useAuth() {
  const value = useContext(Context);
  if (!value) throw new Error("AuthProvider is missing");
  return value;
}
