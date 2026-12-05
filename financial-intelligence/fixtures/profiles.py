from datetime import date

from scoring.schemas import (
    AssessmentContext, BusinessProfile, Contract, CostBehavior, CostItem, CostPurpose, DatePeriod,
    EconomicCycle, FinancialGoal, FinancialHistory, FinancialObligation, FinancialProfile,
    FinancialTransaction, Frequency, HistoryCoverage, HistoryStream, IncomeSource, ObligationPayment,
    OperatingStatement, Provenance, Segment, TransactionKind, WalletSnapshot,
)
from scoring.service import AssessmentRequest


class FictionalProfile(Contract):
    key: str
    label: str
    data: AssessmentRequest


FICTIONAL = Provenance.FICTIONAL
OBSERVATION = DatePeriod(start=date(2026, 1, 1), end=date(2026, 6, 30))
K = TransactionKind


def fictional_profiles() -> list[FictionalProfile]:
    cases = (
        ("pastry", "Pâtisserie Les Amandes", "pastry", "Pâtisserie à domicile", 950_000, 310_000, 40_000, 650_000),
        ("farm", "Ferme du Vallon", "agriculture", "Cultures maraîchères", 3_900_000, 360_000, 70_000, 940_000),
        ("tailor", "Atelier du Fil", "tailoring", "Couture sur mesure", 820_000, 210_000, 20_000, 500_000),
        ("retail", "Épicerie du Jardin", "retail", "Commerce alimentaire", 1_900_000, 640_000, 140_000, 1_550_000),
        ("freelancer", "Studio Nacre", "freelance", "Design indépendant", 1_550_000, 240_000, 0, 2_650_000),
        ("student", "Soutien Scolaire Atlas", "student", "Soutien scolaire occasionnel", 350_000, 30_000, 0, 160_000),
        ("new", "Atelier en création", "new_business", "Objets décoratifs", None, None, None, None),
        ("negative", "Livraisons du Parc", "driver", "Livraison indépendante", 510_000, 640_000, 20_000, 35_000),
        ("debt", "Salon du Jasmin", "hairdresser", "Coiffure", 1_220_000, 440_000, 620_000, 80_000),
        ("reserves", "Atelier de la Dune", "artisan", "Céramique", 1_620_000, 370_000, 60_000, 13_750_000),
        ("custom", "Archives Nomades", "digitisation_mobile", "Numérisation mobile d’archives", 880_000, 210_000, 0, 740_000),
    )
    profiles = []
    for key, label, sector, activity, revenue, expense, debt, reserve in cases:
        seasonal = sector == "agriculture"
        known = revenue is not None
        source = IncomeSource(
            label="Ventes ou prestations", provenance=FICTIONAL,
            frequency=Frequency.SEASONAL if seasonal else Frequency.IRREGULAR,
        )
        business = BusinessProfile(
            sector=sector, activity=activity,
            segment=Segment.AGRICULTURE if seasonal else Segment.IRREGULAR_INCOME,
            started_on=date(2026, 6, 12) if not known else date(2023, 7, 10),
            income_frequency=source.frequency, income_sources=[source],
        )
        if seasonal:
            business.economic_cycles = [
                EconomicCycle(
                    label=f"Cycle {month}", provenance=FICTIONAL,
                    planting_period=DatePeriod(start=date(2026, month - 1, 3), end=date(2026, month - 1, 12)),
                    harvest_period=DatePeriod(start=date(2026, month, 10), end=date(2026, month, 27)),
                    inter_harvest_expenses_millimes=expense,
                )
                for month in (3, 6)
            ]
        profile = FinancialProfile(
            provenance=FICTIONAL, business=business,
            costs=[
                CostItem(label="Activité", category="Charges courantes", provenance=FICTIONAL,
                         purpose=CostPurpose.BUSINESS_OPERATING, behavior=CostBehavior.VARIABLE,
                         frequency=Frequency.MONTHLY, amount_millimes=expense),
                CostItem(label="Besoins du foyer", category="Dépenses essentielles", provenance=FICTIONAL,
                         purpose=CostPurpose.PERSONAL_ESSENTIAL, behavior=CostBehavior.FIXED,
                         frequency=Frequency.MONTHLY, amount_millimes=150_000 if known else None),
            ],
            goals=[FinancialGoal(label="Réserve d’urgence", category="Épargne", provenance=FICTIONAL,
                                 target_millimes=1_200_000, saved_millimes=reserve)],
        )
        history = FinancialHistory()
        if known:
            for month in (1, 2, 3, 4, 5, 6):
                entries = [(K.OPERATING_EXPENSE, expense), (K.PERSONAL_ESSENTIAL, 150_000)]
                if not seasonal or month in (3, 6):
                    entries.append((K.BUSINESS_RECEIPT, revenue * (7 + month) // 10))
                if debt:
                    entries.append((K.DEBT_REPAYMENT, debt))
                if month == 6 and reserve:
                    entries.append((K.SAVINGS_DEPOSIT, min(reserve, 25_000)))
                for kind, amount in entries:
                    history.transactions.append(FinancialTransaction(
                        kind=kind, amount_millimes=amount, occurred_on=date(2026, month, 15), provenance=FICTIONAL,
                        income_source_id=source.id if kind == K.BUSINESS_RECEIPT else None,
                        counterparty_key=f"client-{month % 3 + 1}" if kind == K.BUSINESS_RECEIPT else None,
                    ))
            history.coverage = [HistoryCoverage(period=OBSERVATION, streams=set(HistoryStream), provenance=FICTIONAL)]
            history.wallet_snapshots = [WalletSnapshot(
                as_of=OBSERVATION.end, provenance=FICTIONAL,
                available_balance_millimes=reserve // 2, reserve_millimes=reserve,
            )]
            if key == "pastry":
                history.operating_statements = [OperatingStatement(
                    period=OBSERVATION, net_revenue_millimes=revenue * 63 // 10,
                    operating_expenses_millimes=720_000, cost_of_goods_sold_millimes=1_140_000, provenance=FICTIONAL,
                )]
            if debt:
                obligation = FinancialObligation(
                    label="Prêt matériel", category="Emprunt", installment_millimes=debt,
                    outstanding_millimes=debt * 4, is_debt=True, frequency=Frequency.MONTHLY,
                    next_due_on=date(2026, 7, 15), provenance=FICTIONAL,
                )
                profile.obligations.append(obligation)
                history.obligation_payments = [ObligationPayment(
                    obligation_id=obligation.id, due_on=date(2026, 6, 15), provenance=FICTIONAL,
                    paid_on=date(2026, 6, 22) if key == "debt" else date(2026, 6, 15),
                )]
        profiles.append(FictionalProfile(
            key=key, label=label, data=AssessmentRequest(
                profile=profile, history=history,
                context=AssessmentContext(as_of=OBSERVATION.end, observation_period=OBSERVATION),
            ),
        ))
    return profiles
