"""Read-only typed tools used by conversation and evaluation."""
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from typing import Callable, Literal

from scoring.planning import (
    ForecastRequest, Scenario, TwinRequest, declared_estimate, digital_twin, forecast, project_funding_gap, smart_savings,
)
from scoring.schemas import Contract
from scoring.service import assess_intelligence
from scoring.workspace import ExactMillimes, Workspace, WorkspaceError


ToolName = Literal["profile.read", "cash.read", "expenses.read", "accounting.read", "cashflow.read",
                   "assessment.read", "health.read", "credit.read", "readiness.read", "proposal.read", "savings.read",
                   "forecast.read", "risk.read", "investment.read", "financing.read", "passport.read"]


class Assumptions(Contract):
    activity: str | None = None
    declared_income_millimes: ExactMillimes | None = None
    declared_expenses_millimes: ExactMillimes | None = None
    project_cost_millimes: ExactMillimes | None = None
    self_funding_millimes: ExactMillimes | None = None
    financing_duration_months: int | None = None
    investment_on: date | None = None


class Figure(Contract):
    indicator: str
    amount_millimes: ExactMillimes | None
    origin: Literal["covered_observations", "accounting_statement", "declared_monthly_estimate",
                    "conditional_projection", "fictional_wallet", "user_assumption"]


class ToolResult(Contract):
    tool: ToolName
    status: Literal["available", "partial", "unavailable"]
    figures: list[Figure] = []
    missing: list[str] = []
    diagnostics: list[str] = []
    scores: dict[str, str | None] = {}
    window: tuple[date, date] | None = None


@dataclass
class ToolContext:
    state: Workspace
    assumptions: Assumptions
    requested_time: str | None

    @cached_property
    def assessment(self):
        return assess_intelligence(self.state.projected_dossier(), include_counterfactuals=False)

    @cached_property
    def estimated(self):
        return declared_estimate(self.state)

    @cached_property
    def projection(self):
        horizon = "1m" if self.requested_time == "next_month" else "3m"
        return forecast(self.state, ForecastRequest(horizon=horizon))


def _result(tool: ToolName, *figures: Figure, missing=(), diagnostics=(), scores=None, window=None) -> ToolResult:
    available = any(figure.amount_millimes is not None for figure in figures) or bool(diagnostics) or any(
        value is not None for value in (scores or {}).values())
    incomplete = bool(missing) or any(figure.amount_millimes is None for figure in figures)
    return ToolResult(tool=tool, status="partial" if available and incomplete else "available" if available else "unavailable",
                      figures=list(figures), missing=list(missing), diagnostics=list(diagnostics), scores=scores or {},
                      window=window)


def _figure(key, value, source):
    return Figure(indicator=key, amount_millimes=value, origin=source)


def _cash(context: ToolContext, name: ToolName, key: str, estimate_key: str | None = None) -> ToolResult:
    features = context.assessment.features
    raw = features.profit_millimes if name == "accounting.read" else getattr(features.cash, key)
    source = "accounting_statement" if name == "accounting.read" else "covered_observations"
    period = features.observation_period
    window = period.start, period.end
    if context.requested_time == "current_month":
        as_of = context.state.as_of
        # Do not relabel a different assessment window as the current month.
        if not (period.start == as_of.replace(day=1) and period.end == as_of):
            raw = None
    if context.requested_time == "next_month":
        raw = None
    if raw is None and estimate_key and context.requested_time != "next_month":
        raw, source, window = getattr(context.estimated, estimate_key), "declared_monthly_estimate", None
    return _result(name, _figure(key, raw, source), window=window,
                   missing=("accounting_statement" if name == "accounting.read" else "cash_evidence",) if raw is None else ())


def _forecast(context: ToolContext, tool: ToolName) -> ToolResult:
    projection = context.projection
    if tool == "forecast.read":
        final = projection.periods[-1]
        return _result(tool, _figure("forecast", final.closing_millimes, "conditional_projection"),
                       missing=tuple(projection.missing), diagnostics=tuple(risk.code for risk in projection.risks),
                       window=(projection.periods[0].period.start, final.period.end))
    goals = smart_savings(context.state, projection)
    if not goals:
        return _result(tool, missing=("goal",), diagnostics=())
    figures = [_figure("savings", item.monthly_contribution_millimes, "conditional_projection") for item in goals[:4]]
    return _result(tool, *figures, missing=tuple(projection.missing))


def _proposal(context: ToolContext) -> ToolResult:
    state = context.state
    proposal = next((item for item in state.proposals.values()
                     if item.state_version == state.version and item.id not in state.confirmed_proposals), None)
    amount = proposal.eligible_millimes - proposal.unallocated_millimes if proposal else None
    return _result("proposal.read", _figure("proposed_allocation", amount, "fictional_wallet"),
                   missing=("confirmed_receipt",) if proposal is None else ())


def _project(context: ToolContext, tool: ToolName) -> ToolResult:
    state, assumptions = context.state, context.assumptions
    cost, contribution = assumptions.project_cost_millimes, assumptions.self_funding_millimes
    gap = project_funding_gap(cost, contribution)
    figures = [_figure("spendable", state.spendable_millimes, "fictional_wallet")]
    missing = []
    if cost is None:
        missing.append("project_cost")
    else:
        figures.append(_figure("project_cost", cost, "user_assumption"))
        if contribution is None:
            missing.append("self_funding")
        else:
            figures.extend([_figure("self_funding", contribution, "user_assumption"),
                            _figure("financing_gap", gap, "conditional_projection")])
    if tool == "investment.read" and cost is not None:
        if assumptions.investment_on is None:
            missing.append("investment_date")
        else:
            scenario = Scenario(investment_millimes=cost, investment_on=assumptions.investment_on)
            projected = digital_twin(state, TwinRequest(proposed=scenario))
            figures.append(_figure("project_closing", projected.proposed.periods[-1].closing_millimes, "conditional_projection"))
            missing.extend(projected.proposed.missing)
    if tool == "financing.read":
        offered = state.dossier.financing_terms
        if offered is None or not offered.installments:
            missing.append("offer_terms")
        elif assumptions.investment_on is None or cost is None:
            missing.append("investment_date" if assumptions.investment_on is None else "project_cost")
        elif gap is not None and offered.principal_millimes != gap:
            # A supplied offer for a different principal is not silently rewritten.
            missing.append("matching_offer")
        elif assumptions.financing_duration_months and assumptions.financing_duration_months != len(offered.installments):
            missing.append("matching_offer_duration")
        else:
            scenario = Scenario(investment_millimes=cost, investment_on=assumptions.investment_on, financing=offered)
            projected = digital_twin(state, TwinRequest(proposed=scenario))
            figures.extend([
                _figure("repayment_total", projected.offer.total_repayment_millimes, "conditional_projection"),
                _figure("project_closing", projected.proposed.periods[-1].closing_millimes, "conditional_projection"),
            ])
            missing.extend(projected.proposed.missing)
            return _result(tool, *figures, missing=missing, diagnostics=(
                projected.reverse_financing.normal_affordability, projected.reverse_financing.adverse_affordability,
            ))
    return _result(tool, *figures, missing=missing)


def _assessment(context: ToolContext, tool: ToolName) -> ToolResult:
    result = context.assessment
    if tool == "health.read":
        scores = {"health": str(result.financial_health.score) if result.financial_health.score is not None else None}
    elif tool == "credit.read":
        scores = {"credit": str(result.credit.score) if result.credit.score is not None else None}
    elif tool == "assessment.read":
        scores = {dimension: str(item.score) if item.score is not None else None
                  for dimension, item in result.financial_dna.items()}
    else:
        scores = None
    if tool == "readiness.read":
        return _result(tool, diagnostics=(result.credit_readiness.status,), missing=tuple(
            item.code for item in result.credit_readiness.missing_information))
    if tool == "risk.read":
        risks = tuple(item.code for item in (*result.explanations.risk_flags, *context.projection.risks))
        return _result(tool, diagnostics=risks or ("no_flag_on_available_evidence",))
    if tool == "passport.read":
        return _result(tool, diagnostics=(result.credit_readiness.status, "financial_passport_view"),
                       scores={"credit": str(result.credit.score) if result.credit.score is not None else None,
                               "health": str(result.financial_health.score) if result.financial_health.score is not None else None})
    return _result(tool, scores=scores, missing=("scoring_evidence",) if scores and not all(scores.values()) else ())


TOOLS: dict[ToolName, Callable[[ToolContext], ToolResult]] = {
    "profile.read": lambda ctx: _result("profile.read", diagnostics=(ctx.state.dossier.profile.business.segment,)),
    "cash.read": lambda ctx: _cash(ctx, "cash.read", "business_revenue_millimes", "monthly_income_millimes"),
    "expenses.read": lambda ctx: _cash(ctx, "expenses.read", "operating_expenses_millimes", "monthly_costs_millimes"),
    "accounting.read": lambda ctx: _cash(ctx, "accounting.read", "profit_millimes"),
    "cashflow.read": lambda ctx: _cash(ctx, "cashflow.read", "disposable_cash_flow_millimes", "monthly_surplus_millimes"),
    "assessment.read": lambda ctx: _assessment(ctx, "assessment.read"),
    "health.read": lambda ctx: _assessment(ctx, "health.read"),
    "credit.read": lambda ctx: _assessment(ctx, "credit.read"),
    "readiness.read": lambda ctx: _assessment(ctx, "readiness.read"),
    "proposal.read": _proposal,
    "savings.read": lambda ctx: _forecast(ctx, "savings.read"),
    "forecast.read": lambda ctx: _forecast(ctx, "forecast.read"),
    "risk.read": lambda ctx: _assessment(ctx, "risk.read"),
    "investment.read": lambda ctx: _project(ctx, "investment.read"),
    "financing.read": lambda ctx: _project(ctx, "financing.read"),
    "passport.read": lambda ctx: _assessment(ctx, "passport.read"),
}
PERMISSION = "fictional_workspace:read"


def execute_tool(context: ToolContext, tool: ToolName) -> ToolResult:
    if tool not in TOOLS:
        raise WorkspaceError("TOOL_NOT_ALLOWED", "Outil indisponible en lecture seule.", 403)
    return TOOLS[tool](context)
