from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import uuid4

from pydantic import UUID4, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from scoring.config import MAX_MILLIMES


Millimes = Annotated[int, Field(strict=True, ge=0, le=MAX_MILLIMES)]
PositiveMillimes = Annotated[int, Field(strict=True, gt=0, le=MAX_MILLIMES)]
SignedMillimes = Annotated[int, Field(strict=True, ge=-MAX_MILLIMES - 1, le=MAX_MILLIMES)]
Rate = Annotated[Decimal, Field(ge=0, le=1)]
Count = Annotated[int, Field(strict=True, ge=0)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Record(Contract):
    id: UUID4 = Field(default_factory=uuid4)


class Provenance(StrEnum):
    ACTUAL = "actual"
    DECLARED = "declared"
    ESTIMATED = "estimated"
    VERIFIED = "verified"
    FICTIONAL = "fictional"


class FinancialRecord(Record):
    provenance: Provenance
    currency: Literal["TND"] = "TND"


class Segment(StrEnum):
    IRREGULAR_INCOME = "IRREGULAR_INCOME"
    AGRICULTURE = "AGRICULTURE"


class Frequency(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    ANNUAL = "annual"
    SEASONAL = "seasonal"
    IRREGULAR = "irregular"
    ONE_OFF = "one_off"


class DatePeriod(Contract):
    start: date
    end: date

    @model_validator(mode="after")
    def ordered_dates(self) -> Self:
        if self.start > self.end:
            raise ValueError("period start must be on or before its end")
        return self

    def includes(self, day: date) -> bool:
        return self.start <= day <= self.end

    def contains(self, period: "DatePeriod") -> bool:
        return self.includes(period.start) and self.includes(period.end)


class EntrepreneurProfile(Record):
    """Identity information. The feature pipeline does not consume it."""

    display_name: Label | None = None


class IncomeSource(FinancialRecord):
    label: Label
    frequency: Frequency | None = None
    expected_amount_millimes: Millimes | None = None
    next_receipt_on: date | None = None
    payment_delay_days: Count | None = None


class EconomicCycle(FinancialRecord):
    label: Label
    period: DatePeriod | None = None
    planting_period: DatePeriod | None = None
    harvest_period: DatePeriod | None = None
    inter_harvest_expenses_millimes: Millimes | None = None

    @model_validator(mode="after")
    def valid_cycle_periods(self) -> Self:
        for stage in (self.planting_period, self.harvest_period):
            if stage and self.period and not self.period.contains(stage):
                raise ValueError("planting and harvest periods must fit within the production cycle")
        if self.planting_period and self.harvest_period:
            if self.planting_period.end > self.harvest_period.start:
                raise ValueError("planting must end on or before the start of harvest")
        return self


class BusinessProfile(Record):
    segment: Segment
    activity: Label | None = None
    sector: Label | None = None
    started_on: date | None = None
    income_frequency: Frequency | None = None
    income_variability: Literal["low", "moderate", "high"] | None = None
    primary_customer_share: Rate | None = None
    payment_delay_days: Count | None = None
    operating_cycle_days: Count | None = None
    tracks_inventory: bool | None = None
    requires_financing: bool | None = None
    financing_need_millimes: Millimes | None = None
    income_sources: list[IncomeSource] = Field(default_factory=list)
    economic_cycles: list[EconomicCycle] = Field(default_factory=list)


class CostBehavior(StrEnum):
    FIXED = "fixed"
    VARIABLE = "variable"
    MIXED = "mixed"
    SEASONAL = "seasonal"
    EXCEPTIONAL = "exceptional"


class CostPurpose(StrEnum):
    BUSINESS_OPERATING = "business_operating"
    PERSONAL_ESSENTIAL = "personal_essential"
    INVENTORY = "inventory"
    CAPITAL_INVESTMENT = "capital_investment"


class CostItem(FinancialRecord):
    label: Label
    category: Label
    purpose: CostPurpose
    behavior: CostBehavior
    amount_millimes: Millimes | None = None
    fixed_component_millimes: Millimes | None = None
    variable_component_millimes: Millimes | None = None
    frequency: Frequency | None = None
    due_on: date | None = None
    period: DatePeriod | None = None
    linked_obligation_id: UUID4 | None = None
    flexible_for_allocation: bool = False

    @model_validator(mode="after")
    def validate_components(self) -> Self:
        components = (self.fixed_component_millimes, self.variable_component_millimes)
        if self.behavior != CostBehavior.MIXED and any(value is not None for value in components):
            raise ValueError("cost components are only valid for mixed costs")
        known_total = sum(value for value in components if value is not None)
        if known_total > MAX_MILLIMES:
            raise ValueError("cost components exceed the millimes limit")
        if self.amount_millimes is not None:
            if known_total > self.amount_millimes:
                raise ValueError("cost components exceed the stated total")
            if all(value is not None for value in components) and known_total != self.amount_millimes:
                raise ValueError("mixed cost components must match the stated total")
        return self

    def known_amount_millimes(self) -> int | None:
        if self.amount_millimes is not None:
            return self.amount_millimes
        if self.fixed_component_millimes is not None and self.variable_component_millimes is not None:
            return self.fixed_component_millimes + self.variable_component_millimes
        return None


class FinancialObligation(FinancialRecord):
    label: Label
    category: Label
    is_debt: bool | None = None
    outstanding_millimes: Millimes | None = None
    installment_millimes: Millimes | None = None
    next_due_on: date | None = None
    frequency: Frequency | None = None
    priority: Annotated[int, Field(strict=True, ge=1, le=5)] | None = None


class FinancialGoal(FinancialRecord):
    label: Label
    category: Label
    target_millimes: Millimes | None = None
    saved_millimes: Millimes | None = None
    target_on: date | None = None
    priority: Annotated[int, Field(strict=True, ge=1, le=5)] | None = None


class TransactionKind(StrEnum):
    BUSINESS_RECEIPT = "business_receipt"
    CUSTOMER_REFUND = "customer_refund"
    OPERATING_EXPENSE = "operating_expense"
    INVENTORY_PURCHASE = "inventory_purchase"
    CAPITAL_EXPENDITURE = "capital_expenditure"
    PERSONAL_ESSENTIAL = "personal_essential"
    PERSONAL_WITHDRAWAL = "personal_withdrawal"
    DEBT_REPAYMENT = "debt_repayment"
    LOAN_DISBURSEMENT = "loan_disbursement"
    WALLET_RECHARGE = "wallet_recharge"
    WALLET_WITHDRAWAL = "wallet_withdrawal"
    INTERNAL_TRANSFER = "internal_transfer"
    PERSONAL_TRANSFER_IN = "personal_transfer_in"
    PERSONAL_TRANSFER_OUT = "personal_transfer_out"
    REFUND_RECEIVED = "refund_received"
    GIFT_RECEIVED = "gift_received"
    OTHER_INFLOW = "other_inflow"
    OTHER_OUTFLOW = "other_outflow"
    SAVINGS_DEPOSIT = "savings_deposit"
    SAVINGS_RELEASE = "savings_release"


class TransactionStatus(StrEnum):
    CONFIRMED = "confirmed"
    PENDING = "pending"
    REVERSED = "reversed"


class FinancialTransaction(FinancialRecord):
    kind: TransactionKind
    amount_millimes: PositiveMillimes
    occurred_on: date
    status: TransactionStatus = TransactionStatus.CONFIRMED
    label: Label | None = None
    income_source_id: UUID4 | None = None
    # An opaque reference to group customer receipts, never a name or account number.
    counterparty_key: Label | None = None


class WalletEnvelope(FinancialRecord):
    label: Label
    category: Label
    funded_millimes: Millimes | None = None
    target_millimes: Millimes | None = None
    obligation_id: UUID4 | None = None
    goal_id: UUID4 | None = None
    cost_item_id: UUID4 | None = None


class WalletSnapshot(FinancialRecord):
    as_of: date
    available_balance_millimes: Millimes | None = None
    reserve_millimes: Millimes | None = None
    envelopes: list[WalletEnvelope] = Field(default_factory=list)


class FinancialProfile(FinancialRecord):
    entrepreneur: EntrepreneurProfile = Field(default_factory=EntrepreneurProfile)
    business: BusinessProfile
    costs: list[CostItem] = Field(default_factory=list)
    obligations: list[FinancialObligation] = Field(default_factory=list)
    obligations_disclosed: bool | None = None
    goals: list[FinancialGoal] = Field(default_factory=list)
    sector_details: dict[Label, bool | Count | Note] = Field(default_factory=dict)

    @model_validator(mode="after")
    def unique_profile_records(self) -> Self:
        for records in (
            self.costs, self.obligations, self.goals,
            self.business.income_sources, self.business.economic_cycles,
        ):
            if len({record.id for record in records}) != len(records):
                raise ValueError("profile collections require unique record IDs")
        return self


class HistoryStream(StrEnum):
    REVENUE = "revenue"
    OPERATING_CASH = "operating_cash"
    PERSONAL_ESSENTIALS = "personal_essentials"
    DEBT_SERVICE = "debt_service"
    WALLET_CASH = "wallet_cash"
    SAVINGS_TRANSFERS = "savings_transfers"


class HistoryCoverage(FinancialRecord):
    period: DatePeriod
    streams: Annotated[set[HistoryStream], Field(min_length=1)]


class OperatingStatement(FinancialRecord):
    period: DatePeriod
    net_revenue_millimes: SignedMillimes | None = None
    operating_expenses_millimes: Millimes | None = None
    cost_of_goods_sold_millimes: Millimes | None = None


class ObligationPayment(FinancialRecord):
    obligation_id: UUID4 | None = None
    due_on: date
    paid_on: date | None = None
    outstanding: bool | None = None

    @model_validator(mode="after")
    def consistent_status(self) -> Self:
        if self.paid_on and self.outstanding is True:
            raise ValueError("a completed payment cannot be outstanding")
        return self


class FinancialHistory(Contract):
    transactions: list[FinancialTransaction] = Field(default_factory=list)
    coverage: list[HistoryCoverage] = Field(default_factory=list)
    wallet_snapshots: list[WalletSnapshot] = Field(default_factory=list)
    operating_statements: list[OperatingStatement] = Field(default_factory=list)
    obligation_payments: list[ObligationPayment] = Field(default_factory=list)

    @model_validator(mode="after")
    def normalize_history(self) -> Self:
        transactions: dict[UUID4, FinancialTransaction] = {}
        for transaction in self.transactions:
            previous = transactions.get(transaction.id)
            if previous is not None and previous != transaction:
                raise ValueError("conflicting entries for the same transaction ID")
            transactions[transaction.id] = transaction
        self.transactions = list(transactions.values())
        for records, key in (
            (self.wallet_snapshots, lambda record: record.as_of),
            (self.operating_statements, lambda record: (record.period.start, record.period.end)),
            (self.obligation_payments, lambda record: record.id),
        ):
            if len({key(record) for record in records}) != len(records):
                raise ValueError("wallet dates, statement periods and payment IDs must be unique")
        recorded_installments = [
            (payment.obligation_id, payment.due_on) for payment in self.obligation_payments
            if payment.obligation_id is not None
        ]
        if len(set(recorded_installments)) != len(recorded_installments):
            raise ValueError("an obligation can have only one payment outcome per due date")
        return self


class FinancingInstallment(Contract):
    due_on: date
    amount_millimes: PositiveMillimes


class FinancingTerms(FinancialRecord):
    principal_millimes: PositiveMillimes | None = None
    financing_cost_millimes: Millimes | None = None
    fees_millimes: Millimes | None = None
    insurance_millimes: Millimes | None = None
    disbursed_on: date | None = None
    installments: list[FinancingInstallment] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent_installments(self) -> Self:
        if any(a.due_on >= b.due_on for a, b in zip(self.installments, self.installments[1:])):
            raise ValueError("installment dates must be strictly increasing")
        if self.installments and self.disbursed_on and self.installments[0].due_on < self.disbursed_on:
            raise ValueError("installments cannot precede disbursement")
        costs = (self.principal_millimes, self.financing_cost_millimes, self.fees_millimes, self.insurance_millimes)
        if self.installments and all(cost is not None for cost in costs):
            expected = sum(cost for cost in costs if cost is not None)
            if sum(item.amount_millimes for item in self.installments) != expected:
                raise ValueError("installments must sum to the principal and all stated financing costs")
        return self


class PartnerDocument(Contract):
    code: Label
    label: Label
    status: Literal["missing", "submitted", "verified"] = "missing"


class AssessmentContext(Contract):
    as_of: date
    observation_period: DatePeriod
    currency: Literal["TND"] = "TND"

    @model_validator(mode="after")
    def window_ends_by_assessment(self) -> Self:
        if self.observation_period.end > self.as_of:
            raise ValueError("the observation period cannot end after the assessment date")
        return self
