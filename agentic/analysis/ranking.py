"""Deterministic top-k ranking.

This is where the proposal's Recommendation agent "combines product relevance,
budget, ratings/reviews and user preferences to rank and return top-k". The
combination is arithmetic in code, for three reasons:

1. **Hard constraints must hold.** A budget ceiling is not a preference to be
   outweighed by a glowing review score. Constraints filter *before* scoring,
   so no soft signal can smuggle an over-budget product into the results.
2. **Ranking must be reproducible.** The same state must always produce the
   same order, or Precision@K and recommendation-quality evaluation measure
   nothing. A model asked to "pick the best" cannot offer that.
3. **Explanations must be honest.** Each pick carries the `score_components`
   that produced its position, so the narration the LLM writes afterwards is
   grounded in the real reason the item ranked where it did.

The LLM's only job downstream is turning these components into prose.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from agentic.analysis.budget import PRICE_UNKNOWN

#: Reason codes for a candidate removed by a hard constraint.
EXCLUDED_OVER_BUDGET = "over_budget"
EXCLUDED_BELOW_MINIMUM = "below_minimum"
EXCLUDED_PRICE_UNKNOWN = "price_unknown_with_budget"
EXCLUDED_BELOW_MIN_RATING = "below_min_rating"

#: Neutral preference score when there is nothing to match against, so an
#: absent preference neither rewards nor punishes a candidate.
NEUTRAL_PREFERENCE = 0.5


@dataclass(frozen=True)
class RankingWeights:
    """Weights for the final score.

    Configuration chosen once and recorded, not invented per request, so an
    evaluation run can compare weightings. They sum to 1.0.
    """

    relevance: float = 0.35
    review_quality: float = 0.30
    affordability: float = 0.20
    preference_match: float = 0.15

    def total(self) -> float:
        return self.relevance + self.review_quality + self.affordability + self.preference_match

    def to_dict(self) -> dict[str, float]:
        return {
            "relevance": self.relevance,
            "review_quality": self.review_quality,
            "affordability": self.affordability,
            "preference_match": self.preference_match,
        }


DEFAULT_WEIGHTS = RankingWeights()


@dataclass
class RankedCandidate:
    """One ranked pick with the components that put it there."""

    parent_asin: str
    candidate: dict[str, Any]
    score: float
    score_components: dict[str, float]
    evidence_refs: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = dict(self.candidate)
        payload.update(
            {
                "parent_asin": self.parent_asin,
                "score": round(self.score, 4),
                "score_components": {
                    key: round(value, 4) for key, value in self.score_components.items()
                },
                "evidence_refs": list(self.evidence_refs),
                "labels": list(self.labels),
                "reasons": list(self.reasons),
            }
        )
        return payload


@dataclass
class RecommendationResult:
    """The Recommendation agent's contract, written to shared state."""

    candidates: list[RankedCandidate] = field(default_factory=list)
    excluded: list[dict[str, Any]] = field(default_factory=list)
    sort_method: str = "weighted_deterministic_v1"
    weights: dict[str, float] = field(default_factory=dict)
    data_freshness: str = "Amazon Reviews 2023 dataset snapshot; prices and ratings are historical."
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidates": [item.to_dict() for item in self.candidates],
            "excluded": list(self.excluded),
            "sort_method": self.sort_method,
            "weights": dict(self.weights),
            "data_freshness": self.data_freshness,
            "notes": list(self.notes),
        }


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _relevance(index: int, total: int) -> float:
    """Positional relevance from the retrieval order, best first.

    The catalog tool's own ``score`` is rank-derived (``1/rank``), which decays
    too sharply to weight against the other components, so position is used
    directly with a linear decay. Rank 1 of 8 scores 1.0; rank 8 scores 0.125.
    """
    if total <= 0:
        return 0.0
    return max(0.0, min(1.0, (total - index) / total))


def _preference_match(
    candidate: dict[str, Any],
    preferences: dict[str, Any] | None,
    search_query: str,
) -> tuple[float, list[str]]:
    """Match a candidate against stored preferences, then the query as a hint.

    Returns the score and the human-readable reasons behind it. Preferences are
    the Phase 8 memory contract; until they are populated this falls back to
    query-token overlap, which is a hint, not a preference.
    """
    reasons: list[str] = []
    prefs = preferences or {}
    haystack = " ".join(
        str(candidate.get(key) or "") for key in ("title", "main_category", "store")
    ).lower()

    liked_categories = [str(c).lower() for c in (prefs.get("categories") or [])]
    liked_stores = [str(s).lower() for s in (prefs.get("stores") or [])]
    style_note = str(prefs.get("style_notes") or "").lower()
    avoided = [str(a).lower() for a in (prefs.get("avoid") or [])]

    if avoided and any(term and term in haystack for term in avoided):
        reasons.append("matches something you asked to avoid")
        return 0.0, reasons

    if liked_categories or liked_stores or style_note:
        hits = 0
        wanted = 0
        if liked_categories and any(term and term in haystack for term in liked_categories):
            hits += 1
            reasons.append("matches a preferred category")
        if liked_stores and any(term and term in haystack for term in liked_stores):
            hits += 1
            reasons.append("matches a preferred store")
        if style_note:
            style_terms = [
                term for term in re.findall(r"[a-z]+", style_note)
                if len(term) > 2
            ]
            if style_terms and any(term in haystack for term in style_terms):
                hits += 1
                reasons.append("matches a remembered style preference")
        wanted = (
            (1 if liked_categories else 0)
            + (1 if liked_stores else 0)
            + (1 if style_note else 0)
        )
        return (hits / wanted if wanted else NEUTRAL_PREFERENCE), reasons

    tokens = [token for token in search_query.lower().split() if len(token) > 2]
    if not tokens:
        return NEUTRAL_PREFERENCE, reasons
    overlap = sum(1 for token in tokens if token in haystack)
    if overlap:
        reasons.append(f"title matches {overlap} of your search terms")
    # Blend toward neutral: query overlap is weak evidence of preference.
    return NEUTRAL_PREFERENCE + (0.5 * overlap / len(tokens)), reasons


def rank_candidates(
    *,
    candidates: list[dict[str, Any]],
    budget_assessment: dict[str, Any] | None = None,
    review_analyses: dict[str, Any] | None = None,
    constraints: dict[str, Any] | None = None,
    preferences: dict[str, Any] | None = None,
    search_query: str = "",
    top_k: int = 5,
    weights: RankingWeights = DEFAULT_WEIGHTS,
    exclude_unknown_price: bool = True,
) -> RecommendationResult:
    """Apply hard constraints, score what survives, return an ordered top-k."""
    constraints = constraints or {}
    budget = budget_assessment or {}
    budget_entries = budget.get("candidates", {}) or {}
    reviews = review_analyses or {}

    has_budget_ceiling = _as_float(constraints.get("max_price")) is not None
    min_rating = _as_float(constraints.get("min_rating"))

    result = RecommendationResult(weights=weights.to_dict())

    survivors: list[dict[str, Any]] = []
    for candidate in candidates:
        asin = str(candidate.get("parent_asin") or "")
        if not asin:
            continue
        entry = budget_entries.get(asin, {})
        flag = entry.get("flag")
        price = _as_float(candidate.get("historical_price"))
        rating = _as_float(candidate.get("average_rating"))

        # -- hard constraints, before any scoring --------------------------
        if flag == "over_budget":
            result.excluded.append(
                {
                    "parent_asin": asin,
                    "title": candidate.get("title"),
                    "reason": EXCLUDED_OVER_BUDGET,
                    "detail": f"over budget by {entry.get('budget_gap')}",
                }
            )
            continue
        if flag == "below_minimum":
            result.excluded.append(
                {
                    "parent_asin": asin,
                    "title": candidate.get("title"),
                    "reason": EXCLUDED_BELOW_MINIMUM,
                    "detail": "below the stated minimum price",
                }
            )
            continue
        if price is None and has_budget_ceiling and exclude_unknown_price:
            # Cannot prove an unknown price respects a hard ceiling.
            result.excluded.append(
                {
                    "parent_asin": asin,
                    "title": candidate.get("title"),
                    "reason": EXCLUDED_PRICE_UNKNOWN,
                    "detail": "no price in the dataset, so it cannot be confirmed in budget",
                }
            )
            continue
        if min_rating is not None:
            if rating is None:
                result.excluded.append(
                    {
                        "parent_asin": asin,
                        "title": candidate.get("title"),
                        "reason": EXCLUDED_BELOW_MIN_RATING,
                        "detail": "no rating, so it cannot be confirmed to meet the minimum",
                    }
                )
                continue
            if rating < min_rating:
                result.excluded.append(
                    {
                        "parent_asin": asin,
                        "title": candidate.get("title"),
                        "reason": EXCLUDED_BELOW_MIN_RATING,
                        "detail": f"rated {rating} below the requested {min_rating}",
                    }
                )
                continue
        survivors.append(candidate)

    total = len(survivors)
    for index, candidate in enumerate(survivors):
        asin = str(candidate["parent_asin"])
        entry = budget_entries.get(asin, {})
        analysis = reviews.get(asin, {})

        relevance = _relevance(index, total)
        affordability = _as_float(entry.get("affordability"))
        review_quality = _as_float(analysis.get("quality_score"))
        preference, preference_reasons = _preference_match(candidate, preferences, search_query)

        labels: list[str] = []
        reasons: list[str] = list(preference_reasons)

        # An unknown price is scored neutrally, never 0.0: we do not know that
        # it is unaffordable, only that we cannot verify it. It is always
        # labelled so the shopper sees why.
        price_is_unknown = price is None or entry.get("flag") == PRICE_UNKNOWN
        if price_is_unknown:
            affordability = NEUTRAL_PREFERENCE
            labels.append("price_unknown")
            reasons.append("price is not recorded in the dataset")
        elif affordability is None:
            affordability = NEUTRAL_PREFERENCE
        if review_quality is None:
            # No review evidence: score neutrally and say so, rather than
            # assuming the product is good or bad.
            review_quality = NEUTRAL_PREFERENCE
            labels.append("no_review_evidence")
            reasons.append("no review evidence was available")
        else:
            if analysis.get("sampled_reviews") == 0:
                labels.append("no_review_evidence")
                reasons.append("aggregate rating exists, but no review text is available")
            confidence = _as_float(analysis.get("confidence")) or 0.0
            if confidence < 0.4:
                labels.append("low_review_confidence")
                reasons.append("few reviews back this rating")
            if analysis.get("cons"):
                aspects = ", ".join(sorted({c["aspect"] for c in analysis["cons"]}))
                reasons.append(f"reviewers raise concerns about {aspects}")
            if analysis.get("pros"):
                aspects = ", ".join(sorted({p["aspect"] for p in analysis["pros"]}))
                reasons.append(f"reviewers praise {aspects}")

        components = {
            "relevance": relevance,
            "review_quality": review_quality,
            "affordability": affordability,
            "preference_match": max(0.0, min(1.0, preference)),
        }
        score = (
            weights.relevance * components["relevance"]
            + weights.review_quality * components["review_quality"]
            + weights.affordability * components["affordability"]
            + weights.preference_match * components["preference_match"]
        ) / (weights.total() or 1.0)

        if entry.get("flag") == "within_budget":
            labels.append("within_budget")
            reasons.append(f"{entry.get('remaining_budget')} under your budget")

        result.candidates.append(
            RankedCandidate(
                parent_asin=asin,
                candidate=candidate,
                score=score,
                score_components=components,
                evidence_refs=list(analysis.get("evidence_refs", []) or [])[:5],
                labels=labels,
                reasons=reasons,
            )
        )

    # Deterministic order: weighted score, then review quality, then the strength
    # of the evidence, then the rating count, then the ASIN. This makes review
    # quality an explicit tie-breaker after the total weighted score and keeps
    # ordering stable across repeated runs.
    def review_quality(item: RankedCandidate) -> float:
        quality = _as_float((reviews.get(item.parent_asin, {}) or {}).get("quality_score"))
        return quality if quality is not None else NEUTRAL_PREFERENCE

    result.candidates.sort(
        key=lambda item: (
            -item.score,
            -review_quality(item),
            -(_as_float((reviews.get(item.parent_asin, {})).get("confidence")) or 0.0),
            -(_as_float(item.candidate.get("rating_number")) or 0.0),
            item.parent_asin,
        )
    )
    result.candidates = result.candidates[: max(1, top_k)]

    if result.excluded:
        result.notes.append(
            f"{len(result.excluded)} candidate(s) removed by hard constraints before ranking."
        )
    if not result.candidates:
        result.notes.append("No candidate satisfied every hard constraint.")
    return result
