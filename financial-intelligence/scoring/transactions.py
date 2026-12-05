"""Read-only preparation of fictional ledger events from bounded Tunisian text."""

import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from pydantic import Field, UUID4

from scoring.nlp import AMOUNT, QUANTITY, normalize
from scoring.planning import RevenueAssumption, estimate_revenue
from scoring.schemas import MAX_MILLIMES, Contract
from scoring.workspace import ExactMillimes, Workspace

OperationKind = Literal["business_receipt", "operating_expense", "inventory_purchase", "debt_repayment"]
Payment = Literal["settled", "pending", "uncertain"]

SALE = r"\b(?:vendu|vente|ventes|b[ae]et|biat|encaisse|recu (?:un )?paiement)\b|بعت|قبضت|مبيعات"
BUY = r"\b(?:achete|achat|achats|chrit|chret|depense|depense[eé]s?|sraft|sarraft|khallast|khallest|paye|regle)\b|شريت|اشتريت|صرفت|دفعت|خلصت"
CONNECTOR = re.compile(r"\s+(?:et|w|ou|ama|و)\s+", re.IGNORECASE)
CLAUSE = re.compile(r"([;!?\n،]+|(?<!\d)\.|\.(?!\d)|" + CONNECTOR.pattern + ")", re.IGNORECASE)
TRANSACTION_START = re.compile(r"(?:(?:j['’]ai|je|ena)\s+)?(?:" + SALE + "|" + BUY + r")")
NEGATED = re.compile(r"\b(?:je (?:ne|n['’])\s*(?:vends?|achete|paie)|n['’]ai (?:rien|pas)\s+(?:vendu|achete|depense)|"
                     r"aucune vente|manbi\w*ch|machritch|annule[e]?)\b|لم ابع|ما بعتش|ما شريتش")
HYPOTHETICAL = re.compile(r"\b(?:si je|si j['’]ai|je vais|je voudrais|ken|ghodwa|demain|supposons)\b|اذا|غدوة")
PENDING = re.compile(r"\b(?:en attente|a credit|a payer|a encaisser|(?:pas|non|pas encore)\s+(?:paye|encaisse|regle)|"
                     r"mazel\w*|mazal\w*|ma khal\w*ch|non recu)\b|مازال|ما خلصتش|لم ادفع|غير مدفوع|على الحساب")
SETTLED = re.compile(r"\b(?:encaisse|paye|regle|recu (?:un )?paiement|khallast|khallest|khallasouni)\b|قبضت|دفعت|خلصت|مدفوع")
PER_UNIT = re.compile(r"\b(?:par (?:unite|commande|piece)|l[ '’]?(?:wahda|wahde)|kol (?:commande|wahda)|l['’]unite)\b|للقطعة|لكل (?:قطعة|طلب)")
TODAY = re.compile(r"\b(?:lyom|elyom|aujourd['’]hui|aujourdhui)\b|اليوم")
YESTERDAY = re.compile(r"\b(?:hier|elbereh|elbareh)\b|البارح|امس")
DATE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
CATEGORIES = (
    ("supplier", "Fournisseur", r"fournisseur|mouawwed|مزود|مورد"),
    ("inputs", "Matières premières", r"matiere|ingredients|مادة اولية|مواد|قماش"),
    ("transport", "Transport", r"transport|carburant|livraison|نقل|بنزين"),
    ("rent", "Loyer", r"loyer|kra|كراء|ايجار"),
    ("inventory", "Stock", r"\bstock\b|marchandise|مخزون|بضاعة"),
)


class OperationDraft(Contract):
    id: UUID4 = Field(default_factory=uuid4)
    kind: OperationKind
    amount_millimes: ExactMillimes | None
    occurred_on: date | None
    payment: Payment
    category: str | None
    cost_behavior: Literal["fixed", "variable", "mixed", "seasonal", "exceptional"] | None = None
    evidence: str
    amount_basis: Literal["explicit", "quantity_times_price"] | None
    missing: list[str]


class TransactionPreview(Contract):
    state_version: int
    operations: list[OperationDraft]
    questions: list[str]
    confirmation_required: Literal[True] = True


def _date(clause: str, reference: date) -> date | None:
    explicit = set(DATE.findall(clause))
    if len(explicit) == 1:
        try:
            return date.fromisoformat(explicit.pop())
        except ValueError:
            return None
    if explicit or (TODAY.search(clause) and YESTERDAY.search(clause)):
        return None
    if TODAY.search(clause):
        return reference
    if YESTERDAY.search(clause):
        return reference - timedelta(days=1)
    return None


def _amount(clause: str) -> tuple[int | None, str | None]:
    matches = list(AMOUNT.finditer(clause))
    if len(matches) != 1:
        return None, None
    value = matches[0]
    before = clause[max(0, value.start() - 22):value.start()]
    if re.search(r"(?:[-−]|environ|entre|autour de|vers|[0-9]\s*(?:a|ou|[-–]))\s*$", before):
        return None, None
    if value["currency"] in {"eur", "€", "usd", "$"}:
        return None, None
    raw = value["number"].replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
    # A lone separator followed by three digits can mean decimal or thousands.
    if re.fullmatch(r"[1-9]\d{0,2}[,.]\d{3}", value["number"]):
        return None, None
    amount = int(Decimal(raw.replace(",", ".")) * 1000)
    if not 0 < amount <= MAX_MILLIMES:
        return None, None
    if not PER_UNIT.search(clause):
        return amount, "explicit"
    quantities = QUANTITY.findall(clause)
    if len(quantities) != 1 or not 0 < int(quantities[0]) <= 1_000_000 or amount > 1_000_000_000_000:
        return None, None
    extended = estimate_revenue(RevenueAssumption(units=int(quantities[0]), unit_price_millimes=amount)).expected_amount_millimes
    return (extended, "quantity_times_price") if extended else (None, None)


def prepare_transactions(state: Workspace, message: str) -> TransactionPreview:
    # The evidence field preserves the original characters. Normalize only for matching.
    if HYPOTHETICAL.match(normalize(message.strip())):
        return TransactionPreview(state_version=state.version, operations=[],
                                  questions=["Pour une hypothèse, comparez les effets dans Future Lab."])
    parts = CLAUSE.split(message)
    chunks = [parts[0]]
    for separator, part in zip(parts[1::2], parts[2::2]):
        if CONNECTOR.fullmatch(separator) and not TRANSACTION_START.match(normalize(part.lstrip())):
            chunks[-1] += separator + part
        else:
            chunks.append(part)
    chunks = [chunk.strip(" ,\t") for chunk in chunks if chunk.strip(" ,\t")]
    if TODAY.search(normalize(message)) and YESTERDAY.search(normalize(message)):
        inherited_day = None
    elif chunks and re.match(TODAY, normalize(chunks[0])):
        inherited_day = state.as_of
    elif chunks and re.match(YESTERDAY, normalize(chunks[0])):
        inherited_day = state.as_of - timedelta(days=1)
    else:
        inherited_day = None
    operations = []
    questions = []
    for evidence in chunks:
        clause = normalize(evidence)
        sale, purchase = bool(re.search(SALE, clause)), bool(re.search(BUY, clause))
        if not (sale or purchase) or NEGATED.search(clause) or HYPOTHETICAL.search(clause):
            continue
        # A payment verb next to a sale resolves its status. Different explicit
        # sale and purchase verbs in an unsplittable clause require clarification.
        if sale and purchase and re.search(r"achet|chrit|chret|شريت|اشتريت", clause):
            questions.append("Séparez les ventes et les dépenses pour préciser leurs montants.")
            continue
        category = None
        behavior = None
        kind: OperationKind = "business_receipt" if sale else "operating_expense"
        if not sale:
            matches = [(code, label) for code, label, pattern in CATEGORIES if re.search(pattern, clause)]
            if len(matches) == 1:
                code, category = matches[0]
                if code == "inventory":
                    kind = "inventory_purchase"
                behavior = "fixed" if code == "rent" else "variable" if code in {"inputs", "inventory", "transport"} else None
                if code == "supplier" and re.search(r"echeance|facture due|rembourse|دَين|قسط", clause):
                    kind = "debt_repayment"
        on = _date(clause, state.as_of)
        if on is None and not (DATE.search(clause) or TODAY.search(clause) or YESTERDAY.search(clause)):
            on = inherited_day
        amount, basis = _amount(clause)
        payment: Payment = "pending" if PENDING.search(clause) else "settled" if SETTLED.search(clause) else "uncertain"
        missing = [key for key, value in (("amount", amount), ("date", on)) if value is None]
        if payment == "uncertain":
            missing.append("payment_status")
        if not sale and category is None:
            missing.append("category")
        if on is not None and on < state.as_of:
            missing.append("date_before_workspace")
        operations.append(OperationDraft(kind=kind, amount_millimes=amount, occurred_on=on, payment=payment,
                                         category=category, cost_behavior=behavior, evidence=evidence, amount_basis=basis, missing=missing))
    if not operations and not questions:
        questions.append("Précisez une vente ou une dépense, son montant en TND, sa date et son état de paiement.")
    return TransactionPreview(state_version=state.version, operations=operations[:8], questions=questions)
