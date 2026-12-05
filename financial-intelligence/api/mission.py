"""Opt-in loopback diagnostics for the fictional demo."""
import json
import os
from collections import deque
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from time import perf_counter
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse


router = APIRouter(include_in_schema=False)
_events = deque(maxlen=160)
_lock = RLock()
REPORTS = Path(__file__).resolve().parent.parent / "outputs" / "creative_intelligence" / "reports"
V2_REPORTS = REPORTS.parent.parent / "intelligence_upgrade_v2" / "reports"
V4_REPORTS = REPORTS.parent.parent / "v4_experience" / "reports"
V5_REPORTS = REPORTS.parent.parent / "v5_tunisian_intelligence" / "reports"


def enabled() -> bool:
    return os.environ.get("JISRA_MISSION_CONTROL") == "1"


def require_local(request: Request) -> None:
    if not enabled() or request.client is None or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(404)


@contextmanager
def trace(tool, *, event_id=None, provider=None):
    started = perf_counter()
    values = {"status": "PASS", "verification": "NOT EXECUTED"}
    try:
        yield values
    except Exception as error:
        values["status"] = "FAIL"
        values["error"] = getattr(error, "code", type(error).__name__)
        raise
    finally:
        if enabled():
            record = {
                "id": str(uuid4()), "tool": tool, "event_id": str(event_id) if event_id else None,
                "provider": provider, "duration_ms": round((perf_counter() - started) * 1000, 2),
                "at": datetime.now(UTC).isoformat(), **values,
            }
            with _lock:
                _events.appendleft(record)


def _report(name: str, previous: str | None = None, *, directory: Path = V2_REPORTS):
    try:
        target = directory / name
        if not target.exists() and previous is not None:
            target = REPORTS / previous
        return json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "NOT EXECUTED"}


@router.get("/mission-control")
def mission_page(request: Request):
    require_local(request)
    return FileResponse(Path(__file__).with_name("mission.html"), headers={"Cache-Control": "no-store"})


@router.get("/mission-control/activity")
def mission_activity(request: Request):
    require_local(request)
    with _lock:
        events = list(_events)
    return {
        "system": {"backend": "PASS", "wallet": "in_memory_fictional", "financial_engine": "available",
                   "provider_configuration": "enabled" if os.environ.get("JISRA_OLLAMA_MODEL") else "disabled",
                   "retrieval": "NOT EXECUTED"},
        "tools": ["workspace.create", "workspace.update", "wallet.event", "wallet.confirm", "declared.estimate",
                  "cash.forecast", "financial.twin", "financial.passport", "assistant.explain"],
        "events": events,
        "quality_assurance": _report("FUNCTIONAL_TEST_RESULTS.json", "FUNCTIONAL_TEST_RESULTS.json"),
        "model_evaluation": _report("MODEL_EVALUATION_RESULTS.json", "MODEL_EVALUATION_REPORT.json"),
        "backend_regression": _report("BACKEND_REGRESSION_RESULTS.json", directory=V4_REPORTS),
        "v5_regression": _report("REGRESSION_TEST_RESULTS.json", directory=V5_REPORTS),
        "v5_evaluation": _report("ABLATION_RESULTS.json", directory=V5_REPORTS),
    }


@router.get("/mission-control/providers")
def available_models(request: Request):
    import httpx
    from api.living import APPROVED_LOCAL_MODELS

    require_local(request)
    try:
        with httpx.Client(timeout=2, trust_env=False) as client:
            response = client.get("http://127.0.0.1:11434/api/tags")
            response.raise_for_status()
            tags = response.json()["models"]
        models = [{"name": item["name"], "bytes": item.get("size"), "digest": item.get("digest"),
                   "eligible": item["name"] in APPROVED_LOCAL_MODELS}
                  for item in tags]
        return {"status": "available", "models": models, "active": os.environ.get("JISRA_OLLAMA_MODEL")}
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        return {"status": "unavailable", "models": [], "active": None}


@router.post("/mission-control/evaluate/{identifier}")
def evaluate_model(identifier: str, request: Request, payload: dict):
    from uuid import UUID
    from api.living import APPROVED_LOCAL_MODELS, route_provider, store
    from scoring.assistant import Assistant, Question

    require_local(request)
    model = payload.get("model")
    text = payload.get("text")
    if (payload.get("fictional") is not True or not isinstance(model, str) or model not in APPROVED_LOCAL_MODELS
            or not isinstance(text, str) or not 1 <= len(text.strip()) <= 400):
        raise HTTPException(422, "Choisissez un modèle local autorisé et une question fictive.")
    try:
        workspace = store.read(UUID(identifier))
    except ValueError:
        raise HTTPException(404) from None
    question = Question(text=text)
    local = Assistant().respond(workspace, question)
    started = perf_counter()
    telemetry = {}
    try:
        candidate = route_provider(question.text, model, telemetry=telemetry)
        status = "PASS"
    except Exception as error:
        candidate, status = None, type(error).__name__
    hybrid = Assistant().respond(workspace, question, routed=candidate, attempted=True)
    def present(answer):
        return {
            "intents": answer.intents, "entity_types": [item.kind for item in answer.understanding.entities],
            "tools": [item.tool for item in answer.tools], "answer": answer.answer,
            "verification": answer.verification, "source": answer.source,
        }
    return {"model": model, "model_intent": candidate, "provider_validation": status,
            "latency_ms": round((perf_counter() - started) * 1000, 2),
            "deterministic": present(local), "hybrid": present(hybrid), "provider_metrics": telemetry}
