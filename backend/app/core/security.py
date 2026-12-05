from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext

from backend.app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)
_RESERVED_CLAIMS = {"sub", "type", "iat", "exp"}


def parse_strict_uuid4(raw_value: str | UUID) -> UUID:
    try:
        parsed = raw_value if isinstance(raw_value, UUID) else UUID(str(raw_value))
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiant utilisateur invalide",
        )
    if parsed.version != 4:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="UUID v4 requis",
        )
    return parsed


def hash_password(plain_password: str) -> str:
    return pwd_context.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(subject_id: UUID, extra_claims: dict[str, Any] | None = None) -> str:
    user_uuid = parse_strict_uuid4(subject_id)
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.JWT_ACCESS_EXPIRE_MINUTES)
    payload: dict[str, Any] = {}
    if extra_claims:
        for key, value in extra_claims.items():
            if key not in _RESERVED_CLAIMS:
                payload[key] = value
    payload.update(
        {
            "sub": str(user_uuid),
            "type": "access",
            "iat": int(now.timestamp()),
            "exp": int(expire.timestamp()),
        }
    )
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS256")


def create_refresh_token(subject_id: UUID) -> str:
    user_uuid = parse_strict_uuid4(subject_id)
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=settings.JWT_REFRESH_EXPIRE_DAYS)
    payload: dict[str, Any] = {
        "sub": str(user_uuid),
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS256")


def decode_token(token: str, expected_type: str = "access") -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expiré",
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token invalide",
        )

    if payload.get("type") != expected_type or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Type de token invalide",
        )

    parse_strict_uuid4(str(payload["sub"]))
    return payload


def get_current_auth_payload(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentification requise",
        )
    return decode_token(credentials.credentials, expected_type="access")


def get_current_user_id(
    payload: dict[str, Any] = Depends(get_current_auth_payload),
) -> UUID:
    return parse_strict_uuid4(str(payload["sub"]))


def require_roles(*allowed_roles: str):
    normalized_allowed = {role.strip().upper() for role in allowed_roles if role.strip()}

    def _role_guard(payload: dict[str, Any] = Depends(get_current_auth_payload)) -> dict[str, Any]:
        raw_role = payload.get("role")
        raw_roles = payload.get("roles")
        user_roles: set[str] = set()

        if isinstance(raw_role, str) and raw_role.strip():
            user_roles.add(raw_role.strip().upper())
        if isinstance(raw_roles, list):
            for item in raw_roles:
                if isinstance(item, str) and item.strip():
                    user_roles.add(item.strip().upper())

        if not user_roles.intersection(normalized_allowed):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Accès refusé pour ce rôle",
            )
        return payload

    return _role_guard
