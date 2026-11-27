"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/components/auth-store";
import { CartApprovalPanel, useCartApproval, type CartData } from "@/components/cart-approval";
import { ProductThumb } from "@/components/product-thumb";
import { RequireAuth } from "@/components/require-auth";
import { ApiError, apiFetch } from "@/lib/api";
import { formatPrice } from "@/lib/format";

function CartView() {
  const [cart, setCart] = useState<CartData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setCart(await apiFetch<CartData>("/api/cart"));
      setError(null);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not load your cart.");
    }
  }, []);
  useEffect(() => {
    const frame = window.requestAnimationFrame(() => void load());
    return () => window.cancelAnimationFrame(frame);
  }, [load]);

  const approval = useCartApproval(() => void load());
  const empty = cart !== null && cart.items.length === 0;

  return (
    <div className="page-wrap wide">
      <header className="page-head">
        <h2>Shopping cart{cart && cart.item_count > 0 && <span className="count-badge">{cart.item_count}</span>}</h2>
        <p className="muted-line">Every change is previewed first and only applied when you approve it.</p>
      </header>
      {error && <p className="notice error" role="alert">{error}</p>}
      <CartApprovalPanel state={approval} />

      {empty && (
        <div className="empty-state">
          <span className="state-glyph" aria-hidden="true">🛍</span>
          <strong>Your cart is empty</strong>
          <p>Ask the assistant to add something, or add one of your saved items.</p>
          <div className="row-actions"><Link className="btn btn-primary" href="/chat">Start shopping</Link><Link className="btn" href="/saved">View saved items</Link></div>
        </div>
      )}

      {cart && cart.items.length > 0 && (
        <div className="cart-layout">
          <ul className="cart-lines">
            {cart.items.map((line) => (
              <li className="cart-line" key={line.parent_asin}>
                <ProductThumb url={line.image_url} title={line.title} />
                <div className="cart-line-body">
                  <strong className="cart-line-title" title={line.title}>{line.title}</strong>
                  <small>{line.store ?? "Unknown store"}{line.main_category && ` · ${line.main_category}`}</small>
                  {line.average_rating != null && <small>★ {line.average_rating.toFixed(1)}</small>}
                  <div className="cart-line-controls">
                    <div className="stepper" role="group" aria-label={`Quantity of ${line.title}`}>
                      <button disabled={approval.busy || line.quantity <= 1} aria-label="Decrease quantity" onClick={() => void approval.propose({ action: "set_quantity", parent_asin: line.parent_asin, quantity: line.quantity - 1 })}>−</button>
                      <span>{line.quantity}</span>
                      <button disabled={approval.busy} aria-label="Increase quantity" onClick={() => void approval.propose({ action: "set_quantity", parent_asin: line.parent_asin, quantity: line.quantity + 1 })}>＋</button>
                    </div>
                    <button className="link-btn" disabled={approval.busy} onClick={() => void approval.propose({ action: "remove", parent_asin: line.parent_asin })}>Remove</button>
                  </div>
                </div>
                <div className="cart-line-price">
                  <strong>{line.price_unknown ? "Price not recorded" : formatPrice(line.line_total)}</strong>
                  {!line.price_unknown && line.quantity > 1 && <small>{formatPrice(line.historical_price)} each</small>}
                </div>
              </li>
            ))}
          </ul>

          <aside className="cart-summary" aria-label="Order summary">
            <h3>Order summary</h3>
            <dl>
              <div><dt>Items ({cart.item_count})</dt><dd>{formatPrice(cart.total_historical_price)}</dd></div>
              <div><dt>Shipping</dt><dd>Not applicable</dd></div>
              <div className="total"><dt>Estimated total</dt><dd>{formatPrice(cart.total_historical_price)}</dd></div>
            </dl>
            {cart.unpriced_items > 0 && <p className="muted-line">{cart.unpriced_items} item(s) have no recorded price and are not counted.</p>}
            <p className="muted-line">{cart.price_note}</p>
            <button className="btn btn-primary" disabled title="Shopora has no checkout">Checkout unavailable</button>
            <button className="link-btn" disabled={approval.busy} onClick={() => void approval.propose({ action: "clear" })}>Clear cart</button>
          </aside>
        </div>
      )}
    </div>
  );
}

export default function CartPage() {
  const { ready } = useAuth();
  if (!ready) return null;
  return <RequireAuth title="your cart"><CartView /></RequireAuth>;
}
