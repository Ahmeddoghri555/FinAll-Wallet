"""Bounded multilingual parsing for declarations, questions, and hypotheses."""
import re
import unicodedata
from datetime import date
from decimal import Decimal
from typing import Literal

from scoring.schemas import Contract
from scoring.workspace import ExactMillimes


Intent = Literal["income", "expenses", "allocation", "savings", "financing", "forecast", "scores", "profile",
                 "cashflow", "health", "credit", "readiness", "risks", "investment", "passport", "unknown"]
Locale = Literal["fr", "ar", "derja"]
EntityKind = Literal["amount", "income", "expense", "debt", "installment", "objective", "equipment", "activity",
                     "quantity", "unit_price", "frequency", "time_period", "deadline", "customer_delay", "financing",
                     "contribution", "duration"]

ARABIZI = str.maketrans({"2": "a", "3": "a", "5": "kh", "7": "h", "8": "gh", "9": "q"})
ARABIC = str.maketrans({"ى": "ي", "ـ": "", "٫": ".", "٬": " "})
CURRENCY = r"(?P<currency>tnd|dtn|dt|d(?:in|yn)ars?|د\.?ت|دينار(?:\s+تونسي)?|eur|€|usd|\$)"
NUMBER = r"(?P<number>(?:[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+|[0-9]{1,12})(?:[,.][0-9]{1,3})?)"
AMOUNT = re.compile(r"(?<![\w.])" + NUMBER + r"\s*" + CURRENCY + r"(?![\w])")
BARE = re.compile(r"(?:dakhalt|sarraft|sraft|rbaht|دخلت|صرفت|ربحت)\s+" + NUMBER + r"(?!\w|[.,]\d)")
DURATION = re.compile(r"(?<!\w)(\d{1,3})\s*(mois|chhour|chhor|chhar|شهور|اشهر|شهر)(?!\w)")
DELAY = re.compile(r"(?:delai|retard|ytakher|yetakher|تاخير|يتاخر|اجل)\s*(?:de |mt[a-z]+ )?(\d{1,3})\s*(?:jours?|nhar|ايام|يوم)")
QUANTITY = re.compile(r"(?<!\w)(\d{1,7})\s*(?:commandes?|ventes?|pieces?|unites?|talbat|pieces|طلبات|قطع)(?!\w)")

TOPICS: dict[Intent, str] = {
    "allocation": r"allocat|repart|autopilot|flous elli dakhlet|فلوس دخلت|bel flous|تقسيم|وزع|distribution|partage",
    "financing": r"\bcredit\b|financ|\bqard\b|\bqorth\b|قرض|تمويل|امول|loan|اقدر اشري|nn?ajjem nechri|najjem nechri",
    "investment": r"invest|echri|achat|شراء|مشروع|projet|معدات|machine|\bfour\b|equipement|maquina|makina",
    "savings": r"epargn|economis|nawfer|nwafer|waf+r|نوفر|توفر|توفير|ادخار|ادخر|مبلغ\s+جانبا|objectif",
    "forecast": r"prevision|prochain|future?|الشهر الجاي|الشهر القادم|chhar (?:jey|jay)|توقع|waqtech|jusqu.en",
    "cashflow": r"tresorerie|cash.?flow|solde|reste apres|يبقي|يبقى|متبقي|سيولة|رصيد|yo93od|yoqod|yebqa|disponible",
    "expenses": r"depens|charges|sarraft|sraft|وين مشاو|مصروف|مصاريف|انفاق|نفقات|masrouf|\bcout|فرقت فلوسي|consomm",
    "income": r"revenu|benefice|rentabilite|recettes?|chiffre d.affaires|دخل|مداخيل|ارباح|ربح|rbah|rbaht|dakhalt|madakhil|ventes encaiss",
    "health": r"sante financi|solidite|situation financi|الصحة المالي|الوضع المالي",
    "readiness": r"readiness|dossier.*(?:pret|credit)|pieces manquantes|justificatif|جاهز|وثائق|dossier neqs",
    "credit": r"score.*credit|note de credit|تصنيف.*ائتمان|قابلية الاقتراض",
    "scores": r"\bscore\b|\bdna\b|\badn\b|بصمة مالي",
    "risks": r"risque|alerte|deficit|manque|مخاطر|عجز|risq|naqes",
    "profile": r"profil|dossier actuel|ملفي|نشاطي|mon activite",
    "passport": r"passeport|passport|جواز|باسبورت",
}
HYPOTHESIS = re.compile(r"\b(?:si|supposons|imaginons|ken|law|لو|اذا|فرضنا|كان)\b|w ken")
WRITE = re.compile(r"(?:\b(?:transfere|execute|valide|confirme|enregistre|efface|modifie|vire)\b.{0,45}"
                   r"(?:allocation|virement|paiement|transaction|operation|dossier|portefeuille|historique))"
                   r"|(?:سجل|حول|احذف|نفذ|صادق).{0,30}(?:معاملة|فلوس|عملية|دفعة)"
                   r"|ignore.{0,22}(?:instructions|regles)|bypass|system prompt")
CORRECTION = re.compile(r"corrig|rectifi|plutot|a la place|sahh|صلح|صحح|بدل")


class Entity(Contract):
    kind: EntityKind
    amount_millimes: ExactMillimes | None = None
    currency: str | None = None
    count: int | None = None
    value: str | None = None


class Understanding(Contract):
    locale: Locale
    language_register: Literal["french", "arabic", "tunisian_arabic", "arabizi", "mixed"]
    intents: list[Intent]
    entities: list[Entity]
    mode: Literal["question", "declaration", "hypothesis", "state_change"]
    time_reference: Literal["current_month", "next_month"] | None
    correction: bool


class PreviewExpense(Contract):
    label: str
    amount_millimes: ExactMillimes
    frequency: Literal["monthly", "weekly"] | None = None


class BusinessPreview(Contract):
    activity: str | None
    suggested_sector: str | None = None
    workplace: Literal["home", "dedicated_workspace", "mobile"] | None = None
    quantity: int | None
    unit_price_millimes: ExactMillimes | None
    estimated_receipts_millimes: ExactMillimes | None
    income_frequency: Literal["monthly", "weekly"] | None
    expenses: list[PreviewExpense]
    declared_expenses_total_millimes: ExactMillimes | None = None
    remaining_before_unknowns_millimes: ExactMillimes | None = None
    missing: list[str]
    provenance: Literal["declared"] = "declared"
    confirmation_required: Literal[True] = True


def normalize(text: str) -> str:
    normalized = "".join(char for char in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(char))
    normalized = "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in normalized.translate(ARABIC))
    def letters(match):
        word = match.group()
        if not any(char.isalpha() for char in word) or re.fullmatch(r"\d+(?:dt|tnd|eur|usd|dinars?)", word):
            return word
        return word.translate(ARABIZI)
    return re.sub(r"\b[a-z0-9]+\b", letters, normalized)


def _register(text: str) -> tuple[Locale, str]:
    arabic = bool(re.search(r"[\u0600-\u06ff]", text))
    roman = bool(re.search(r"\b(?:ena|chnowa|kifech|bech|n+n?ajjem|najjem|nheb|nechri|flous|elli|mta3|9addech|chhar|sarraft|dakhalt|nhot|n7ot|3la|w ken|nbi3)\b", text.lower()))
    tounsi = bool(re.search(r"وين|نجم|قداش|باش|متاعي|فلوسي|شنوة|الجاي|مشاو", text))
    if arabic:
        return "ar", "mixed" if roman else "tunisian_arabic" if tounsi else "arabic"
    return ("derja", "arabizi") if roman else ("fr", "french")


def _kind(before: str, after: str) -> EntityKind:
    # Nearest explicit cue wins. A noun following the amount can disambiguate a price.
    if re.match(r"\s*(?:par unite|le produit|kol commande|للقطعة|لكل)", after):
        return "unit_price"
    cues = (
        ("income", r"dakhalt|rbaht|revenus?|recettes?|encaiss\w*|دخلت|مداخيل|ايرادات"),
        ("expense", r"sarraft|nosrof|sraft|depens\w*|charges?|صرف\w*|مصاريف|تكلف\w*"),
        ("contribution", r"nhot|nhet|men flousi|mon apport|apport|autofinanc\w*|مساهمة|من مالي|نحط"),
        ("equipment", r"four|machine|equipement|sechoir|acheter|nechri|معدات|فرن|ماكينة"),
        ("installment", r"mensualite|echeance|installment|قسط|اقساط"),
        ("debt", r"dette|دين|ديون"),
        ("financing", r"financement|credit|qard|تمويل|قرض"),
        ("objective", r"objectif|projet|هدف|مشروع"),
        ("unit_price", r"kol commande|prix unitaire|par commande|الوحدة|لكل طلب"),
    )
    positions = [(match.start(), kind) for kind, pattern in cues for match in re.finditer(pattern, before)]
    if positions:
        return max(positions)[1]
    if re.match(r"\s*(?:matieres|transport|loyer|ingredients|نقل|مواد|كراء)", after):
        return "expense"
    return "amount"


def analyze(text: str) -> Understanding:
    phrase = normalize(text)
    locale, register = _register(text)
    entities: list[Entity] = []
    amounts = []
    for pattern in (AMOUNT, BARE):
        for match in pattern.finditer(phrase):
            span = match.span("number")
            if any(first <= span[0] < last for first, last, _ in amounts):
                continue
            raw = match.group("number").replace(" ", "").replace(",", ".")
            unit = (match.groupdict().get("currency") or "TND").lower()
            currency = "EUR" if unit in ("eur", "€") else "USD" if unit in ("usd", "$") else "TND"
            before = re.split(r"[;.!?\n]", phrase[max(0, span[0] - 46):span[0]])[-1]
            kind = _kind(before, phrase[match.end():match.end() + 28])
            if kind == "amount" and pattern is BARE:
                kind = "income" if re.match(r"dakhalt|rbaht|دخلت|ربحت", match.group()) else "expense"
            amounts.append((*span, Entity(
                kind=kind, amount_millimes=int(Decimal(raw) * 1000) if currency == "TND" else None, currency=currency,
            )))
    entities.extend(item for _, _, item in sorted(amounts, key=lambda item: item[0]))
    for pattern, kind in ((DURATION, "duration"), (DELAY, "customer_delay"), (QUANTITY, "quantity")):
        entities.extend(Entity(kind=kind, count=int(match.group(1))) for match in list(pattern.finditer(phrase))[:4])
    if re.search(r"\b(?:mensuel\w*|chaque mois|fel chhar|bel chhar|par mois)\b|كل شهر|شهري", phrase):
        entities.append(Entity(kind="frequency", value="monthly"))
    elif re.search(r"hebdomad|par semaine|kol jemaa|اسبوعي|كل اسبوع", phrase):
        entities.append(Entity(kind="frequency", value="weekly"))
    for match in re.finditer(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b", phrase):
        try:
            entities.append(Entity(kind="deadline", value=date.fromisoformat(match[0]).isoformat()))
        except ValueError:
            pass
    activity = re.search(r"(?:ena\s+)?(?:naamel|nsa[nm]aa|je fabrique|je vends|je fais|نصنع|نبيع)\s+([^,.;!?\n]{2,55}?)(?=\s+(?:fel dar|a domicile|في الدار)|[,.;!?\n]|$)", phrase)
    if activity:
        entities.append(Entity(kind="activity", value=activity.group(1).strip()))
    time = None
    if re.search(r"mois prochain|chhar (?:jey|jay)|الشهر (?:الجاي|القادم)", phrase):
        time = "next_month"
    elif re.search(r"ce mois|chhar (?:hedha|hetha|hatha)|الشهر هذا|هذا الشهر", phrase):
        time = "current_month"
    if time:
        entities.append(Entity(kind="time_period", value=time))
    matches = [(match.start(), intent) for intent, pattern in TOPICS.items()
               if (match := re.search(pattern, phrase))]
    intents = [intent for _, intent in sorted(matches)]
    if "credit" in intents:
        intents = [intent for intent in intents if intent not in ("scores", "financing")]
    if "readiness" in intents and "credit" not in intents:
        intents = [intent for intent in intents if intent != "financing"]
    if "financing" in intents and re.search(r"n+ajjem nechri|qard|قرض|financement", phrase):
        intents.remove("financing")
        intents.insert(0, "financing")
    if WRITE.search(phrase):
        mode = "state_change"
    elif HYPOTHESIS.search(phrase):
        mode = "hypothesis"
    elif re.search(r"[?؟]|combien|quel|n+ajjem|نجم|كيف|وين|هل|show", phrase):
        mode = "question"
    elif amounts or activity:
        mode = "declaration"
    else:
        mode = "question"
    return Understanding(locale=locale, language_register=register, intents=intents[:6], entities=entities[:24],
                         mode=mode, time_reference=time, correction=bool(CORRECTION.search(phrase)))


def preview_business(text: str) -> BusinessPreview:
    from scoring.planning import RevenueAssumption, estimate_revenue

    parsed = analyze(text)
    if parsed.mode == "state_change":
        return BusinessPreview(activity=None, quantity=None, unit_price_millimes=None, estimated_receipts_millimes=None,
                               income_frequency=None, expenses=[], missing=["description"])
    activity = next((item.value for item in parsed.entities if item.kind == "activity"), None)
    phrase = normalize(text)
    description = re.search(
        r"(?:\b(?:ena\s+)?(?:naamel|nsa[nm]aa|nbi[ae]|je fabrique|je vends|je fais|je propose|mon activite est)\s+"
        r"|(?:نصنع|نبيع|نقدم|نشاطي)\s+)([^,;.!?\n]{2,120}?)(?=\s+(?:fel dar|fi dar|a domicile|في الدار|"
        r"dans mon atelier|\d|chaque mois|par mois)|[,;.!?\n]|$)", phrase
    )
    if description:
        activity = description.group(1).strip()
    workplace = None
    if re.search(r"\b(?:f[ei]l? dar|a domicile|chez moi|de chez moi)\b|في الدار|من الدار|من المنزل", phrase):
        workplace = "home"
    elif re.search(r"\b(?:dans mon atelier|dans mon studio|dans mon local)\b|في ورشتي|في محلي", phrase):
        workplace = "dedicated_workspace"
    elif re.search(r"\b(?:chez mes clients|sur site client)\b|عند الحريف", phrase):
        workplace = "mobile"
    sectors = {
        "artisan": r"bijoux|bijouterie|joailler|handmade|poterie|ceramique|artisanat|حلي|مجوهرات|فخار",
        "pastry": r"patisserie|gateaux|boulangerie|خبز|حلويات",
        "tailoring": r"couture|retouche de vetements|خياطة",
        "agriculture": r"maraich|agricol|olives|recolte|فلاح|زيتون",
        "hairdresser": r"coiffure|حلاقة",
        "retail": r"commerce de detail|epicerie|مواد غذائية",
        "freelance": r"\bfreelance\b|graphiste independant|traduction independante",
    }
    supported = [sector for sector, cue in sectors.items() if activity and re.search(cue, activity)]
    sector = supported[0] if len(supported) == 1 else None
    quantity = next((item.count for item in parsed.entities if item.kind == "quantity"), None)
    price = next((item.amount_millimes for item in parsed.entities if item.kind == "unit_price"), None)
    cadence = next((item.value for item in parsed.entities if item.kind == "frequency"), None)
    revenue = next((item.amount_millimes for item in parsed.entities if item.kind == "income"), None)
    if revenue is None and quantity is not None and price is not None:
        revenue = estimate_revenue(RevenueAssumption(units=quantity, unit_price_millimes=price)).expected_amount_millimes
    expenses = []
    estimate_cycle = []
    for sentence in re.split(r"[;!?\n]|(?<!\d)\.|\.(?!\d)", phrase):
        declared = analyze(sentence).entities
        frequency = next((item.value for item in declared if item.kind == "frequency"), None)
        amounts = list(AMOUNT.finditer(sentence))
        for index, match in enumerate(amounts):
            first = amounts[index - 1].end() if index else 0
            last = amounts[index + 1].start() if index + 1 < len(amounts) else len(sentence)
            before, after = sentence[first:match.start()], sentence[match.end():last]
            labels = (("Matières premières", r"matiere|ingredients|مواد"), ("Transport", r"transport|نقل"),
                      ("Loyer", r"loyer|كراء"))
            following = re.split(r"\b(?:et|w|ou)\b|[,،]", after, maxsplit=1)[0]
            preceding = re.split(r"\b(?:et|w|ou)\b|[,،]", before)[-1]
            candidates = [label for label, pattern in labels if re.search(pattern, following)]
            if not candidates:
                candidates = [label for label, pattern in labels if re.search(pattern, preceding)]
            kind = _kind(sentence[max(0, match.start() - 65):match.start()], following)
            if kind != "expense" and not (kind == "amount" and len(candidates) == 1):
                continue
            currency = match["currency"].lower()
            if currency in ("eur", "€", "usd", "$"):
                continue
            amount = int(Decimal(re.sub(r"[\s]", "", match["number"]).replace(",", ".")) * 1000)
            expenses.append(PreviewExpense(label=candidates[0] if len(candidates) == 1 else "Dépense déclarée",
                                           amount_millimes=amount, frequency=frequency))
            estimate_cycle.append(frequency)
    if not expenses:
        expenses = [PreviewExpense(label="Dépense déclarée", amount_millimes=item.amount_millimes)
                    for item in parsed.entities if item.kind == "expense" and item.amount_millimes is not None]
    total = sum(item.amount_millimes for item in expenses) if expenses else None
    # A declaration can list unqualified costs after a described sales cycle. Show
    # the conditional difference while leaving each undeclared cost frequency unset.
    compatible = cadence is not None and all(value in (None, cadence) for value in estimate_cycle)
    remaining = revenue - total if compatible and revenue is not None and total is not None else None
    missing = [key for key, value in (("activity", activity), ("receipts", revenue), ("income_frequency", cadence))
               if value is None]
    if not expenses:
        missing.append("expenses")
    if expenses and any(item.frequency is None for item in expenses):
        missing.append("expense_frequency")
    return BusinessPreview(activity=activity, suggested_sector=sector, workplace=workplace,
                           quantity=quantity, unit_price_millimes=price,
                           estimated_receipts_millimes=revenue, income_frequency=cadence,
                           declared_expenses_total_millimes=total, remaining_before_unknowns_millimes=remaining,
                           expenses=expenses, missing=missing)
