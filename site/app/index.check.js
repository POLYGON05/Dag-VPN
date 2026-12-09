
const tg = window.Telegram ? window.Telegram.WebApp : null;
if (tg) {
  tg.ready(); tg.expand();
  try { tg.requestFullscreen && tg.requestFullscreen(); } catch(e){}
  tg.disableVerticalSwipes && tg.disableVerticalSwipes();
  try { tg.setHeaderColor('#0b0f14'); tg.setBackgroundColor('#0b0f14'); } catch(e){}
}
function haptic(){ try { if (tg && tg.HapticFeedback) tg.HapticFeedback.impactOccurred("light"); } catch(e){} }

const BOT = "dagvpnpro_bot";
const TIERS = {
  plus:   {name:"PLUS",   meta:"200 ГБ/мес · 1 устройство",  p:{1:119,3:288,12:900},  hit:false},
  pro:    {name:"PRO",    meta:"400 ГБ/мес · 2 устройства",  p:{1:199,3:498,12:1500}, hit:false},
  ultima: {name:"ULTIMA", meta:"600 ГБ/мес · 3 устройства",  p:{1:299,3:747,12:2292}, hit:true},
  family: {name:"FAMILY", meta:"2000 ГБ/мес · 10 устройств", p:{1:499,3:1191,12:3696}, hit:false},
};
const APPS = {
  ios:     {desc:"Главное — INCY (US App Store). Запасные: OneXray и Karing (App Store RU).",
            list:[
              {name:"INCY *", url:"https://apps.apple.com/us/app/id6756943388"},
              {name:"OneXray", url:"https://apps.apple.com/ru/app/id6745748773"},
              {name:"Karing", url:"https://apps.apple.com/ru/app/id6472431552"},
            ], sub:"iPhone / iPad · INCY требует зарубежный Apple ID"},
  android: {desc:"Happ с happ.info или из Google Play (com.happproxy).",
            url:"https://happ.info", sub:"Приложение для Android"},
  macos:   {desc:"В App Store — OneXray; если нет — happ.info для macOS.",
            url:"https://apps.apple.com/ru/app/id6745748773", sub:"Приложение для macOS"},
  windows: {desc:"Официальная сборка Happ: setup-Happ.x64.exe с GitHub.",
            url:"https://github.com/Happ-proxy/happ-desktop/releases/latest/download/setup-Happ.x64.exe", sub:"Приложение для Windows"},
};
let curPeriod = 1, platform = null;
let stateSub = null, myId = null;

function el(id){ return document.getElementById(id); }
function toast(m){ const t=el("toast"); t.textContent=m; t.classList.add("show"); setTimeout(()=>t.classList.remove("show"),2200); }
function show(id){
  document.querySelectorAll(".scr").forEach(x => x.classList.toggle("on", x.id === id));
  window.scrollTo({top:0});
  try {
    if (tg && tg.BackButton) {
      const back = document.querySelector("#" + id + " .back");
      if (back) tg.BackButton.show(); else tg.BackButton.hide();
    }
    if (tg && tg.MainButton) {
      if (id === "scr-install" && platform && APPS[platform]) {
        const a = APPS[platform];
        tg.MainButton.setText("📲 Открыть приложение");
        tg.MainButton.show();
        tg.MainButton.onClick(() => (tg.openLink ? tg.openLink(a.url) : window.open(a.url, "_blank")));
      } else if (id === "scr-offer") {
        tg.MainButton.setText("🎁 Забрать подписку");
        tg.MainButton.show();
        tg.MainButton.onClick(() => buyInline("day"));
      } else {
        tg.MainButton.hide();
      }
    }
  } catch(e){}
}
function openBot(payload){
  haptic();
  const url = "https://t.me/" + BOT + (payload ? "?start=" + payload : "");
  if (tg && tg.openTelegramLink) tg.openTelegramLink(url);
  else window.open(url, "_blank");
}
function copyText(t, okMsg){
  const done = () => toast(okMsg || "Скопировано");
  if (navigator.clipboard && navigator.clipboard.writeText)
    navigator.clipboard.writeText(t).then(done).catch(() => fbCopy(t, done));
  else fbCopy(t, done);
}
function fbCopy(t, done){
  const ta = document.createElement("textarea"); ta.value = t; document.body.appendChild(ta);
  ta.select(); try{ document.execCommand("copy"); done(); }catch(_){ toast("Не удалось скопировать"); }
  document.body.removeChild(ta);
}

function renderTarifs(){
  const box = el("tarifs"); box.innerHTML = "";
  for (const key in TIERS){
    const t = TIERS[key];
    const price = t.p[curPeriod], base = t.p[1];
    const days = curPeriod === 1 ? 30 : (curPeriod === 3 ? 90 : 365);
    const save = curPeriod > 1 ? (base*curPeriod - price) : 0;
    const perMonth = Math.round(price / curPeriod);
    const perDay = (price / days).toFixed(1);
    const pct = curPeriod > 1 ? Math.round((1 - price / (base * curPeriod)) * 100) : 0;
    const d = document.createElement("div");
    d.className = "tarif" + (t.hit ? " hit" : "");
    d.innerHTML = (t.hit ? '<div class="tag">хит</div>' : '') +
      `<div class="t-head"><div class="t-name">${t.name}${pct > 0 ? ` <span class="t-pct">−${pct}%</span>` : ""}</div>
       <div class="t-price"><b>${price} ₽</b><span>за ${curPeriod === 1 ? "месяц" : curPeriod + " мес."}</span></div></div>
       <div class="t-meta">${t.meta}</div>
       <div class="t-days">${days} дней · ${perMonth} ₽/мес · ${perDay} ₽/день</div>
       <div class="t-foot"><div class="t-save">${save > 0 ? "экономия " + save + " ₽" : "&nbsp;"}</div>
       <button class="buy">Купить</button></div>`;
    d.querySelector(".buy").onclick = () => {
      track("click_buy", key + "_" + curPeriod);
      buyInline(key + "_" + curPeriod);
    };
    box.appendChild(d);
  }
}

async function startTrial(){
  if (!tg || !tg.initData){ toast("Доступно только в Telegram"); return; }
  haptic();
  track("click_trial");
  try {
    const r = await fetch("/api/free-trial", { method: "POST", headers: { "X-Tg-Init-Data": tg.initData } });
    const d = await r.json();
    if (!d.ok){ toast(d.error || "Не удалось активировать"); return; }
    toast("🎁 14 дней бесплатно активированы");
    setTimeout(() => load(true), 900);
  } catch(e){ toast("Ошибка сети"); }
}

async function buyInline(plan){
  haptic();
  showPaySheet(plan);
}

let curPlan = null, pendingTx = "";
function showPaySheet(plan){
  curPlan = plan;
  el("paysheet").classList.add("on");
}
function hidePaySheet(){
  curPlan = null;
  el("paysheet").classList.remove("on");
}

async function payCard(){
  const plan = curPlan; if (!plan) return;
  hidePaySheet();
  if (!tg || !tg.initData){ toast("Доступно только в Telegram"); return; }
  track("click_buy", plan + "_card");
  try {
    const r = await fetch("/api/platega-pay", {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Tg-Init-Data": tg.initData},
      body: JSON.stringify({plan})
    });
    const j = await r.json();
    if (j && j.ok && j.redirect){
      pendingTx = j.tx;
      startPayPolling();
      toast("Открываю страницу оплаты…");
      if (tg.openLink) tg.openLink(j.redirect); else window.open(j.redirect, "_blank");
    } else {
      toast((j && j.error) || "Платёжная система не ответила");
    }
  } catch(_){ toast("Ошибка сети"); }
}

let payPollTimer = null, payPollTries = 0;

/* Тихая проверка оплаты: сами опрашиваем сервер, без кнопки «Я оплатил» */
function startPayPolling(){
  payPollTries = 0;
  clearInterval(payPollTimer);
  payPollTimer = setInterval(async () => {
    if (!pendingTx){ clearInterval(payPollTimer); return; }
    payPollTries++;
    try {
      const r = await fetch("/api/platega-check", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-Tg-Init-Data": tg ? tg.initData : ""},
        body: JSON.stringify({tx: pendingTx})
      });
      const j = await r.json();
      if (j && j.ok){
        clearInterval(payPollTimer);
        pendingTx = "";
        haptic();
        toast(j.topup ? ("✅ Баланс пополнен на " + j.topup + " ₽") : "✅ Оплата получена — подписка активирована");
        setTimeout(() => load(true), 900);
        return;
      }
    } catch(_){}
    if (payPollTries >= 24){   // 24 × 5 с ≈ 2 минуты
      clearInterval(payPollTimer);
      toast("Если оплата прошла — подписка включится автоматически, обновите экран чуть позже");
    }
  }, 5000);
}

async function payStars(){
  const plan = curPlan; if (!plan) return;
  hidePaySheet();
  try {
    const r = await fetch("/api/invoice", {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Tg-Init-Data": tg ? tg.initData : ""},
      body: JSON.stringify({plan})
    });
    const j = await r.json();
    if (j && j.ok && j.url && tg && typeof tg.openInvoice === "function"){
      tg.openInvoice(j.url, (status) => {
        if (status === "paid"){ toast("✅ Оплата получена — активируем"); setTimeout(load, 800); }
        else if (status === "failed") toast("Платёж не прошёл — попробуйте ещё раз");
      });
    } else {
      openBot(plan + "_stars"); // фолбэк: счёт откроется в чате с ботом
    }
  } catch(_){
    openBot(plan + "_stars");
  }
}

function applySub(s){
  stateSub = s;
  const wizard = el("wizard"), main = el("main"), nav = el("nav");
  if (!s || !s.url){
    if (!s){ wizard.style.display = "block"; main.style.display = "none"; nav.style.display = "none"; show("scr-hero"); }
    else {
      wizard.style.display = "none"; main.style.display = "block"; nav.style.display = "flex";
      renderStatus(s);
      el("ref-home").style.display = "block";
      el("btn-reconnect").style.display = "none";
    }
    return;
  }
  wizard.style.display = "none"; main.style.display = "block"; nav.style.display = "flex";
  showTab("page-home");
  renderStatus(s);
  el("ref-home").style.display = "block";
  el("btn-reconnect").style.display = "none";
}

function renderStatus(s){
  const active = s.status === "active" && s.days > 0;
  el("pill").className = "pill " + (active ? "ok" : "no");
  el("pill").textContent = active ? "активна" : (s.status === "limited" ? "лимит" : "истекла");
  el("days").textContent = active ? ("Осталось " + s.days + " дн.") : "Продлите подписку";
  const used = s.used_gb || 0, lim = s.limit_gb || 0;
  el("used").textContent = used.toFixed(1) + " ГБ использовано";
  el("limit").textContent = lim ? ("из " + lim + " ГБ") : "";
  const pct = lim ? Math.min(100, Math.round(used / lim * 100)) : 0;
  el("ringpct").textContent = pct + "%";
  const C = 2 * Math.PI * 43;
  el("ringfg").style.strokeDasharray = C;
  el("ringfg").style.strokeDashoffset = C * (1 - pct / 100);
  el("dev-count").textContent = s.devices ? ("до " + s.devices) : "—";
  if (s.url){
    el("sublink").style.display = "block"; el("sublink").textContent = s.url;
    el("btn-copy").style.display = "block";
    renderDeeplinks(s.url);
  }
  el("btn-buy").textContent = active ? "Продлить" : "Оформить за 1 минуту";
}

function deeplinks(url){
  const q = encodeURIComponent(url);
  return [
    ["Happ", "happ://add/" + url],
    ["v2rayNG", "v2rayng://install-sub?url=" + q + "&name=DAG"],
    ["Hiddify", "hiddify://install-config/?url=" + q],
    ["Streisand", "streisand://import/" + url + "#DAG"],
    ["Shadowrocket", "sub://" + url],
    ["sing-box", "sing-box://import-remote-profile?url=" + q + "#DAG"],
  ];
}

function openLink(link){
  try {
    if (window.Telegram && window.Telegram.WebApp && Telegram.WebApp.openLink) Telegram.WebApp.openLink(link);
    else window.location.href = link;
  } catch(_) { window.location.href = link; }
}

function renderDeeplinks(url){
  const card = el("dl-card"), box = el("dl-box");
  if (!card || !box || !url) return;
  card.style.display = "block";
  box.innerHTML = "";
  deeplinks(url).forEach(([name, link]) => {
    const a = document.createElement("a");
    a.className = "btn sm";
    a.textContent = "🔌 " + name;
    a.style.cssText = "text-decoration:none;flex:1 1 30%;text-align:center";
    a.href = link;
    a.onclick = (e) => { e.preventDefault(); openLink(link); };
    box.appendChild(a);
  });
}

function setBalance(b){
  el("bal-money").textContent = (b && b.balance ? b.balance : 0) + " ₽";
  el("bal-ref").textContent = (b && b.referral ? b.referral : 0) + " ₽";
  el("hdr-bal").textContent = (b && b.balance ? b.balance : 0) + " ₽";
}

function showTab(name){
  document.querySelectorAll(".page").forEach(p => p.classList.toggle("on", p.id === name));
  document.querySelectorAll(".nav button").forEach(b => b.classList.toggle("on", b.dataset.tab === name));
  window.scrollTo({top:0});
  if (name === "page-profile") loadRef();
  if (name === "page-tarifs") track("view_tarifs");
  if (name === "page-apps") track("open_apps");
  try { if (tg && tg.MainButton) tg.MainButton.hide(); } catch(e){}
}

let refLink = "";
async function loadRef(){  if (!tg || !tg.initData) return;
  try {
    const r = await fetch("/api/ref", { headers: { "X-Tg-Init-Data": tg.initData } });
    const d = await r.json();
    if (!d.ok) return;
    refLink = d.link || "";
    el("ref-link").textContent = refLink || "ссылка появится позже";
    el("ref-clicks").textContent = d.clicks;
    el("ref-paid").textContent = d.paid;
    el("ref-days").textContent = d.days;
  } catch(e){}
}

const FAQ_ITEMS = [
  ["Не подключается",
   "Проверьте, что в приложение вставлена ссылка-подписка целиком (кнопка «Скопировать ссылку» на главной), а не отдельный сервер. Затем выберите сервер «Основной» и перезапустите туннель."],
  ["Подключилось, но интернета нет",
   "Почти всегда это остаток от прежнего VPN: Настройки → Основные → VPN и управление устройством → удалить сторонний профиль → перезагрузить телефон. Либо задайте в приложении DNS 1.1.1.1. Ещё отключите «Ограничение отслеживания IP» и Private Relay."],
  ["Как оплатить",
   "В боте: звёздами Telegram, картой/СБП или USDT/TON. В приложении тарифы открываются кнопкой «Купить» — оплата звёздами. Баланс и история — в «Профиле»."],
  ["Не пришла ссылка после оплаты",
   "Ссылка всегда в боте: «🔑 Мои ключи». После оплаты обновите подписку в приложении (потяните экран вниз или удалите и добавьте ссылку заново)."],
  ["Сколько устройств можно подключить",
   "По тарифу: PLUS — 1, PRO — 2, ULTIMA — 3, FAMILY — 10. Подписка одна, ссылка одна, устройства считаются по одновременным подключениям."],
  ["Возврат средств",
   "Напишите в поддержку в течение 24 часов после оплаты — вернём, если сервис не заработал не по вашей вине."],
];

function renderFaq(){
  el("faq-list").innerHTML = FAQ_ITEMS.map(([q, a]) =>
    `<div class="faq-item"><div class="faq-q">${q}<span>▾</span></div><div class="faq-a">${a}</div></div>`
  ).join("");
  document.querySelectorAll(".faq-item").forEach(it => {
    it.addEventListener("click", () => { haptic(); it.classList.toggle("open"); });
  });
}

async function loadServers(){
  if (!tg || !tg.initData) return;
  try {
    const r = await fetch("/api/servers", { headers: { "X-Tg-Init-Data": tg.initData } });
    const d = await r.json();
    if (!d.ok) return;
    if (d.hy2_url) HY2_URL = d.hy2_url;
    applyCryptoVisibility(d.crypto !== false);
    el("srv-list").innerHTML = d.servers.map(s => {
      const near = s.ok && s.ms < 3;
      const cls = s.ok ? (s.ms < 250 ? "good" : "") : "bad";
      const txt = s.ok ? (near ? "онлайн" : s.ms + " мс") : "недоступен";
      return `<div class="srv-row">
        <span class="srv-dot ${s.ok ? "on" : "off"}"></span>
        <div><div class="srv-name">${s.name}</div><div class="srv-city">${s.city} · порт ${s.port}</div></div>
        <span class="srv-ms ${cls}">${txt}</span>
      </div>`;
    }).join("");
  } catch(e){}
}

/* Крипта показывается только если кошелёк настроен (иначе была бы заглушка) */
function applyCryptoVisibility(on){
  ["tpay-usdt", "tpay-ton", "pay-crypto"].forEach(id => {
    const n = el(id);
    if (n) n.style.display = on ? "" : "none";
  });
}

/* Показываем «14 дней бесплатно» только тем, кто ещё не пользовался */
function applyTrialVisibility(avail){
  const show = !!avail;
  ["btn-trial", "btn-trial2", "trial-cap"].forEach(id => {
    const n = el(id);
    if (n) n.style.display = show ? "" : "none";
  });
  if (!show){
    const h1 = el("hero-h1"), sub = el("hero-sub");
    if (h1) h1.innerHTML = "Подключите <em>DAG VPN</em>";
    if (sub) sub.textContent = "Выберите тариф — от 5 ₽ в день, без обязательств";
  }
}

function showNotTg(){  const n = el("notg");
  if (!n) return;
  n.style.display = "flex";
  document.body.style.overflow = "hidden";
  try { if (tg && tg.expand) tg.expand(); } catch(_){}
}

async function load(silent){
  if (!tg || !tg.initData) {
    // открыто в обычном браузере, не из Telegram — показываем понятный экран
    showNotTg();
    return;
  }
  // мгновенный старт из кеша
  const cached = cacheGet();
  if (cached && cached.sub && cached.sub.url) {
    setBalance(cached.balance || {balance: 0, welcome: 0, referral: 0});
    applySub(cached.sub);
  }
  try {
    const r = await fetch("/api/me", { headers: { "X-Tg-Init-Data": tg.initData } });
    const d = await r.json();
    if (d.ok){
      cacheSet({balance: d.balance, sub: d.sub});
      setBalance(d.balance);
      applyTrialVisibility(d.trial_available);
      applySub(d.sub);
      track("open");
      const u = tg.initDataUnsafe && tg.initDataUnsafe.user;
      if (u){
        myId = u.id;
        el("tguser").textContent = "Привет, " + (u.first_name || "друг") + "!";
        el("s-id").textContent = u.id;
      }
      if (!silent){
        if (d.sub && d.sub.url) toast("✅ Оплата получена — подписка активна");
        else toast("Оплату пока не видим. Если оплатили — пришлём сообщение в боте, когда подписка включится");
      }
    }
  } catch(e){ if (!silent) toast("Ошибка сети"); }
}

function cacheGet(){
  try {
    const c = JSON.parse(localStorage.getItem("dagvpn_cache_v1") || "null");
    if (c && c.me) return c.me;
  } catch(e){}
  return null;
}
function cacheSet(me){
  try { localStorage.setItem("dagvpn_cache_v1", JSON.stringify({me: me, ts: Date.now()})); } catch(e){}
}
function track(ev, payload){
  if (!tg || !tg.initData) return;
  try {
    fetch("/api/track", {
      method: "POST",
      headers: { "X-Tg-Init-Data": tg.initData, "Content-Type": "application/json" },
      body: JSON.stringify({ev: ev, payload: payload || ""})
    }).catch(() => {});
  } catch(e){}
}

/* --- wizard --- */
el("btn-connect").onclick = () => show("scr-platform");
el("btn-later").onclick = () => { if (tg && tg.close) tg.close(); };
document.querySelectorAll(".plat").forEach(p => {
  p.onclick = () => {
    haptic();
    document.querySelectorAll(".plat").forEach(x => x.classList.remove("sel"));
    p.classList.add("sel");
    platform = p.dataset.p;
    el("btn-next-platform").disabled = false;
  };
});
document.querySelectorAll("[data-back]").forEach(b => b.onclick = () => show(b.dataset.back));
el("btn-next-platform").onclick = () => {
  const a = APPS[platform]; if (!a) return;
  el("inst-sub").textContent = a.sub;
  el("inst-desc").textContent = a.desc;
  const box = el("inst-apps"); box.innerHTML = "";
  if (a.list) {
    a.list.forEach((app, i) => {
      const b = document.createElement("button");
      b.className = "btn blue appbtn";
      b.style.marginTop = "6px";
      b.textContent = (i === 0 ? "⭐ " : "") + app.name;
      b.onclick = () => (tg && tg.openLink) ? tg.openLink(app.url) : window.open(app.url, "_blank");
      box.appendChild(b);
    });
  } else {
    const b = document.createElement("button");
    b.className = "btn blue";
    b.style.marginTop = "6px";
    b.textContent = "Скачать";
    b.onclick = () => (tg && tg.openLink) ? tg.openLink(a.url) : window.open(a.url, "_blank");
    box.appendChild(b);
  }
  if (stateSub && stateSub.url) el("btn-copy2").style.display = "block";
  show("scr-install");
};
el("btn-next-install").onclick = () => show("scr-offer");
el("btn-take").onclick = () => buyInline("day");

/* --- pay sheet --- */
el("paysheet").addEventListener("click", (e) => { if (e.target === el("paysheet")) hidePaySheet(); });
el("sheet-close").onclick = () => hidePaySheet();
el("pay-stars").onclick = () => payStars();
el("pay-balance").onclick = async () => {
  const p = curPlan; if (!p) return;
  try {
    const r = await fetch("/api/pay-balance", {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Tg-Init-Data": tg ? tg.initData : ""},
      body: JSON.stringify({plan: p})
    });
    const j = await r.json();
    if (j && j.ok) { hidePaySheet(); toast("✅ Подписка активирована — ссылка в боте"); load(); }
    else if (j && j.error && j.error.includes("балансе")) { hidePaySheet(); toast(j.error); showTopupSheet(); }
    else toast("Ошибка: " + ((j && j.error) || "попробуйте ещё раз"));
  } catch(e){ hidePaySheet(); openBot(p); }
};

let curPlan2 = null, cMethod = "usdt";
function showCryptoSheet(plan){
  curPlan2 = plan; cMethod = "usdt";
  el("crypto-step1").style.display = "block";
  el("crypto-step2").style.display = "none";
  el("cryptosheet").classList.add("on");
  loadCryptoPrice();
}
function hideCryptoSheet(){ el("cryptosheet").classList.remove("on"); }
el("cryptosheet").addEventListener("click", (e) => { if (e.target === el("cryptosheet")) hideCryptoSheet(); });
el("crypto-close").onclick = () => hideCryptoSheet();
async function loadCryptoPrice(){
  try {
    const r = await fetch("/api/price?plan=" + encodeURIComponent(curPlan2) + "&method=" + cMethod,
      { headers: { "X-Tg-Init-Data": tg ? tg.initData : "" } });
    const j = await r.json();
    if (!j || !j.ok) { toast("Не удалось посчитать цену"); return; }
    el("c-title").textContent = j.title;
    el("c-sum").textContent = j.price + " " + cMethod.toUpperCase();
    if (j.bonus) el("c-bonus").textContent = "🎁 Скидка бонуса применена (базовая " + j.base + ")"; else el("c-bonus").textContent = "";
  } catch(e){ toast("Ошибка сети"); }
}
el("crypto-method").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  cMethod = b.dataset.m;
  [...el("crypto-method").children].forEach(x => x.classList.toggle("on", x === b));
  loadCryptoPrice();
});
el("crypto-next").onclick = async () => {
  el("crypto-step1").style.display = "none";
  el("crypto-step2").style.display = "block";
  el("c-title2").textContent = el("c-title").textContent;
  el("c-sum2").textContent = el("c-sum").textContent;
  try {
    const r = await fetch("/api/wallets", { headers: { "X-Tg-Init-Data": tg ? tg.initData : "" } });
    const w = await r.json();
    el("c-addr").textContent = cMethod === "usdt" ? w.usdt.address : w.ton.address;
  } catch(e){ hideCryptoSheet(); openBot(curPlan2); }
};
el("c-copyaddr").onclick = () => copyText(el("c-addr").textContent, "Адрес скопирован");
el("crypto-back").onclick = () => { el("crypto-step2").style.display = "none"; el("crypto-step1").style.display = "block"; };
el("c-submit").onclick = async () => {
  const txid = el("c-txid").value.trim();
  if (!txid) { toast("Вставьте хеш транзакции"); return; }
  try {
    const r = await fetch("/api/crypto-pay", {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Tg-Init-Data": tg ? tg.initData : ""},
      body: JSON.stringify({plan: curPlan2, method: cMethod, txid})
    });
    const j = await r.json();
    if (j && j.ok) { hideCryptoSheet(); el("c-txid").value = ""; toast("✅ Заявка отправлена — проверим и включим подписку"); load(); }
    else toast("Ошибка: " + ((j && j.error) || "попробуйте ещё раз"));
  } catch(e){ toast("Ошибка сети — попробуйте через бота"); }
};
el("pay-crypto").onclick = () => { const p = curPlan; hidePaySheet(); if (p) showCryptoSheet(p); };
el("pay-card").onclick = () => toast("💳 Карта/СБП — подключаем, скоро появится");

/* --- topup sheet --- */
let topupAmount = 100, curTopMethod = "usdt";
function showTopupSheet(){ el("topupsheet").classList.add("on"); el("topup-step1").style.display="block"; el("topup-step2").style.display="none"; }
function hideTopupSheet(){ el("topupsheet").classList.remove("on"); }
el("topupsheet").addEventListener("click", (e) => { if (e.target === el("topupsheet")) hideTopupSheet(); });
el("tsheet-close").onclick = () => hideTopupSheet();
el("tseg").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  topupAmount = parseInt(b.dataset.a, 10);
  [...el("tseg").children].forEach(x => x.classList.toggle("on", x === b));
});
async function topupMethod(method){
  curTopMethod = method;
  el("topup-step1").style.display = "none";
  el("topup-step2").style.display = "block";
  try {
    const r = await fetch("/api/wallets", { headers: { "X-Tg-Init-Data": tg ? tg.initData : "" } });
    const w = await r.json();
    const rate = method === "usdt" ? w.usdt.rate : w.ton.rate;
    const addr = method === "usdt" ? w.usdt.address : w.ton.address;
    el("t-sum").textContent = topupAmount + " ₽";
    el("t-method").textContent = method.toUpperCase();
    el("t-crypto").textContent = (topupAmount / rate).toFixed(method === "usdt" ? 2 : 3) + " " + method.toUpperCase();
    el("t-addr").textContent = addr;
  } catch(e){ hideTopupSheet(); openBot("topup"); }
}
el("tpay-usdt").onclick = () => topupMethod("usdt");
el("tpay-ton").onclick = () => topupMethod("ton");

/* Пополнение баланса картой / СБП (Platega) */
async function topupByCard(){
  if (!tg || !tg.initData){ toast("Доступно только в Telegram"); return; }
  hideTopupSheet();
  haptic();
  track("click_topup", "card_" + topupAmount);
  try {
    const r = await fetch("/api/platega-pay", {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Tg-Init-Data": tg.initData},
      body: JSON.stringify({plan: "topup", rub: topupAmount})
    });
    const j = await r.json();
    if (j && j.ok && j.redirect){
      pendingTx = j.tx;
      startPayPolling();
      toast("Открываю страницу оплаты…");
      if (tg.openLink) tg.openLink(j.redirect); else window.open(j.redirect, "_blank");
    } else {
      toast((j && j.error) || "Платёжная система не ответила");
    }
  } catch(_){ toast("Ошибка сети"); }
}

el("tpay-card").onclick = () => topupByCard();
el("t-copyaddr").onclick = () => copyText(el("t-addr").textContent, "Адрес скопирован");
document.querySelector("#topupsheet [data-back]").onclick = () => { el("topup-step2").style.display = "none"; el("topup-step1").style.display = "block"; };
el("t-submit").onclick = async () => {
  const txid = el("t-txid").value.trim();
  if (!txid) { toast("Вставьте хеш транзакции"); return; }
  try {
    const r = await fetch("/api/topup", {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Tg-Init-Data": tg ? tg.initData : ""},
      body: JSON.stringify({method: curTopMethod, rub: topupAmount, txid})
    });
    const j = await r.json();
    if (j && j.ok) { hideTopupSheet(); el("t-txid").value = ""; toast("✅ Заявка отправлена — проверим и зачислим"); }
    else toast("Ошибка: " + ((j && j.error) || "попробуйте ещё раз"));
  } catch(e){ toast("Ошибка сети — попробуйте через бота"); }
};

/* --- main --- */
el("seg").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  curPeriod = parseInt(b.dataset.p, 10);
  [...el("seg").children].forEach(x => x.classList.toggle("on", x === b));
  renderTarifs();
});
el("nav").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (b) { haptic(); showTab(b.dataset.tab); }
});
el("btn-buy").onclick = () => { track("click_buy", "renew"); showTab("page-tarifs"); };
el("hdr-bal").onclick = () => { haptic(); showTopupSheet(); };
el("pay-card").onclick = payCard;
el("btn-trial").onclick = startTrial;
el("btn-trial2").onclick = startTrial;
el("btn-topup").onclick = () => showTopupSheet();
el("btn-copy").onclick = () => { const t = el("sublink").textContent; if (t) copyText(t); else toast("Ссылка появится после оплаты"); };
el("btn-copy2").onclick = () => { const t = el("sublink").textContent; if (t) copyText(t); else toast("Ссылка появится после оплаты"); };
el("s-support").onclick = () => openBot("");
el("s-ks").onclick = () => toast("Happ: Настройки → Туннель → Kill Switch. OneXray: настройки профиля.");
function inviteFriend() {
  haptic();
  if (!myId) { openBot(""); return; }
  copyText("https://t.me/" + BOT + "?start=ref" + myId, "Ссылка скопирована — отправьте другу");
}
el("s-invite").onclick = inviteFriend;
el("ref-home").onclick = inviteFriend;
el("ref-home").style.cursor = "pointer";
el("btn-reconnect").onclick = () => { el("wizard").style.display="block"; el("main").style.display="none"; el("nav").style.display="none"; show("scr-hero"); };

const APP_LINKS = {
  "app-ios-onexray": "https://apps.apple.com/ru/app/onexray/id6745748773",
  "app-ios-karing": "https://apps.apple.com/ru/app/karing/id6472431552",
  "app-ios-incy": "https://apps.apple.com/us/app/incy/id6756943388",
  "app-android-happ": "https://happ.info",
  "app-android-play": "https://play.google.com/store/apps/details?id=com.happproxy",
  "app-android-hiddify": "https://play.google.com/store/apps/details?id=app.hiddify.com",
  "app-win-happ": "https://github.com/Happ-proxy/happ-desktop/releases/latest/download/setup-Happ.x64.exe",
  "app-win-hiddify": "https://github.com/hiddify/hiddify-app/releases/latest",
  "app-mac-onexray": "https://apps.apple.com/ru/app/onexray/id6745748773?mt=12",
  "app-mac-happ": "https://happ.info",
};
Object.entries(APP_LINKS).forEach(([id, url]) => {
  const n = el(id);
  if (!n) return;
  n.onclick = () => {
    if (id === "app-ios-incy") toast("INCY нет в RU App Store — нужен зарубежный Apple ID (US)");
    (tg && tg.openLink) ? tg.openLink(url) : window.open(url, "_blank");
  };
});

el("region-help").onclick = () => {
  haptic();
  const box = el("region-steps");
  box.style.display = box.style.display === "none" ? "block" : "none";
};

el("appseg").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-a]");
  if (!b) return;
  haptic();
  document.querySelectorAll("#appseg button").forEach(x => x.classList.toggle("on", x === b));
  document.querySelectorAll(".apptab").forEach(t => t.classList.toggle("on", t.id === "apps-" + b.dataset.a));
});

el("btn-ref-copy").onclick = () => {
  haptic();
  track("invite_copy");
  if (refLink) copyText(refLink, "Ссылка скопирована — отправьте другу");
  else toast("Ссылка ещё не готова");
};
el("btn-ref-share").onclick = () => {
  haptic();
  if (!refLink) { toast("Ссылка ещё не готова"); return; }
  const u = "https://t.me/share/url?url=" + encodeURIComponent(refLink) +
            "&text=" + encodeURIComponent("Держи VPN — 5 дней в подарок");
  if (tg && tg.openTelegramLink) tg.openTelegramLink(u); else window.open(u, "_blank");
};

renderFaq();
el("srv-refresh").onclick = () => {
  haptic();
  el("srv-list").innerHTML = '<div class="small">Проверяю задержку…</div>';
  loadServers();
};

let HY2_URL = "";  // заполняется из /api/servers (пароль не хардкодим)
el("btn-hy2").onclick = () => {
  haptic();
  copyText(HY2_URL, "Скопировано — добавьте в приложении как отдельный сервер (INCY/Happ)");
};
el("happ-toggle").onclick = () => {
  haptic();
  openLink("happ://toggle");
};

/* --- Telegram-native chrome --- */
try {
  if (tg) {
    tg.expand && tg.expand();
    tg.setHeaderColor && tg.setHeaderColor("#05070c");
    tg.setBackgroundColor && tg.setBackgroundColor("#05070c");
    if (tg.BackButton) {
      tg.BackButton.onClick(() => {
        const b = document.querySelector(".scr.on .back");
        if (b) b.click();
      });
    }
  }
} catch(e){}

renderTarifs();
load(true);
setTimeout(loadServers, 700);
