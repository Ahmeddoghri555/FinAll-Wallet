# FINALL-WALLET / JISRA AI
## MASTER DEVELOPMENT SPECIFICATION — ADAPTIVE FINANCIAL INTELLIGENCE PLATFORM

## Current execution order and product direction

The unified Jisra prompt supersedes the Phase A and B stop points in this file. Preserve those implementations and their evidence gates. Work incrementally through guided onboarding and a unified financial state, fictional Wallet Core events and Money Autopilot, forecasts and financing scenarios, bounded financial tools, then the passport and jury experience. Deliver the highest-priority runnable journey first and report unfinished work by milestone.

The state must distinguish declarations, covered historical evidence and fictional wallet events. Use integer TND millimes and UUID v4. New JSON views serialize monetary amounts as decimal strings for JavaScript consumers. Keep score computation and all other authoritative finance in Python. Projections, scenario comparisons and conversational explanations must identify their inputs and their mode.

Mission Control is opt-in and loopback-only. Trace executed tools, actual provider calls, measured durations, replay and verification outcomes without amounts, dossier text or private reasoning. Wallet Core owns production authorization, confirmation, idempotency, ledger execution and concurrency. The local demo may confirm fictional envelope movements and must conserve value exactly.

DALILA is a read-only source for a sanitized technical audit. Protect AFI documents, datasets, embeddings, credentials and confidential output. Review ownership and licensing before copying any code. Optional Ollama use stays on loopback, with bounded tool selection and a deterministic read-only fallback. Paid calls, model downloads, and publishing require authorization.

### 1. ROLE

Act as a Principal AI Engineer, Senior Data Scientist, Financial Risk Engineer, Quantitative Financial Engineer, Python Architect and FinTech Product Engineer.

We are building an innovative financial inclusion platform during a 48-hour hackathon in Tunisia.

My responsibility is the complete Scoring and Financial Intelligence module.

Other teammates are responsible for Wallet Core, frontend, infrastructure and security.

This is NOT a single-person financial calculator, a notebook, a static dashboard or a hardcoded demonstration.

Build a reusable, functional, adaptive financial intelligence application supporting arbitrary entrepreneurs, arbitrary valid financial profiles, different economic activities, dynamic transactions and personalized financial objectives.

### 2. CURRENT ENVIRONMENT

- Operating system: Windows.
- Terminal: PowerShell.
- IDE: VS Code.
- Python: 3.11.9.
- Project path: D:\FinAll-Hackathon\financial-intelligence
- Existing virtual environment: .venv
- Installed dependencies: Pydantic v2, NumPy, Pandas and Pytest.
- All installed imports have been verified successfully.
- No shared GitHub repository exists yet.

Inspect the actual project and environment before modifying files.

Use .venv\Scripts\python.exe for Python commands.

Preserve the existing environment and valid files.

Initialize local Git and create an appropriate .gitignore only if not already present.

### 3. PRODUCT MISSION

Build an adaptive financial expert system that makes financial management and access to financing more accessible to entrepreneurs with irregular or seasonal incomes.

The platform must help users:

- Understand their financial situation.
- Separate personal and professional financial activities.
- Understand business profitability and cash flow.
- Manage irregular revenues.
- Organize expenses and financial commitments.
- Automatically obtain personalized allocation proposals.
- Build financial reserves.
- Anticipate financial difficulties.
- Evaluate their credit readiness.
- Understand credit affordability.
- Simulate investments.
- Improve their financial behavior.
- Build a dynamic financial identity.
- Obtain understandable recommendations in French and Tunisian Arabic.

### 4. SUPPORTED ECONOMIC PROFILES

Support at least two high-level economic segments:

- IRREGULAR_INCOME
- AGRICULTURE

Support extensible economic sectors:

- Home-based entrepreneurs.
- Pastry businesses.
- Tailoring.
- Artisans.
- Retail stores.
- Freelancers.
- Independent service providers.
- Adult students with occasional income.
- Independent drivers.
- Hairdressers.
- Agricultural entrepreneurs.
- Recently established businesses.
- Other customizable activities.

Do not hardcode financial calculations for these occupations.

Use extensible sector templates and generic financial contracts.

Every user must be able to define their own economic characteristics, expenses, income frequencies, obligations, financial goals and business cycles.

### 5. AI STRATEGY — NO TRAINING DATASET

Do NOT train machine-learning models during this MVP.

Do NOT generate large synthetic datasets.

Implement a hybrid financial expert system using:

- Explainable rule-based intelligence.
- Multi-criteria financial evaluation.
- Context-aware economic strategies.
- Financial feature engineering.
- Statistical forecasting.
- Constrained resource allocation.
- Cash-flow modeling.
- Counterfactual simulations.
- Stress testing.
- Personalized recommendations.

Use small fictional profiles only for testing and demonstration.

The engine must calculate results for new valid profiles that were never previously encountered.

Do not hardcode demonstration scores or outputs.

Do not describe heuristic credit scores as validated probabilities of default.

Prepare interfaces for future ML-based strategies without implementing unnecessary training infrastructure.

### 6. ADAPTIVE ECONOMIC ONBOARDING

Implement a dynamic questionnaire engine.

Collect basic information and separate identity information from scoring features.

Understand:

- Business sector and activity.
- Business maturity.
- Revenue sources.
- Income frequency.
- Income variability.
- Operating cycle.
- Payment delays.
- Customer concentration.
- Production costs.
- Fixed costs.
- Variable costs.
- Mixed costs.
- Seasonal costs.
- Exceptional costs.
- Personal essential expenses.
- Existing financial obligations.
- Savings.
- Cash reserves.
- Inventory requirements.
- Business investments.
- Financial objectives.
- Financing needs.

Generate sector-specific questions dynamically.

Support conditional questions based on previous answers.

Support custom expense categories and custom financial obligations.

Support draft profiles and incomplete onboarding.

Never replace missing financial values with zero automatically.

Never invent financial charges, taxes or legal obligations.

Support agricultural production calendars, planting periods, harvest periods and inter-harvest expenses.

### 7. UNIVERSAL FINANCIAL DATA CONTRACTS

Implement Pydantic v2 contracts including:

- EntrepreneurProfile
- BusinessProfile
- IncomeSource
- EconomicCycle
- CostItem
- FinancialObligation
- FinancialGoal
- FinancialTransaction
- WalletSnapshot
- WalletEnvelope
- FinancialProfile
- FinancialHistory
- FinancingTerms
- AssessmentContext

Use UUID v4 identifiers.

Use integer millimes for all monetary fields.

Use the _millimes suffix for monetary fields.

One TND equals 1000 millimes.

Use Decimal or integer arithmetic for financial calculations requiring exact rounding.

Support explicit dates, periods, currency and data provenance.

Distinguish actual, declared, estimated, verified and fictional information.

Distinguish business receipts from:

- Wallet recharges.
- Internal transfers.
- Personal transfers.
- Loans.
- Refunds.
- Gifts.
- Other non-operating inflows.

Avoid double counting.

Distinguish profit, operating cash flow, personal withdrawals, debt service, capital expenditure, inventory purchases and cost of goods sold.

### 8. FINANCIAL DNA AND FEATURE ENGINEERING

Implement a reusable financial feature pipeline.

Calculate indicators such as:

- Business revenue.
- Operating expenses.
- Operating surplus.
- Operating margin when the necessary accounting information is available.
- Net cash flow.
- Disposable cash flow after essential obligations.
- Income variability.
- Income regularity.
- Income concentration.
- Average available balance.
- Savings behavior.
- Financial reserves.
- Liquidity coverage.
- Debt burden.
- Repayment capacity.
- Repayment behavior.
- Late payments.
- History duration.
- Seasonal income patterns.
- Cash runway.
- Financial resilience.

Generate six Financial DNA dimensions:

1. Income Stability.
2. Cash Flow Health.
3. Savings Behavior.
4. Repayment Capacity.
5. Financial Discipline.
6. Financial Resilience.

Return normalized dimension scores only when sufficient supporting data exists.

Provide explanations, missing features, data quality and observation windows.

Avoid penalizing agricultural users solely because they have months without income.

### 9. DUAL SCORING ENGINE

Implement two independent financial scores.

#### 9.1 Alternative Credit Score

Assess heuristic credit risk using configurable criteria.

Consider:

- Sustainable repayment capacity.
- Existing debt burden.
- Income stability contextualized by economic cycles.
- Available liquidity.
- Repayment history.
- Financial resilience.
- Business maturity when economically relevant.

Support separate irregular-income and agriculture strategies.

Return:

- Score from 0 to 100, or null.
- Assessment status.
- Risk indicators.
- Strengths.
- Weaknesses.
- Feature contributions.
- Data coverage.
- Uncertainty.
- Reason codes.
- Recommendations.

Do not treat the result as a validated probability of default.

Do not automatically approve or reject loans.

Evaluate affordability separately using the requested amount, total financing costs, repayment schedule and available financial capacity.

#### 9.2 Financial Health Score

Evaluate business financial health independently from credit eligibility.

Consider:

- Operating profitability when measurable.
- Cash-flow health.
- Liquidity.
- Expense management.
- Savings.
- Resilience.
- Sustainability of existing financial obligations.

Use configurable, documented and versioned heuristic weights.

Do not require the user to apply for a loan to receive a financial health assessment.

Explain every score contribution.

### 10. CREDIT READINESS ENGINE

Evaluate whether enough information exists to perform a useful credit assessment.

Identify:

- Missing financial evidence.
- Incomplete history.
- Unknown expenses.
- Missing financing terms.
- Unverified obligations.
- Required supporting documents when supplied by partners.

Separate credit readiness, credit risk and repayment affordability.

Generate personalized actions to improve readiness.

Do not penalize cold-start entrepreneurs automatically.

### 11. MONEY AUTOPILOT

Implement a generic constrained financial allocation engine.

Trigger allocation proposals after eligible confirmed business receipts.

Use:

- Actual available balance.
- Eligible incoming amount.
- Outstanding obligations.
- Existing funded envelopes.
- Payment due dates.
- Operating expenses.
- Minimum working capital.
- Essential personal needs.
- Debt repayments.
- Seasonal reserves.
- Emergency savings.
- Financial objectives.
- User-defined priorities.

Never allocate using universal fixed percentages.

Use dynamic priorities and documented deterministic allocation rules.

Conserve the exact monetary amount in integer millimes.

Never produce negative allocations.

Never allocate more than available eligible funds.

Avoid funding the same obligation twice.

Identify uncovered obligations and liquidity deficits.

Provide a proposal identifier, source transaction identifier, calculation timestamp and version.

Repeated processing of the same event must not cause duplicate financial effects.

Return allocation proposals only.

Actual execution requires Wallet Core authorization, idempotency, concurrency protection and user confirmation.

### 12. FINANCIAL FORECASTING

Implement short-, medium- and long-term forecasting.

Support:

- 7 days.
- 30 days.
- 3 months.
- 6 months.
- 12 months.
- Custom agricultural cycles.

Use observed history when available.

Choose appropriate simple statistical baselines according to data availability.

Support moving averages, robust historical summaries and seasonal baselines when justified.

Do not extrapolate daily patterns from monthly data as if observed.

When history is insufficient, return explicit scenario-based projections or insufficient-data status.

Forecast:

- Income.
- Expenses.
- Available cash.
- Upcoming obligations.
- Savings growth.
- Potential liquidity deficits.
- Goal completion dates.

Distinguish forecasts, assumptions and scenarios.

Do not fabricate confidence intervals.

### 13. PREDICTIVE FINANCIAL RISK ENGINE

Identify financial warning signals such as:

- Upcoming cash-flow deficits.
- Excessive debt burden.
- Low cash reserves.
- Income instability.
- Concentration of revenue sources.
- Increasing operating costs.
- Upcoming repayment difficulties.
- Seasonal liquidity gaps.
- Delayed customer payments.

Generate:

- Risk type.
- Severity.
- Estimated time horizon when supported.
- Supporting evidence.
- Explanation.
- Preventive recommendation.

Support configurable warning thresholds.

Avoid unsupported claims of future certainty.

### 14. FINANCIAL DIGITAL TWIN

Build an individualized financial simulation engine.

Represent the user's current financial situation and simulate future economic decisions.

Support:

- Baseline without new financing.
- New business investment.
- New credit.
- Alternative repayment durations.
- Seasonal repayment schedules.
- Revenue reduction.
- Operating cost increase.
- Customer payment delay.
- Unexpected expenses.
- Harvest loss.
- Increased business revenue.
- Self-financed investment.
- Savings-based financing alternatives.

Include configurable stress scenarios such as revenue reduction of 20% and cost increase of 15%.

These are scenario parameters, not universal economic predictions.

Calculate:

- Future cash-flow schedule.
- Financing repayment schedule.
- Total repayment.
- Residual liquidity.
- Potential cash shortfalls.
- Repayment sustainability.
- Investment break-even when sufficient data exists.
- Savings-based alternatives.
- Comparison of scenarios.

Use actual financing fees and insurance amounts supplied by the user or financing partner.

Never invent loan interest rates or legal lending conditions.

### 15. EXPLAINABLE FINANCIAL INTELLIGENCE

Every assessment must be understandable.

Implement:

- Feature contribution explanations.
- Reason codes.
- Score breakdown.
- Assumptions.
- Missing information.
- Data coverage.
- Warnings.
- Financial recommendations.
- Engine version.
- Calculation timestamp.

Generate counterfactual suggestions showing which plausible financial improvements could change an assessment.

Do not guarantee that improving a score leads to financing approval.

### 16. AI ACCOUNTANT

Create an assistant interface that consumes structured financial results.

Support French and Tunisian Arabic.

The assistant should explain:

- Current financial health.
- Credit affordability.
- Spending patterns.
- Allocation recommendations.
- Savings objectives.
- Financial risks.
- Investment scenarios.

Implement a deterministic explanation fallback that works without an external LLM.

Keep a separate optional provider interface for future GenAI integration.

Do not require an API key for the local MVP.

Clearly distinguish template-generated explanations from genuine LLM-based conversation.

Never allow the assistant to fabricate financial numbers, execute transactions or modify scores.

### 17. FINANCIAL PASSPORT

Create a dynamic financial passport aggregating:

- Business profile summary.
- Financial DNA.
- Financial Health Score.
- Alternative Credit Score.
- Credit readiness.
- Data coverage.
- Financial strengths.
- Financial vulnerabilities.
- Savings behavior.
- Current goals.
- Financial history summaries.
- Personalized improvement recommendations.

Support serializable structured output for the frontend.

Do not expose sensitive financial information without authorization in the future shared backend.

### 18. DEMONSTRATION APPLICATION

Create a lightweight functional local web demonstration.

Use FastAPI and a simple HTML/CSS/JavaScript interface, with minimal additional dependencies.

This is a temporary development and demonstration interface, not a replacement for the teammate's production frontend.

The demo must allow a user to:

1. Create an arbitrary new financial profile.
2. Select an economic activity or define a custom activity.
3. Complete a dynamic onboarding questionnaire.
4. Add, remove and modify expenses.
5. Add income sources.
6. Define financial obligations.
7. Define savings and investment goals.
8. Add simulated transactions.
9. Obtain Financial DNA.
10. Obtain both financial scores.
11. Obtain credit readiness.
12. Simulate an incoming commercial payment.
13. Generate a Money Autopilot proposal.
14. Visualize financial forecasts.
15. Visualize financial warnings.
16. Compare investment and financing scenarios.
17. Access the financial explanation assistant.
18. View the Financial Passport.

All results must come from the actual Python financial engine.

Do not create static fake charts or hardcoded score responses.

Use clearly labeled local demonstration storage.

Allow fictional preloaded profiles and entirely new user-created profiles.

Do not require real financial information or external services.

### 19. API AND TEAM INTEGRATION

Respect the team's planned architecture:

- Python 3.11.
- FastAPI.
- PostgreSQL 16.
- SQLAlchemy.
- Centralized Alembic.
- UUID v4.
- TND.
- BIGINT millimes.
- JWT and RBAC.
- Consent and audit.
- Modular monolith.

The shared backend does not exist locally yet.

Keep the financial engine independent of persistence and authentication.

Create replaceable adapters.

Provide proposed REST contracts under /api/v1/scoring for:

- Onboarding questionnaire.
- Financial profile assessment.
- Financial DNA.
- Credit evaluation.
- Financial health.
- Credit readiness.
- Allocation proposals.
- Forecasts.
- Risks.
- Simulations.
- Explanations.
- Financial passport.

Document request and response examples.

Future authenticated user identity must come from the shared backend, not untrusted user-provided identifiers.

The local demo is not production-secure and must be labeled accordingly.

Do not create a competing production Wallet Core, ledger, credit disbursement system or authentication system.

### 20. SECURITY AND RESPONSIBLE FINANCE

Never use protected or sensitive identity attributes as automatic credit-scoring criteria.

Keep identity information separate from financial features.

Do not expose secrets.

Do not commit .env files or real financial records.

Validate all incoming data.

Do not execute real financial transactions.

Do not automatically approve or reject credit.

Document all heuristic assumptions and limitations.

The credit partner retains responsibility for actual lending decisions.

### 21. PROJECT ARCHITECTURE

Use an appropriate lightweight modular architecture:

- scoring/schemas.py
- scoring/config.py
- scoring/onboarding/
- scoring/features/
- scoring/strategies/
- scoring/engines/
- scoring/readiness/
- scoring/allocation/
- scoring/forecasting/
- scoring/risk/
- scoring/simulation/
- scoring/explainability/
- scoring/assistant/
- scoring/passport/
- scoring/service.py
- api/
- demo/
- tests/
- fixtures/
- docs/
- AGENTS.md
- README.md
- requirements.txt
- .gitignore

Avoid excessive abstractions.

Prefer pure, deterministic and testable financial functions.

### 22. TESTING STRATEGY

Create diverse fictional fixtures representing:

- Home pastry business.
- Seasonal agriculture.
- Tailoring.
- Retail shop.
- Freelance activity.
- Adult student with irregular income.
- New entrepreneur without sufficient history.
- Entrepreneur with negative cash flow.
- Over-indebted entrepreneur.
- Entrepreneur with strong financial reserves.
- Custom activity not present in sector templates.

Fixtures must never determine actual application behavior.

Test arbitrary user-created profiles.

Include tests for:

- Schema validation.
- Missing data.
- Zero income.
- Negative cash flow.
- Monetary conservation.
- Transaction classification.
- Duplicate transaction events.
- Fixed and variable costs.
- Seasonal cash flow.
- Credit affordability.
- Score bounds.
- Score explainability.
- Financing schedule rounding.
- Unseen sectors.
- Cold-start behavior.
- Allocation shortages.
- Forecast limitations.
- Scenario comparison.
- API validation.
- End-to-end user workflow.

Use Pytest and report actual test execution results.

### 23. IMPLEMENTATION ORDER

This document describes the COMPLETE target application.

Implement progressively in the following order:

Phase A:
- Inspect environment.
- Initialize repository foundations.
- Create AGENTS.md containing the complete project specification.
- Create project structure.
- Implement financial contracts.
- Implement adaptive onboarding.
- Implement financial feature calculations.
- Create a minimum functional local web interface for entering arbitrary profiles and displaying calculated financial summaries.
- Implement tests.

Phase B:
- Financial DNA.
- Alternative Credit Scoring.
- Financial Health Scoring.
- Credit Readiness.
- Explainability.

Phase C:
- Money Autopilot.
- Transaction event integration contracts.
- Risk Engine.

Phase D:
- Financial Forecasting.
- Financial Digital Twin.
- Scenario comparison.

Phase E:
- Financial Passport.
- AI Accountant fallback.
- Complete local demonstration interface.
- API integration contracts.
- End-to-end tests.

Each phase must build on the previous phase without unnecessary rewrites.

Do not mark any placeholder feature as implemented.

### 24. HISTORICAL PHASE A CHECKPOINT

The following Phase A requirements were used for the original checkpoint. Follow the current execution order above when continuing development.

Do not merely provide an architecture proposal or code snippets.

Create the actual files in the current workspace.

Install only necessary missing dependencies using the existing virtual environment.

Run the tests.

Provide the exact command needed to start the local application.

Report:

- Created and modified files.
- Implemented functionality.
- Actual test results.
- Application launch instructions.
- Limitations.
- Integration decisions requiring teammate validation.
- Remaining phases.

The Phase A checkpoint was followed by Phase B and the unified implementation.

The final objective remains the COMPLETE adaptive financial intelligence application described in this master specification, not a single-case financial calculator.

Do not push or merge Git branches automatically.
