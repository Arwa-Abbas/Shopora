"""Deterministic parsing of a cart request and resolution of what it refers to.

Pure functions, no I/O. The Cart agent never lets a model pick the product or the action:
"add the second one" is resolved here against the list the user was actually shown, and
anything ambiguous becomes a question rather than a guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
}  # fmt: skip
_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_ASIN = re.compile(r"\b(?=[A-Z0-9]*\d)[A-Z0-9]{10}\b")
_INDEX_PATTERNS = (
    re.compile(r"\b(?:option|number|item|pick|result|no\.?)\s*#?\s*(\d{1,2})\b"),
    re.compile(r"#\s*(\d{1,2})\b"),
    re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\b"),
)
_QUANTITY_PATTERNS = (
    re.compile(r"\b(?:x|qty|quantity)\s*(\d{1,2})\b"),
    re.compile(r"\b(\d{1,2})\s*x\b"),
    re.compile(r"\b(?:add|put)\s+(\d{1,2})\b(?!\s*(?:st|nd|rd|th)\b)"),
    re.compile(r"\b(?:add|put)\s+(one|two|three|four|five)\b"),
    re.compile(r"\b(one|two|three|four|five)\s+(?:pairs?|units?|copies|of)\b"),
)


@dataclass(frozen=True)
class CartRequest:
    #: view | add | remove | clear | checkout | save | unsave | view_saved
    action: str
    quantity: int | None = None
    index: int | None = None  # 1-based; -1 means "last"
    asin: str | None = None
    #: Every position named ("first, second and third" -> 1, 2, 3); -1 means "last".
    indices: tuple[int, ...] = ()
    #: "all of them", "everything": every item in the list being referred to.
    select_all: bool = False


def _quantity(lowered: str) -> int | None:
    for pattern in _QUANTITY_PATTERNS:
        match = pattern.search(lowered)
        if match:
            raw = match.group(1)
            return int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
    return None


def _index(lowered: str) -> int | None:
    if re.search(r"\b(?:the\s+)?last(?:\s+one)?\b", lowered):
        return -1
    for word, value in _ORDINALS.items():
        if re.search(rf"\b{word}\b", lowered):
            return value
    for pattern in _INDEX_PATTERNS:
        match = pattern.search(lowered)
        if match:
            return int(match.group(1))
    return None


_ALL = re.compile(r"\b(all|every|everything|each)\b")
_TOP_N = re.compile(r"\b(?:first|top)\s+(\d{1,2}|two|three|four|five)\b")
_SAVED_WORD = re.compile(r"\b(saved|wishlist|wish list)\b")
_UNSAVE = re.compile(
    r"\bunsave\b|\b(remove|delete|take out|drop|clear)\b.*\b(saved|wishlist|wish list)\b"
)
_SAVE_VERB = re.compile(r"\b(save|bookmark|favou?rite)\b")
_ADD_TO_SAVED = re.compile(
    r"\b(add|put|keep)\b.*\b(to|in|into|on)\b.*\b(saved|wishlist|wish list)\b"
)


def _indices(lowered: str) -> tuple[int, ...]:
    """Every list position a message names, in the order they appear."""
    found: list[tuple[int, int]] = []
    top = _TOP_N.search(lowered)
    if top:
        raw = top.group(1)
        count = int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
        return tuple(range(1, min(count, 25) + 1))
    for word, value in _ORDINALS.items():
        for match in re.finditer(rf"\b{word}\b", lowered):
            found.append((match.start(), value))
    for match in re.finditer(r"\blast\b", lowered):
        found.append((match.start(), -1))
    for match in re.finditer(r"(?:#|\bno\.?|\bnumber|\boption|\bitem)\s*(\d{1,2})\b", lowered):
        found.append((match.start(), int(match.group(1))))
    for match in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)\b", lowered):
        found.append((match.start(), int(match.group(1))))
    ordered: list[int] = []
    for _, value in sorted(found):
        if value not in ordered:
            ordered.append(value)
    return tuple(ordered)


def parse_cart_message(message: str) -> CartRequest:
    text = message or ""
    lowered = f" {text.lower()} "
    asin_match = _ASIN.search(text)
    asin = asin_match.group(0) if asin_match else None
    indices = _indices(lowered)
    common = {
        "quantity": _quantity(lowered),
        "index": _index(lowered),
        "asin": asin,
        "indices": indices,
        "select_all": bool(_ALL.search(lowered)),
    }

    if re.search(r"\b(clear|empty)\b.*\bcart\b|\bcart\b.*\b(clear|empty)\b", lowered):
        return CartRequest(action="clear")
    if "cart" not in lowered:
        if _UNSAVE.search(lowered):
            return CartRequest(action="unsave", **common)
        if _SAVE_VERB.search(lowered) or _ADD_TO_SAVED.search(lowered):
            return CartRequest(action="save", **common)
        if _SAVED_WORD.search(lowered):
            return CartRequest(action="view_saved")
    if re.search(r"\b(remove|delete|take out|drop)\b", lowered):
        return CartRequest(action="remove", **common)
    if re.search(r"\b(checkout|check out|pay|purchase|buy)\b", lowered):
        return CartRequest(action="checkout", **common)
    if re.search(r"\b(add|put)\b", lowered):
        return CartRequest(action="add", **common)
    return CartRequest(action="view", **common)


def resolve_many(
    request: CartRequest, candidates: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], str]:
    """Every product a *save* refers to: "all", a list of positions, or one named id."""
    if request.asin:
        product, how = resolve_product(request, candidates)
        return ([product] if product else []), how
    if not candidates:
        return [], "nothing_shown"
    if request.select_all and not request.indices:
        return list(candidates), "all"
    picks: list[dict[str, Any]] = []
    wanted = request.indices or ((request.index,) if request.index is not None else ())
    for position in wanted:
        chosen = _by_index(candidates, position)
        if chosen is None:
            return [], "index_out_of_range"
        if chosen not in picks:
            picks.append(chosen)
    if picks:
        return picks, "index"
    if len(candidates) == 1:
        return [candidates[0]], "only_option"
    return [], "ambiguous"


_CLARIFICATIONS = (
    "Which one do you mean?",
    "Which product do you mean?",
    "Cart changes need your approval one item at a time.",
)


def answer_to_clarification(history: list[dict[str, Any]], message: str) -> CartRequest | None:
    """Read a bare selection ("first one", "#2") as the answer to the question just asked.

    When the last assistant turn asked which product was meant, the reply only names it; the
    action (add or remove) is whatever the person asked for in the message before that.
    """
    if not history or history[-1].get("role") != "assistant":
        return None
    if not str(history[-1].get("content", "")).startswith(_CLARIFICATIONS):
        return None
    reply = parse_cart_message(message)
    if reply.action != "view" or (
        reply.index is None and reply.asin is None and not reply.select_all
    ):
        return None
    for earlier in reversed(history[:-1]):
        if earlier.get("role") == "user":
            asked = parse_cart_message(str(earlier.get("content", "")))
            if asked.action in {"add", "remove", "save", "unsave"}:
                return CartRequest(
                    action=asked.action,
                    quantity=asked.quantity or reply.quantity,
                    index=reply.index,
                    asin=reply.asin,
                    indices=reply.indices,
                    select_all=reply.select_all,
                )
            break
    return None


def _by_index(items: list[dict[str, Any]], index: int | None) -> dict[str, Any] | None:
    if index is None or not items:
        return None
    position = len(items) - 1 if index == -1 else index - 1
    return items[position] if 0 <= position < len(items) else None


def resolve_product(
    request: CartRequest, candidates: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, str]:
    """Pick the product an *add* refers to from what the user was last shown.

    Returns ``(candidate, how)``. ``candidate`` is ``None`` when the reference is missing or
    out of range, and ``how`` says why, so the reply can ask a useful question.
    """
    if request.asin:
        for candidate in candidates:
            if candidate.get("parent_asin") == request.asin:
                return candidate, "asin"
        # An id the user typed that was not on screen: trust the catalog to validate it.
        return {"parent_asin": request.asin, "title": None}, "asin"
    if not candidates:
        return None, "nothing_shown"
    if request.index is not None:
        chosen = _by_index(candidates, request.index)
        return (chosen, "index") if chosen else (None, "index_out_of_range")
    if len(candidates) == 1:
        return candidates[0], "only_option"
    return None, "ambiguous" if candidates else "nothing_shown"


def resolve_cart_line(
    request: CartRequest, message: str, items: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, str]:
    """Pick which line in the cart a *remove* refers to."""
    if request.asin:
        for item in items:
            if item.get("parent_asin") == request.asin:
                return item, "asin"
        return None, "not_in_cart"
    if request.index is not None:
        chosen = _by_index(items, request.index)
        return (chosen, "index") if chosen else (None, "index_out_of_range")
    if len(items) == 1:
        return items[0], "only_item"
    words = {w for w in re.findall(r"[a-z]{4,}", message.lower())} - {
        "remove", "delete", "from", "cart", "that", "this", "drop", "take",
    }  # fmt: skip
    matches = [
        item
        for item in items
        if words & set(re.findall(r"[a-z]{4,}", (item.get("title") or "").lower()))
    ]
    if len(matches) == 1:
        return matches[0], "title_match"
    return None, "ambiguous" if items else "empty_cart"
