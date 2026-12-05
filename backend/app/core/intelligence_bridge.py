import importlib
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

from fastapi import HTTPException, status

from backend.app.core.finance_guard import validate_millimes_amount
from backend.app.core.risk_engine import RiskAssessment, assess_transaction_risk


@dataclass(frozen=True)
class FinancialOperationEvaluation:
    risk_assessment: RiskAssessment
    intelligence_assessment: Any | None


def _ensure_financial_intelligence_path() -> Path:
    project_path = Path(__file__).resolve().parents[3] / "financial-intelligence"
    if not project_path.is_dir():
        raise ImportError(f"Projet financial-intelligence introuvable : {project_path}")
    path_entry = str(project_path)
    if path_entry not in sys.path:
        sys.path.insert(0, path_entry)
    return project_path


def _load_intelligence_module(module_name: str) -> ModuleType:
    _ensure_financial_intelligence_path()
    return importlib.import_module(module_name)


def evaluate_financial_operation_with_guard(
    amount_millimes: Any,
    daily_spent_millimes: int,
    recent_transaction_count: int,
    *,
    is_new_beneficiary: bool = False,
    has_unusual_context: bool = False,
    financial_profile: Any | None = None,
    assessment_context: Any | None = None,
    financial_history: Any | None = None,
    financing_terms: Any | None = None,
    partner_documents: list[Any] | None = None,
    include_counterfactuals: bool = True,
) -> FinancialOperationEvaluation:
    amount = validate_millimes_amount(amount_millimes)
    risk_assessment = assess_transaction_risk(
        amount,
        daily_spent_millimes,
        recent_transaction_count,
        is_new_beneficiary=is_new_beneficiary,
        has_unusual_context=has_unusual_context,
    )

    if financial_profile is None and assessment_context is None:
        return FinancialOperationEvaluation(risk_assessment, None)
    if financial_profile is None or assessment_context is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="financial_profile et assessment_context doivent être fournis ensemble",
        )

    schemas = _load_intelligence_module("scoring.schemas")
    service = _load_intelligence_module("scoring.service")
    request = service.AssessmentRequest(
        profile=schemas.FinancialProfile.model_validate(financial_profile),
        history=schemas.FinancialHistory.model_validate(
            {} if financial_history is None else financial_history
        ),
        context=schemas.AssessmentContext.model_validate(assessment_context),
        financing_terms=financing_terms,
        partner_documents=partner_documents or [],
    )
    intelligence_assessment = service.assess_intelligence(
        request,
        include_counterfactuals=include_counterfactuals,
    )
    return FinancialOperationEvaluation(risk_assessment, intelligence_assessment)
