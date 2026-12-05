from typing import Literal

from scoring.schemas import Contract, FinancialProfile, Frequency, Segment


class Choice(Contract):
    value: str
    label: str


class SectorTemplate(Choice):
    segment: Segment
    cost_examples: tuple[str, ...] = ()


SECTORS = (
    SectorTemplate(value="home_business", label="Activité à domicile", segment=Segment.IRREGULAR_INCOME),
    SectorTemplate(value="pastry", label="Pâtisserie", segment=Segment.IRREGULAR_INCOME,
                   cost_examples=("Ingrédients", "Emballage", "Livraison")),
    SectorTemplate(value="tailoring", label="Couture", segment=Segment.IRREGULAR_INCOME,
                   cost_examples=("Tissu", "Fournitures", "Entretien")),
    SectorTemplate(value="artisan", label="Artisanat", segment=Segment.IRREGULAR_INCOME),
    SectorTemplate(value="retail", label="Commerce de détail", segment=Segment.IRREGULAR_INCOME,
                   cost_examples=("Stock", "Loyer", "Transport")),
    SectorTemplate(value="freelance", label="Freelance", segment=Segment.IRREGULAR_INCOME),
    SectorTemplate(value="services", label="Services indépendants", segment=Segment.IRREGULAR_INCOME),
    SectorTemplate(value="student", label="Étudiant adulte", segment=Segment.IRREGULAR_INCOME),
    SectorTemplate(value="driver", label="Transport indépendant", segment=Segment.IRREGULAR_INCOME),
    SectorTemplate(value="hairdresser", label="Coiffure", segment=Segment.IRREGULAR_INCOME),
    SectorTemplate(value="new_business", label="Nouvelle entreprise", segment=Segment.IRREGULAR_INCOME),
    SectorTemplate(value="agriculture", label="Production agricole", segment=Segment.AGRICULTURE,
                   cost_examples=("Semences", "Irrigation", "Main-d’œuvre")),
)

FREQUENCIES = tuple(
    Choice(value=frequency, label=label)
    for frequency, label in (
        (Frequency.DAILY, "Quotidienne"),
        (Frequency.WEEKLY, "Hebdomadaire"),
        (Frequency.MONTHLY, "Mensuelle"),
        (Frequency.QUARTERLY, "Trimestrielle"),
        (Frequency.ANNUAL, "Annuelle"),
        (Frequency.SEASONAL, "Saisonnière"),
        (Frequency.IRREGULAR, "Irrégulière"),
        (Frequency.ONE_OFF, "Ponctuelle"),
    )
)


class Question(Contract):
    field: str
    label: str
    kind: Literal["text", "date", "choice", "boolean", "count", "percent", "money"]
    options: tuple[Choice, ...] = ()


class Questionnaire(Contract):
    questions: list[Question]
    sections: list[str]
    cost_examples: tuple[str, ...] = ()


BASE_QUESTIONS = (
    Question(field="business.activity", kind="text", label="Quelle est votre activité ?"),
    Question(field="business.started_on", kind="date", label="Quand avez-vous commencé ?"),
    Question(field="business.income_frequency", kind="choice",
             label="À quelle fréquence êtes-vous payé ?", options=FREQUENCIES),
    Question(field="business.income_variability", kind="choice",
             label="Dans quelle mesure le revenu varie-t-il ?", options=(
                 Choice(value="low", label="Peu"),
                 Choice(value="moderate", label="Modérément"),
                 Choice(value="high", label="Beaucoup"),
             )),
    Question(field="business.payment_delay_days", kind="count",
             label="Combien de jours attendez-vous habituellement le paiement ?"),
    Question(field="business.primary_customer_share", kind="percent",
             label="Quelle part du revenu vient de votre principal client (%) ?"),
    Question(field="business.operating_cycle_days", kind="count",
             label="Combien de jours durent vos opérations, du lancement à la vente ?"),
    Question(field="business.tracks_inventory", kind="boolean", label="Gérez-vous un stock ?"),
    Question(field="business.requires_financing", kind="boolean", label="Avez-vous besoin d’un financement ?"),
)

SECTOR_QUESTIONS = {
    "home_business": Question(field="sector_details.recurring_orders", kind="boolean",
                              label="Recevez-vous des commandes récurrentes ?"),
    "pastry": Question(field="sector_details.made_to_order", kind="boolean", label="Produisez-vous sur commande ?"),
    "tailoring": Question(field="sector_details.customer_supplies_materials", kind="boolean",
                         label="Vos clients fournissent-ils le tissu ?"),
    "artisan": Question(field="sector_details.materials_bought_upfront", kind="boolean",
                        label="Achetez-vous les matériaux avant d’être payé ?"),
    "retail": Question(field="sector_details.supplier_credit", kind="boolean",
                       label="Vos fournisseurs acceptent-ils un paiement différé ?"),
    "freelance": Question(field="sector_details.invoice_based", kind="boolean", label="Travaillez-vous sur facture ?"),
    "services": Question(field="sector_details.customer_deposit", kind="boolean",
                          label="Demandez-vous un acompte avant de fournir la prestation ?"),
    "student": Question(field="sector_details.term_dependent_income", kind="boolean",
                        label="Vos revenus dépendent-ils du calendrier universitaire ?"),
    "driver": Question(field="sector_details.rented_vehicle", kind="boolean", label="Louez-vous le véhicule utilisé ?"),
    "hairdresser": Question(field="sector_details.appointment_based", kind="boolean",
                            label="La plupart de vos clients prennent-ils rendez-vous ?"),
    "new_business": Question(field="sector_details.first_sale_completed", kind="boolean",
                              label="Avez-vous déjà réalisé une première vente ?"),
    "agriculture": Question(field="sector_details.crop_or_production", kind="text",
                            label="Que cultivez-vous ou produisez-vous ?"),
}


def sector_templates(segment: Segment | None = None) -> list[SectorTemplate]:
    return [sector for sector in SECTORS if segment is None or sector.segment == segment]


def build_questionnaire(profile: FinancialProfile) -> Questionnaire:
    business = profile.business
    template = next((sector for sector in sector_templates(business.segment) if sector.value == business.sector), None)
    questions = list(BASE_QUESTIONS)
    sections = ["income_sources", "costs", "obligations", "goals", "wallet_snapshots"]
    sector_question = SECTOR_QUESTIONS.get(template.value) if template else None
    if sector_question:
        questions.append(sector_question)
    if business.segment == Segment.AGRICULTURE:
        sections.append("economic_cycles")
        if template is None:
            questions.append(SECTOR_QUESTIONS["agriculture"])
    elif business.income_frequency == Frequency.SEASONAL:
        sections.append("economic_cycles")
    if business.tracks_inventory is True:
        questions.append(Question(field="sector_details.inventory_restock_days", kind="count",
                                  label="Après combien de jours devez-vous renouveler le stock ?"))
    if business.requires_financing is True:
        questions.append(Question(field="business.financing_need_millimes", kind="money",
                                  label="De quel montant avez-vous besoin (TND) ?"))
    return Questionnaire(questions=questions, sections=sections, cost_examples=template.cost_examples if template else ())
