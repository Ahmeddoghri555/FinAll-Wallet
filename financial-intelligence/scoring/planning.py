"""Dated cash projections, savings goals and isolated financing scenarios."""
from calendar import monthrange
from collections import Counter
from datetime import date, timedelta
from statistics import median_low
from typing import Annotated, Literal

from pydantic import UUID4, Field, model_validator

from scoring.features import covered_cash
from scoring.config import MAX_MILLIMES
from scoring.schemas import Contract, Count, DatePeriod, FinancingTerms, Frequency, Millimes, Segment
from scoring.workspace import (
    ExactMillimes, Workspace, WorkspaceError, funding_needs, goal_funding, net_settlements, protected_cash_gap, settled_installments,
)


Mode = Literal["DECLARED_ESTIMATE", "OBSERVED_HISTORY"]
Horizon = Literal["7d", "30d", "1m", "3m", "6m", "12m", "cycle"]
Money = ExactMillimes
Percent = Annotated[int, Field(strict=True, ge=-100, le=300)]
RATES = {Frequency.DAILY: 365, Frequency.WEEKLY: 52, Frequency.MONTHLY: 12, Frequency.QUARTERLY: 4, Frequency.ANNUAL: 1}


class RevenueAssumption(Contract):
    units: Count
    unit_price_millimes: Millimes


class RevenueEstimate(Contract):
    expected_amount_millimes: Money
    origin: Literal["declared_estimate"] = "declared_estimate"


def estimate_revenue(assumption: RevenueAssumption) -> RevenueEstimate:
    amount = assumption.units * assumption.unit_price_millimes
    if amount > MAX_MILLIMES:
        raise WorkspaceError("ESTIMATE_LIMIT", "Le produit dépasse la limite monétaire.", 422)
    return RevenueEstimate(expected_amount_millimes=amount)


class Estimate(Contract):
    mode: Literal["DECLARED_ESTIMATE"] = "DECLARED_ESTIMATE"
    monthly_income_millimes: Money | None
    monthly_costs_millimes: Money | None
    monthly_commitments_millimes: Money | None
    monthly_surplus_millimes: Money | None
    known_income_subtotal_millimes: Money
    known_cost_subtotal_millimes: Money
    known_commitments_subtotal_millimes: Money
    missing: list[str]
    assumptions: list[str]


def _monthly(amounts: list[tuple[int | None, Frequency | None]], disclosed: bool) -> tuple[int | None, int]:
    known = sum(amount * RATES[frequency] for amount, frequency in amounts if amount is not None and frequency in RATES)
    complete = disclosed and all(amount is not None and (amount == 0 or frequency in RATES) for amount, frequency in amounts)
    rounded = (known + 6) // 12
    return rounded if complete else None, rounded


def _planned_costs(state: Workspace):
    profile = state.dossier.profile
    obligations = {item.id for item in profile.obligations}
    return [item for item in profile.costs if item.linked_obligation_id not in obligations]


def _installment(item) -> int | None:
    if item.outstanding_millimes == 0:
        return 0
    amount = item.installment_millimes
    if amount is None and item.frequency == Frequency.ONE_OFF:
        amount = item.outstanding_millimes
    if amount is not None and item.outstanding_millimes is not None:
        return min(amount, item.outstanding_millimes)
    return amount


def declared_estimate(state: Workspace) -> Estimate:
    profile = state.dossier.profile
    income, income_known = _monthly(
        [(source.expected_amount_millimes, source.frequency) for source in profile.business.income_sources],
        state.buffers.income_disclosed,
    )
    costs, costs_known = _monthly(
        [(item.known_amount_millimes(), item.frequency) for item in _planned_costs(state)
         if item.frequency != Frequency.ONE_OFF and (not item.period or item.period.includes(state.as_of))],
        state.buffers.costs_disclosed,
    )
    commitments, commitments_known = _monthly(
        [(_installment(item), item.frequency) for item in profile.obligations if item.frequency != Frequency.ONE_OFF],
        profile.obligations_disclosed is True,
    )
    missing = [name for name, value in (
        ("INCOME_ESTIMATE_INCOMPLETE", income), ("COST_ESTIMATE_INCOMPLETE", costs), ("COMMITMENTS_INCOMPLETE", commitments),
    ) if value is None]
    return Estimate(
        monthly_income_millimes=income, monthly_costs_millimes=costs, monthly_commitments_millimes=commitments,
        monthly_surplus_millimes=income - costs - commitments if not missing else None,
        known_income_subtotal_millimes=income_known, known_cost_subtotal_millimes=costs_known,
        known_commitments_subtotal_millimes=commitments_known, missing=missing,
        assumptions=["Équivalent mensuel des montants récurrents déclarés.", "Les opérations ponctuelles suivent leur échéance dans la projection."],
    )


def add_months(day: date, months: int) -> date:
    index = (day.year - 1) * 12 + day.month - 1 + months
    year, month = index // 12 + 1, index % 12 + 1
    if not 1 <= year <= 9999:
        raise WorkspaceError("HORIZON_INVALID", "L’horizon dépasse la plage de dates.", 422)
    return date(year, month, min(day.day, monthrange(year, month)[1]))


class ForecastRequest(Contract):
    mode: Mode = "DECLARED_ESTIMATE"
    horizon: Horizon = "3m"
    cycle_end: date | None = None


class CashBucket(Contract):
    period: DatePeriod
    income_millimes: Money | None
    operating_and_household_millimes: Money | None
    commitments_millimes: Money | None
    investment_millimes: Money
    disbursement_millimes: Money
    financing_payment_millimes: Money
    net_millimes: Money | None
    closing_millimes: Money | None
    minimum_dated_closing_millimes: Money | None = None


class Risk(Contract):
    code: str
    at: date
    amount_millimes: Money | None = None
    action: str


class Forecast(Contract):
    mode: Mode
    basis: dict[str, str]
    horizon: Horizon
    as_of: date
    opening_millimes: Money | None
    protected_millimes: Money | None
    minimum_closing_millimes: Money | None
    sustainable_monthly_millimes: Money | None
    periods: list[CashBucket]
    commitments_7d_millimes: Money | None
    assumptions: list[str]
    missing: list[str]
    risks: list[Risk]


class Scenario(Contract):
    label: str = "Projet"
    income_change_percent: Percent = 0
    cost_change_percent: Percent = 0
    household_change_percent: Percent | None = None
    commitment_change_percent: Percent = 0
    harvest_loss_percent: Annotated[int, Field(strict=True, ge=0, le=100)] = 0
    harvest_cycle_id: UUID4 | None = None
    harvest_income_source_id: UUID4 | None = None
    delay_days: Annotated[int, Field(strict=True, ge=0, le=180)] = 0
    investment_millimes: Millimes | None = None
    investment_on: date | None = None
    financing: FinancingTerms | None = None
    installments_count: Annotated[int, Field(strict=True, ge=1, le=60)] | None = None
    first_installment_on: date | None = None

    @model_validator(mode="after")
    def paired_inputs(self):
        if self.investment_millimes and self.investment_on is None:
            raise ValueError("investment date is required")
        if self.installments_count is not None and (self.first_installment_on is None or self.financing is None):
            raise ValueError("financing terms and first installment date are required")
        if self.financing and self.installments_count is not None and self.financing.installments:
            raise ValueError("supply either a dated schedule or a count and first date")
        if self.harvest_loss_percent and (self.harvest_cycle_id is None or self.harvest_income_source_id is None):
            raise ValueError("harvest loss requires a cycle and a declared income source")
        return self


class Payment(Contract):
    due_on: date
    amount_millimes: Money


class FinancingSchedule(Contract):
    total_repayment_millimes: Money
    total_cost_millimes: Money
    schedule: list[Payment]


def financing_schedule(scenario: Scenario) -> FinancingSchedule | None:
    terms = scenario.financing
    if terms is None:
        return None
    values = (terms.principal_millimes, terms.financing_cost_millimes, terms.fees_millimes, terms.insurance_millimes)
    if any(value is None for value in values) or terms.disbursed_on is None:
        raise WorkspaceError("OFFER_INCOMPLETE", "Indiquez le capital, les frais, le coût, l’assurance et le jour de versement.", 422)
    total = sum(values)
    if terms.installments:
        payments = [Payment(due_on=item.due_on, amount_millimes=item.amount_millimes) for item in terms.installments]
    elif scenario.installments_count and scenario.first_installment_on:
        count = scenario.installments_count
        base, remainder = divmod(total, count)
        if base < 1 or scenario.first_installment_on < terms.disbursed_on:
            raise WorkspaceError("OFFER_SCHEDULE_INVALID", "La durée ou la première échéance ne correspond pas au financement.", 422)
        payments = [
            Payment(due_on=add_months(scenario.first_installment_on, index), amount_millimes=base + (index < remainder))
            for index in range(count)
        ]
    else:
        raise WorkspaceError("OFFER_SCHEDULE_MISSING", "Fournissez l’échéancier ou la durée et la première échéance.", 422)
    if sum(item.amount_millimes for item in payments) != total:
        raise WorkspaceError("OFFER_TOTAL_MISMATCH", "Le total des échéances ne correspond pas au montant dû.", 422)
    return FinancingSchedule(total_cost_millimes=total - terms.principal_millimes, total_repayment_millimes=total, schedule=payments)


def _periods(as_of: date, request: ForecastRequest) -> list[DatePeriod]:
    try:
        start = as_of + timedelta(days=1)
        if request.horizon in ("7d", "30d"):
            return [DatePeriod(start=start, end=as_of + timedelta(days=int(request.horizon[:-1])))]
        end = request.cycle_end if request.horizon == "cycle" else add_months(as_of, int(request.horizon[:-1]))
        if end is None or end < start or (end - as_of).days > 366:
            raise WorkspaceError("HORIZON_INVALID", "Indiquez la fin du cycle dans les 366 prochains jours.", 422)
        periods = []
        while start <= end:
            last = date(start.year, start.month, monthrange(start.year, start.month)[1])
            last = min(end, last)
            periods.append(DatePeriod(start=start, end=last))
            if last == end:
                break
            start = last + timedelta(days=1)
        return periods
    except OverflowError as error:
        raise WorkspaceError("HORIZON_INVALID", "L’horizon dépasse la plage de dates.", 422) from error


def _occurrences(anchor: date, frequency: Frequency | None, start: date, end: date):
    if frequency in (Frequency.DAILY, Frequency.WEEKLY):
        step = 1 if frequency == Frequency.DAILY else 7
        offset = max(0, (start - anchor).days + step - 1) // step * step
        days = (end - anchor).days
        for elapsed in range(offset, days + 1, step):
            yield anchor + timedelta(days=elapsed)
    elif frequency in (Frequency.MONTHLY, Frequency.QUARTERLY, Frequency.ANNUAL):
        step = {Frequency.MONTHLY: 1, Frequency.QUARTERLY: 3, Frequency.ANNUAL: 12}[frequency]
        months = (start.year - anchor.year) * 12 + start.month - anchor.month
        last = (end.year - anchor.year) * 12 + end.month - anchor.month
        for elapsed in range(max(0, months // step * step), last + 1, step):
            day = add_months(anchor, elapsed)
            if start <= day <= end:
                yield day
    elif start <= anchor <= end:
        yield anchor


def _scheduled(state: Workspace, start: date, end: date, scenario: Scenario):
    profile = state.dossier.profile
    income, costs, household, commitments = [], [], [], []
    complete = {"income": state.buffers.income_disclosed, "costs": state.buffers.costs_disclosed,
                "commitments": profile.obligations_disclosed is True}
    applied = net_settlements(state)
    harvest = None
    if scenario.harvest_loss_percent:
        cycle = next((item for item in profile.business.economic_cycles if item.id == scenario.harvest_cycle_id), None)
        source = next((item for item in profile.business.income_sources if item.id == scenario.harvest_income_source_id), None)
        if cycle is None or cycle.harvest_period is None or source is None or source.next_receipt_on is None or source.expected_amount_millimes is None:
            raise WorkspaceError("HARVEST_EVIDENCE_REQUIRED", "Sélectionnez une récolte datée et un encaissement déclaré.", 422)
        harvest = cycle.harvest_period
    for item in profile.business.income_sources:
        amount, due = item.expected_amount_millimes, item.next_receipt_on
        if amount == 0:
            continue
        if amount is None or due is None:
            complete["income"] = False
        else:
            for day in _occurrences(due, item.frequency, start, end):
                affected = harvest is not None and item.id == scenario.harvest_income_source_id and harvest.includes(day)
                income.append((day, _adjust(amount, -scenario.harvest_loss_percent) if affected else amount))
    for item in _planned_costs(state):
        amount, due = item.known_amount_millimes(), item.due_on
        active_start = max(start, item.period.start) if item.period else start
        active_end = min(end, item.period.end) if item.period else end
        if amount == 0 or active_start > active_end:
            continue
        if amount is None or due is None:
            complete["costs"] = False
        else:
            destination = household if item.purpose == "personal_essential" else costs
            destination.extend((day, max(0, amount - applied.get(f"expense:{item.id}:{day.isoformat()}", 0)))
                               for day in _occurrences(due, item.frequency, active_start, active_end))
    settled = settled_installments(state)
    for item in profile.obligations:
        due, amount = item.next_due_on, _installment(item)
        limit = item.outstanding_millimes
        prefix = f"obligation:{item.id}:"
        if limit is not None:
            limit = max(0, limit - sum(value for key, value in applied.items() if key.startswith(prefix)))
        if amount == 0:
            continue
        if due is None or amount is None:
            complete["commitments"] = False
            continue
        if due > end:
            continue
        if due < start and (item.id, due) not in settled:
            pending = max(0, amount - applied.get(prefix + due.isoformat(), 0))
            payment = min(limit, pending) if limit is not None else pending
            commitments.append((start, payment))
            if limit is not None:
                limit -= payment
        if item.frequency in RATES and limit is not None:
            for day in _occurrences(due, item.frequency, start, end):
                if not limit:
                    break
                if (item.id, day) in settled:
                    continue
                paid = min(limit, max(0, amount - applied.get(prefix + day.isoformat(), 0)))
                commitments.append((day, paid))
                limit -= paid
        elif due >= start and (item.id, due) not in settled:
            pending = max(0, amount - applied.get(prefix + due.isoformat(), 0))
            commitments.append((due, min(limit, pending) if limit is not None else pending))
        if item.frequency in RATES and limit is None and start < end:
            following = next(_occurrences(due, item.frequency, max(due + timedelta(days=1), start), end), None)
            if following is not None:
                complete["commitments"] = False
    return {"income": income, "costs": costs, "household": household, "commitments": commitments}, complete


def _monthly_evidence(state: Workspace):
    dossier = state.dossier
    window = dossier.context.observation_period
    last = window.end
    records = []
    first = window.start.replace(day=1)
    start = last.replace(day=1)
    for _ in range(36):
        if start < first:
            break
        end = date(start.year, start.month, monthrange(start.year, start.month)[1])
        if window.includes(start) and window.includes(end):
            cash = covered_cash(dossier.history, DatePeriod(start=start, end=end))
            parts = (cash.operating_expenses_millimes, cash.inventory_purchases_millimes, cash.personal_essentials_millimes)
            operating = sum(parts[:2]) if None not in parts[:2] else None
            records.append((start.month, cash.business_revenue_millimes, sum(parts) if None not in parts else None,
                            operating, cash.personal_essentials_millimes))
        if start == first:
            break
        start = add_months(start, -1)
    return records


def _baseline(period: DatePeriod, records, index: int, seasonal: bool) -> int | None:
    if period.start.day != 1 or period.start.month != period.end.month or period.end.day != monthrange(period.end.year, period.end.month)[1]:
        return None
    values = [record[index] for record in records if record[index] is not None and (not seasonal or record[0] == period.start.month)]
    required = 2 if seasonal else 3
    return median_low(values[:3]) if len(values) >= required else None


def _sum_period(entries, period: DatePeriod) -> int:
    return sum(amount for when, amount in entries if period.includes(when))


def _adjust(amount: int | None, percent: int) -> int | None:
    if amount is None:
        return None
    return ((abs(amount) * (100 + percent) + 50) // 100) * (-1 if amount < 0 else 1)


def _dated_changes(entries, period: DatePeriod, percent: int = 0) -> Counter:
    values: Counter = Counter()
    for when, amount in entries:
        if period.includes(when):
            values[when] += amount
    return Counter({when: _adjust(amount, percent) for when, amount in values.items()})


def forecast(state: Workspace, request: ForecastRequest, scenario: Scenario | None = None) -> Forecast:
    scenario = scenario or Scenario()
    periods = _periods(state.as_of, request)
    begin, end = periods[0].start, periods[-1].end
    scheduled, complete = _scheduled(state, begin, end, scenario)
    if scenario.investment_millimes and not (begin <= scenario.investment_on <= end):
        raise WorkspaceError("INVESTMENT_OUTSIDE_HORIZON", "La date d’investissement doit être dans la période simulée.", 422)
    financing = financing_schedule(scenario)
    if financing and not (begin <= scenario.financing.disbursed_on <= end):
        raise WorkspaceError("FINANCING_OUTSIDE_HORIZON", "La date de versement doit être dans la période simulée.", 422)
    original_income = scheduled["income"]
    if scenario.delay_days:
        scheduled["income"] = [
            (day + timedelta(days=scenario.delay_days), amount) for day, amount in original_income
            if (end - day).days >= scenario.delay_days
        ]
    records = _monthly_evidence(state) if request.mode == "OBSERVED_HISTORY" else []
    seasonal = (state.dossier.profile.business.segment == Segment.AGRICULTURE
                or state.dossier.profile.business.income_frequency == Frequency.SEASONAL)
    historical = {
        key: request.mode == "OBSERVED_HISTORY" and not complete[key]
        and not (original_income if key == "income" else scheduled[key] or scheduled["household"])
        for key in ("income", "costs")
    }
    basis = {key: ("seasonal_month_median" if seasonal else "covered_month_median") if historical.get(key)
             else "declared_schedule" if complete[key] else "partial_schedule" for key in complete}
    if scenario.delay_days and historical["income"]:
        # Monthly aggregates cannot be shifted as if they were dated receipts.
        records_for_income = []
        basis["income"] = "undated_history_delay_unavailable"
    else:
        records_for_income = records
    if scenario.harvest_loss_percent:
        basis["harvest"] = "dated_selected_source_hypothesis"
    assumptions = [
        "Échéances connues et hypothèses déclarées. Les montants inconnus restent indisponibles.",
        "Les revenus historiques utilisent la médiane de mois entièrement couverts. Aucun montant journalier n’en est déduit.",
        "Les échéances suivent le versement déclaré. Une fréquence et un solde permettent de reconduire le montant jusqu’au solde.",
        "Le solde minimum utilise la clôture des jours datés lorsque les flux sont complets, sinon les fins de période calculables.",
    ]
    opening = state.total_liquid
    floors = protected_cash_gap(state)
    protected = state.reserve_millimes + state.envelope_total + floors if state.reserve_millimes is not None and floors is not None else None
    risks, missing, buckets = [], set(), []
    balance = opening
    for period in periods:
        dated_in = _dated_changes(scheduled["income"], period, scenario.income_change_percent)
        dated_out = _dated_changes(scheduled["costs"], period, scenario.cost_change_percent)
        household_rate = scenario.cost_change_percent if scenario.household_change_percent is None else scenario.household_change_percent
        household = _dated_changes(scheduled["household"], period, household_rate)
        for when, amount in household.items():
            dated_out[when] += amount
        dated_commitments = _dated_changes(scheduled["commitments"], period, scenario.commitment_change_percent)
        income = (_baseline(period, records_for_income, 1, seasonal) if historical["income"]
                  else sum(dated_in.values()) if complete["income"] else None)
        costs = (_baseline(period, records, 2, seasonal) if historical["costs"]
                 else sum(dated_out.values()) if complete["costs"] else None)
        commitments = sum(dated_commitments.values()) if complete["commitments"] else None
        if historical["income"]:
            income = _adjust(income, scenario.income_change_percent)
        if historical["costs"]:
            if scenario.household_change_percent is not None:
                operating = _adjust(_baseline(period, records, 3, seasonal), scenario.cost_change_percent)
                domestic = _adjust(_baseline(period, records, 4, seasonal), household_rate)
                costs = operating + domestic if operating is not None and domestic is not None else None
            else:
                costs = _adjust(costs, scenario.cost_change_percent)
        expense = scenario.investment_millimes if scenario.investment_on and period.includes(scenario.investment_on) else 0
        expense = expense or 0
        principal = 0
        if financing and period.includes(scenario.financing.disbursed_on):
            principal = scenario.financing.principal_millimes
        payment = sum(item.amount_millimes for item in financing.schedule if period.includes(item.due_on)) if financing else 0
        for key, value in (("income", income), ("costs", costs), ("commitments", commitments)):
            if value is None:
                missing.add(key)
        net = income - costs - commitments - expense + principal - payment if None not in (income, costs, commitments) else None
        minimum_dated, minimum_at, first_shortfall = None, period.end, None
        if balance is not None and net is not None and all(complete.values()) and not any(historical.values()):
            daily = dated_in.copy()
            daily.subtract(dated_out)
            daily.subtract(dated_commitments)
            if expense:
                daily[scenario.investment_on] -= expense
            if principal:
                daily[scenario.financing.disbursed_on] += principal
            if payment:
                daily.subtract(_dated_changes([(item.due_on, item.amount_millimes) for item in financing.schedule], period))
            if sum(daily.values()) != net:
                raise WorkspaceError("FORECAST_NOT_RECONCILED", "Le détail daté ne correspond pas au total de la période.")
            running = balance
            for when, delta in sorted(daily.items()):
                running += delta
                if running < 0 and first_shortfall is None:
                    first_shortfall = when, -running
                if minimum_dated is None or running < minimum_dated:
                    minimum_dated, minimum_at = running, when
        balance = balance + net if balance is not None and net is not None else None
        low = minimum_dated if minimum_dated is not None else balance
        if low is not None and low < 0 and not any(risk.code == "PROJECTED_SHORTFALL" for risk in risks):
            when, needed = first_shortfall or (minimum_at, -low)
            risks.append(Risk(code="PROJECTED_SHORTFALL", at=when, amount_millimes=needed,
                              action="Revoyez les échéances ou décalez une dépense avant cette période."))
        elif (low is not None and protected is not None and low < protected
              and not any(risk.code == "RESERVE_DEPLETION" for risk in risks)):
            risks.append(Risk(code="RESERVE_DEPLETION", at=minimum_at, amount_millimes=protected-low,
                              action="Vérifiez la part de réserve mobilisable avant d’engager le projet."))
        if low is not None and payment > 0 and low < 0:
            risks.append(Risk(code="REPAYMENT_LIQUIDITY_RISK", at=period.end,
                              action="Comparez un autre échéancier fourni avant de vous engager."))
        buckets.append(CashBucket(period=period, income_millimes=income, operating_and_household_millimes=costs,
                                  commitments_millimes=commitments, investment_millimes=expense,
                                  disbursement_millimes=principal, financing_payment_millimes=payment,
                                  net_millimes=net, closing_millimes=balance, minimum_dated_closing_millimes=minimum_dated))
    cutoff = begin + timedelta(days=6) if (date.max - begin).days >= 6 else date.max
    near = _dated_changes(scheduled["commitments"], DatePeriod(start=begin, end=cutoff), scenario.commitment_change_percent)
    known_7d = sum(near.values())
    seven = known_7d if complete["commitments"] else None
    held_7d = sum(min(need.target_millimes, need.funded_millimes) for need in funding_needs(state)
                  if need.kind == "obligation" and need.due_on and need.due_on <= cutoff and need.target_millimes is not None)
    if state.spendable_millimes is not None and known_7d > state.spendable_millimes + held_7d:
        risks.append(Risk(code="UPCOMING_COMMITMENT_GAP", at=cutoff, amount_millimes=known_7d-state.spendable_millimes-held_7d,
                          action="Vérifiez les enveloppes déjà réservées et les échéances des sept prochains jours."))
    complete_balances = [entry.closing_millimes if entry.minimum_dated_closing_millimes is None
                         else min(entry.closing_millimes, entry.minimum_dated_closing_millimes) for entry in buckets]
    floor = min(complete_balances) if complete_balances and None not in complete_balances else None
    capacity = None
    if len(buckets) and floor is not None and protected is not None:
        span = (end - begin).days + 1
        if span >= 28:
            cash_after = [entry.net_millimes for entry in buckets]
            capacity = max(0, min(sum(cash_after) * 30 // span, floor - protected,
                                  *(entry.net_millimes * 30 // ((entry.period.end - entry.period.start).days + 1)
                                    for entry in buckets)))
    if opening is None:
        missing.add("opening_balance_or_reserve")
    return Forecast(mode=request.mode, basis=basis, horizon=request.horizon, as_of=state.as_of, opening_millimes=opening,
                    protected_millimes=protected, minimum_closing_millimes=floor, sustainable_monthly_millimes=capacity,
                    periods=buckets, commitments_7d_millimes=seven, assumptions=assumptions, missing=sorted(missing), risks=risks)


class GoalProgress(Contract):
    id: UUID4
    label: str
    priority: int
    target_millimes: Money | None
    funded_millimes: Money | None
    remaining_millimes: Money | None
    monthly_contribution_millimes: Money | None
    completion_on: date | None
    target_on: date | None
    funding_gap_at_target_millimes: Money | None


def smart_savings(state: Workspace, outlook: Forecast) -> list[GoalProgress]:
    capacity = outlook.sustainable_monthly_millimes
    result = []
    for goal in sorted(state.dossier.profile.goals, key=lambda item: (-(item.priority or 3), item.target_on or date.max, item.id)):
        funded = goal_funding(state, goal.id, goal.saved_millimes)
        remaining = max(goal.target_millimes - funded, 0) if goal.target_millimes is not None and funded is not None else None
        contribution = min(capacity, remaining) if capacity is not None and remaining is not None else None
        if contribution is not None:
            capacity -= contribution
        months = (remaining + contribution - 1) // contribution if contribution else None
        completion = state.as_of if remaining == 0 else add_months(state.as_of, months) if months is not None and months <= 120 else None
        gap = None
        if goal.target_on and remaining is not None and contribution is not None:
            days = max(0, (goal.target_on - state.as_of).days)
            gap = max(0, remaining - contribution * (days // 30))
        result.append(GoalProgress(
            id=goal.id, label=goal.label, priority=goal.priority or 3, target_millimes=goal.target_millimes,
            funded_millimes=funded, remaining_millimes=remaining, monthly_contribution_millimes=contribution,
            completion_on=completion, target_on=goal.target_on, funding_gap_at_target_millimes=gap,
        ))
    return result


def project_funding_gap(cost: int | None, allocated: int | None, additional: int | None = 0) -> int | None:
    if None in (cost, allocated, additional):
        return None
    return max(0, cost - allocated - additional)


class TwinRequest(ForecastRequest):
    proposed: Scenario = Field(default_factory=Scenario)
    goal_id: UUID4 | None = None
    protected_reserve_millimes: Millimes | None = None
    delayed_months: Annotated[int, Field(strict=True, ge=1, le=12)] | None = None
    lower_cost_millimes: Millimes | None = None
    alternative_offer: Scenario | None = None


class FundingComparison(Contract):
    goal_id: UUID4 | None
    project_cost_millimes: Money | None
    funded_millimes: Money | None
    usable_cash_millimes: Money | None
    protected_reserve_millimes: Money | None
    financing_gap_millimes: Money | None
    monthly_capacity_millimes: Money | None
    self_financing_months: int | None
    normal_affordability: Literal["unavailable", "cash_shortfall", "protected_reserve_needed", "no_projected_shortfall", "partial_horizon"]
    adverse_affordability: Literal["unavailable", "cash_shortfall", "protected_reserve_needed", "no_projected_shortfall", "partial_horizon"]


class FinancingOption(Contract):
    code: str
    cost_millimes: Money | None = None
    gap_millimes: Money | None = None
    final_cash_millimes: Money | None = None
    repayment_total_millimes: Money | None = None
    monthly_payment_millimes: Money | None = None
    max_installment_millimes: Money | None = None
    includes_financing: bool = False
    timing: date | None = None
    stress: str = "unavailable"


class Twin(Contract):
    baseline: Forecast
    proposed: Forecast
    growth: Forecast
    adverse: Forecast
    offer: FinancingSchedule | None
    reverse_financing: FundingComparison
    break_even_on: date | None
    goals: list[GoalProgress]
    scenario_assumptions: list[str]
    options: list[FinancingOption]


def _affordability(outlook: Forecast, offer: FinancingSchedule | None, protection: int | None):
    if offer is None or outlook.minimum_closing_millimes is None:
        return "unavailable"
    if outlook.minimum_closing_millimes < 0:
        return "cash_shortfall"
    if offer.schedule[-1].due_on > outlook.periods[-1].period.end:
        return "partial_horizon"
    if outlook.minimum_closing_millimes < max(outlook.protected_millimes or 0, protection or 0):
        return "protected_reserve_needed"
    return "no_projected_shortfall"


def digital_twin(state: Workspace, request: TwinRequest) -> Twin:
    base = forecast(state, request)
    original = request.proposed
    offer = financing_schedule(original)
    proposed = forecast(state, request, original)
    growth = forecast(state, request, original.model_copy(update={
        "income_change_percent": min(300, original.income_change_percent + 10),
    }))
    adverse = forecast(state, request, original.model_copy(update={
        "income_change_percent": max(-100, original.income_change_percent - 20),
        "cost_change_percent": min(300, original.cost_change_percent + 15),
    }))
    goals = smart_savings(state, base)
    goal = next((item for item in goals if item.id == request.goal_id), None)
    if request.goal_id and goal is None:
        raise WorkspaceError("GOAL_NOT_FOUND", "Cet objectif ne fait pas partie du dossier.", 422)
    target = goal.target_millimes if goal else original.investment_millimes
    funded = goal.funded_millimes if goal else 0
    protection = request.protected_reserve_millimes
    usable = None
    floor_gap = protected_cash_gap(state, protection or 0)
    if (protection is not None or state.buffers.emergency_millimes is not None) and state.spendable_millimes is not None and floor_gap is not None:
        usable = max(0, state.spendable_millimes - floor_gap)
    gap = project_funding_gap(target, funded, usable)
    monthly = goal.monthly_contribution_millimes if goal else base.sustainable_monthly_millimes
    months = (gap + monthly - 1) // monthly if gap is not None and monthly else (0 if gap == 0 else None)
    breakeven, accumulated = None, 0
    if original.investment_millimes:
        for baseline, option in zip(base.periods, proposed.periods):
            if None in (baseline.net_millimes, option.net_millimes):
                break
            if option.period.end < original.investment_on:
                continue
            accumulated += option.net_millimes - baseline.net_millimes - option.disbursement_millimes + option.financing_payment_millimes
            if accumulated >= 0:
                breakeven = option.period.end
                break
    financed_floor = state.reserve_millimes + state.envelope_total + floor_gap if floor_gap is not None else None
    options = []
    if target is not None:
        first_date = base.periods[0].period.start
        options.append(FinancingOption(code="self_financing", cost_millimes=target, gap_millimes=gap, timing=first_date,
                                      stress="affordable_now" if gap == 0 else "cash_gap" if gap is not None else "unavailable"))
        if months is not None and months <= 120:
            options.append(FinancingOption(code="progressive_savings", cost_millimes=target, gap_millimes=gap,
                                           timing=add_months(state.as_of, months), stress="conditional"))
        if request.delayed_months:
            deferred = add_months(original.investment_on or first_date, request.delayed_months)
            residual = None
            if deferred <= base.periods[-1].period.end:
                delayed = forecast(state, request, Scenario(investment_millimes=target, investment_on=deferred))
                residual = delayed.periods[-1].closing_millimes
            options.append(FinancingOption(code="delayed_investment", cost_millimes=target, timing=deferred,
                                           final_cash_millimes=residual, stress="conditional" if residual is not None else "partial_horizon"))
        if request.lower_cost_millimes is not None:
            if request.lower_cost_millimes > target:
                raise WorkspaceError("NOT_A_LOWER_COST", "Le coût alternatif dépasse le coût du projet.", 422)
            cheaper = forecast(state, request, Scenario(investment_millimes=request.lower_cost_millimes, investment_on=first_date))
            options.append(FinancingOption(code="lower_cost", cost_millimes=request.lower_cost_millimes,
                                           gap_millimes=project_funding_gap(request.lower_cost_millimes, funded, usable),
                                           timing=first_date, final_cash_millimes=cheaper.periods[-1].closing_millimes,
                                           stress="cash_shortfall" if cheaper.minimum_closing_millimes is not None
                                           and cheaper.minimum_closing_millimes < 0 else "conditional"))
    offers = [("supplied_offer", offer, proposed, original.investment_on)]
    if request.alternative_offer is not None:
        alternate = financing_schedule(request.alternative_offer)
        if alternate is None:
            raise WorkspaceError("ALTERNATIVE_OFFER_MISSING", "Fournissez les conditions de l’offre alternative.", 422)
        offers.append(("alternative_supplied_offer", alternate, forecast(state, request, request.alternative_offer),
                       request.alternative_offer.investment_on))
    for code, schedule, outlook, day in offers:
        if schedule is not None:
            first = schedule.schedule[0].due_on
            monthly = all(payment.due_on == add_months(first, index) for index, payment in enumerate(schedule.schedule))
            highest = max(item.amount_millimes for item in schedule.schedule)
            options.append(FinancingOption(
                code=code, cost_millimes=target, gap_millimes=gap, timing=day, includes_financing=True,
                final_cash_millimes=outlook.periods[-1].closing_millimes, repayment_total_millimes=schedule.total_repayment_millimes,
                monthly_payment_millimes=highest if monthly else None, max_installment_millimes=highest,
                stress=_affordability(outlook, schedule, financed_floor),
            ))
    return Twin(
        baseline=base, proposed=proposed, growth=growth, adverse=adverse, offer=offer, goals=goals, break_even_on=breakeven,
        reverse_financing=FundingComparison(
            goal_id=request.goal_id, project_cost_millimes=target, funded_millimes=funded if goal else None,
            usable_cash_millimes=usable, protected_reserve_millimes=protection, financing_gap_millimes=gap,
            monthly_capacity_millimes=monthly, self_financing_months=months,
            normal_affordability=_affordability(proposed, offer, financed_floor),
            adverse_affordability=_affordability(adverse, offer, financed_floor),
        ),
        scenario_assumptions=["Croissance · +10 points de variation du revenu.",
                              "Adverse · −20 points de variation du revenu et +15 points de coûts.",
                              "Le seuil de récupération est calculé à la fin d’une période et hors financement."],
        options=options,
    )
