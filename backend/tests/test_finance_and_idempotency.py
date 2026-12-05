from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.app.core.finance_guard import (
    assert_wallet_ownership,
    enforce_daily_limit,
    enforce_per_transaction_limit,
    enforce_transaction_limits,
    validate_millimes_amount,
)
from backend.app.core.idempotency import IdempotencyManager


@pytest.mark.parametrize("amount", [1.5, True, 0, -1, "100", None])
def test_validate_millimes_amount_rejects_non_positive_or_non_integer(amount):
    with pytest.raises(HTTPException) as exc_info:
        validate_millimes_amount(amount)

    assert exc_info.value.status_code == 422


def test_validate_millimes_amount_accepts_strict_positive_integer():
    assert validate_millimes_amount(1) == 1


def test_per_transaction_limit_is_enforced_separately():
    with pytest.raises(HTTPException) as exc_info:
        enforce_per_transaction_limit(101, tx_limit=100)

    assert exc_info.value.status_code == 422
    assert "transaction" in exc_info.value.detail


def test_daily_limit_is_enforced_separately():
    with pytest.raises(HTTPException) as exc_info:
        enforce_daily_limit(1, daily_spent_millimes=100, daily_limit=100)

    assert exc_info.value.status_code == 422
    assert "journalier" in exc_info.value.detail


def test_valid_transaction_can_exceed_daily_limit_without_exceeding_tx_limit():
    with pytest.raises(HTTPException) as exc_info:
        enforce_transaction_limits(
            amount_millimes=80,
            daily_spent_millimes=30,
            tx_limit=100,
            daily_limit=100,
        )

    assert exc_info.value.status_code == 422
    assert "journalier" in exc_info.value.detail


def test_transaction_within_both_limits_is_allowed():
    enforce_transaction_limits(
        amount_millimes=50,
        daily_spent_millimes=30,
        tx_limit=100,
        daily_limit=100,
    )


def test_wallet_ownership_allows_owner_and_admin_but_rejects_other_user():
    owner_id = uuid4()
    actor_id = uuid4()

    assert_wallet_ownership(owner_id, owner_id)
    assert_wallet_ownership(owner_id, actor_id, {"ADMIN"})
    with pytest.raises(HTTPException) as exc_info:
        assert_wallet_ownership(owner_id, actor_id, {"CLIENT"})

    assert exc_info.value.status_code == 403


def test_idempotency_replays_identical_payload_and_rejects_changed_payload():
    manager = IdempotencyManager()
    actor_id = uuid4()
    payload = {"amount_millimes": 1250}
    operation_calls = 0

    def operation():
        nonlocal operation_calls
        operation_calls += 1
        return {"transaction_id": "tx-1"}

    response, replay = manager.execute(
        actor_id, "POST /wallet/transfer", "request-123", payload, operation
    )
    repeated_response, repeated_replay = manager.execute(
        actor_id, "POST /wallet/transfer", "request-123", payload, operation
    )

    assert response == {"transaction_id": "tx-1"}
    assert replay is False
    assert repeated_response == response
    assert repeated_replay is True
    assert operation_calls == 1

    with pytest.raises(HTTPException) as exc_info:
        manager.execute(
            actor_id,
            "POST /wallet/transfer",
            "request-123",
            {"amount_millimes": 1500},
            operation,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "Conflit de clé d'idempotence"
    assert operation_calls == 1


@pytest.mark.parametrize("key", ["", "contains space", "bad/key", "x" * 129])
def test_idempotency_rejects_unsafe_keys(key):
    with pytest.raises(HTTPException) as exc_info:
        IdempotencyManager().execute(
            uuid4(), "POST /wallet/transfer", key, {}, lambda: {}
        )

    assert exc_info.value.status_code == 422
