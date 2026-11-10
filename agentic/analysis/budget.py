"""Deterministic budget evaluation.

The proposal's Budget agent "evaluates products according to user budget and
value-for-money constraints". Both halves are arithmetic, so both live here as
pure functions rather than in a prompt: a model that estimates totals or
invents a discount is a correctness bug, not a style choice.

Three rules shape the design:

1. A missing price is *unknown*, never zero and never free. An unknown price is
   neither within nor over budget; it is flagged and passed through so the user
   decides, instead of being silently treated as affordable.
2. Prices are historical dataset values in a single currency. Nothing here
   converts currency, applies a discount, or claims a live price or stock.
3. Budget produces *signals* (affordability, value-for-money); it does not rank.
   Ranking belongs to the Recommendation agent, which weights these signals.

Note on interaction with retrieval: when the user states a hard ceiling, the
catalog SQL filter compares ``historical_price <= ceiling``, which excludes rows
whose price is NULL. So unknown-price products usually never reach this module
when a ceiling is set. That is deliberate (we cannot prove an unknown price is
within budget), and this module still handles them for the no-ceiling case.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median
from typing import Any

#: The Amazon Reviews 2023 dataset stores prices in US dollars.
DATASET_CURRENCY = "USD"

#: Flags a candidate can carry.
WITHIN_BUDGET = "within_budget"
OVER_BUDGET = "over_budget"
BELOW_MINIMUM = "below_minimum"
PRICE_UNKNOWN = "price_unknown"
NO_BUDGET = "no_budget_stated"


@dataclass
class CandidateBudget:
    """Budget verdict and value signals for one candidate."""

    parent_asin: str
    price: float | None
    flag: str
    remaining_budget: float | None = None
    budget_gap: float | None = None
    affordability: float = 0.0
    price_percentile: float | None = None
    price_per_rating_point: float | None = None

    @property
    def eligible(self) -> bool:
        """Only a known price proven inside the stated bounds is eligible."""
        return self.flag in (WITHIN_BUDGET, NO_BUDGET)

    def to_dict(self) -> dict[str, Any]:
        return {
            "parent_asin": self.parent_asin,
            "price": self.price,
            "currency": DATASET_CURRENCY,
            "flag": self.flag,
            "eligible": self.eligible,
            "remaining_budget": self.remaining_budget,
            "budget_gap": self.budget_gap,
            "affordability": round(self.affordability, 4),
            "price_percentile": (
                round(self.price_percentile, 4) if self.price_percentile is not None else None
            ),
            "price_per_rating_point": (
                round(self.price_per_rating_point, 2)
                if self.price_per_rating_point is not None
                else None
            ),
        }


@dataclass
class BudgetAssessment:
    """The Budget agent's contract, written to shared state."""

    currency: str = DATASET_CURRENCY
    max_price: float | None = None
    min_price: float | None = None
    eligible_count: int = 0
    over_budget_count: int = 0
    below_minimum_count: int = 0
    price_unknown_count: int = 0
    cheapest_price: float | None = None
    most_expensive_price: float | None = None
    median_price: float | None = None
    candidates: dict[str, CandidateBudget] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "currency": self.currency,
            "max_price": self.max_price,
            "min_price": self.min_price,
            "eligible_count": self.eligible_count,
            "over_budget_count": self.over_budget_count,
            "below_minimum_count": self.below_minimum_count,
            "price_unknown_count": self.price_unknown_count,
            "cheapest_price": self.cheapest_price,
            "most_expensive_price": self.most_expensive_price,
            "median_price": self.median_price,
            "price_basis": "historical dataset price, not a live offer",
            "candidates": {
                asin: entry.to_dict() for asin, entry in self.candidates.items()
            },
            "notes": list(self.notes),
        }


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _affordability(
    price: float,
    *,
    ceiling: float | None,
    cheapest: float | None,
    dearest: float | None,
) -> float:
    """How affordable this price is, in [0, 1]; 1.0 is the most affordable.

    With a stated ceiling, this is the fraction of the budget left unspent, so
    a $20 item under a $100 budget scores 0.8. Without a ceiling it is the
    item's position in the candidate set's own price range, so "cheaper than the
    alternatives" still carries signal.
    """
    if ceiling is not None and ceiling > 0:
        return max(0.0, min(1.0, (ceiling - price) / ceiling))
    if cheapest is None or dearest is None or dearest <= cheapest:
        return 0.5  # single price point: no spread to judge against
    return max(0.0, min(1.0, 1.0 - (price - cheapest) / (dearest - cheapest)))


def assess_budget(
    candidates: list[dict[str, Any]],
    constraints: dict[str, Any] | None = None,
) -> BudgetAssessment:
    """Classify candidates against the stated budget and compute value signals."""
    constraints = constraints or {}
    ceiling = _as_float(constraints.get("max_price"))
    floor = _as_float(constraints.get("min_price"))

    assessment = BudgetAssessment(max_price=ceiling, min_price=floor)

    known_prices = [
        price
        for price in (_as_float(c.get("historical_price")) for c in candidates)
        if price is not None
    ]
    cheapest = min(known_prices) if known_prices else None
    dearest = max(known_prices) if known_prices else None
    assessment.cheapest_price = cheapest
    assessment.most_expensive_price = dearest
    assessment.median_price = round(median(known_prices), 2) if known_prices else None

    sorted_prices = sorted(known_prices)

    for candidate in candidates:
        asin = str(candidate.get("parent_asin") or "")
        if not asin:
            continue
        price = _as_float(candidate.get("historical_price"))

        if price is None:
            # Unknown price: not free, not affordable, not rejected. Flagged.
            assessment.price_unknown_count += 1
            assessment.candidates[asin] = CandidateBudget(
                parent_asin=asin, price=None, flag=PRICE_UNKNOWN, affordability=0.0
            )
            continue

        if ceiling is not None and price > ceiling:
            flag = OVER_BUDGET
            assessment.over_budget_count += 1
        elif floor is not None and price < floor:
            flag = BELOW_MINIMUM
            assessment.below_minimum_count += 1
        elif ceiling is None and floor is None:
            flag = NO_BUDGET
            assessment.eligible_count += 1
        else:
            flag = WITHIN_BUDGET
            assessment.eligible_count += 1

        rating = _as_float(candidate.get("average_rating"))
        entry = CandidateBudget(
            parent_asin=asin,
            price=price,
            flag=flag,
            remaining_budget=(
                round(ceiling - price, 2) if ceiling is not None and price <= ceiling else None
            ),
            budget_gap=(
                round(price - ceiling, 2) if ceiling is not None and price > ceiling else None
            ),
            affordability=_affordability(
                price, ceiling=ceiling, cheapest=cheapest, dearest=dearest
            ),
            price_percentile=(
                round(sorted_prices.index(price) / max(len(sorted_prices) - 1, 1), 4)
                if len(sorted_prices) > 1
                else 0.0
            ),
            # Value-for-money: dollars per star. Lower is better value. Only
            # meaningful alongside the review signal, which Recommendation owns.
            price_per_rating_point=(price / rating) if rating and rating > 0 else None,
        )
        assessment.candidates[asin] = entry

    if ceiling is None and floor is None:
        assessment.notes.append(
            "No budget was stated; affordability is relative to the other candidates."
        )
    if assessment.price_unknown_count:
        assessment.notes.append(
            f"{assessment.price_unknown_count} candidate(s) have no price in the dataset and "
            "cannot be confirmed within budget."
        )
    if ceiling is not None and assessment.eligible_count == 0 and known_prices:
        assessment.notes.append(
            f"Nothing priced at or under {ceiling:.2f} {DATASET_CURRENCY}; the cheapest "
            f"candidate is {cheapest:.2f}."
        )
    assessment.notes.append(
        f"Prices are historical {DATASET_CURRENCY} values from the Amazon Reviews 2023 "
        "dataset, not live offers."
    )
    return assessment
