from dataclasses import dataclass
from typing import Any, Literal

from fastapi import HTTPException, status

from backend.app.core.config import settings
from backend.app.core.finance_guard import validate_millimes_amount

RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]
RiskAction = Literal["ALLOW", "STEP_UP_OR_REVIEW", "BLOCK"]


@dataclass(frozen=True)
class RiskAssessment:
    score: int
    level: RiskLevel
    action: RiskAction
    reasons: list[str]


def _validate_nonnegative_integer(value: Any, name: str) -> int:
    if type(value) is not int or value < 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{name} doit être un entier strict non négatif",
        )
    return value


def _validate_positive_integer(value: Any, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{name} doit être un entier strictement positif",
        )
    return value


def _ratio_signal_points(numerator: int, denominator: int, signal: str) -> tuple[int, str | None]:
    if numerator > denominator:
        return 60, f"{signal} dépasse le plafond (+60 points)."
    if numerator * 5 >= denominator * 4:
        return 25, f"{signal} atteint au moins 80 % du plafond (+25 points)."
    if numerator * 2 >= denominator:
        return 10, f"{signal} atteint au moins 50 % du plafond (+10 points)."
    return 0, None


def assess_transaction_risk(
    amount_millimes: int,
    daily_spent_millimes: int,
    recent_transaction_count: int,
    *,
    is_new_beneficiary: bool = False,
    has_unusual_context: bool = False,
) -> RiskAssessment:
    amount = validate_millimes_amount(amount_millimes)
    daily_spent = _validate_nonnegative_integer(
        daily_spent_millimes,
        "Le cumul journalier dépensé",
    )
    recent_count = _validate_nonnegative_integer(
        recent_transaction_count,
        "Le nombre d'opérations récentes",
    )
    if type(is_new_beneficiary) is not bool:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="L'indicateur de nouveau bénéficiaire doit être booléen",
        )
    if type(has_unusual_context) is not bool:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="L'indicateur de contexte inhabituel doit être booléen",
        )

    tx_limit = _validate_positive_integer(
        settings.DEFAULT_TX_LIMIT_MILLIMES,
        "Le plafond par transaction",
    )
    daily_limit = _validate_positive_integer(
        settings.DEFAULT_DAILY_LIMIT_MILLIMES,
        "Le plafond journalier",
    )

    score = 0
    reasons: list[str] = []

    tx_points, tx_reason = _ratio_signal_points(
        amount,
        tx_limit,
        "Le montant par rapport au plafond par transaction",
    )
    score += tx_points
    if tx_reason:
        reasons.append(tx_reason)

    daily_points, daily_reason = _ratio_signal_points(
        daily_spent + amount,
        daily_limit,
        "Le cumul journalier prévisionnel par rapport au plafond journalier",
    )
    score += daily_points
    if daily_reason:
        reasons.append(daily_reason)

    if recent_count >= 10:
        score += 35
        reasons.append(f"Rafale détectée : {recent_count} opérations récentes (+35 points).")
    elif recent_count >= 5:
        score += 20
        reasons.append(f"Activité élevée : {recent_count} opérations récentes (+20 points).")

    if is_new_beneficiary:
        score += 15
        reasons.append("Nouveau bénéficiaire (+15 points).")
    if has_unusual_context:
        score += 15
        reasons.append("Contexte inhabituel signalé (+15 points).")

    score = min(score, 100)
    if score >= 60:
        level: RiskLevel = "HIGH"
        action: RiskAction = "BLOCK"
    elif score >= 25:
        level = "MEDIUM"
        action = "STEP_UP_OR_REVIEW"
    else:
        level = "LOW"
        action = "ALLOW"

    if not reasons:
        reasons.append("Aucun signal de risque significatif détecté.")

    return RiskAssessment(
        score=score,
        level=level,
        action=action,
        reasons=reasons,
    )
