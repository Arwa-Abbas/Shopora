"""Lexicon sentiment for review text.

Deliberately *not* an LLM call. Review sentiment feeds a numeric ranking, and
ranking inputs must be reproducible: the same review text must always produce
the same score, and a reviewer cannot change our score by writing instructions
in their review. The lexicon is small, auditable and fashion-oriented.

Scores are in [-1.0, 1.0]. 0.0 means "no polarity found", which is distinct
from "balanced positive and negative" only in the token counts returned
alongside it, so callers can tell silence from conflict.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_POSITIVE: frozenset[str] = frozenset(
    {
        "love",
        "loved",
        "loves",
        "lovely",
        "great",
        "excellent",
        "perfect",
        "perfectly",
        "amazing",
        "awesome",
        "fantastic",
        "wonderful",
        "good",
        "nice",
        "happy",
        "pleased",
        "comfortable",
        "comfy",
        "soft",
        "sturdy",
        "durable",
        "quality",
        "beautiful",
        "cute",
        "stylish",
        "flattering",
        "recommend",
        "recommended",
        "worth",
        "bargain",
        "value",
        "compliments",
        "sharp",
        "crisp",
        "breathable",
        "lightweight",
        "warm",
        "cozy",
        "generous",
        "impressed",
        "satisfied",
        "exceeded",
        "favorite",
        "adorable",
        "classy",
        "solid",
        "pleasant",
        "delighted",
        "thrilled",
    }
)

_NEGATIVE: frozenset[str] = frozenset(
    {
        "bad",
        "poor",
        "terrible",
        "awful",
        "horrible",
        "worst",
        "hate",
        "hated",
        "disappointed",
        "disappointing",
        "disappointment",
        "cheap",
        "cheaply",
        "flimsy",
        "scratchy",
        "itchy",
        "uncomfortable",
        "broke",
        "broken",
        "tore",
        "torn",
        "ripped",
        "faded",
        "shrank",
        "shrunk",
        "defective",
        "refund",
        "waste",
        "overpriced",
        "misleading",
        "inaccurate",
        "smelly",
        "odor",
        "useless",
        "junk",
        "garbage",
        "regret",
        "annoying",
        "stiff",
        "rough",
        "unraveled",
        "frayed",
        "pilling",
        "mediocre",
        "underwhelming",
        "wobbly",
        "crooked",
        "stained",
        "damaged",
    }
)

#: Multi-word signals the unigram lexicon would miss or misread.
_POSITIVE_PHRASES: tuple[str, ...] = (
    "true to size",
    "fits well",
    "fits perfectly",
    "holds up",
    "well made",
    "well-made",
    "good quality",
    "great quality",
    "high quality",
    "worth every penny",
    "as described",
    "better than expected",
    "would buy again",
    "buy again",
    "no complaints",
)

_NEGATIVE_PHRASES: tuple[str, ...] = (
    "fell apart",
    "falling apart",
    "not worth",
    "waste of money",
    "poor quality",
    "cheap material",
    "cheaply made",
    "not as described",
    "false advertising",
    "runs small",
    "runs large",
    "run small",
    "run large",
    "too tight",
    "too loose",
    "sent back",
    "had to return",
    "stopped working",
    "came apart",
    "wrong size",
    "not true to size",
    "lasted a week",
    "lasted a month",
)

_NEGATORS: frozenset[str] = frozenset(
    {
        "not",
        "no",
        "never",
        "dont",
        "doesnt",
        "didnt",
        "isnt",
        "wasnt",
        "arent",
        "werent",
        "wont",
        "cant",
        "cannot",
        "couldnt",
        "wouldnt",
        "hardly",
        "barely",
        "neither",
        "nor",
        "without",
    }
)

#: How many tokens after a negator stay flipped.
_NEGATION_WINDOW = 3

_TOKEN_RE = re.compile(r"[a-z']+")
_SENTENCE_RE = re.compile(r"[.!?\n;]+")


@dataclass(frozen=True)
class Sentiment:
    """Polarity of one piece of text."""

    score: float
    positive_hits: int
    negative_hits: int

    @property
    def total_hits(self) -> int:
        return self.positive_hits + self.negative_hits

    @property
    def label(self) -> str:
        if self.total_hits == 0:
            return "neutral"
        if self.score >= 0.25:
            return "positive"
        if self.score <= -0.25:
            return "negative"
        return "mixed"


def _normalize(text: str) -> str:
    return (text or "").lower().replace("’", "'")


def _tokens(text: str) -> list[str]:
    # Strip apostrophes so "doesn't" matches the negator set as "doesnt".
    return [token.replace("'", "") for token in _TOKEN_RE.findall(text)]


def score_text(text: str) -> Sentiment:
    """Polarity of ``text`` in [-1, 1], with the hit counts behind it."""
    lowered = _normalize(text)
    if not lowered.strip():
        return Sentiment(0.0, 0, 0)

    positive = 0
    negative = 0

    # Phrases first: they are more specific than the unigrams they contain, and
    # each match is removed so its words are not also counted individually.
    for phrase in _POSITIVE_PHRASES:
        hits = lowered.count(phrase)
        if hits:
            positive += hits
            lowered = lowered.replace(phrase, " ")
    for phrase in _NEGATIVE_PHRASES:
        hits = lowered.count(phrase)
        if hits:
            negative += hits
            lowered = lowered.replace(phrase, " ")

    tokens = _tokens(lowered)
    negated_for = 0
    for token in tokens:
        if token in _NEGATORS:
            negated_for = _NEGATION_WINDOW
            continue
        is_positive = token in _POSITIVE
        is_negative = token in _NEGATIVE
        if is_positive or is_negative:
            flipped = negated_for > 0
            if is_positive:
                negative += 1 if flipped else 0
                positive += 0 if flipped else 1
            else:
                positive += 1 if flipped else 0
                negative += 0 if flipped else 1
        if negated_for > 0:
            negated_for -= 1

    total = positive + negative
    if total == 0:
        return Sentiment(0.0, 0, 0)
    return Sentiment(round((positive - negative) / total, 4), positive, negative)


def sentences(text: str) -> list[str]:
    """Split text into trimmed, non-empty sentences for aspect analysis."""
    return [part.strip() for part in _SENTENCE_RE.split(text or "") if part.strip()]
