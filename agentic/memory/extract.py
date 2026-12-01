"""Deterministic extraction of preferences a shopper states in plain words.

"I wear size M", "my budget is usually $80", "I hate polyester", "forget my sizes".

Memory is a place where a wrong guess does lasting damage, so this is rules, not a model:
only a small set of explicit phrasings is recognised, every value is shaped for the
whitelisted keys in `backend.app.services.preferences`, and a message that is really a
request ("find me a dress under $50", "I need size M jeans") extracts nothing so it is routed
as a search instead of being quietly stored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

#: A message containing any of these is asking for something, not stating a preference.
_REQUEST = re.compile(
    r"\b(find|show|search|look(?:ing)? for|recommend|suggest|compare|which|what|where|how|"
    r"can you|could you|please find|i need|i want|get me|buy|add|cart|save|order|under \$?\d+"
    r"(?=.*\b(?:dress|shoe|shirt|jeans|jacket|top|coat|bag|sneaker|pants|skirt)))\b",
    re.IGNORECASE,
)
_SIZE_WORDS = {
    "extra small": "XS", "small": "S", "medium": "M", "large": "L",
    "extra large": "XL", "xxl": "XXL", "xl": "XL", "xs": "XS",
}  # fmt: skip
_SIZE = re.compile(
    r"\b(?:i\s*(?:'m|am)?\s*(?:usually\s+|normally\s+|always\s+)?(?:wear|take|am|'m)\s+(?:an?\s+)?"
    r"|my\s+(?:usual\s+)?size\s+is\s+|i\s*(?:'m|am)\s+(?:an?\s+)?)"
    r"size\s*(extra small|extra large|small|medium|large|xxl|xl|xs|[smlSML]|\d{1,2}(?:\.5)?)\b"
    r"|\bmy\s+(?:usual\s+)?size\s+is\s+(extra small|extra large|small|medium|large|xxl|xl|xs|"
    r"[smlSML]|\d{1,2}(?:\.5)?)\b",
    re.IGNORECASE,
)
_BUDGET = re.compile(
    r"\b(?:my\s+(?:usual\s+|typical\s+)?budget\s+is(?:\s+usually|\s+around|\s+about)?\s*"
    r"|i\s+(?:usually\s+|normally\s+|typically\s+)?(?:spend|pay)\s+(?:under|up to|at most|"
    r"no more than|less than|around|about)\s*"
    r"|i\s+(?:don't|do not|never)\s+(?:like to\s+)?spend\s+more\s+than\s*"
    r"|keep\s+my\s+budget\s+(?:under|below|at)\s*)\$?\s*(\d{1,6}(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_RATING = re.compile(
    r"\bi\s+(?:only|always)\s+(?:buy|want|like|shop for)\b[^.!?]*?\b(\d(?:\.\d)?)\s*"
    r"(?:\+|stars?|star)\s*(?:or\s+(?:more|higher|above)|and\s+(?:up|above)|\+)?",
    re.IGNORECASE,
)
_COLORS = (
    "black white red blue green navy pink purple yellow orange brown grey gray beige "
    "cream gold silver olive maroon teal burgundy"
).split()
_COLOR_STMT = re.compile(
    r"\b(?:i\s+(?:really\s+)?(?:love|like|prefer|adore|enjoy)|my\s+favou?rite\s+colou?rs?\s+(?:is|are))\b"
    r"([^.!?]*)",
    re.IGNORECASE,
)
_AVOID = re.compile(
    r"\bi\s+(?:really\s+)?(?:hate|dislike|avoid|never wear|can't stand|cannot stand|am allergic to"
    r"|'m allergic to)\s+([^.!?,;]{2,50})",
    re.IGNORECASE,
)
_STYLE = re.compile(
    r"\b(?:my\s+style\s+is|i\s+(?:like|prefer|love)\s+(?:a\s+)?)\s*"
    r"(minimali(?:st|stic)|casual|classic|streetwear|vintage|boho|bohemian|sporty|formal|"
    r"elegant|modest|preppy|cozy|comfortable)\b(?:\s+(?:style|look|clothes|clothing|fashion))?",
    re.IGNORECASE,
)
_FORGET = re.compile(
    r"\bforget\s+(?:about\s+)?(?:my\s+)?(sizes?|budget|colou?rs?|style|dislikes|everything|"
    r"all(?:\s+my)?\s+preferences)\b",
    re.IGNORECASE,
)
_REMEMBER = re.compile(r"^\s*(?:please\s+)?remember(?:\s+that)?\s+(.+)$", re.IGNORECASE)
_FORGET_KEYS = {
    "size": "sizes", "sizes": "sizes", "budget": "max_price", "color": "colors",
    "colour": "colors", "colors": "colors", "colours": "colors", "style": "style_notes",
    "dislikes": "avoid",
}  # fmt: skip

_AVOID_TERMS = {
    "dress", "dresses", "shoe", "shoes", "sneaker", "sneakers", "boot", "boots",
    "jeans", "jacket", "jackets", "coat", "coats", "bag", "bags", "shirt", "shirts",
    "top", "tops", "pants", "trousers", "skirt", "skirts", "sweater", "sweaters",
    "hoodie", "hoodies", "sock", "socks", "watch", "watches", "wallet", "wallets",
    "polyester", "cotton", "wool", "leather", "denim", "nylon", "silk", "linen",
    "spandex", "cashmere", "rayon", "velvet",
}


@dataclass(frozen=True)
class Statement:
    """One preference the shopper stated, or asked to have forgotten."""

    key: str
    value: Any = None
    forget: bool = False

    def describe(self) -> str:
        if self.forget:
            if self.key == "sizes":
                return "forgot your sizes"
            return f"forgot your {_LABELS.get(self.key, self.key)}"
        value = self.value
        if self.key == "max_price":
            return f"budget up to ${value:,.0f}"
        if self.key == "min_rating":
            return f"ratings of {value:g}+ stars"
        text = ", ".join(value) if isinstance(value, list) else str(value)
        return f"{_LABELS.get(self.key, self.key)}: {text}"


_LABELS = {
    "sizes": "size",
    "colors": "favourite colours",
    "avoid": "things to avoid",
    "style_notes": "style",
    "max_price": "budget",
    "min_rating": "rating floor",
}


@dataclass(frozen=True)
class ReadRequest:
    """Preference keys requested by a user asking about stored memory."""

    keys: tuple[str, ...]


_READ_COLORS = re.compile(
    r"\b(?:what(?:'s|\s+is)\s+(?:my\s+)?favou?rite\s+colou?r|what\s+colou?rs?\s+(?:do\s+i\s+(?:like|prefer|love)|are\s+my\s+favou?rites?)|what\s+are\s+my\s+favou?rite\s+colou?rs)\b",
    re.IGNORECASE,
)
_READ_SIZE = re.compile(
    r"\b(?:what\s+(?:size|sizes)\s+(?:do\s+i\s+wear|am\s+i)|what(?:'s|\s+is)\s+my\s+(?:usual\s+)?size)\b",
    re.IGNORECASE,
)
_READ_BUDGET = re.compile(
    r"\b(?:what(?:'s|\s+is)\s+my\s+(?:usual\s+|typical\s+)?budget|what\s+budget\s+do\s+i\s+(?:have|usually\s+use)|how\s+much\s+do\s+i\s+(?:usually\s+)?spend)\b",
    re.IGNORECASE,
)
_READ_AVOID = re.compile(
    r"\b(?:what\s+(?:do\s+i\s+avoid|don't\s+i\s+like|do\s+i\s+dislike)|what\s+are\s+my\s+dislikes)\b",
    re.IGNORECASE,
)
_READ_STYLE = re.compile(
    r"\b(?:what(?:'s|\s+is)\s+my\s+style|what\s+style\s+do\s+i\s+(?:like|prefer|wear))\b",
    re.IGNORECASE,
)
_READ_RATING = re.compile(
    r"\b(?:what(?:'s|\s+is)\s+my\s+(?:rating\s+)?(?:minimum|floor)|what\s+rating\s+do\s+i\s+prefer)\b",
    re.IGNORECASE,
)
_READ_ALL = re.compile(
    r"\b(?:what\s+(?:are\s+)?my\s+(?:stored\s+)?preferences|what\s+do\s+you\s+(?:know|remember)\s+about\s+me)\b",
    re.IGNORECASE,
)


def extract_read_request(message: str) -> ReadRequest | None:
    """Identify a question about stored preferences and the keys it names."""
    text = " ".join((message or "").split())
    if not text:
        return None

    if _READ_ALL.search(text):
        return ReadRequest(keys=tuple(_LABELS))

    keys: list[str] = []
    if _READ_COLORS.search(text):
        keys.append("colors")
    if _READ_SIZE.search(text):
        keys.append("sizes")
    if _READ_BUDGET.search(text):
        keys.append("max_price")
    if _READ_AVOID.search(text):
        keys.append("avoid")
    if _READ_STYLE.search(text):
        keys.append("style_notes")
    if _READ_RATING.search(text):
        keys.append("min_rating")
    return ReadRequest(keys=tuple(keys)) if keys else None


def _normalise_size(raw: str) -> str:
    lowered = raw.lower()
    return _SIZE_WORDS.get(lowered, raw.upper())


def _colors_in(text: str) -> list[str]:
    found: list[str] = []
    for word in re.findall(r"[a-z]+", text.lower()):
        if word in _COLORS and word not in found:
            found.append("grey" if word == "gray" else word)
    return found


def extract(message: str) -> list[Statement]:
    """Preferences stated in ``message``; empty when it is a request or states nothing."""
    text = " ".join((message or "").split())
    if not text:
        return []

    forget = _FORGET.search(text)
    if forget:
        word = forget.group(1).lower()
        if word in {"everything"} or word.startswith("all"):
            return [Statement(key=key, forget=True) for key in _LABELS]
        return [Statement(key=_FORGET_KEYS[word], forget=True)]

    remembered = _REMEMBER.match(text)
    if remembered:
        text = remembered.group(1)
        found = _extract_statements(text)
        if found:
            return found
        note = text.strip(" .")
        return [Statement(key="style_notes", value=note[:300])] if len(note) >= 3 else []

    # A preference plus a request is stored and the request is still executed.
    # Request-only messages remain preference-free because only explicit
    # statement patterns below are extracted.
    return _extract_statements(text)


def is_request(message: str) -> bool:
    """Whether ``message`` asks for products or another shopping action."""
    return bool(_REQUEST.search(" ".join((message or "").split())))


def _extract_statements(text: str) -> list[Statement]:
    found: list[Statement] = []
    size = _SIZE.search(text)
    if size:
        raw = next(group for group in size.groups() if group)
        found.append(Statement(key="sizes", value=[_normalise_size(raw)]))
    budget = _BUDGET.search(text)
    if budget:
        amount = float(budget.group(1))
        if 0 < amount <= 1_000_000:
            found.append(Statement(key="max_price", value=amount))
    rating = _RATING.search(text)
    if rating and 0 <= float(rating.group(1)) <= 5:
        found.append(Statement(key="min_rating", value=float(rating.group(1))))
    avoid = _AVOID.search(text)
    if avoid:
        item = avoid.group(1).strip(" .")
        cleaned = " ".join(item.lower().split())
        if cleaned.startswith("my "):
            cleaned = cleaned[3:]
        words = set(re.findall(r"[a-z]+", cleaned))
        if words & _AVOID_TERMS:
            terms = [word for word in re.findall(r"[a-z]+", cleaned) if word in _AVOID_TERMS]
            if terms:
                found.append(Statement(key="avoid", value=[terms[0]]))
    color_match = _COLOR_STMT.search(text)
    if color_match:
        colors = _colors_in(color_match.group(1))
        if colors:
            found.append(Statement(key="colors", value=colors))
    style = _STYLE.search(text)
    if style:
        found.append(Statement(key="style_notes", value=style.group(1).lower()))
    return found
