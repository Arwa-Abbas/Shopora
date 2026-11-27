"use client";

import Link from "next/link";

import { useAuth } from "@/components/auth-store";
import { CartApprovalPanel, useCartApproval } from "@/components/cart-approval";
import { ProductThumb } from "@/components/product-thumb";
import { RequireAuth } from "@/components/require-auth";
import { useSaved } from "@/components/saved-store";
import { formatPrice } from "@/lib/format";

function SavedView() {
  const { items, loading, error, toggle } = useSaved();
  const approval = useCartApproval(() => undefined);
  return (
    <div className="page-wrap wide">
      <header className="page-head">
        <h2>Saved items{items.length > 0 && <span className="count-badge">{items.length}</span>}</h2>
        <p className="muted-line">Products you kept for later. Adding one to the cart still needs your approval.</p>
      </header>
      {error && <p className="notice error" role="alert">{error}</p>}
      <CartApprovalPanel state={approval} />
      {loading && items.length === 0 && <p className="muted-line">Loading…</p>}
      {!loading && items.length === 0 && !error && (
        <div className="empty-state">
          <span className="state-glyph" aria-hidden="true">♡</span>
          <strong>Nothing saved yet</strong>
          <p>Use the Save button on any product in Discover or in chat.</p>
          <Link className="btn btn-primary" href="/discover">Browse the catalog</Link>
        </div>
      )}
      <div className="saved-grid">
        {items.map((item) => (
          <article className="saved-card" key={item.parent_asin}>
            <div className="saved-media">
              <ProductThumb url={item.image_url} title={item.title} className="tall" />
              <button className="remove-chip" aria-label={`Remove ${item.title} from saved`} title="Remove from saved" onClick={() => void toggle(item.parent_asin)}>×</button>
            </div>
            <div className="saved-body">
              <span className="product-category">{item.main_category ?? "Fashion"}</span>
              <strong className="saved-title" title={item.title}>{item.title}</strong>
              <small>{item.store ?? "Unknown store"}</small>
              <div className="saved-meta">
                <strong>{formatPrice(item.historical_price)}</strong>
                {item.average_rating != null && <span>★ {item.average_rating.toFixed(1)} <small>({(item.rating_number ?? 0).toLocaleString()})</small></span>}
              </div>
              <button className="btn btn-primary full" disabled={approval.busy} onClick={() => void approval.propose({ action: "add", parent_asin: item.parent_asin, quantity: 1 })}>Add to cart</button>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}

export default function SavedPage() {
  const { ready } = useAuth();
  if (!ready) return null;
  return <RequireAuth title="saved items"><SavedView /></RequireAuth>;
}
