"""The approval gate's rules, tested without a database or a clock (ADR-010)."""

from datetime import UTC, datetime, timedelta

import pytest

from backend.app.services import cart_policy as policy
from backend.app.services.cart_policy import CartActionError

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


def _confirm(**overrides):
    token = policy.new_token()
    args = {
        "status": "pending",
        "owner_id": "u1",
        "user_id": "u1",
        "stored_token_hash": policy.hash_token(token),
        "presented_token": token,
        "expires_at": NOW + timedelta(minutes=5),
        "now": NOW,
    }
    args.update(overrides)
    return policy.evaluate_confirmation(**args)


def test_tokens_are_random_and_only_their_hash_is_comparable() -> None:
    first, second = policy.new_token(), policy.new_token()
    assert first != second and len(first) >= 40
    assert policy.hash_token(first) != first
    assert policy.hash_token(first) == policy.hash_token(first)


@pytest.mark.parametrize(
    ("action", "asin", "quantity", "expected"),
    [
        ("add", "B01", None, ("add", "B01", 1)),
        ("add", " B01 ", 3, ("add", "B01", 3)),
        ("set_quantity", "B01", 10, ("set_quantity", "B01", 10)),
        ("remove", "B01", 5, ("remove", "B01", None)),
        ("clear", "ignored", 4, ("clear", None, None)),
    ],
)
def test_valid_requests_are_normalised(action, asin, quantity, expected) -> None:
    assert policy.validate_request(action, asin, quantity) == expected


@pytest.mark.parametrize(
    ("action", "asin", "quantity"),
    [
        ("checkout", "B01", 1),
        ("pay", None, None),
        ("add", None, 1),
        ("add", "", 1),
        ("add", "B01; DROP TABLE carts", 1),
        ("add", "B" * 21, 1),
        ("add", "B01", 0),
        ("add", "B01", 11),
        ("add", "B01", -2),
        ("add", "B01", True),
        ("set_quantity", "B01", None),
        ("set_quantity", "B01", 1.5),
    ],
)
def test_invalid_requests_are_refused(action, asin, quantity) -> None:
    with pytest.raises(CartActionError) as error:
        policy.validate_request(action, asin, quantity)
    assert error.value.code == "invalid"


def test_apply_add_accumulates_and_never_mutates_the_input() -> None:
    before = {"A": 2}
    after = policy.apply_to_quantities(before, "add", "A", 3)
    assert after == {"A": 5} and before == {"A": 2}
    assert policy.apply_to_quantities(after, "add", "B", 1) == {"A": 5, "B": 1}


def test_apply_set_remove_clear() -> None:
    assert policy.apply_to_quantities({"A": 5}, "set_quantity", "A", 2) == {"A": 2}
    assert policy.apply_to_quantities({"A": 5, "B": 1}, "remove", "A", None) == {"B": 1}
    assert policy.apply_to_quantities({"A": 5, "B": 1}, "clear", None, None) == {}


def test_per_item_limit_counts_what_is_already_in_the_cart() -> None:
    with pytest.raises(CartActionError) as error:
        policy.apply_to_quantities({"A": 8}, "add", "A", 3)
    assert error.value.code == "quantity_limit"


def test_distinct_item_limit() -> None:
    full = {f"P{i}": 1 for i in range(policy.MAX_DISTINCT_ITEMS)}
    with pytest.raises(CartActionError) as error:
        policy.apply_to_quantities(full, "add", "NEW", 1)
    assert error.value.code == "cart_full"
    # Raising an existing line is still fine when the cart is full.
    assert policy.apply_to_quantities(full, "add", "P0", 1)["P0"] == 2


def test_valid_token_on_a_pending_action_applies() -> None:
    assert _confirm() == "apply"


def test_another_user_gets_not_found_not_forbidden() -> None:
    with pytest.raises(CartActionError) as error:
        _confirm(user_id="intruder")
    assert error.value.code == "not_found"


def test_wrong_or_empty_token_is_refused() -> None:
    for presented in ("guess", ""):
        with pytest.raises(CartActionError) as error:
            _confirm(presented_token=presented)
        assert error.value.code == "bad_token"


def test_a_committed_action_replays_instead_of_applying_again() -> None:
    assert _confirm(status="committed") == "replay"


def test_replay_still_requires_the_token() -> None:
    with pytest.raises(CartActionError) as error:
        _confirm(status="committed", presented_token="guess")
    assert error.value.code == "bad_token"


def test_a_cancelled_action_can_never_be_committed() -> None:
    with pytest.raises(CartActionError) as error:
        _confirm(status="cancelled")
    assert error.value.code == "cancelled"


def test_expiry_is_decided_on_the_supplied_clock() -> None:
    expiry = NOW + timedelta(minutes=5)
    assert _confirm(expires_at=expiry, now=expiry - timedelta(seconds=1)) == "apply"
    assert _confirm(expires_at=expiry, now=expiry) == "expire"
    assert _confirm(expires_at=expiry, now=expiry + timedelta(days=1)) == "expire"
    assert _confirm(status="expired") == "expire"
