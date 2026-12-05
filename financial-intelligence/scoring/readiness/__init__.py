from datetime import date
from typing import Literal

from scoring.config import ScoringSettings
from scoring.explainability import Finding, finding
from scoring.features import FinancialFeatures
from scoring.features.indicators import Indicator, STRONG
from scoring.schemas import Contract, FinancialProfile, FinancingTerms, HistoryStream, PartnerDocument, Provenance
from scoring.strategies import EconomicAssessment, credit_history_ready


class Readiness(Contract):
    status: Literal["insufficient_data", "needs_evidence", "ready_for_review"]
    explanation: str
    affordability_status: Literal["not_requested", "terms_incomplete", "requires_affordability_assessment"]
    financing_requested: bool
    missing_financing_fields: list[str]
    partner_documents: list[PartnerDocument]
    missing_information: list[Finding]
    risk_flags: list[Finding]


def assess_readiness(
    profile: FinancialProfile, features: FinancialFeatures, economy: EconomicAssessment, indicators: dict[str, Indicator],
    terms: FinancingTerms | None, documents: list[PartnerDocument], risk_flags: list[Finding], settings: ScoringSettings,
    as_of: date,
) -> Readiness:
    needs = []
    history_ready = credit_history_ready(features, economy, settings)
    if not history_ready:
        code = "INSUFFICIENT_SEASONAL_CYCLES" if economy.seasonal else "INSUFFICIENT_HISTORY"
        needs.append(finding(code, "high", indicators["seasonal_cycles" if economy.seasonal else "history_days"]))
    if not all(features.coverage[stream].complete for stream in (
        HistoryStream.REVENUE, HistoryStream.OPERATING_CASH, HistoryStream.PERSONAL_ESSENTIALS, HistoryStream.DEBT_SERVICE,
    )):
        needs.append(finding("INCOMPLETE_CASH_FLOW_EVIDENCE", "high", indicators["disposable_cash_flow_millimes"]))
    if any(cost.known_amount_millimes() is None for cost in profile.costs):
        needs.append(finding("UNKNOWN_EXPENSES"))
    reserve = indicators["reserve_millimes"]
    if not reserve.available or (as_of - reserve.snapshot_on).days > settings.maximum_wallet_age_days:
        needs.append(finding("MISSING_RESERVE_EVIDENCE", "medium", reserve))
    liquidity = indicators["inter_harvest_liquidity" if economy.seasonal else "cash_runway_days"]
    if not liquidity.available:
        needs.append(finding(liquidity.missing, "high", liquidity))
    obligations = indicators["outstanding_obligations_millimes"]
    if not obligations.available or any(item.outstanding_millimes and not item.next_due_on for item in profile.obligations):
        needs.append(finding("INCOMPLETE_OBLIGATIONS", "high", obligations))
    if any(item.provenance != Provenance.VERIFIED for item in profile.obligations):
        needs.append(finding("UNVERIFIED_OBLIGATIONS", "medium", obligations))
    if any(item.available and item.evidence_quality not in STRONG for item in (
        indicators["business_revenue_millimes"], indicators["operating_expenses_millimes"],
        indicators["disposable_cash_flow_millimes"], liquidity, reserve, obligations,
    )):
        needs.append(finding("UNVERIFIED_FINANCIAL_DATA"))
    for document in documents:
        if document.status != "verified":
            code = "PARTNER_DOCUMENT_MISSING" if document.status == "missing" else "PARTNER_DOCUMENT_UNVERIFIED"
            needs.append(finding(code, "high", reference=document.code))
    request_amount = profile.business.financing_need_millimes
    requested = profile.business.requires_financing is True or bool(request_amount) or terms is not None
    missing_terms = []
    mismatch = False
    if requested:
        missing_terms = [
            item for item in ("principal_millimes", "financing_cost_millimes", "fees_millimes", "insurance_millimes")
            if terms is None or getattr(terms, item) is None
        ]
        if terms is None or not terms.installments:
            missing_terms.append("installments")
        if missing_terms:
            needs.append(finding("MISSING_FINANCING_TERMS", "high"))
        mismatch = bool(terms and terms.principal_millimes and request_amount is not None
                        and terms.principal_millimes != request_amount)
        if mismatch:
            needs.append(finding("FINANCING_AMOUNT_MISMATCH", "high"))
    affordability = "not_requested"
    if requested:
        affordability = "terms_incomplete" if missing_terms or mismatch else "requires_affordability_assessment"
    priority = {"high": 0, "medium": 1, "low": 2}
    return Readiness(
        status="insufficient_data" if not history_ready else "needs_evidence" if needs else "ready_for_review",
        explanation="Le dossier est évalué sur la couverture des données, les engagements et les justificatifs indiqués.",
        affordability_status=affordability, financing_requested=requested, missing_financing_fields=missing_terms,
        partner_documents=documents, missing_information=sorted(needs, key=lambda item: priority[item.priority]),
        risk_flags=risk_flags,
    )
