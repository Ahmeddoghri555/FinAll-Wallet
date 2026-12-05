"use strict";

const $ = (id) => document.getElementById(id);
const clone = (value) => structuredClone(value);
const id = () => crypto.randomUUID();
const storageKey = "jisra.phase-a.drafts.v1";
const provenance = "fictional";
const choices = (entries) => Object.entries(entries).map(([value, label]) => ({ value, label }));
const segments = choices({ IRREGULAR_INCOME: "Revenus irréguliers", AGRICULTURE: "Agriculture" });
const frequencies = choices({
  daily: "Quotidienne", weekly: "Hebdomadaire", monthly: "Mensuelle", quarterly: "Trimestrielle",
  annual: "Annuelle", seasonal: "Saisonnière", irregular: "Irrégulière", one_off: "Ponctuelle",
});
const purposes = choices({
  business_operating: "Exploitation", personal_essential: "Besoins essentiels du foyer",
  inventory: "Achats de stock", capital_investment: "Investissement",
});
const costTypes = choices({
  fixed: "Fixe", variable: "Variable", mixed: "Mixte", seasonal: "Saisonnier", exceptional: "Exceptionnel",
});
const kinds = choices({
  business_receipt: "Vente ou prestation", customer_refund: "Remboursement à un client",
  operating_expense: "Dépense d’exploitation", inventory_purchase: "Achat de stock",
  capital_expenditure: "Investissement", personal_essential: "Dépense essentielle du foyer",
  personal_withdrawal: "Prélèvement personnel", debt_repayment: "Remboursement de dette",
  loan_disbursement: "Versement d’un prêt", wallet_recharge: "Recharge du portefeuille",
  wallet_withdrawal: "Retrait du portefeuille", internal_transfer: "Transfert interne",
  personal_transfer_in: "Transfert personnel reçu", personal_transfer_out: "Transfert personnel envoyé",
  refund_received: "Remboursement reçu", gift_received: "Don reçu", other_inflow: "Autre entrée",
  other_outflow: "Autre sortie", savings_deposit: "Mise en réserve", savings_release: "Reprise de réserve",
});
const streams = choices({
  revenue: "Revenus et remboursements clients", operating_cash: "Exploitation et stock",
  personal_essentials: "Besoins essentiels du foyer", debt_service: "Remboursements de dette",
  wallet_cash: "Flux externes du portefeuille", savings_transfers: "Mouvements d’épargne",
});
const cashLabels = {
  gross_revenue_millimes: "Revenus bruts", customer_refunds_millimes: "Remboursements clients",
  business_revenue_millimes: "Revenus d’activité", operating_expenses_millimes: "Dépenses d’exploitation",
  inventory_purchases_millimes: "Achats de stock", operating_surplus_millimes: "Excédent d’exploitation avant stock",
  operating_cash_flow_millimes: "Trésorerie d’exploitation", capital_expenditure_millimes: "Investissements payés",
  personal_essentials_millimes: "Dépenses essentielles du foyer", personal_withdrawals_millimes: "Prélèvements personnels",
  debt_service_millimes: "Remboursements de dette", net_cash_flow_millimes: "Flux net du portefeuille",
  repayment_capacity_millimes: "Trésorerie disponible avant dette", disposable_cash_flow_millimes: "Disponible après charges et dette",
  net_savings_transfers_millimes: "Flux net vers l’épargne",
};
const bools = choices({ true: "Oui", false: "Non" });
const numberFormat = new Intl.NumberFormat("fr-TN");
const dateFormat = new Intl.DateTimeFormat("fr-TN", { dateStyle: "short", timeZone: "UTC" });
let store = { drafts: [], current: null };
let sectors = [];
let examples = [];
let questionnaire = { questions: [], sections: [], cost_examples: [] };
let questionSequence = 0;
let revision = 0;
const openCollections = new Map();
const openRecords = new Map();

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function feedback(target, message = "", error = false) {
  $(target).textContent = message;
  $(target).classList.toggle("error", error);
}

function current() {
  return store.drafts.find((draft) => draft.data.profile.id === store.current);
}

function today() {
  const now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
}

function save() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(store));
  } catch {
    feedback("storage-status", "Stockage local indisponible. Le dossier reste ouvert pour cette session.", true);
  }
}

function invalidate() {
  revision += 1;
  feedback("assessment-status");
  $("results").replaceChildren(node("p", "Calculez la synthèse pour voir les résultats.", "empty"));
  $("intelligence-results").replaceChildren(node("p", "Calculez la synthèse pour analyser ce dossier.", "empty"));
}

function changed() {
  save();
  invalidate();
  document.dispatchEvent(new Event("jisra:draft-changed"));
}

function newProfile() {
  const now = today();
  const data = {
    profile: {
      id: id(), provenance, entrepreneur: { id: id() },
      business: { id: id(), segment: "IRREGULAR_INCOME", income_sources: [], economic_cycles: [] },
      costs: [], obligations: [], goals: [], sector_details: {},
    },
    history: { transactions: [], coverage: [], wallet_snapshots: [], operating_statements: [], obligation_payments: [] },
    context: { as_of: now, observation_period: { start: now.slice(0, 7) + "-01", end: now } },
  };
  store.drafts.push({ data });
  activate(data.profile.id);
}

function activate(profileId) {
  store.current = profileId;
  questionnaire = { questions: [], sections: [], cost_examples: [] };
  openCollections.clear();
  openRecords.clear();
  renderDrafts();
  renderProfile();
  renderQuestions();
  renderProfileRecords();
  renderFinancing();
  renderHistory();
  changed();
  refreshQuestions();
}

function selectOptions(select, options, value, placeholder = "Non renseigné") {
  const empty = node("option", placeholder);
  empty.value = "";
  select.replaceChildren(empty);
  for (const option of options) {
    const entry = node("option", option.label);
    entry.value = option.value;
    select.append(entry);
  }
  select.value = value ?? "";
}

function renderDrafts() {
  selectOptions($("profile-select"), store.drafts.map(({ data, key, label }, index) => ({
    value: data.profile.id,
    label: (data.profile.business.activity || label || `Nouveau dossier ${index + 1}`) + (key ? " · Fictif" : ""),
  })), store.current, "Choisir un brouillon");
  $("profile-select").options[0].disabled = true;
}

function displayMoney(amount) {
  if (amount == null || (typeof amount === "number" && !Number.isSafeInteger(amount))) return "—";
  const integer = BigInt(amount);
  const magnitude = integer < 0 ? -integer : integer;
  return `${integer < 0 ? "−" : ""}${numberFormat.format(magnitude / 1000n)},${String(magnitude % 1000n).padStart(3, "0")} TND`;
}

function moneyInput(value) {
  if (value == null) return "";
  const magnitude = Math.abs(value);
  return `${value < 0 ? "-" : ""}${Math.floor(magnitude / 1000)},${String(magnitude % 1000).padStart(3, "0")}`;
}

function parseMoney(raw, signed) {
  const negative = raw.startsWith("-");
  const magnitude = negative ? raw.slice(1) : raw;
  if ((negative && !signed) || !/^\d{1,10}([,.]\d{1,3})?$/.test(magnitude)) {
    throw Error("Saisissez un montant valide avec au plus trois décimales.");
  }
  const [whole, millimes = ""] = magnitude.split(/[,.]/);
  const amount = Number(whole) * 1000 + Number(millimes.padEnd(3, "0"));
  if (amount > 1_000_000_000_000) throw Error("Plafond de saisie de la démo : 1 000 000 000 TND.");
  return negative ? -amount : amount;
}

function getPath(object, path) {
  return path.split(".").reduce((entry, key) => entry?.[key], object);
}

function writePath(object, path, value) {
  const [first, second] = path.split(".");
  if (!second) {
    object[first] = value;
    return;
  }
  object[first] ??= {};
  object[first][second] = value;
  if (Object.values(object[first]).every((entry) => entry == null)) object[first] = null;
}

function field(spec, value, update) {
  const label = node("label", spec.label);
  let input;
  if (["choice", "boolean"].includes(spec.kind)) {
    input = node("select");
    selectOptions(input, spec.kind === "boolean" ? bools : spec.options, value, spec.placeholder);
  } else {
    input = node("input");
    input.type = spec.kind === "date" ? "date" : "text";
    input.value = spec.kind === "money" ? moneyInput(value) : spec.kind === "percent" && value != null
      ? String(Math.round(Number(value) * 10000) / 100) : value ?? "";
    if (["money", "percent", "count"].includes(spec.kind)) input.inputMode = spec.kind === "count" ? "numeric" : "decimal";
    if (spec.kind === "text") input.maxLength = 120;
    if (spec.kind === "money") input.placeholder = "Montant";
  }
  function parse() {
    const raw = input.value.trim();
    if (!raw) return null;
    if (spec.kind === "money") return parseMoney(raw, spec.signed);
    if (spec.kind === "boolean") return raw === "true";
    if (spec.kind === "count") {
      if (!/^\d{1,9}$/.test(raw)) throw Error("Saisissez un entier positif ou zéro.");
      return Number(raw);
    }
    if (spec.kind === "percent") {
      if (!/^\d{1,3}([,.]\d{1,2})?$/.test(raw) || Number(raw.replace(",", ".")) > 100) {
        throw Error("Saisissez un pourcentage de 0 à 100, avec deux décimales au maximum.");
      }
      const [whole, decimals = ""] = raw.split(/[,.]/);
      return ((Number(whole) * 100 + Number(decimals.padEnd(2, "0"))) / 10000).toFixed(4);
    }
    return raw;
  }
  input.dataset.field = spec.key;
  input.addEventListener("input", () => input.setCustomValidity(""));
  input.addEventListener("change", () => {
    input.setCustomValidity("");
    let value;
    try {
      value = parse();
    } catch (error) {
      input.setCustomValidity(error.message);
      input.reportValidity();
      return;
    }
    update(value);
  });
  label.append(input);
  return label;
}

function renderProfile() {
  const { business } = current().data.profile;
  const validSectors = sectors.filter((sector) => sector.segment === business.segment);
  const custom = business.sector != null && !validSectors.some((sector) => sector.value === business.sector);
  const container = $("profile-fields");
  container.replaceChildren(
    field({ label: "Type de revenus", kind: "choice", options: segments }, business.segment, (value) => {
      if (value && business.segment !== value) {
        business.segment = value;
        business.sector = null;
      }
      changed();
      renderProfile();
      refreshQuestions();
    }),
    field({
      label: "Secteur", kind: "choice",
      options: [...validSectors, { value: "__custom__", label: "Activité personnalisée" }],
    }, custom ? "__custom__" : business.sector, (value) => {
      business.sector = value === "__custom__" ? "custom" : value;
      changed();
      renderProfile();
      if (value === "__custom__") container.lastElementChild.querySelector("input")?.focus();
      refreshQuestions();
    }),
  );
  if (custom) {
    container.append(field({ label: "Secteur personnalisé", kind: "text" }, business.sector === "custom" ? "" : business.sector,
      (value) => {
        business.sector = value || "custom";
        changed();
        refreshQuestions();
      }));
  }
}

async function request(path, data) {
  const response = await fetch(path, data == null ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  const result = JSON.parse(await response.text(), (key, value, context) => (
    key.endsWith("_millimes") && typeof value === "number" && !Number.isSafeInteger(value) && context?.source
      ? context.source : value
  ));
  if (!response.ok) {
    const details = Array.isArray(result.detail)
      ? result.detail.map(({ loc, msg }) => `${loc.slice(1).join(" › ")} — ${msg}`).join(" · ")
      : result.detail;
    throw Error(details || `Erreur HTTP ${response.status}`);
  }
  return result;
}

async function refreshQuestions() {
  const sequence = ++questionSequence;
  const { profile } = current().data;
  const formProfile = { ...profile, business: { ...profile.business, income_sources: [], economic_cycles: [] },
    costs: [], obligations: [], goals: [] };
  try {
    const next = await request("/api/v1/scoring/onboarding/questionnaire", formProfile);
    if (sequence !== questionSequence) return;
    questionnaire = next;
    renderQuestions();
    renderProfileRecords();
    feedback("questionnaire-status");
  } catch (error) {
    if (sequence === questionSequence) feedback("questionnaire-status", `Questionnaire indisponible. ${error.message}`, true);
  }
}

function renderQuestions() {
  const { profile } = current().data;
  $("questionnaire").replaceChildren(...questionnaire.questions.map((question) => field(
    question, getPath(profile, question.field), (value) => {
      writePath(profile, question.field, value);
      if (question.field.startsWith("sector_details.") && !profile.sector_details) profile.sector_details = {};
      if (question.field.startsWith("sector_details.") && value === null) delete profile.sector_details[question.field.split(".")[1]];
      if (question.field === "business.activity") renderDrafts();
      if (question.field === "business.requires_financing" && value !== true) delete profile.business.financing_need_millimes;
      if (question.field === "business.tracks_inventory" && value !== true) delete profile.sector_details.inventory_restock_days;
      changed();
      if (["business.requires_financing", "business.tracks_inventory", "business.income_frequency"].includes(question.field)) {
        refreshQuestions();
      }
    },
  )));
}

const text = (key, label) => ({ key, label, kind: "text" });
const money = (key, label) => ({ key, label: `${label} (TND)`, kind: "money" });
const day = (key, label) => ({ key, label, kind: "date" });
const pick = (key, label, options) => ({ key, label, options, kind: "choice" });
const bool = (key, label) => ({ key, label, kind: "boolean" });
const periodInputs = (key, label) => [day(`${key}.start`, `Début · ${label}`), day(`${key}.end`, `Fin · ${label}`)];
const priority = pick("priority", "Priorité", choices({ 1: "1 · Faible", 2: "2", 3: "3", 4: "4", 5: "5 · Élevée" }));
priority.integer = true;
const label = text("label", "Nom");
const category = text("category", "Catégorie personnalisée");
const frequency = pick("frequency", "Fréquence", frequencies);

const records = {
  income_sources: {
    title: "Sources de revenus", add: "Ajouter une source",
    fields: () => [label, frequency, money("expected_amount_millimes", "Montant estimé par encaissement"),
      day("next_receipt_on", "Prochain encaissement"), { key: "payment_delay_days", label: "Délai de paiement (jours)", kind: "count" }],
  },
  costs: {
    title: "Dépenses prévues", add: "Ajouter une dépense",
    defaults: { purpose: "business_operating", behavior: "fixed" },
    fields: (entry) => [label, category, pick("purpose", "Usage", purposes), pick("behavior", "Type de charge", costTypes),
      money("amount_millimes", "Montant"), frequency, day("due_on", "Échéance"), ...periodInputs("period", "Période"),
      ...(entry.behavior === "mixed" ? [
        money("fixed_component_millimes", "Part fixe"), money("variable_component_millimes", "Part variable"),
      ] : []),
    ],
  },
  obligations: {
    title: "Engagements financiers", add: "Ajouter un engagement",
    fields: () => [label, category, bool("is_debt", "S’agit-il d’une dette ?"), money("outstanding_millimes", "Montant restant"),
      money("installment_millimes", "Versement prévu"), day("next_due_on", "Prochaine échéance"), frequency, priority],
  },
  goals: {
    title: "Objectifs d’épargne et d’investissement", add: "Ajouter un objectif",
    fields: () => [label, category, money("target_millimes", "Montant cible"), money("saved_millimes", "Montant mis de côté"),
      day("target_on", "Date cible"), priority],
  },
  economic_cycles: {
    title: "Cycles de production", add: "Ajouter un cycle",
    fields: () => [label, ...periodInputs("period", "Production"), ...periodInputs("planting_period", "Plantation"),
      ...periodInputs("harvest_period", "Récolte"), money("inter_harvest_expenses_millimes", "Dépenses entre les récoltes")],
  },
  transactions: {
    title: "Transactions simulées", add: "Ajouter une transaction",
    fields: (entry) => [text("label", "Libellé facultatif"), pick("kind", "Nature", kinds), money("amount_millimes", "Montant"),
      day("occurred_on", "Date"), pick("status", "Statut", choices({ confirmed: "Confirmée", pending: "En attente", reversed: "Annulée" })),
      ...(entry.kind === "business_receipt" ? [
        pick("income_source_id", "Source de revenu",
          current().data.profile.business.income_sources.map((source) => ({ value: source.id, label: source.label || "Source sans nom" }))),
        text("counterparty_key", "Référence client anonyme"),
      ] : []),
    ],
  },
  wallet_snapshots: {
    title: "Soldes et réserves", add: "Ajouter un relevé",
    fields: () => [day("as_of", "Date du relevé"), money("available_balance_millimes", "Solde disponible"),
      money("reserve_millimes", "Réserve disponible")],
  },
  operating_statements: {
    title: "Comptes d’exploitation", add: "Ajouter un relevé comptable",
    fields: () => [...periodInputs("period", "Exercice"), { ...money("net_revenue_millimes", "Chiffre d’affaires net"), signed: true },
      money("operating_expenses_millimes", "Charges hors coût des ventes"), money("cost_of_goods_sold_millimes", "Coût des ventes")],
  },
  obligation_payments: {
    title: "Suivi des échéances", add: "Ajouter une échéance",
    fields: () => [pick("obligation_id", "Engagement",
      current().data.profile.obligations.map((item) => ({ value: item.id, label: item.label || "Engagement sans nom" }))),
      day("due_on", "Date d’échéance"), day("paid_on", "Date du paiement"), bool("outstanding", "Toujours impayée ?")],
  },
};

function entryTitle(entry, index, key) {
  return entry.label || kinds.find((option) => option.value === entry.kind)?.label
    || entry.as_of || entry.due_on || entry.period?.start || `Élément ${index + 1}`;
}

function collection(key, list) {
  const config = records[key];
  const group = node("details", null, "collection");
  group.open = openCollections.get(key) ?? key === "transactions";
  group.addEventListener("toggle", () => openCollections.set(key, group.open));
  group.append(node("summary", `${config.title} (${list.length})`));
  if (key === "costs" && questionnaire.cost_examples.length) {
    group.append(node("p", `Exemples de catégories · ${questionnaire.cost_examples.join(", ")}`, "hint"));
  }
  list.forEach((entry, index) => {
    const row = node("details", null, "record");
    row.open = openRecords.get(entry.id) ?? false;
    row.addEventListener("toggle", () => openRecords.set(entry.id, row.open));
    const summary = node("summary", entryTitle(entry, index, key), "record-title");
    row.append(summary);
    const grid = node("div", null, "grid");
    for (const spec of config.fields(entry)) {
      grid.append(field(spec, getPath(entry, spec.key), (value) => {
        writePath(entry, spec.key, spec.integer && value != null ? Number(value) : value);
        if (spec.key === "behavior" && value !== "mixed") {
          delete entry.fixed_component_millimes;
          delete entry.variable_component_millimes;
        }
        summary.textContent = entryTitle(entry, index, key);
        changed();
        if (spec.key === "kind" || spec.key === "behavior") {
          renderProfileRecords();
          renderHistoryRecords();
        }
      }));
    }
    row.append(grid);
    const remove = node("button", "Retirer", "button secondary");
    remove.type = "button";
    remove.addEventListener("click", () => {
      list.splice(index, 1);
      changed();
      renderProfileRecords();
      renderHistoryRecords();
    });
    row.append(remove);
    group.append(row);
  });
  const add = node("button", config.add, "button secondary");
  add.type = "button";
  add.addEventListener("click", () => {
    const entry = { id: id(), provenance, ...config.defaults };
    const asOf = current().data.context.as_of;
    if (key === "transactions") Object.assign(entry, { kind: "business_receipt", occurred_on: asOf, status: "confirmed" });
    if (key === "wallet_snapshots") entry.as_of = asOf;
    if (key === "operating_statements") entry.period = clone(current().data.context.observation_period);
    openRecords.set(entry.id, true);
    openCollections.set(key, true);
    list.push(entry);
    changed();
    const next = collection(key, list);
    group.replaceWith(next);
    next.querySelector(".record:last-of-type input, .record:last-of-type select")?.focus();
  });
  group.append(add);
  return group;
}

function renderProfileRecords() {
  const { profile } = current().data;
  $("profile-records").replaceChildren(
    collection("income_sources", profile.business.income_sources),
    collection("costs", profile.costs), collection("obligations", profile.obligations), collection("goals", profile.goals),
    collection("economic_cycles", profile.business.economic_cycles),
    field({ label: "Liste des engagements complète", kind: "boolean" }, profile.obligations_disclosed,
      (value) => {
        profile.obligations_disclosed = value;
        changed();
      }),
  );
}

function renderFinancing() {
  const data = current().data;
  const terms = data.financing_terms;
  const container = $("financing-fields");
  const schedule = $("financing-schedule");
  if (!terms) {
    const add = node("button", "Renseigner une offre", "button secondary");
    add.type = "button";
    add.addEventListener("click", () => {
      data.financing_terms = { id: id(), provenance, installments: [] };
      changed();
      renderFinancing();
    });
    container.replaceChildren(add);
    schedule.replaceChildren();
    return;
  }
  container.replaceChildren(...[
    money("principal_millimes", "Montant proposé"), money("financing_cost_millimes", "Coût du financement"),
    money("fees_millimes", "Frais"), money("insurance_millimes", "Assurance"), day("disbursed_on", "Date de versement"),
  ].map((spec) => field(spec, terms[spec.key], (value) => {
    terms[spec.key] = value;
    changed();
  })));
  const controls = node("div", null, "score-controls");
  for (const [buttonLabel, update] of [
    ["Ajouter une échéance de financement", () => terms.installments.push({})],
    ["Retirer l’offre", () => { data.financing_terms = null; }],
  ]) {
    const button = node("button", buttonLabel, "button secondary");
    button.type = "button";
    button.addEventListener("click", () => {
      update();
      changed();
      renderFinancing();
    });
    controls.append(button);
  }
  const rows = terms.installments.map((entry, index) => {
    const row = node("div", null, "grid grid-three score-inputs");
    for (const spec of [day("due_on", "Échéance du financement"), money("amount_millimes", "Versement")]) {
      row.append(field(spec, entry[spec.key], (value) => {
        entry[spec.key] = value;
        changed();
      }));
    }
    const remove = node("button", "Retirer cette échéance", "button secondary");
    remove.type = "button";
    remove.addEventListener("click", () => {
      terms.installments.splice(index, 1);
      changed();
      renderFinancing();
    });
    row.append(remove);
    return row;
  });
  schedule.replaceChildren(controls, ...rows);
}

function renderHistoryRecords() {
  const { history } = current().data;
  $("history-records").replaceChildren(...[
    "transactions", "wallet_snapshots", "operating_statements", "obligation_payments",
  ].map((key) => collection(key, history[key])));
}

function renderCoverage() {
  const { history, context } = current().data;
  const period = context.observation_period;
  const existing = history.coverage.find((entry) => entry.period.start === period.start && entry.period.end === period.end);
  const valid = Boolean(period.start && period.end && context.as_of && period.start <= period.end && period.end <= context.as_of);
  const controls = streams.map(({ value, label }) => {
    const control = node("label");
    const input = node("input");
    input.type = "checkbox";
    input.value = value;
    input.checked = existing?.streams.includes(value) ?? false;
    input.disabled = !valid;
    control.append(input, document.createTextNode(label));
    input.addEventListener("change", () => {
      const checked = [...$("coverage").querySelectorAll("input:checked")].map((box) => box.value);
      history.coverage = history.coverage.filter((entry) => entry !== existing);
      if (checked.length) history.coverage.push({ id: existing?.id ?? id(), provenance, period: clone(period), streams: checked });
      changed();
      renderCoverage();
      [...$("coverage").querySelectorAll("input")].find((box) => box.value === value)?.focus();
    });
    return control;
  });
  $("coverage").replaceChildren(...controls);
}

function renderHistory() {
  const { context } = current().data;
  $("context-fields").replaceChildren(...[
    day("start", "Début de la période"),
    day("end", "Fin de la période"),
    day("as_of", "Date de l’analyse"),
  ].map((spec) => {
    const owner = spec.key === "as_of" ? context : context.observation_period;
    return field(spec, owner[spec.key], (value) => {
      owner[spec.key] = value;
      changed();
      renderCoverage();
    });
  }));
  renderCoverage();
  renderHistoryRecords();
}

function detailBlock(title, content, open = false) {
  const section = node("details", null, "result-block");
  section.open = open;
  section.append(node("summary", title), content);
  return section;
}

function table(headers, rows) {
  const wrapper = node("div", null, "table-wrap");
  const element = node("table");
  const heading = element.createTHead().insertRow();
  for (const name of headers) {
    const cell = node("th", name);
    cell.scope = "col";
    heading.append(cell);
  }
  const body = element.createTBody();
  for (const row of rows) {
    const entry = body.insertRow();
    for (const value of row) entry.insertCell().textContent = value;
  }
  wrapper.append(element);
  return wrapper;
}

function metric(title, amount) {
  const card = node("div", null, Number(amount) < 0 ? "metric negative" : "metric");
  card.append(node("span", title), node("strong", displayMoney(amount)));
  return card;
}

function showResults(result) {
  const features = result.features;
  const status = {
    covered: "Catégories de transactions complètes pour la période",
    partial: "Données disponibles pour une partie de l’analyse",
    insufficient_data: "Historique insuffisant",
  }[features.status];
  feedback("assessment-status", `${status} · ${features.confirmed_transaction_count} transaction(s) confirmée(s) · Moteur ${result.assessment.engine_version}`);
  const display = $("results");
  const cards = node("div", null, "metrics");
  for (const key of ["business_revenue_millimes", "operating_cash_flow_millimes", "disposable_cash_flow_millimes"]) {
    cards.append(metric(cashLabels[key], features.cash[key]));
  }
  display.replaceChildren(cards);
  if (Object.values(features.cash).some((value) => value == null)) {
    display.append(node("p", "Un tiret indique que les données requises manquent pour calculer le total.", "hint"));
  }
  if (features.income_periods.length) {
    const block = node("section", null, "result-block");
    const incomeTitle = features.income_basis === "harvest_windows" ? "Revenus par période de récolte" : "Revenus par mois complet";
    block.append(node("h3", incomeTitle));
    const maximum = features.income_periods.reduce((max, entry) => Math.max(max, Math.abs(Number(entry.revenue_millimes))), 1);
    for (const { period, revenue_millimes } of features.income_periods) {
      const row = node("div", null, "income-row");
      const track = node("div", null, "income-track");
      const bar = node("span", null, Number(revenue_millimes) < 0 ? "debit" : null);
      track.setAttribute("aria-hidden", "true");
      bar.style.width = `${100 * Math.abs(Number(revenue_millimes)) / maximum}%`;
      track.append(bar);
      row.append(
        node("span", `${dateFormat.format(new Date(period.start))} – ${dateFormat.format(new Date(period.end))}`),
        track, node("strong", displayMoney(revenue_millimes)),
      );
      block.append(row);
    }
    display.append(block);
  }

  const cashRows = Object.entries(cashLabels).map(([key, name]) => [
    name, displayMoney(features.cash[key]), displayMoney(features.observed_cash?.[key]),
  ]);
  display.append(detailBlock("Détail des flux", table(["Indicateur", "Total de la période", "Transactions saisies"], cashRows), true));

  const decimal = (value) => value == null ? "—" : numberFormat.format(Number(value));
  const percent = (value) => value == null ? "—" : `${numberFormat.format(Number(value) * 100)} %`;
  display.append(detailBlock("Comptabilité, épargne et engagements", table(["Indicateur", "Résultat"], [
    ["Résultat d’exploitation comptable", displayMoney(features.profit_millimes)],
    ["Marge d’exploitation", percent(features.operating_margin)],
    ["Solde disponible moyen des relevés", displayMoney(features.average_available_balance_millimes)],
    ["Dernier solde disponible", displayMoney(features.latest_available_balance_millimes)],
    ["Dernière réserve déclarée", displayMoney(features.reserve_millimes)],
    ["Couverture des dépenses par la réserve (mois)", decimal(features.liquidity_coverage_months)],
    ["Autonomie au rythme des dépenses observées (jours)", decimal(features.cash_runway_days)],
    ["Part des périodes avec des revenus positifs", percent(features.income_regularity)],
    ["Variabilité des revenus", percent(features.income_variability)],
    ["Part du premier client", percent(features.customer_concentration)],
    ["Part de la première source de revenus", percent(features.income_source_concentration)],
    ["Part de la capacité utilisée par la dette", percent(features.debt_burden)],
    ["Échéances payées à temps", percent(features.on_time_repayment_ratio)],
    ["Retards identifiés", decimal(features.late_payments)],
  ])));
  if (features.planned_costs.length) {
    const optionsLabel = (options, key) => options.find((entry) => entry.value === key)?.label ?? "—";
    const rows = features.planned_costs.map((group) => [
      optionsLabel(purposes, group.purpose), optionsLabel(costTypes, group.behavior), optionsLabel(frequencies, group.frequency),
      displayMoney(group.known_subtotal_millimes), String(group.missing_count),
    ]);
    display.append(detailBlock("Dépenses prévues saisies", table(["Usage", "Type", "Fréquence", "Sous-total connu", "Montants manquants"], rows)));
  }
  const coverageRows = streams.map(({ value, label }) => [
    label, `${features.coverage[value].covered_days} / ${features.observation_days}`,
    features.coverage[value].provenance.join(", ") || "—",
  ]);
  display.append(detailBlock("Couverture des données", table(["Catégorie", "Jours couverts", "Provenance"], coverageRows)));
}

const qualityLabels = {
  unavailable: "Indisponible", estimated: "Estimée", fictional: "Fictive", declared: "Déclarée",
  observed: "Observée", verified: "Vérifiée",
};
const scoreStatus = { assessed: "Évalué", provisional: "Provisoire", insufficient_data: "Données insuffisantes" };
const readinessStatus = {
  ready_for_review: "Dossier prêt pour examen", needs_evidence: "Justificatifs à compléter",
  insufficient_data: "Historique insuffisant",
};
const affordabilityStatus = {
  not_requested: "Aucun financement demandé",
  terms_incomplete: "Conditions du financement à compléter",
  requires_affordability_assessment: "Conditions renseignées. Capacité à financer l’offre à évaluer.",
};
const scoreNumber = new Intl.NumberFormat("fr-TN", { maximumFractionDigits: 2 });
const measure = (value) => value == null ? "Indisponible" : scoreNumber.format(Number(value));
const share = (value) => `${scoreNumber.format(Number(value) * 100)} %`;

function displayIndicator(item) {
  if (!item?.available) return "Indisponible";
  if (item.unit === "millimes") return displayMoney(item.value_millimes);
  if (item.unit === "ratio") return share(item.value);
  const suffix = { days: " j", months: " mois", count: "", points: " pts" }[item.unit];
  return measure(item.value) + suffix;
}

function evidenceList(items, emptyText) {
  if (!items.length) return node("p", emptyText, "hint");
  const list = node("ul", null, "finding-list");
  for (const item of items) {
    const entry = node("li", null, item.priority === "high" ? "finding-high" : null);
    const context = [
      item.reference,
      item.evidence?.available ? `${item.evidence.label} · ${displayIndicator(item.evidence)}` : null,
    ].filter(Boolean);
    entry.append(node("strong", item.reason), node("p", item.action));
    if (context.length) entry.append(node("span", context.join(" · "), "hint"));
    list.append(entry);
  }
  return list;
}

function contributionTable(result) {
  return table(["Critère", "Poids", "Indicateur", "Note sur 100", "Points au total", "Qualité"], result.contributions.map((item) => [
    item.indicator?.label || item.key,
    share(item.weight / result.coverage.total_weight),
    displayIndicator(item.indicator),
    measure(item.normalized_score),
    measure(item.contributed_points),
    qualityLabels[item.indicator?.evidence_quality] || "Indisponible",
  ]));
}

function scoreCard(result, className) {
  const block = node("article", null, className);
  const title = node("h3", result.label);
  const score = node("strong", result.score == null ? "Indisponible" : `${measure(result.score)} / 100`, "score-value");
  const context = node("p", `${scoreStatus[result.status]} · Couverture ${share(result.coverage.available_ratio)} · Données ${qualityLabels[result.evidence_quality].toLowerCase()}`, "hint");
  block.append(title, score, context);
  return block;
}

function showIntelligence(result) {
  document.dispatchEvent(new CustomEvent("jisra:assessment", { detail: result }));
  const { credit, financial_health: health, financial_dna: dna, credit_readiness: readiness, explanations } = result;
  const dashboard = $("intelligence-results");
  const economy = result.economic_context;
  const strategy = economy.seasonal ? "Analyse par cycles de récolte" : "Analyse des revenus irréguliers";
  const header = node("p", `${strategy} · ${dateFormat.format(new Date(result.assessment.observation_period.start))} – ${dateFormat.format(new Date(result.assessment.observation_period.end))}`, "hint");
  const scores = node("div", null, "grid intelligence-scores");
  const readinessCard = node("article", null, "score-card");
  readinessCard.append(node("h3", "Préparation au crédit"), node("strong", readinessStatus[readiness.status], "score-value"),
    node("p", affordabilityStatus[readiness.affordability_status], "hint"));
  scores.append(scoreCard(health, "score-card"), scoreCard(credit, "score-card"), readinessCard);
  const warnings = node("section", null, "result-block");
  warnings.append(node("h3", "Alertes financières"),
    evidenceList(explanations.risk_flags, "Aucune alerte sur les éléments disponibles."));
  const dimensions = node("section", null, "result-block");
  dimensions.append(node("h3", "ADN financier"));
  const chart = node("div", null, "dna-visual");
  const picker = node("div", null, "score-controls");
  const light = node("div");
  const radar = svgNode("svg", { viewBox: "0 0 260 240", "aria-hidden": "true" });
  const axes = Object.values(dna);
  const point = (index, radius) => {
    const angle = (2 * Math.PI * index / axes.length) - Math.PI / 2;
    return [130 + Math.cos(angle) * radius, 120 + Math.sin(angle) * radius];
  };
  for (const radius of [24, 48, 72, 96]) radar.append(svgNode("polygon", {
    points: axes.map((_, i) => point(i, radius).join(",")).join(" "), fill: "none", stroke: "#38504b",
  }));
  for (const [index, item] of axes.entries()) {
    const [x, y] = point(index, 96);
    const spoke = svgNode("path", { d: "M130 120L" + x + " " + y, stroke: "#38504b" });
    const marker = svgNode("circle", { cx: x, cy: y, r: 5, fill: "#142522", stroke: "#8faf9f" });
    radar.append(spoke, marker);
    if (item.score != null) {
      const [sx, sy] = point(index, 96 * Number(item.score) / 100);
      radar.append(svgNode("path", { d: "M130 120L" + sx + " " + sy, stroke: "#b8f875", "stroke-width": 3 }),
        svgNode("circle", { cx: sx, cy: sy, r: 4, fill: "#b8f875" }));
    }
    const trigger = node("button", item.label, "button secondary");
    trigger.type = "button";
    trigger.setAttribute("aria-pressed", "false");
    trigger.addEventListener("click", () => {
      for (const other of picker.children) other.setAttribute("aria-pressed", String(other === trigger));
      for (const end of radar.querySelectorAll("circle[data-axis]")) end.setAttribute("r", end === marker ? 8 : 5);
      light.replaceChildren(makeDimension(item));
    });
    marker.dataset.axis = index;
    picker.append(trigger);
  }
  function makeDimension(item) {
    const card = scoreCard(item, "dimension-card");
    if (item.score != null) {
      const meter = node("meter", null, "dna-meter");
      meter.min = 0;
      meter.max = 100;
      meter.value = Number(item.score);
      meter.setAttribute("aria-label", item.label);
      card.append(meter);
    }
    const detail = node("div");
    detail.append(node("p", item.explanation, "hint"), contributionTable(item));
    const advice = evidenceList(item.recommendations, "Aucune action suggérée pour cette dimension.");
    detail.append(advice);
    card.append(detailBlock("Détail de la dimension", detail));
    return card;
  }
  const reading = node("div");
  const caption = node("p", "Sélectionnez un axe pour lire son résultat et les preuves associées.", "hint");
  reading.append(picker, caption, light);
  chart.append(radar, reading);
  picker.firstElementChild?.click();
  dimensions.append(chart);
  const evidence = node("section", null, "result-block");
  evidence.append(
    node("h3", "Préparation du dossier de crédit"), node("strong", readinessStatus[readiness.status]),
    node("p", affordabilityStatus[readiness.affordability_status], "hint"),
    evidenceList(readiness.missing_information, "Aucun élément manquant relevé pour un examen du dossier."),
  );
  const breakdown = node("div");
  for (const score of [credit, health]) {
    const strengths = score.strengths.map((item) => item.indicator?.label || item.key);
    const weaknesses = score.weaknesses.map((item) => item.indicator?.label || item.key);
    const group = node("div", null, "score-inputs");
    group.append(
      node("h3", score.label), node("p", score.explanation, "hint"),
      node("p", `Part du poids fondée sur des données observées ou vérifiées · ${share(score.coverage.strong_evidence_ratio)}`, "hint"),
      contributionTable(score),
    );
    if (strengths.length) group.append(node("p", `Points forts · ${strengths.join(", ")}`, "hint"));
    if (weaknesses.length) group.append(node("p", `Points faibles · ${weaknesses.join(", ")}`, "hint"));
    breakdown.append(group);
  }
  dashboard.replaceChildren(
    header, scores, dimensions, warnings, evidence, detailBlock("Contributions et points forts", breakdown),
    detailBlock("Actions personnalisées", evidenceList(explanations.recommendations, "Aucune action proposée.")),
  );
  if (explanations.counterfactuals.length) {
    const rows = explanations.counterfactuals.map((item) => [
      item.assumption, displayMoney(item.change_millimes),
      `${measure(item.credit.baseline_score)} → ${measure(item.credit.alternative_score)}`,
      `${measure(item.financial_health.baseline_score)} → ${measure(item.financial_health.alternative_score)}`,
    ]);
    dashboard.append(detailBlock("Effet de changements hypothétiques", table(
      ["Hypothèse", "Variation", "Score de crédit", "Santé financière"], rows,
    )));
  }
}

async function runAssessment() {
  const invalid = [...document.querySelectorAll("input")].find((input) => !input.validity.valid);
  if (invalid) {
    for (let ancestor = invalid.parentElement; ancestor; ancestor = ancestor.parentElement) {
      if (ancestor.tagName === "DETAILS") ancestor.open = true;
    }
    invalid.reportValidity();
    return;
  }
  const run = revision;
  $("assess").disabled = true;
  $("intelligence-results").setAttribute("aria-busy", "true");
  $("intelligence-results").replaceChildren(node("p", "Analyse des données financières…", "empty"));
  feedback("assessment-status", "Calcul de la synthèse…");
  try {
    const response = await request("/api/v1/scoring/intelligence", current().data);
    if (run === revision) {
      showResults(response);
      showIntelligence(response);
    }
  } catch (error) {
    if (run === revision) {
      feedback("assessment-status", `Vérifiez les champs du dossier. ${error.message}`, true);
      $("intelligence-results").replaceChildren(node("p", "Corrigez les champs signalés dans la synthèse puis relancez l’analyse.", "empty"));
    }
  } finally {
    $("assess").disabled = false;
    $("intelligence-results").setAttribute("aria-busy", "false");
  }
}

async function start() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    if (saved?.drafts?.length) store = saved;
  } catch {
    feedback("storage-status", "Impossible de lire les brouillons enregistrés.", true);
  }
  $("new-profile").addEventListener("click", newProfile);
  $("profile-select").addEventListener("change", (event) => activate(event.target.value));
  $("assess").addEventListener("click", runAssessment);
  $("fixture-select").addEventListener("change", (event) => {
    const example = examples.find((item) => item.key === event.target.value);
    if (!example) return;
    const existing = store.drafts.find((draft) => draft.key === example.key);
    if (!existing) store.drafts.push(clone(example));
    activate((existing || example).data.profile.id);
    event.target.value = "";
  });
  const [sectorResult, fixtureResult] = await Promise.allSettled([
    request("/api/v1/scoring/onboarding/sectors"),
    request("/demo/fictional-profiles"),
  ]);
  if (sectorResult.status === "fulfilled") sectors = sectorResult.value;
  if (fixtureResult.status === "fulfilled") {
    examples = fixtureResult.value;
    selectOptions($("fixture-select"), examples.map(({ key, label }) => ({ value: key, label })), "", "Choisir un exemple");
  }
  if ([sectorResult, fixtureResult].some((result) => result.status === "rejected")) {
    feedback("storage-status", "Le serveur local ne répond pas à toutes les requêtes.", true);
  }
  if (current()) activate(store.current);
  else newProfile();
}

start();
