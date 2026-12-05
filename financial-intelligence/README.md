# FinAll Wallet / Jisra AI

Jisra's financial workspace connects guided onboarding, a fictional wallet and need-based allocation with savings goals, cash projections, financing comparisons, and a financial passport. The existing Phase A and B routes still provide covered-history features, Financial DNA, independent credit and financial health scores, readiness, and explanations.

## Run locally on Windows

From the repository root, use the existing Python 3.11 virtual environment:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Open [the demo](http://127.0.0.1:8000/) or [the API documentation](http://127.0.0.1:8000/docs). Use a recent Edge, Chrome or Firefox. The demo stores fictional drafts in browser local storage and runs without authentication. Keep the server bound to loopback and use fictional data.

1. Select **Créer mon activité** to start with a description, or load one of 11 fictional examples in **Mon dossier**. Enter dated forecasts for cash projections. Complete lists can produce a declared monthly overview.
2. In **Portefeuille**, enter the starting available funds and reserves where known. Simulate a confirmed business receipt, review the Money Autopilot proposal, and confirm its fictional envelope movements. Replay sends the same event identifier.
3. In **Future Lab**, choose a horizon and compare an equipment purchase, cash changes, or a supplied financing offer. Use the forecast basis control to switch between dated declarations and covered history.
4. Review **ADN financier**, ask the assistant a question, and prepare the JSON or printable Financial Passport. Phase A forms still accept classified historical transactions, wallet balances, accounting statements, and repayment outcomes.
5. Set `$env:JISRA_MISSION_CONTROL = '1'` before launch to access `/mission-control` on loopback. To enable optional local intent routing, set `$env:JISRA_OLLAMA_MODEL = 'qwen2.5:3b'` and select the model in the assistant. The assistant handles conflicts and unavailability through deterministic routing.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Rules and scope

- The engine accepts either economic segment and custom activities and categories. It validates integer millimes, UUID v4 identifiers, currency, dates and provenance.
- Assessments keep planned costs, observed cash flow and accounting profit separate. Harvest windows provide the basis for measuring the regularity and variability of seasonal income when there are enough complete windows.
- Original scoring routes are stateless. New workspace routes use a process-local fictional wallet and state version. Browser drafts persist locally. Wallet events, allocations and traces last for the active server process.
- The experimental score coefficients have yet to be calibrated against actual default outcomes. Scenarios provide conditional cash comparisons. Credit decisions remain with authorized lending partners.
- See the [Phase B scoring specification](docs/phase-b-scoring.md) for weights, formulas, evidence gates and actual examples. The [Phase A API contracts](docs/phase-a-api.md) still describe the original financial-summary endpoint. The product specification is in [AGENTS.md](AGENTS.md).

## Reports and integration

- [V4 product report](outputs/v4_experience/reports/V4_EXECUTIVE_REPORT.md)
- [V4 jury walkthrough](outputs/v4_experience/reports/JURY_DEMO_GUIDE.md)
- [V4 browser tests and screenshots](outputs/v4_experience/reports/BROWSER_TEST_RESULTS.md)
- [V4 frontend integration](outputs/v4_experience/reports/FRONTEND_INTEGRATION_GUIDE.md)
- [V3 Wallet Core contract](docs/v3-wallet-contract.md)
- [V3 reliability verification](outputs/reliability_v3/VERIFICATION.md)
- [Jury demonstration](outputs/creative_intelligence/reports/JURY_DEMONSTRATION.md)
- [Financial engine](outputs/creative_intelligence/reports/FINANCIAL_ENGINE_REPORT.md)
- [Wallet Core and backend integration](outputs/creative_intelligence/reports/TEAM_INTEGRATION_REPORT.md)
- [Remaining limitations](outputs/creative_intelligence/reports/REMAINING_LIMITATIONS.md)
