from uuid import uuid4

import pytest

from test_api import api
from test_v2 import DATE, create, make_input, receive


def reserve(*, opening=500000, receipt=300000, costs=200000):
    inputs = make_input()
    inputs["opening_spendable_millimes"] = opening
    inputs["opening_reserve_millimes"] = 0
    inputs["dossier"]["profile"]["costs"][0]["amount_millimes"] = costs
    path, state = create(inputs)
    event, _ = receive(path, state, receipt)
    proposal = event["proposal"]
    confirmed = api("POST", path + f"/proposals/{proposal['id']}/confirm",
                    {"expected_version": event["workspace"]["version"], "confirmed": True})
    assert confirmed.status_code == 200
    key = next(item["need"]["key"] for item in proposal["allocations"] if item["need"]["kind"] == "expense")
    return path, confirmed.json(), key


def send(path, state, amount, **fields):
    event = {"id": str(uuid4()), "kind": "operating_expense", "amount_millimes": amount, "occurred_on": DATE, **fields}
    return api("POST", path + "/events", {"expected_version": state["version"], "event": event}), event


def totals(state):
    wallet = state["wallet"]
    return tuple(int(wallet[key]) for key in ("spendable_millimes", "envelope_total_millimes", "total_liquid_millimes"))


def test_linked_settlement_consumes_envelope_once_and_refreshes_plan():
    path, state, key = reserve()
    assert totals(state) == (500000, 300000, 800000)
    response, event = send(path, state, 200000, settlement={"envelope_key": key})
    assert response.status_code == 200, response.text
    body = response.json()
    state = body["workspace"]
    assert totals(state) == (500000, 100000, 600000)
    assert body["movement"]["envelope_delta_millimes"] == "-200000"
    assert next(item for item in state["wallet"]["upcoming"] if item["key"] == key)["target_millimes"] == "0"
    replay = api("POST", path + "/events", {"expected_version": 1, "event": event}).json()
    assert replay["replay"] and replay["workspace"]["version"] == state["version"]
    response, _ = send(path, state, 1, settlement={"envelope_key": key})
    assert response.status_code == 409 and response.json()["code"] == "SETTLEMENT_NOT_ALLOWED"
    forecast = api("POST", path + "/forecast", {"horizon": "1m"}).json()
    assert forecast["periods"][0]["operating_and_household_millimes"] == "0"


@pytest.mark.parametrize("paid,expected", [(80000, (500000, 220000, 720000)), (200000, (500000, 100000, 600000))])
def test_partial_and_full_settlement_by_occurrence_reference(paid, expected):
    path, state, key = reserve()
    _, identity, due = key.split(":")
    response, _ = send(path, state, paid, settlement={"cost_item_id": identity, "due_on": due})
    assert response.status_code == 200
    assert totals(response.json()["workspace"]) == expected


def test_linked_top_up_shortage_and_independent_unlinked_expense():
    path, state, key = reserve(receipt=50000)
    paid, _ = send(path, state, 140000, settlement={"envelope_key": key})
    assert totals(paid.json()["workspace"]) == (410000, 0, 410000)
    path, state, key = reserve(opening=40000, receipt=10000)
    declined, _ = send(path, state, 51000, settlement={"envelope_key": key})
    assert declined.status_code == 409
    assert api("GET", path).json() == state
    ordinary, _ = send(path, state, 20000, label="Toile")
    assert totals(ordinary.json()["workspace"]) == (20000, 10000, 30000)
    mismatch, _ = send(path, ordinary.json()["workspace"], 1, kind="debt_repayment", settlement={"envelope_key": key})
    assert mismatch.json()["code"] == "SETTLEMENT_NOT_ALLOWED"


def test_pending_confirmation_refund_and_reversal():
    path, state, key = reserve(receipt=50000)
    response, pending = send(path, state, 160000, status="pending", settlement={"envelope_key": key})
    waiting = response.json()["workspace"]
    assert totals(waiting) == totals(state)
    confirmed = {**pending, "status": "confirmed"}
    paid = api("POST", path + "/events", {"expected_version": waiting["version"], "event": confirmed}).json()["workspace"]
    assert totals(paid) == (390000, 0, 390000)
    assert api("POST", path + "/events", {"expected_version": 1, "event": pending}).json()["replay"]
    refund, refund_event = send(path, paid, 65000, kind="refund_received", refund_of_event_id=pending["id"])
    refunded = refund.json()["workspace"]
    assert totals(refunded) == (405000, 50000, 455000)
    excess, _ = send(path, refunded, 96000, kind="refund_received", refund_of_event_id=pending["id"])
    assert excess.json()["code"] == "REFUND_EXCEEDS_PAYMENT"
    reverse_payment = {**confirmed, "status": "reversed"}
    blocked = api("POST", path + "/events", {"expected_version": refunded["version"], "event": reverse_payment})
    assert blocked.json()["code"] == "REVERSAL_HAS_REFUNDS"
    undo_refund = api("POST", path + "/events", {"expected_version": refunded["version"],
                                               "event": {**refund_event, "status": "reversed"}}).json()["workspace"]
    undone = api("POST", path + "/events", {"expected_version": undo_refund["version"], "event": reverse_payment}).json()["workspace"]
    assert totals(undone) == totals(state)
    assert api("POST", path + "/events", {"expected_version": 1, "event": confirmed}).json()["replay"]


def test_pending_receipt_proposes_only_after_confirmation_with_new_version():
    path, initial = create(make_input())
    request, pending = send(path, initial, 400000, kind="business_receipt", status="pending")
    body = request.json()
    assert body["proposal"] is None and totals(body["workspace"]) == totals(initial)
    payload = {"expected_version": body["workspace"]["version"], "event": {**pending, "status": "confirmed"}}
    received = api("POST", path + "/events", payload).json()
    assert received["proposal"]["eligible_millimes"] == "400000"
    assert totals(received["workspace"])[2] - totals(initial)[2] == 400000
    repeat = api("POST", path + "/events", payload).json()
    assert repeat["replay"] and repeat["workspace"] == received["workspace"]


def test_matching_strategies_deduplicate_and_distinct_options_conserve():
    path, initial = create(make_input())
    matching, _ = receive(path, initial, 300000)
    assert matching["alternatives"] == []
    differing, _ = receive(path, matching["workspace"], 400000)
    proposals = [differing["proposal"], *differing["alternatives"]]
    assert len(proposals) >= 2
    for proposal in proposals:
        total = sum(int(line["allocated_millimes"]) for line in proposal["allocations"])
        assert total + int(proposal["unallocated_millimes"]) == int(proposal["eligible_millimes"]) == 400000


def test_obligation_and_goal_settlements_update_financial_views():
    inputs = make_input(observed=True)
    obligation = str(uuid4())
    inputs["dossier"]["profile"]["obligations"] = [{
        "id": obligation, "label": "Supplier credit", "category": "debt", "is_debt": True,
        "outstanding_millimes": 100000, "installment_millimes": 100000,
        "next_due_on": DATE, "frequency": "one_off", "provenance": "declared",
    }]
    path, initial = create(inputs)
    payment, _ = send(path, initial, 100000, kind="debt_repayment", settlement={"obligation_id": obligation, "due_on": DATE})
    assert payment.status_code == 200
    state = payment.json()["workspace"]
    assessment = api("GET", path + "/assessment").json()
    assert assessment["indicators"]["outstanding_obligations_millimes"]["value_millimes"] == "0"
    assert assessment["features"]["cash"]["debt_service_millimes"] == "100000"
    capital, _ = send(path, state, 30000, kind="capital_expenditure", settlement={"goal_id": state["goal_ids"][0]})
    assert capital.status_code == 200
    goals = api("POST", path + "/goals", {"horizon": "1m"}).json()
    assert goals[0]["remaining_millimes"] == "870000"


def test_linked_customer_refund_and_receipt_reversal_have_exact_wallet_effects():
    path, initial = create(make_input())
    sale, request = receive(path, initial, 90000)
    response, refund = send(path, sale["workspace"], 30000, kind="customer_refund", refund_of_event_id=request["event"]["id"])
    refunded = response.json()["workspace"]
    assert totals(refunded)[2] == totals(initial)[2] + 60000
    undo_refund = api("POST", path + "/events", {"expected_version": refunded["version"],
                                                "event": {**refund, "status": "reversed"}}).json()["workspace"]
    reversal = api("POST", path + "/events", {"expected_version": undo_refund["version"],
                                             "event": {**request["event"], "status": "reversed"}}).json()["workspace"]
    assert totals(reversal) == totals(initial)
    assert reversal["latest_proposal"] is None
