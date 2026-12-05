from datetime import date
from decimal import Decimal

from fixtures.profiles import fictional_profiles
from scoring.features import calculate_features
from scoring.schemas import (
    AssessmentContext, BusinessProfile, CostItem, DatePeriod, FinancialHistory, FinancialTransaction, HistoryCoverage,
    HistoryStream, OperatingStatement, Segment, TransactionKind, WalletSnapshot,
)
from scoring.service import assess_profile


WINDOW = DatePeriod(start=date(2026, 1, 1), end=date(2026, 3, 31))
CONTEXT = AssessmentContext(as_of=WINDOW.end, observation_period=WINDOW)
BUSINESS = BusinessProfile(activity="Mobile microscope repairs", sector="custom_repair", segment=Segment.IRREGULAR_INCOME)
K = TransactionKind


def events(rows):
    return [
        FinancialTransaction(kind=kind, amount_millimes=amount, occurred_on=day, **({"provenance": "actual"} | options))
        for kind, amount, day, options in rows
    ]


def calculate(*, transactions=(), streams=(), records=(), costs=(), **history):
    coverage = list(records)
    if streams:
        coverage.append(HistoryCoverage(period=WINDOW, streams=set(streams), provenance="declared"))
    return calculate_features(
        BUSINESS, list(costs), FinancialHistory(transactions=list(transactions), coverage=coverage, **history), CONTEXT,
    )


def test_missing_history_stays_unknown_but_complete_zero_history_is_an_observation():
    empty = calculate()
    assert empty.status == "insufficient_data"
    assert empty.cash.business_revenue_millimes is None
    assert empty.observed_cash is None
    assert "business_revenue_millimes" in empty.missing_features
    zero = calculate(streams=[HistoryStream.REVENUE])
    assert zero.status == "partial"
    assert zero.cash.business_revenue_millimes == 0
    assert zero.cash.operating_cash_flow_millimes is None
    assert zero.income_regularity == 0
    assert zero.income_variability is None


def test_partial_transaction_totals_do_not_masquerade_as_period_totals():
    transaction, = events([(K.BUSINESS_RECEIPT, 1000, WINDOW.start, {})])
    features = calculate(transactions=[transaction])
    assert features.observed_cash.business_revenue_millimes == 1000
    assert features.observed_cash.operating_expenses_millimes is None
    assert features.cash.business_revenue_millimes is None
    assert features.confirmed_transaction_count == 1


def test_cash_categories_are_independent_and_non_operating_inflows_do_not_raise_revenue():
    inputs = [
        (K.BUSINESS_RECEIPT, 1000, WINDOW.start, {"counterparty_key": "opaque-a"}),
        (K.BUSINESS_RECEIPT, 500, WINDOW.end, {"counterparty_key": "opaque-b"}),
        (K.CUSTOMER_REFUND, 100, WINDOW.end, {}),
        (K.OPERATING_EXPENSE, 450, WINDOW.start, {}),
        (K.INVENTORY_PURCHASE, 250, WINDOW.start, {}),
        (K.CAPITAL_EXPENDITURE, 99, WINDOW.end, {}),
        (K.PERSONAL_WITHDRAWAL, 30, WINDOW.end, {}),
        (K.PERSONAL_ESSENTIAL, 200, WINDOW.end, {}),
        (K.DEBT_REPAYMENT, 600, WINDOW.end, {}),
        (K.WALLET_RECHARGE, 1000, WINDOW.end, {}),
        (K.GIFT_RECEIVED, 300, WINDOW.end, {}),
        (K.LOAN_DISBURSEMENT, 3000, WINDOW.end, {}),
        (K.REFUND_RECEIVED, 24, WINDOW.end, {}),
        (K.PERSONAL_TRANSFER_IN, 45, WINDOW.end, {}),
        (K.INTERNAL_TRANSFER, 40000, WINDOW.end, {}),
        (K.SAVINGS_DEPOSIT, 70, WINDOW.end, {}),
        (K.SAVINGS_RELEASE, 13, WINDOW.end, {}),
        (K.BUSINESS_RECEIPT, 10000, WINDOW.end, {"status": "pending"}),
        (K.BUSINESS_RECEIPT, 10000, WINDOW.end, {"status": "reversed"}),
        (K.BUSINESS_RECEIPT, 10000, date(2026, 4, 1), {}),
    ]
    transactions = events(inputs)
    features = calculate(transactions=[*transactions, transactions[0]], streams=HistoryStream)
    cash = features.cash
    assert features.status == "covered"
    assert features.confirmed_transaction_count == 17
    assert cash.gross_revenue_millimes == 1500
    assert cash.business_revenue_millimes == 1400
    assert cash.operating_surplus_millimes == 950
    assert cash.operating_cash_flow_millimes == 700
    assert cash.repayment_capacity_millimes == 500
    assert cash.disposable_cash_flow_millimes == -100
    assert cash.net_cash_flow_millimes == 4140
    assert cash.net_savings_transfers_millimes == 57
    assert features.debt_burden == Decimal("1.2000")
    assert features.customer_concentration == Decimal("0.6667")
    assert features.income_source_concentration is None
    assert features.profit_millimes is None


def test_coverage_unions_adjacent_and_overlapping_days_but_never_fills_gaps():
    def record(start, end):
        return HistoryCoverage(
            period={"start": start, "end": end}, streams={HistoryStream.REVENUE}, provenance="actual",
        )

    january = record("2026-01-01", "2026-01-31")
    overlap = record("2026-01-23", "2026-02-08")
    gap = calculate(records=[january, overlap, record("2026-02-10", "2026-03-31")])
    assert gap.coverage[HistoryStream.REVENUE].covered_days == 89
    assert gap.cash.business_revenue_millimes is None
    assert len(gap.income_periods) == 2
    full = calculate(records=[january, overlap, record("2026-02-09", "2026-03-31")])
    assert full.coverage[HistoryStream.REVENUE].complete
    assert full.cash.business_revenue_millimes == 0


def test_planned_costs_group_by_purpose_behavior_and_frequency_without_changing_cash():
    base = dict(purpose="business_operating", label="Delivery", category="Custom category", provenance="estimated")
    terms = [
        CostItem(**base, behavior="fixed", frequency="monthly", amount_millimes=190),
        CostItem(**base, behavior="fixed", frequency="monthly"),
        CostItem(**base, behavior="variable", frequency="weekly", amount_millimes=70),
        CostItem(**base, behavior="mixed", frequency="monthly", fixed_component_millimes=30, variable_component_millimes=2),
        CostItem(**base, behavior="exceptional", frequency="one_off", due_on="2026-04-20", amount_millimes=900),
    ]
    features = calculate(costs=terms)
    assert [(group.behavior, group.known_subtotal_millimes, group.missing_count) for group in features.planned_costs] == [
        ("fixed", 190, 1), ("mixed", 32, 0), ("variable", 70, 0),
    ]
    assert features.cash.operating_expenses_millimes is None


def test_profit_uses_cogs_and_rounds_balance_to_whole_millimes():
    statement = OperatingStatement(
        period=WINDOW, provenance="verified", net_revenue_millimes=300, operating_expenses_millimes=55,
        cost_of_goods_sold_millimes=145,
    )
    snapshots = [
        WalletSnapshot(as_of=WINDOW.start, available_balance_millimes=10, provenance="verified"),
        WalletSnapshot(as_of=WINDOW.end, available_balance_millimes=11, provenance="verified"),
        WalletSnapshot(as_of="2026-04-01", available_balance_millimes=9999, provenance="verified"),
    ]
    features = calculate(operating_statements=[statement], wallet_snapshots=snapshots)
    assert features.profit_millimes == 100
    assert features.operating_margin == Decimal("0.3333")
    assert features.accounting_provenance == "verified"
    assert features.cash.operating_surplus_millimes is None
    assert features.average_available_balance_millimes == 11
    assert features.latest_available_balance_millimes == 11


def test_refund_heavy_accounting_period_reports_loss_without_an_unsupported_margin():
    statement = OperatingStatement(
        period=WINDOW, provenance="actual", net_revenue_millimes=-120, operating_expenses_millimes=45,
        cost_of_goods_sold_millimes=50,
    )
    features = calculate(operating_statements=[statement])
    assert features.profit_millimes == -215
    assert features.operating_margin is None
    assert features.missing_features["operating_margin"] == "non_positive_accounting_revenue"


def test_farming_uses_harvest_windows_and_other_fictional_cases_use_same_engine():
    cases = {profile.key: assess_profile(profile.data).features for profile in fictional_profiles()}
    assert len(cases) == 11
    farm = cases["farm"]
    assert farm.income_basis == "harvest_windows"
    assert [item.period.start.month for item in farm.income_periods] == [3, 6]
    assert farm.income_regularity == 1
    assert farm.income_variability is not None
    assert cases["new"].status == "insufficient_data"
    assert cases["negative"].cash.operating_cash_flow_millimes < 0
    assert cases["debt"].debt_burden == Decimal("0.8973")
    assert cases["debt"].late_payments == 1
    assert cases["reserves"].liquidity_coverage_months > 6
    assert cases["custom"].cash.business_revenue_millimes > 0
