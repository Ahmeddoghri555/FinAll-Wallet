from dataclasses import replace
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from scoring.config import Rule, ScorePolicy, ScoringSettings
from scoring.explainability import Finding, MESSAGES, finding
from scoring.features import FinancialFeatures
from scoring.features.indicators import Indicator, Quality, STRONG, quality_for
from scoring.schemas import Contract, DatePeriod, Segment
from scoring.strategies import EconomicAssessment, credit_history_ready


POINT_PRECISION = Decimal(".0001")
DIMENSIONS = {
    "income_stability": ("Stabilité des revenus", "Régularité et variation sur des périodes comparables."),
    "cash_flow_health": ("Santé de la trésorerie", "Part des ressources disponible après dépenses essentielles et dette."),
    "savings_behavior": ("Comportement d’épargne", "Épargne nette rapportée aux revenus d’activité couverts."),
    "repayment_capacity": ("Capacité de remboursement", "Marge avant dette et couverture des remboursements documentés."),
    "financial_discipline": ("Discipline financière", "Ponctualité et maîtrise du budget lorsque ces données sont documentées."),
    "financial_resilience": ("Résilience financière", "Couverture par la réserve et concentration des encaissements."),
}


class Contribution(Contract):
    key: str
    weight: int
    normalization_low: Decimal
    normalization_high: Decimal
    higher_is_favorable: bool
    normalized_score: Decimal | None = None
    contributed_points: Decimal | None = None
    indicator: Indicator | None = None
    missing: str | None = None


class Coverage(Contract):
    available_ratio: Decimal
    strong_evidence_ratio: Decimal
    available_weight: int
    total_weight: int
    minimum_ratio: Decimal


class Score(Contract):
    key: str
    label: str
    explanation: str
    score: Decimal | None
    status: Literal["assessed", "provisional", "insufficient_data"]
    strategy: Segment
    observation_period: DatePeriod
    coverage: Coverage
    evidence_quality: Quality
    uncertainty: Literal["insufficient", "elevated", "lower"]
    contributions: list[Contribution]
    missing_indicators: list[str]
    strengths: list[Contribution]
    weaknesses: list[Contribution]
    reason_codes: list[str]
    recommendations: list[Finding]
    risk_flags: list[Finding]


def points(value: Decimal) -> Decimal:
    return value.quantize(POINT_PRECISION, rounding=ROUND_HALF_UP)


def normalize(value: Decimal, rule: Rule) -> Decimal:
    fraction = max(Decimal(0), min(Decimal(1), (value - rule.low) / (rule.high - rule.low)))
    return points(100 * (fraction if rule.favorable_when_high else 1 - fraction))


def calculate_score(
    key: str, label: str, explanation: str, policy: ScorePolicy, indicators: dict[str, Indicator],
    economy: EconomicAssessment, period: DatePeriod, settings: ScoringSettings, *,
    gates: tuple[str, ...] = (), flags: tuple[Finding, ...] = (), reasons: tuple[Finding, ...] = (),
    require_non_estimated_mandatory: bool = False,
) -> Score:
    contributions, missing, available = [], [], []
    blocked = list(gates)
    for rule in policy.rules:
        evidence = indicators.get(rule.source)
        value = evidence.value if evidence else None
        reason = None if value is not None else (evidence.missing if evidence else "INSUFFICIENT_FEATURE_EVIDENCE")
        contribution = Contribution(
            key=rule.key, weight=rule.weight, normalization_low=rule.low, normalization_high=rule.high,
            higher_is_favorable=rule.favorable_when_high, indicator=evidence, missing=reason,
            normalized_score=normalize(value, rule) if value is not None else None,
        )
        contributions.append(contribution)
        if value is None:
            missing.append(rule.key)
            if rule.key in policy.mandatory:
                blocked.append(reason or "INSUFFICIENT_FEATURE_EVIDENCE")
        else:
            available.append(contribution)
            if require_non_estimated_mandatory and rule.key in policy.mandatory and evidence.evidence_quality in {"estimated", "unavailable"}:
                blocked.append("UNVERIFIED_FINANCIAL_DATA")

    total = sum(rule.weight for rule in policy.rules)
    measured = sum(item.weight for item in available)
    strong = sum(item.weight for item in available if item.indicator.evidence_quality in STRONG)
    coverage_ratio = Decimal(measured) / total
    strong_ratio = Decimal(strong) / total
    quality = quality_for({source for item in available for source in item.indicator.provenance})
    if coverage_ratio < policy.minimum_coverage:
        blocked.append("INSUFFICIENT_WEIGHTED_COVERAGE")
    distress = any(flag.priority == "high" for flag in flags)
    if blocked:
        score, status, uncertainty = None, "insufficient_data", "insufficient"
    else:
        raw = [item.normalized_score * item.weight / measured for item in available]
        score = points(sum(raw))
        for item, weighted in zip(available, raw):
            item.contributed_points = points(weighted)
        largest = max(available, key=lambda item: item.contributed_points)
        largest.contributed_points += score - sum(item.contributed_points for item in available)
        provisional = strong_ratio < settings.minimum_strong_evidence or quality not in STRONG or distress
        status = "provisional" if provisional else "assessed"
        uncertainty = "elevated" if provisional else "lower"
    notices = list(reasons)
    for entry in contributions:
        if entry.missing in MESSAGES:
            notices.append(finding(entry.missing, "high" if entry.key in policy.mandatory else "low", entry.indicator))
    blocked_evidence = {
        "INSUFFICIENT_HISTORY": indicators.get("history_days"),
        "INSUFFICIENT_SEASONAL_CYCLES": indicators.get("seasonal_cycles"),
        "UNVERIFIED_FINANCIAL_DATA": next(
            (item.indicator for item in available if item.indicator.evidence_quality not in STRONG), None
        ),
    }
    notices.extend(finding(code, "high", blocked_evidence.get(code)) for code in blocked if code in MESSAGES)
    if blocked_evidence["UNVERIFIED_FINANCIAL_DATA"] is not None:
        notices.append(finding("UNVERIFIED_FINANCIAL_DATA", evidence=blocked_evidence["UNVERIFIED_FINANCIAL_DATA"]))
    if key in ("credit", "financial_discipline") and not indicators["on_time_repayment_ratio"].available:
        notices.append(finding("MISSING_REPAYMENT_HISTORY", "low", indicators["on_time_repayment_ratio"]))
    strength = [entry for entry in available if entry.normalized_score >= settings.strength_threshold]
    weakness = [entry for entry in available if entry.normalized_score <= settings.weakness_threshold]
    if key in ("financial_health", "cash_flow_health") and any(
        entry.key in {"disposable_margin", "cash_flow_health"} for entry in strength
    ) and not distress:
        notices.append(finding("STRONG_CASH_FLOW", "low",
                               indicators["business_cash_margin" if key == "financial_health" else "disposable_margin"]))
    unique = {}
    for item in [*notices, *flags]:
        unique.setdefault(item.code, item)
    return Score(
        key=key, label=label, explanation=explanation, score=score, status=status, strategy=economy.strategy,
        observation_period=period, evidence_quality=quality, uncertainty=uncertainty, contributions=contributions,
        coverage=Coverage(available_ratio=points(coverage_ratio), strong_evidence_ratio=points(strong_ratio),
                          available_weight=measured, total_weight=total, minimum_ratio=policy.minimum_coverage),
        missing_indicators=missing, strengths=strength, weaknesses=weakness,
        reason_codes=list(dict.fromkeys([*blocked, *unique])), recommendations=list(unique.values()), risk_flags=list(flags),
    )


def use_seasonal_rule(policy: ScorePolicy, replacement: Rule) -> ScorePolicy:
    return replace(policy, rules=tuple(replace(replacement, weight=rule.weight) if rule.key == replacement.key else rule
                                       for rule in policy.rules))


def _dimension_indicator(score: Score) -> Indicator:
    sources = sorted({source for entry in score.contributions if entry.normalized_score is not None
                      for source in entry.indicator.provenance})
    return Indicator(
        key=score.key, label=score.label, explanation=score.explanation, unit="points", value=score.score,
        available=score.score is not None, observation_period=score.observation_period, provenance=sources,
        evidence_quality=score.evidence_quality if score.score is not None else "unavailable",
        missing=score.reason_codes[0] if score.score is None and score.reason_codes else None,
    )


def score_profile(
    features: FinancialFeatures, economy: EconomicAssessment, indicators: dict[str, Indicator],
    settings: ScoringSettings, risks: list[Finding],
) -> tuple[dict[str, Score], Score, Score]:
    period = features.observation_period
    flags = tuple(risks)
    seasonal = (finding("SEASONAL_INCOME_PATTERN", "low"),) if economy.seasonal else ()
    resilience = use_seasonal_rule(settings.resilience, settings.seasonal_reserve) if economy.seasonal else settings.resilience
    definitions = {
        "income_stability": (settings.income, {"HIGH_REVENUE_CONCENTRATION", "CUSTOMER_PAYMENT_DELAY"}),
        "cash_flow_health": (settings.cash_flow, {"NEGATIVE_DISPOSABLE_CASH_FLOW", "NEGATIVE_OPERATING_CASH_FLOW", "OBSERVED_CASH_SHORTFALL"}),
        "savings_behavior": (settings.savings, {"LOW_LIQUIDITY_RESERVE"}),
        "repayment_capacity": (settings.repayment, {"HIGH_DEBT_BURDEN", "NEGATIVE_DISPOSABLE_CASH_FLOW", "OVERDUE_OBLIGATIONS"}),
        "financial_discipline": (settings.discipline, {"OVERDUE_OBLIGATIONS", "LATE_PAYMENT_HISTORY"}),
        "financial_resilience": (resilience, {"LOW_LIQUIDITY_RESERVE", "SEASONAL_LIQUIDITY_GAP", "HIGH_REVENUE_CONCENTRATION", "UPCOMING_SEASONAL_OBLIGATIONS"}),
    }
    dimensions = {}
    for key, (label, explanation) in DIMENSIONS.items():
        policy, codes = definitions[key]
        dimensions[key] = calculate_score(key, label, explanation, policy, indicators, economy, period, settings,
                                          flags=tuple(flag for flag in flags if flag.code in codes), reasons=seasonal)
    composite = {**indicators, **{key: _dimension_indicator(item) for key, item in dimensions.items()}}
    credit_policy = use_seasonal_rule(settings.credit, settings.seasonal_credit_liquidity) if economy.seasonal else settings.credit
    health_policy = use_seasonal_rule(settings.health, settings.seasonal_health_liquidity) if economy.seasonal else settings.health
    gate = () if credit_history_ready(features, economy, settings) else (
        "INSUFFICIENT_SEASONAL_CYCLES" if economy.seasonal else "INSUFFICIENT_HISTORY",
    )
    credit = calculate_score(
        "credit", "Score de crédit alternatif", "Appréciation heuristique de la capacité financière et de la régularité.",
        credit_policy, composite, economy, period, settings, gates=gate, flags=flags, reasons=seasonal,
        require_non_estimated_mandatory=True,
    )
    health = calculate_score(
        "financial_health", "Score de santé financière", "Appréciation heuristique de la viabilité de l’activité et de sa trésorerie.",
        health_policy, composite, economy, period, settings, flags=flags, reasons=seasonal,
    )
    return dimensions, credit, health
