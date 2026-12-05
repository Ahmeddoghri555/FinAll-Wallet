"use strict";

let smartWorkspace = null;
let smartRows = [];
let preparedText = null;
let briefKey = null;
let briefLocale = "fr";

function openingResolution(host) {
  if (!workspaceView || workspaceView.wallet.spendable_millimes != null) {
    host.replaceChildren();
    return;
  }
  if (host.childElementCount && host.dataset.workspace === workspaceView.id) return;
  host.dataset.workspace = workspaceView.id;
  const block = node("div", null, "opening-resolution");
  let amount = null;
  const amountField = field(money("inline_opening", "Disponible de départ"), null, (value) => { amount = value; });
  const saveButton = node("button", "Renseigner le solde", "button secondary");
  saveButton.type = "button";
  const note = node("p", null, "feedback");
  note.setAttribute("role", "status");
  saveButton.addEventListener("click", () => {
    if (amount == null) {
      note.textContent = "Indiquez votre solde. Saisissez 0 seulement si le disponible est nul.";
      return;
    }
    const ws = workspaceView, draft = current(), value = amount;
    saveButton.disabled = true;
    afterWorkspace(async () => {
      if (current() !== draft || workspaceView?.id !== ws.id) return;
      const updated = await workspaceRequest("/" + ws.id, "PUT", {
        ...workspacePayload(draft), opening_spendable_millimes: value, expected_version: ws.version,
      });
      livingConfig(draft).opening_spendable_millimes = value;
      save();
      paintWorkspace(updated);
      configureLivingFields();
      feedback("living-status", "Solde de départ renseigné. Vérifiez votre opération avant de la confirmer.");
    }, host.id === "smart-opening" ? "smart-status" : "event-status").catch(() => {}).finally(() => { saveButton.disabled = false; });
  });
  const actions = node("div", null, "opening-actions");
  actions.append(amountField, saveButton);
  block.append(node("h3", "Quel est votre disponible de départ ?"),
    node("p", "Renseignez le montant pour enregistrer un mouvement payé. Une opération en attente peut rester dans le brouillon.", "hint"), actions, note);
  host.replaceChildren(block);
}

function smartProposalLink() {
  const host = $("smart-autopilot");
  host.replaceChildren();
  if (!workspaceView?.latest_proposal) return;
  const notice = node("div", null, "opening-resolution");
  const link = node("button", "Voir la répartition", "button secondary");
  link.type = "button";
  link.addEventListener("click", () => {
    $("smart-dialog").close();
    visit("portefeuille");
    requestAnimationFrame(() => $("allocation").scrollIntoView({ block: "start" }));
  });
  notice.append(node("p", "Une vente confirmée est prête à répartir. Ouvrez la proposition avant de saisir l’opération suivante.", "hint"), link);
  host.append(notice);
}

function smartMayChangeWorkspace() {
  const nextId = workspaceView?.id ?? null;
  if (nextId === smartWorkspace) return;
  smartWorkspace = nextId;
  smartRows = [];
  preparedText = null;
  $("smart-results").replaceChildren();
  $("smart-text").value = "";
  feedback("smart-status");
}

function openSmartSheet() {
  visit("portefeuille");
  afterWorkspace(async () => {
    if (!current()) {
      $("start-guided").click();
      return;
    }
    await syncWorkspace({ force: true });
    smartMayChangeWorkspace();
    openingResolution($("smart-opening"));
    smartProposalLink();
    if (!$("smart-dialog").open) $("smart-dialog").showModal();
    $("smart-text").focus({ preventScroll: true });
  });
}

const preparedTypes = eventKinds.filter(({ value }) => ["business_receipt", "operating_expense",
  "inventory_purchase", "debt_repayment", "personal_essential", "capital_expenditure"].includes(value));
const draftQuestions = {
  amount: "Quel est le montant exact en TND ?", date: "À quelle date a eu lieu cette opération ?",
  payment_status: "Le paiement a-t-il eu lieu ?", category: "Quel libellé décrit cette dépense ?",
  date_before_workspace: "La date précède l’état du portefeuille. Pour une opération plus ancienne, utilisez l’historique du dossier.",
};

function renderSmartRows(questions = []) {
  const results = $("smart-results");
  results.replaceChildren(...questions.map((question) => emptyMessage(question)));
  for (const row of smartRows) {
    const card = node("article", null, "prepared-operation");
    card.dataset.operationId = row.id;
    const title = preparedTypes.find(({ value }) => value === row.kind)?.label;
    const heading = node("div", null, "prepared-heading");
    heading.append(node("h3", title), node("span", row.applied ? "Enregistrée" : "À vérifier", "tag"));
    const evidence = node("blockquote", row.evidence, "prepared-evidence");
    evidence.dir = "auto";
    card.append(heading, evidence);
    if (row.amount_basis === "quantity_times_price") {
      card.append(node("p", "Montant calculé à partir de la quantité et du prix unitaire.", "hint"));
    }
    if (row.applied) {
      card.append(node("p", showMoney(row.amount_millimes) + " · " + (row.applied === "pending" ? "En attente" : "Confirmée"), "hint"));
      if (row.applied === "pending") {
        const confirm = node("button", "Marquer le paiement reçu ou effectué", "button secondary");
        confirm.type = "button";
        confirm.addEventListener("click", () => confirmSmartRow(row, card, true));
        card.append(confirm);
      }
    } else {
      const inputs = node("div", null, "grid");
      const options = settlementOptions(row.kind);
      const fields = [
        pick("kind", "Type d’opération", preparedTypes), money("amount_millimes", "Montant"),
        day("occurred_on", "Date"), pick("status", "État du paiement", paymentStatuses), text("label", "Catégorie ou libellé"),
      ];
      if (options.length) fields.push({ ...pick("settlement_key", "Échéance associée", options), placeholder: "Aucun lien" });
      for (const spec of fields) {
        inputs.append(field(spec, row[spec.key], (value) => {
          row[spec.key] = value;
          if (spec.key === "kind") {
            row.settlement_key = null;
            renderSmartRows();
            results.querySelector('[data-operation-id="' + row.id + '"] [data-field="kind"]').focus();
          }
        }));
      }
      if (row.cost_behavior) card.append(node("p", "Type de coût suggéré · " + costTypes.find(({ value }) => value === row.cost_behavior)?.label, "hint"));
      if (row.missing.length) card.append(node("p", row.missing.map((key) => draftQuestions[key]).filter(Boolean).join(" "), "hint"));
      const confirm = node("button", "Confirmer cette opération fictive", "button primary score-inputs");
      confirm.type = "button";
      confirm.addEventListener("click", () => confirmSmartRow(row, card));
      card.append(inputs, confirm);
    }
    const localStatus = node("p", row.error || "", "feedback error");
    localStatus.setAttribute("role", "status");
    card.append(localStatus);
    results.append(card);
  }
}

function confirmSmartRow(row, card, settle = false) {
  if (row.busy || (row.applied && !settle)) return;
  if (!row.amount_millimes || !row.occurred_on || (!row.status && !settle)) {
    card.querySelector('[role="status"]').textContent = "Précisez le montant, la date et l’état du paiement avant de confirmer.";
    return;
  }
  if ([...card.querySelectorAll("input")].some((input) => !input.reportValidity())) return;
  if (!settle && row.occurred_on < workspaceView.as_of) {
    card.querySelector('[role="status"]').textContent = "La date précède le portefeuille. Renseignez cette opération dans l’historique du dossier.";
    return;
  }
  const wsId = smartWorkspace;
  const operation = {
    id: row.id, kind: row.kind, amount_millimes: Number(row.amount_millimes),
    occurred_on: settle && row.occurred_on < workspaceView.as_of ? workspaceView.as_of : row.occurred_on,
    label: row.label || null, status: settle ? "confirmed" : row.status,
    settlement: row.settlement_key ? { envelope_key: row.settlement_key } : null,
  };
  const confirm = card.querySelector("button");
  confirm.disabled = true;
  row.busy = true;
  afterWorkspace(async () => {
    if (workspaceView?.id !== wsId) return;
    try {
      const result = await submitEvent(operation, { prepared: true });
      if (!result || workspaceView?.id !== wsId) return;
      row.applied = operation.status;
      row.error = null;
      feedback("smart-status", result.replay ? "Opération déjà enregistrée." : "Opération enregistrée. Vous pouvez vérifier les autres propositions.");
      smartProposalLink();
    } catch (error) {
      row.error = error.code === "OPENING_BALANCE_REQUIRED" ? "Renseignez le disponible de départ ci-dessus. Votre proposition est conservée."
        : error.code === "SETTLEMENT_NOT_ALLOWED" ? "Vérifiez le type de paiement, le montant et l’échéance associée." : error.message;
      openingResolution($("smart-opening"));
    } finally {
      row.busy = false;
      if (workspaceView?.id === wsId) renderSmartRows();
    }
  }, "smart-status");
}

$("smart-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const message = $("smart-text").value.trim();
  if (!message) {
    feedback("smart-status", "Décrivez d’abord une vente ou une dépense.", true);
    return;
  }
  if (message === preparedText && smartRows.length) {
    feedback("smart-status", "Les propositions de ce texte sont déjà affichées.");
    return;
  }
  const button = event.currentTarget.querySelector('[type="submit"]');
  button.disabled = true;
  feedback("smart-status", "Lecture de votre déclaration…");
  afterWorkspace(async () => {
    try {
      const ws = await syncWorkspace({ force: true });
      const preview = await workspaceRequest("/" + ws.id + "/transaction-preview", "POST", { text: message });
      if (ws.id !== smartWorkspace || message !== $("smart-text").value.trim()) return;
      preparedText = message;
      smartRows = preview.operations.map((item) => ({
        ...item, label: item.category,
        status: item.payment === "settled" ? "confirmed" : item.payment === "pending" ? "pending" : null,
      }));
      feedback("smart-status", smartRows.length ? "Vérifiez chaque proposition. Vous pouvez confirmer les opérations une par une." : "");
      renderSmartRows(preview.questions);
    } finally {
      button.disabled = false;
    }
  }, "smart-status");
});

for (const button of document.querySelectorAll("[data-smart]")) button.addEventListener("click", openSmartSheet);
$("smart-manual").addEventListener("click", () => {
  $("smart-dialog").close();
  showEventForm("business_receipt");
});
$("copilot-onboard").addEventListener("click", () => $("start-guided").click());

function paintBrief(data) {
  const host = $("brief-content");
  const ar = briefLocale === "ar";
  const choose = (fr, tn) => ar ? tn : fr;
  host.dir = ar ? "rtl" : "ltr";
  host.lang = briefLocale;
  $("brief-date").textContent = data.as_of;
  $("wallet-brief").textContent = data.priority_warning || data.opportunities[0]?.next_step || "";
  $("wallet-brief").dir = host.dir;
  const wallet = node("div", null, "wallet-grid");
  wallet.append(walletCard(choose("Disponible", "الموجود"), data.available_millimes),
    walletCard(choose("Total réservé", "الفلوس المحجوزة"), data.reserved_millimes),
    walletCard(choose("Enveloppes financées", "المغلفات المموّلة"), data.funded_envelopes_millimes));
  const activity = node("div", null, "brief-grid");
  const upcoming = node("section");
  upcoming.append(node("h3", choose("Engagements à 7 jours", "التزامات السبعة أيام الجاية")), financialRows(
    data.upcoming.map((item) => ({ title: item.label, subtitle: item.due_on + " · " + choose("Reste à couvrir", "مازال ناقص"),
      value: showMoney(item.uncovered_millimes) })), choose("Aucune échéance connue sur cette période.", "ما فمّاش خلصات معروفة في الفترة هاذي.")));
  const moments = node("section");
  const payments = [...data.recent_receipts, ...data.recent_payments].sort((a, b) => b.occurred_on.localeCompare(a.occurred_on));
  moments.append(node("h3", choose("Mouvements confirmés récents", "آخر العمليات المؤكّدة")), financialRows(payments.slice(0, 5).map((item) => ({
    title: item.label || (item.kind === "business_receipt" ? choose("Vente", "بيعة") : choose("Sortie", "خلصة")),
    subtitle: item.occurred_on + " · " + (item.kind === "business_receipt" ? choose("Entrée", "داخل") : choose("Sortie", "خارج")),
    value: showMoney(item.amount_millimes),
  })), choose("Aucune opération confirmée dans les sept derniers jours.", "ما فمّاش عمليات مؤكّدة في آخر سبعة أيام.")));
  activity.append(upcoming, moments);
  const actions = node("section", null, "score-inputs");
  actions.append(node("h3", choose("Opportunités à examiner", "شنوّة تنجّم تعمل؟")));
  for (const action of data.opportunities.slice(0, 3)) {
    const card = node("article", null, "brief-action");
    const details = node("div");
    const link = node("a", action.next_step, "text-link");
    link.href = "#" + action.view;
    details.append(node("h3", action.title), node("p", [action.evidence, action.constraint].join(" · "), "hint"),
      node("p", action.benefit, "hint"), link);
    if (action.missing.length) details.append(node("p", choose("Certaines informations restent à confirmer.", "مازال فمّا معلومات يلزم تتثبّت."), "hint"));
    card.append(details);
    if (action.amount_millimes != null) card.append(node("strong", showMoney(action.amount_millimes)));
    actions.append(card);
  }
  if (!data.opportunities.length) actions.append(emptyMessage(choose("Complétez une échéance ou un objectif pour obtenir une action adaptée.",
    "كمّل خلصة ولا هدف باش تشوف اقتراح يناسبك.")));
  host.replaceChildren(wallet);
  if (data.priority_warning) host.append(node("p", data.priority_warning, "brief-warning"));
  if (data.main_goal) host.append(node("p", choose("Objectif prioritaire · ", "الهدف الأول · ") + data.main_goal, "hint"));
  host.append(activity, actions);
  if (data.recurring_expenses.length) host.append(detailBlock(choose("Dépenses qui semblent se répéter", "مصاريف تنجم تتعاود"), financialRows(
    data.recurring_expenses.map((item) => ({ title: item.label,
      subtitle: item.count + choose(" achats confirmés · périodicité observée ", " شريات مؤكّدة · الفترة الملاحظة ") +
        item.typical_interval_days + choose(" jours", " نهار"),
      value: showMoney(item.last_amount_millimes) })), "")));
}

async function refreshBrief() {
  const ws = workspaceView;
  if (!ws) {
    briefKey = null;
    $("brief-date").textContent = "";
    $("wallet-brief").textContent = "";
    $("brief-content").replaceChildren(emptyMessage("Ouvrez un portefeuille pour voir les paiements et les prochaines décisions."));
    return;
  }
  const key = [ws.id, ws.version, briefLocale].join(":");
  if (key === briefKey) return;
  briefKey = key;
  try {
    const result = await workspaceRequest("/" + ws.id + "/brief?locale=" + briefLocale);
    if (key === briefKey && workspaceView?.id === ws.id && workspaceView.version === result.state_version) paintBrief(result);
  } catch {
    if (key === briefKey) {
      briefKey = null;
      $("brief-content").replaceChildren(emptyMessage("Le point du jour sera disponible après actualisation du portefeuille."));
    }
  }
}

$("brief-language").addEventListener("click", () => {
  briefLocale = briefLocale === "fr" ? "ar" : "fr";
  const button = $("brief-language");
  button.textContent = briefLocale === "ar" ? "En français" : "بالتونسي";
  button.lang = briefLocale === "ar" ? "fr" : "ar";
  button.dir = briefLocale === "ar" ? "ltr" : "rtl";
  button.setAttribute("aria-pressed", String(briefLocale === "ar"));
  refreshBrief();
});

document.addEventListener("jisra:workspace", () => {
  smartMayChangeWorkspace();
  openingResolution($("manual-opening"));
  openingResolution($("smart-opening"));
  smartProposalLink();
  for (const turn of $("assistant-result").querySelectorAll(".assistant-turn")) {
    if (+turn.dataset.version !== workspaceView?.version && !turn.querySelector(".stale-turn")) {
      turn.append(node("p", "Résultat d’un état antérieur du portefeuille.", "hint stale-turn"));
    }
  }
  refreshBrief();
});
