import asyncio

import httpx

from api.main import app
from scoring.nlp import preview_business


def test_jewelry_preview_preserves_declared_amounts_and_missing_frequencies():
    async def send():
        transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 10000))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post("/api/v1/workspaces/onboarding-preview", json={
                "text": "Ena na3mel bijoux fel dar, nbi3 20 commandes fel chhar, kol commande b 45dt. "
                        "Nosrof 300dt matières premières w 80dt transport.",
            })

    response = asyncio.run(send())
    assert response.status_code == 200
    preview = response.json()
    assert preview["activity"] == "bijoux"
    assert preview["workplace"] == "home"
    assert preview["suggested_sector"] == "artisan"
    assert preview["income_frequency"] == "monthly"
    assert preview["quantity"] == 20
    assert preview["unit_price_millimes"] == "45000"
    assert preview["estimated_receipts_millimes"] == "900000"
    assert preview["declared_expenses_total_millimes"] == "380000"
    assert preview["remaining_before_unknowns_millimes"] == "520000"
    assert [(entry["label"], entry["amount_millimes"], entry["frequency"]) for entry in preview["expenses"]] == [
        ("Matières premières", "300000", None), ("Transport", "80000", None),
    ]
    assert "expense_frequency" in preview["missing"]


def test_unseen_activity_and_incompatible_cost_cycle_do_not_invent_a_sector_or_balance():
    custom = preview_business("Je propose une cartographie acoustique de grottes.")
    assert custom.activity == "une cartographie acoustique de grottes"
    assert custom.suggested_sector is None
    assert custom.estimated_receipts_millimes is None
    assert custom.remaining_before_unknowns_millimes is None

    declared = preview_business("Je vends des objets. Revenus de 123.500 DT par mois. "
                                "Je dépense 12.025 DT en transport par semaine.")
    assert declared.estimated_receipts_millimes == 123500
    assert declared.declared_expenses_total_millimes == 12025
    assert declared.expenses[0].frequency == "weekly"
    assert declared.remaining_before_unknowns_millimes is None
