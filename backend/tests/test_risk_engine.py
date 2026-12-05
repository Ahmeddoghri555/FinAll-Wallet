import pytest
from fastapi import HTTPException

from backend.app.core.config import settings
from backend.app.core.risk_engine import assess_transaction_risk


def test_normal_transaction_is_low_risk():
    result = assess_transaction_risk(
        amount_millimes=100_000,
        daily_spent_millimes=0,
        recent_transaction_count=0,
    )

    assert 0 <= result.score < 25
    assert result.level == "LOW"
    assert result.action == "ALLOW"
    assert result.reasons == ["Aucun signal de risque significatif détecté."]


@pytest.mark.parametrize(
    ("daily_spent_millimes", "recent_transaction_count"),
    [
        (settings.DEFAULT_DAILY_LIMIT_MILLIMES * 4 // 5 - 100_000, 0),
        (0, 10),
    ],
)
def test_high_daily_utilization_or_transaction_burst_is_medium(
    daily_spent_millimes,
    recent_transaction_count,
):
    result = assess_transaction_risk(
        amount_millimes=100_000,
        daily_spent_millimes=daily_spent_millimes,
        recent_transaction_count=recent_transaction_count,
    )

    assert 25 <= result.score < 60
    assert result.level == "MEDIUM"
    assert result.action == "STEP_UP_OR_REVIEW"
    assert result.reasons


def test_exceeding_per_transaction_limit_is_high_and_blocked():
    result = assess_transaction_risk(
        amount_millimes=settings.DEFAULT_TX_LIMIT_MILLIMES + 1,
        daily_spent_millimes=0,
        recent_transaction_count=0,
    )

    assert result.score == 60
    assert result.level == "HIGH"
    assert result.action == "BLOCK"
    assert any("dépasse le plafond" in reason for reason in result.reasons)


def test_combined_high_utilization_and_burst_are_high():
    amount = settings.DEFAULT_TX_LIMIT_MILLIMES * 4 // 5
    daily_spent = settings.DEFAULT_DAILY_LIMIT_MILLIMES * 4 // 5 - amount
    result = assess_transaction_risk(
        amount_millimes=amount,
        daily_spent_millimes=daily_spent,
        recent_transaction_count=5,
    )

    assert result.score == 70
    assert result.level == "HIGH"
    assert result.action == "BLOCK"
    assert len(result.reasons) == 3


def test_new_beneficiary_and_unusual_context_add_explained_signals():
    result = assess_transaction_risk(
        amount_millimes=1,
        daily_spent_millimes=0,
        recent_transaction_count=0,
        is_new_beneficiary=True,
        has_unusual_context=True,
    )

    assert result.score == 30
    assert result.level == "MEDIUM"
    assert result.action == "STEP_UP_OR_REVIEW"
    assert result.reasons == [
        "Nouveau bénéficiaire (+15 points).",
        "Contexte inhabituel signalé (+15 points).",
    ]


def test_score_is_capped_at_one_hundred():
    result = assess_transaction_risk(
        amount_millimes=max(
            settings.DEFAULT_TX_LIMIT_MILLIMES,
            settings.DEFAULT_DAILY_LIMIT_MILLIMES,
        )
        + 1,
        daily_spent_millimes=0,
        recent_transaction_count=10,
        is_new_beneficiary=True,
        has_unusual_context=True,
    )

    assert result.score == 100
    assert result.level == "HIGH"
    assert result.action == "BLOCK"


@pytest.mark.parametrize("amount", [1.5, True, 0, -1])
def test_invalid_amount_is_rejected(amount):
    with pytest.raises(HTTPException) as exc_info:
        assess_transaction_risk(
            amount_millimes=amount,
            daily_spent_millimes=0,
            recent_transaction_count=0,
        )

    assert exc_info.value.status_code == 422
