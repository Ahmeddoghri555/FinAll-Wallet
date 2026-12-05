from uuid import UUID, uuid1, uuid4

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_current_user_id,
    hash_password,
    parse_strict_uuid4,
    require_roles,
    verify_password,
)


def test_password_hash_and_verify():
    hashed = hash_password("SecretPass123!")
    assert hashed != "SecretPass123!"
    assert verify_password("SecretPass123!", hashed) is True
    assert verify_password("WrongPass", hashed) is False


def test_strict_uuid4_validation():
    valid = uuid4()
    assert parse_strict_uuid4(str(valid)) == valid

    with pytest.raises(HTTPException) as exc_v1:
        parse_strict_uuid4(uuid1())
    assert exc_v1.value.status_code == 401


def test_jwt_access_refresh_and_rbac_guard():
    sub = uuid4()
    token = create_access_token(sub, extra_claims={"role": "CLIENT", "sub": str(uuid4())})
    payload = decode_token(token, expected_type="access")
    assert UUID(payload["sub"]) == sub
    assert payload["role"] == "CLIENT"

    refresh = create_refresh_token(sub)
    with pytest.raises(HTTPException) as exc_wrong_type:
        decode_token(refresh, expected_type="access")
    assert exc_wrong_type.value.status_code == 401

    mini_app = FastAPI()

    @mini_app.get("/me")
    def me(user_id: UUID = Depends(get_current_user_id)):
        return {"user_id": str(user_id)}

    @mini_app.get("/admin-only", dependencies=[Depends(require_roles("ADMIN"))])
    def admin_only():
        return {"ok": True}

    client = TestClient(mini_app)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/me", headers=headers).status_code == 200
    assert client.get("/admin-only", headers=headers).status_code == 403
