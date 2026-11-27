# Demo script

A walkthrough of every feature in the order that tells the story. About 10 minutes.

**Setup.** Backend and frontend running, the catalog imported, `.env` configured. Sign in as
**Arwa** (`arwa@gmail.com`, password in `.env.example`) so memory, cart and saved items work. If
you have a Gemini key, set `LLM_PROVIDER=gemini`; everything also runs without one.

Keep the **trace panel** open: it shows which agents ran for each message.

## 1. The Router activates only what a message needs

1. `hi` → smalltalk. Trace: router, response. No database.
2. `show me comfortable sneakers` → the assistant asks **catalog or live web?** Click
   **Search Amazon dataset catalog**. Trace: router, catalog, response. Product cards appear.
3. `which running shoes should I buy under $60?` → the ranked path. Trace: router, catalog,
   **budget and review in parallel**, recommendation, response. Each pick shows its score
   breakdown, what reviewers praised and complained about, and a list of what was ruled out.

## 2. Budget and reviews are enforced

4. Look at the ranked picks: nothing is over $60, and a perfect-review product over budget is
   excluded rather than ranked.
5. `cheaper ones` → the follow-up keeps its subject (running shoes) and searches the catalog again without re-asking where to look.

## 3. Comparison, in chat

6. `compare the first and second` → a side-by-side card: price, rating, review quality,
   verified purchases, what reviewers praise and complain about. The best cell per row is marked,
   trade-offs are written out, and anything missing says "Not available".
7. `compare red dress vs blue dress` → products named in the message are looked up in the
   catalog and compared.

## 4. Memory, learned from the conversation

8. `I wear size M` → "Got it, I saved this to your profile". Open **Memory** to see it.
9. `my budget is usually $60`, then `show me jackets from the catalog` → the trace's router
   event shows the stored budget applied. Then `show me jackets under $25` → the explicit
   budget wins.
10. `forget my budget` → removed; the next search no longer applies it.
11. `find me size M jeans` → still a **search**, not a memory statement.

## 5. Saved items and the approval-gated cart

12. `save the first one`, `save all of them`, `show my saved items` → saved immediately
    (bookmarks need no approval). Open **Saved**.
13. `add the first one to my cart` → an **approval card** appears and the cart is **unchanged**.
    Open **Cart** to confirm it is empty, go back and click **Approve**. The item is now in the
    cart. Repeat and click **Decline**: nothing changes.
14. `add all of them to my cart` → "Cart changes need your approval one item at a time."
15. Sign out, sign in as **Guest**: Arwa's chats, cart and saved items are not visible.

## 6. Live web discovery

16. `find me a wedding dress under 100 dollars`, choose **Search live web stores**. Cards link to
    the stores, with chips for rating and "$X under budget". Over-budget results are left out
    by the Budget agent. Cards with no rating say "No rating found": a search result has no
    review text, so the Review agent cannot run (ADR-028).

## 7. MCP

17. Start the MCP server (`python -m backend.mcp.server`) and connect an MCP client (see
    `docs/mcp.md`). List the tools: five read-only catalog tools and the account tools. With
    `SHOPORA_MCP_TOKEN` set, `prepare_cart_action` returns a preview and changes nothing;
    `commit_cart_action` applies it once and refuses a wrong token or a replay.
18. In the trace, the Catalog agent's tool call is marked `via: mcp`.

## 8. Evaluation

19. `python -m backend.pipelines.evaluation.run` → the summary table for all seven proposal
    criteria, with per-case detail in `docs/evaluation/results.md`.

## If something looks off

- **No web results:** `pip install ddgs`, restart the backend, check `WEB_SEARCH_ENABLED=true`.
- **Nothing happens on cart or save:** you are signed out; use the login page.
- **Empty results:** the catalog is not imported; see the dataset section of the README.
