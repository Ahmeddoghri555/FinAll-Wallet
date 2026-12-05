from dataclasses import dataclass
from decimal import Decimal


ENGINE_VERSION = "0.1.0"
MAX_MILLIMES = 9_223_372_036_854_775_807


@dataclass(frozen=True)
class FeatureSettings:
    minimum_months_for_variability: int = 3
    minimum_harvests_for_variability: int = 2


FEATURE_SETTINGS = FeatureSettings()

SCORING_VERSION = "0.2.0"
D = Decimal


@dataclass(frozen=True)
class Rule:
    key: str
    weight: int
    low: Decimal = D(0)
    high: Decimal = D(100)
    favorable_when_high: bool = True
    indicator: str | None = None

    def __post_init__(self):
        if self.weight <= 0 or self.low >= self.high:
            raise ValueError("rules require positive weights and increasing normalization bounds")

    @property
    def source(self) -> str:
        return self.indicator or self.key


@dataclass(frozen=True)
class ScorePolicy:
    rules: tuple[Rule, ...]
    minimum_coverage: Decimal
    mandatory: tuple[str, ...] = ()

    def __post_init__(self):
        keys = {rule.key for rule in self.rules}
        if not keys or len(keys) != len(self.rules) or not set(self.mandatory) <= keys:
            raise ValueError("score rules must have unique keys and contain the mandatory rules")
        if not 0 < self.minimum_coverage <= 1:
            raise ValueError("minimum coverage must be within (0, 1]")


def rule(key: str, weight: int, low: str, high: str, increasing: bool = True, source: str | None = None) -> Rule:
    return Rule(key, weight, D(low), D(high), increasing, source)


@dataclass(frozen=True)
class ScoringSettings:
    version: str = SCORING_VERSION
    minimum_credit_history_days: int = 90
    minimum_seasonal_cycles: int = 2
    maximum_wallet_age_days: int = 30
    minimum_strong_evidence: Decimal = D(".80")
    strength_threshold: Decimal = D(75)
    weakness_threshold: Decimal = D(35)
    high_debt_burden: Decimal = D(".60")
    high_concentration: Decimal = D(".60")
    low_liquidity_days: Decimal = D(15)
    low_reserve_months: Decimal = D(1)
    low_seasonal_ratio: Decimal = D(1)
    customer_delay_warning_days: int = 30
    counterfactual_expense_reduction_percent: int = 10
    counterfactual_liquidity_increase_percent: int = 20
    income: ScorePolicy = ScorePolicy((
        rule("income_regularity", 60, "0", "1"),
        rule("income_variability", 40, ".15", "1.25", False),
    ), D(".60"), ("income_regularity",))
    cash_flow: ScorePolicy = ScorePolicy((rule("disposable_margin", 100, "-.30", ".30"),), D(1))
    savings: ScorePolicy = ScorePolicy((rule("savings_rate", 100, "-.05", ".15"),), D(1))
    repayment: ScorePolicy = ScorePolicy((
        rule("repayment_margin", 75, "-.15", ".40"),
        rule("debt_service_coverage", 25, ".75", "2"),
    ), D(".75"), ("repayment_margin",))
    discipline: ScorePolicy = ScorePolicy((
        rule("on_time_repayment_ratio", 65, ".50", "1"),
        rule("budget_overrun", 35, "0", ".35", False),
    ), D(".35"))
    resilience: ScorePolicy = ScorePolicy((
        rule("reserve", 65, "0", "3", source="liquidity_coverage_months"),
        rule("concentration", 35, ".25", ".80", False, "revenue_concentration"),
    ), D(".65"), ("reserve",))
    credit: ScorePolicy = ScorePolicy((
        rule("repayment_capacity", 30, "-.15", ".40", source="repayment_margin"),
        Rule("income_stability", 20),
        rule("liquidity", 15, "0", "90", source="cash_runway_days"),
        rule("repayment_history", 15, ".50", "1", source="on_time_repayment_ratio"),
        rule("debt_burden", 10, "0", ".50", False, "debt_pressure"),
        Rule("financial_resilience", 10),
    ), D(".60"), ("repayment_capacity", "liquidity"))
    health: ScorePolicy = ScorePolicy((
        rule("cash_flow_health", 25, "-.25", ".35", source="business_cash_margin"),
        rule("profitability", 20, "-.20", ".25", source="operating_margin"),
        rule("liquidity", 20, "0", "60", source="cash_runway_days"),
        rule("expense_management", 15, ".45", ".95", False, "operating_cost_share"),
        Rule("financial_resilience", 10),
        Rule("savings_behavior", 10),
    ), D(".50"), ("cash_flow_health",))
    # Per-cycle ratios replace day/month ratios for seasonal economic strategies.
    seasonal_credit_liquidity: Rule = rule("liquidity", 15, "0", "1.25", source="inter_harvest_liquidity")
    seasonal_health_liquidity: Rule = rule("liquidity", 20, "0", "1", source="inter_harvest_liquidity")
    seasonal_reserve: Rule = rule("reserve", 65, "0", "1.5", source="inter_harvest_reserve")

    def __post_init__(self):
        if self.minimum_credit_history_days < 1 or self.minimum_seasonal_cycles < 2 or self.maximum_wallet_age_days < 0:
            raise ValueError("invalid observation requirements")
        if not 0 <= self.minimum_strong_evidence <= 1:
            raise ValueError("evidence coverage requirement must be between zero and one")
        if not 0 <= self.counterfactual_expense_reduction_percent <= 100 or self.counterfactual_liquidity_increase_percent < 0:
            raise ValueError("invalid counterfactual percentage")


SCORING_SETTINGS = ScoringSettings()
