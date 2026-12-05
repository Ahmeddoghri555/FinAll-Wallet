"use strict";

const viewLabels = {
  accueil: "Accueil", portefeuille: "Portefeuille", intelligence: "ADN financier", avenir: "Future Lab",
  financement: "Financer un objectif", business: "Business World", assistant: "Copilot",
  passeport: "Passeport", dossier: "Mon dossier", jury: "Parcours jury",
};
const views = [...document.querySelectorAll("[data-view]")];
let currentView = null;
let publishedEstimate = null;
let publishedAssessment = null;
let toastTimer;
const demoNarrative = "Ena na3mel bijoux fel dar, nbi3 20 commandes fel chhar, kol commande b 45dt. Nosrof 300dt matières premières w 80dt transport.";

function emptyMessage(message) { return node("p", message, "empty"); }

function financialRows(items, empty) {
  if (!items.length) return emptyMessage(empty);
  const list = node("ul", null, "rows");
  for (const { title, subtitle, value, status, statusClass, progress } of items) {
    const row = node("li");
    const description = node("div", title);
    if (subtitle) description.append(node("small", subtitle));
    if (progress) {
      const meter = node("meter", null, "funding-meter");
      meter.min = 0;
      meter.max = Number(progress.target);
      meter.value = Math.min(Number(progress.funded), meter.max);
      meter.setAttribute("aria-label", "Part financée · " + title);
      description.append(meter);
    }
    row.append(description);
    if (value) row.append(node("b", value));
    if (status) row.append(node("span", status, "status-chip " + (statusClass || "")));
    list.append(row);
  }
  return list;
}

function displayHome() {
  const draft = current();
  const activity = workspaceView?.activity || draft?.data.profile.business.activity;
  const name = draft?.data.profile.entrepreneur.display_name;
  $("greeting").textContent = name ? "Bonjour, " + name + "." : activity ? "Votre espace Jisra." : "Bienvenue chez Jisra.";
  $("home-activity").textContent = activity || "Votre argent. Votre activité. Votre avenir.";
  $("top-activity").textContent = activity || "Mon dossier";
  const wallet = workspaceView?.wallet;
  const balance = wallet?.spendable_millimes;
  $("home-spendable").textContent = balance == null ? "—" : displayMoney(balance).replace(/\s*TND$/, "");
  if (balance != null) $("home-spendable").append(node("small", "TND"));
  $("home-liquid").textContent = showMoney(wallet?.total_liquid_millimes);
  $("home-envelopes").textContent = showMoney(wallet?.envelope_total_millimes);
  $("home-reserve").textContent = showMoney(wallet?.preexisting_reserve_millimes);
  const items = wallet?.upcoming || [];
  const dateLabel = (value) => dateFormat.format(new Date(value));
  $("home-commitments").replaceChildren(financialRows(items.filter((item) => item.due_on && ["expense", "obligation"].includes(item.kind))
    .sort((a, b) => a.due_on.localeCompare(b.due_on)).slice(0, 3).map((item) =>
      ({ title: item.label, subtitle: dateLabel(item.due_on), value: showMoney(item.target_millimes) })), "Aucune échéance renseignée."));
  const mainGoal = items.find((item) => item.kind === "goal");
  const declaredGoal = draft?.data.profile.goals[0];
  $("home-goal").replaceChildren(financialRows(mainGoal ? [{
    title: mainGoal.label, subtitle: "Financé · " + showMoney(mainGoal.funded_millimes), value: showMoney(mainGoal.target_millimes),
  }] : declaredGoal ? [{ title: declaredGoal.label, subtitle: "Budget déclaré", value: showMoney(declaredGoal.target_millimes) }] : [],
  "Ajoutez un objectif pour suivre ce qu’il reste à financer."));
  const estimate = publishedEstimate;
  $("home-estimate").replaceChildren(...(estimate ? [
    metric("Recettes", estimate.monthly_income_millimes), metric("Dépenses", estimate.monthly_costs_millimes),
    metric("Reste", estimate.monthly_surplus_millimes),
  ] : [emptyMessage("Renseignez vos recettes et dépenses pour établir une vue mensuelle.")]));
  const assessment = publishedAssessment;
  if (!assessment) {
    $("home-health").replaceChildren(emptyMessage("Votre bilan apparaîtra avec votre dossier."));
    return;
  }
  const health = assessment.financial_health;
  const risk = assessment.explanations.risk_flags[0];
  const advice = assessment.explanations.recommendations[0];
  const findings = financialRows(risk ? [{ title: risk.reason, subtitle: risk.action }] : [],
    "Aucune alerte sur les données disponibles.");
  const healthLabel = health.score == null ? "Santé financière à documenter" : "Santé financière · " + measure(health.score) + " / 100";
  $("home-health").replaceChildren(node("p", healthLabel, "health-number"), findings);
  if (advice) $("home-health").append(node("p", advice.label || advice.action, "hint"));
}

function showToast(message) {
  clearTimeout(toastTimer);
  $("toast").hidden = false;
  $("toast").textContent = message;
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 4200);
}

function viewRoute(focus = false) {
  const slug = location.hash.slice(1);
  if (slug === "main") return;
  const next = Object.hasOwn(viewLabels, slug) ? slug : "accueil";
  if (currentView === next) return;
  clearTimeout(toastTimer);
  $("toast").hidden = true;
  currentView = next;
  views.forEach((view) => { view.hidden = view.dataset.view !== next; });
  for (const link of document.querySelectorAll("[data-route]")) {
    if (link.dataset.route === next) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const secondary = !["accueil", "portefeuille", "avenir", "assistant"].includes(next);
  if (secondary) $("more-toggle").setAttribute("aria-current", "true");
  else $("more-toggle").removeAttribute("aria-current");
  $("breadcrumb").textContent = viewLabels[next];
  document.title = "Jisra AI · " + viewLabels[next];
  if (focus) {
    views.find((view) => view.dataset.view === next).querySelector("h1").focus({ preventScroll: true });
    requestAnimationFrame(() => { if (!document.querySelector("dialog[open]")) window.scrollTo(0, 0); });
  }
  if (next === "business" && !$("world-results").childElementCount) paintBusinessWorld();
  if (next === "intelligence" && current() && !publishedAssessment) {
    if (workspaceView) afterWorkspace(refreshWorkspaceResults, "assessment-status");
    else runAssessment();
  }
}

function visit(slug) {
  if (location.hash !== "#" + slug) location.hash = slug;
  viewRoute(true);
}

function showEventForm(kind) {
  visit("portefeuille");
  afterWorkspace(async () => {
    if (!current()) {
      $("start-guided").click();
      return;
    }
    await syncWorkspace({ force: true });
    if (eventDraft.kind !== kind) {
      delete eventDraft.settlement_key;
      delete eventDraft.refund_id;
    }
    eventDraft.kind = kind;
    configureLivingFields();
    feedback("event-status");
    $("event-dialog").showModal();
    $("event-fields").querySelector('[data-field="amount_millimes"]')?.focus();
  });
}

document.addEventListener("jisra:draft-changed", () => {
  publishedEstimate = null;
  publishedAssessment = null;
  displayHome();
  if (currentView === "business") paintBusinessWorld();
});
document.addEventListener("jisra:workspace", displayHome);
document.addEventListener("jisra:estimate", (event) => { publishedEstimate = event.detail; displayHome(); });
document.addEventListener("jisra:assessment", (event) => { publishedAssessment = event.detail; displayHome(); });
window.addEventListener("hashchange", () => viewRoute(true));

for (const button of document.querySelectorAll("[data-operation]")) {
  button.addEventListener("click", () => showEventForm(button.dataset.operation));
}
for (const button of document.querySelectorAll("[data-close]")) {
  button.addEventListener("click", () => $(button.dataset.close).close());
}
$("more-toggle").addEventListener("click", () => $("more-dialog").showModal());
$("more-dialog").addEventListener("click", (event) => {
  if (event.target.closest("a")) $("more-dialog").close();
});
for (const button of document.querySelectorAll("[data-question]")) {
  button.addEventListener("click", () => {
    $("assistant-question").value = button.dataset.question;
    $("assistant-question").focus();
  });
}
$("run-finance").addEventListener("click", () => afterWorkspace(() => runFuture(true, "finance-status"), "finance-status"));

const tour = [
  ["Découvrir", "Décrivez l’activité dans vos propres mots.", "accueil"],
  ["Organiser", "Recevez un paiement fictif et confirmez les enveloppes.", "portefeuille"],
  ["Comprendre", "Consultez les données et les limites du score.", "intelligence"],
  ["Anticiper", "Changez le coût d’un investissement et comparez les scénarios.", "avenir"],
  ["Développer", "Observez les conséquences du projet sur votre activité.", "business"],
  ["Financer", "Comparez une progression de l’épargne et vos propres conditions.", "financement"],
  ["Interroger", "Posez une question, puis précisez votre demande.", "assistant"],
  ["Présenter", "Créez un passeport fictif imprimable.", "passeport"],
  ["Vérifier", "Consultez les traces réelles dans Mission Control.", "/mission-control"],
];
tour.forEach(([title, copy, path]) => {
  const card = node("a", null, "surface jury-step");
  card.href = path.startsWith("/") ? path : "#" + path;
  card.append(node("h3", title), node("p", copy, "hint"));
  $("jury-steps").append(card);
});
$("start-jury").addEventListener("click", () => {
  $("start-guided").click();
  $("guided-description").value = demoNarrative;
  $("guided-description").focus();
});
viewRoute();
displayHome();
