"""Fictional wallet state and exact allocation proposals."""
from collections import OrderedDict
from datetime import date
from threading import RLock
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import UUID4, Field, PlainSerializer, model_validator

from scoring.config import MAX_MILLIMES
from scoring.features import EXTERNAL_IN, EXTERNAL_OUT
from scoring.schemas import (
    Contract, CostPurpose, FinancialTransaction, Frequency, Label, Millimes, ObligationPayment,
    PositiveMillimes, Provenance, TransactionKind, WalletSnapshot,
)
from scoring.service import AssessmentRequest


WORKSPACE_VERSION = "3.0.0"
ExactMillimes = Annotated[int, PlainSerializer(str, return_type=str, when_used="json")]
Version = Annotated[int, Field(strict=True, ge=1)]
K = TransactionKind
AllocationStrategy = Literal["due_dates", "protect_liquidity", "investment_first"]


class WorkspaceError(ValueError):
    def __init__(self, code: str, message: str, status: int = 409):
        self.code, self.status = code, status
        super().__init__(message)


class Buffers(Contract):
    working_capital_millimes: Millimes | None = None
    emergency_millimes: Millimes | None = None
    seasonal_millimes: Millimes | None = None
    income_disclosed: bool = False
    costs_disclosed: bool = False


class WorkspaceInput(Contract):
    dossier: AssessmentRequest
    opening_spendable_millimes: Millimes | None = None
    opening_reserve_millimes: Millimes | None = None
    buffers: Buffers = Field(default_factory=Buffers)


class WorkspaceUpdate(Contract):
    expected_version: Version
    dossier: AssessmentRequest
    buffers: Buffers = Field(default_factory=Buffers)
    opening_spendable_millimes: Millimes | None = None
    opening_reserve_millimes: Millimes | None = None


class SettlementReference(Contract):
    envelope_key: Annotated[str, Field(min_length=1, max_length=150)] | None = None
    obligation_id: UUID4 | None = None
    cost_item_id: UUID4 | None = None
    goal_id: UUID4 | None = None
    due_on: date | None = None

    @model_validator(mode="after")
    def validate_reference(self):
        targets = sum(item is not None for item in (self.obligation_id, self.cost_item_id, self.goal_id))
        if targets > 1 or not (targets or self.envelope_key) or (self.goal_id is not None and self.due_on is not None):
            raise ValueError("one financial target or envelope is required")
        return self


class WalletEvent(Contract):
    id: UUID4
    kind: TransactionKind
    amount_millimes: PositiveMillimes
    occurred_on: date
    status: Literal["confirmed", "pending", "reversed"] = "confirmed"
    label: Label | None = None
    settlement: SettlementReference | None = None
    refund_of_event_id: UUID4 | None = None

    @model_validator(mode="after")
    def validate_links(self):
        if self.refund_of_event_id is not None:
            if self.kind not in (K.REFUND_RECEIVED, K.CUSTOMER_REFUND) or self.settlement or self.id == self.refund_of_event_id:
                raise ValueError("refund reference must identify another payment and cannot be combined with settlement")
        if self.settlement and self.kind not in (
            K.OPERATING_EXPENSE, K.PERSONAL_ESSENTIAL, K.INVENTORY_PURCHASE, K.DEBT_REPAYMENT, K.CAPITAL_EXPENDITURE,
        ):
            raise ValueError("transaction category cannot settle an envelope")
        return self


class WalletMovement(Contract):
    key: str | None = None
    spendable_delta_millimes: ExactMillimes = 0
    envelope_delta_millimes: ExactMillimes = 0
    settled_delta_millimes: ExactMillimes = 0


class EventRequest(Contract):
    expected_version: Version
    event: WalletEvent


class Confirmation(Contract):
    expected_version: Version
    confirmed: Literal[True]


class Envelope(Contract):
    key: str
    label: str
    kind: Literal["obligation", "expense", "working_capital", "seasonal", "emergency", "goal"]
    held_millimes: ExactMillimes
    opening_millimes: ExactMillimes = 0


class FundingNeed(Contract):
    key: str
    label: str
    kind: Literal["obligation", "expense", "working_capital", "seasonal", "emergency", "goal"]
    due_on: date | None = None
    target_millimes: ExactMillimes | None
    funded_millimes: ExactMillimes
    priority: int
    reason: str
    flexible: bool = False


class Allocation(Contract):
    need: FundingNeed
    allocated_millimes: ExactMillimes
    remaining_millimes: ExactMillimes | None


class Proposal(Contract):
    id: UUID4 = Field(default_factory=uuid4)
    event_id: UUID4
    state_version: Version
    engine_version: str = WORKSPACE_VERSION
    currency: Literal["TND"] = "TND"
    eligible_millimes: ExactMillimes
    unallocated_millimes: ExactMillimes
    allocations: list[Allocation]
    strategy: AllocationStrategy = "due_dates"


class TimelineEntry(Contract):
    id: UUID4
    kind: TransactionKind
    occurred_on: date
    amount_millimes: ExactMillimes
    label: str | None
    status: str
    simulated: bool
    settlement: SettlementReference | None = None
    refund_of_event_id: UUID4 | None = None


class WalletView(Contract):
    spendable_millimes: ExactMillimes | None
    preexisting_reserve_millimes: ExactMillimes | None
    envelope_total_millimes: ExactMillimes
    total_liquid_millimes: ExactMillimes | None
    envelopes: list[Envelope]
    timeline: list[TimelineEntry]
    upcoming: list[FundingNeed]


class WorkspaceView(Contract):
    id: UUID4
    version: Version
    as_of: date
    activity: str | None
    segment: str
    wallet: WalletView
    latest_proposal: Proposal | None = None
    alternative_proposals: list[Proposal] = Field(default_factory=list)
    goal_ids: list[UUID4] = Field(default_factory=list)
    simulation: Literal[True] = True


class EventResult(Contract):
    workspace: WorkspaceView
    proposal: Proposal | None
    replay: bool
    alternatives: list[Proposal] = Field(default_factory=list)
    movement: WalletMovement | None = None


class Workspace(Contract):
    id: UUID4 = Field(default_factory=uuid4)
    version: Version = 1
    dossier: AssessmentRequest
    spendable_millimes: Millimes | None
    reserve_millimes: Millimes | None
    buffers: Buffers
    envelopes: dict[str, Envelope] = Field(default_factory=dict)
    events: dict[UUID, WalletEvent] = Field(default_factory=dict)
    accepted_events: dict[UUID, list[WalletEvent]] = Field(default_factory=dict)
    movements: dict[UUID, WalletMovement] = Field(default_factory=dict)
    proposals: dict[UUID, Proposal] = Field(default_factory=dict)
    proposal_options: dict[UUID, list[Proposal]] = Field(default_factory=dict)
    unknown_opening_holds: set[str] = Field(default_factory=set)
    confirmed_proposals: set[UUID] = Field(default_factory=set)

    @property
    def as_of(self) -> date:
        most_recent = max((event.occurred_on for event in self.events.values() if event.status == "confirmed"
                           or any(prior.status == "confirmed" for prior in self.accepted_events.get(event.id, ()))),
                          default=self.dossier.context.as_of)
        return max(self.dossier.context.as_of, most_recent)

    @property
    def envelope_total(self) -> int:
        return sum(item.held_millimes for item in self.envelopes.values())

    @property
    def total_liquid(self) -> int | None:
        if self.spendable_millimes is None or self.reserve_millimes is None:
            return None
        return self.spendable_millimes + self.reserve_millimes + self.envelope_total

    def projected_dossier(self) -> AssessmentRequest:
        """Reassess the supplied history with fictional receipts without extending coverage."""
        history = self.dossier.history
        synthetic = [
            FinancialTransaction(**event.model_dump(exclude={"settlement", "refund_of_event_id"}), provenance=Provenance.FICTIONAL)
            for event in self.events.values()
        ]
        if not any(event.status == "confirmed" for event in self.events.values()) and not any(
            event.status == "confirmed" for versions in self.accepted_events.values() for event in versions
        ):
            return self.dossier
        reserved = self.reserve_millimes
        if reserved is not None:
            reserved += sum(item.held_millimes for item in self.envelopes.values() if item.key in {"emergency", "seasonal"}
                            or item.key.startswith("reserve:"))
            if reserved > MAX_MILLIMES:
                reserved = None
        # Do not alter the source snapshots or declare a new complete window.
        snapshot = WalletSnapshot(
            as_of=self.as_of, available_balance_millimes=self.spendable_millimes,
            reserve_millimes=reserved, provenance=Provenance.FICTIONAL,
        )
        applied = net_settlements(self)
        payments = list(history.obligation_payments)
        paid_occurrences = settled_installments(self)
        obligations = []
        for obligation in self.dossier.profile.obligations:
            prefix = f"obligation:{obligation.id}:"
            paid = sum(amount for key, amount in applied.items() if key.startswith(prefix))
            outstanding = obligation.outstanding_millimes
            remaining = max(0, outstanding - paid) if outstanding is not None else None
            obligations.append(obligation.model_copy(update={"outstanding_millimes": remaining}))
            due = obligation.next_due_on
            if not due or (obligation.id, due) in paid_occurrences:
                continue
            required = obligation.installment_millimes
            if required is None and obligation.frequency == Frequency.ONE_OFF:
                required = outstanding
            if required is not None and outstanding is not None:
                required = min(required, outstanding)
            key = prefix + due.isoformat()
            if required and applied.get(key, 0) >= required:
                last = max((self.events[identifier] for identifier, item in self.movements.items()
                            if item.key == key and item.settled_delta_millimes > 0),
                           key=lambda event: (event.occurred_on, event.id))
                if not any(item.id == last.id and (item.obligation_id != obligation.id or item.due_on != due)
                           for item in payments):
                    payments = [item for item in payments if (item.obligation_id, item.due_on) != (obligation.id, due)]
                    payments.append(ObligationPayment(id=last.id, obligation_id=obligation.id, due_on=due,
                                                      paid_on=last.occurred_on, provenance=Provenance.FICTIONAL))
        return self.dossier.model_copy(update={
            "context": self.dossier.context.model_copy(update={"as_of": self.as_of}),
            "profile": self.dossier.profile.model_copy(update={"obligations": obligations}),
            "history": history.model_copy(update={
                "transactions": [*history.transactions, *synthetic],
                "obligation_payments": payments,
                "wallet_snapshots": [item for item in history.wallet_snapshots if item.as_of != snapshot.as_of] + [snapshot],
            }),
        })


def _held(state: Workspace, key: str) -> int:
    envelope = state.envelopes.get(key)
    return envelope.held_millimes if envelope else 0


def net_settlements(state: Workspace) -> dict[str, int]:
    settlements: dict[str, int] = {}
    for entry in state.movements.values():
        if entry.key is not None:
            settlements[entry.key] = settlements.get(entry.key, 0) + entry.settled_delta_millimes
    return settlements


def goal_funding(state: Workspace, identifier: UUID, stated: int | None) -> int | None:
    key = f"goal:{identifier}"
    envelope = state.envelopes.get(key)
    if stated is None:
        return None
    applied = net_settlements(state).get(key, 0)
    if envelope is None:
        return stated + applied
    return max(stated, envelope.opening_millimes) + envelope.held_millimes - envelope.opening_millimes + applied


def settled_installments(state: Workspace) -> set[tuple[UUID, date]]:
    return {
        (item.obligation_id, item.due_on) for item in state.dossier.history.obligation_payments
        if item.obligation_id is not None and item.paid_on is not None and item.paid_on <= state.as_of
    }


def funding_needs(state: Workspace) -> list[FundingNeed]:
    profile = state.dossier.profile
    settled = settled_installments(state)
    paid = net_settlements(state)
    needs = []
    for item in profile.obligations:
        if item.outstanding_millimes == 0 or (item.id, item.next_due_on) in settled:
            continue
        due = item.next_due_on
        key = f"obligation:{item.id}:{due.isoformat()}" if due else f"obligation:{item.id}:undated"
        amount = item.installment_millimes
        if amount is None and item.frequency == Frequency.ONE_OFF:
            amount = item.outstanding_millimes
        if amount is not None and item.outstanding_millimes is not None:
            elsewhere = sum(value for occurrence, value in paid.items()
                            if occurrence.startswith(f"obligation:{item.id}:") and occurrence != key)
            amount = min(amount, max(0, item.outstanding_millimes - elsewhere))
        if amount is not None:
            amount = max(0, amount - paid.get(key, 0))
        needs.append(FundingNeed(
            key=key, label=item.label, kind="obligation", due_on=due,
            target_millimes=amount if due and key not in state.unknown_opening_holds else None,
            funded_millimes=_held(state, key), priority=item.priority or 3, reason="Échéance déclarée",
        ))
    for item in profile.costs:
        if (item.linked_obligation_id and any(obligation.id == item.linked_obligation_id for obligation in profile.obligations)):
            continue
        if item.purpose not in (CostPurpose.BUSINESS_OPERATING, CostPurpose.PERSONAL_ESSENTIAL, CostPurpose.INVENTORY):
            continue
        if item.due_on:
            key = f"expense:{item.id}:{item.due_on.isoformat()}"
            total = item.known_amount_millimes()
            needs.append(FundingNeed(
                key=key, label=item.label, kind="expense", due_on=item.due_on,
                target_millimes=max(0, total - paid.get(key, 0)) if total is not None and key not in state.unknown_opening_holds else None,
                funded_millimes=_held(state, key), priority=3,
                reason="Dépense flexible déclarée" if item.flexible_for_allocation else "Dépense essentielle planifiée",
                flexible=item.flexible_for_allocation and item.purpose != CostPurpose.PERSONAL_ESSENTIAL,
            ))
    for key, label, value in (
        ("working_capital", "Fonds de roulement", state.buffers.working_capital_millimes),
        ("seasonal", "Réserve saisonnière", state.buffers.seasonal_millimes),
        ("emergency", "Réserve d’urgence", state.buffers.emergency_millimes),
    ):
        if value is not None:
            # Existing generic reserves are applied to the emergency target once.
            baseline = state.reserve_millimes if key == "emergency" else 0
            needs.append(FundingNeed(
                key=key, label=label, kind=key, target_millimes=value if baseline is not None else None,
                funded_millimes=(baseline or 0) + _held(state, key), priority=3, reason="Réserve cible définie",
            ))
    for item in profile.goals:
        key = f"goal:{item.id}"
        needs.append(FundingNeed(
            key=key, label=item.label, kind="goal", due_on=item.target_on,
            target_millimes=item.target_millimes if item.saved_millimes is not None and key not in state.unknown_opening_holds else None,
            funded_millimes=goal_funding(state, item.id, item.saved_millimes) or 0, priority=item.priority or 3,
            reason="Objectif d’épargne déclaré",
        ))
    groups = {"obligation": 0, "expense": 0, "working_capital": 1, "seasonal": 2, "emergency": 3, "goal": 4}
    return sorted(needs, key=lambda item: (5 if item.flexible else groups[item.kind], item.due_on or date.max, -item.priority, item.key))


def _settlement_need(state: Workspace, event: WalletEvent) -> FundingNeed:
    ref = event.settlement
    needs = [item for item in funding_needs(state) if item.kind in ("obligation", "expense", "goal")]
    if ref.envelope_key is not None:
        needs = [item for item in needs if item.key == ref.envelope_key]
    for kind, identifier in (("obligation", ref.obligation_id), ("expense", ref.cost_item_id), ("goal", ref.goal_id)):
        if identifier is not None:
            key = f"{kind}:{identifier}"
            needs = [item for item in needs if item.key == key or item.key.startswith(key + ":")]
    if ref.due_on is not None:
        needs = [item for item in needs if item.due_on == ref.due_on]
    if len(needs) != 1:
        raise WorkspaceError("SETTLEMENT_TARGET_INVALID", "La référence doit désigner une échéance ou un objectif du dossier.")
    need = needs[0]
    if need.key in state.unknown_opening_holds or (need.kind != "goal" and need.due_on is None):
        raise WorkspaceError("SETTLEMENT_TARGET_UNKNOWN", "Vérifiez l’échéance et le montant déjà réservé.")
    if need.kind == "goal":
        allowed = {K.CAPITAL_EXPENDITURE}
        goal = next(item for item in state.dossier.profile.goals if need.key == f"goal:{item.id}")
        limit = goal.target_millimes
        if limit is not None:
            limit = max(0, limit - net_settlements(state).get(need.key, 0))
    elif need.kind == "expense":
        cost = next(item for item in state.dossier.profile.costs if need.key.startswith(f"expense:{item.id}:"))
        allowed = {
            CostPurpose.BUSINESS_OPERATING: {K.OPERATING_EXPENSE},
            CostPurpose.INVENTORY: {K.INVENTORY_PURCHASE},
            CostPurpose.PERSONAL_ESSENTIAL: {K.PERSONAL_ESSENTIAL},
        }[cost.purpose]
        limit = need.target_millimes
    else:
        obligation = next(item for item in state.dossier.profile.obligations if need.key.startswith(f"obligation:{item.id}:"))
        allowed = {K.DEBT_REPAYMENT} if obligation.is_debt is True else {K.OPERATING_EXPENSE, K.PERSONAL_ESSENTIAL}
        if obligation.is_debt is None:
            allowed.add(K.DEBT_REPAYMENT)
        limit = need.target_millimes
    if event.kind not in allowed or (limit is not None and event.amount_millimes > limit):
        raise WorkspaceError("SETTLEMENT_NOT_ALLOWED", "Type de paiement incompatible ou montant supérieur au reste dû.")
    return need


def _refunds(state: Workspace, identifier: UUID) -> list[WalletEvent]:
    return [item for item in state.events.values() if item.status == "confirmed" and item.refund_of_event_id == identifier]


def _movement(state: Workspace, event: WalletEvent) -> WalletMovement:
    if event.refund_of_event_id is not None:
        original = state.events.get(event.refund_of_event_id)
        source = state.movements.get(event.refund_of_event_id)
        valid = original and original.status == "confirmed" and original.refund_of_event_id is None and source
        if valid:
            valid = (event.kind == K.REFUND_RECEIVED and original.kind in EXTERNAL_OUT and original.kind != K.CUSTOMER_REFUND
                     or event.kind == K.CUSTOMER_REFUND and original.kind == K.BUSINESS_RECEIPT)
        if not valid:
            raise WorkspaceError("REFUND_TARGET_INVALID", "Le remboursement doit viser une opération confirmée compatible.")
        refunds = _refunds(state, original.id)
        if sum(item.amount_millimes for item in refunds) + event.amount_millimes > original.amount_millimes:
            raise WorkspaceError("REFUND_EXCEEDS_PAYMENT", "Le remboursement dépasse le montant initial restant.")
        if event.kind == K.CUSTOMER_REFUND:
            return WalletMovement(spendable_delta_millimes=-event.amount_millimes)
        credited_hold = sum(state.movements[item.id].envelope_delta_millimes for item in refunds)
        restore_hold = min(event.amount_millimes, max(0, -source.envelope_delta_millimes - credited_hold))
        return WalletMovement(key=source.key, spendable_delta_millimes=event.amount_millimes - restore_hold,
                              envelope_delta_millimes=restore_hold,
                              settled_delta_millimes=-event.amount_millimes if source.key else 0)
    if event.settlement is not None:
        need = _settlement_need(state, event)
        from_hold = min(_held(state, need.key), event.amount_millimes)
        return WalletMovement(key=need.key, spendable_delta_millimes=from_hold - event.amount_millimes,
                              envelope_delta_millimes=-from_hold, settled_delta_millimes=event.amount_millimes)
    direction = 1 if event.kind in EXTERNAL_IN else -1 if event.kind in EXTERNAL_OUT else 0
    return WalletMovement(spendable_delta_millimes=direction * event.amount_millimes)


def _apply_movement(state: Workspace, movement: WalletMovement, expected_total_delta: int) -> None:
    available = state.spendable_millimes
    total_before = state.envelope_total
    if available is None and movement.spendable_delta_millimes != 0:
        raise WorkspaceError("OPENING_BALANCE_REQUIRED", "Renseignez un solde disponible de départ.")
    if available is not None:
        balance = available + movement.spendable_delta_millimes
        if not 0 <= balance <= MAX_MILLIMES:
            raise WorkspaceError("BALANCE_LIMIT", "Le solde disponible ne couvre pas cette opération.")
        state.spendable_millimes = balance
    if movement.envelope_delta_millimes:
        envelope = state.envelopes.get(movement.key)
        if envelope is None or envelope.held_millimes + movement.envelope_delta_millimes < 0:
            raise WorkspaceError("ENVELOPE_BALANCE", "Les fonds réservés ne couvrent pas l’annulation.")
        envelope.held_millimes += movement.envelope_delta_millimes
    if (state.envelope_total - total_before + movement.spendable_delta_millimes != expected_total_delta):
        raise WorkspaceError("WALLET_NOT_CONSERVED", "Le mouvement ne se réconcilie pas avec le montant de l’opération.")


def protected_cash_gap(state: Workspace, minimum_reserve: int = 0) -> int | None:
    """Outstanding cash floors after accounting for each dedicated envelope once."""
    if state.reserve_millimes is None:
        return None
    emergency = max(minimum_reserve, state.buffers.emergency_millimes or 0)
    emergency_held = state.reserve_millimes + _held(state, "emergency")
    return (max(0, emergency - emergency_held)
            + max(0, (state.buffers.working_capital_millimes or 0) - _held(state, "working_capital"))
            + max(0, (state.buffers.seasonal_millimes or 0) - _held(state, "seasonal")))


def verify_proposal(proposal: Proposal) -> None:
    if proposal.unallocated_millimes < 0 or any(
        line.allocated_millimes < 0 or (line.remaining_millimes is not None and line.remaining_millimes < 0)
        for line in proposal.allocations
    ):
        raise WorkspaceError("ALLOCATION_NEGATIVE", "Une allocation proposée est négative.")
    if sum(line.allocated_millimes for line in proposal.allocations) + proposal.unallocated_millimes != proposal.eligible_millimes:
        raise WorkspaceError("ALLOCATION_NOT_CONSERVED", "Les montants de la proposition ne se réconcilient pas.")
    if len({line.need.key for line in proposal.allocations}) != len(proposal.allocations):
        raise WorkspaceError("ALLOCATION_DUPLICATE", "Un besoin apparaît plusieurs fois.")
    for line in proposal.allocations:
        gap = None if line.need.target_millimes is None else max(0, line.need.target_millimes - line.need.funded_millimes)
        if ((gap is None and (line.allocated_millimes != 0 or line.remaining_millimes is not None))
                or (gap is not None and (line.remaining_millimes is None or gap != line.allocated_millimes + line.remaining_millimes))):
            raise WorkspaceError("ALLOCATION_EXCEEDS_NEED", "Le financement dépasse le besoin restant.")


def build_proposal(state: Workspace, event: WalletEvent, strategy: AllocationStrategy = "due_dates") -> Proposal | None:
    if event.status != "confirmed" or event.kind != K.BUSINESS_RECEIPT or state.spendable_millimes is None:
        return None
    eligible = remaining = min(event.amount_millimes, state.spendable_millimes)
    allocations = []
    needs = funding_needs(state)
    if strategy == "investment_first":
        goals = sorted((need for need in needs if need.kind == "goal"),
                       key=lambda need: (-need.priority, need.due_on or date.max, need.key))
        needs = [need for need in needs if need.kind != "goal" and not need.flexible] + goals + [need for need in needs if need.flexible]
    for need in needs:
        gap = None if need.target_millimes is None else max(0, need.target_millimes - need.funded_millimes)
        amount = min(remaining, gap) if gap is not None else 0
        if strategy == "protect_liquidity" and (need.kind == "goal" or need.flexible):
            amount = 0
        remaining -= amount
        allocations.append(Allocation(
            need=need, allocated_millimes=amount, remaining_millimes=gap - amount if gap is not None else None,
        ))
    proposal = Proposal(
        event_id=event.id, state_version=state.version, eligible_millimes=eligible,
        unallocated_millimes=remaining, allocations=allocations, strategy=strategy,
    )
    verify_proposal(proposal)
    return proposal


def workspace_view(state: Workspace) -> WorkspaceView:
    history = state.dossier.history.transactions
    timeline = [
        TimelineEntry(id=entry.id, kind=entry.kind, occurred_on=entry.occurred_on, amount_millimes=entry.amount_millimes,
                      label=entry.label, status=entry.status, simulated=simulated,
                      settlement=entry.settlement if simulated else None,
                      refund_of_event_id=entry.refund_of_event_id if simulated else None)
        for entries, simulated in ((history, False), (state.events.values(), True))
        for entry in entries if entry.occurred_on <= state.as_of
    ]
    pending = next((proposal for proposal in state.proposals.values() if proposal.state_version == state.version
                    and proposal.id not in state.confirmed_proposals), None)
    return WorkspaceView(
        id=state.id, version=state.version, as_of=state.as_of, activity=state.dossier.profile.business.activity,
        segment=state.dossier.profile.business.segment, latest_proposal=pending,
        alternative_proposals=state.proposal_options.get(pending.event_id, []) if pending else [],
        goal_ids=[item.id for item in state.dossier.profile.goals],
        wallet=WalletView(
            spendable_millimes=state.spendable_millimes, preexisting_reserve_millimes=state.reserve_millimes,
            envelope_total_millimes=state.envelope_total, total_liquid_millimes=state.total_liquid,
            envelopes=list(state.envelopes.values()),
            timeline=sorted(timeline, key=lambda item: item.occurred_on, reverse=True)[:50],
            upcoming=funding_needs(state),
        ),
    )


class FictionalWorkspaceStore:
    """Single-process adapter. Writes publish only after validation and verification."""
    def __init__(self):
        self._lock = RLock()
        self._states: OrderedDict[UUID, Workspace] = OrderedDict()

    def _get(self, identifier: UUID) -> Workspace:
        state = self._states.get(identifier)
        if state is None:
            raise WorkspaceError("WORKSPACE_NOT_FOUND", "Ce dossier local n’est plus disponible.", 404)
        self._states.move_to_end(identifier)
        return state

    @staticmethod
    def _expect(state: Workspace, version: int) -> None:
        if state.version != version:
            raise WorkspaceError("STALE_STATE", "Le portefeuille a changé. Actualisez avant de réessayer.")

    def read(self, identifier: UUID) -> Workspace:
        with self._lock:
            return self._get(identifier).model_copy(deep=True)

    def create(self, inputs: WorkspaceInput) -> WorkspaceView:
        snapshots = [item for item in inputs.dossier.history.wallet_snapshots if item.as_of <= inputs.dossier.context.as_of]
        balance = max(snapshots, key=lambda item: item.as_of, default=None)
        spendable, reserve = inputs.opening_spendable_millimes, inputs.opening_reserve_millimes
        if balance is not None:
            spendable = balance.available_balance_millimes if spendable is None else spendable
            reserve = balance.reserve_millimes if reserve is None else reserve
        envelopes = {}
        unknown_holds = set()
        if balance is not None:
            due_dates = {obligation.id: obligation.next_due_on for obligation in inputs.dossier.profile.obligations}
            cost_dates = {cost.id: cost.due_on for cost in inputs.dossier.profile.costs}
            for funded in balance.envelopes:
                if funded.obligation_id is not None:
                    due = due_dates.get(funded.obligation_id)
                    anchor = due.isoformat() if due else "undated"
                    key, kind = f"obligation:{funded.obligation_id}:{anchor}", "obligation"
                elif funded.cost_item_id is not None:
                    due = cost_dates.get(funded.cost_item_id)
                    anchor = due.isoformat() if due else "undated"
                    key, kind = f"expense:{funded.cost_item_id}:{anchor}", "expense"
                elif funded.goal_id is not None:
                    key, kind = f"goal:{funded.goal_id}", "goal"
                else:
                    key, kind = f"reserve:{funded.id}", "emergency"
                if funded.funded_millimes is None:
                    unknown_holds.add(key)
                    continue
                if not funded.funded_millimes:
                    continue
                existing = envelopes.get(key)
                amount = funded.funded_millimes + (existing.held_millimes if existing else 0)
                envelopes[key] = Envelope(key=key, kind=kind, label=funded.label,
                                          held_millimes=amount, opening_millimes=amount)
        seeded = sum(envelope.opening_millimes for envelope in envelopes.values())
        if reserve is not None and reserve < seeded:
            raise WorkspaceError("RESERVE_CONFLICT", "La réserve d’ouverture doit inclure les enveloppes déjà financées.")
        state = Workspace(dossier=inputs.dossier, spendable_millimes=spendable,
                          reserve_millimes=reserve - seeded if reserve is not None else None,
                          envelopes=envelopes, buffers=inputs.buffers, unknown_opening_holds=unknown_holds)
        with self._lock:
            self._states[state.id] = state
            if len(self._states) > 64:
                self._states.popitem(last=False)
        return workspace_view(state)

    def update(self, identifier: UUID, inputs: WorkspaceUpdate) -> WorkspaceView:
        with self._lock:
            current = self._get(identifier)
            self._expect(current, inputs.expected_version)
            if inputs.dossier.profile.id != current.dossier.profile.id or any(
                entry.id in current.events for entry in inputs.dossier.history.transactions
            ):
                raise WorkspaceError("DOSSIER_CONFLICT", "L’identité du dossier ou de ses opérations a changé.")
            changed = current.model_copy(deep=True)
            changed.dossier, changed.buffers = inputs.dossier, inputs.buffers
            previous_targets = {item.key for item in funding_needs(current)}
            updated_targets = {item.key for item in funding_needs(changed)}
            if any(item.held_millimes > 0 and key in previous_targets - updated_targets
                   for key, item in current.envelopes.items()):
                raise WorkspaceError("FUNDED_TARGET_CHANGED", "Réglez les enveloppes financées avant de déplacer ou supprimer leur échéance.")
            # A pending marker can exist before the entrepreneur supplies the
            # opening balance. It has no monetary effect.
            if inputs.opening_spendable_millimes is not None and (
                    not changed.events or (changed.spendable_millimes is None and not changed.movements)):
                changed.spendable_millimes = inputs.opening_spendable_millimes
            if not changed.events:
                if inputs.opening_reserve_millimes is not None:
                    seeded = sum(item.opening_millimes for item in changed.envelopes.values())
                    if inputs.opening_reserve_millimes < seeded:
                        raise WorkspaceError("RESERVE_CONFLICT", "La réserve d’ouverture doit inclure les enveloppes déjà financées.")
                    changed.reserve_millimes = inputs.opening_reserve_millimes - seeded
            if changed == current:
                return workspace_view(current)
            changed.version += 1
            self._states[identifier] = changed
            return workspace_view(changed)

    def event(self, identifier: UUID, request: EventRequest) -> EventResult:
        event = request.event
        with self._lock:
            current = self._get(identifier)
            previous = current.events.get(event.id)
            if event in current.accepted_events.get(event.id, ()):
                return EventResult(workspace=workspace_view(current), proposal=current.proposals.get(event.id), replay=True,
                                   alternatives=current.proposal_options.get(event.id, []))
            if previous is not None:
                immutable = {"status", "occurred_on"}
                if previous.model_dump(exclude=immutable) != event.model_dump(exclude=immutable):
                    raise WorkspaceError("EVENT_CONFLICT", "Cet identifiant désigne déjà une autre opération.")
                if (previous.status, event.status) not in {("pending", "confirmed"), ("pending", "reversed"),
                                                           ("confirmed", "reversed")}:
                    raise WorkspaceError("INVALID_TRANSITION", "Cette transition d’état n’est pas autorisée.")
                if event.occurred_on < previous.occurred_on:
                    raise WorkspaceError("EVENT_INVALID", "Le changement d’état précède l’opération.")
            self._expect(current, request.expected_version)
            if previous is None and len(current.events) >= 1000:
                raise WorkspaceError("EVENT_LIMIT", "La limite de ce dossier de démonstration est atteinte.")
            if event.occurred_on < current.as_of or any(item.id == event.id for item in current.dossier.history.transactions):
                raise WorkspaceError("EVENT_INVALID", "Date antérieure au dossier ou identifiant déjà présent.")
            changed = current.model_copy(deep=True)
            direction = 1 if event.kind in EXTERNAL_IN else -1 if event.kind in EXTERNAL_OUT else 0
            movement = None
            if event.status == "confirmed":
                movement = _movement(changed, event)
                _apply_movement(changed, movement, direction * event.amount_millimes)
                changed.movements[event.id] = movement
            elif previous is not None and previous.status == "confirmed":
                if _refunds(current, event.id):
                    raise WorkspaceError("REVERSAL_HAS_REFUNDS", "Annulez d’abord les remboursements liés.")
                prior = changed.movements.pop(event.id)
                movement = WalletMovement(
                    key=prior.key, spendable_delta_millimes=-prior.spendable_delta_millimes,
                    envelope_delta_millimes=-prior.envelope_delta_millimes, settled_delta_millimes=-prior.settled_delta_millimes,
                )
                _apply_movement(changed, movement, -direction * event.amount_millimes)
            changed.events[event.id] = event
            changed.accepted_events.setdefault(event.id, []).append(event)
            changed.version += 1
            proposal = build_proposal(changed, event)
            if proposal:
                changed.proposals[event.id] = proposal
                options = [build_proposal(changed, event, strategy) for strategy in ("protect_liquidity", "investment_first")]
                seen = {frozenset((line.need.key, line.allocated_millimes) for line in proposal.allocations)}
                for option in options:
                    signature = frozenset((line.need.key, line.allocated_millimes) for line in option.allocations)
                    if signature not in seen:
                        changed.proposal_options.setdefault(event.id, []).append(option)
                        seen.add(signature)
            self._states[identifier] = changed
            return EventResult(workspace=workspace_view(changed), proposal=proposal, replay=False,
                               alternatives=changed.proposal_options.get(event.id, []), movement=movement)

    def confirm(self, identifier: UUID, proposal_id: UUID, confirmation: Confirmation) -> WorkspaceView:
        with self._lock:
            current = self._get(identifier)
            if proposal_id in current.confirmed_proposals:
                return workspace_view(current)
            self._expect(current, confirmation.expected_version)
            proposal = next((item for item in (*current.proposals.values(),
                             *(item for options in current.proposal_options.values() for item in options))
                             if item.id == proposal_id), None)
            if proposal is None or proposal.state_version != current.version:
                raise WorkspaceError("STALE_PROPOSAL", "Cette proposition ne couvre plus l’état actuel.")
            verify_proposal(proposal)
            amount = proposal.eligible_millimes - proposal.unallocated_millimes
            if current.spendable_millimes is None or amount > current.spendable_millimes:
                raise WorkspaceError("ALLOCATION_BALANCE", "Les fonds disponibles ont changé.")
            changed = current.model_copy(deep=True)
            changed.spendable_millimes -= amount
            for line in proposal.allocations:
                if line.allocated_millimes:
                    need = line.need
                    changed.envelopes[need.key] = Envelope(
                        key=need.key, label=need.label, kind=need.kind,
                        held_millimes=_held(changed, need.key) + line.allocated_millimes,
                        opening_millimes=(changed.envelopes[need.key].opening_millimes if need.key in changed.envelopes else 0),
                    )
            if changed.spendable_millimes + changed.envelope_total != current.spendable_millimes + current.envelope_total:
                raise WorkspaceError("WALLET_NOT_CONSERVED", "Les enveloppes et le disponible ne se réconcilient pas.")
            changed.confirmed_proposals.add(proposal_id)
            changed.version += 1
            self._states[identifier] = changed
            return workspace_view(changed)
