"""Session tokens and preference validation."""

import pytest

from backend.app.core.security import issue_token, verify_token
from backend.app.services.preferences import PreferenceError, validate_preference

SECRET = "x" * 40


def test_token_round_trip_and_expiry() -> None:
    token = issue_token("user-1", SECRET, ttl_seconds=60, now=1000)
    assert verify_token(token, SECRET, now=1059) == "user-1"
    assert verify_token(token, SECRET, now=1060) is None


def test_token_cannot_be_forged_or_reused_under_another_secret() -> None:
    token = issue_token("user-1", SECRET, ttl_seconds=60, now=1000)
    assert verify_token(token, "y" * 40, now=1001) is None
    payload, signature = token.split(".")
    other = issue_token("user-2", SECRET, ttl_seconds=60, now=1000).split(".")[0]
    assert verify_token(f"{other}.{signature}", SECRET, now=1001) is None
    assert verify_token(f"{payload}.{signature[:-2]}AA", SECRET, now=1001) is None


@pytest.mark.parametrize("junk", ["", "abc", "a.b", "...", "e30.e30", "💥.💥"])
def test_garbage_tokens_are_rejected_without_raising(junk: str) -> None:
    assert verify_token(junk, SECRET, now=1) is None


def test_list_preferences_are_cleaned_and_deduplicated() -> None:
    assert validate_preference("stores", [" Nike ", "nike", "", "Adidas"]) == ["Nike", "Adidas"]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("password", "x"),
        ("stores", "Nike"),
        ("stores", [1]),
        ("stores", [f"store {i}" for i in range(11)]),
        ("stores", ["x" * 61]),
        ("max_price", "50"),
        ("max_price", 0),
        ("max_price", True),
        ("min_rating", 5.5),
        ("style_notes", ["a"]),
        ("style_notes", "x" * 301),
    ],
)
def test_invalid_preferences_are_refused(key, value) -> None:
    with pytest.raises(PreferenceError):
        validate_preference(key, value)


def test_numeric_and_text_preferences() -> None:
    assert validate_preference("max_price", 60) == 60.0
    assert validate_preference("min_rating", 4) == 4.0
    assert validate_preference("style_notes", "  minimal   and neutral ") == "minimal and neutral"
