import pytest
from fastapi import HTTPException

from backend.app.core.intelligence_bridge import evaluate_financial_operation_with_guard

_PROFILE = {
    "provenance": "declared",
    "business": {"segment": "IRREGULAR_INCOME"},
}
_CONTEXT = {
    "as_of": "2026-06-30",
    "observation_period": {"start": "2026-01-01", "end": "2026-06-30"},
}


def test_bridge_runs_transaction_risk_and_real_financial_intelligence_service():
    result = evaluate_financial_operation_with_guard(
        amount_millimes=100_000,
        daily_spent_millimes=0,
        recent_transaction_count=0,
        financial_profile=_PROFILE,
        assessment_context=_CONTEXT,
    )

    assert result.risk_assessment.level == "LOW"
    assert result.risk_assessment.action == "ALLOW"
    assert result.intelligence_assessment is not None
    assert result.intelligence_assessment.assessment.engine_version
    assert result.intelligence_assessment.features.status == "insufficient_data"


def test_bridge_rejects_non_strict_millimes_amounts():
    for amount in (100.5, True, 0, -1):
        with pytest.raises(HTTPException) as exc_info:
            evaluate_financial_operation_with_guard(
                amount_millimes=amount,
                daily_spent_millimes=0,
                recent_transaction_count=0,
            )

        assert exc_info.value.status_code == 422


def test_bridge_requires_profile_and_context_together():
    with pytest.raises(HTTPException) as exc_info:
        evaluate_financial_operation_with_guard(
            amount_millimes=100,
            daily_spent_millimes=0,
            recent_transaction_count=0,
            financial_profile=_PROFILE,
        )

    assert exc_info.value.status_code == 422


def test_bridge_can_return_risk_without_intelligence_assessment():
    result = evaluate_financial_operation_with_guard(
        amount_millimes=100,
        daily_spent_millimes=0,
        recent_transaction_count=0,
    )

    assert result.risk_assessment.level == "LOW"
    assert result.intelligence_assessment is None
