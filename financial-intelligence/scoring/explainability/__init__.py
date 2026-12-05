from typing import Literal

from scoring.config import ScoringSettings
from scoring.features import FinancialFeatures
from scoring.features.indicators import Indicator, quality_for
from scoring.schemas import Contract
from scoring.strategies import EconomicAssessment


class Finding(Contract):
    code: str
    reason: str
    action: str
    priority: Literal["high", "medium", "low"]
    indicator: str | None = None
    evidence: Indicator | None = None
    reference: str | None = None


MESSAGES = {
    "INSUFFICIENT_HISTORY": ("L’historique couvert est trop court.", "Consignez les ventes et les sorties sur une période complète."),
    "INSUFFICIENT_SEASONAL_CYCLES": ("Il manque des cycles de production complets.", "Renseignez les plantations, les récoltes et les flux de chaque cycle clôturé."),
    "NEGATIVE_DISPOSABLE_CASH_FLOW": ("La trésorerie est négative après les dépenses essentielles et la dette.", "Revoyez les charges modulables et les échéances."),
    "NEGATIVE_OPERATING_CASH_FLOW": ("Les décaissements de l’activité dépassent ses encaissements sur la période.", "Vérifiez les charges et les achats de stock, ainsi que les ventes restant à encaisser."),
    "OBSERVED_CASH_SHORTFALL": ("Les flux saisis montrent un déficit sur un historique incomplet.", "Rapprochez et complétez les opérations pour confirmer le déficit."),
    "LOW_LIQUIDITY_RESERVE": ("La réserve couvre peu de dépenses au rythme observé.", "Actualisez la réserve et identifiez les sorties essentielles à couvrir."),
    "LOW_LIQUIDITY": ("Le solde disponible couvre peu de jours de dépenses.", "Comparez le solde disponible aux paiements qui arrivent à échéance."),
    "SEASONAL_LIQUIDITY_GAP": ("Le solde disponible couvre mal les dépenses entre deux récoltes.", "Repérez les charges et échéances à sécuriser avant la prochaine récolte."),
    "UPCOMING_SEASONAL_OBLIGATIONS": ("Les échéances documentées avant la récolte dépassent le solde récent.", "Vérifiez les paiements à effectuer avant la récolte planifiée."),
    "HIGH_DEBT_BURDEN": ("La dette payée absorbe une part élevée de la capacité avant dette.", "Comparez vos échéances à la capacité disponible avant un nouvel engagement."),
    "OVERDUE_OBLIGATIONS": ("Une ou plusieurs échéances apparaissent impayées.", "Vérifiez les échéances et consignez les paiements ou le statut impayé."),
    "LATE_PAYMENT_HISTORY": ("Des retards figurent dans le suivi des échéances.", "Prévoyez des rappels et consignez les dates de paiement effectives."),
    "MISSING_REPAYMENT_HISTORY": ("La ponctualité des remboursements reste inconnue.", "Si vous avez déjà eu des échéances, renseignez leurs dates et leurs résultats."),
    "SEASONAL_INCOME_PATTERN": ("Les revenus sont évalués sur des récoltes documentées.", "Actualisez vos dates de production et de récolte."),
    "STRONG_CASH_FLOW": ("La trésorerie disponible présente une marge favorable.", "Continuez à rapprocher les encaissements et les dépenses payées."),
    "HIGH_REVENUE_CONCENTRATION": ("Une grande part du revenu vient du même client ou de la même source.", "Documentez les ventes par source et évaluez les possibilités de diversification."),
    "CUSTOMER_PAYMENT_DELAY": ("Le délai client déclaré est long au regard du cycle ou du seuil de suivi.", "Suivez les factures à recevoir et leurs dates d’encaissement."),
    "UNVERIFIED_FINANCIAL_DATA": ("Des données sont déclarées, estimées ou fictives.", "Rapprochez les opérations de relevés ou de pièces vérifiables."),
    "INSUFFICIENT_WEIGHTED_COVERAGE": ("Trop peu de critères disposent d’une mesure exploitable.", "Complétez d’abord les indicateurs manquants les plus pondérés."),
    "MISSING_LIQUIDITY_EVIDENCE": ("La couverture de trésorerie ne peut pas être calculée.", "Ajoutez un relevé disponible récent et renseignez les sorties de la période."),
    "STALE_WALLET_SNAPSHOT": ("Le dernier relevé est trop ancien pour évaluer la liquidité.", "Ajoutez un relevé plus récent."),
    "INCOMPLETE_CASH_FLOW_EVIDENCE": ("Les flux couverts ne suffisent pas à mesurer la trésorerie.", "Renseignez les ventes, le stock, les charges et les dépenses essentielles payées."),
    "MISSING_INTER_HARVEST_EXPENSES": ("Les sorties entre récoltes ne permettent pas de mesurer la couverture.", "Renseignez les dépenses et remboursements entre deux récoltes documentées."),
    "MISSING_ACCOUNTING_STATEMENT": ("Le compte d’exploitation de la période est incomplet.", "Fournissez le chiffre d’affaires net, le coût des ventes et les autres charges."),
    "MISSING_SAVINGS_EVIDENCE": ("L’effort d’épargne reste inconnu.", "Renseignez les mouvements d’épargne sur une période de revenu couverte."),
    "MISSING_RESERVE_EVIDENCE": ("La réserve liquide reste inconnue ou son relevé est ancien.", "Ajoutez un relevé indiquant la réserve disponible."),
    "INCOMPLETE_OBLIGATIONS": ("La liste ou les soldes des engagements sont incomplets.", "Confirmez la liste, les soldes et les prochaines échéances."),
    "UNVERIFIED_OBLIGATIONS": ("Des engagements saisis attendent une vérification.", "Rapprochez les soldes et échéances de leurs justificatifs."),
    "UNKNOWN_EXPENSES": ("Des dépenses prévues n’ont pas de montant exploitable.", "Indiquez les montants ou les composantes connues."),
    "MISSING_FINANCING_TERMS": ("Des conditions du financement demandé manquent.", "Fournissez le montant, le coût, les frais, l’assurance et l’échéancier proposés."),
    "FINANCING_AMOUNT_MISMATCH": ("Le montant proposé diffère du besoin déclaré.", "Confirmez le montant et les conditions correspondant à la demande."),
    "PARTNER_DOCUMENT_MISSING": ("Une pièce demandée par le partenaire reste à fournir.", "Joignez la pièce identifiée par votre partenaire."),
    "PARTNER_DOCUMENT_UNVERIFIED": ("Une pièce fournie attend la vérification du partenaire.", "Faites vérifier la pièce identifiée par votre partenaire."),
    "MISSING_COMPARABLE_BUDGET": ("Aucun budget d’exploitation comparable ne couvre la période.", "Indiquez le budget complet des charges d’exploitation sur la même période."),
    "MISSING_RECEIPT_TAGS": ("Les encaissements ne sont pas tous rattachés à un client ou une source.", "Associez des références anonymes aux encaissements."),
}


def finding(code, priority="medium", evidence=None, reference=None):
    reason, action = MESSAGES[code]
    return Finding(code=code, reason=reason, action=action, priority=priority,
                   indicator=evidence.key if evidence else None, evidence=evidence, reference=reference)


def findings(
    indicators: dict[str, Indicator], features: FinancialFeatures, economy: EconomicAssessment, settings: ScoringSettings,
) -> list[Finding]:
    def value(key):
        item = indicators[key]
        return item.value_millimes if item.unit == "millimes" else item.value

    output = []
    cash = value("disposable_cash_flow_millimes")
    if cash is not None and cash < 0:
        output.append(finding("NEGATIVE_DISPOSABLE_CASH_FLOW", "high", indicators["disposable_cash_flow_millimes"]))
    elif cash is None and (value("operating_cash_flow_millimes") or 0) < 0:
        output.append(finding("NEGATIVE_OPERATING_CASH_FLOW", "high", indicators["operating_cash_flow_millimes"]))
    elif cash is None and features.observed_cash:
        observed = features.observed_cash
        partial_key = next((key for key in ("disposable_cash_flow_millimes", "operating_cash_flow_millimes")
                            if (getattr(observed, key) or 0) < 0), None)
        if partial_key:
            partial = indicators[partial_key].model_copy(update={
                "value_millimes": getattr(observed, partial_key),
                "label": "Déficit des opérations saisies", "available": True,
                "explanation": "Sous-total des opérations saisies avant rapprochement des catégories manquantes.",
                "evidence_quality": quality_for(set(indicators[partial_key].provenance)),
            })
            output.append(finding("OBSERVED_CASH_SHORTFALL", "high", partial))
    debt = value("debt_burden")
    debt_paid = value("debt_service_millimes")
    capacity = value("repayment_capacity_millimes")
    if ((debt is not None and debt >= settings.high_debt_burden)
            or (debt_paid is not None and debt_paid > 0 and capacity is not None and capacity <= 0)):
        output.append(finding("HIGH_DEBT_BURDEN", "high", indicators["debt_burden"] if debt is not None
                              else indicators["debt_service_millimes"]))
    delay_threshold = min(settings.customer_delay_warning_days,
                          value("operating_cycle_days") or settings.customer_delay_warning_days)
    for key, code, priority, threshold in (
        ("overdue_obligations", "OVERDUE_OBLIGATIONS", "high", 1),
        ("late_payments", "LATE_PAYMENT_HISTORY", "medium", 1),
        ("revenue_concentration", "HIGH_REVENUE_CONCENTRATION", "medium", settings.high_concentration),
        ("customer_delay_days", "CUSTOMER_PAYMENT_DELAY", "medium", delay_threshold),
    ):
        number = value(key)
        if number is not None and number >= threshold:
            output.append(finding(code, priority, indicators[key]))
    reserve_key = "inter_harvest_reserve" if economy.seasonal else "liquidity_coverage_months"
    reserve_limit = settings.low_seasonal_ratio if economy.seasonal else settings.low_reserve_months
    reserve = value(reserve_key)
    if reserve is not None and reserve < reserve_limit:
        output.append(finding("LOW_LIQUIDITY_RESERVE", "high", indicators[reserve_key]))
    liquidity_key = "inter_harvest_liquidity" if economy.seasonal else "cash_runway_days"
    liquidity_limit = settings.low_seasonal_ratio if economy.seasonal else settings.low_liquidity_days
    liquidity = value(liquidity_key)
    if liquidity is not None and liquidity < liquidity_limit:
        code = "SEASONAL_LIQUIDITY_GAP" if economy.seasonal else "LOW_LIQUIDITY"
        output.append(finding(code, "high", indicators[liquidity_key]))
    if economy.seasonal:
        scheduled = indicators["scheduled_before_harvest_millimes"]
        balance = indicators["latest_available_balance_millimes"]
        if (scheduled.value_millimes is not None and balance.value_millimes is not None and balance.snapshot_on
                and (scheduled.observation_period.start - balance.snapshot_on).days <= settings.maximum_wallet_age_days
                and scheduled.value_millimes > balance.value_millimes):
            output.append(finding("UPCOMING_SEASONAL_OBLIGATIONS", "high", scheduled))
    return output
