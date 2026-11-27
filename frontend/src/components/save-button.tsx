"use client";

import { useRouter } from "next/navigation";

import { useAuth } from "@/components/auth-store";
import { useSaved } from "@/components/saved-store";

/** Heart toggle. Signed-out visitors are taken to sign in instead of failing quietly. */
export function SaveButton({ asin, floating = false }: { asin: string; floating?: boolean }) {
  const { user } = useAuth();
  const { ids, toggle } = useSaved();
  const router = useRouter();
  const saved = ids.has(asin);
  return (
    <button
      type="button"
      className={`save-btn${saved ? " on" : ""}${floating ? " floating" : ""}`}
      aria-pressed={saved}
      aria-label={saved ? "Remove from saved items" : "Save this item"}
      title={user ? (saved ? "Saved — click to remove" : "Save for later") : "Sign in to save items"}
      onClick={(event) => {
        event.stopPropagation();
        if (!user) router.push("/login");
        else void toggle(asin);
      }}
    >
      <span aria-hidden="true">{saved ? "♥" : "♡"}</span>
      <span className="save-label">{saved ? "Saved" : "Save"}</span>
    </button>
  );
}
