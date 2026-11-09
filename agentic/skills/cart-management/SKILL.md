---
name: cart-management
description: Prepare and commit cart changes behind a mandatory human approval gate, using server-validated, idempotent operations. Activate only for add/remove/view cart requests.
---

# When to use

Activate only when the user asks to view the cart or to add/remove/change an item. Any
state-changing cart action must pass through a prepare → approval → commit flow. Never treat
a recommendation or a comparison as permission to change the cart.

# Procedure

1. **View**: read the current cart through the cart tool (read-only) and return its contents.
2. **Prepare** (`prepare_cart_action`): validate the product exists, the quantity is a
   positive integer, and the acting user is authenticated. Return a *pending* command with a
   single-use, expiring approval token. This step never mutates the cart.
3. **Interrupt**: hand control back to the user for explicit confirmation (LangGraph
   interrupt/resume). Surface what will change and wait.
4. **Commit** (`commit_cart_action`): only on an approval decision that matches the pending
   token, perform the validated, idempotent mutation server-side, then confirm the result.

# Rules

- No cart write ever happens without an explicit user approval tied to a valid, unexpired,
  single-use token.
- All mutations are server-authorized and idempotent; a replayed commit must not double-add.
- Validate quantity and product identity server-side; never trust model-supplied IDs blindly.
- There is no checkout or payment in scope — do not simulate purchases, prices paid, or orders.
- On rejection, cancel the pending command cleanly and leave the cart unchanged.

# Output

A `CartCommand` result: the committed or cancelled action, the resulting cart summary, and
the approval/command IDs, written to shared state and the trace.
