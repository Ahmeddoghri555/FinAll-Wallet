import asyncio
from uuid import uuid4

import httpx

from api.main import app
from scoring.service import AssessmentSection, IntelligenceAssessment, ScoreExplanations


def api(method, path, payload=None):
    async def send():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(method, path, json=payload)

    return asyncio.run(send())


def test_draft_adapts_questions_for_sector_and_previous_answers():
    path = "/api/v1/scoring/onboarding/questionnaire"
    profile = {"provenance": "fictional", "business": {"segment": "IRREGULAR_INCOME", "sector": "pastry"}}
    initial = api("POST", path, profile)
    assert initial.status_code == 200
    questions = {entry["field"] for entry in initial.json()["questions"]}
    assert "sector_details.made_to_order" in questions
    assert "business.financing_need_millimes" not in questions
    profile["business"] |= {"requires_financing": True, "tracks_inventory": True, "income_frequency": "seasonal"}
    adaptive = api("POST", path, profile).json()
    assert {"business.financing_need_millimes", "sector_details.inventory_restock_days"} <= {
        entry["field"] for entry in adaptive["questions"]
    }
    assert "economic_cycles" in adaptive["sections"]

    profile["business"] = {"segment": "AGRICULTURE", "sector": "specialty_mushrooms"}
    custom = api("POST", path, profile).json()
    assert "sector_details.crop_or_production" in {entry["field"] for entry in custom["questions"]}
    assert "economic_cycles" in custom["sections"]
    sectors = api("GET", "/api/v1/scoring/onboarding/sectors?segment=AGRICULTURE").json()
    assert {entry["segment"] for entry in sectors} == {"AGRICULTURE"}


def test_arbitrary_profile_flow_from_onboarding_to_validated_assessment():
    profile = {
        "provenance": "fictional",
        "entrepreneur": {"display_name": "Fictional identity A"},
        "business": {
            "segment": "IRREGULAR_INCOME", "activity": "Solar dryer repair", "sector": "Machine repair in villages",
            "income_sources": [{"label": "Invoice", "provenance": "declared", "frequency": "irregular"}],
        },
        "costs": [{"label": "Parts", "category": "Repair parts", "purpose": "business_operating",
                   "behavior": "variable", "provenance": "declared", "amount_millimes": 345}],
        "obligations": [{"label": "Equipment", "category": "Workshop", "provenance": "declared"}],
        "goals": [{"label": "Next workshop", "category": "Investment", "target_millimes": 4000, "provenance": "declared"}],
    }
    assert api("POST", "/api/v1/scoring/onboarding/questionnaire", profile).status_code == 200
    period = {"start": "2026-03-01", "end": "2026-03-31"}
    draft = {"profile": profile, "history": {}, "context": {"observation_period": period, "as_of": "2026-03-31"}}
    path = "/api/v1/scoring/assessments"
    assert api("POST", path, draft).json()["features"]["status"] == "insufficient_data"
    receipt = {"id": str(uuid4()), "kind": "business_receipt", "amount_millimes": 3101, "occurred_on": "2026-03-02",
               "provenance": "fictional"}
    expense = {**receipt, "id": str(uuid4()), "kind": "operating_expense", "amount_millimes": 1444}
    draft["history"] = {
        "transactions": [receipt, expense, receipt],
        "coverage": [{"period": period, "provenance": "fictional", "streams": ["revenue", "operating_cash"]}],
    }
    recorded = api("POST", path, draft)
    assert recorded.status_code == 200
    assert recorded.json()["engine_version"] and recorded.json()["calculated_at"]
    features = recorded.json()["features"]
    assert features["cash"]["business_revenue_millimes"] == 3101
    assert features["cash"]["operating_cash_flow_millimes"] == 1657
    assert features["cash"]["disposable_cash_flow_millimes"] is None
    assert features["confirmed_transaction_count"] == 2
    assert features["planned_costs"][0]["known_subtotal_millimes"] == 345
    draft["profile"]["entrepreneur"]["display_name"] = "Fictional identity B"
    assert api("POST", path, draft).json()["features"] == features

    draft["history"]["transactions"][-1] = receipt | {"amount_millimes": 400}
    assert api("POST", path, draft).status_code == 422
    draft["history"]["transactions"] = [receipt | {"amount_millimes": "3101"}]
    assert api("POST", path, draft).status_code == 422


def test_demo_assets_examples_and_openapi_are_served():
    page = api("GET", "/")
    assert page.status_code == 200
    assert "Démonstration locale" in page.text
    assert "/assets/demo.js" in page.text
    assert api("GET", "/assets/demo.js").status_code == 200
    samples = api("GET", "/demo/fictional-profiles").json()
    assert len(samples) == 11
    assert all(item["data"]["profile"]["provenance"] == "fictional" for item in samples)
    assert "/api/v1/scoring/assessments" in api("GET", "/openapi.json").json()["paths"]


def test_phase_b_api_combined_and_focused_routes_return_the_same_financial_data():
    prefix = "/api/v1/scoring"
    fixture = api("GET", "/demo/fictional-profiles").json()[0]["data"]
    full = api("POST", f"{prefix}/intelligence", fixture)
    assert full.status_code == 200
    decoded = IntelligenceAssessment.model_validate(full.json())
    assert decoded.credit.score is not None
    assert decoded.features.model_dump(mode="json") == api("POST", f"{prefix}/assessments", fixture).json()["features"]
    for route, field in (
        ("financial-dna", "financial_dna"), ("credit-score", "credit"),
        ("financial-health", "financial_health"), ("credit-readiness", "credit_readiness"),
    ):
        response = api("POST", f"{prefix}/{route}", fixture)
        assert response.status_code == 200
        section = response.json()
        assert section["assessment"]["engine_version"] == "0.2.0"
        assert section["result"] == full.json()[field]
    explanations = api("POST", f"{prefix}/score-explanations", fixture)
    result = AssessmentSection[ScoreExplanations].model_validate(explanations.json())
    assert result.result.credit == decoded.credit
    assert result.result.counterfactuals == decoded.explanations.counterfactuals


def test_phase_b_api_validates_amounts_and_accepts_every_demo_profile():
    prefix = "/api/v1/scoring"
    for example in api("GET", "/demo/fictional-profiles").json():
        response = api("POST", f"{prefix}/intelligence", example["data"])
        assert response.status_code == 200, example["key"]
        result = response.json()
        assert len(result["financial_dna"]) == 6
        assert (result["credit"]["score"] is None) == (example["key"] == "new")
    example["data"]["history"]["transactions"][0]["amount_millimes"] = 7.5
    assert api("POST", f"{prefix}/financial-dna", example["data"]).status_code == 422
    page = api("GET", "/")
    assert 'id="intelligence-results"' in page.text
    assert "/api/v1/scoring/intelligence" in api("GET", "/assets/demo.js").text
