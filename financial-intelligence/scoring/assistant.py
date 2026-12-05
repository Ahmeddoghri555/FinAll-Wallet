"""Bounded multi-turn financial orchestration over a read-only workspace snapshot."""
import re
from collections import OrderedDict
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date
from threading import RLock
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import UUID4, StringConstraints

from scoring.nlp import Intent, Locale, Understanding, analyze, normalize
from scoring.schemas import Contract
from scoring.tools import Assumptions, Figure, ToolContext, ToolName, ToolResult, execute_tool
from scoring.workspace import ExactMillimes, Version, Workspace, WorkspaceError


class Question(Contract):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
    conversation_id: UUID4 | None = None
    use_provider: bool = False
    expected_version: Version | None = None
    reset: bool = False


class RoutedIntent(Contract):
    intent: Intent


class WorkspaceContext(Contract):
    activity: str | None
    income_sources: list[str]
    expense_categories: list[str]
    objectives: list[str]
    obligations: list[str]
    missing: list[str]
    recent_tools: list[str]
    previous_results_stale: bool


class Answer(Contract):
    conversation_id: UUID4
    language: Locale
    intent: Intent
    tool: str
    answer: str
    figures: list[Figure]
    source: Literal["deterministic", "local_model_and_deterministic", "fallback"]
    state_version: int
    mentioned_amounts_millimes: list[ExactMillimes]
    time_reference: Literal["current_month", "next_month"] | None
    understanding: Understanding
    intents: list[Intent]
    assumptions: Assumptions
    tools: list[ToolResult]
    blocked: bool = False
    verification: Literal["PASS", "FALLBACK", "BLOCKED"] = "PASS"
    routing: str = "deterministic"
    fallback_reason: str | None = None
    workspace_context: WorkspaceContext | None = None


LABELS = {
    "fr": {"income": "Recettes commerciales nettes sur la période", "expenses": "Dépenses d’exploitation payées",
           "allocation": "Proposition de répartition", "savings": "Contribution mensuelle estimée",
           "financing": "Trésorerie disponible pour étudier le financement", "forecast": "Solde projeté à la fin de l’horizon",
           "scores": "Nous pouvons détailler les pièces et indicateurs du dossier.", "unknown": "Choisissez une question sur les revenus, les dépenses, la trésorerie ou un objectif."},
    "ar": {"income": "المداخيل الصافية من النشاط", "expenses": "مصاريف النشاط المدفوعة",
           "allocation": "مقترح توزيع الدفعة", "savings": "المبلغ الشهري الممكن للادخار حسب المعطيات",
           "financing": "السيولة المتاحة لدراسة التمويل", "forecast": "الرصيد المتوقع في آخر الفترة",
           "scores": "نجم نوضح الوثائق والمؤشرات المالية متاع ملفك.", "unknown": "اسألني على المداخيل، المصاريف، السيولة أو هدف ادخار."},
    "derja": {"income": "Mda5il net mta3 el activité", "expenses": "Masrouf el activité elli t5allas",
              "allocation": "Ta9sim el paiement", "savings": "9addech tnajjem twafّر fi chhar",
              "financing": "El flous el disponible bech tched projet", "forecast": "Solde estimé fi e5er el période",
              "scores": "Najjem nfasserlek el indicateurs mta3 el dossier.", "unknown": "Es2elni 3al mda5il, el masrouf, wala objectif."},
}
FOLLOWUP = {"fr": "Les données nécessaires restent à compléter.",
            "ar": "المعطيات اللازمة مازالت ناقصة.", "derja": "El ma3loumet elli lezem mazelt ne9sa."}
CONTROL = {"fr": "Ajoutez le prix, les dates et les conditions proposées pour comparer dans le simulateur.",
           "ar": "زيد الثمن والتواريخ وشروط العرض باش تقارن في المحاكاة.",
           "derja": "Zid el soum, et-tawarikh w chourout el offre bech t9aren fel simulateur."}
DECLARED = {"fr": "Estimation mensuelle déclarée.", "ar": "تقدير شهري من التصريح.", "derja": "Estimation chahriya men déclarations."}
DECLARED_EXPENSES = {"fr": "Dépenses prévues de l’activité et du foyer", "ar": "مصاريف النشاط والدار المتوقعة",
                     "derja": "Masrouf el activité wed-dar el m9adder"}
PROFIT_LABELS = {"fr": "Résultat comptable sur la période", "ar": "الربح المحاسبي على الفترة",
                 "derja": "Er-rba7 el comptable fel période"}
PROFIT_MISSING = {"fr": "Renseignez le compte d’exploitation de la période.",
                  "ar": "زيد حساب النشاط للفترة باش نحسب الربح.",
                  "derja": "Zid compte d’exploitation mta3 el période bech na7sbou er-rba7."}


def normalize_question(text: str) -> str:
    return normalize(text)


def local_intent(text: str) -> Intent:
    return next(iter(analyze(text).intents), "unknown")


def language_for(text: str) -> Locale:
    return analyze(text).locale


def question_context(text: str) -> tuple[list[int], str | None]:
    parsed = analyze(text)
    return [item.amount_millimes for item in parsed.entities if item.amount_millimes is not None][:8], parsed.time_reference


PLAN: dict[Intent, ToolName] = {
    "income": "cash.read", "expenses": "expenses.read", "allocation": "proposal.read", "savings": "savings.read",
    "financing": "financing.read", "forecast": "forecast.read", "scores": "assessment.read", "profile": "profile.read",
    "cashflow": "cashflow.read", "health": "health.read", "credit": "credit.read", "readiness": "readiness.read",
    "risks": "risk.read", "investment": "investment.read", "passport": "passport.read",
}
LABEL_EXTRA = {
    "cashflow": ("Trésorerie après dépenses et engagements", "السيولة بعد المصاريف والالتزامات", "El flous elli yoqodou baad el masrouf"),
    "investment": ("Simulation d’investissement", "محاكاة الاستثمار", "Simulation mta3 el investissement"),
    "health": ("Santé financière", "الصحة المالية", "Sahet el finances"),
    "credit": ("Score de crédit", "التقييم الائتماني", "Score el crédit"),
    "readiness": ("État du dossier", "حالة الملف", "Halet el dossier"),
    "profile": ("Profil économique", "ملف النشاط", "Profil el activité"),
    "risks": ("Risques signalés", "المخاطر المكتشفة", "El aIertes disponibles"),
    "passport": ("Passeport financier", "جواز مالي", "Passeport el activité"),
}
FIGURE_LABELS = {
    "spendable": ("disponible", "المتاح", "disponible"),
    "project_cost": ("coût proposé", "كلفة المشروع", "soum el projet"),
    "self_funding": ("apport proposé", "المساهمة المقترحة", "apport proposé"),
    "financing_gap": ("besoin conditionnel", "التمويل المتبقي", "besoin conditionnel"),
    "project_closing": ("solde projeté", "الرصيد المتوقع", "solde estimé"),
    "repayment_total": ("total des remboursements", "إجمالي الأقساط", "total ech-echeances"),
}
MISSING = {
    "project_cost": ("coût du projet", "كلفة المشروع", "soum el projet"),
    "self_funding": ("apport personnel prévu", "المساهمة الشخصية", "apport personnel"),
    "offer_terms": ("offre fournie et échéancier", "شروط العرض والأقساط", "chourout el offre wel echeancier"),
    "investment_date": ("date prévue du projet", "تاريخ المشروع", "date el projet"),
    "matching_offer": ("offre au montant du besoin", "عرض بمبلغ مناسب", "offre bel montant el matloub"),
    "matching_offer_duration": ("échéancier pour cette durée", "جدول لهذه المدة", "echeancier lel modda hedhi"),
}
BLOCKED = {
    "fr": "L’assistant peut expliquer ou simuler. Confirmez toute modification dans le formulaire du dossier ou du portefeuille.",
    "ar": "المساعد يفسّر ويعمل محاكاة. أي تعديل يتأكد من شاشة الملف أو المحفظة.",
    "derja": "Najjem nfasser wala nsimuli. Ay modification tsir mel formulaire mta3 el dossier wala portefeuille.",
}
MONEY_TOKEN = re.compile(r"[−-]?\d+,\d{3}\s+TND")


@dataclass
class Memory:
    locale: Locale
    intents: tuple[Intent, ...]
    assumptions: Assumptions
    state_version: int
    recent_tools: tuple[str, ...] = ()


def _merge_assumptions(previous: Assumptions, parsed: Understanding) -> Assumptions:
    updates = {}
    mapping = {"income": "declared_income_millimes", "expense": "declared_expenses_millimes",
               "contribution": "self_funding_millimes", "equipment": "project_cost_millimes",
               "objective": "project_cost_millimes"}
    for item in parsed.entities:
        if item.kind in mapping and item.amount_millimes is not None:
            updates[mapping[item.kind]] = item.amount_millimes
        elif item.kind == "duration" and item.count and 1 <= item.count <= 60 and (
            "financing" in parsed.intents or previous.project_cost_millimes is not None
        ):
            updates["financing_duration_months"] = item.count
        elif item.kind == "activity":
            updates["activity"] = item.value
        elif item.kind == "deadline" and item.value and ("investment" in parsed.intents or previous.project_cost_millimes is not None):
            updates["investment_on"] = date.fromisoformat(item.value)
    return previous.model_copy(update=updates)


def _money(amount: int) -> str:
    units, fraction = divmod(abs(amount), 1000)
    return f"{'−' if amount < 0 else ''}{units},{fraction:03d} TND"


def _render(locale: Locale, intent: Intent, result: ToolResult) -> str:
    index = ("fr", "ar", "derja").index(locale)
    if result.tool == "accounting.read":
        title = PROFIT_LABELS[locale]
    elif result.tool == "expenses.read" and any(item.origin == "declared_monthly_estimate" for item in result.figures):
        title = DECLARED_EXPENSES[locale]
    else:
        title = LABELS[locale].get(intent) or LABEL_EXTRA.get(intent, ("Analyse", "تحليل", "Analyse"))[index]
    labels = []
    for item in result.figures:
        if item.amount_millimes is not None:
            category = FIGURE_LABELS.get(item.indicator)
            labels.append(f"{category[index]} {_money(item.amount_millimes)}" if category else _money(item.amount_millimes))
    sentence = f"{title} · {' / '.join(labels)}." if labels else f"{title.rstrip('.')}."
    if any(item.origin == "declared_monthly_estimate" and item.amount_millimes is not None for item in result.figures):
        sentence += f" {DECLARED[locale]}"
    if any(item.origin == "user_assumption" for item in result.figures):
        sentence += (" Hypothèses déclarées.", " فرضيات مصرّح بها.", " Hypotheses elli 9olthom.")[index]
    reasons = [MISSING[key][index] for key in result.missing if key in MISSING]
    if reasons:
        sentence += (" À préciser · ", " يلزم تحدد · ", " Lezem t7added · ")[index] + ", ".join(reasons) + "."
    elif not labels and result.status == "unavailable":
        sentence += " " + (PROFIT_MISSING[locale] if result.tool == "accounting.read" else FOLLOWUP[locale])
    return sentence


class Assistant:
    def __init__(self):
        self._sessions: OrderedDict[tuple[UUID, UUID], Memory] = OrderedDict()
        self._lock = RLock()

    def contextual(self, state: Workspace, question: Question, parsed: Understanding) -> bool:
        if question.conversation_id is None or question.reset:
            return False
        with self._lock:
            previous = self._sessions.get((state.id, question.conversation_id))
            return bool(previous and (parsed.mode == "hypothesis" or parsed.correction or len(question.text.split()) <= 5))

    def respond(self, state: Workspace, question: Question, *, routed: Intent | None = None, attempted: bool = False,
                tool_trace=None, understanding: Understanding | None = None, routing: str = "deterministic",
                fallback_reason: str | None = None) -> Answer:
        if question.expected_version is not None and question.expected_version != state.version:
            raise WorkspaceError("STALE_STATE", "Actualisez le dossier avant de relancer l’analyse.")
        identifier = question.conversation_id or uuid4()
        key = (state.id, identifier)
        parsed = understanding or analyze(question.text)
        intents = list(parsed.intents)
        locale = parsed.locale
        blocked = parsed.mode == "state_change"
        with self._lock:
            if question.reset:
                self._sessions.pop(key, None)
            previous = self._sessions.get(key)
            before = previous.assumptions if previous else Assumptions()
            assumptions = before if blocked else _merge_assumptions(before, parsed)
            if not intents and previous and not question.reset and (
                parsed.mode == "hypothesis" or parsed.correction or len(question.text.split()) <= 5
            ):
                intents = list(previous.intents)
                if parsed.language_register == "french" and len(question.text.split()) <= 5:
                    locale = previous.locale
            if not blocked and assumptions.project_cost_millimes is not None and (
                assumptions.self_funding_millimes != before.self_funding_millimes
                or assumptions.financing_duration_months != before.financing_duration_months
            ):
                intents = ["financing", *(intent for intent in intents if intent not in ("financing", "investment"))]
            model_used = not blocked and routed not in (None, "unknown") and (not intents or routed in intents)
            if model_used and not intents:
                intents = [routed]
            if not blocked and not question.reset and (intents or assumptions != before):
                memory = Memory(locale, tuple(intents), assumptions, state.version)
                self._sessions[key] = memory
                self._sessions.move_to_end(key)
                if len(self._sessions) > 192:
                    self._sessions.popitem(last=False)
            else:
                memory = None
        if blocked or question.reset:
            intents = []
        profit = any(token in normalize_question(question.text)
                     for token in ("benefice", "resultat comptable", "ربحت", "ربح", "rbaht", "rbah"))
        context = ToolContext(state, assumptions, parsed.time_reference)
        results = []
        prose = []
        planned = {}
        for intent in intents[:4]:
            tool = "accounting.read" if intent == "income" and profit else PLAN.get(intent)
            if tool and tool not in planned:
                planned[tool] = intent
        for tool, intent in planned.items():
            try:
                scope = tool_trace(tool) if tool_trace else nullcontext()
                with scope as activity:
                    result = execute_tool(context, tool)
                    if isinstance(activity, dict):
                        activity["verification"] = "PASS"
                        activity["tool_status"] = result.status
            except WorkspaceError as error:
                result = ToolResult(tool=tool, status="unavailable", missing=[error.code])
            results.append(result)
            prose.append(_render(locale, intent, result))
        figures = [figure for result in results for figure in result.figures]
        sentence = BLOCKED[locale] if blocked else "\n".join(prose) if prose else LABELS[locale]["unknown"]
        if question.reset and not blocked:
            sentence = {"fr": "Contexte de conversation réinitialisé.", "ar": "تم مسح سياق المحادثة.", "derja": "El contexte tfassekh."}[locale]
        known = [_money(item.amount_millimes) for item in figures if item.amount_millimes is not None]
        grounded = MONEY_TOKEN.findall(sentence) == known
        if not grounded:
            sentence = FOLLOWUP[locale]
            figures = []
            results = []
        recent_tools = tuple(item.tool for item in results)
        if memory is not None:
            with self._lock:
                if self._sessions.get(key) is memory:
                    memory.recent_tools = recent_tools
        profile = state.dossier.profile
        workspace_context = WorkspaceContext(
            activity=profile.business.activity,
            income_sources=[item.label for item in profile.business.income_sources[:8]],
            expense_categories=list(dict.fromkeys([item.category for item in profile.costs]))[:8],
            objectives=[item.label for item in profile.goals[:8]],
            obligations=[item.label for item in profile.obligations[:8]],
            missing=list(dict.fromkeys(key for result in results for key in result.missing))[:12],
            recent_tools=list(recent_tools or (previous.recent_tools if previous and not question.reset and
                                               previous.state_version == state.version else ())),
            previous_results_stale=bool(previous and previous.state_version != state.version and not question.reset),
        )
        return Answer(
            conversation_id=identifier, language=locale, intent=intents[0] if intents else "unknown",
            tool=results[0].tool if results else "none", answer=sentence,
            figures=figures, source="local_model_and_deterministic" if model_used
            else "fallback" if attempted else "deterministic", state_version=state.version,
            mentioned_amounts_millimes=[item.amount_millimes for item in parsed.entities if item.amount_millimes is not None][:8],
            time_reference=parsed.time_reference, understanding=parsed, intents=intents, assumptions=assumptions,
            tools=results, blocked=blocked, verification="BLOCKED" if blocked else "PASS" if grounded else "FALLBACK",
            routing=routing, fallback_reason=(fallback_reason or ("unsupported_intent" if attempted and not model_used else None))
            if not model_used else None, workspace_context=workspace_context,
        )
