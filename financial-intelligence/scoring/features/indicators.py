from datetime import date
from decimal import Decimal, localcontext
from typing import Literal

from scoring.config import ScoringSettings
from scoring.features import (
    STREAM_KINDS, FinancialFeatures, confirmed_in_period, income_statistics, stream_coverage,
)
from scoring.schemas import (
    AssessmentContext, Contract, CostPurpose, DatePeriod, FinancialHistory, FinancialObligation, FinancialProfile,
    Frequency, HistoryStream, Provenance,
)
from scoring.strategies import EconomicAssessment, SEASONAL_EXPENSE_STREAMS


Quality = Literal["unavailable", "estimated", "fictional", "declared", "observed", "verified"]
STRONG = {"observed", "verified"}
Stream = HistoryStream
REVENUE, OPERATING, ESSENTIALS, DEBT = Stream.REVENUE, Stream.OPERATING_CASH, Stream.PERSONAL_ESSENTIALS, Stream.DEBT_SERVICE
CAPACITY = (REVENUE, OPERATING, ESSENTIALS)
DISPOSABLE = (*CAPACITY, DEBT)

# Field descriptions form part of the API and are used in the French demo.
CATALOG = {
    "business_revenue_millimes": ("Revenus d’activité nets", "Ventes encaissées moins remboursements clients."),
    "operating_expenses_millimes": ("Charges d’exploitation payées", "Dépenses d’exploitation hors achats de stock."),
    "operating_surplus_millimes": ("Excédent d’exploitation", "Revenus nets moins charges d’exploitation hors stock."),
    "operating_cash_flow_millimes": ("Trésorerie d’exploitation", "Excédent après achats de stock."),
    "net_cash_flow_millimes": ("Flux net du portefeuille", "Entrées externes moins sorties externes du portefeuille."),
    "disposable_cash_flow_millimes": ("Trésorerie disponible après dette", "Flux d’exploitation moins dépenses essentielles et dette payée."),
    "repayment_capacity_millimes": ("Capacité avant service de la dette", "Flux d’exploitation moins dépenses essentielles."),
    "debt_service_millimes": ("Service de la dette", "Remboursements effectivement payés dans la période."),
    "net_savings_transfers_millimes": ("Mises en réserve nettes", "Versements en épargne moins retraits d’épargne sur la période."),
    "profit_millimes": ("Résultat d’exploitation", "Résultat calculé à partir du compte d’exploitation de la période."),
    "operating_margin": ("Marge comptable", "Résultat d’exploitation divisé par le chiffre d’affaires comptable net positif."),
    "income_regularity": ("Régularité des encaissements", "Part des périodes comparables ayant un revenu net positif."),
    "income_variability": ("Variabilité des encaissements", "Écart-type des revenus nets par période comparable, rapporté à leur moyenne positive."),
    "revenue_concentration": ("Concentration des revenus", "Part du premier client, ou de la première source à défaut de données clients complètes."),
    "average_available_balance_millimes": ("Solde moyen disponible", "Moyenne des relevés de solde disponibles dans la période."),
    "latest_available_balance_millimes": ("Dernier solde disponible", "Solde disponible du dernier relevé à la date d’analyse."),
    "reserve_millimes": ("Réserve liquide", "Montant de la réserve dans le dernier relevé à la date d’analyse."),
    "liquidity_coverage_months": ("Couverture par les réserves", "Réserve en mois de charges d’exploitation, de stock, de dépenses essentielles et de dette."),
    "cash_runway_days": ("Autonomie de trésorerie", "Solde disponible divisé par les sorties essentielles moyennes par jour."),
    "essential_expense_coverage": ("Couverture des dépenses essentielles du foyer", "Réserve divisée par les dépenses essentielles sur une base de 30 jours."),
    "debt_burden": ("Dette sur capacité avant dette", "Dette payée divisée par la capacité positive avant dette."),
    "debt_service_coverage": ("Couverture du service de la dette", "Capacité avant dette divisée par la dette payée, si celle-ci est positive."),
    "debt_pressure": ("Poids des remboursements", "Dette payée divisée par la somme de cette dette et de la capacité avant dette si positive."),
    "on_time_repayment_ratio": ("Taux de paiement à temps", "Échéances réglées à temps parmi les résultats documentés."),
    "late_payments": ("Échéances en retard", "Retards et impayés explicitement documentés dans la période."),
    "overdue_obligations": ("Échéances actuellement impayées", "Échéances passées avec solde et date, ou statut impayé explicite."),
    "outstanding_obligations_millimes": ("Engagements restant dus", "Somme des soldes d’une liste d’engagements déclarée complète."),
    "history_days": ("Durée de l’historique documenté", "Minimum de jours couverts pour ventes, charges et dépenses essentielles."),
    "seasonal_cycles": ("Cycles de production complets", "Récoltes dont la fenêtre et un cycle de production fermé sont documentés."),
    "inter_harvest_expenses_millimes": ("Dépenses entre récoltes", "Sorties observées pendant le plus long intervalle couvert entre récoltes comparables."),
    "inter_harvest_liquidity": ("Trésorerie entre récoltes", "Dernier solde disponible divisé par les dépenses observées entre récoltes."),
    "inter_harvest_reserve": ("Réserve entre récoltes", "Dernière réserve divisée par les dépenses observées entre récoltes."),
    "scheduled_before_harvest_millimes": ("Échéances avant la prochaine récolte", "Somme des prochains versements documentés avant la récolte planifiée."),
    "disposable_margin": ("Part disponible après charges et dette", "Trésorerie disponible divisée par la plus grande valeur entre revenus nets absolus et charges couvertes."),
    "repayment_margin": ("Part disponible avant dette", "Capacité avant dette divisée par la plus grande valeur entre revenus nets absolus et charges essentielles hors dette."),
    "business_cash_margin": ("Marge de trésorerie d’activité", "Trésorerie d’exploitation divisée par la plus grande valeur entre revenus nets absolus et décaissements d’exploitation."),
    "operating_cost_share": ("Part décaissée pour l’activité", "Charges payées et achats de stock rapportés aux revenus nets positifs."),
    "budget_overrun": ("Écart au budget d’exploitation", "Écart relatif des charges payées à un budget complet de même période et périmètre."),
    "savings_rate": ("Effort d’épargne observé", "Mises en réserve nettes rapportées aux revenus d’activité nets positifs."),
    "customer_delay_days": ("Délai de paiement client déclaré", "Délai moyen issu de la déclaration du dossier."),
    "operating_cycle_days": ("Durée du cycle d’exploitation déclarée", "Durée déclarée entre la mise en production et la vente."),
}


class Indicator(Contract):
    key: str
    label: str
    explanation: str
    unit: Literal["millimes", "ratio", "days", "months", "count", "points"]
    value: Decimal | None = None
    value_millimes: int | None = None
    available: bool
    observation_period: DatePeriod
    snapshot_on: date | None = None
    provenance: list[Provenance]
    evidence_quality: Quality
    missing: str | None = None


def quality_for(provenance: set[Provenance]) -> Quality:
    for source, quality in (
        (Provenance.ESTIMATED, "estimated"), (Provenance.FICTIONAL, "fictional"), (Provenance.DECLARED, "declared"),
        (Provenance.ACTUAL, "observed"), (Provenance.VERIFIED, "verified"),
    ):
        if source in provenance:
            return quality
    return "unavailable"


def ratio(numerator: int | None, denominator: int | None) -> Decimal | None:
    if numerator is None or denominator is None or denominator <= 0:
        return None
    with localcontext() as context:
        context.prec = 38
        return (Decimal(numerator) / denominator).quantize(Decimal(".000001"))


def combined_total(*values: int | None) -> int | None:
    return sum(values) if None not in values else None


def indicator(
    key: str, value: int | Decimal | None, unit: str, period: DatePeriod,
    sources: set[Provenance], missing: str = "INSUFFICIENT_FEATURE_EVIDENCE", snapshot: date | None = None,
) -> Indicator:
    label, description = CATALOG[key]
    return Indicator(
        key=key, label=label, explanation=description, unit=unit,
        value_millimes=value if unit == "millimes" else None, value=value if unit != "millimes" else None,
        available=value is not None, observation_period=period, snapshot_on=snapshot, provenance=sorted(sources),
        evidence_quality=quality_for(sources) if value is not None else "unavailable",
        missing=missing if value is None else None,
    )


def _overdue(profile: FinancialProfile, history: FinancialHistory, as_of: date):
    payments = {(item.obligation_id, item.due_on): item for item in history.obligation_payments if item.obligation_id}
    overdue = {
        (payment.obligation_id or payment.id, payment.due_on): payment.provenance
        for payment in history.obligation_payments if payment.due_on < as_of and payment.outstanding is True
    }
    for obligation in profile.obligations:
        if obligation.outstanding_millimes and obligation.next_due_on and obligation.next_due_on < as_of:
            key = (obligation.id, obligation.next_due_on)
            outcome = payments.get(key)
            if outcome is None or outcome.paid_on is None or outcome.paid_on > as_of:
                overdue.setdefault(key, obligation.provenance)
    return overdue


def _scheduled_before_harvest(
    profile: FinancialProfile, as_of: date,
) -> tuple[DatePeriod | None, list[FinancialObligation], set[Provenance]]:
    cycles = [cycle for cycle in profile.business.economic_cycles if cycle.harvest_period]
    if any(cycle.harvest_period.includes(as_of) for cycle in cycles):
        return None, [], set()
    first = min((cycle.harvest_period.start for cycle in cycles if cycle.harvest_period.start > as_of), default=None)
    if first is None:
        return None, [], set()
    window = DatePeriod(start=as_of, end=date.fromordinal(first.toordinal() - 1))
    due = [
        item for item in profile.obligations
        if item.next_due_on is not None and window.includes(item.next_due_on) and item.outstanding_millimes != 0
    ]
    return window, due, {cycle.provenance for cycle in cycles if cycle.harvest_period.start == first}


def build_indicators(
    profile: FinancialProfile, history: FinancialHistory, context: AssessmentContext,
    features: FinancialFeatures, economy: EconomicAssessment, settings: ScoringSettings,
) -> dict[str, Indicator]:
    period, cash = features.observation_period, features.cash
    result = {}

    def put(key, value, unit, sources, missing="INSUFFICIENT_FEATURE_EVIDENCE", window=period, snapshot=None):
        result[key] = indicator(key, value, unit, window, sources, missing, snapshot)

    def stream_sources(window, streams):
        coverage = [stream_coverage(history, window, stream) for stream in streams]
        kinds = set().union(*(STREAM_KINDS[stream] for stream in streams))
        return (
            {source for entry in coverage for source in entry.provenance}
            | {item.provenance for item in confirmed_in_period(history, window) if item.kind in kinds}
        )

    evidence = {stream: stream_sources(period, (stream,)) for stream in HistoryStream}

    def sources(*streams):
        return set().union(*(evidence[stream] for stream in streams))

    for key, streams in (
        ("business_revenue_millimes", (REVENUE,)),
        ("operating_expenses_millimes", (OPERATING,)),
        ("operating_surplus_millimes", (REVENUE, OPERATING)),
        ("operating_cash_flow_millimes", (REVENUE, OPERATING)),
        ("net_cash_flow_millimes", (Stream.WALLET_CASH,)),
        ("disposable_cash_flow_millimes", DISPOSABLE),
        ("repayment_capacity_millimes", CAPACITY),
        ("debt_service_millimes", (DEBT,)),
        ("net_savings_transfers_millimes", (Stream.SAVINGS_TRANSFERS,)),
    ):
        put(key, getattr(cash, key), "millimes", sources(*streams), "INCOMPLETE_TRANSACTION_COVERAGE")

    accounting = {features.accounting_provenance} if features.accounting_provenance else set()
    put("profit_millimes", features.profit_millimes, "millimes", accounting, "MISSING_ACCOUNTING_STATEMENT")
    put("operating_margin", features.operating_margin, "ratio", accounting,
        "MISSING_ACCOUNTING_STATEMENT" if features.profit_millimes is None else "NON_POSITIVE_ACCOUNTING_REVENUE")
    seasonal_ready = not economy.seasonal or len(economy.income_periods) >= settings.minimum_seasonal_cycles
    if economy.seasonal:
        regularity, volatility = income_statistics(economy.income_periods, settings.minimum_seasonal_cycles)
        income_sources = sources(REVENUE, OPERATING) | set(economy.cycle_provenance)
    else:
        regularity, volatility = features.income_regularity, features.income_variability
        income_sources = sources(REVENUE)
    put("income_regularity", regularity, "ratio", income_sources, "INSUFFICIENT_HISTORY")
    put("income_variability", volatility, "ratio", income_sources,
        "INSUFFICIENT_HISTORY" if regularity is None else "NON_POSITIVE_AVERAGE_REVENUE")
    concentration = features.customer_concentration
    if concentration is None:
        concentration = features.income_source_concentration
    put("revenue_concentration", concentration, "ratio", sources(REVENUE), "MISSING_RECEIPT_TAGS")
    put("history_days", min(features.coverage[stream].covered_days for stream in CAPACITY),
        "days", sources(*CAPACITY))
    if economy.seasonal:
        put("seasonal_cycles", len(economy.income_periods), "count", income_sources)

    snapshot = features.latest_wallet_snapshot_on
    wallet = {features.latest_wallet_provenance} if features.latest_wallet_provenance else set()
    fresh = snapshot is not None and (context.as_of - snapshot).days <= settings.maximum_wallet_age_days
    wallet_missing = "STALE_WALLET_SNAPSHOT" if snapshot is not None and not fresh else "MISSING_LIQUIDITY_EVIDENCE"
    put("latest_available_balance_millimes", features.latest_available_balance_millimes, "millimes", wallet,
        wallet_missing, snapshot=snapshot)
    put("reserve_millimes", features.reserve_millimes, "millimes", wallet, "MISSING_RESERVE_EVIDENCE", snapshot=snapshot)
    averages = {item.provenance for item in history.wallet_snapshots
                if period.includes(item.as_of) and item.available_balance_millimes is not None}
    put("average_available_balance_millimes", features.average_available_balance_millimes, "millimes", averages)
    put("cash_runway_days", features.cash_runway_days if fresh else None, "days",
        wallet | sources(*SEASONAL_EXPENSE_STREAMS), wallet_missing, snapshot=snapshot)
    put("liquidity_coverage_months", features.liquidity_coverage_months if fresh else None, "months",
        wallet | sources(*SEASONAL_EXPENSE_STREAMS), wallet_missing, snapshot=snapshot)
    essentials = ratio(features.reserve_millimes * features.observation_days
                       if fresh and features.reserve_millimes is not None else None,
                       cash.personal_essentials_millimes * 30 if cash.personal_essentials_millimes is not None else None)
    put("essential_expense_coverage", essentials, "months", wallet | sources(ESSENTIALS), wallet_missing, snapshot=snapshot)
    if economy.seasonal:
        gap = economy.inter_harvest_period
        expenses = economy.inter_harvest_expenses_millimes
        gap_sources = stream_sources(gap, SEASONAL_EXPENSE_STREAMS) | set(economy.cycle_provenance) if gap else set()
        put("inter_harvest_expenses_millimes", expenses, "millimes", gap_sources,
            "MISSING_INTER_HARVEST_EXPENSES", gap or period)
        for key, amount in (
            ("inter_harvest_liquidity", features.latest_available_balance_millimes),
            ("inter_harvest_reserve", features.reserve_millimes),
        ):
            put(key, ratio(amount if fresh else None, expenses), "ratio", wallet | gap_sources,
                wallet_missing if not fresh else "MISSING_INTER_HARVEST_EXPENSES", gap or period, snapshot)
        next_gap, due, calendar_sources = _scheduled_before_harvest(profile, context.as_of)
        scheduled = combined_total(*(item.installment_millimes for item in due)) if next_gap and due else None
        put("scheduled_before_harvest_millimes", scheduled, "millimes", calendar_sources | {item.provenance for item in due},
            "MISSING_SEASONAL_OBLIGATION_SCHEDULE", next_gap or period)

    pre_debt = cash.repayment_capacity_millimes
    debt = cash.debt_service_millimes
    put("debt_burden", features.debt_burden, "ratio", sources(*DISPOSABLE))
    put("debt_service_coverage", ratio(pre_debt, debt) if seasonal_ready else None, "ratio", sources(*DISPOSABLE))
    pressure = ratio(debt, max(0, pre_debt) + debt) if pre_debt is not None and debt is not None else None
    put("debt_pressure", pressure if seasonal_ready else None, "ratio", sources(*DISPOSABLE))
    put("on_time_repayment_ratio", features.on_time_repayment_ratio, "ratio", set(features.repayment_provenance),
        "MISSING_REPAYMENT_HISTORY")
    put("late_payments", features.late_payments, "count", set(features.repayment_provenance), "MISSING_REPAYMENT_HISTORY")
    overdue = _overdue(profile, history, context.as_of)
    disclosure = profile.obligations_disclosed is True
    outstanding = combined_total(*(item.outstanding_millimes for item in profile.obligations)) if disclosure else None
    obligation_sources = {item.provenance for item in profile.obligations} or {profile.provenance}
    # An empty overdue result is known only if all positions and dates can be assessed.
    due_known = outstanding is not None and all(
        item.outstanding_millimes == 0 or item.next_due_on is not None for item in profile.obligations
    )
    put("outstanding_obligations_millimes", outstanding, "millimes", obligation_sources, "INCOMPLETE_OBLIGATIONS")
    put("overdue_obligations", len(overdue) if overdue or due_known else None, "count",
        set(overdue.values()) or obligation_sources, "INCOMPLETE_OBLIGATIONS")
    revenue = cash.business_revenue_millimes
    operating = combined_total(cash.operating_expenses_millimes, cash.inventory_purchases_millimes)
    business_basis = max(abs(revenue), operating) if revenue is not None and operating is not None else None
    put("business_cash_margin", ratio(cash.operating_cash_flow_millimes, business_basis) if seasonal_ready else None,
        "ratio", sources(REVENUE, OPERATING),
        "INSUFFICIENT_SEASONAL_CYCLES" if not seasonal_ready else "INCOMPLETE_CASH_FLOW_EVIDENCE")
    before_debt = combined_total(operating, cash.personal_essentials_millimes)
    spending = combined_total(before_debt, debt)
    for name, value, costs, streams in (
        ("repayment_margin", pre_debt, before_debt, CAPACITY),
        ("disposable_margin", cash.disposable_cash_flow_millimes, spending, DISPOSABLE),
    ):
        denominator = max(abs(revenue), costs) if revenue is not None and costs is not None else None
        put(name, ratio(value, denominator) if seasonal_ready else None, "ratio", sources(*streams),
            "INSUFFICIENT_SEASONAL_CYCLES" if not seasonal_ready else "INCOMPLETE_CASH_FLOW_EVIDENCE")
    put("operating_cost_share", ratio(operating, revenue) if seasonal_ready else None, "ratio", sources(REVENUE, OPERATING))
    put("savings_rate", ratio(cash.net_savings_transfers_millimes, revenue) if seasonal_ready else None,
        "ratio", sources(REVENUE, Stream.SAVINGS_TRANSFERS), "MISSING_SAVINGS_EVIDENCE")
    budgets = [item for item in profile.costs if item.purpose == CostPurpose.BUSINESS_OPERATING]
    budget_total = None
    if budgets and all(item.period == period and item.frequency in (None, Frequency.ONE_OFF) for item in budgets):
        budget_total = combined_total(*(item.known_amount_millimes() for item in budgets))
    difference = cash.operating_expenses_millimes - budget_total if cash.operating_expenses_millimes is not None and budget_total is not None else None
    put("budget_overrun", ratio(difference, budget_total), "ratio",
        sources(OPERATING) | {item.provenance for item in budgets}, "MISSING_COMPARABLE_BUDGET")
    declaration = {Provenance.FICTIONAL if profile.provenance == Provenance.FICTIONAL else Provenance.DECLARED}
    put("customer_delay_days", profile.business.payment_delay_days, "days", declaration)
    put("operating_cycle_days", profile.business.operating_cycle_days, "days", declaration)
    return result
