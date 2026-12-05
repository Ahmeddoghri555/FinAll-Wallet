"use strict";

const workspaceApi = "/api/v1/workspaces";
const horizons = [["7d", "7 jours"], ["30d", "30 jours"], ["1m", "1 mois"], ["3m", "3 mois"], ["6m", "6 mois"], ["12m", "12 mois"], ["cycle", "Cycle personnalisé"]];
const scopeOptions = choices({ DECLARED_ESTIMATE: "Hypothèses déclarées", OBSERVED_HISTORY: "Historique couvert" });
const forecastColors = ["#b8f875", "#47d8be", "#91b8ff", "#ffabb0", "#e7c682", "#ccabfd"];
let workspaceView = null;
let activeDraft = null;
let localQueue = Promise.resolve();
let refreshTimer;
let lastWalletEvent = null;
let assistantConversation = null;
const eventDraft = { kind: "business_receipt" };
const futureDraft = { mode: "DECLARED_ESTIMATE", income_change_percent: 0, cost_change_percent: 0, delay_days: 0 };

async function workspaceRequest(path = "", method = "GET", payload) {
  const response = await fetch(workspaceApi + path, {
    method, headers: payload ? { "Content-Type": "application/json" } : {}, body: payload ? JSON.stringify(payload) : undefined,
  });
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(Array.isArray(body.detail)
      ? body.detail.map(({ loc, msg }) => `${loc.slice(1).join(" › ")} · ${msg}`).join(" · ")
      : body.detail || `Erreur HTTP ${response.status}`);
    error.code = body.code;
    throw error;
  }
  return body;
}

function afterWorkspace(action, status = "living-status") {
  const next = localQueue.catch(() => {}).then(action);
  localQueue = next;
  next.catch((error) => feedback(status, error.message, true));
  return next;
}

function livingConfig(draft) {
  return draft.living ??= { buffers: {} };
}

function workspacePayload(draft) {
  const config = livingConfig(draft);
  return {
    dossier: draft.data, buffers: config.buffers ?? {},
    opening_spendable_millimes: config.opening_spendable_millimes,
    opening_reserve_millimes: config.opening_reserve_millimes,
  };
}

function localDatePlus(day, amount) {
  const parsed = new Date(day + "T00:00:00Z");
  parsed.setUTCDate(parsed.getUTCDate() + amount);
  return parsed.toISOString().slice(0, 10);
}

const eventKinds = kinds.filter(({ value }) => ["business_receipt", "operating_expense", "personal_essential",
  "debt_repayment", "loan_disbursement", "wallet_recharge", "inventory_purchase", "capital_expenditure",
  "internal_transfer", "refund_received", "customer_refund"].includes(value));
const paymentStatuses = choices({ confirmed: "Payée ou encaissée", pending: "En attente de paiement" });

function settlementOptions(kind) {
  const targetKind = {
    operating_expense: "expense", personal_essential: "expense", inventory_purchase: "expense",
    debt_repayment: "obligation", capital_expenditure: "goal",
  }[kind];
  if (!targetKind) return [];
  return (workspaceView?.wallet.upcoming || []).filter((entry) => entry.kind === targetKind && entry.target_millimes !== "0")
    .map((entry) => ({ value: entry.key, label: [entry.label, entry.due_on, showMoney(entry.funded_millimes) + " réservé"].filter(Boolean).join(" · ") }));
}

function configureEventFields() {
  const targets = settlementOptions(eventDraft.kind);
  const specs = [pick("kind", "Type d’opération", eventKinds), money("amount_millimes", "Montant de l’opération"),
    text("label", "Libellé facultatif"), day("occurred_on", "Date de l’opération"), pick("status", "Statut", paymentStatuses)];
  if (targets.length) specs.push({ ...pick("settlement_key", "Échéance ou objectif à régler", targets), placeholder: "Aucun lien" });
  if (["refund_received", "customer_refund"].includes(eventDraft.kind)) {
    const originalKinds = eventDraft.kind === "customer_refund" ? ["business_receipt"]
      : ["operating_expense", "inventory_purchase", "personal_essential", "capital_expenditure", "debt_repayment"];
    const payments = (workspaceView?.wallet.timeline || []).filter((entry) =>
      entry.simulated && entry.status === "confirmed" && originalKinds.includes(entry.kind));
    specs.push({ ...pick("refund_id", "Paiement d’origine", payments.map((entry) => ({
      value: entry.id, label: [entry.label || eventKinds.find(({ value }) => value === entry.kind)?.label,
        entry.occurred_on, showMoney(entry.amount_millimes)].join(" · "),
    }))), placeholder: "Aucun paiement lié" });
  }
  $("event-fields").replaceChildren(...specs.map((spec) => field(spec,
    eventDraft[spec.key] ?? (spec.kind === "date" ? workspaceView?.as_of : spec.key === "status" ? "confirmed" : null),
    (value) => {
      eventDraft[spec.key] = value;
      if (spec.key === "kind") {
        delete eventDraft.settlement_key;
        delete eventDraft.refund_id;
        configureEventFields();
        $("event-fields").querySelector('[data-field="kind"]').focus();
      }
    })));
}

function configureLivingFields() {
  const draft = current();
  if (!draft) return;
  const config = livingConfig(draft);
  const buffers = config.buffers ??= {};
  const wallet = [
    money("opening_spendable_millimes", "Disponible à l’ouverture"),
    money("opening_reserve_millimes", "Réserves à l’ouverture"),
  ].map((spec) => field(spec, config[spec.key], (value) => { config[spec.key] = value; save(); }));
  const needs = [
    money("working_capital_millimes", "Fonds de roulement cible"),
    money("seasonal_millimes", "Réserve saisonnière cible"),
    money("emergency_millimes", "Réserve d’urgence cible"),
    { key: "income_disclosed", label: "Toutes les recettes prévues sont renseignées", kind: "boolean" },
    { key: "costs_disclosed", label: "Toutes les dépenses prévues sont renseignées", kind: "boolean" },
  ].map((spec) => field(spec, buffers[spec.key], (value) => {
    if (spec.kind === "boolean") buffers[spec.key] = value === true;
    else buffers[spec.key] = value;
    save();
  }));
  $("living-controls").replaceChildren(...wallet, ...needs);
  configureEventFields();
  const goalOptions = draft.data.profile.goals.map((goal) => ({ value: goal.id, label: goal.label || "Objectif" }));
  const seasonOptions = draft.data.profile.business.economic_cycles.filter((cycle) => cycle.harvest_period)
    .map((cycle) => ({ value: cycle.id, label: cycle.label }));
  const sources = draft.data.profile.business.income_sources.map((item) => ({ value: item.id, label: item.label }));
  const simulationFields = [
    pick("mode", "Données de projection", scopeOptions),
    { key: "income_change_percent", label: "Variation des recettes (%)", kind: "text" },
    { key: "cost_change_percent", label: "Variation des dépenses (%)", kind: "text" },
    { key: "household_change_percent", label: "Variation du foyer (%)", kind: "text" },
    { key: "commitment_change_percent", label: "Variation des engagements (%)", kind: "text" },
    pick("harvest_cycle_id", "Récolte simulée", seasonOptions),
    pick("harvest_income_source_id", "Recette liée à la récolte", sources),
    { key: "harvest_loss_percent", label: "Perte de récolte (%)", kind: "count" },
    { key: "delay_days", label: "Retard de paiement (jours)", kind: "count" },
    money("investment_millimes", "Coût du projet"),
    day("investment_on", "Date du projet"),
    day("cycle_end", "Fin du cycle personnalisé"),
    pick("goal_id", "Objectif pour le financement", goalOptions),
    money("protected_reserve_millimes", "Réserve à protéger"),
    money("lower_cost_millimes", "Option à moindre coût"),
    { key: "delayed_months", label: "Report du projet (mois)", kind: "count" },
    { key: "use_financing", label: "Comparer avec l’offre saisie dans le profil", kind: "boolean" },
    { key: "installments_count", label: "Variante · nombre de mensualités", kind: "count" },
    day("first_installment_on", "Variante · première mensualité"),
  ];
  const mainKeys = new Set(["mode", "investment_millimes", "investment_on", "income_change_percent", "cost_change_percent"]);
  const financeKeys = new Set(["goal_id", "investment_millimes", "investment_on", "protected_reserve_millimes", "lower_cost_millimes",
    "delayed_months", "use_financing", "installments_count", "first_installment_on"]);
  const render = (host, specs, mirror) => $(host).replaceChildren(...specs.map((spec) =>
    field(spec, futureDraft[spec.key], (value) => {
      futureDraft[spec.key] = value;
      const input = $(mirror).querySelector('[data-field="' + spec.key + '"]');
      if (input) input.value = spec.kind === "money" ? moneyInput(value) : value ?? "";
    })));
  render("future-fields", simulationFields.filter((spec) => mainKeys.has(spec.key)), "finance-fields");
  render("future-advanced", simulationFields.filter((spec) => !mainKeys.has(spec.key)), "finance-fields");
  render("finance-fields", simulationFields.filter((spec) => financeKeys.has(spec.key)), "future-fields");
}

function resetWorkspace() {
  workspaceView = null;
  lastWalletEvent = null;
  assistantConversation = null;
  for (const key of Object.keys(eventDraft)) delete eventDraft[key];
  eventDraft.kind = "business_receipt";
  for (const key of Object.keys(futureDraft)) delete futureDraft[key];
  Object.assign(futureDraft, { mode: "DECLARED_ESTIMATE", income_change_percent: 0, cost_change_percent: 0, delay_days: 0 });
  $("replay-event").hidden = true;
  $("confirm-pending-event").hidden = true;
  $("event-form").hidden = true;
  $("open-workspace").textContent = "Ouvrir le portefeuille";
  $("living-summary").replaceChildren(node("p", "Ouvrez un dossier pour voir son disponible et ses échéances.", "empty"));
  for (const name of ["allocation", "wallet-history", "world-results", "assistant-result", "passport-result"]) $(name).replaceChildren();
  $("future-results").replaceChildren(node("p", "Comparez les scénarios pour afficher les projections.", "empty"));
  $("finance-results").replaceChildren(node("p", "Indiquez un objectif ou un coût pour explorer le financement.", "empty score-inputs"));
  for (const name of ["living-status", "event-status", "future-status", "finance-status", "assistant-status"]) feedback(name);
  document.dispatchEvent(new Event("jisra:workspace"));
}

async function syncWorkspace({ force = false, update = false, reload = false } = {}) {
  const draft = current();
  if (!draft) throw Error("Créez d’abord un dossier.");
  const config = livingConfig(draft);
  let result = null;
  if (config.workspace_id) {
    try {
      result = !reload && workspaceView?.id === config.workspace_id ? workspaceView : await workspaceRequest("/" + config.workspace_id);
      if (update) result = await workspaceRequest("/" + result.id, "PUT", {
        ...workspacePayload(draft), expected_version: result.version,
      });
    } catch (error) {
      if (error.code === "STALE_STATE") {
        const fresh = await workspaceRequest("/" + config.workspace_id);
        if (current() === draft) paintWorkspace(fresh);
        throw error;
      }
      if (error.code !== "WORKSPACE_NOT_FOUND") throw error;
      config.workspace_id = null;
    }
  }
  if (!result && force) {
    result = await workspaceRequest("", "POST", workspacePayload(draft));
    config.workspace_id = result.id;
    save();
  }
  if (result && draft === current()) {
    paintWorkspace(result);
    try {
      const estimate = await workspaceRequest("/" + result.id + "/estimate");
      if (draft === current() && workspaceView?.version === result.version) paintEstimate(estimate);
    } catch (error) {
      if (draft === current()) feedback("living-status", error.message, true);
    }
  }
  return result;
}

function showMoney(amount) {
  return amount == null ? "À renseigner" : displayMoney(amount);
}

function walletCard(title, amount, style = "") {
  const card = node("div", null, "wallet-card " + style);
  card.append(node("span", title), node("strong", showMoney(amount)));
  return card;
}

function paintWorkspace(view) {
  workspaceView = view;
  const wallet = view.wallet;
  $("workspace-meta").textContent = `Démonstration fictive · État ${view.version} · ${view.as_of}`;
  $("open-workspace").textContent = "Actualiser le portefeuille";
  $("event-form").hidden = false;
  const cards = node("div", null, "wallet-grid");
  const card = walletCard("Disponible · Carte virtuelle Jisra", wallet.spendable_millimes, "wallet-primary");
  card.append(node("small", "FinAll Wallet · Démonstration"));
  cards.append(card, walletCard("Total liquide", wallet.total_liquid_millimes),
    walletCard("Enveloppes financées", wallet.envelope_total_millimes),
    walletCard("Autre réserve", wallet.preexisting_reserve_millimes));
  $("living-summary").replaceChildren(cards, node("div", null, "estimate-box"));
  const transactions = node("section", null, "surface");
  const targets = node("section", null, "surface");
  const timeline = [...wallet.timeline].reverse().sort((a, b) => b.occurred_on.localeCompare(a.occurred_on)).map((item) => ({
    title: item.label || kinds.find(({ value }) => value === item.kind)?.label || item.kind,
    subtitle: item.occurred_on + (item.simulated ? " · Fictif" : " · Dossier fourni"),
    value: showMoney(item.amount_millimes), statusClass: item.status,
    status: { confirmed: "Confirmée", pending: "En attente", reversed: "Annulée" }[item.status] || item.status,
  }));
  transactions.append(node("h3", "Opérations récentes"), financialRows(timeline.slice(0, 8), "Aucune opération enregistrée."));
  if (timeline.length > 8) transactions.append(detailBlock("Opérations précédentes", financialRows(timeline.slice(8), "")));
  const funding = wallet.upcoming.map((item) => ({
    title: item.label, subtitle: [item.due_on, "Besoin · " + showMoney(item.target_millimes)].filter(Boolean).join(" · "),
    value: showMoney(item.funded_millimes) + " réservé",
    progress: item.target_millimes != null && BigInt(item.target_millimes) > 0n
      ? { target: item.target_millimes, funded: item.funded_millimes } : null,
  }));
  targets.append(node("h3", "Enveloppes et besoins"), financialRows(funding.slice(0, 6), "Ajoutez une échéance ou un objectif pour les suivre ici."));
  if (funding.length > 6) targets.append(detailBlock("Tous les besoins", financialRows(funding.slice(6), "")));
  if (wallet.envelopes.length) targets.append(detailBlock("Montants effectivement réservés", financialRows(
    wallet.envelopes.map((item) => ({ title: item.label, value: showMoney(item.held_millimes) })), "")));
  const actions = node("div", null, "score-controls score-inputs");
  for (const [key, label] of [["operating_expense", "Payer une dépense"], ["business_receipt", "Recevoir une vente"]]) {
    const button = node("button", label, "button secondary");
    button.type = "button";
    button.addEventListener("click", () => showEventForm(key));
    actions.append(button);
  }
  $("wallet-history").className = "wallet-feed";
  $("wallet-history").replaceChildren(transactions, targets);
  transactions.append(actions);
  paintProposal(view.latest_proposal);
  document.dispatchEvent(new Event("jisra:workspace"));
}

function paintEstimate(data) {
  document.dispatchEvent(new CustomEvent("jisra:estimate", { detail: data }));
  const box = $("living-summary").querySelector(".estimate-box");
  if (!box) return;
  box.replaceChildren(node("h3", "Vue mensuelle déclarée"));
  const metrics = node("div", null, "wallet-grid");
  metrics.append(walletCard("Recettes", data.monthly_income_millimes),
    walletCard("Dépenses", data.monthly_costs_millimes),
    walletCard("Reste après engagements", data.monthly_surplus_millimes));
  box.append(metrics);
  if (data.missing.length) box.append(node("p", "Complétez les montants et fréquences et confirmez les listes dans les hypothèses.", "hint"));
}

function svgNode(tag, attributes = {}) {
  const item = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) item.setAttribute(key, value);
  return item;
}

function paintProposal(proposal) {
  const host = $("allocation");
  host.replaceChildren();
  if (!proposal) return;
  const panel = node("article", null, "allocation-card");
  const header = node("div", null, "allocation-head");
  const heading = node("div");
  heading.append(node("h2", "Money Autopilot"), node("p", "Vente confirmée à répartir", "hint"));
  header.append(heading, node("strong", showMoney(proposal.eligible_millimes)));
  panel.append(header);
  const strategies = { due_dates: "Priorité aux échéances", protect_liquidity: "Protéger le disponible", investment_first: "Accélérer un objectif" };
  const available = [workspaceView?.latest_proposal, ...(workspaceView?.alternative_proposals || [])].filter(Boolean);
  if (available.length > 1) {
    panel.append(field(pick("proposal", "Stratégie de répartition", available.map((item) => ({
      value: item.id, label: strategies[item.strategy],
    }))), proposal.id, (value) => {
      const selected = available.find((item) => item.id === value);
      if (selected) paintProposal(selected);
    }));
  }
  const peaks = proposal.allocations.filter((line) => BigInt(line.allocated_millimes) > 0n);
  if (peaks.length) {
    const svg = svgNode("svg", { viewBox: "0 0 320 126", class: "allocation-flow", "aria-hidden": "true" });
    peaks.forEach((entry, index) => {
      const y = 13 + (100 * index) / Math.max(1, peaks.length - 1);
      const width = Math.max(2, 28 * Number(entry.allocated_millimes) / Number(proposal.eligible_millimes));
      svg.append(svgNode("path", { d: `M12 62 C116 62 154 ${y} 307 ${y}`, "stroke-width": width,
        fill: "none", stroke: forecastColors[index % forecastColors.length], class: "flow-path" }));
    });
    panel.append(svg);
  }
  const branches = node("ul", null, "rows flow-rows");
  for (const entry of proposal.allocations) {
    const row = node("li");
    const text = node("div");
    if (peaks.includes(entry)) {
      const marker = node("span", null, "line-color");
      marker.style.background = forecastColors[peaks.indexOf(entry) % forecastColors.length];
      text.append(marker);
    }
    text.append(node("strong", entry.need.label), node("small", entry.need.reason),
      node("small", "Reste à financer · " + showMoney(entry.remaining_millimes)));
    row.append(text, node("b", showMoney(entry.allocated_millimes)));
    branches.append(row);
  }
  panel.append(branches);
  panel.append(node("p", `Non alloué · ${showMoney(proposal.unallocated_millimes)}`, "hint"));
  const confirm = node("button", "Appliquer aux enveloppes fictives", "button primary score-inputs");
  confirm.type = "button";
  confirm.addEventListener("click", () => afterWorkspace(async () => {
    if (!workspaceView?.latest_proposal) return;
    confirm.disabled = true;
    try {
      const updated = await workspaceRequest(`/${workspaceView.id}/proposals/${proposal.id}/confirm`, "POST",
        { expected_version: workspaceView.version, confirmed: true });
      paintWorkspace(updated);
      feedback("living-status", "Enveloppes mises à jour. Le total du portefeuille est conservé.");
      showToast("Répartition confirmée. Votre total liquide est conservé.");
      await refreshWorkspaceResults();
      if ($("future-results").querySelector(".twin-chart")) await runFuture(false);
    } finally { confirm.disabled = false; }
  }));
  panel.append(confirm);
  host.append(panel);
}

async function refreshWorkspaceResults() {
  if (!workspaceView) return;
  const ws = workspaceView;
  const result = await workspaceRequest("/" + ws.id + "/assessment");
  if (workspaceView === ws) {
    showResults(result);
    showIntelligence(result);
  }
  const moneyView = await workspaceRequest("/" + ws.id + "/estimate");
  if (workspaceView === ws) paintEstimate(moneyView);
  if (workspaceView === ws && $("passport-result").childElementCount) await loadPassport(ws);
}

async function submitEvent(event, { prepared = false } = {}) {
  const ws = await syncWorkspace({ force: true });
  const result = await workspaceRequest("/" + ws.id + "/events", "POST", { expected_version: ws.version, event });
  if (current()?.living?.workspace_id !== ws.id) return;
  paintWorkspace(result.workspace);
  if (!prepared && event.status === "confirmed") {
    delete eventDraft.settlement_key;
    delete eventDraft.refund_id;
  }
  configureLivingFields();
  if (!prepared) {
    $("confirm-pending-event").hidden = event.status !== "pending";
    $("replay-event").hidden = false;
  }
  const removal = !prepared && event.status === "confirmed" && !result.replay;
  if (removal) {
    delete eventDraft.amount_millimes;
    delete eventDraft.label;
    eventDraft.status = "confirmed";
    configureLivingFields();
    if ($("event-dialog").open) $("event-dialog").close();
  }
  const message = result.replay ? "Événement déjà traité. Soldes et enveloppes conservés."
    : event.status === "pending" ? "Opération en attente. Les soldes restent inchangés."
    : result.movement?.envelope_delta_millimes?.startsWith("-") ? "Paiement imputé à l’enveloppe sélectionnée."
    : result.proposal ? "Vente reçue. Votre proposition est prête." : "Opération fictive enregistrée.";
  feedback("living-status", message);
  feedback("event-status", message);
  showToast(message);
  if (result.proposal && removal) $("allocation").scrollIntoView({ block: "nearest" });
  $("living-summary").classList.remove("pulse-confirmed");
  requestAnimationFrame(() => $("living-summary").classList.add("pulse-confirmed"));
  try {
    await refreshWorkspaceResults();
    if ($("future-results").querySelector(".twin-chart")) await runFuture(false);
  } catch {
    feedback("living-status", "Opération enregistrée. Actualisez les projections pour les remettre à jour.", true);
  }
  return result;
}

function forecastChart(cases) {
  const plotted = cases.flatMap(({ outlook }) => outlook.periods.map((entry) => entry.closing_millimes).filter((value) => value != null).map(Number));
  if (!plotted.length) return emptyMessage("Trésorerie indisponible sur cet horizon. Consultez les données manquantes.");
  const low = Math.min(0, ...plotted), high = Math.max(1, ...plotted);
  const height = 224, left = 110, span = 549;
  const yFor = (amount) => 190 - 169 * (amount - low) / (high - low);
  const graph = node("div");
  const chart = svgNode("svg", { viewBox: "0 0 686 " + height, class: "forecast-chart", role: "img",
    "aria-label": "Trésorerie projetée selon quatre scénarios. Le relevé des valeurs suit le graphique." });
  const readout = node("p", null, "chart-checkpoint");
  readout.setAttribute("aria-live", "polite");
  for (const value of new Set([high, 0, low])) {
    const y = yFor(value);
    chart.append(svgNode("path", { d: "M" + left + " " + y + "H670", stroke: "#526875", "stroke-dasharray": value === 0 ? "5 4" : "2 7" }));
    const label = svgNode("text", { x: left - 8, y: y + 4, fill: "#b8c6d1", "text-anchor": "end", "font-size": 13 });
    label.textContent = displayMoney(BigInt(Math.round(value))).replace(/,\d{3} TND$/, " TND");
    chart.append(label);
  }
  const series = cases[0].outlook.periods;
  const column = (index, length) => left + (index + .52) * span / length;
  const choose = (index) => {
    readout.textContent = series[index].period.end + " · " +
      cases.map(({ label, outlook }) => label + " " + showMoney(outlook.periods[index]?.closing_millimes)).join(" · ");
  };
  for (const [index, { outlook, color }] of cases.entries()) {
    let path = "", continuous = false;
    outlook.periods.forEach((period, index) => {
      if (period.closing_millimes == null) { continuous = false; return; }
      const x = column(index, outlook.periods.length), y = yFor(Number(period.closing_millimes));
      path += (continuous ? " L" : " M") + x.toFixed(2) + " " + y.toFixed(2);
      chart.append(svgNode("circle", { cx: x, cy: y, r: 4, fill: color }));
      continuous = true;
    });
    if (path) chart.append(svgNode("path", { d: path, stroke: color, "stroke-width": 3, fill: "none",
      "stroke-dasharray": index === 2 ? "6 4" : index === 3 ? "2 5" : "none" }));
  }
  series.forEach((period, index) => {
    const step = span / series.length;
    const hit = svgNode("rect", { x: column(index, series.length) - step / 2, y: 16, width: step, height: 185, fill: "transparent" });
    hit.addEventListener("pointerenter", () => choose(index));
    hit.addEventListener("click", () => choose(index));
    chart.append(hit);
    if (index !== 0 && index !== series.length - 1 && series.length > 5) return;
    const label = svgNode("text", { x: column(index, series.length), y: 214, fill: "#b8c6d1", "text-anchor": "middle", "font-size": 13 });
    label.textContent = period.period.end.slice(5).split("-").reverse().join("/");
    chart.append(label);
  });
  const control = node("input");
  control.type = "range"; control.min = 0; control.max = Math.max(0, series.length - 1); control.value = control.max;
  control.disabled = series.length <= 1;
  const field = node("label", "Lire la période projetée");
  field.append(control);
  if (series.length) choose(Number(control.value));
  control.addEventListener("input", () => choose(Number(control.value)));
  graph.append(chart, field, readout);
  return graph;
}

function showTwin(result) {
  const cases = [
    ["Référence", result.baseline], ["Projet", result.proposed], ["Croissance", result.growth], ["Adverse", result.adverse],
  ].map(([label, outlook], index) => ({ label, outlook, color: forecastColors[index] }));
  const chart = node("div", null, "twin-chart");
  const legend = node("ul", null, "chart-legend");
  cases.forEach(({ label, color }) => {
    const item = node("li", label);
    item.style.borderColor = color;
    legend.append(item);
  });
  chart.append(legend, forecastChart(cases), detailBlock("Relevé des valeurs par période", table(["Fin de période", ...cases.map((item) => item.label)],
    result.baseline.periods.map((period, index) => [
      period.period.end, ...cases.map(({ outlook }) => showMoney(outlook.periods[index]?.closing_millimes)),
    ]))));
  const checkpoints = node("div", null, "wallet-grid score-inputs");
  checkpoints.append(walletCard("Solde final · Projet", result.proposed.periods.at(-1)?.closing_millimes),
    walletCard("Point bas · Projet", result.proposed.minimum_closing_millimes),
    walletCard("Réserves protégées", result.proposed.protected_millimes));
  chart.prepend(checkpoints);
  const funds = result.reverse_financing;
  const labels = { unavailable: "À documenter", cash_shortfall: "Déficit projeté",
    no_projected_shortfall: "Aucun déficit projeté", partial_horizon: "Échéancier au-delà de l’horizon",
    protected_reserve_needed: "Réserve protégée sollicitée" };
  const finance = node("section", null, "surface result-block");
  const financingSummary = node("div", null, "wallet-grid score-inputs");
  financingSummary.append(walletCard("Coût du projet", funds.project_cost_millimes),
    walletCard("Besoin restant", funds.financing_gap_millimes), walletCard("Réserve protégée", funds.protected_reserve_millimes));
  finance.append(node("h3", "Financer mon projet"), financingSummary);
  const financingDetails = table(["Indicateur", "Résultat"], [
    ["Coût du projet", showMoney(funds.project_cost_millimes)], ["Épargne déjà dédiée", showMoney(funds.funded_millimes)],
    ["Disponible mobilisable", showMoney(funds.usable_cash_millimes)], ["Besoin restant", showMoney(funds.financing_gap_millimes)],
    ["Réserve à protéger", showMoney(funds.protected_reserve_millimes)],
    ["Contribution mensuelle", showMoney(funds.monthly_capacity_millimes)],
    ["Durée d’autofinancement", funds.self_financing_months == null ? "À documenter" : `${funds.self_financing_months} mois`],
    ["Récupération projetée", result.break_even_on || "À documenter"],
    ["Avec l’offre · scénario normal", labels[funds.normal_affordability]],
    ["Avec l’offre · scénario adverse", labels[funds.adverse_affordability]],
  ]);
  const options = { self_financing: "Autofinancement immédiat", progressive_savings: "Épargne progressive", delayed_investment: "Projet reporté",
    lower_cost: "Option à moindre coût", supplied_offer: "Offre fournie", alternative_supplied_offer: "Autre offre fournie" };
  const stress = { ...labels, conditional: "Sous hypothèse", cash_gap: "Montant à couvrir", affordable_now: "Couvert par le disponible" };
  if (result.options.length) {
    const comparisons = node("div", null, "asset-grid score-inputs");
    for (const item of result.options) {
      const option = walletCard(options[item.code] || item.code, item.gap_millimes);
      option.append(node("p", "Écart à couvrir · " + (stress[item.stress] || item.stress), "hint"),
        financialRows([
          { title: "Solde final", value: showMoney(item.final_cash_millimes) },
          { title: "Total à rembourser", value: showMoney(item.repayment_total_millimes) },
          { title: "Mensualité", value: showMoney(item.monthly_payment_millimes) },
          { title: "Date projetée", value: item.timing || "À déterminer" },
        ], ""));
      comparisons.append(option);
    }
    finance.append(comparisons);
  }
  if (result.offer) finance.append(detailBlock("Échéancier de l’offre", table(["Date", "Versement"], [
    ...result.offer.schedule.map((item) => [item.due_on, showMoney(item.amount_millimes)]),
    ["Total à rembourser", showMoney(result.offer.total_repayment_millimes)],
    ["Coût du financement", showMoney(result.offer.total_cost_millimes)],
  ])));
  finance.append(detailBlock("Capacité, délais et hypothèses", financingDetails));
  const goals = node("section", null, "result-block");
  goals.append(node("h3", "Mes objectifs"), result.goals.length ? table(["Objectif", "Déjà financé", "Reste", "Par mois", "Date estimée"],
    result.goals.map((item) => [item.label, showMoney(item.funded_millimes), showMoney(item.remaining_millimes),
      showMoney(item.monthly_contribution_millimes), item.completion_on || "—"])) : node("p", "Ajoutez un objectif depuis votre activité.", "hint"));
  const notices = [...result.proposed.risks, ...result.adverse.risks];
  if (notices.length) chart.append(node("h3", "Points de vigilance"),
    ...notices.map((item) => node("p", `${item.at} · ${item.action}`, "hint")));
  chart.append(node("p", [...result.scenario_assumptions, ...result.baseline.assumptions].join(" "), "hint"));
  $("future-results").replaceChildren(chart, goals);
  $("finance-results").replaceChildren(finance);
  paintBusinessWorld(result, cases);
}

const worldEnvironments = {
  farm: ["Exploitation agricole", "M96 108 182 69 265 109 180 149Z M113 111l77-35m-57 43 77-35m-57 44 77-36m-54 47 76-36 M224 63l27-28 28 29v22h-55z M247 85V64h14v21"],
  home: ["Activité à domicile", "M106 128V71l48-32 52 31v60l-51 27z M94 79l60-45 61 39 M155 157V98l51-28 M118 89l23 13v26l-23-13z M165 119l22-12v31l-22 11z"],
  bakery: ["Boulangerie et pâtisserie", "M101 113V60l67-31 65 29v56l-66 34z M101 60l66 31 66-33 M167 91v57 M113 82l43 22v19l-43-22z M178 108l35-17v30l-35 17z M190 120v-12a9 9 0 0 1 12-7v13"],
  shop: ["Commerce", "M100 118V65l68-33 65 33v53l-65 33Z M95 78l73 37 71-38 M100 65l68 36 65-36 M168 101v50 M113 101l31 15v17l-31-15z M183 119l29-14v25l-29 15z"],
  workshop: ["Atelier d’artisanat", "M99 108 165 75 235 109 165 143Z M99 108v15l66 33 70-35v-12m-70 34v13m-54-27v27m43-5v26m70-52v25 M116 90V54l61 29v17 M116 54l21-12 62 28-22 13 M133 66v20m13-15v17m13-8v11"],
  studio: ["Espace indépendant", "M99 118l65-32 69 33-69 34z M99 118v11l65 33 69-33v-10m-70 34v9 M119 141v20m92-19v18 M126 95V52l66 32v43l-66-32z M137 66l44 22v22l-44-22z M141 110l16 12-12 7-16-9z"],
  custom: ["Espace d’activité", "M103 116V62l63-32 70 34v57l-70 34z M103 62l63 33 70-31 M166 95v60 M123 86l25 13v27l-25-13z M193 108l24-12v25l-24 13z"],
};

function paintBusinessWorld(result, cases = []) {
  const draft = current(), business = draft?.data.profile.business;
  const sector = business?.sector || "";
  const environment = business?.segment === "AGRICULTURE" ? "farm" : /pastry|bakery/.test(sector) ? "bakery"
    : draft?.workplace === "home" || /home/.test(sector) ? "home" : /retail/.test(sector) ? "shop"
    : /artisan|tailor/.test(sector) ? "workshop" : /freelance/.test(sector) ? "studio" : "custom";
  const [name, drawing] = worldEnvironments[environment];
  const world = node("div", null, "business-world");
  const scene = node("div", null, "world-scene");
  const art = svgNode("svg", { viewBox: "0 0 340 215", class: "scene-illustration", "aria-hidden": "true" });
  art.append(svgNode("path", { d: "M15 130 167 54 325 132 169 209Z M50 130l118-58 119 60-118 59Z M87 130l80-42 82 43-81 42Z",
    fill: "none", stroke: "#325a57", "stroke-width": 1 }));
  art.append(svgNode("ellipse", { cx: 169, cy: 147, rx: 130, ry: 42, fill: "#47d8be", opacity: .07 }));
  art.append(svgNode("path", { d: drawing, fill: "#1d3d38", stroke: "currentColor", "stroke-width": 2,
    "stroke-linecap": "round", "stroke-linejoin": "round" }));
  for (const [cx, cy] of [[54, 130], [269, 131], [168, 188]]) art.append(svgNode("circle", { cx, cy, r: 4, fill: "#b8f875" }));
  const info = node("div", null, "world-info");
  info.append(node("span", name, "tag"), node("h3", workspaceView?.activity || business?.activity || "Mon activité"),
    node("p", "Illustration du cadre de travail. Les achats et objectifs proviennent du dossier.", "hint"));
  const choices = node("div", null, "score-controls score-inputs");
  const scenario = node("div");
  for (const { label, outlook } of cases) {
    const button = node("button", label, "button secondary");
    button.type = "button";
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => {
      for (const other of choices.children) other.setAttribute("aria-pressed", String(other === button));
      const last = outlook.periods.at(-1);
      const details = node("div");
      if (last) details.append(walletCard("Solde projeté · " + last.period.end, last.closing_millimes));
      if (outlook.basis.harvest) {
        const cycle = business?.economic_cycles.find((entry) => entry.id === futureDraft.harvest_cycle_id);
        if (cycle) details.append(node("p", cycle.label + " · " + cycle.harvest_period.start + " – " + cycle.harvest_period.end, "hint"));
        details.append(node("p", "La baisse porte sur la recette et le cycle sélectionnés.", "hint"));
      }
      scenario.replaceChildren(details);
    });
    choices.append(button);
  }
  if (choices.children.length) {
    info.append(choices, scenario);
    choices.children[1]?.click();
  }
  scene.append(info, art);
  const assets = node("div", null, "asset-grid");
  const transactions = workspaceView?.wallet.timeline || [];
  for (const item of transactions.filter((entry) => entry.kind === "capital_expenditure" && entry.status === "confirmed")) {
    const card = walletCard(item.label || "Achat d’équipement enregistré", item.amount_millimes, "asset");
    card.append(node("p", item.simulated ? "Opération fictive confirmée" : "Opération fournie au dossier", "hint"));
    assets.append(card);
  }
  for (const item of result?.proposed.periods.filter((entry) => BigInt(entry.investment_millimes) > 0n) || []) {
    const card = walletCard("Investissement à l’étude", item.investment_millimes, "asset planned-asset");
    card.append(node("p", "Projet simulé · " + item.period.end, "hint"));
    assets.append(card);
  }
  world.append(scene, assets.childElementCount ? assets : node("p", "Aucun achat d’équipement enregistré ou simulé.", "hint"));
  if (draft?.activity_description) {
    const narrative = node("p", draft.activity_description, "hint");
    narrative.dir = "auto";
    world.append(detailBlock("Description de l’activité", narrative));
  }
  const stock = transactions.filter((entry) => entry.kind === "inventory_purchase" && entry.status === "confirmed");
  const dated = workspaceView?.wallet.upcoming.filter((entry) => entry.due_on && entry.kind === "obligation") || [];
  if (stock.length) world.append(detailBlock("Achats de stock documentés", table(["Date", "Achat"], stock.map((item) => [item.occurred_on, showMoney(item.amount_millimes)]))));
  if (dated.length) world.append(detailBlock("Prochains engagements", financialRows(dated.map((entry) =>
    ({ title: entry.label, subtitle: entry.due_on, value: showMoney(entry.target_millimes) })), "")));
  if (business?.economic_cycles.length) world.append(detailBlock("Cycles de production", financialRows(business.economic_cycles.map((entry) =>
    ({ title: entry.label, subtitle: entry.harvest_period ? entry.harvest_period.start + " – " + entry.harvest_period.end : "Dates à renseigner" })), "")));
  if (draft?.data.profile.goals.length) world.append(detailBlock("Objectifs de l’activité", financialRows(draft.data.profile.goals.map((goal) =>
    ({ title: goal.label, subtitle: goal.target_on, value: showMoney(goal.target_millimes) })), ""), true));
  $("world-results").replaceChildren(world);
}

async function runFuture(allowOpen = true, feedbackTarget = "future-status") {
  if (!workspaceView && !allowOpen) return;
  const ws = await syncWorkspace({ force: allowOpen });
  if (!ws) return;
  feedback(feedbackTarget, "Calcul des scénarios…");
  const { income_change_percent, cost_change_percent, delay_days, investment_millimes, investment_on, use_financing,
    installments_count, first_installment_on, cycle_end } = futureDraft;
  const suppliedTerms = use_financing ? current().data.financing_terms : null;
  const terms = suppliedTerms && installments_count ? { ...suppliedTerms, installments: [] } : suppliedTerms;
  if (use_financing && !terms) throw Error("Renseignez l’offre dans les conditions de financement du profil.");
  const result = await workspaceRequest("/" + ws.id + "/twin", "POST", {
    horizon: horizons[Number($("time-horizon").value)][0], mode: futureDraft.mode, cycle_end,
    goal_id: futureDraft.goal_id, protected_reserve_millimes: futureDraft.protected_reserve_millimes,
    proposed: {
      investment_millimes, investment_on: investment_on || (investment_millimes ? localDatePlus(ws.as_of, 1) : null),
      income_change_percent: Number(income_change_percent ?? 0), cost_change_percent: Number(cost_change_percent ?? 0),
      delay_days: delay_days ?? 0, financing: terms, installments_count: use_financing ? installments_count : null,
      first_installment_on: use_financing ? first_installment_on : null,
      household_change_percent: futureDraft.household_change_percent == null ? null : Number(futureDraft.household_change_percent),
      commitment_change_percent: Number(futureDraft.commitment_change_percent ?? 0),
      harvest_loss_percent: futureDraft.harvest_loss_percent ?? 0,
      harvest_cycle_id: futureDraft.harvest_cycle_id, harvest_income_source_id: futureDraft.harvest_income_source_id,
    },
    lower_cost_millimes: futureDraft.lower_cost_millimes, delayed_months: futureDraft.delayed_months,
  });
  if (current()?.living?.workspace_id === ws.id) {
    showTwin(result);
    feedback("future-status", `Scénarios calculés · état ${ws.version}`);
    if (feedbackTarget !== "future-status") feedback(feedbackTarget, `Options calculées · état ${ws.version}`);
  }
}

let guidedStep = 0;
let guided = null;
let guidedAssistant = "compose";
const wizardTitles = ["Parlez-nous de votre activité.", "Comprendre mon argent", "Bâtir mon avenir", "Mon univers financier"];
const wizardHints = [
  "Décrivez votre activité en français, en arabe tunisien, en Arabizi ou en mélangeant les langues.",
  "Vérifiez d’où viennent vos recettes et distinguez les dépenses régulières des coûts occasionnels.",
  "Indiquez ce qui est disponible aujourd’hui, ce qui doit être payé et votre premier objectif.",
  "Relisez vos informations avant d’ouvrir votre portefeuille fictif.",
];
const workplaceNames = { home: "À domicile", dedicated_workspace: "Atelier ou local", mobile: "Chez les clients" };
const costBehaviors = choices({ fixed: "Fixe", variable: "Variable", mixed: "Mixte", seasonal: "Saisonnier", exceptional: "Exceptionnel" });

function renderGuided() {
  $("guided-conversation").hidden = guidedStep !== 0;
  $("guided-title").textContent = wizardTitles[guidedStep];
  $("guided-intro").textContent = wizardHints[guidedStep];
  $("guided-step-label").textContent = "Étape " + (guidedStep + 1) + " / " + wizardTitles.length;
  $("guided-next").textContent = guidedStep === 3 ? "Entrer dans mon univers" : "Continuer";
  $("guided-next").hidden = guidedStep === 0 && guidedAssistant === "compose";
  $("guided-back").hidden = guidedStep === 0;
  [...$("guided-progress").children].forEach((item, index) => {
    if (index === guidedStep) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
  });
  const boolean = (key, label) => ({ key, label, kind: "boolean" });
  const economic = sectors.filter((sector) => sector.segment === guided.segment);
  const fields = [
    [
      text("activity", "Nom de votre activité"),
      pick("sector", "Classification à confirmer", [...economic, { value: "__custom__", label: "Activité personnalisée" }]),
      pick("workplace", "Lieu de travail", choices(workplaceNames)),
      day("started_on", "Date de début de l’activité"),
      pick("segment", "Rythme de l’activité", segments),
      text("display_name", "Votre prénom ou nom (facultatif)"),
    ],
    [
      money("revenue", "Recettes à chaque encaissement prévu"),
      { key: "units", label: "Ventes ou commandes prévues", kind: "count" },
      money("unit_price", "Prix unitaire moyen"),
      pick("income_frequency", "Fréquence des recettes", frequencies), day("receipt_on", "Prochain encaissement"),
      ...(guided.segment === "AGRICULTURE" ? [day("harvest_start", "Début de la prochaine récolte"), day("harvest_end", "Fin de la prochaine récolte")] : []),
      boolean("income_disclosed", "La liste des recettes prévues est complète"),
      money("essentials", "Dépenses essentielles du foyer"),
      pick("cost_frequency", "Fréquence des dépenses du foyer", frequencies), day("cost_due", "Échéance des dépenses du foyer"),
      boolean("costs_disclosed", "La liste des dépenses prévues est complète"),
    ],
    [
      money("opening_spendable_millimes", "Disponible à l’ouverture"), money("opening_reserve_millimes", "Réserve à l’ouverture"),
      money("installment", "Prochain engagement connu"), day("installment_due", "Échéance de cet engagement"),
      boolean("obligations_disclosed", "La liste des engagements est complète"),
      text("goal_label", "Objectif prioritaire"), money("target", "Budget de l’objectif"),
      money("saved", "Montant déjà mis de côté"), day("goal_due", "Date cible"),
    ],
    [],
  ][guidedStep];
  const host = $("guided-fields");
  host.replaceChildren(...(guidedStep !== 0 || guidedAssistant !== "compose" ? fields : []).map((spec) =>
    field(spec, guided[spec.key], (value) => {
      guided[spec.key] = value;
      if (spec.key === "segment") {
        guided.sector = "__custom__";
        renderGuided();
        host.querySelector('[data-field="segment"]')?.focus();
      }
    })));
  if (guidedStep === 1) {
    const calculate = node("button", "Recalculer avec le nombre de ventes et le prix", "button secondary");
    calculate.type = "button";
    calculate.addEventListener("click", () => afterWorkspace(async () => {
      if (guided.units == null || guided.unit_price == null) throw Error("Indiquez le nombre de ventes et le prix unitaire.");
      const result = await workspaceRequest("/guided-revenue", "POST", { units: guided.units, unit_price_millimes: guided.unit_price });
      if (BigInt(result.expected_amount_millimes) > 1_000_000_000_000n) throw Error("Ce montant dépasse la plage du formulaire local.");
      guided.revenue = Number(result.expected_amount_millimes);
      renderGuided();
      feedback("guided-status", "Estimation recalculée · " + showMoney(result.expected_amount_millimes) + ".");
    }, "guided-status"));
    host.append(calculate);
    renderGuidedExpenses(host);
  }
  if (guidedStep === 3) {
    const review = node("article", null, "preview-card guided-review");
    review.append(node("h3", guided.activity), financialRows([
      { title: "Classification", value: sectors.find((sector) => sector.value === guided.sector)?.label || "Personnalisée" },
      { title: "Recettes par encaissement déclaré", value: showMoney(guided.revenue) },
      { title: "Disponible à l’ouverture", value: showMoney(guided.opening_spendable_millimes) },
      { title: "Objectif", value: guided.goal_label || "À renseigner" },
    ], ""));
    review.append(node("p", "Ces informations sont déclarées. Vous pourrez joindre un historique couvert depuis Mon dossier.", "hint"));
    host.append(review);
  }
}

function renderGuidedExpenses(host) {
  const panel = node("section", null, "preview-card guided-review");
  panel.append(node("h3", "Dépenses de l’activité"));
  for (const [index, expense] of guided.previewExpenses.entries()) {
    const row = node("fieldset");
    row.append(node("legend", "Dépense " + (index + 1)));
    const entries = node("div", null, "grid");
    entries.append(field(text("description", "Libellé"), expense.label, (value) => { expense.label = value; }),
      field(money("amount", "Montant"), expense.amount, (value) => { expense.amount = value; }),
      field(pick("cadence", "Fréquence de la dépense", frequencies), expense.frequency, (value) => { expense.frequency = value; }),
      field(pick("behavior", "Type de coût", costBehaviors), expense.behavior, (value) => { expense.behavior = value; }),
      field(day("due_on", "Prochaine échéance de la dépense"), expense.due_on, (value) => { expense.due_on = value; }));
    const remove = node("button", "Retirer cette dépense", "button secondary score-inputs");
    remove.type = "button";
    remove.addEventListener("click", () => { guided.previewExpenses.splice(index, 1); renderGuided(); });
    row.append(entries, remove);
    panel.append(row);
  }
  const add = node("button", "Ajouter une dépense", "button secondary score-inputs");
  add.type = "button";
  add.addEventListener("click", () => {
    guided.previewExpenses.push({ behavior: "variable" });
    renderGuided();
    $("guided-fields").querySelectorAll('[data-field="description"]').item(guided.previewExpenses.length - 1)?.focus();
  });
  panel.append(add);
  host.append(panel);
}

async function finishGuided() {
  if (!guided) return;
  newProfile();
  const draft = current(), { profile } = draft.data;
  profile.entrepreneur.display_name = guided.display_name;
  profile.business.segment = guided.segment;
  profile.business.activity = guided.activity;
  profile.business.sector = guided.sector === "__custom__" ? "custom" : guided.sector;
  profile.business.started_on = guided.started_on;
  profile.business.income_frequency = guided.income_frequency;
  if (guided.revenue != null || guided.receipt_on || guided.income_frequency) profile.business.income_sources.push({
    id: id(), provenance: "declared", label: "Encaissements de l’activité", frequency: guided.income_frequency,
    expected_amount_millimes: guided.revenue, next_receipt_on: guided.receipt_on,
  });
  if (guided.harvest_start && guided.harvest_end) profile.business.economic_cycles.push({
    id: id(), provenance: "declared", label: "Récolte prévue", harvest_period: { start: guided.harvest_start, end: guided.harvest_end },
  });
  if (guided.essentials != null) profile.costs.push({
    id: id(), provenance: "declared", label: "Besoins du foyer", category: "Déclaré", purpose: "personal_essential",
    behavior: "fixed", amount_millimes: guided.essentials, frequency: guided.cost_frequency, due_on: guided.cost_due,
  });
  for (const expense of guided.previewExpenses) if (expense.amount != null || expense.label || expense.due_on) profile.costs.push({
    id: id(), provenance: "declared", label: expense.label || "Dépense déclarée", category: "Déclaré",
    purpose: "business_operating", behavior: expense.behavior || "variable", amount_millimes: expense.amount,
    frequency: expense.frequency, due_on: expense.due_on,
  });
  profile.obligations_disclosed = guided.obligations_disclosed === true;
  if (guided.installment != null || guided.installment_due) profile.obligations.push({
    id: id(), provenance: "declared", label: "Engagement déclaré", category: "Échéance", installment_millimes: guided.installment,
    next_due_on: guided.installment_due, outstanding_millimes: guided.installment, frequency: "one_off",
  });
  if (guided.goal_label || guided.target != null) profile.goals.push({
    id: id(), provenance: "declared", label: guided.goal_label || "Mon objectif", category: "Épargne",
    target_millimes: guided.target, saved_millimes: guided.saved, target_on: guided.goal_due,
  });
  draft.workplace = guided.workplace;
  draft.activity_description = $("guided-description").value.trim();
  draft.living = {
    opening_spendable_millimes: guided.opening_spendable_millimes, opening_reserve_millimes: guided.opening_reserve_millimes,
    buffers: { income_disclosed: guided.income_disclosed === true, costs_disclosed: guided.costs_disclosed === true },
  };
  activate(profile.id);
  configureLivingFields();
  await syncWorkspace({ force: true });
  guided = null;
  $("guided-dialog").close();
  visit("accueil");
  await refreshWorkspaceResults();
}

document.addEventListener("jisra:draft-changed", () => {
  if (!current()) return;
  if (activeDraft !== current().data.profile.id) {
    activeDraft = current().data.profile.id;
    resetWorkspace();
    const config = current().living;
    if (config?.workspace_id) afterWorkspace(() => syncWorkspace());
  } else if (workspaceView) {
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(() => afterWorkspace(async () => {
      await syncWorkspace({ update: true });
      await refreshWorkspaceResults();
      if ($("future-results").querySelector(".twin-chart")) await runFuture(false);
    }), 350);
  }
  configureLivingFields();
});

$("start-guided").addEventListener("click", () => {
  if (!guided) {
    guidedStep = 0;
    guided = { segment: "IRREGULAR_INCOME", sector: "__custom__", previewExpenses: [] };
    guidedAssistant = "compose";
    $("guided-description").value = "";
    $("guided-preview").replaceChildren();
    feedback("guided-status");
  }
  renderGuided();
  $("guided-dialog").showModal();
  if (guidedStep === 0 && guidedAssistant === "compose") $("guided-description").focus({ preventScroll: true });
});
$("guided-manual").addEventListener("click", () => {
  guidedAssistant = "review";
  renderGuided();
  $("guided-fields").querySelector("input").focus();
});
$("preview-description").addEventListener("click", () => afterWorkspace(async () => {
  const narrative = $("guided-description").value.trim();
  if (!narrative) throw Error("Décrivez d’abord votre activité.");
  const button = $("preview-description"), box = $("guided-preview");
  button.disabled = true;
  box.setAttribute("aria-busy", "true");
  box.replaceChildren(node("div", null, "skeleton"));
  feedback("guided-status", "Lecture de la description…");
  try {
    const preview = await workspaceRequest("/onboarding-preview", "POST", { text: narrative });
    if ($("guided-description").value.trim() !== narrative) return;
    const amount = (value) => value != null && BigInt(value) <= 1_000_000_000_000n ? Number(value) : null;
    guided.activity = preview.activity ?? guided.activity;
    guided.workplace = preview.workplace ?? guided.workplace;
    if (preview.suggested_sector) {
      guided.sector = preview.suggested_sector;
      guided.segment = sectors.find((entry) => entry.value === guided.sector)?.segment || guided.segment;
    }
    guided.units = preview.quantity ?? guided.units;
    guided.unit_price = amount(preview.unit_price_millimes) ?? guided.unit_price;
    guided.revenue = amount(preview.estimated_receipts_millimes) ?? guided.revenue;
    guided.income_frequency = preview.income_frequency ?? guided.income_frequency;
    if (preview.expenses.length) guided.previewExpenses = preview.expenses.map((item) => ({
      label: item.label, amount: amount(item.amount_millimes), frequency: item.frequency, behavior: "variable",
    }));
    guidedAssistant = "review";
    renderGuided();
    const result = node("article", null, "preview-card");
    const sector = sectors.find((entry) => entry.value === preview.suggested_sector)?.label;
    result.append(node("h3", preview.activity || "Activité à préciser"),
      node("p", [sector ? "Secteur suggéré · " + sector : "Classification personnalisée disponible",
        workplaceNames[preview.workplace]].filter(Boolean).join(" · "), "hint"));
    const metrics = node("div", null, "metrics");
    metrics.append(metric("Recettes estimées", preview.estimated_receipts_millimes),
      metric("Dépenses déclarées", preview.declared_expenses_total_millimes),
      metric("Reste estimé avant coûts inconnus et engagements", preview.remaining_before_unknowns_millimes));
    result.append(metrics);
    if (preview.quantity != null || preview.unit_price_millimes != null || preview.expenses.length) {
      const rows = preview.expenses.map((entry) => ({ title: entry.label, value: showMoney(entry.amount_millimes) }));
      if (preview.quantity != null) rows.unshift({ title: "Commandes prévues", value: String(preview.quantity) });
      if (preview.unit_price_millimes != null) rows.unshift({ title: "Prix unitaire", value: showMoney(preview.unit_price_millimes) });
      result.append(financialRows(rows, ""));
    }
    const unknown = preview.missing.includes("expense_frequency");
    result.append(node("p", unknown ? "Reste présenté si les dépenses déclarées correspondent à la même période. Précisez les fréquences à l’étape suivante."
      : "Vérifiez les valeurs ci-dessous. Vous pourrez modifier les montants à l’étape suivante.", "hint"));
    box.replaceChildren(result);
    feedback("guided-status");
    if ($("guided-dialog").open && matchMedia("(max-width: 600px)").matches) box.scrollIntoView({ block: "nearest" });
  } finally {
    button.disabled = false;
    box.removeAttribute("aria-busy");
    box.querySelector(".skeleton")?.remove();
  }
}, "guided-status"));
$("guided-close").addEventListener("click", () => $("guided-dialog").close());
$("guided-back").addEventListener("click", () => { guidedStep -= 1; renderGuided(); $("guided-title").scrollIntoView({ block: "nearest" }); });
$("guided-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (guidedStep === 0 && !guided.activity) {
    feedback("guided-status", "Renseignez le nom de votre activité.", true);
    return;
  }
  if (guidedStep === 1 && ((guided.harvest_start && !guided.harvest_end) || (guided.harvest_end && !guided.harvest_start)
      || (guided.harvest_start && guided.harvest_start > guided.harvest_end))) {
    feedback("guided-status", "Renseignez les deux dates de récolte dans l’ordre, ou laissez-les vides.", true);
    return;
  }
  feedback("guided-status");
  if (guidedStep < 3) {
    guidedStep += 1;
    renderGuided();
    $("guided-dialog").scrollTop = 0;
    $("guided-body").scrollTop = 0;
  } else {
    const button = $("guided-next");
    button.disabled = true;
    afterWorkspace(finishGuided, "guided-status").catch(() => {}).finally(() => { button.disabled = false; });
  }
});
$("open-workspace").addEventListener("click", () => afterWorkspace(async () => {
  await syncWorkspace({ force: true, reload: true });
  configureLivingFields();
  await refreshWorkspaceResults();
}));
$("save-living").addEventListener("click", () => afterWorkspace(async () => {
  await syncWorkspace({ force: true, update: true });
  await refreshWorkspaceResults();
  if ($("future-results").querySelector(".twin-chart")) await runFuture(false);
  feedback("living-status", "Hypothèses mises à jour.");
}));
$("event-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!eventDraft.amount_millimes || !eventDraft.kind || !workspaceView) {
    feedback("event-status", "Renseignez le type et un montant positif.", true);
    return;
  }
  const { settlement_key, refund_id, ...entry } = eventDraft;
  lastWalletEvent = { ...entry, id: id(), status: entry.status || "confirmed", occurred_on: entry.occurred_on || workspaceView.as_of,
    settlement: settlement_key ? { envelope_key: settlement_key } : null, refund_of_event_id: refund_id || null };
  const submitted = lastWalletEvent;
  const submit = $("event-form").querySelector('[type="submit"]');
  if (submit.disabled) return;
  submit.disabled = true;
  feedback("event-status", "Enregistrement de l’opération…");
  afterWorkspace(() => submitEvent(submitted), "event-status").catch(() => {}).finally(() => { submit.disabled = false; });
});
$("replay-event").addEventListener("click", () => {
  if (lastWalletEvent) afterWorkspace(() => submitEvent(lastWalletEvent), "event-status");
});
$("confirm-pending-event").addEventListener("click", () => {
  if (!lastWalletEvent || lastWalletEvent.status !== "pending") return;
  const pending = { ...lastWalletEvent, status: "confirmed" };
  afterWorkspace(async () => {
    await submitEvent(pending);
    lastWalletEvent = pending;
  }, "event-status");
});
$("future-form").addEventListener("submit", (event) => {
  event.preventDefault();
  afterWorkspace(() => runFuture(), "future-status");
});
$("time-horizon").addEventListener("input", () => {
  const label = horizons[Number($("time-horizon").value)][1];
  $("time-label").textContent = label;
  $("time-horizon").setAttribute("aria-valuetext", label);
});
$("time-horizon").addEventListener("change", () => {
  if ($("future-results").querySelector(".twin-chart")) afterWorkspace(() => runFuture(false), "future-status");
});
$("assistant-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const question = $("assistant-question").value.trim();
  if (!question) return;
  afterWorkspace(async () => {
    const send = $("assistant-form").querySelector('[type="submit"]');
    send.disabled = true;
    $("assistant-result").setAttribute("aria-busy", "true");
    feedback("assistant-status", "Analyse de la question…");
    try {
    const ws = await syncWorkspace({ force: true });
    const answer = await workspaceRequest("/" + ws.id + "/assistant", "POST", {
      text: question, conversation_id: assistantConversation, use_provider: $("assistant-provider").checked, expected_version: ws.version,
    });
    if (current()?.living?.workspace_id !== ws.id) return;
    assistantConversation = answer.conversation_id;
    const source = { deterministic: "Outil déterministe", local_model_and_deterministic: "Modèle local et outil déterministe",
      fallback: "Outil déterministe après indisponibilité du modèle" };
    const turn = node("article", null, "assistant-turn");
    turn.dir = answer.language === "ar" ? "rtl" : "auto";
    const questionBubble = node("p", question, "question-caption");
    questionBubble.dir = "auto";
    turn.lang = answer.language === "ar" ? "ar" : answer.language === "derja" ? "aeb-Latn" : "fr";
    turn.dataset.version = answer.state_version;
    turn.append(questionBubble, node("p", answer.answer, "assistant-answer"));
    if (answer.workspace_context?.previous_results_stale) {
      turn.append(node("p", "Analyse recalculée après une modification du portefeuille.", "hint"));
    }
    const figures = answer.figures.filter((figure) => figure.amount_millimes != null);
    if (figures.length) {
      const titles = { spendable_millimes: "Disponible", total_liquid_millimes: "Total liquide",
        allocated_millimes: "Montant réparti", project_cost_millimes: "Coût du projet", project_cost: "Coût du projet",
        financing_gap: "Besoin de financement", self_funding: "Apport saisi", usable_cash: "Disponible mobilisable" };
      const origin = { fictional_wallet: "Portefeuille fictif", covered_observations: "Historique couvert",
        conditional_projection: "Projection", declared_monthly_estimate: "Estimation déclarée",
        user_assumption: "Hypothèse saisie", accounting_statement: "Données comptables" };
      const chart = node("div", null, "score-controls");
      for (const figure of figures.slice(0, 5)) {
        const caption = titles[figure.indicator] || origin[figure.origin] || "Montant calculé";
        chart.append(node("span", caption + " · " + showMoney(figure.amount_millimes), "tag"));
      }
      turn.append(chart);
    }
    const tools = answer.tools.map((result) => result.tool).join(" · ");
    turn.append(detailBlock("Source et outils exécutés", node("p", [source[answer.source], tools, `État ${answer.state_version}`].filter(Boolean).join(" · "), "hint")));
    $("assistant-result").append(turn);
    while ($("assistant-result").childElementCount > 8) $("assistant-result").firstElementChild.remove();
    feedback("assistant-status", source[answer.source]);
    if ($("assistant-question").value.trim() === question) $("assistant-question").value = "";
    $("assistant-result").scrollTop = $("assistant-result").scrollHeight;
    } catch (error) {
      feedback("assistant-status", error.code === "STALE_STATE" ? "Le portefeuille a changé. Envoyez à nouveau votre question."
        : "Copilot n’a pas pu répondre. Réessayez depuis ce dossier.", true);
    } finally {
      send.disabled = false;
      $("assistant-result").removeAttribute("aria-busy");
    }
  }, "assistant-status");
});
$("assistant-reset").addEventListener("click", () => afterWorkspace(async () => {
  if (workspaceView && assistantConversation) await workspaceRequest("/" + workspaceView.id + "/assistant", "POST", {
    text: "Réinitialiser", conversation_id: assistantConversation, reset: true,
  });
  assistantConversation = null;
  $("assistant-result").replaceChildren();
  $("assistant-question").value = "";
  feedback("assistant-status", "Conversation réinitialisée.");
}, "assistant-status"));
async function loadPassport(ws) {
  const result = await workspaceRequest("/" + ws.id + "/passport");
  if (current()?.living?.workspace_id !== ws.id) return;
  const name = node("h3", result.activity || "Mon activité");
  const grid = node("div", null, "grid intelligence-scores");
  grid.append(scoreCard(result.credit, "score-card"), scoreCard(result.financial_health, "score-card"));
  const print = node("button", "Imprimer le passeport", "button secondary score-inputs");
  print.type = "button";
  print.addEventListener("click", () => window.print());
  const download = node("button", "Exporter le dossier fictif (JSON)", "button secondary score-inputs");
  download.type = "button";
  download.addEventListener("click", () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }));
    const link = node("a");
    link.href = url;
    link.download = "jisra-passeport-fictif.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  const actions = node("div", null, "score-controls");
  actions.append(print, download);
  const sheet = node("article", null, "passport-sheet");
  sheet.append(node("span", "JISRA AI · IDENTITÉ FINANCIÈRE", "eyebrow"), name,
    node("p", `${result.assessment.as_of} · État ${result.state_version} · ${readinessStatus[result.credit_readiness.status]}`, "hint"),
    node("p", "Document de démonstration. Il ne constitue pas un certificat officiel de crédit.", "hint"), grid,
    detailBlock("Six dimensions de l’ADN", table(["Dimension", "Score", "Données"], Object.values(result.financial_dna)
      .map((item) => [item.label, measure(item.score), qualityLabels[item.evidence_quality]])), true),
    detailBlock("Objectifs", financialRows(result.goals.map((item) => ({ title: item.label, value: showMoney(item.remaining_millimes) })),
      "Aucun objectif déclaré.")),
    detailBlock("Risques et éléments à documenter", evidenceList([...result.risks, ...result.credit_readiness.missing_information],
      "Aucune alerte sur les données disponibles.")));
  const strengths = [...result.financial_health.strengths, ...result.credit.strengths];
  sheet.append(detailBlock("Forces et preuves", strengths.length ? financialRows(strengths.map((item) =>
    ({ title: item.indicator?.label || item.key, subtitle: qualityLabels[item.indicator?.evidence_quality] })), "")
    : emptyMessage("Aucune force chiffrée disponible sur les preuves fournies.")));
  $("passport-result").replaceChildren(sheet, actions);
}
$("create-passport").addEventListener("click", () => afterWorkspace(async () => loadPassport(await syncWorkspace({ force: true }))));

let closedPassportSections = [];
window.addEventListener("beforeprint", () => {
  closedPassportSections = [...$("passport-result").querySelectorAll("details:not([open])")];
  for (const section of closedPassportSections) section.open = true;
});
window.addEventListener("afterprint", () => {
  for (const section of closedPassportSections) section.open = false;
  closedPassportSections = [];
});
