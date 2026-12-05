from datetime import date
from uuid import UUID

import pytest
from pydantic import ValidationError

from scoring.schemas import (
    AssessmentContext, CostItem, EconomicCycle, FinancialHistory, FinancialTransaction, FinancingTerms,
)


@pytest.mark.parametrize("value", ["1200", 1200.0, True, 0, -1, 2**63])
def test_confirmed_transaction_amount_is_a_positive_bigint(value):
    with pytest.raises(ValidationError, match="amount_millimes"):
        FinancialTransaction(kind="business_receipt", occurred_on="2026-01-01", amount_millimes=value, provenance="actual")


def test_integer_limit_and_uuid_validation():
    payload = dict(kind="business_receipt", occurred_on="2026-01-01", amount_millimes=2**63 - 1, provenance="actual")
    transaction = FinancialTransaction(**payload)
    assert transaction.id.version == 4
    assert transaction.amount_millimes == 2**63 - 1
    with pytest.raises(ValidationError, match="version 4"):
        FinancialTransaction(id=UUID("88888888-8888-1888-8888-888888888888"), **payload)
    with pytest.raises(ValidationError, match="currency"):
        FinancialTransaction(currency="USD", **payload)


def test_drafts_keep_unknown_amounts_and_mixed_cost_components():
    payload = dict(label="Electricity", category="Workshop", purpose="business_operating", provenance="declared")
    fixed = CostItem(behavior="fixed", **payload)
    mixed = CostItem(behavior="mixed", fixed_component_millimes=10, variable_component_millimes=17, **payload)
    partial_mixed = CostItem(behavior="mixed", fixed_component_millimes=10, **payload)
    assert fixed.amount_millimes is None
    assert mixed.known_amount_millimes() == 27
    assert partial_mixed.known_amount_millimes() is None
    with pytest.raises(ValidationError, match="mixed"):
        CostItem(behavior="variable", fixed_component_millimes=10, **payload)
    with pytest.raises(ValidationError, match="match"):
        CostItem(behavior="mixed", amount_millimes=28, fixed_component_millimes=10, variable_component_millimes=17, **payload)


def test_dates_and_agricultural_cycles_are_ordered():
    with pytest.raises(ValidationError, match="after the assessment"):
        AssessmentContext(as_of="2026-05-02", observation_period={"start": "2026-05-01", "end": "2026-05-03"})
    with pytest.raises(ValidationError, match="fit within"):
        EconomicCycle(
            label="Planting", provenance="declared", period={"start": "2026-03-01", "end": "2026-06-30"},
            planting_period={"start": "2026-02-01", "end": "2026-04-01"},
        )


def test_duplicate_events_are_idempotent_and_conflicts_are_rejected():
    event = FinancialTransaction(kind="business_receipt", occurred_on=date(2026, 1, 1), amount_millimes=57, provenance="actual")
    assert FinancialHistory(transactions=[event, event.model_copy()]).transactions == [event]
    correction = event.model_copy(update={"amount_millimes": 59})
    with pytest.raises(ValidationError, match="same transaction ID"):
        FinancialHistory(transactions=[event, correction])


def test_an_installment_cannot_be_counted_as_two_payment_outcomes():
    payment = {
        "due_on": "2026-01-12", "provenance": "verified",
        "obligation_id": "714d21b4-1427-4f45-b7a7-040763020a6e",
    }
    with pytest.raises(ValidationError, match="one payment outcome"):
        FinancialHistory(obligation_payments=[payment | {"outstanding": True}, payment | {"paid_on": "2026-01-14"}])


def test_financing_contract_only_reconciles_supplied_costs():
    assert FinancingTerms(provenance="declared", principal_millimes=1000).fees_millimes is None
    payload = dict(
        provenance="declared", principal_millimes=1000, financing_cost_millimes=10, fees_millimes=0,
        insurance_millimes=0, installments=[
            {"due_on": "2026-04-01", "amount_millimes": 504},
            {"due_on": "2026-05-01", "amount_millimes": 506},
        ],
    )
    assert len(FinancingTerms(**payload).installments) == 2
    with pytest.raises(ValidationError, match="must sum"):
        FinancingTerms(**(payload | {"fees_millimes": 1}))
