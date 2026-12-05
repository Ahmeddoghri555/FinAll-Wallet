from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from fixtures.profiles import fictional_profiles
from scoring.config import SCORING_SETTINGS
from scoring.engines import normalize, points
from scoring.schemas import (
    AssessmentContext, BusinessProfile, CostItem, DatePeriod, EconomicCycle, EntrepreneurProfile, FinancialHistory,
    FinancialObligation, FinancialProfile, FinancialTransaction, FinancingTerms, HistoryCoverage, HistoryStream,
    ObligationPayment, OperatingStatement, PartnerDocument, Provenance, Segment, TransactionKind, WalletSnapshot,
)
from scoring.service import AssessmentRequest, assess_intelligence


PERIOD = DatePeriod(start=date(2026, 3, 1), end=date(2026, 5, 31))
WHEN = datetime(2026, 5, 31, tzinfo=UTC)
K = TransactionKind
P = Provenance.VERIFIED


@pytest.fixture
def new_activity():
    business = BusinessProfile(segment=Segment.IRREGULAR_INCOME, sector="solar_equipment_repair", activity="Solar dryer repair")
    obligation = FinancialObligation(
        label="Equipment", category="Financing", is_debt=True, outstanding_millimes=350_000,
        next_due_on=date(2026, 6, 12), installment_millimes=90_000, provenance=P,
    )
    profile = FinancialProfile(
        business=business, provenance=P, obligations=[obligation], obligations_disclosed=True,
        costs=[CostItem(label="Covered operating budget", category="Repair", purpose="business_operating",
                        behavior="variable", amount_millimes=1_800_000, period=PERIOD, provenance=P)],
    )
    transactions = [
        FinancialTransaction(kind=kind, amount_millimes=amount, occurred_on=date(2026, month, 12),
                             provenance=P, counterparty_key=f"client-{month}" if kind == K.BUSINESS_RECEIPT else None)
        for month, sales in ((3, 850_000), (4, 1_050_000), (5, 950_000))
        for kind, amount in (
            (K.BUSINESS_RECEIPT, sales), (K.OPERATING_EXPENSE, 600_000), (K.PERSONAL_ESSENTIAL, 110_000),
            (K.DEBT_REPAYMENT, 90_000), (K.SAVINGS_DEPOSIT, 30_000),
        )
    ]
    history = FinancialHistory(
        transactions=transactions,
        coverage=[HistoryCoverage(period=PERIOD, streams=set(HistoryStream), provenance=P)],
        wallet_snapshots=[WalletSnapshot(as_of=PERIOD.end, available_balance_millimes=1_200_000,
                                         reserve_millimes=1_500_000, provenance=P)],
        operating_statements=[OperatingStatement(
            period=PERIOD, net_revenue_millimes=2_850_000, operating_expenses_millimes=790_000,
            cost_of_goods_sold_millimes=820_000, provenance=P,
        )],
        obligation_payments=[
            ObligationPayment(obligation_id=obligation.id, due_on=date(2026, month, 12),
                              paid_on=date(2026, month, 12), provenance=P)
            for month in (3, 4, 5)
        ],
    )
    return AssessmentRequest(profile=profile, history=history, context=AssessmentContext(as_of=PERIOD.end, observation_period=PERIOD))


def run(request, settings=SCORING_SETTINGS):
    return assess_intelligence(request, settings, calculated_at=WHEN)


def contribution(score, key):
    return next(entry for entry in score.contributions if entry.key == key)


def revise_history(request, **changes):
    return request.model_copy(update={"history": request.history.model_copy(update=changes)})


def amend_amount(request, kind, change):
    return revise_history(request, transactions=[
        item.model_copy(update={"amount_millimes": item.amount_millimes + change}) if item.kind == kind else item
        for item in request.history.transactions
    ])


def test_custom_profile_computes_all_dimensions_and_financial_indicators(new_activity):
    result = run(new_activity)
    assert result.assessment.strategy == Segment.IRREGULAR_INCOME
    assert result.assessment.engine_version == "0.2.0"
    assert set(result.financial_dna) == {
        "income_stability", "cash_flow_health", "savings_behavior",
        "repayment_capacity", "financial_discipline", "financial_resilience",
    }
    all_scores = [result.credit, result.financial_health, *result.financial_dna.values()]
    assert all(score.status == "assessed" and 0 <= score.score <= 100 for score in all_scores)
    assert result.credit.score != result.financial_health.score
    assert result.features.cash.disposable_cash_flow_millimes == 450_000
    assert result.indicators["profit_millimes"].value_millimes == 1_240_000
    assert result.indicators["outstanding_obligations_millimes"].value_millimes == 350_000
    assert result.indicators["debt_service_coverage"].value == Decimal("2.666667")
    assert result.indicators["essential_expense_coverage"].value > Decimal(13)
    assert result.indicators["operating_margin"].provenance == [P]
    assert result.indicators["late_payments"].value == 0
    assert result.indicators["history_days"].value == 92
    assert result.credit_readiness.status == "ready_for_review"
    assert result.credit_readiness.affordability_status == "not_requested"


def test_weighted_scores_cover_and_reconcile_available_criteria(new_activity):
    result = run(revise_history(new_activity, obligation_payments=[], operating_statements=[]))
    assert result.credit.coverage.available_ratio == Decimal(".85")
    assert result.financial_health.coverage.available_ratio == Decimal(".80")
    assert contribution(result.credit, "repayment_history").normalized_score is None
    assert contribution(result.financial_health, "profitability").normalized_score is None
    for score in (result.credit, result.financial_health, *result.financial_dna.values()):
        available = [entry for entry in score.contributions if entry.normalized_score is not None]
        raw = sum(entry.normalized_score * entry.weight / score.coverage.available_weight for entry in available)
        assert score.score == points(raw)
        assert score.score == sum(entry.contributed_points for entry in available)
    assert "MISSING_REPAYMENT_HISTORY" in result.credit.reason_codes
    assert result.indicators["late_payments"].value is None
    assert not any(flag.code == "LATE_PAYMENT_HISTORY" for flag in result.credit.risk_flags)


def test_missing_savings_differs_from_confirmed_zero(new_activity):
    records = [item for item in new_activity.history.transactions if item.kind != K.SAVINGS_DEPOSIT]
    zero = revise_history(new_activity, transactions=records)
    missing = revise_history(zero, coverage=[HistoryCoverage(
        period=PERIOD, provenance=P, streams=set(HistoryStream) - {HistoryStream.SAVINGS_TRANSFERS},
    )])
    zero_result, missing_result = run(zero), run(missing)
    assert zero_result.indicators["savings_rate"].value == 0
    assert zero_result.financial_dna["savings_behavior"].score == 25
    assert missing_result.indicators["savings_rate"].value is None
    assert missing_result.financial_dna["savings_behavior"].score is None


def test_liquidity_and_repayment_are_mandatory_even_when_weighted_coverage_is_high(new_activity):
    no_liquidity = run(revise_history(new_activity, wallet_snapshots=[]))
    assert no_liquidity.credit.coverage.available_ratio >= Decimal(".60")
    assert no_liquidity.credit.score is None
    assert "MISSING_LIQUIDITY_EVIDENCE" in no_liquidity.credit.reason_codes
    assert no_liquidity.financial_health.score is not None
    no_capacity = run(revise_history(new_activity, coverage=[HistoryCoverage(
        period=PERIOD, provenance=P, streams=set(HistoryStream) - {HistoryStream.PERSONAL_ESSENTIALS},
    )]))
    assert no_capacity.credit.score is None
    assert "INCOMPLETE_CASH_FLOW_EVIDENCE" in no_capacity.credit.reason_codes


def test_snapshot_age_and_estimated_evidence_block_credit_publication(new_activity):
    snapshot = new_activity.history.wallet_snapshots[0]
    weak = run(revise_history(new_activity, wallet_snapshots=[snapshot.model_copy(update={"provenance": Provenance.ESTIMATED})]))
    assert weak.credit.coverage.available_ratio == 1
    assert weak.credit.score is None and weak.financial_health.status == "provisional"
    assert "UNVERIFIED_FINANCIAL_DATA" in weak.credit.reason_codes
    stale = run(revise_history(new_activity, wallet_snapshots=[snapshot.model_copy(update={"as_of": PERIOD.start})]))
    assert stale.credit.score is None
    assert "STALE_WALLET_SNAPSHOT" in stale.credit.reason_codes
    assert "MISSING_RESERVE_EVIDENCE" in {item.code for item in stale.credit_readiness.missing_information}


def test_distress_survives_weak_and_incomplete_evidence(new_activity):
    distress = amend_amount(new_activity, K.DEBT_REPAYMENT, 410_000)
    obligation = distress.profile.obligations[0].model_copy(update={"next_due_on": date(2026, 5, 20)})
    distress = distress.model_copy(update={"profile": distress.profile.model_copy(update={"obligations": [obligation]})})
    assessment = run(distress)
    assert {"NEGATIVE_DISPOSABLE_CASH_FLOW", "HIGH_DEBT_BURDEN", "OVERDUE_OBLIGATIONS"} <= {
        item.code for item in assessment.credit.risk_flags
    }
    assert assessment.credit.status == "provisional"
    assert assessment.financial_health.score > assessment.credit.score
    partial = run(revise_history(distress, coverage=[]))
    assert partial.credit.score is None
    assert {"OBSERVED_CASH_SHORTFALL", "OVERDUE_OBLIGATIONS"} <= {item.code for item in partial.credit.risk_flags}
    assert "MISSING_REPAYMENT_HISTORY" not in partial.credit.reason_codes


def test_negative_operating_cash_stays_visible_without_personal_and_debt_coverage(new_activity):
    expensive = amend_amount(new_activity, K.OPERATING_EXPENSE, 600_000)
    result = run(revise_history(expensive, coverage=[HistoryCoverage(
        period=PERIOD, provenance=P, streams={HistoryStream.REVENUE, HistoryStream.OPERATING_CASH},
    )]))
    assert result.credit.score is None
    assert result.features.cash.disposable_cash_flow_millimes is None
    assert "NEGATIVE_OPERATING_CASH_FLOW" in {item.code for item in result.credit.risk_flags}


def test_partial_history_and_new_business_get_actions(new_activity):
    result = run(revise_history(new_activity, transactions=[], coverage=[], wallet_snapshots=[],
                                operating_statements=[], obligation_payments=[]))
    assert result.credit.score is None
    assert result.credit_readiness.status == "insufficient_data"
    assert "INSUFFICIENT_HISTORY" in result.credit.reason_codes
    assert result.credit_readiness.missing_information[0].action
    assert not result.explanations.counterfactuals


def test_agriculture_normalizes_harvests_and_requires_complete_production_cycles():
    farm = next(case.data for case in fictional_profiles() if case.key == "farm")
    result = run(farm)
    assert result.assessment.strategy == Segment.AGRICULTURE
    assert result.indicators["income_regularity"].value == 1
    assert len(result.features.income_periods) == 2
    assert result.features.observation_days == 181
    assert result.economic_context.inter_harvest_expenses_millimes > 0
    assert contribution(result.credit, "liquidity").indicator.key == "inter_harvest_liquidity"
    assert "SEASONAL_INCOME_PATTERN" in result.credit.reason_codes
    incomplete = farm.profile.business.model_copy(update={"economic_cycles": [
        EconomicCycle(label="Harvest only", provenance="fictional", harvest_period=cycle.harvest_period)
        for cycle in farm.profile.business.economic_cycles
    ]})
    unavailable = run(farm.model_copy(update={"profile": farm.profile.model_copy(update={"business": incomplete})}))
    assert len(unavailable.features.income_periods) == 2
    assert unavailable.indicators["income_variability"].value is None
    assert unavailable.credit.score is None
    assert unavailable.financial_dna["income_stability"].score is None
    assert "INSUFFICIENT_SEASONAL_CYCLES" in unavailable.credit.reason_codes


def test_seasonal_calendar_checks_documented_due_amount_separately_from_past_outflows():
    farm = next(case.data for case in fictional_profiles() if case.key == "farm")
    cycle = EconomicCycle(
        label="Upcoming harvest", provenance=Provenance.DECLARED,
        harvest_period=DatePeriod(start=date(2026, 8, 10), end=date(2026, 8, 20)),
    )
    business = farm.profile.business.model_copy(update={"economic_cycles": [*farm.profile.business.economic_cycles, cycle]})
    obligation = FinancialObligation(
        label="Pre-harvest installment", category="Supplier", installment_millimes=660_000,
        outstanding_millimes=660_000, next_due_on=date(2026, 7, 20), provenance=P,
    )
    alternative = farm.model_copy(update={"profile": farm.profile.model_copy(update={
        "business": business, "obligations": [obligation],
    })})
    examined = run(alternative)
    seasonal_due = examined.indicators["scheduled_before_harvest_millimes"]
    assert seasonal_due.value_millimes == 660_000
    assert seasonal_due.observation_period.end == date(2026, 8, 9)
    assert seasonal_due.evidence_quality == "declared"
    assert "UPCOMING_SEASONAL_OBLIGATIONS" in examined.credit.reason_codes
    assert examined.economic_context.inter_harvest_expenses_millimes == run(farm).economic_context.inter_harvest_expenses_millimes


def test_identity_and_activity_label_do_not_change_scoring(new_activity):
    copy = new_activity.profile.model_copy(update={
        "id": uuid4(),
        "entrepreneur": EntrepreneurProfile(display_name="Different name"),
        "business": new_activity.profile.business.model_copy(update={"sector": "tailoring", "activity": "Another activity"}),
    })
    a = run(new_activity)
    b = run(new_activity.model_copy(update={"profile": copy}))
    assert (a.financial_dna, a.credit, a.financial_health, a.indicators) == (b.financial_dna, b.credit, b.financial_health, b.indicators)
    assert a == run(new_activity)


def test_monotonic_risk_contributions_and_configurable_weights(new_activity):
    base = run(new_activity)
    cheaper = run(amend_amount(new_activity, K.OPERATING_EXPENSE, -100_000))
    indebted = run(amend_amount(new_activity, K.DEBT_REPAYMENT, 220_000))
    assert contribution(cheaper.credit, "repayment_capacity").normalized_score > contribution(base.credit, "repayment_capacity").normalized_score
    assert cheaper.financial_health.score >= base.financial_health.score
    assert contribution(indebted.credit, "debt_burden").normalized_score < contribution(base.credit, "debt_burden").normalized_score
    credit = SCORING_SETTINGS.credit
    settings = replace(SCORING_SETTINGS, credit=replace(credit, rules=tuple(
        replace(rule, weight=45) if rule.key == "liquidity" else rule for rule in credit.rules
    )))
    changed = run(new_activity, settings)
    assert changed.credit.score != base.credit.score and changed.financial_health == base.financial_health
    assert changed.credit.coverage.total_weight == 130
    lower_is_better = next(rule for rule in credit.rules if rule.key == "debt_burden")
    assert [normalize(value, lower_is_better) for value in map(Decimal, ("0", ".25", "1"))] == [100, 50, 0]


def test_counterfactuals_recalculate_the_same_policies(new_activity):
    initial = run(new_activity)
    scenario = initial.explanations.counterfactuals[0]
    assert scenario.code == "LOWER_OPERATING_EXPENSES"
    explicit = run(amend_amount(new_activity, K.OPERATING_EXPENSE, -60_000))
    assert scenario.change_millimes == -180_000
    assert scenario.credit.alternative_score == explicit.credit.score
    assert scenario.financial_health.alternative_score == explicit.financial_health.score
    assert scenario.credit.change_points == explicit.credit.score - initial.credit.score
    assert new_activity.history.transactions[1].amount_millimes == 600_000


def test_readiness_keeps_partner_documents_and_affordability_separate(new_activity):
    business = new_activity.profile.business.model_copy(update={"requires_financing": True, "financing_need_millimes": 100_000})
    profile = new_activity.profile.model_copy(update={"business": business})
    document = PartnerDocument(code="REV1", label="Document demandé")
    requested = new_activity.model_copy(update={"profile": profile, "partner_documents": [document]})
    result = run(requested)
    assert result.credit == run(new_activity).credit
    assert result.credit_readiness.affordability_status == "terms_incomplete"
    assert "installments" in result.credit_readiness.missing_financing_fields
    assert any(item.reference == "REV1" and item.code == "PARTNER_DOCUMENT_MISSING"
               for item in result.credit_readiness.missing_information)
    terms = FinancingTerms(
        provenance=P, principal_millimes=100_000, financing_cost_millimes=1000, fees_millimes=0, insurance_millimes=0,
        installments=[{"due_on": "2026-06-16", "amount_millimes": 101_000}],
    )
    complete = run(requested.model_copy(update={"financing_terms": terms, "partner_documents": []}))
    assert complete.credit_readiness.status == "ready_for_review"
    assert complete.credit_readiness.affordability_status == "requires_affordability_assessment"
