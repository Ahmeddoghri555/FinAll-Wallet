# Phase B scoring and evidence

Scoring policy version `0.2.0` reuses the Phase A financial features. The scoring coefficients are experimental and have not been calibrated against actual credit defaults. These scores describe financial characteristics. Lending decisions and affordability assessments are separate.

## Architecture and observation strategies

The feature pipeline reads dated transactions, coverage declarations, balances, accounting statements and payment outcomes. Economic strategies select the observation basis. The scoring engines normalize criteria and calculate the six Financial DNA dimensions, credit and health. Credit readiness separately checks the completeness of the dossier. The explanation layer links reason codes and actions to measurements. Counterfactuals rerun the same engine with explicitly modified inputs. The engine scores financial data without using an entrepreneur’s identity, occupation label, sector label, location or UUID. UUIDs can link underlying financial records.

| Strategy | Observation basis | Credit history requirement |
| --- | --- | --- |
| Irregular income | Income regularity and variability use complete calendar months, with at least three qualifying months. Cash flow uses the window selected by the caller. Declared cycle length and client payment delays inform warnings. | At least 90 covered days each for revenue, operating cash and household essentials, plus the mandatory cash and liquidity gates. |
| Agriculture or declared seasonal income | Each usable harvest has full revenue coverage and a closed production period with complete revenue and operating cash coverage. A production period is supplied directly or runs from planting through harvest end. Overlapping or adjacent harvests count as one window. Stability uses harvest windows, so off-season zero-revenue months do not count as missed income. | At least two usable harvest windows. Seasonal liquidity also requires covered operating, personal and debt outflows in the longest observed interval between usable harvests. |

Phase A can show recorded harvest receipts when Phase B withholds seasonal scores. Declared inter-harvest budgets are exposed as inputs, without replacing measured expenses. The seasonal strategy can show explicitly listed next installments before the next supplied harvest start. It uses one documented installment per obligation and keeps those amounts separate from paid debt already counted in the historical gap.

## Indicators

Money remains in integer millimes. Ratios are decimals and appear as JSON strings. Coverage and provenance are separate from numeric evidence. An unavailable result contains `null`. An explicitly covered stream with no movements can produce zero. Each Phase B indicator supplies its value or missing-data code, unit, observation period, provenance, evidence quality and calculation explanation.

| Indicator | Calculation |
| --- | --- |
| Revenue, operating expenses, operating surplus, operating cash and wallet cash | Phase A transaction classification. Net revenue is commercial receipts minus customer refunds. Operating cash deducts paid operating expenses and stock purchases. Wallet cash tracks external wallet flows separately, including recharges and loans. Internal transfers do not create income. |
| Profit and operating margin | Exact-period accounting net revenue less operating expenses and cost of goods sold. Divide by positive net accounting revenue for margin. |
| Repayment capacity and disposable cash | Operating cash less essential household expenses gives pre-debt capacity. Subtract paid debt for disposable cash. Personal withdrawals remain separate. |
| Repayment, disposable and business cash margins | Divide the respective cash result by the greater of absolute net operating revenue and the covered cash costs that enter that margin. Repayment includes operating costs, inventory and household essentials. Disposable also includes paid debt. Business cash uses operating costs and inventory only. A zero denominator is unavailable. |
| Debt service coverage and debt pressure | Coverage divides pre-debt capacity by positive debt paid. Pressure divides paid debt by paid debt plus positive pre-debt capacity, using zero for the latter when capacity is nonpositive. The Phase A debt burden ratio, paid debt divided by positive capacity, is retained for warnings. |
| Expense management and budget discipline | Expense share divides paid operating costs plus stock purchases by positive net revenue. Budget overrun divides charges above the stated operating budget by that positive budget. All stated operating budget items must cover the same observation window and represent period totals. |
| Income regularity, variability and concentration | Regularity is the share of comparable windows with positive net revenue. Variability is the population coefficient of variation with a positive mean. Concentration is the largest share of gross receipts by customer or, when receipt tags allow, by income source. |
| Balance, reserves, runway and essential expense coverage | Average entered available-balance samples within the window. Latest balance and reserves come from the last available snapshot at the assessment date. Runway divides available balance by average daily covered outflows for operations, stock, household essentials and debt. Reserve coverage uses 30 days of those same outflows. Essential expense coverage uses household essentials alone. Seasonal liquidity and reserve coverage divide the balance or reserves by historical inter-harvest outflows. Snapshots older than 30 days cannot supply score inputs. |
| Savings rate | Net savings transfers divided by positive net business revenue. No savings evidence gives an unavailable result. A covered savings stream with no movements gives a measured zero. |
| Repayment behavior, late payments and commitments | On-time outcomes divided by known outcomes. A separate overdue count uses explicitly unpaid entries or past next due dates with positive outstanding balance and no matching paid outcome. Outstanding balances sum only after complete disclosure and amounts for all entries. A disclosed empty list gives zero. |
| Documented history | Minimum of covered days across revenue, operating cash and household essentials. Non-overlapping observation periods are combined without counting dates twice. |

See the [Phase A cash definitions](phase-a-api.md#rules-and-data-coverage) for the shared accounting rules.

## Normalization and weights

The default policy is in `scoring/config.py`. Let `r = clamp((value - low) / (high - low), 0, 1)`. Increasing rules return `100 × r` and decreasing rules return `100 × (1 - r)`. Values outside the bounds saturate at the nearest endpoint. Missing values yield no normalized score. The arrows show the favorable direction.

| Financial DNA dimension | Criteria and normalization bounds | Minimum weight and mandatory evidence |
| --- | --- | --- |
| Income Stability | Regularity 60% ↑ 0–1, variability 40% ↓ 0.15–1.25 | 60%, regularity |
| Cash Flow Health | Disposable margin 100% ↑ −0.30–0.30 | 100% |
| Savings Behavior | Savings rate 100% ↑ −0.05–0.15 | 100% |
| Repayment Capacity | Pre-debt margin 75% ↑ −0.15–0.40, debt service coverage 25% ↑ 0.75–2 | 75%, pre-debt margin |
| Financial Discipline | On-time share 65% ↑ 0.50–1, budget overrun 35% ↓ 0–0.35 | 35%, either criterion |
| Financial Resilience | Reserve coverage 65% ↑ 0–3 months or ↑ 0–1.5 historical inter-harvest intervals, concentration 35% ↓ 0.25–0.80 | 65%, reserve coverage |

| Alternative Credit Score criterion | Weight | Normalization |
| --- | --- | --- |
| Repayment capacity | 30% | Pre-debt margin ↑ −0.15–0.40 |
| Income stability | 20% | Income Stability DNA points |
| Liquidity | 15% | Runway ↑ 0–90 days or seasonal liquidity ↑ 0–1.25 intervals |
| Repayment history | 15% | On-time share ↑ 0.50–1 |
| Debt burden | 10% | Debt pressure ↓ 0–0.50 |
| Financial resilience | 10% | Financial Resilience DNA points |

| Financial Health Score criterion | Weight | Normalization |
| --- | --- | --- |
| Cash-flow health | 25% | Business cash margin ↑ −0.25–0.35 |
| Profitability | 20% | Accounting operating margin ↑ −0.20–0.25 |
| Liquidity | 20% | Runway ↑ 0–60 days or seasonal liquidity ↑ 0–1 interval |
| Expense management | 15% | Operating and stock expense share ↓ 0.45–0.95 |
| Financial resilience | 10% | Financial Resilience DNA points |
| Savings behavior | 10% | Savings Behavior DNA points |

The score is the sum of `weight × normalized score` divided by the sum of weights with available criteria. Numerical coverage divides available weights by total configured weights. Strong-evidence coverage uses the same denominator and counts only criteria backed by actual or verified data. A DNA dimension receives its top-level criterion weight if it passes its own gate. Its breakdown exposes any missing inputs. Values round to four decimal places, and a rounding remainder is applied to the largest contribution so the total reconciles exactly.

Credit requires 60% weight coverage, usable repayment capacity, usable non-stale liquidity and enough history for the strategy. Estimates cannot satisfy the two mandatory score inputs. Health independently requires 50% coverage and a usable business cash margin. Profitability is available only with an accounting statement. A financing application is optional.

From weakest to strongest, the evidence categories are estimated, fictional, declared, actual and verified. An indicator reports the weakest provenance participating in its calculation. A score is provisional when any contributing evidence falls below actual, less than 80% of configured weight has strong evidence, or there is a high-priority financial flag. Failed gates return `insufficient_data` and a null score. Uncertainty is qualitative. Alerts remain visible with incomplete or insufficient scoring evidence.

## Credit readiness and explanations

Readiness reviews covered history, unknown expenses, current reserves, the disclosure and verification of obligations, financing terms and partner document requirements supplied by the caller. Status is `insufficient_data`, `needs_evidence` or `ready_for_review`. Affordability status is separately `not_requested`, `terms_incomplete` or `requires_affordability_assessment`. A complete offer supplies principal, explicit financing costs, fees and insurance, plus a schedule reconciling to those amounts. An explicitly waived charge is zero. A mismatch between requested and proposed amounts is flagged.

| Reason codes | Meaning |
| --- | --- |
| `INSUFFICIENT_HISTORY`, `INSUFFICIENT_SEASONAL_CYCLES` | The required coverage or closed seasonal windows are absent. |
| `NEGATIVE_DISPOSABLE_CASH_FLOW`, `NEGATIVE_OPERATING_CASH_FLOW`, `OBSERVED_CASH_SHORTFALL` | Disposable or operating cash is negative. A shortfall in a partial subtotal is identified as partial. |
| `HIGH_DEBT_BURDEN`, `OVERDUE_OBLIGATIONS`, `LATE_PAYMENT_HISTORY` | Debt consumes at least 60% of positive capacity, debt is paid despite nonpositive capacity, an obligation appears unpaid, or a payment outcome shows a delay. |
| `LOW_LIQUIDITY`, `LOW_LIQUIDITY_RESERVE`, `SEASONAL_LIQUIDITY_GAP`, `UPCOMING_SEASONAL_OBLIGATIONS` | Runway under 15 days, reserves under one month or one historical harvest interval, an uncovered inter-harvest gap, or disclosed pre-harvest installments exceeding the available balance. |
| `HIGH_REVENUE_CONCENTRATION`, `CUSTOMER_PAYMENT_DELAY` | A client or source represents at least 60% of gross receipts, or declared payment delays meet the shorter of the operating cycle and 30 days. |
| `MISSING_REPAYMENT_HISTORY`, `MISSING_SAVINGS_EVIDENCE`, `UNVERIFIED_FINANCIAL_DATA` | An unavailable history or evidence that remains unverified. |
| `SEASONAL_INCOME_PATTERN`, `STRONG_CASH_FLOW` | Evidence is organized by harvest, or a cash-flow criterion reaches 75 points with no high-priority distress. |

Actions include a French reason, proposed step, priority and the supporting indicator or partner document code where applicable. Contributions expose criterion weight, normalization bounds and direction, normalized score, and points contributing to the total. Counterfactuals rerun the same policy with a 10% reduction in covered confirmed operating expenses or up to a 20% increase in the latest available balance. Each scenario gives the assumption, exact integer change, original and recomputed scores, and the difference when both exist. Original provenance and gates still apply. These examples represent input changes only.

## API

All six Phase B routes use the Phase A `AssessmentRequest` with `profile`, `history` and `context`. Optional fields are `financing_terms` and `partner_documents`. Use `profile.obligations_disclosed` for a complete list. Each supplied partner document needs a unique `code`, a `label` and an optional `status` of `missing`, `submitted` or `verified`. Invalid bodies return HTTP 422.

| POST under `/api/v1/scoring` | Response |
| --- | --- |
| `/intelligence` | Assessment metadata, Phase A features, economic context, annotated indicators, six dimensions, two scores, credit readiness and explanations. |
| `/financial-dna` | Metadata and six keyed dimensions in `result`. |
| `/credit-score` | Metadata and alternative credit score breakdown in `result`. |
| `/financial-health` | Metadata and financial health score breakdown in `result`. |
| `/credit-readiness` | Metadata and data readiness, affordability status, missing fields and document requirements in `result`. |
| `/score-explanations` | Metadata, score breakdowns, flags, actions and counterfactuals in `result`. |

Assessment metadata carries engine version, UTC calculation timestamp, as-of date, strategy and observation period. The original `/assessments` endpoint preserves its Phase A summary response. Open `/docs` for the full JSON schemas.

```powershell
$sampleDossiers = Invoke-RestMethod 'http://127.0.0.1:8000/demo/fictional-profiles'
$samplePastry = $sampleDossiers | Where-Object { $_.key -eq 'pastry' }
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/v1/scoring/intelligence' -ContentType 'application/json; charset=utf-8' -Body ($samplePastry.data | ConvertTo-Json -Depth 25)
```

Selected fields from actual fictional API responses:

| Dossier | Strategy | Credit | Health | Credit coverage | Credit status | Readiness |
| --- | --- | --- | --- | --- | --- | --- |
| Home pastry | Irregular income | 82.3902 | 74.8448 | 100% | provisional | needs_evidence |
| Market garden | Agriculture | 82.0466 | 67.8179 | 100% | provisional | needs_evidence |
| Heavily indebted hair salon | Irregular income | 53.5271 | 57.3834 | 100% | provisional | needs_evidence |
| New business | Irregular income | null | null | 0% | insufficient_data | insufficient_data |
| Solar dryer repair, submitted separately | Irregular income | 76.0733 | 80.8643 | 100% | assessed | ready_for_review |

The market garden returns `SEASONAL_LIQUIDITY_GAP`. The salon returns `HIGH_DEBT_BURDEN`. The solar dryer repair activity is constructed in `tests/test_intelligence.py`. It uses 92 covered days and test-only verified labels to exercise the corresponding branch.

## Validation before partner deployment

Shared adapters must derive account identity, access and trusted provenance from their own sources, document consent and protect audit records. Confirm obligation and reserve semantics with Wallet Core and the partner. Independent validation must cover discrimination, calibration, fairness, missing-data behavior, stability by economic segment, and ongoing monitoring on representative evidence. The Basel Committee reference describes independent credit-risk review and ongoing validation practices. [Principles for the Management of Credit Risk](https://www.bis.org/committees/bcbs/basel-consolidated-guidelines/module/cri/10)
