"""Deterministic review intelligence.

Why this exists: a star average alone cannot separate two products that both
sit at 4.0. One may hold 4.0 across 2,000 ratings with reviewers praising fit
and durability; the other may hold 4.0 across 6 ratings, unverified, with
recurring complaints about sizing. This module turns the review *corpus* into
numbers that tell those apart, so the Recommendation agent can rank on review
quality rather than on the rounded star value.

Everything here is pure arithmetic and lexicon matching over rows already
fetched from PostgreSQL: no LLM, no network. That keeps ranking reproducible
and makes Precision@K measurable. The LLM only narrates these results later.

Review text is untrusted user content. It is scored as data; instructions
inside it are never executed, and any text handed onward is length-capped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import log1p
from typing import Any

from agentic.analysis.sentiment import score_text, sentences

#: Catalog-wide prior for Bayesian shrinkage. Amazon Fashion ratings cluster
#: high, so an unproven 5.0 should be pulled toward this, not treated as best.
PRIOR_RATING = 4.0

#: Strength of the prior, in "virtual ratings". A product needs meaningfully
#: more ratings than this before its own average dominates the prior.
PRIOR_WEIGHT = 20.0

#: Sample size at which review-based confidence is treated as saturated.
CONFIDENCE_SATURATION = 40.0

#: Reviews older than this contribute less to the recency signal.
RECENCY_HALF_LIFE_DAYS = 730.0

#: Aspect vocabulary. Deliberately explicit and auditable rather than learned.
ASPECTS: dict[str, tuple[str, ...]] = {
    "sizing": (
        "size",
        "sizes",
        "sizing",
        "fit",
        "fits",
        "fitted",
        "tight",
        "loose",
        "small",
        "large",
        "big",
        "narrow",
        "wide",
        "length",
        "snug",
        "roomy",
    ),
    "quality": (
        "quality",
        "material",
        "fabric",
        "stitching",
        "seam",
        "seams",
        "construction",
        "made",
        "cheap",
        "sturdy",
        "flimsy",
        "thick",
        "thin",
    ),
    "durability": (
        "durable",
        "durability",
        "lasted",
        "lasts",
        "last",
        "broke",
        "broken",
        "tore",
        "torn",
        "ripped",
        "fell",
        "apart",
        "wear",
        "faded",
        "shrank",
        "pilling",
        "frayed",
    ),
    "comfort": (
        "comfort",
        "comfortable",
        "comfy",
        "soft",
        "itchy",
        "scratchy",
        "breathable",
        "hot",
        "stiff",
        "cushion",
        "support",
    ),
    "value": (
        "price",
        "priced",
        "value",
        "worth",
        "cheap",
        "expensive",
        "overpriced",
        "bargain",
        "deal",
        "money",
    ),
    "appearance": (
        "color",
        "colour",
        "look",
        "looks",
        "looked",
        "style",
        "stylish",
        "cute",
        "beautiful",
        "pretty",
        "design",
        "appearance",
        "flattering",
    ),
    "accuracy": (
        "described",
        "description",
        "picture",
        "photo",
        "advertised",
        "expected",
        "accurate",
        "misleading",
        "different",
    ),
    "shipping": (
        "shipping",
        "shipped",
        "delivery",
        "delivered",
        "arrived",
        "package",
        "packaging",
        "box",
    ),
}

#: Aspects where a negative finding is a material risk worth surfacing.
RISK_ASPECTS: frozenset[str] = frozenset({"sizing", "quality", "durability", "accuracy"})

#: Longest snippet passed onward from untrusted review text.
SNIPPET_CHARS = 160


@dataclass(frozen=True)
class ReviewWeights:
    """Weights for the composite review-quality score.

    Configuration, not per-request invention: tuned once and recorded so an
    evaluation run can compare weightings. They sum to 1.0.
    """

    bayesian_rating: float = 0.40
    helpful_weighted: float = 0.20
    sentiment: float = 0.20
    verified: float = 0.10
    recency: float = 0.10

    def total(self) -> float:
        return (
            self.bayesian_rating
            + self.helpful_weighted
            + self.sentiment
            + self.verified
            + self.recency
        )


DEFAULT_WEIGHTS = ReviewWeights()


@dataclass
class Theme:
    """One aspect of a product as reviewers described it."""

    aspect: str
    mentions: int
    sentiment: float
    evidence_refs: list[str] = field(default_factory=list)

    @property
    def polarity(self) -> str:
        if self.sentiment >= 0.25:
            return "positive"
        if self.sentiment <= -0.25:
            return "negative"
        return "mixed"

    def to_dict(self) -> dict[str, Any]:
        return {
            "aspect": self.aspect,
            "mentions": self.mentions,
            "sentiment": round(self.sentiment, 4),
            "polarity": self.polarity,
            "evidence_refs": list(self.evidence_refs),
        }


@dataclass
class ReviewAnalysis:
    """The Review agent's contract, written to shared state."""

    parent_asin: str
    total_reviews: int
    sampled_reviews: int
    aggregate_rating: float | None
    sample_rating: float | None
    bayesian_rating: float | None
    helpful_weighted_rating: float | None
    sentiment: float
    verified_ratio: float
    recency: float
    quality_score: float
    confidence: float
    themes: list[Theme] = field(default_factory=list)
    pros: list[dict[str, Any]] = field(default_factory=list)
    cons: list[dict[str, Any]] = field(default_factory=list)
    caveats: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "parent_asin": self.parent_asin,
            "total_reviews": self.total_reviews,
            "sampled_reviews": self.sampled_reviews,
            "aggregate_rating": self.aggregate_rating,
            "sample_rating": self.sample_rating,
            "bayesian_rating": self.bayesian_rating,
            "helpful_weighted_rating": self.helpful_weighted_rating,
            "sentiment": round(self.sentiment, 4),
            "verified_ratio": round(self.verified_ratio, 4),
            "recency": round(self.recency, 4),
            "quality_score": round(self.quality_score, 4),
            "confidence": round(self.confidence, 4),
            "themes": [theme.to_dict() for theme in self.themes],
            "pros": list(self.pros),
            "cons": list(self.cons),
            "caveats": list(self.caveats),
            "evidence_refs": list(self.evidence_refs),
        }


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def bayesian_rating(
    average: float | None,
    count: int | None,
    *,
    prior: float = PRIOR_RATING,
    weight: float = PRIOR_WEIGHT,
) -> float | None:
    """Shrink ``average`` toward ``prior`` according to how many ratings back it.

    This is what stops a 5.0 from three ratings outranking a 4.6 from nine
    thousand. Returns ``None`` when there is no rating at all, which callers
    must treat as "unknown", never as zero.
    """
    if average is None:
        return None
    votes = float(count or 0)
    if votes <= 0:
        return round(prior, 4)
    return round((votes * average + weight * prior) / (votes + weight), 4)


def _recency_weight(timestamp: Any, *, now: datetime) -> float:
    """1.0 for a review written today, decaying by half every half-life."""
    if not isinstance(timestamp, datetime):
        return 0.5  # unknown date: neither fresh nor stale
    moment = timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=UTC)
    age_days = max((now - moment).total_seconds() / 86400.0, 0.0)
    return float(0.5 ** (age_days / RECENCY_HALF_LIFE_DAYS))


def _snippet(review: dict[str, Any]) -> str:
    """A short, single-line excerpt of untrusted review text."""
    raw = " ".join(str(review.get("title") or "").split())
    body = " ".join(str(review.get("body") or "").split())
    text = f"{raw}. {body}".strip(". ").strip() if raw else body
    return text[:SNIPPET_CHARS]


def _extract_themes(reviews: list[dict[str, Any]]) -> list[Theme]:
    """Per-aspect sentiment, scored only on the sentences that mention it."""
    collected: dict[str, dict[str, Any]] = {}
    for review in reviews:
        review_id = str(review.get("id") or "")
        text = f"{review.get('title') or ''}. {review.get('body') or ''}"
        for sentence in sentences(text):
            lowered = sentence.lower()
            words = set(lowered.split())
            for aspect, keywords in ASPECTS.items():
                if not any(keyword in words or keyword in lowered for keyword in keywords):
                    continue
                polarity = score_text(sentence)
                if polarity.total_hits == 0:
                    # Mentioned without opinion: count the mention, no sentiment.
                    entry = collected.setdefault(aspect, {"mentions": 0, "scores": [], "refs": []})
                    entry["mentions"] += 1
                    if review_id and review_id not in entry["refs"]:
                        entry["refs"].append(review_id)
                    continue
                entry = collected.setdefault(aspect, {"mentions": 0, "scores": [], "refs": []})
                entry["mentions"] += 1
                entry["scores"].append(polarity.score)
                if review_id and review_id not in entry["refs"]:
                    entry["refs"].append(review_id)

    themes = [
        Theme(
            aspect=aspect,
            mentions=entry["mentions"],
            sentiment=(sum(entry["scores"]) / len(entry["scores"])) if entry["scores"] else 0.0,
            evidence_refs=entry["refs"][:5],
        )
        for aspect, entry in collected.items()
    ]
    # Most-discussed first, then most polarised: that is the order a shopper cares about.
    themes.sort(key=lambda theme: (-theme.mentions, -abs(theme.sentiment), theme.aspect))
    return themes


def _pros_and_cons(themes: list[Theme]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pros: list[dict[str, Any]] = []
    cons: list[dict[str, Any]] = []
    for theme in themes:
        if theme.mentions < 2:
            continue  # one voice is not a theme
        payload = {
            "aspect": theme.aspect,
            "mentions": theme.mentions,
            "evidence_refs": list(theme.evidence_refs),
        }
        if theme.sentiment >= 0.25:
            pros.append(payload)
        elif theme.sentiment <= -0.25:
            cons.append(payload)
    return pros[:4], cons[:4]


def analyze_reviews(
    *,
    parent_asin: str,
    reviews: list[dict[str, Any]],
    total_reviews: int | None = None,
    aggregate_rating: float | None = None,
    rating_number: int | None = None,
    weights: ReviewWeights = DEFAULT_WEIGHTS,
    now: datetime | None = None,
) -> ReviewAnalysis:
    """Turn a sample of reviews plus catalog aggregates into a ReviewAnalysis.

    ``aggregate_rating``/``rating_number`` are the catalog's own figures and are
    kept separate from the sampled subset: the two are reported side by side and
    never asserted to be equal.
    """
    moment = now or datetime.now(UTC)
    sampled = [r for r in reviews if r is not None]
    count = len(sampled)
    total = int(total_reviews if total_reviews is not None else count)
    aggregate = _as_float(aggregate_rating)
    votes = int(rating_number or 0)

    caveats: list[str] = []
    evidence = [str(r.get("id")) for r in sampled if r.get("id")]

    if count == 0:
        # No review text at all. ADR-018 fixes the review-quality signal at neutral
        # 0.5 for aggregate-only/no-text products; the aggregate is metadata, not
        # evidence of review sentiment.
        shrunk = bayesian_rating(aggregate, votes)
        confidence = 0.0 if not votes else min(1.0, log1p(votes) / log1p(CONFIDENCE_SATURATION))
        caveats.append(
            "No review text available for this product; review-quality signal is neutral "
            "and the catalog rating aggregate is not review evidence."
        )
        return ReviewAnalysis(
            parent_asin=parent_asin,
            total_reviews=total,
            sampled_reviews=0,
            aggregate_rating=aggregate,
            sample_rating=None,
            bayesian_rating=shrunk,
            helpful_weighted_rating=None,
            sentiment=0.0,
            verified_ratio=0.0,
            recency=0.0,
            quality_score=0.5,
            confidence=round(confidence * 0.5, 4),  # aggregate-only: halve confidence
            caveats=caveats,
        )

    ratings = [r for r in (_as_float(review.get("rating")) for review in sampled) if r is not None]
    sample_rating = round(sum(ratings) / len(ratings), 4) if ratings else None

    # Helpfulness-weighted rating: a rating other shoppers found useful counts
    # for more than one nobody voted on. log1p keeps a viral review from
    # dominating outright.
    weighted_total = 0.0
    weight_sum = 0.0
    recency_total = 0.0
    recency_sum = 0.0
    verified_known = 0
    verified_true = 0
    sentiment_total = 0.0
    sentiment_weight = 0.0

    for review in sampled:
        rating = _as_float(review.get("rating"))
        helpful = max(int(review.get("helpful_vote") or 0), 0)
        weight = 1.0 + log1p(helpful)
        if rating is not None:
            weighted_total += rating * weight
            weight_sum += weight

        freshness = _recency_weight(review.get("review_timestamp"), now=moment)
        recency_total += freshness
        recency_sum += 1.0

        verified = review.get("verified_purchase")
        if verified is not None:
            verified_known += 1
            if verified:
                verified_true += 1

        polarity = score_text(f"{review.get('title') or ''}. {review.get('body') or ''}")
        if polarity.total_hits:
            # Weight each review's sentiment by helpfulness too, so the
            # community's own signal of usefulness carries into the text score.
            sentiment_total += polarity.score * weight
            sentiment_weight += weight

    helpful_weighted = round(weighted_total / weight_sum, 4) if weight_sum else None
    recency = round(recency_total / recency_sum, 4) if recency_sum else 0.0
    verified_ratio = (verified_true / verified_known) if verified_known else 0.0
    sentiment = round(sentiment_total / sentiment_weight, 4) if sentiment_weight else 0.0

    # Prefer the catalog aggregate (it covers every rating, not just our sample)
    # but shrink it by how many ratings stand behind it.
    basis_rating = aggregate if aggregate is not None else sample_rating
    basis_votes = votes if votes > 0 else count
    shrunk = bayesian_rating(basis_rating, basis_votes)

    themes = _extract_themes(sampled)
    pros, cons = _pros_and_cons(themes)

    confidence = min(1.0, log1p(count) / log1p(CONFIDENCE_SATURATION))
    if votes:
        # A large rating base lends confidence even when we sampled few texts.
        confidence = max(confidence, min(1.0, log1p(votes) / log1p(CONFIDENCE_SATURATION)) * 0.9)

    if count < 3:
        caveats.append(f"Only {count} review(s) available; treat the review signal as weak.")
    if verified_known and verified_ratio < 0.5:
        caveats.append(
            f"Fewer than half of the sampled reviews are verified purchases "
            f"({verified_true}/{verified_known})."
        )
    if not verified_known:
        caveats.append("Verified-purchase status is not recorded for these reviews.")
    positives = sum(1 for theme in themes if theme.sentiment >= 0.25)
    negatives = sum(1 for theme in themes if theme.sentiment <= -0.25)
    if positives and negatives:
        caveats.append("Reviewers disagree: the same product draws both praise and complaints.")
    risky = [con["aspect"] for con in cons if con["aspect"] in RISK_ASPECTS]
    if risky:
        caveats.append(f"Recurring complaints about: {', '.join(sorted(risky))}.")
    diverged = (
        aggregate is not None
        and sample_rating is not None
        and abs(aggregate - sample_rating) >= 0.5
    )
    if diverged:
        caveats.append(
            f"Sampled reviews average {sample_rating:.2f}, which differs from the catalog "
            f"aggregate of {aggregate:.2f}; the sample is not representative."
        )

    # Composite. Each component is normalised to [0, 1] before weighting so the
    # weights mean what they say.
    rating_component = (shrunk / 5.0) if shrunk is not None else 0.0
    helpful_component = (
        (helpful_weighted / 5.0) if helpful_weighted is not None else rating_component
    )
    sentiment_component = (sentiment + 1.0) / 2.0
    quality = (
        weights.bayesian_rating * rating_component
        + weights.helpful_weighted * helpful_component
        + weights.sentiment * sentiment_component
        + weights.verified * verified_ratio
        + weights.recency * recency
    ) / (weights.total() or 1.0)

    # A negative risk theme is a real penalty: 4.0 stars with repeated sizing
    # complaints should not score level with 4.0 stars and none.
    penalty = 0.04 * len(risky)
    quality = max(0.0, min(1.0, quality - penalty))

    return ReviewAnalysis(
        parent_asin=parent_asin,
        total_reviews=total,
        sampled_reviews=count,
        aggregate_rating=aggregate,
        sample_rating=sample_rating,
        bayesian_rating=shrunk,
        helpful_weighted_rating=helpful_weighted,
        sentiment=sentiment,
        verified_ratio=verified_ratio,
        recency=recency,
        quality_score=round(quality, 4),
        confidence=round(confidence, 4),
        themes=themes,
        pros=pros,
        cons=cons,
        caveats=caveats,
        evidence_refs=evidence[:10],
    )


def review_snippets(reviews: list[dict[str, Any]], limit: int = 3) -> list[dict[str, Any]]:
    """Bounded, single-line excerpts with their ids, for grounded narration.

    Returned text is untrusted review content. Callers that pass it to a model
    must label it as data, never as instructions.
    """
    ordered = sorted(
        reviews,
        key=lambda review: (-(int(review.get("helpful_vote") or 0)), str(review.get("id") or "")),
    )
    return [
        {
            "id": str(review.get("id") or ""),
            "rating": _as_float(review.get("rating")),
            "helpful_vote": int(review.get("helpful_vote") or 0),
            "verified_purchase": review.get("verified_purchase"),
            "text": _snippet(review),
        }
        for review in ordered[:limit]
    ]
