from uuid import uuid4

import httpx
import pytest

from scoring.assistant import Question
from scoring.local_ai import Inference, InferenceBudget, InferenceFailure, OllamaProvider, Usage
from scoring.transactions import prepare_transactions
from test_api import api
from test_v2 import DATE, ROOT, create, make_input, receive


def apply(path, version, event):
    return api("POST", f"{path}/events", {"expected_version": version, "event": event})


def proposal(path, receipt):
    return api("POST", path + "/proposals/" + receipt["proposal"]["id"] + "/confirm", {
        "expected_version": receipt["workspace"]["version"], "confirmed": True,
    }).json()


def as_event(draft, status, **fields):
    return {"id": draft["id"], "kind": draft["kind"], "amount_millimes": int(draft["amount_millimes"]),
            "occurred_on": draft["occurred_on"], "label": draft["category"], "status": status, **fields}


def test_artisan_preview_confirm_and_guidance_keep_amounts_and_replays_exact():
    inputs = make_input()
    inputs["dossier"]["profile"]["business"]["activity"] = "Tissage de cordons de cerf-volant"
    profile = api("POST", ROOT + "/onboarding-preview", {"text": "Ena na3mel cordons de cerf-volant fel dar."}).json()
    assert profile["suggested_sector"] is None and profile["workplace"] == "home"
    path, first = create(inputs)
    text = "Lyom b3et 8 commandes b 35 DT l wa7da w chrit matière première b 90 DT."
    preview = api("POST", path + "/transaction-preview", {"text": text}).json()
    receipt, cost = preview["operations"]
    assert preview["confirmation_required"] and preview["state_version"] == first["version"]
    assert (receipt["amount_millimes"], receipt["payment"], receipt["amount_basis"]) == ("280000", "uncertain", "quantity_times_price")
    assert (cost["category"], cost["amount_millimes"], cost["payment"]) == ("Matières premières", "90000", "uncertain")
    assert api("GET", path).json() == first

    event = as_event(receipt, "confirmed")
    received = apply(path, first["version"], event).json()
    assert received["proposal"]["eligible_millimes"] == "280000"
    replay = apply(path, first["version"], event).json()
    assert replay["replay"] and replay["workspace"]["version"] == received["workspace"]["version"]
    arranged = proposal(path, received)
    assert arranged["wallet"]["total_liquid_millimes"] == "880000"
    spent = apply(path, arranged["version"], as_event(cost, "confirmed")).json()["workspace"]
    assert spent["wallet"]["total_liquid_millimes"] == "790000"
    daily = api("GET", path + "/brief?locale=ar").json()
    assert daily["state_version"] == spent["version"]
    assert daily["recent_receipts"][0]["amount_millimes"] == "280000"
    assert daily["recent_payments"][0]["amount_millimes"] == "90000"
    assert daily["main_goal"] == "Machine de coupe"
    assert any("قارن" in item["title"] for item in daily["opportunities"])


def test_pending_entry_can_resolve_unknown_opening_balance_to_an_explicit_zero():
    inputs = make_input()
    inputs["opening_spendable_millimes"] = None
    inputs["opening_reserve_millimes"] = 0
    path, first = create(inputs)
    event = {"id": str(uuid4()), "kind": "business_receipt", "amount_millimes": 11000, "occurred_on": DATE, "status": "pending"}
    pending = apply(path, first["version"], event).json()
    assert pending["movement"] is None and pending["workspace"]["wallet"]["total_liquid_millimes"] is None
    settled = {**event, "status": "confirmed"}
    denied = apply(path, pending["workspace"]["version"], settled)
    assert denied.status_code == 409 and denied.json()["code"] == "OPENING_BALANCE_REQUIRED"
    resolved = api("PUT", path, {**inputs, "opening_spendable_millimes": 0, "expected_version": pending["workspace"]["version"]})
    assert resolved.status_code == 200
    assert resolved.json()["wallet"]["spendable_millimes"] == "0"
    confirmed = apply(path, resolved.json()["version"], settled).json()
    assert confirmed["workspace"]["wallet"]["total_liquid_millimes"] == "11000"
    assert confirmed["proposal"] and apply(path, first["version"], settled).json()["replay"]


def test_merchant_settles_funded_supplier_and_gets_recurrence_and_investment_options():
    inputs = make_input(sector="retail")
    profile = inputs["dossier"]["profile"]
    profile["business"]["activity"] = "Épicerie mobile du quartier"
    profile["obligations"] = [{"label": "Fournisseur du mois", "category": "fournisseur", "provenance": "declared",
                               "frequency": "one_off", "installment_millimes": 65000, "outstanding_millimes": 65000,
                               "next_due_on": "2026-02-02"}]
    inputs["dossier"]["history"]["transactions"] = [
        {"label": "Collecte caisse", "kind": "operating_expense", "occurred_on": day,
         "amount_millimes": amount, "provenance": "fictional"}
        for day, amount in zip(["2026-01-03", "2026-01-10", "2026-01-17"], [30000, 30000, 39000])
    ]
    path, first = create(inputs)
    daily = api("GET", path + "/brief").json()
    assert daily["recurring_expenses"][0]["increase_millimes"] == "9000"
    assert daily["opportunities"][0]["amount_millimes"] == "65000"
    received, _ = receive(path, first, 100000)
    arranged = proposal(path, received)
    obligation = next(row for row in arranged["wallet"]["upcoming"] if row["kind"] == "obligation")
    assert obligation["funded_millimes"] == "65000"
    candidate = api("POST", path + "/transaction-preview", {"text": "Lyom khallast échéance fournisseur 65 DT."}).json()["operations"][0]
    assert candidate["kind"] == "debt_repayment"
    event = as_event(candidate, "confirmed", settlement={"envelope_key": obligation["key"]})
    settled = apply(path, arranged["version"], event).json()
    assert settled["movement"]["envelope_delta_millimes"] == "-65000"
    assert settled["workspace"]["wallet"]["spendable_millimes"] == arranged["wallet"]["spendable_millimes"]
    assert api("GET", path + "/brief").json()["priority_warning"] is None
    before = api("GET", path).json()
    result = api("POST", path + "/twin", {"goal_id": before["goal_ids"][0], "lower_cost_millimes": 350000,
                                         "delayed_months": 2, "protected_reserve_millimes": 100000}).json()
    assert {item["code"] for item in result["options"]} >= {"lower_cost", "delayed_investment"}
    assert api("GET", path).json() == before


def test_farmer_pending_harvest_then_seasonal_allocation_and_isolated_harvest_loss():
    inputs = make_input(sector="agriculture", segment="AGRICULTURE")
    farm = inputs["dossier"]["profile"]["business"]
    farm["activity"] = "Production d’herbes aromatiques à Testour"
    cycle, source = str(uuid4()), str(uuid4())
    farm["economic_cycles"] = [{"id": cycle, "label": "Coupe de février", "provenance": "declared",
                                "harvest_period": {"start": "2026-02-04", "end": "2026-02-12"}}]
    farm["income_sources"][0].update(id=source, label="Coupe de févier", expected_amount_millimes=600000)
    inputs["buffers"]["seasonal_millimes"] = 180000
    path, first = create(inputs)
    draft = api("POST", path + "/transaction-preview", {"text": "Vente de récolte de 400 DT aujourd’hui, en attente."}).json()["operations"][0]
    waiting = apply(path, first["version"], as_event(draft, "pending")).json()
    assert waiting["workspace"]["wallet"]["total_liquid_millimes"] == first["wallet"]["total_liquid_millimes"]
    assert not api("GET", path + "/brief").json()["recent_receipts"]
    confirmed = apply(path, waiting["workspace"]["version"], as_event(draft, "confirmed")).json()
    assert confirmed["proposal"]["eligible_millimes"] == "400000"
    assert any(item["need"]["kind"] == "seasonal" and int(item["allocated_millimes"]) > 0 for item in confirmed["proposal"]["allocations"])
    arranged = proposal(path, confirmed)
    result = api("POST", path + "/twin", {"proposed": {"harvest_cycle_id": cycle, "harvest_income_source_id": source,
                                                                     "harvest_loss_percent": 50}}).json()
    assert result["baseline"]["periods"][0]["income_millimes"] == "600000"
    assert result["proposed"]["periods"][0]["income_millimes"] == "300000"
    assert api("GET", path).json()["version"] == arranged["version"]
    assert api("GET", path + "/brief").json()["recent_receipts"][0]["amount_millimes"] == "400000"


def test_ambiguous_amount_missing_date_and_category_never_write_wallet():
    path, state = create(make_input())
    preview = api("POST", path + "/transaction-preview", {"text": "J’ai payé 1.500 DT."}).json()["operations"][0]
    assert preview["amount_millimes"] is None and preview["occurred_on"] is None and preview["category"] is None
    assert set(preview["missing"]) == {"amount", "date", "category"}
    assert not api("POST", path + "/transaction-preview", {"text": "Je n’ai pas vendu 50 DT."}).json()["operations"]
    assert not api("POST", path + "/transaction-preview", {"text": "Si j’ai vendu 50 DT et j’ai acheté 30 DT."}).json()["operations"]
    assert api("GET", path).json() == state


def test_assistant_context_isolation_staleness_and_reset():
    path, first = create(make_input())
    second_path, _ = create(make_input())
    initial = api("POST", path + "/assistant", {"text": "Nheb nechri four b 2500dt."}).json()
    conversation = initial["conversation_id"]
    follow = {"text": "W ken n7ot 500dt men flousi?", "conversation_id": conversation}
    after = api("POST", path + "/assistant", follow).json()
    assert after["assumptions"]["project_cost_millimes"] == "2500000"
    assert after["workspace_context"]["objectives"] == ["Machine de coupe"]
    isolated = api("POST", second_path + "/assistant", follow).json()
    assert isolated["assumptions"]["project_cost_millimes"] is None
    received, _ = receive(path, first)
    later = api("POST", path + "/assistant", {**follow, "expected_version": received["workspace"]["version"]}).json()
    assert later["workspace_context"]["previous_results_stale"]
    reset = api("POST", path + "/assistant", {**follow, "text": "Réinitialiser", "reset": True}).json()
    assert reset["assumptions"]["project_cost_millimes"] is None


@pytest.mark.parametrize("failure", ["provider_not_configured", "timeout", "provider_unavailable", "invalid_structured_output", "semantic_abstention"])
def test_provider_unavailability_and_invalid_inference_leave_read_only_fallback(monkeypatch, failure):
    from api import living

    path, state = create(make_input())
    if failure == "provider_not_configured":
        monkeypatch.delenv("JISRA_OLLAMA_MODEL", raising=False)
    else:
        monkeypatch.setenv("JISRA_OLLAMA_MODEL", "qwen2.5:3b")
        def generate(*args, **kwargs):
            if failure in {"provider_unavailable", "timeout"}:
                raise InferenceFailure(failure)
            content = '{"intent":"unknown"}' if failure == "semantic_abstention" else '{"intent":"income","amount":99}'
            return Inference(content, Usage(15, 7, 0, 12, 20))
        monkeypatch.setattr(living.OllamaProvider, "generate", generate)
    response = api("POST", path + "/assistant", {"text": "Tu peux m’en dire davantage ?", "use_provider": True}).json()
    assert response["source"] == "fallback" and response["fallback_reason"] == failure
    assert response["figures"] == [] and api("GET", path).json() == state


def test_provider_budget_uses_measured_tokens_or_null_and_blocks_before_transport():
    provider = OllamaProvider()
    with pytest.raises(InferenceFailure, match="context_budget"):
        provider.generate("qwen2.5:3b", "a" * 600, "v", {}, InferenceBudget(context=512))
    assert Usage.from_ollama({"prompt_eval_count": 17, "eval_count": 6, "load_duration": 9000000}, 15) == Usage(17, 6, 9.0, None, 15)
    assert Usage.from_ollama({}, 15).input_tokens is None
