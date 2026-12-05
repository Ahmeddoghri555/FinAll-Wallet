from datetime import timedelta

from pydantic import Field

from scoring.config import ScoringSettings
from scoring.features import FinancialFeatures, IncomePeriod, covered_cash, stream_coverage
from scoring.schemas import (
    BusinessProfile, Contract, DatePeriod, FinancialHistory, Frequency, HistoryStream, Provenance, Segment,
)


SEASONAL_EXPENSE_STREAMS = (HistoryStream.OPERATING_CASH, HistoryStream.PERSONAL_ESSENTIALS, HistoryStream.DEBT_SERVICE)


class EconomicAssessment(Contract):
    strategy: Segment
    seasonal: bool
    income_periods: list[IncomePeriod]
    cycle_provenance: list[Provenance] = Field(default_factory=list)
    inter_harvest_period: DatePeriod | None = None
    inter_harvest_expenses_millimes: int | None = None
    declared_inter_harvest_budgets_millimes: list[int] = Field(default_factory=list)


def _seasonal_assessment(
    business: BusinessProfile, history: FinancialHistory, features: FinancialFeatures,
) -> EconomicAssessment:
    observation = features.observation_period
    cycles = []
    for cycle in business.economic_cycles:
        harvest = cycle.harvest_period
        if harvest is None:
            continue
        production = cycle.period
        if production is None and cycle.planting_period is not None:
            production = DatePeriod(start=cycle.planting_period.start, end=harvest.end)
        if production and observation.contains(production) and all(
            stream_coverage(history, production, stream).complete
            for stream in (HistoryStream.REVENUE, HistoryStream.OPERATING_CASH)
        ):
            cycles.append((harvest, cycle.provenance))

    # Phase A merges overlapping harvest windows. A merged window counts as one season.
    usable = []
    provenance = set()
    for period in features.income_periods:
        evidence = {source for harvest, source in cycles if period.period.contains(harvest)}
        if evidence:
            usable.append(period)
            provenance.update(evidence)
    gaps = [
        DatePeriod(start=left.period.end + timedelta(days=1), end=right.period.start - timedelta(days=1))
        for left, right in zip(usable, usable[1:])
        if (right.period.start - left.period.end).days > 1
    ]
    gap = max(gaps, key=lambda period: (period.end - period.start, period.end), default=None)
    gap_expenses = None
    if gap:
        cash = covered_cash(history, gap)
        values = (
            cash.operating_expenses_millimes, cash.inventory_purchases_millimes,
            cash.personal_essentials_millimes, cash.debt_service_millimes,
        )
        if None not in values:
            gap_expenses = sum(values)

    return EconomicAssessment(
        strategy=business.segment, seasonal=True, income_periods=usable, cycle_provenance=sorted(provenance),
        inter_harvest_period=gap, inter_harvest_expenses_millimes=gap_expenses,
        declared_inter_harvest_budgets_millimes=sorted(
            cycle.inter_harvest_expenses_millimes for cycle in business.economic_cycles
            if cycle.inter_harvest_expenses_millimes is not None
        ),
    )


class IrregularIncomeStrategy:
    @staticmethod
    def analyze(business: BusinessProfile, history: FinancialHistory, features: FinancialFeatures) -> EconomicAssessment:
        if business.income_frequency == Frequency.SEASONAL:
            return _seasonal_assessment(business, history, features)
        return EconomicAssessment(strategy=business.segment, seasonal=False, income_periods=features.income_periods)


class AgricultureStrategy:
    @staticmethod
    def analyze(business: BusinessProfile, history: FinancialHistory, features: FinancialFeatures) -> EconomicAssessment:
        return _seasonal_assessment(business, history, features)


def credit_history_ready(features: FinancialFeatures, economy: EconomicAssessment, settings: ScoringSettings) -> bool:
    if economy.seasonal:
        return len(economy.income_periods) >= settings.minimum_seasonal_cycles
    return min(
        features.coverage[stream].covered_days
        for stream in (HistoryStream.REVENUE, HistoryStream.OPERATING_CASH, HistoryStream.PERSONAL_ESSENTIALS)
    ) >= settings.minimum_credit_history_days
