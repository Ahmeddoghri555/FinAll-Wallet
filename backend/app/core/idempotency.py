import hashlib
import json
import re
import threading
from dataclasses import dataclass
from typing import Any, Callable
from uuid import UUID

from fastapi import HTTPException, status

from backend.app.core.security import parse_strict_uuid4

_IDEMPOTENCY_KEY_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,128}", re.ASCII)
_MISSING_RESPONSE = object()


@dataclass
class _IdempotencyRecord:
    payload_hash: str
    condition: threading.Condition
    in_progress: bool = True
    response: Any = _MISSING_RESPONSE


class IdempotencyManager:
    """Thread-safe in-memory idempotency store, replaceable by a persistent backend."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._records: dict[tuple[UUID, str, str], _IdempotencyRecord] = {}

    @staticmethod
    def _validate_key(idempotency_key: str) -> str:
        if (
            not isinstance(idempotency_key, str)
            or _IDEMPOTENCY_KEY_PATTERN.fullmatch(idempotency_key) is None
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Idempotency-Key invalide",
            )
        return idempotency_key

    @staticmethod
    def _hash_payload(payload: Any) -> str:
        canonical_payload = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        return hashlib.sha256(canonical_payload).hexdigest()

    def execute(
        self,
        actor_id: UUID,
        endpoint: str,
        idempotency_key: str,
        payload: Any,
        operation: Callable[[], Any],
    ) -> tuple[Any, bool]:
        """Run an operation once per key and return its response and replay flag."""
        actor_uuid = parse_strict_uuid4(actor_id)
        key = self._validate_key(idempotency_key)
        if not isinstance(endpoint, str) or not endpoint.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Endpoint invalide pour l'idempotence",
            )

        payload_hash = self._hash_payload(payload)
        record_key = (actor_uuid, endpoint, key)

        with self._lock:
            while True:
                record = self._records.get(record_key)
                if record is None:
                    record = _IdempotencyRecord(
                        payload_hash=payload_hash,
                        condition=threading.Condition(self._lock),
                    )
                    self._records[record_key] = record
                    break
                if record.payload_hash != payload_hash:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Conflit de clé d'idempotence",
                    )
                if not record.in_progress:
                    return record.response, True
                record.condition.wait()

        try:
            response = operation()
        except BaseException:
            with self._lock:
                if self._records.get(record_key) is record:
                    del self._records[record_key]
                record.in_progress = False
                record.condition.notify_all()
            raise

        with self._lock:
            record.response = response
            record.in_progress = False
            record.condition.notify_all()
        return response, False
