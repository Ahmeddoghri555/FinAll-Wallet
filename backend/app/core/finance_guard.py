from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from backend.app.core.config import settings
from backend.app.core.security import parse_strict_uuid4


def _validate_integer(value: Any, name: str, *, minimum: int) -> int:
    if type(value) is not int or value < minimum:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{name} doit être un entier supérieur ou égal à {minimum}",
        )
    return value


def validate_millimes_amount(amount: Any) -> int:
    if type(amount) is not int or amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Le montant en millimes doit être un entier strictement positif",
        )
    return amount


def enforce_per_transaction_limit(
    amount_millimes: int,
    tx_limit: int = settings.DEFAULT_TX_LIMIT_MILLIMES,
) -> None:
    amount = validate_millimes_amount(amount_millimes)
    limit = _validate_integer(tx_limit, "Le plafond par transaction", minimum=1)
    if amount > limit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Le montant dépasse le plafond par transaction",
        )


def enforce_daily_limit(
    amount_millimes: int,
    daily_spent_millimes: int,
    daily_limit: int = settings.DEFAULT_DAILY_LIMIT_MILLIMES,
) -> None:
    amount = validate_millimes_amount(amount_millimes)
    daily_spent = _validate_integer(
        daily_spent_millimes,
        "Le cumul journalier dépensé",
        minimum=0,
    )
    limit = _validate_integer(daily_limit, "Le plafond journalier", minimum=1)
    if daily_spent + amount > limit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Cette opération dépasserait le plafond journalier",
        )


def enforce_transaction_limits(
    amount_millimes: int,
    daily_spent_millimes: int,
    tx_limit: int = settings.DEFAULT_TX_LIMIT_MILLIMES,
    daily_limit: int = settings.DEFAULT_DAILY_LIMIT_MILLIMES,
) -> None:
    enforce_per_transaction_limit(amount_millimes, tx_limit)
    enforce_daily_limit(amount_millimes, daily_spent_millimes, daily_limit)


def assert_wallet_ownership(
    owner_id: UUID,
    actor_id: UUID,
    actor_roles: set[str] | None = None,
) -> None:
    owner_uuid = parse_strict_uuid4(owner_id)
    actor_uuid = parse_strict_uuid4(actor_id)
    if owner_uuid == actor_uuid:
        return
    if actor_roles and any(
        isinstance(role, str) and role.strip().upper() == "ADMIN"
        for role in actor_roles
    ):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Accès refusé à ce portefeuille",
    )
