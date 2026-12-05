"""Versioned financial brief and evidence-backed actions for the fictional wallet."""

from datetime import date, timedelta
from collections import defaultdict
from statistics import median_low
from typing import Literal

from scoring.nlp import normalize
from scoring.schemas import Contract, TransactionKind as Kind
from scoring.workspace import ExactMillimes, TimelineEntry, WalletView, Workspace, workspace_view

COSTS = {Kind.OPERATING_EXPENSE, Kind.INVENTORY_PURCHASE}
PAYMENTS = COSTS | {Kind.DEBT_REPAYMENT, Kind.PERSONAL_ESSENTIAL, Kind.CAPITAL_EXPENDITURE}


class Commitment(Contract):
    label: str
    due_on: date
    open_millimes: ExactMillimes | None
    funded_millimes: ExactMillimes
    uncovered_millimes: ExactMillimes | None


class RecurringExpense(Contract):
    label: str
    count: int
    last_paid_on: date
    typical_interval_days: int
    last_amount_millimes: ExactMillimes
    usual_amount_millimes: ExactMillimes
    increase_millimes: ExactMillimes | None


class Opportunity(Contract):
    code: Literal["prepare_payment", "fund_goal", "review_recurring", "complete_balance", "organize_receipt"]
    priority: int
    title: str
    evidence: str
    amount_millimes: ExactMillimes | None
    benefit: str
    constraint: str
    missing: list[str]
    next_step: str
    view: Literal["portefeuille", "avenir", "dossier"]


class Brief(Contract):
    state_version: int
    as_of: date
    available_millimes: ExactMillimes | None
    reserved_millimes: ExactMillimes | None
    funded_envelopes_millimes: ExactMillimes
    upcoming: list[Commitment]
    recent_receipts: list[TimelineEntry]
    recent_payments: list[TimelineEntry]
    recurring_expenses: list[RecurringExpense]
    main_goal: str | None
    priority_warning: str | None
    opportunities: list[Opportunity]


def recurring_expenses(wallet: WalletView) -> list[RecurringExpense]:
    groups = defaultdict(list)
    seen = set()
    for entry in wallet.timeline:
        key = normalize(entry.label).strip() if entry.label else ""
        if (entry.id in seen or not key or entry.status != "confirmed" or entry.kind not in COSTS):
            continue
        seen.add(entry.id)
        groups[(entry.kind, key)].append(entry)
    result = []
    for entries in groups.values():
        entries.sort(key=lambda item: item.occurred_on)
        if len(entries) < 3:
            continue
        gaps = [(b.occurred_on - a.occurred_on).days for a, b in zip(entries, entries[1:])]
        typical = median_low(gaps)
        if not 5 <= typical <= 45 or any(abs(gap - typical) * 5 > typical for gap in gaps):
            continue
        last = entries[-1]
        baseline = median_low(item.amount_millimes for item in entries[:-1])
        increase = last.amount_millimes - baseline if last.amount_millimes * 5 >= baseline * 6 else None
        result.append(RecurringExpense(label=last.label, count=len(entries), last_paid_on=last.occurred_on,
                                       typical_interval_days=typical, last_amount_millimes=last.amount_millimes,
                                       usual_amount_millimes=baseline, increase_millimes=increase))
    return sorted(result, key=lambda item: item.last_paid_on, reverse=True)[:5]


def daily_brief(state: Workspace, locale: Literal["fr", "ar"] = "fr") -> Brief:
    view = workspace_view(state)
    wallet = view.wallet
    arabic = locale == "ar"

    def lang(fr: str, ar: str) -> str:
        return ar if arabic else fr

    deadline = view.as_of + timedelta(days=7)
    commitments = [Commitment(
        label=item.label, due_on=item.due_on, open_millimes=item.target_millimes, funded_millimes=item.funded_millimes,
        uncovered_millimes=max(0, item.target_millimes - item.funded_millimes) if item.target_millimes is not None else None,
    ) for item in wallet.upcoming if item.due_on is not None and item.due_on <= deadline
        and item.kind in {"obligation", "expense"} and item.target_millimes != 0]
    commitments.sort(key=lambda item: (item.due_on, -(item.uncovered_millimes or 0)))
    recent = [item for item in wallet.timeline if item.status == "confirmed" and item.occurred_on >= view.as_of - timedelta(days=6)]
    expenses = recurring_expenses(wallet)
    goal = next((item for item in wallet.upcoming if item.kind == "goal"), None)
    uncovered = next((item for item in commitments if (item.uncovered_millimes or 0) > 0), None)
    options = []
    if uncovered:
        options.append(Opportunity(code="prepare_payment", priority=1, title=lang("Préparer le prochain paiement", "حضّر الخلصة الجاية"),
            evidence=uncovered.label, amount_millimes=uncovered.uncovered_millimes,
            benefit=lang("Montant à couvrir pour cette échéance", "المبلغ اللي يلزم يتحضّر"),
            constraint=lang("Engagement du dossier, filtré sur les sept prochains jours", "التزام في الدوسي خلال السبعة أيام الجاية"),
            missing=[] if state.spendable_millimes is not None else ["available_balance"],
            next_step=lang("Vérifiez l’échéance et son enveloppe.", "ثبّت في التاريخ وفي المغلّف."), view="portefeuille"))
    if state.spendable_millimes is None:
        options.append(Opportunity(code="complete_balance", priority=2, title=lang("Préciser le disponible", "ثبّت قداش موجود"),
            evidence=lang("Solde de départ inconnu", "الرصيد الأول موش معروف"), amount_millimes=None,
            benefit=lang("Permet de vérifier les prochains paiements", "تنجّم تتثبّت من خلاص الدفعات الجاية"),
            constraint=lang("Utilisez le solde que vous connaissez", "اكتب الرصيد اللي تعرفو"), missing=["available_balance"],
            next_step=lang("Renseignez le solde dans le portefeuille.", "اكتب الرصيد في المحفظة."), view="portefeuille"))
    if view.latest_proposal:
        options.append(Opportunity(code="organize_receipt", priority=2, title=lang("Répartir la vente reçue", "قسّم فلوس البيعة"),
            evidence=lang("Une proposition de la dernière vente est disponible", "فمّا اقتراح لتقسيم آخر بيعة"),
            amount_millimes=view.latest_proposal.eligible_millimes,
            benefit=lang("Réserver une partie de la vente pour des besoins connus", "خصّص شوية فلوس للحاجات المعروفة"),
            constraint=lang("Répartition soumise à votre confirmation", "التقسيم يستنّى تأكيدك"), missing=[],
            next_step=lang("Ouvrez la proposition Money Autopilot.", "حلّ اقتراح التقسيم."), view="portefeuille"))
    if goal and goal.target_millimes is not None and goal.target_millimes > goal.funded_millimes:
        options.append(Opportunity(code="fund_goal", priority=3, title=lang("Comparer les façons de financer l’objectif", "قارن كيفاش تموّل الهدف"),
            evidence=goal.label, amount_millimes=goal.target_millimes - goal.funded_millimes,
            benefit=lang("Connaître le besoin restant", "اعرف قداش مازال ناقص"),
            constraint=lang("Les futurs flux restent des hypothèses", "المداخيل الجاية تبقى فرضيات"), missing=[],
            next_step=lang("Comparez un scénario dans Future Lab.", "قارن سيناريو في Future Lab."), view="avenir"))
    if expenses:
        options.append(Opportunity(code="review_recurring", priority=4, title=lang("Vérifier une dépense répétée", "راجع مصروف يتعاود"),
            evidence=expenses[0].label, amount_millimes=expenses[0].increase_millimes,
            benefit=lang("Anticiper une charge possible", "حضّر لمصروف ينجم يتعاود"),
            constraint=lang("Suggestion fondée sur les achats confirmés de même libellé", "اقتراح على الشريات المؤكّدة بنفس الاسم"),
            missing=["confirmed_recurrence"], next_step=lang("Confirmez la fréquence avant de créer un engagement.",
            "ثبّت التواتر قبل ما تزيد التزام."), view="dossier"))
    return Brief(state_version=view.version, as_of=view.as_of, available_millimes=wallet.spendable_millimes,
                 reserved_millimes=(state.reserve_millimes + state.envelope_total) if state.reserve_millimes is not None else None,
                 funded_envelopes_millimes=state.envelope_total, upcoming=commitments[:6],
                 recent_receipts=[item for item in recent if item.kind == Kind.BUSINESS_RECEIPT][:5],
                 recent_payments=[item for item in recent if item.kind in PAYMENTS][:5],
                 recurring_expenses=expenses, main_goal=goal.label if goal else None,
                 priority_warning=lang("Une échéance proche reste à couvrir.", "فمّا خلصة قريبة مازالت ناقصة.") if uncovered else None,
                 opportunities=sorted(options, key=lambda item: item.priority))
