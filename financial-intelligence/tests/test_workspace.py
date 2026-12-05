import asyncio
from datetime import date
from uuid import uuid4

import httpx
import pytest

from api.main import app
from scoring.assistant import Assistant, Question
from scoring.planning import ForecastRequest, Scenario, TwinRequest, declared_estimate, digital_twin, financing_schedule, forecast
from scoring.schemas import FinancialHistory, FinancingTerms
from scoring.workspace import (
    Confirmation, EventRequest, FictionalWorkspaceStore, WalletEvent, WorkspaceError, WorkspaceInput, WorkspaceUpdate,
)
from test_api import api


START = date(2026, 1, 31)


@pytest.fixture
def inputs():
    obligation = str(uuid4())
    goal = str(uuid4())
    return WorkspaceInput.model_validate({
        "dossier": {
            "profile": {
                "provenance": "fictional", "obligations_disclosed": True,
                "business": {"segment": "IRREGULAR_INCOME", "activity": "Custom drying equipment repairs", "sector": "repair_solar",
                             "income_sources": [{"label": "Services", "expected_amount_millimes": 1300000,
                                                 "frequency": "monthly", "next_receipt_on": "2026-02-04", "provenance": "declared"}]},
                "costs": [
                    {"label": "Parts", "category": "Materials", "purpose": "business_operating",
                     "behavior": "fixed", "amount_millimes": 300000, "frequency": "monthly", "due_on": "2026-02-10", "provenance": "declared"},
                    {"label": "Supplier installment", "category": "Parts", "purpose": "business_operating",
                     "behavior": "fixed", "amount_millimes": 100001, "frequency": "one_off", "due_on": "2026-02-05",
                     "provenance": "declared", "linked_obligation_id": obligation},
                ],
                "obligations": [{"id": obligation, "label": "Supplier", "category": "Credit",
                                 "outstanding_millimes": 100001, "installment_millimes": 100001,
                                 "next_due_on": "2026-02-05", "provenance": "declared", "frequency": "one_off"}],
                "goals": [
                    {"id": goal, "label": "Dryer", "category": "Equipment", "target_millimes": 700000,
                     "saved_millimes": 50000, "priority": 5, "provenance": "declared"},
                    {"label": "Van", "category": "Equipment", "target_millimes": 2500000,
                     "saved_millimes": 0, "priority": 2, "provenance": "declared"},
                ],
            },
            "history": {"wallet_snapshots": [{"as_of": START, "available_balance_millimes": 500000, "reserve_millimes": 50000,
                                             "provenance": "fictional",
                                             "envelopes": [{"label": "Already set aside", "category": "Debt",
                                                            "obligation_id": obligation, "funded_millimes": 20000,
                                                            "provenance": "fictional"}]}]},
            "context": {"as_of": START, "observation_period": {"start": "2026-01-01", "end": START}},
        },
        "buffers": {"income_disclosed": True, "costs_disclosed": True, "working_capital_millimes": 125000, "emergency_millimes": 50000},
    })


def sale(version, amount=100000, kind="business_receipt", status="confirmed"):
    return EventRequest(expected_version=version, event=WalletEvent(id=uuid4(), kind=kind, status=status, amount_millimes=amount, occurred_on=START))


def test_allocation_conserves_and_respects_seeded_and_linked_commitments(inputs):
    store = FictionalWorkspaceStore()
    workspace = store.create(inputs)
    assert workspace.wallet.total_liquid_millimes == 550000
    request = sale(workspace.version)
    credited = store.event(workspace.id, request)
    proposal = credited.proposal
    assert sum(line.allocated_millimes for line in proposal.allocations) + proposal.unallocated_millimes == 100000
    supplier = next(line for line in proposal.allocations if line.need.kind == "obligation")
    assert supplier.allocated_millimes == 80001 and supplier.remaining_millimes == 0
    assert "Supplier installment" not in {line.need.label for line in proposal.allocations}
    proof = Confirmation(expected_version=credited.workspace.version, confirmed=True)
    confirmed = store.confirm(workspace.id, proposal.id, proof)
    assert confirmed.wallet.total_liquid_millimes == 650000
    assert confirmed.wallet.envelope_total_millimes == 120000
    assert store.confirm(workspace.id, proposal.id, proof) == confirmed
    replay = store.event(workspace.id, request)
    assert replay.replay and replay.workspace == confirmed
    followup = store.event(workspace.id, sale(confirmed.version, 15000))
    assert next(line for line in followup.proposal.allocations if line.need.kind == "obligation").allocated_millimes == 0


def test_shortage_stale_and_conflicting_events_keep_financial_state(inputs):
    store = FictionalWorkspaceStore()
    ws = store.create(inputs)
    small = sale(ws.version, 11)
    receipt = store.event(ws.id, small)
    assert receipt.proposal.allocations[0].remaining_millimes == 79990
    conflict = small.model_copy(update={"event": small.event.model_copy(update={"amount_millimes": 12})})
    with pytest.raises(WorkspaceError, match="autre opération"):
        store.event(ws.id, conflict)
    with pytest.raises(WorkspaceError) as error:
        store.event(ws.id, sale(ws.version))
    assert error.value.code == "STALE_STATE"
    assert store.read(ws.id).version == receipt.workspace.version
    updated = store.update(ws.id, WorkspaceUpdate(
        expected_version=receipt.workspace.version, dossier=inputs.dossier,
        buffers=inputs.buffers.model_copy(update={"working_capital_millimes": 140000}),
    ))
    with pytest.raises(WorkspaceError) as error:
        store.confirm(ws.id, receipt.proposal.id, Confirmation(expected_version=updated.version, confirmed=True))
    assert error.value.code == "STALE_PROPOSAL"


@pytest.mark.parametrize("kind,status", [("loan_disbursement", "confirmed"), ("wallet_recharge", "confirmed"),
                                       ("personal_transfer_in", "confirmed"), ("business_receipt", "pending"),
                                       ("business_receipt", "reversed")])
def test_only_confirmed_commercial_receipts_get_proposals(inputs, kind, status):
    store = FictionalWorkspaceStore()
    ws = store.create(inputs)
    result = store.event(ws.id, sale(ws.version, kind=kind, status=status))
    assert result.proposal is None
    assert result.workspace.wallet.spendable_millimes == (600000 if status == "confirmed" else 500000)


def test_declared_overview_preserves_unknown_and_does_not_fabricate_history(inputs):
    store = FictionalWorkspaceStore()
    ws = store.create(inputs)
    state = store.read(ws.id)
    plan = declared_estimate(state)
    assert plan.monthly_income_millimes == 1300000 and plan.monthly_costs_millimes == 300000
    assert plan.monthly_commitments_millimes == 0
    assert not state.projected_dossier().history.transactions and not state.projected_dossier().history.coverage
    changed = state.model_copy(update={"buffers": state.buffers.model_copy(update={"income_disclosed": False})})
    assert declared_estimate(changed).monthly_income_millimes is None
    assert declared_estimate(changed).known_income_subtotal_millimes == 1300000


def test_twin_savings_and_exact_repayments_do_not_change_past_records(inputs):
    store = FictionalWorkspaceStore()
    ws = store.create(inputs)
    state = store.read(ws.id)
    terms = FinancingTerms(
        provenance="declared", principal_millimes=500000, financing_cost_millimes=10001, fees_millimes=0,
        insurance_millimes=0, disbursed_on="2026-02-01",
    )
    scenario = Scenario(
        investment_millimes=700000, investment_on="2026-02-01", financing=terms,
        installments_count=3, first_installment_on="2026-02-25", income_change_percent=10,
    )
    offer = financing_schedule(scenario)
    assert [item.amount_millimes for item in offer.schedule] == [170001, 170000, 170000]
    twin = digital_twin(state, TwinRequest(
        protected_reserve_millimes=50000, goal_id=inputs.dossier.profile.goals[0].id, proposed=scenario,
    ))
    # 500,000 spendable less 125,000 unfunded working capital and a 20,000 emergency gap.
    assert twin.reverse_financing.usable_cash_millimes == 355000
    assert twin.reverse_financing.financing_gap_millimes == 295000
    assert twin.baseline.periods[0].closing_millimes > twin.adverse.periods[0].closing_millimes
    assert sum(goal.monthly_contribution_millimes for goal in twin.goals) <= twin.baseline.sustainable_monthly_millimes
    assert twin.offer.total_repayment_millimes == 510001
    assert store.read(ws.id) == state


def test_observed_fallback_requires_complete_months_and_keeps_unknown_seasonality(inputs):
    store = FictionalWorkspaceStore()
    profile = inputs.dossier.profile
    business = profile.business.model_copy(update={"segment": "AGRICULTURE", "income_sources": []})
    revised = inputs.model_copy(update={"dossier": inputs.dossier.model_copy(update={"profile": profile.model_copy(update={"business": business})}),
                                       "buffers": inputs.buffers.model_copy(update={"income_disclosed": False})})
    ws = store.create(revised)
    state = store.read(ws.id)
    result = forecast(state, ForecastRequest(mode="OBSERVED_HISTORY", horizon="cycle", cycle_end="2026-04-30"))
    assert result.basis["income"] == "seasonal_month_median"
    assert all(period.income_millimes is None and period.closing_millimes is None for period in result.periods)


def test_observed_baseline_preserves_net_refunds_and_does_not_infer_daily_amounts(inputs):
    profile = inputs.dossier.profile.model_copy(update={"costs": [], "business": inputs.dossier.profile.business.model_copy(update={
        "income_sources": [],
    })})
    history = FinancialHistory.model_validate({
        "coverage": [{"period": {"start": "2025-10-01", "end": "2025-12-31"},
                      "streams": ["revenue", "operating_cash", "personal_essentials"], "provenance": "verified"}],
        "transactions": [
            {"kind": "customer_refund", "amount_millimes": 40000, "occurred_on": f"2025-{month}-12", "provenance": "verified"}
            for month in (10, 11, 12)
        ],
    })
    context = inputs.dossier.context.model_copy(update={
        "observation_period": inputs.dossier.context.observation_period.model_copy(update={
            "start": date(2025, 10, 1), "end": date(2025, 12, 31),
        }),
    })
    dossier = inputs.dossier.model_copy(update={"profile": profile, "history": history, "context": context})
    store = FictionalWorkspaceStore()
    ws = store.create(inputs.model_copy(update={"dossier": dossier, "opening_spendable_millimes": 500000,
                                               "opening_reserve_millimes": 0, "buffers": inputs.buffers.model_copy(update={
                                                   "income_disclosed": False, "costs_disclosed": False,
                                               })}))
    state = store.read(ws.id)
    monthly = forecast(state, ForecastRequest(mode="OBSERVED_HISTORY", horizon="1m"))
    assert monthly.periods[0].income_millimes == -40000
    assert monthly.periods[0].operating_and_household_millimes == 0
    assert forecast(state, ForecastRequest(mode="OBSERVED_HISTORY", horizon="7d")).periods[0].income_millimes is None


def test_assistant_is_read_only_and_conversation_scope_isolated(inputs):
    store = FictionalWorkspaceStore()
    left = store.create(inputs)
    right = store.create(inputs.model_copy(update={"opening_spendable_millimes": 14}))
    assistant = Assistant()
    original = store.read(left.id)
    a = assistant.respond(original, Question(text="Dakhalt 1200 dinar w sarraft 600. Nnajjem nechri four jdid?",
                                             use_provider=True), attempted=True)
    assert a.intent == "financing" and a.language == "derja" and a.source == "fallback"
    assert a.figures[0].amount_millimes == 500000 and "500,000 TND" in a.answer
    assert a.mentioned_amounts_millimes == [1200000, 600000]
    b = assistant.respond(store.read(right.id), Question(text="Encore ?", conversation_id=a.conversation_id))
    assert b.intent == "unknown" and not b.figures
    mismatch = assistant.respond(original, Question(text="Quel est mon revenu ?"), routed="scores", attempted=True)
    assert mismatch.intent == "income" and mismatch.source == "fallback"
    assert store.read(left.id) == original


def test_full_local_api_journey_and_mission_permission(inputs, monkeypatch):
    assert api("GET", "/mission-control").status_code == 404
    monkeypatch.setenv("JISRA_MISSION_CONTROL", "1")
    root = "/api/v1/workspaces"
    assert api("POST", root + "/guided-revenue", {"units": 13, "unit_price_millimes": 100001}).json() == {
        "expected_amount_millimes": "1300013", "origin": "declared_estimate",
    }
    created_response = api("POST", root, inputs.model_dump(mode="json"))
    assert created_response.status_code == 201
    created = created_response.json()
    resource = f"{root}/{created['id']}"
    receipt = sale(created["version"], 100123)
    result = api("POST", resource + "/events", receipt.model_dump(mode="json")).json()
    assert result["proposal"]["eligible_millimes"] == "100123"
    confirm = api("POST", resource + f"/proposals/{result['proposal']['id']}/confirm",
                  {"expected_version": result["workspace"]["version"], "confirmed": True})
    assert confirm.json()["wallet"]["total_liquid_millimes"] == "650123"
    assert api("POST", resource + "/twin", {"horizon": "3m"}).status_code == 200
    assert api("GET", resource + "/passport").json()["credit"]["score"] is None
    answer = api("POST", resource + "/assistant?simulate_failure=true", {"text": "قداش ربحت الشهر هذا؟", "use_provider": True})
    assert answer.json()["source"] == "fallback"
    assert answer.json()["figures"][0]["indicator"] == "profit_millimes"
    assert answer.json()["figures"][0]["amount_millimes"] is None
    assert api("POST", resource + "/assistant", {"text": "Quel est mon revenu ?"}).json()["figures"][0]["amount_millimes"] == "1300000"
    activity = api("GET", "/mission-control/activity").json()["events"]
    assert any(item["tool"] == "wallet.confirm" and item["verification"] == "PASS" for item in activity)
    assert any(item["tool"] == "assistant.explain" and item.get("fallback") for item in activity)


def test_workspace_and_mission_are_restricted_to_loopback(monkeypatch):
    monkeypatch.setenv("JISRA_MISSION_CONTROL", "1")

    async def outsider():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("192.0.2.3", 1234)),
                                     base_url="http://test") as client:
            tools = await client.post("/api/v1/workspaces/guided-revenue", json={"units": 1, "unit_price_millimes": 100})
            monitor = await client.get("/mission-control/activity")
            assert tools.status_code == monitor.status_code == 404

    asyncio.run(outsider())


def test_dated_shortfall_remains_visible_even_when_month_closes_positive(inputs):
    store = FictionalWorkspaceStore()
    workspace = store.create(inputs)
    result = forecast(store.read(workspace.id), ForecastRequest(horizon="1m"),
                      Scenario(investment_millimes=600000, investment_on="2026-02-01"))
    assert result.periods[0].closing_millimes > 0
    assert result.periods[0].minimum_dated_closing_millimes == -50000
    assert any(item.code == "PROJECTED_SHORTFALL" and item.at == date(2026, 2, 1) for item in result.risks)
