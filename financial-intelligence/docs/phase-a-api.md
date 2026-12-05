# Phase A API and calculation notes

The local FastAPI app exposes the contracts below. See `/docs` or `/openapi.json` when the app is running for the full Pydantic schemas. Endpoints accept JSON and return HTTP 422 for invalid inputs. Dates use inclusive ISO calendar days. The only supported currency is TND. Input amounts use integer millimes compatible with PostgreSQL BIGINT. Transactions require a positive amount, accounting net revenue may be signed, and other monetary inputs are nonnegative.

| Method | Path | Response |
| --- | --- | --- |
| GET | `/api/v1/scoring/onboarding/sectors` | Sector templates. Optional query parameter `segment` filters the list. |
| POST | `/api/v1/scoring/onboarding/questionnaire` | Field definitions, current sections and sector-specific cost examples for a supplied `FinancialProfile`. |
| POST | `/api/v1/scoring/assessments` | Financial feature results, assessment date, engine version and calculation timestamp for a profile, history and assessment context. |
| GET | `/demo/fictional-profiles` | Eleven illustrative dossiers for the temporary local demo. |

## Adaptive onboarding

Send a complete or draft profile. For example:

```json
{
  "provenance": "fictional",
  "business": {
    "segment": "IRREGULAR_INCOME",
    "sector": "pastry",
    "requires_financing": true
  }
}
```

The response includes the following question alongside the general questions and the question for made-to-order production:

```json
{
  "field": "business.financing_need_millimes",
  "label": "De quel montant avez-vous besoin (TND) ?",
  "kind": "money",
  "options": []
}
```

Use the field path to place the submitted answer in the profile. Resubmit the draft to update conditional questions. Questions with `kind: "money"` display TND and store millimes. Questions with `kind: "percent"` display 0 to 100 and store an exact decimal ratio from 0 to 1. A custom sector value is accepted, and agricultural profiles receive production-calendar fields even with a custom sector.

## Assessment example

Run in PowerShell with the local server started:

```powershell
$sampleAssessment = @'
{
  "profile": {
    "provenance": "fictional",
    "business": {
      "segment": "IRREGULAR_INCOME",
      "sector": "solar_repair",
      "activity": "Solar dryer repair"
    },
    "costs": [
      {
        "provenance": "declared",
        "label": "Replacement parts",
        "category": "Custom supplies",
        "purpose": "business_operating",
        "behavior": "variable",
        "amount_millimes": 175000
      }
    ]
  },
  "history": {
    "transactions": [
      {
        "id": "714d21b4-1427-4f45-b7a7-040763020a6e",
        "provenance": "fictional",
        "kind": "business_receipt",
        "amount_millimes": 900000,
        "occurred_on": "2026-03-15"
      },
      {
        "id": "708adb73-5208-41a5-9783-aadaa144018e",
        "provenance": "fictional",
        "kind": "operating_expense",
        "amount_millimes": 150000,
        "occurred_on": "2026-03-20"
      }
    ],
    "coverage": [
      {
        "provenance": "fictional",
        "period": {"start": "2026-03-01", "end": "2026-03-31"},
        "streams": ["revenue", "operating_cash"]
      }
    ]
  },
  "context": {
    "as_of": "2026-03-31",
    "observation_period": {"start": "2026-03-01", "end": "2026-03-31"}
  }
}
'@
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/v1/scoring/assessments' `
  -ContentType 'application/json' -Body $sampleAssessment
```

Selected fields from the response:

```json
{
  "engine_version": "0.1.0",
  "as_of": "2026-03-31",
  "features": {
    "status": "partial",
    "confirmed_transaction_count": 2,
    "cash": {
      "business_revenue_millimes": 900000,
      "operating_expenses_millimes": 150000,
      "operating_cash_flow_millimes": 750000,
      "disposable_cash_flow_millimes": null
    },
    "missing_features": {
      "disposable_cash_flow_millimes": "incomplete_transaction_coverage",
      "operating_margin": "missing_complete_accounting_statement"
    }
  }
}
```

## Rules and data coverage

- **Separate ledgers and plans.** Net business revenue is confirmed commercial receipts minus customer refunds. Operating surplus subtracts paid operating expenses. Operating cash flow also subtracts paid inventory purchases. Capacity before debt subtracts essential personal spending, and disposable cash flow then subtracts actual debt service. The net wallet cash figure includes external funding and outflows, including recharges, loans and withdrawals. Internal transfers and savings movements stay out of net wallet cash. Savings movements have their own measure.
- **Accounting.** Operating profit and margin use an accounting statement matching the selected period. Profit deducts both operating expenses and the cost of goods sold. A positive accounting revenue denominator is required for the margin. Planned cost amounts are grouped by use, behavior and frequency, outside the cash ledger. Both mixed components can supply the planned total when a total was omitted.
- **Confirmed data and coverage.** Confirmed transactions within the observation period contribute once per stable UUID. Identical duplicates are ignored and conflicting copies are rejected. Pending and reversed entries are excluded. Each coverage stream is checked separately. Adjacent and overlapping spans are combined without counting dates twice. `features.cash` requires complete coverage of the relevant streams for the requested window. `observed_cash` summarizes records entered so far. When evidence is absent, the feature value is `null`. Status `covered` means all six transaction streams were marked complete. It does not certify a statement, balance or repayment record.
- **Income.** Regularity is the share of covered periods with positive net business revenue. Variability is a population coefficient of variation, available only with positive mean income. Irregular-income profiles use at least three fully covered calendar months. Seasonal and agricultural profiles use at least two fully covered harvest windows. Overlapping or adjacent harvest windows count as one. Concentration uses gross business receipts and requires a complete revenue stream plus tags on every receipt for the corresponding measure.
- **Liquidity and debt.** Balance averages use entered samples, rounded half up to a millime. Reserve and current available balance come from the latest snapshot on or before the assessment date, with its date included. Runway divides the latest available balance by the historical daily rate of fully covered selected outflows. Reserve coverage uses the same outflows at a 30-day rate. Debt burden divides debt service by positive pre-debt capacity. Repayment behavior uses recorded payment outcomes and explicitly outstanding past-due entries with due dates within the assessment window.
- **Provenance.** Results expose declared coverage, transaction counts by provenance, accounting evidence, the wallet snapshot provenance and payment outcome provenance. The engine uses provenance as evidence metadata. Trusted verification belongs in the source adapters. Each raw monetary input is BIGINT-compatible. Aggregate outputs use exact Python integers. The demo limits each manual amount to 1 billion TND to stay within its browser input range.

## Decisions to validate with the team

- Confirm Wallet Core's confirmed, pending, and reversed event mapping, including stable UUIDs for retries, paired internal transfers, refunds and the distinction between available balance and reserves. Confirm coverage and data provenance claims against trusted Wallet Core or partner evidence.
- Confirm which adapter owns profile and record IDs, how the authenticated subject is resolved from JWT and RBAC, and where consent and audit are enforced. The scoring engine takes typed data and has no database or identity lookup. Shared persistence can use SQLAlchemy and the team's centralized Alembic migrations.
- Confirm partner definitions for declared versus verified expenses, debt repayment outcomes and harvest evidence. Review the Phase A minimum observation windows with domain and credit partners before these signals feed credit scoring.
