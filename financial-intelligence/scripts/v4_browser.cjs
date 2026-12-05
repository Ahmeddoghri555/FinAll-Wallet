const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const app = "http://127.0.0.1:" + process.env.JISRA_TEST_APP_PORT;
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function until(check, description) {
  for (let attempt = 0; attempt < 100; attempt++) {
    try {
      const result = await check();
      if (result) return result;
    } catch {}
    await pause(120);
  }
  throw Error("Timed out: " + description);
}

let socket;
(async () => {
  await until(async () => (await fetch(app)).ok, "Uvicorn startup");
  const port = await until(async () => (await fs.readFile(process.env.JISRA_BROWSER_PORT_FILE, "utf8")).trim().split("\n")[0].trim(), "Edge debugging port");
  const page = await until(async () => (await (await fetch("http://127.0.0.1:" + port + "/json/list")).json()).find((tab) => tab.type === "page"), "Edge page");
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener("open", resolve, {once:true});
    socket.addEventListener("error", reject, {once:true});
  });
  let sequence = 0;
  const pending = new Map();
  const pageErrors = [];
  socket.addEventListener("message", ({data}) => {
    const message = JSON.parse(data);
    if (message.method === "Runtime.exceptionThrown") pageErrors.push(message.params.exceptionDetails.text);
    const resolve = pending.get(message.id);
    if (resolve) {
      pending.delete(message.id);
      resolve(message);
    }
  });
  const call = async (method, params = {}) => {
    const id = ++sequence;
    const result = await new Promise((resolve) => {
      pending.set(id, resolve);
      socket.send(JSON.stringify({id, method, params}));
    });
    if (result.error) throw Error(JSON.stringify(result.error));
    return result.result;
  };
  const check = async (expression) => {
    const response = await call("Runtime.evaluate", {expression, returnByValue:true, awaitPromise:true});
    if (response.exceptionDetails) throw Error(JSON.stringify(response.exceptionDetails));
    return response.result.value;
  };
  const set = (scope, key, value, index = 0) => "setField(" + [scope, key, value, index].map(JSON.stringify).join(",") + ")";
  const click = (selector) => check("document.querySelector(" + JSON.stringify(selector) + ").click()");
  const resize = (width, height) => call("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor:1, mobile:width < 500});
  async function route(name) {
    await check("location.hash=" + JSON.stringify(name));
    await until(() => check("currentView===" + JSON.stringify(name)), "route " + name);
  }
  const shot = async (filename, scroll) => {
    await check(scroll ? "document.querySelector(" + JSON.stringify(scroll) + ").scrollIntoView({block:'start'})" : "window.scrollTo(0,0)");
    await pause(195);
    const rendered = await call("Page.captureScreenshot", {format:"png"});
    await fs.writeFile(process.env.JISRA_VISUAL_OUTPUT + "/" + filename, Buffer.from(rendered.data, "base64"));
  };
  const fieldHelper = "window.setField=(scope,key,value,index)=>{const e=document.querySelectorAll(scope+' [data-field='+key+']')[index]; if(!e) throw Error(key); e.value=value; e.dispatchEvent(new Event('input',{bubbles:true})); e.dispatchEvent(new Event('change',{bubbles:true}));};";
  await call("Runtime.enable");
  await call("Page.enable");
  await call("Emulation.setEmulatedMedia", {features:[{name:"prefers-reduced-motion",value:"reduce"}]});
  await resize(390,844);
  await call("Page.navigate", {url: app + "/"});
  await until(() => check("document.querySelector('#fixture-select')?.options.length===12"), "demo initialization");
  await check(fieldHelper);
  const dates = await check("[1,3,4,5,6].map(offset=>localDatePlus(today(),offset))");
  await click("#start-guided");
  assert.equal(await check("document.activeElement.id"), "guided-description");
  assert.equal(await check("document.querySelectorAll('#guided-fields input').length"), 0);
  await shot("onboarding-mobile.png");
  await click("#preview-description");
  await until(() => check("document.querySelector('#guided-status').classList.contains('error')"), "actual empty-description error");
  const example = "Ena na3mel bijoux fel dar, nbi3 20 commandes fel chhar, kol commande b 45dt. Nosrof 300dt matières premières w 80dt transport.";
  await check("document.querySelector('#guided-description').value=" + JSON.stringify(example));
  await resize(1440,900);
  await check("document.querySelector('#guided-body').scrollTop=0");
  await click("#preview-description");
  await until(() => check("document.querySelector('#guided-preview').textContent.includes('520,000 TND')"), "jewelry extraction");
  assert.equal(await check("document.querySelector('#guided-fields [data-field=sector]').value"), "artisan");
  assert.equal(await check("document.querySelector('#guided-fields [data-field=workplace]').value"), "home");
  for (const value of ["900,000 TND","380,000 TND","300,000 TND","80,000 TND","45,000 TND"]) {
    assert.ok((await check("document.querySelector('#guided-preview').textContent")).includes(value));
  }
  await shot("onboarding-extraction.png");
  await check(set("#guided-fields","activity","Bijoux de Leïla"));
  await check(set("#guided-fields","display_name","Leïla"));
  await click("#guided-next");
  await check([
    set("#guided-fields","receipt_on",dates[1]),
    set("#guided-fields","income_disclosed","true"),
    set("#guided-fields","costs_disclosed","true"),
    set("#guided-fields","cadence","monthly",0),
    set("#guided-fields","cadence","monthly",1),
    set("#guided-fields","due_on",dates[2],0),
    set("#guided-fields","due_on",dates[3],1),
  ].join(";"));
  await click("#guided-next");
  await click("#guided-back");
  assert.equal(await check("document.querySelector('#guided-fields [data-field=units]').value"), "20");
  assert.equal(await check("document.querySelector('#guided-fields [data-field=cadence]').value"), "monthly");
  await click("#guided-next");
  await check([
    set("#guided-fields","opening_spendable_millimes","1000"),
    set("#guided-fields","opening_reserve_millimes","100"),
    set("#guided-fields","goal_label","Établi de bijouterie"),
    set("#guided-fields","target","650"),
    set("#guided-fields","saved","0"),
    set("#guided-fields","obligations_disclosed","true"),
  ].join(";"));
  await click("#guided-next");
  assert.ok((await check("document.querySelector('#guided-fields').textContent")).includes("Bijoux de Leïla"));
  await click("#guided-next");
  await until(() => check("workspaceView?.activity==='Bijoux de Leïla' && !!publishedAssessment && !!publishedEstimate"), "personal dashboard");
  assert.equal(await check("publishedEstimate.monthly_income_millimes"), "900000");
  assert.equal(await check("publishedEstimate.monthly_costs_millimes"), "380000");
  assert.match(await check("document.querySelector('#greeting').textContent"), /Leïla/);
  await shot("dashboard-desktop.png");

  await call("Emulation.setEmulatedMedia", {features:[{name:"prefers-reduced-motion",value:"no-preference"}]});
  await click('[data-view=accueil] [data-operation=business_receipt]');
  await until(() => check("document.querySelector('#event-dialog').open"), "receipt dialog");
  await check(set("#event-fields","amount_millimes","500"));
  await click("#event-form button[type=submit]");
  await until(() => check("!!document.querySelector('.allocation-flow') && !document.querySelector('#event-dialog').open"), "actual Money Autopilot");
  assert.equal(await check("getComputedStyle(document.querySelector('.flow-path')).animationName"),"flow");
  await call("Emulation.setEmulatedMedia", {features:[{name:"prefers-reduced-motion",value:"reduce"}]});
  const receiptWallet = await check("workspaceView.wallet.total_liquid_millimes");
  assert.equal(receiptWallet, "1600000");
  await shot("money-autopilot.png","#allocation");
  await check("[...document.querySelectorAll('#allocation button')].find(e=>e.textContent.includes('Appliquer')).click()");
  await until(() => check("workspaceView?.wallet.envelope_total_millimes==='500000' && !workspaceView.latest_proposal"), "confirmed allocation");
  assert.equal(await check("workspaceView.wallet.total_liquid_millimes"), receiptWallet);
  assert.ok(await check("[...document.querySelectorAll('.funding-meter')].some(m=>m.value===300000 && m.max===300000)"));
  await shot("living-wallet.png");
  await check("showEventForm('operating_expense')");
  await until(() => check("document.querySelector('#event-dialog').open"), "linked payment");
  const target = await check("workspaceView.wallet.upcoming.find(item=>item.label.startsWith('Matières')).key");
  await check([set("#event-fields","amount_millimes","200"),set("#event-fields","settlement_key",target)].join(";"));
  await click("#event-form button[type=submit]");
  await until(() => check("workspaceView.wallet.total_liquid_millimes==='1400000'"), "exact settlement");
  assert.equal(await check("workspaceView.wallet.envelope_total_millimes"), "300000");
  assert.equal(await check("workspaceView.wallet.spendable_millimes"), "1000000");
  await check("showEventForm('business_receipt')");
  await until(() => check("document.querySelector('#event-dialog').open"), "pending receipt sheet");
  await check([set("#event-fields","amount_millimes","50"),set("#event-fields","status","pending")].join(";"));
  await click("#event-form button[type=submit]");
  await until(() => check("!document.querySelector('#confirm-pending-event').hidden"), "pending receipt");
  assert.equal(await check("workspaceView.wallet.total_liquid_millimes"), "1400000");
  await click("#confirm-pending-event");
  await until(() => check("workspaceView.wallet.total_liquid_millimes==='1450000' && !document.querySelector('#event-dialog').open"), "confirm same ID");

  await route("intelligence");
  await until(() => check("document.querySelectorAll('.dna-visual button').length===6"), "six DNA dimensions");
  await click(".dna-visual button:nth-child(3)");
  assert.equal(await check("document.querySelector('.dna-visual button:nth-child(3)').getAttribute('aria-pressed')"), "true");
  assert.match(await check("document.querySelector('.intelligence-scores').textContent"), /Indisponible/);
  await shot("financial-dna.png");

  await route("avenir");
  const before = await check("workspaceRequest('/'+workspaceView.id).then(JSON.stringify)");
  await check([set("#future-fields","investment_millimes","225"),set("#future-fields","investment_on",dates[4])].join(";"));
  await click("#future-form button[type=submit]");
  await until(() => check("!!document.querySelector('.forecast-chart')"), "four scenario chart");
  const projected = await check("document.querySelector('#future-results .wallet-grid').textContent");
  await check(set("#future-fields","investment_millimes","275"));
  await click("#future-form button[type=submit]");
  await until(() => check("document.querySelector('#future-results .wallet-grid').textContent!==" + JSON.stringify(projected)), "changed scenario");
  assert.equal(await check("workspaceRequest('/'+workspaceView.id).then(JSON.stringify)"), before);
  await shot("future-lab.png");
  await route("business");
  assert.ok((await check("document.querySelector('#world-results').textContent")).includes("275,000 TND"));
  await click("#world-results .score-controls button:last-child");
  await shot("business-world.png");
  await route("financement");
  await check(set("#finance-fields","protected_reserve_millimes","100"));
  await click("#run-finance");
  await until(() => check("document.querySelector('#finance-status').textContent.includes('Options calculées')"), "reverse financing");
  await route("dossier");
  await check("document.querySelector('#financing-details').open=true");
  await click("#financing-fields button");
  await check([
    set("#financing-fields","principal_millimes","180"),
    set("#financing-fields","financing_cost_millimes","5,001"),
    set("#financing-fields","fees_millimes","0"),
    set("#financing-fields","insurance_millimes","0"),
    set("#financing-fields","disbursed_on",dates[0]),
  ].join(";"));
  await route("financement");
  await check([
    set("#finance-fields","use_financing","true"),
    set("#finance-fields","installments_count","3"),
    set("#finance-fields","first_installment_on",dates[4]),
  ].join(";"));
  await click("#run-finance");
  await until(() => check("document.querySelector('#finance-results').textContent.includes('185,001 TND')"), "exact offer repayment");
  await shot("reverse-financing.png");

  await route("assistant");
  async function ask(question, count) {
    await check("document.querySelector('#assistant-question').value=" + JSON.stringify(question));
    await click("#assistant-form button[type=submit]");
    await until(() => check("document.querySelectorAll('.assistant-turn').length===" + count), "Copilot answer " + count);
  }
  await ask("Quelle est ma trésorerie mensuelle ?",1);
  assert.match(await check("document.querySelector('.assistant-turn').textContent"), /520,000 TND/);
  const conversation = await check("assistantConversation");
  await ask("Nheb nechri four b 2500dt.",2);
  await ask("W ken n7ot 500dt men flousi?",3);
  assert.match(await check("document.querySelector('.assistant-turn:last-child').textContent"), /2[^0-9]?000,000 TND/);
  await ask("وين مشاو فلوسي؟",4);
  assert.equal(await check("assistantConversation"),conversation);
  assert.equal(await check("document.querySelector('.assistant-turn:last-child').dir"),"rtl");
  assert.ok(await check("!!document.querySelector('.assistant-turn .tag')"));
  await shot("copilot.png");

  await route("passeport");
  await click("#create-passport");
  await until(() => check("document.querySelector('.passport-sheet')?.textContent.includes('Bijoux de Leïla')"), "rendered Financial Passport");
  await shot("financial-passport.png");
  await check("window.printSections=0;window.addEventListener('beforeprint',()=>{window.printSections=document.querySelectorAll('#passport-result details[open]').length;},{once:true})");
  const printable = await call("Page.printToPDF", {printBackground:true});
  assert.equal(Buffer.from(printable.data,"base64").subarray(0,5).toString(),"%PDF-");
  assert.equal(await check("window.printSections"),await check("document.querySelectorAll('#passport-result details').length"));
  const passportData = await check(`(async () => {
    const create = URL.createObjectURL;
    let captured;
    URL.createObjectURL = (blob) => { captured = blob; return "#passport-export"; };
    const prevent = (event) => { if (event.target.download) event.preventDefault(); };
    document.addEventListener("click", prevent);
    try {
      [...document.querySelectorAll("#passport-result button")].find((button) => button.textContent.startsWith("Exporter")).click();
      return JSON.parse(await captured.text());
    } finally {
      document.removeEventListener("click", prevent);
      URL.createObjectURL = create;
    }
  })()`);
  assert.equal(passportData.activity,"Bijoux de Leïla");
  assert.equal(passportData.simulation,true);
  await route("accueil");
  await resize(768,1024);
  await shot("dashboard-tablet.png");
  await resize(390,844);
  await shot("dashboard-mobile.png");
  for (const name of ["accueil","portefeuille","avenir","assistant","intelligence","business","passeport","financement","dossier","jury"]) {
    await route(name);
    assert.ok(await check("document.documentElement.clientWidth<=390 && document.documentElement.scrollWidth<=document.documentElement.clientWidth"), "no page overflow " + name);
    assert.equal(await check("document.querySelectorAll('[data-view]:not([hidden])').length"),1);
  }
  const more = await check("(()=>{const rect=document.querySelector('#more-toggle').getBoundingClientRect();return {x:rect.x+rect.width/2,y:rect.y+rect.height/2};})()");
  assert.equal(await check("getComputedStyle(document.querySelector('[data-view]:not([hidden])')).animationName"),"none");
  await call("Input.dispatchTouchEvent", {type:"touchStart",touchPoints:[more]});
  await call("Input.dispatchTouchEvent", {type:"touchEnd",touchPoints:[]});
  await until(() => check("document.querySelector('#more-dialog').open"), "mobile touch navigation");
  assert.ok(await check("document.querySelector('#more-dialog').open && document.querySelector('#more-dialog [data-route=business]').clientHeight>=44"));
  await click("#more-dialog [data-route=business]");
  await until(() => check("currentView==='business' && !document.querySelector('#more-dialog').open"), "mobile secondary navigation");
  await route("portefeuille");
  await check("showEventForm('operating_expense')");
  await until(() => check("document.querySelector('#event-dialog').open"), "mobile payment sheet");
  assert.equal(await check("Math.round(document.querySelector('#event-dialog').getBoundingClientRect().bottom)"),844);
  await click('[data-close=event-dialog]');

  await route("accueil");
  await click("#start-guided");
  await check("document.querySelector('#guided-description').value='Je propose une cartographie acoustique de grottes.'");
  await click("#preview-description");
  await until(() => check("document.querySelector('#guided-fields [data-field=activity]')?.value.includes('cartographie')"), "unseen custom activity");
  assert.equal(await check("document.querySelector('#guided-fields [data-field=sector]').value"),"__custom__");
  await click("#guided-next");
  assert.equal(await check("document.querySelector('#guided-fields [data-field=revenue]').value"),"");
  await click("#guided-next");
  await click("#guided-next");
  await click("#guided-next");
  await until(() => check("workspaceView?.activity?.includes('cartographie')"), "custom workspace created");
  assert.equal(await check("current().data.profile.business.sector"),"custom");
  assert.equal(await check("workspaceView.wallet.spendable_millimes"),null);

  await resize(1440,900);
  await call("Page.navigate", {url: app + "/mission-control"});
  await until(() => check("document.querySelector('#activity-log')?.textContent.includes('wallet.confirm')"), "real Mission Control activity");
  assert.ok(await check("document.querySelectorAll('#latency meter').length>0"));
  assert.match(await check("document.querySelector('#evaluation-summary').textContent"), /71 réussis/);
  await shot("mission-control.png");
  assert.deepEqual(pageErrors, []);
  console.log("V4 browser journeys A–F passed in Edge: jewelry extraction and correction, unseen custom workspace, receipt and allocation, linked settlement and pending confirmation, scenario comparison without ledger changes, contextual Arabic RTL, mobile navigation, passport and live Mission Control. Captured 14 PNGs.");
})().catch((error) => { console.error(error); process.exitCode = 1; })
  .finally(() => { socket?.close(); });
