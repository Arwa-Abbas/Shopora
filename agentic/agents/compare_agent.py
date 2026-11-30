"""Comparison agent.

The proposal promises "product comparison" inside the conversation. This agent lines up
products the shopper has already seen (or names) and says, from data alone, where each one
wins. It owns one capability: turning a handful of products into a side-by-side table with
the trade-offs spelled out.

Agentic shape:
- The Router sends ``compare`` here; no ranking, budget or catalog fan-out runs.
- Subjects come from what the user actually saw last turn ("compare the first and third",
  "compare these") or from names in the message ("compare red dress vs blue dress"), the
  latter resolved with the same catalog tool the Catalog agent uses.
- Review evidence is read with the Review agent's own deterministic analysis, so a quality
  score in a comparison is the same number a recommendation would use.
- Everything is deterministic. Missing price, rating or reviews are shown as missing, never
  inferred, and a "winner" is only declared among products that actually have the data.
"""

from __future__ import annotations

import re
from typing import Any

from agentic.agents import cart_rules
from agentic.analysis.reviews import analyze_reviews
from agentic.observability.trace import NodeTrace
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import ShoppingState
from backend.app.services.catalog import find_title_match

NODE = "compare"
AGENT = "ComparisonAgent"

#: A comparison stays readable up to this many products.
MAX_COMPARE = 4
MISSING = "Not available"

_LEADING = re.compile(
    r"^\s*(?:please\s+|can you\s+|could you\s+)?"
    r"(?:compare|comparison of|comparison between|difference between|which is better)"
    r"\s*[:,]?\s*",
    re.IGNORECASE,
)
_SPLIT = re.compile(r"\s+(?:vs\.?|versus|and|or|against)\s+|,\s*", re.IGNORECASE)
_FILLER = re.compile(r"^(?:the|a|an|these|those|them|both|two|2)$", re.IGNORECASE)
_ALL = re.compile(r"\b(all|these|those|them|both|everything|each other)\b", re.IGNORECASE)


def _price(candidate: dict[str, Any]) -> float | None:
    value = candidate.get("historical_price")
    return float(value) if isinstance(value, int | float) else None


def _money(value: float | None) -> str:
    return f"${value:,.2f}" if value is not None else MISSING


def _named_parts(message: str) -> list[str]:
    """Product names written in the message: "compare A vs B" -> ["A", "B"]."""
    text = _LEADING.sub("", message.strip().rstrip("?.! "))
    parts = [part.strip(" .'\"") for part in _SPLIT.split(text)]
    return [part for part in parts if len(part) >= 3 and not _FILLER.match(part)]


def _from_previous(
    message: str, previous: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], str]:
    """Pick the products the user means out of the list they last saw."""
    lowered = message.lower()
    indices = cart_rules._indices(lowered)  # noqa: SLF001 - shared ordinal parsing
    if indices:
        picks: list[dict[str, Any]] = []
        for position in indices:
            chosen = cart_rules._by_index(previous, position)  # noqa: SLF001
            if chosen is None:
                return [], "index_out_of_range"
            if chosen not in picks:
                picks.append(chosen)
        return picks[:MAX_COMPARE], "index"
    if _ALL.search(lowered) or len(_named_parts(message)) < 2:
        return previous[: min(len(previous), 3)], "top_of_last_results"
    return [], "no_match"


def _from_names(
    message: str, deps: AgentDeps
) -> tuple[list[dict[str, Any]], list[str]]:
    found: list[dict[str, Any]] = []
    not_found: list[str] = []
    for name in _named_parts(message)[:MAX_COMPARE]:
        rows, _ = deps.search_catalog(name, {}, 10)
        match = find_title_match(name, rows)
        if match and match not in found:
            found.append(match)
        else:
            not_found.append(name)
    return found, not_found


def _theme_names(analysis: dict[str, Any], polarity: str) -> list[str]:
    wanted = (
        (lambda t: t.get("sentiment", 0) >= 0.25)
        if polarity == "positive"
        else (lambda t: t.get("sentiment", 0) <= -0.25)
    )
    themes = [t for t in analysis.get("themes", []) if wanted(t)]
    themes.sort(key=lambda t: -int(t.get("mentions", 0)))
    return [str(t["aspect"]) for t in themes[:3]]


def _best(values: list[float | None], *, lowest: bool = False) -> int | None:
    """Index of the best value, or None when fewer than two products have the data."""
    known = [(v, i) for i, v in enumerate(values) if v is not None]
    if len(known) < 2:
        return None
    best_value = min(known)[0] if lowest else max(known)[0]
    winners = [i for v, i in known if v == best_value]
    return winners[0] if len(winners) == 1 else None  # a tie is not a win


def build_comparison(
    products: list[dict[str, Any]], analyses: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Side-by-side rows plus the winners and trade-offs, from data only."""
    prices = [_price(p) for p in products]
    ratings = [p.get("average_rating") for p in products]
    quality = [analyses.get(str(p.get("parent_asin")), {}).get("quality_score") for p in products]
    verified = [analyses.get(str(p.get("parent_asin")), {}).get("verified_ratio") for p in products]

    def cell_rating(p: dict[str, Any]) -> str:
        if p.get("average_rating") is None:
            return MISSING
        count = p.get("rating_number")
        suffix = f" ({count:,} ratings)" if isinstance(count, int) else ""
        return f"{float(p['average_rating']):.1f} / 5{suffix}"

    def cell_quality(p: dict[str, Any]) -> str:
        analysis = analyses.get(str(p.get("parent_asin")))
        if not analysis:
            return MISSING
        sampled, total = analysis.get("sampled_reviews", 0), analysis.get("total_reviews", 0)
        return f"{analysis['quality_score']:.2f} / 1 (read {sampled} of {total:,} reviews)"

    def cell_themes(p: dict[str, Any], polarity: str) -> str:
        analysis = analyses.get(str(p.get("parent_asin")))
        if not analysis:
            return MISSING
        names = _theme_names(analysis, polarity)
        return ", ".join(names) if names else "Nothing stands out"

    rows = [
        {
            "label": "Price",
            "values": [_money(v) for v in prices],
            "best": _best(prices, lowest=True),
        },
        {
            "label": "Rating",
            "values": [cell_rating(p) for p in products],
            "best": _best([float(r) if r is not None else None for r in ratings]),
        },
        {
            "label": "Review quality",
            "values": [cell_quality(p) for p in products],
            "best": _best([float(q) if q is not None else None for q in quality]),
        },
        {
            "label": "Verified purchases",
            "values": [f"{v * 100:.0f}%" if v is not None else MISSING for v in verified],
            "best": None,
        },
        {
            "label": "Reviewers praise",
            "values": [cell_themes(p, "positive") for p in products],
            "best": None,
        },
        {
            "label": "Reviewers complain about",
            "values": [cell_themes(p, "negative") for p in products],
            "best": None,
        },
        {
            "label": "Store",
            "values": [str(p.get("store") or MISSING) for p in products],
            "best": None,
        },
    ]

    titles = [str(p.get("title") or "Unnamed product") for p in products]
    winners = {
        "cheapest": _best(prices, lowest=True),
        "highest_rated": _best([float(r) if r is not None else None for r in ratings]),
        "best_reviews": _best([float(q) if q is not None else None for q in quality]),
    }

    notes: list[str] = []
    cheapest, reviewed = winners["cheapest"], winners["best_reviews"]
    if cheapest is not None and reviewed is not None and cheapest != reviewed:
        saving = (prices[reviewed] or 0) - (prices[cheapest] or 0)
        notes.append(
            f"Trade-off: {_short(titles[cheapest])} costs {_money(saving)} less, but "
            f"{_short(titles[reviewed])} has the stronger review record."
        )
    elif cheapest is not None and cheapest == reviewed:
        notes.append(f"{_short(titles[cheapest])} is both the cheapest and the best reviewed.")
    missing_price = [_short(titles[i]) for i, v in enumerate(prices) if v is None]
    if missing_price:
        notes.append(f"No price in the dataset for: {', '.join(missing_price)}.")
    missing_reviews = [_short(titles[i]) for i, v in enumerate(quality) if v is None]
    if missing_reviews and len(missing_reviews) < len(products):
        notes.append(f"No review analysis for: {', '.join(missing_reviews)}.")

    # A grounded overall verdict. It is produced only when every compared
    # product has price, rating and review-quality data; missing evidence asks
    # the shopper to choose, rather than guessing.
    complete = [
        i
        for i, product in enumerate(products)
        if prices[i] is not None
        and ratings[i] is not None
        and quality[i] is not None
    ]
    missing = [
        _short(titles[i])
        for i in range(len(products))
        if i not in complete
    ]

    verdict: dict[str, Any]
    if len(complete) < 2 or missing:
        verdict = {
            "status": "needs_data",
            "missing": missing,
        }
    else:
        compared_prices = [prices[i] for i in complete]
        compared_ratings = [float(ratings[i]) for i in complete]
        compared_quality = [float(quality[i]) for i in complete]
        price_low, price_high = min(compared_prices), max(compared_prices)
        rating_low, rating_high = min(compared_ratings), max(compared_ratings)
        quality_low, quality_high = min(compared_quality), max(compared_quality)

        def affordability(price: float) -> float:
            if price_high == price_low:
                return 1.0
            return (price_high - price) / (price_high - price_low)

        def normalized(value: float, low: float, high: float) -> float:
            return 1.0 if high == low else (value - low) / (high - low)

        scored = [
            (
                i,
                0.35 * affordability(prices[i])
                + 0.25 * normalized(float(ratings[i]), rating_low, rating_high)
                + 0.40 * normalized(float(quality[i]), quality_low, quality_high),
            )
            for i in complete
        ]
        top_score = max(score for _, score in scored)
        tops = [i for i, score in scored if abs(score - top_score) < 1e-9]

        if len(tops) != 1:
            verdict = {
                "status": "tie",
                "preferred_indices": tops,
            }
        else:
            preferred = tops[0]
            alternatives = [i for i in complete if i != preferred]
            tradeoffs: list[str] = []
            if cheapest is not None and cheapest != preferred:
                tradeoffs.append(f"{titles[cheapest]} costs less")
            if reviewed is not None and reviewed != preferred:
                tradeoffs.append(f"{titles[reviewed]} has the more reliable review record")
            elif winners["highest_rated"] is not None and winners["highest_rated"] != preferred:
                tradeoffs.append(f"{titles[winners['highest_rated']]} has the higher rating")

            summary = (
                f"Based on price, rating, and review quality, "
                f"{titles[preferred]} is the better value"
            )
            if tradeoffs and alternatives:
                summary += "; " + "; ".join(tradeoffs) + "."
            else:
                summary += "."
            verdict = {
                "status": "winner",
                "preferred_index": preferred,
                "summary": summary,
            }

    return {
        "status": "ok",
        "products": [
            {
                "parent_asin": p.get("parent_asin"),
                "title": titles[i],
                "store": p.get("store"),
                "image_url": p.get("image_url"),
                "historical_price": prices[i],
                "average_rating": p.get("average_rating"),
            }
            for i, p in enumerate(products)
        ],
        "rows": rows,
        "winners": {key: value for key, value in winners.items() if value is not None},
        "notes": notes,
        "verdict": verdict,
    }


def _short(title: str, limit: int = 48) -> str:
    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Compare node: shown or named products -> side-by-side comparison."""
    run_id = state.get("run_id", "")
    message = state.get("message", "")
    previous = [c for c in (state.get("previous_candidates") or []) if c.get("parent_asin")]
    trace = NodeTrace(run_id=run_id, node=NODE, agent=AGENT)

    products: list[dict[str, Any]] = []
    how = "none"
    indexed = bool(cart_rules._indices(message.lower()))  # noqa: SLF001
    if previous and (indexed or len(_named_parts(message)) < 2 or _ALL.search(message.lower())):
        products, how = _from_previous(message, previous)
    if not products and how != "index_out_of_range" and len(_named_parts(message)) >= 2:
        trace.add("tool_called", data={"tool": "search_catalog", "names": _named_parts(message)})
        try:
            products, not_found = _from_names(message, deps)
            how = "named"
            if not_found:
                names = ", ".join(not_found)
                return {
                    "comparison": {
                        "status": "not_found",
                        "names": not_found,
                        "names_text": names,
                    },
                    "trace": trace.finish(message=f"named products not found: {names}"),
                }
        except Exception as exc:  # noqa: BLE001 - tool boundary must not kill the turn
            trace.add(
                "tool_failed",
                status="error",
                message=f"{type(exc).__name__}: {exc}",
                data={"tool": "search_catalog"},
            )
            return {
                "comparison": {"status": "unavailable"},
                "trace": trace.finish(status="error", message="catalog lookup failed"),
                "degraded": ["catalog_unavailable"],
            }

    if how == "index_out_of_range":
        return {
            "comparison": {"status": "index_out_of_range", "shown": len(previous)},
            "trace": trace.finish(message="a requested position is not in the last results"),
        }
    if len(products) < 2:
        status = "nothing_shown" if not previous and not products else "need_two"
        return {
            "comparison": {"status": status},
            "trace": trace.finish(message=f"{len(products)} product(s); need at least two"),
        }

    products = products[:MAX_COMPARE]
    analyses: dict[str, dict[str, Any]] = {}
    degraded: list[str] = []
    if deps.reviews_enabled:
        trace.add(
            "tool_called",
            data={"tool": "get_product_reviews", "products": [p["parent_asin"] for p in products]},
        )
        for product in products:
            asin = str(product["parent_asin"])
            try:
                reviews, total = deps.get_reviews(asin, deps.review_sample_size)
            except Exception as exc:  # noqa: BLE001
                trace.add(
                    "tool_failed",
                    status="error",
                    message=f"{type(exc).__name__}: {exc}",
                    data={"tool": "get_product_reviews", "parent_asin": asin},
                )
                degraded.append("review_fetch_partial")
                continue
            if total:
                analyses[asin] = analyze_reviews(
                    parent_asin=asin,
                    reviews=reviews,
                    total_reviews=total,
                    aggregate_rating=product.get("average_rating"),
                    rating_number=product.get("rating_number"),
                ).to_dict()
        trace.add("tool_succeeded", data={"tool": "get_product_reviews", "analyzed": len(analyses)})
    else:
        degraded.append("reviews_unavailable")

    comparison = build_comparison(products, analyses)
    comparison["source"] = how
    return {
        "comparison": comparison,
        "trace": trace.finish(message=f"compared {len(products)} products ({how})"),
        "degraded": sorted(set(degraded)),
    }
