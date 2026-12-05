from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Literal

from pydantic import Field

from scoring.config import FEATURE_SETTINGS, FeatureSettings
from scoring.schemas import (
    AssessmentContext, BusinessProfile, Contract, CostBehavior, CostItem, CostPurpose, DatePeriod,
    FinancialHistory, FinancialTransaction, Frequency, HistoryStream, Provenance, Segment,
    TransactionKind, TransactionStatus,
)


class CashSummary(Contract):
    gross_revenue_millimes: int | None = None
    customer_refunds_millimes: int | None = None
    business_revenue_millimes: int | None = None
    operating_expenses_millimes: int | None = None
    inventory_purchases_millimes: int | None = None
    operating_surplus_millimes: int | None = None
    operating_cash_flow_millimes: int | None = None
    capital_expenditure_millimes: int | None = None
    personal_essentials_millimes: int | None = None
    personal_withdrawals_millimes: int | None = None
    debt_service_millimes: int | None = None
    net_cash_flow_millimes: int | None = None
    repayment_capacity_millimes: int | None = None
    disposable_cash_flow_millimes: int | None = None
    net_savings_transfers_millimes: int | None = None


class StreamCoverage(Contract):
    covered_days: int
    complete: bool
    provenance: list[Provenance]


class CostGroup(Contract):
    purpose: CostPurpose
    behavior: CostBehavior
    frequency: Frequency | None
    known_subtotal_millimes: int | None
    known_count: int
    missing_count: int
    provenance: list[Provenance]


class IncomePeriod(Contract):
    period: DatePeriod
    revenue_millimes: int


class FinancialFeatures(Contract):
    status: Literal["insufficient_data", "partial", "covered"]
    observation_period: DatePeriod
    observation_days: int
    confirmed_transaction_count: int
    first_observed_on: date | None = None
    last_observed_on: date | None = None
    business_age_days: int | None = None
    coverage: dict[HistoryStream, StreamCoverage]
    transaction_provenance: dict[Provenance, int]
    observed_cash: CashSummary | None = None
    cash: CashSummary
    planned_costs: list[CostGroup]
    profit_millimes: int | None = None
    operating_margin: Decimal | None = None
    accounting_provenance: Provenance | None = None
    income_basis: Literal["calendar_months", "harvest_windows"]
    income_periods: list[IncomePeriod]
    income_variability: Decimal | None = None
    income_regularity: Decimal | None = None
    customer_concentration: Decimal | None = None
    income_source_concentration: Decimal | None = None
    average_available_balance_millimes: int | None = None
    balance_sample_count: int
    latest_wallet_snapshot_on: date | None = None
    latest_wallet_provenance: Provenance | None = None
    latest_available_balance_millimes: int | None = None
    reserve_millimes: int | None = None
    liquidity_coverage_months: Decimal | None = None
    cash_runway_days: Decimal | None = None
    debt_burden: Decimal | None = None
    repayment_records: int
    repayment_provenance: dict[Provenance, int]
    late_payments: int | None = None
    on_time_repayment_ratio: Decimal | None = None
    missing_features: dict[str, str] = Field(default_factory=dict)


K = TransactionKind
EXTERNAL_IN = {
    K.BUSINESS_RECEIPT, K.LOAN_DISBURSEMENT, K.WALLET_RECHARGE, K.PERSONAL_TRANSFER_IN,
    K.REFUND_RECEIVED, K.GIFT_RECEIVED, K.OTHER_INFLOW,
}
EXTERNAL_OUT = {
    K.CUSTOMER_REFUND, K.OPERATING_EXPENSE, K.INVENTORY_PURCHASE, K.CAPITAL_EXPENDITURE,
    K.PERSONAL_ESSENTIAL, K.PERSONAL_WITHDRAWAL, K.DEBT_REPAYMENT, K.WALLET_WITHDRAWAL,
    K.PERSONAL_TRANSFER_OUT, K.OTHER_OUTFLOW,
}
STREAM_KINDS = {
    HistoryStream.REVENUE: {K.BUSINESS_RECEIPT, K.CUSTOMER_REFUND},
    HistoryStream.OPERATING_CASH: {K.OPERATING_EXPENSE, K.INVENTORY_PURCHASE},
    HistoryStream.PERSONAL_ESSENTIALS: {K.PERSONAL_ESSENTIAL},
    HistoryStream.DEBT_SERVICE: {K.DEBT_REPAYMENT},
    HistoryStream.WALLET_CASH: EXTERNAL_IN | EXTERNAL_OUT,
    HistoryStream.SAVINGS_TRANSFERS: {K.SAVINGS_DEPOSIT, K.SAVINGS_RELEASE},
}


def _cash_summary(totals: Counter[TransactionKind], streams: set[HistoryStream]) -> CashSummary:
    revenue = HistoryStream.REVENUE in streams
    operating = HistoryStream.OPERATING_CASH in streams
    personal = HistoryStream.PERSONAL_ESSENTIALS in streams
    debt = HistoryStream.DEBT_SERVICE in streams
    wallet = HistoryStream.WALLET_CASH in streams
    savings = HistoryStream.SAVINGS_TRANSFERS in streams
    net_revenue = totals[K.BUSINESS_RECEIPT] - totals[K.CUSTOMER_REFUND]
    surplus = net_revenue - totals[K.OPERATING_EXPENSE]
    operating_cash = surplus - totals[K.INVENTORY_PURCHASE]
    capacity = operating_cash - totals[K.PERSONAL_ESSENTIAL]
    return CashSummary(
        gross_revenue_millimes=totals[K.BUSINESS_RECEIPT] if revenue else None,
        customer_refunds_millimes=totals[K.CUSTOMER_REFUND] if revenue else None,
        business_revenue_millimes=net_revenue if revenue else None,
        operating_expenses_millimes=totals[K.OPERATING_EXPENSE] if operating else None,
        inventory_purchases_millimes=totals[K.INVENTORY_PURCHASE] if operating else None,
        operating_surplus_millimes=surplus if revenue and operating else None,
        operating_cash_flow_millimes=operating_cash if revenue and operating else None,
        capital_expenditure_millimes=totals[K.CAPITAL_EXPENDITURE] if wallet else None,
        personal_essentials_millimes=totals[K.PERSONAL_ESSENTIAL] if personal else None,
        personal_withdrawals_millimes=totals[K.PERSONAL_WITHDRAWAL] if wallet else None,
        debt_service_millimes=totals[K.DEBT_REPAYMENT] if debt else None,
        net_cash_flow_millimes=(
            sum(totals[kind] for kind in EXTERNAL_IN) - sum(totals[kind] for kind in EXTERNAL_OUT)
            if wallet else None
        ),
        repayment_capacity_millimes=capacity if revenue and operating and personal else None,
        disposable_cash_flow_millimes=capacity - totals[K.DEBT_REPAYMENT]
        if revenue and operating and personal and debt else None,
        net_savings_transfers_millimes=totals[K.SAVINGS_DEPOSIT] - totals[K.SAVINGS_RELEASE] if savings else None,
    )


def _days(period: DatePeriod) -> int:
    return (period.end - period.start).days + 1


def stream_coverage(history: FinancialHistory, period: DatePeriod, stream: HistoryStream) -> StreamCoverage:
    spans, provenance = [], set()
    for record in history.coverage:
        if stream in record.streams:
            start, end = max(record.period.start, period.start), min(record.period.end, period.end)
            if start <= end:
                spans.append((start.toordinal(), end.toordinal()))
                provenance.add(record.provenance)
    days, previous_end = 0, 0
    for start, end in sorted(spans):
        days += max(0, end - max(start, previous_end + 1) + 1)
        previous_end = max(previous_end, end)
    return StreamCoverage(covered_days=days, complete=days == _days(period), provenance=sorted(provenance))


def confirmed_in_period(history: FinancialHistory, period: DatePeriod) -> list[FinancialTransaction]:
    return [
        transaction for transaction in history.transactions
        if transaction.status == TransactionStatus.CONFIRMED and period.includes(transaction.occurred_on)
    ]


def covered_cash(history: FinancialHistory, period: DatePeriod) -> CashSummary:
    """Reuse the main cash accounting rules for a shorter observation window."""
    complete = {stream for stream in HistoryStream if stream_coverage(history, period, stream).complete}
    totals: Counter[TransactionKind] = Counter()
    for transaction in confirmed_in_period(history, period):
        totals[transaction.kind] += transaction.amount_millimes
    return _cash_summary(totals, complete)


def _cost_groups(costs: list[CostItem], observation: DatePeriod) -> list[CostGroup]:
    groups = defaultdict(list)
    for cost in costs:
        if cost.period and (cost.period.start > observation.end or cost.period.end < observation.start):
            continue
        if cost.due_on and cost.frequency in (None, Frequency.ONE_OFF) and not observation.includes(cost.due_on):
            continue
        groups[cost.purpose, cost.behavior, cost.frequency].append(cost)
    output = []
    for (purpose, behavior, frequency), records in groups.items():
        values = [amount for cost in records if (amount := cost.known_amount_millimes()) is not None]
        output.append(CostGroup(
            purpose=purpose, behavior=behavior, frequency=frequency,
            known_subtotal_millimes=sum(values) if values else None,
            known_count=len(values), missing_count=len(records) - len(values),
            provenance=sorted({record.provenance for record in records}),
        ))
    return sorted(output, key=lambda group: (group.purpose, group.behavior, group.frequency or ""))


def _calendar_months(period: DatePeriod) -> list[DatePeriod]:
    months = []
    first = (period.start.year - 1) * 12 + period.start.month - 1
    last = (period.end.year - 1) * 12 + period.end.month - 1
    for index in range(first, last + 1):
        year, month = index // 12 + 1, index % 12 + 1
        window = DatePeriod(start=date(year, month, 1), end=date(year, month, monthrange(year, month)[1]))
        if period.contains(window):
            months.append(window)
    return months


def _harvest_windows(business: BusinessProfile, period: DatePeriod) -> list[DatePeriod]:
    # Merge overlapping or back-to-back harvests to count a continuous selling season once.
    windows = sorted(
        (cycle.harvest_period for cycle in business.economic_cycles if cycle.harvest_period),
        key=lambda window: window.start,
    )
    merged = []
    for window in windows:
        if merged and window.start.toordinal() <= merged[-1].end.toordinal() + 1:
            merged[-1] = DatePeriod(start=merged[-1].start, end=max(merged[-1].end, window.end))
        else:
            merged.append(window)
    return [window for window in merged if period.contains(window)]


def _income_periods(
    business: BusinessProfile, history: FinancialHistory, period: DatePeriod, transactions: list[FinancialTransaction],
) -> tuple[Literal["calendar_months", "harvest_windows"], list[IncomePeriod]]:
    seasonal = business.segment == Segment.AGRICULTURE or business.income_frequency == Frequency.SEASONAL
    windows = _harvest_windows(business, period) if seasonal else _calendar_months(period)
    covered = [window for window in windows if stream_coverage(history, window, HistoryStream.REVENUE).complete]
    daily = Counter()
    for transaction in transactions:
        if transaction.kind == K.BUSINESS_RECEIPT:
            daily[transaction.occurred_on] += transaction.amount_millimes
        elif transaction.kind == K.CUSTOMER_REFUND:
            daily[transaction.occurred_on] -= transaction.amount_millimes
    observations = iter(sorted(daily.items()))
    entry = next(observations, None)
    periods = []
    for window in covered:
        total = 0
        while entry and entry[0] <= window.end:
            if window.includes(entry[0]):
                total += entry[1]
            entry = next(observations, None)
        periods.append(IncomePeriod(period=window, revenue_millimes=total))
    return ("harvest_windows" if seasonal else "calendar_months"), periods


def _ratio(numerator: int, denominator: int) -> Decimal:
    with localcontext() as context:
        context.prec = 40
        return (Decimal(numerator) / denominator).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _variability(values: list[int]) -> Decimal | None:
    if sum(values) <= 0:
        return None
    # Population coefficient of variation, evaluated without floating-point money conversions.
    with localcontext() as context:
        context.prec = 50
        total = sum(values)
        scaled_variance = Decimal(len(values) * sum(value ** 2 for value in values) - total ** 2)
        return (scaled_variance.sqrt() / total).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def income_statistics(periods: list[IncomePeriod], minimum_periods: int) -> tuple[Decimal | None, Decimal | None]:
    if len(periods) < minimum_periods:
        return None, None
    revenues = [item.revenue_millimes for item in periods]
    return _ratio(sum(amount > 0 for amount in revenues), len(revenues)), _variability(revenues)


def _concentrations(receipts: list[FinancialTransaction]) -> tuple[Decimal | None, Decimal | None]:
    if not receipts:
        return None, None
    results = []
    total = sum(transaction.amount_millimes for transaction in receipts)
    for attribute in ("counterparty_key", "income_source_id"):
        shares = Counter()
        for transaction in receipts:
            shares[getattr(transaction, attribute)] += transaction.amount_millimes
        results.append(_ratio(max(shares.values()), total) if None not in shares else None)
    return results[0], results[1]


def calculate_features(
    business: BusinessProfile,
    costs: list[CostItem],
    history: FinancialHistory,
    context: AssessmentContext,
    settings: FeatureSettings = FEATURE_SETTINGS,
) -> FinancialFeatures:
    period = context.observation_period
    transactions = confirmed_in_period(history, period)
    totals: Counter[TransactionKind] = Counter()
    for transaction in transactions:
        totals[transaction.kind] += transaction.amount_millimes
    coverage = {stream: stream_coverage(history, period, stream) for stream in HistoryStream}
    complete = {stream for stream, evidence in coverage.items() if evidence.complete}
    cash = _cash_summary(totals, complete)
    observed_streams = {stream for stream, kinds in STREAM_KINDS.items() if kinds.intersection(totals)}
    observed = _cash_summary(totals, observed_streams) if observed_streams else None
    missing = {feature: "incomplete_transaction_coverage" for feature, value in cash if value is None}

    statement = next((item for item in history.operating_statements if item.period == period), None)
    profit = margin = None
    if statement and all(value is not None for value in (
        statement.net_revenue_millimes, statement.operating_expenses_millimes, statement.cost_of_goods_sold_millimes,
    )):
        profit = statement.net_revenue_millimes - statement.operating_expenses_millimes - statement.cost_of_goods_sold_millimes
        if statement.net_revenue_millimes > 0:
            margin = _ratio(profit, statement.net_revenue_millimes)
        else:
            missing["operating_margin"] = "non_positive_accounting_revenue"
    else:
        missing["profit_millimes"] = missing["operating_margin"] = "missing_complete_accounting_statement"

    income_basis, income_periods = _income_periods(business, history, period, transactions)
    required = (settings.minimum_harvests_for_variability if income_basis == "harvest_windows"
                else settings.minimum_months_for_variability)
    regularity, variability = income_statistics(income_periods, required)
    if regularity is None:
        missing["income_variability"] = missing["income_regularity"] = "too_few_complete_income_periods"
    elif variability is None:
        missing["income_variability"] = "non_positive_average_revenue"
    receipts = [transaction for transaction in transactions if transaction.kind == K.BUSINESS_RECEIPT]
    customers, sources = _concentrations(receipts) if HistoryStream.REVENUE in complete else (None, None)
    for feature, value in (("customer_concentration", customers), ("income_source_concentration", sources)):
        if value is None:
            missing[feature] = "requires_covered_revenue_with_tagged_receipts"

    snapshots = [snapshot for snapshot in history.wallet_snapshots if snapshot.as_of <= context.as_of]
    latest = max(snapshots, key=lambda snapshot: snapshot.as_of, default=None)
    balances = [
        snapshot.available_balance_millimes for snapshot in snapshots
        if snapshot.available_balance_millimes is not None and period.includes(snapshot.as_of)
    ]
    average = (2 * sum(balances) + len(balances)) // (2 * len(balances)) if balances else None
    available = latest.available_balance_millimes if latest else None
    reserve = latest.reserve_millimes if latest else None
    outflows = (
        cash.operating_expenses_millimes, cash.inventory_purchases_millimes,
        cash.personal_essentials_millimes, cash.debt_service_millimes,
    )
    covered_outflows = sum(value for value in outflows if value is not None) if None not in outflows else None
    liquidity = runway = None
    if covered_outflows:
        if available is not None:
            runway = _ratio(available * _days(period), covered_outflows)
        if reserve is not None:
            liquidity = _ratio(reserve * _days(period), covered_outflows * 30)
    for feature, value, reason in (
        ("average_available_balance_millimes", average, "no_balance_samples_in_period"),
        ("latest_available_balance_millimes", available, "no_current_available_balance"),
        ("reserve_millimes", reserve, "no_current_reserve_balance"),
        ("liquidity_coverage_months", liquidity, "requires_reserve_and_positive_covered_outflows"),
        ("cash_runway_days", runway, "requires_available_balance_and_positive_covered_outflows"),
    ):
        if value is None:
            missing[feature] = reason

    debt_burden = None
    if cash.repayment_capacity_millimes is not None and cash.repayment_capacity_millimes > 0:
        if cash.debt_service_millimes is not None:
            debt_burden = _ratio(cash.debt_service_millimes, cash.repayment_capacity_millimes)
    if debt_burden is None:
        missing["debt_burden"] = "requires_debt_coverage_and_positive_repayment_capacity"
    due = [
        payment for payment in history.obligation_payments if period.includes(payment.due_on)
        and ((payment.paid_on and payment.paid_on <= context.as_of)
             or (payment.outstanding is True and payment.due_on < context.as_of))
    ]
    late = sum(payment.paid_on is None or payment.paid_on > payment.due_on for payment in due) if due else None
    on_time = _ratio(len(due) - late, len(due)) if late is not None else None
    if late is None:
        missing["late_payments"] = missing["on_time_repayment_ratio"] = "no_observed_payment_outcomes"
    business_age = None
    if business.started_on and business.started_on <= context.as_of:
        business_age = (context.as_of - business.started_on).days
    else:
        missing["business_age_days"] = "no_start_date_on_or_before_assessment"

    has_evidence = bool(transactions or any(item.covered_days for item in coverage.values()) or
                        profit is not None or balances or available is not None or reserve is not None or due)
    return FinancialFeatures(
        status="covered" if len(complete) == len(HistoryStream) else "partial" if has_evidence else "insufficient_data",
        observation_period=period, observation_days=_days(period), confirmed_transaction_count=len(transactions),
        first_observed_on=min((item.occurred_on for item in transactions), default=None),
        last_observed_on=max((item.occurred_on for item in transactions), default=None),
        business_age_days=business_age,
        coverage=coverage, transaction_provenance=dict(Counter(item.provenance for item in transactions)),
        observed_cash=observed, cash=cash, planned_costs=_cost_groups(costs, period),
        profit_millimes=profit, operating_margin=margin, accounting_provenance=statement.provenance if statement else None,
        income_basis=income_basis, income_periods=income_periods, income_regularity=regularity,
        income_variability=variability, customer_concentration=customers, income_source_concentration=sources,
        average_available_balance_millimes=average, balance_sample_count=len(balances),
        latest_wallet_snapshot_on=latest.as_of if latest else None,
        latest_wallet_provenance=latest.provenance if latest else None,
        latest_available_balance_millimes=available, reserve_millimes=reserve, liquidity_coverage_months=liquidity,
        cash_runway_days=runway, debt_burden=debt_burden, repayment_records=len(due),
        repayment_provenance=dict(Counter(payment.provenance for payment in due)), late_payments=late,
        on_time_repayment_ratio=on_time, missing_features=missing,
    )
