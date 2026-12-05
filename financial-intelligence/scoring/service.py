from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Generic, Self, TypeVar

from pydantic import Field, model_validator

from scoring.config import ENGINE_VERSION, MAX_MILLIMES, SCORING_SETTINGS, ScoringSettings
from scoring.engines import Score, score_profile
from scoring.explainability import Finding, findings
from scoring.features import FinancialFeatures, calculate_features
from scoring.features.indicators import Indicator, build_indicators
from scoring.readiness import Readiness, assess_readiness
from scoring.schemas import (
    AssessmentContext, Contract, DatePeriod, FinancialHistory, FinancialProfile, FinancingTerms, PartnerDocument,
    Segment, TransactionKind, TransactionStatus,
)
from scoring.strategies import AgricultureStrategy, EconomicAssessment, IrregularIncomeStrategy


class AssessmentRequest(Contract):
    profile: FinancialProfile
    history: FinancialHistory
    context: AssessmentContext
    financing_terms: FinancingTerms | None = None
    partner_documents: list[PartnerDocument] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_document_requirements(self) -> Self:
        if len({document.code for document in self.partner_documents}) != len(self.partner_documents):
            raise ValueError("partner document codes must be unique")
        return self


class AssessmentResponse(Contract):
    engine_version: str
    calculated_at: datetime
    as_of: date
    features: FinancialFeatures


def assess_profile(request: AssessmentRequest) -> AssessmentResponse:
    features = calculate_features(
        request.profile.business, request.profile.costs, request.history, request.context,
    )
    return AssessmentResponse(
        engine_version=ENGINE_VERSION, calculated_at=datetime.now(UTC),
        as_of=request.context.as_of, features=features,
    )


class AssessmentMetadata(Contract):
    engine_version: str
    calculated_at: datetime
    as_of: date
    observation_period: DatePeriod
    strategy: Segment


T = TypeVar("T")


class AssessmentSection(Contract, Generic[T]):
    assessment: AssessmentMetadata
    result: T


class ScoreComparison(Contract):
    baseline_score: Decimal | None
    alternative_score: Decimal | None
    change_points: Decimal | None


class Counterfactual(Contract):
    code: str
    assumption: str
    indicator: str
    change_millimes: int
    observation_period: DatePeriod
    credit: ScoreComparison
    financial_health: ScoreComparison


class Explanations(Contract):
    risk_flags: list[Finding]
    recommendations: list[Finding]
    counterfactuals: list[Counterfactual]


class ScoreExplanations(Explanations):
    credit: Score
    financial_health: Score


class IntelligenceAssessment(Contract):
    assessment: AssessmentMetadata
    features: FinancialFeatures
    economic_context: EconomicAssessment
    indicators: dict[str, Indicator]
    financial_dna: dict[str, Score]
    credit: Score
    financial_health: Score
    credit_readiness: Readiness
    explanations: Explanations


@dataclass
class FinancialEvaluation:
    features: FinancialFeatures
    economy: EconomicAssessment
    indicators: dict[str, Indicator]
    dna: dict[str, Score]
    credit: Score
    health: Score
    risks: list[Finding]


def _evaluate(request: AssessmentRequest, settings: ScoringSettings) -> FinancialEvaluation:
    profile, history, context = request.profile, request.history, request.context
    features = calculate_features(profile.business, profile.costs, history, context)
    strategy = AgricultureStrategy if profile.business.segment == Segment.AGRICULTURE else IrregularIncomeStrategy
    economy = strategy.analyze(profile.business, history, features)
    indicators = build_indicators(profile, history, context, features, economy, settings)
    risks = findings(indicators, features, economy, settings)
    dna, credit, health = score_profile(features, economy, indicators, settings, risks)
    return FinancialEvaluation(features, economy, indicators, dna, credit, health, risks)


def _compare(base: Score, alternative: Score) -> ScoreComparison:
    gap = alternative.score - base.score if base.score is not None and alternative.score is not None else None
    return ScoreComparison(baseline_score=base.score, alternative_score=alternative.score, change_points=gap)


def _counterfactuals(
    request: AssessmentRequest, baseline: FinancialEvaluation, settings: ScoringSettings,
) -> list[Counterfactual]:
    variants = []
    window = request.context.observation_period
    history = request.history
    amount = baseline.features.cash.operating_expenses_millimes
    if amount:
        percent = settings.counterfactual_expense_reduction_percent
        transactions = []
        change = 0
        for entry in history.transactions:
            if (entry.kind == TransactionKind.OPERATING_EXPENSE and entry.status == TransactionStatus.CONFIRMED
                    and window.includes(entry.occurred_on)):
                revised = max(1, entry.amount_millimes - entry.amount_millimes * percent // 100)
                change += revised - entry.amount_millimes
                entry = entry.model_copy(update={"amount_millimes": revised})
            transactions.append(entry)
        if change:
            variants.append((
                "LOWER_OPERATING_EXPENSES", f"Hypothèse · baisse de {percent} % des charges d’exploitation payées.",
                "operating_expenses_millimes", change, history.model_copy(update={"transactions": transactions}),
            ))
    available = baseline.features.latest_available_balance_millimes
    liquidity_key = "inter_harvest_liquidity" if baseline.economy.seasonal else "cash_runway_days"
    if available and baseline.indicators[liquidity_key].available:
        percent = settings.counterfactual_liquidity_increase_percent
        change = min(MAX_MILLIMES - available, available * percent // 100)
        if change:
            date_of_balance = baseline.features.latest_wallet_snapshot_on
            snapshots = [
                item.model_copy(update={"available_balance_millimes": available + change}) if item.as_of == date_of_balance else item
                for item in history.wallet_snapshots
            ]
            variants.append((
                "HIGHER_AVAILABLE_BALANCE", f"Hypothèse · hausse du solde disponible jusqu’à {percent} %.",
                "latest_available_balance_millimes", change, history.model_copy(update={"wallet_snapshots": snapshots}),
            ))
    output = []
    for code, label, key, change, new_history in variants:
        revised = _evaluate(request.model_copy(update={"history": new_history}), settings)
        output.append(Counterfactual(
            code=code, assumption=label, indicator=key, change_millimes=change, observation_period=window,
            credit=_compare(baseline.credit, revised.credit), financial_health=_compare(baseline.health, revised.health),
        ))
    return output


def assess_intelligence(
    request: AssessmentRequest, settings: ScoringSettings = SCORING_SETTINGS, *,
    include_counterfactuals: bool = True, calculated_at: datetime | None = None,
) -> IntelligenceAssessment:
    baseline = _evaluate(request, settings)
    readiness = assess_readiness(
        request.profile, baseline.features, baseline.economy, baseline.indicators, request.financing_terms,
        request.partner_documents, baseline.risks, settings, request.context.as_of,
    )
    priority = {"high": 0, "medium": 1, "low": 2}
    actions = {}
    for item in [
        *baseline.risks, *readiness.missing_information, *baseline.credit.recommendations, *baseline.health.recommendations,
        *(item for dimension in baseline.dna.values() for item in dimension.recommendations),
    ]:
        actions.setdefault((item.code, item.reference), item)
    return IntelligenceAssessment(
        assessment=AssessmentMetadata(
            engine_version=settings.version, calculated_at=calculated_at or datetime.now(UTC),
            as_of=request.context.as_of, observation_period=request.context.observation_period,
            strategy=baseline.economy.strategy,
        ),
        features=baseline.features, economic_context=baseline.economy, indicators=baseline.indicators,
        financial_dna=baseline.dna, credit=baseline.credit, financial_health=baseline.health, credit_readiness=readiness,
        explanations=Explanations(
            risk_flags=baseline.risks, recommendations=sorted(actions.values(), key=lambda item: priority[item.priority]),
            counterfactuals=_counterfactuals(request, baseline, settings) if include_counterfactuals else [],
        ),
    )
