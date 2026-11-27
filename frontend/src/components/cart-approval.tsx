"use client";

import { useCallback, useState } from "react";

import { ApiError, apiFetch } from "@/lib/api";
import { formatPrice, formatWhen } from "@/lib/format";

export type CartPreview = {
  action: string;
  parent_asin: string | null;
  title: string | null;
  quantity_before: number;
  quantity_after: number;
  historical_price: number | null;
  price_unknown?: boolean;
  cart_item_count_after: number;
};

export type CartLine = {
  parent_asin: string;
  title: string;
  store: string | null;
  main_category?: string | null;
  image_url?: string | null;
  average_rating?: number | null;
  quantity: number;
  historical_price: number | null;
  line_total: number | null;
  price_unknown: boolean;
};

export type CartData = {
  items: CartLine[];
  item_count: number;
  total_historical_price: number;
  unpriced_items: number;
  price_note: string;
};

type Proposed = { action_id: string; preview: CartPreview; expires_at: string; approval_token: string };
type ProposeBody = { action: "add" | "remove" | "set_quantity" | "clear"; parent_asin?: string; quantity?: number };

/** One sentence saying exactly what an approval would do. */
export function describePreview(preview: CartPreview): string {
  const title = preview.title ?? "this product";
  switch (preview.action) {
    case "clear":
      return "Remove everything from your cart";
    case "remove":
      return `Remove ${title} from your cart`;
    case "set_quantity":
      return `Set ${title} to ${preview.quantity_after} in your cart`;
    default:
      return `Add ${Math.max(preview.quantity_after - preview.quantity_before, 1)} × ${title} to your cart`;
  }
}

/**
 * Propose -> review -> confirm, using the single-use token the server returns. There is no way
 * to change the cart from here without both calls, which is the whole point of the gate.
 */
export function useCartApproval(onApplied: () => void) {
  const [pending, setPending] = useState<Proposed | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const propose = useCallback(async (body: ProposeBody) => {
    setBusy(true);
    setError(null);
    try {
      setPending(await apiFetch<Proposed>("/api/cart/actions", { method: "POST", json: body }));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not prepare that change.");
    } finally {
      setBusy(false);
    }
  }, []);

  const confirm = useCallback(async () => {
    if (!pending) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch(`/api/cart/actions/${pending.action_id}/confirm`, {
        method: "POST",
        json: { token: pending.approval_token },
      });
      setPending(null);
      onApplied();
    } catch (reason) {
      if (reason instanceof ApiError && [404, 409, 410].includes(reason.status)) setPending(null);
      setError(reason instanceof ApiError ? reason.message : "Could not apply that change.");
    } finally {
      setBusy(false);
    }
  }, [pending, onApplied]);

  const cancel = useCallback(async () => {
    if (!pending) return;
    const id = pending.action_id;
    setPending(null);
    setError(null);
    try {
      await apiFetch(`/api/cart/actions/${id}/cancel`, { method: "POST" });
    } catch {
      /* An uncancelled proposal simply expires on the server. */
    }
  }, [pending]);

  return { pending, busy, error, propose, confirm, cancel };
}

export function CartApprovalPanel({
  state,
}: {
  state: ReturnType<typeof useCartApproval>;
}) {
  const { pending, busy, error, confirm, cancel } = state;
  if (!pending && !error) return null;
  return (
    <div className="approval-card" role="region" aria-label="Cart change awaiting approval">
      {pending && (
        <>
          <span className="approval-kicker">WAITING FOR YOUR APPROVAL</span>
          <strong className="approval-title">{describePreview(pending.preview)}</strong>
          <p className="approval-detail">
            {pending.preview.quantity_before} → {pending.preview.quantity_after} in cart
            {pending.preview.historical_price != null && <> · {formatPrice(pending.preview.historical_price)} each (historical)</>}
            {pending.preview.price_unknown && <> · price not recorded</>}
          </p>
          <p className="approval-fine">Nothing changes until you approve. Expires {formatWhen(pending.expires_at)}. There is no checkout.</p>
          <div className="approval-actions">
            <button className="btn btn-primary" onClick={() => void confirm()} disabled={busy}>
              {busy ? "Applying…" : "Approve"}
            </button>
            <button className="btn" onClick={() => void cancel()} disabled={busy}>Decline</button>
          </div>
        </>
      )}
      {error && <p className="notice error" role="alert">{error}</p>}
    </div>
  );
}
