
const $ = id => document.getElementById(id);
let tariffs = [], chosen = null, method = 'card', curToken = null, pollTimer = null;

function money(n){ return n + ' ₽'; }

async function loadTariffs(){
  try {
    const r = await fetch('/api/web/tariffs');
    const d = await r.json();
    tariffs = d.tariffs || [];
    renderTariffs();
    // крипта скрывается, пока кошельки не настроены (иначе клиент увидит заглушку)
    if (!d.crypto){
      const cm = document.querySelector('.m[data-m="crypto"]');
      if (cm) cm.style.display = 'none';
    }
  } catch(e){
    $('tariffs').innerHTML = '<div class="card">Не удалось загрузить тарифы. Обновите страницу.</div>';
  }
}

function renderTariffs(){
  const tiers = {}, singles = [];
  tariffs.forEach(t => {
    const m = t.key.match(/^(plus|pro|ultima|family)_(1|3|12)$/);
    if (m){
      const k = m[1];
      if (!tiers[k]) tiers[k] = { name: t.title.split('·')[0].trim(), gb: t.gb, periods: [] };
      tiers[k].periods.push({ ...t, months: m[2] });
    } else singles.push(t);
  });
  let html = '';
  Object.values(tiers).forEach(t => {
    html += `<div class="card"><div class="tier"><b>${t.name}</b><span>${t.gb} ГБ</span></div><div class="periods">`;
    t.periods.sort((a,b)=>a.days-b.days).forEach(p => {
      const label = p.months == '1' ? '1 месяц' : (p.months == '3' ? '3 месяца' : '12 месяцев');
      html += `<div class="p" data-key="${p.key}"><i>${label}</i><b>${p.rub} ₽</b></div>`;
    });
    html += '</div></div>';
  });
  singles.forEach(t => {
    html += `<div class="card"><div class="tier"><b>${t.title}</b><span>${t.days} дн · ${t.gb} ГБ</span></div>
             <div class="periods"><div class="p" data-key="${t.key}" style="flex:1 1 100%">
             <b>${t.rub} ₽</b></div></div></div>`;
  });
  $('tariffs').innerHTML = html;
  document.querySelectorAll('.p').forEach(el => el.onclick = () => {
    document.querySelectorAll('.p').forEach(x => x.classList.remove('on'));
    el.classList.add('on');
    chosen = el.dataset.key;
  });
  const first = document.querySelector('.p');
  if (first) first.click();
}

document.querySelectorAll('.m').forEach(el => el.onclick = () => {
  document.querySelectorAll('.m').forEach(x => x.classList.remove('on'));
  el.classList.add('on');
  method = el.dataset.m;
});

$('pay').onclick = async () => {
  if (!chosen) return;
  $('pay').disabled = true;
  const email = ($('email').value || '').trim();
  try {
    const r = await fetch('/api/web/order', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ plan: chosen, method, email })
    });
    const j = await r.json();
    if (!j.ok){ alert(j.error || 'Не удалось создать заказ'); $('pay').disabled = false; return; }
    curToken = j.token;
    history.replaceState(null, '', '/kupit.html?t=' + curToken);
    if (method === 'card' && j.redirect){
      location.href = j.redirect;
      return;
    }
    showWait(j);
  } catch(e){ alert('Ошибка сети'); $('pay').disabled = false; }
};

function showWait(j){
  $('step-buy').style.display = 'none';
  $('step-wait').style.display = 'block';
  const t = tariffs.find(x => x.key === chosen) || {};
  $('w-plan').textContent = t.title || chosen;
  $('w-sum').textContent = money(t.rub || 0);
  if (method === 'crypto' && j && j.usdt){
    $('crypto-box').style.display = 'block';
    const pick = j.usdt;
    $('c-addr').textContent = pick.address;
    $('c-sum').textContent = pick.amount + ' USDT (TRC20)';
    $('c-copy').onclick = () => navigator.clipboard.writeText(pick.address);
    $('c-send').onclick = async () => {
      const txid = $('c-txid').value.trim();
      if (!txid) return alert('Вставьте хеш транзакции');
      const r = await fetch('/api/web/crypto-tx', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({ token: curToken, method:'usdt', txid })
      });
      const d = await r.json();
      if (!d.ok) return alert(d.error || 'Ошибка');
      $('w-hint').textContent = 'Заявка отправлена. Ключ появится здесь после проверки (обычно 5–15 минут).';
      $('c-send').disabled = true;
    };
  }
  startPolling();
}

function startPolling(){
  clearInterval(pollTimer);
  pollTimer = setInterval(checkStatus, 4000);
  checkStatus();
}

async function checkStatus(){
  if (!curToken) return;
  try {
    const r = await fetch('/api/web/status?t=' + encodeURIComponent(curToken));
    const d = await r.json();
    if (!d.ok) return;
    if (d.status === 'paid' && d.sub_url){
      clearInterval(pollTimer);
      showDone(d);
    } else {
      const t = tariffs.find(x => x.key === d.plan) || {};
      if ($('step-wait').style.display !== 'none'){
        $('w-plan').textContent = d.title || t.title || d.plan;
      }
    }
  } catch(e){}
}

function showDone(d){
  $('step-buy').style.display = 'none';
  $('step-wait').style.display = 'none';
  $('step-done').style.display = 'block';
  $('d-link').textContent = d.sub_url;
  $('d-qr').src = '/api/web/qr?t=' + encodeURIComponent(curToken);
  $('d-copy').onclick = () => {
    navigator.clipboard.writeText(d.sub_url).then(() => {
      $('d-copy').textContent = '✅';
      setTimeout(() => $('d-copy').textContent = '📋', 1500);
    });
  };
  window.scrollTo(0, 0);
}

$('restore').onclick = (e) => {
  e.preventDefault();
  const box = $('recover-box');
  box.style.display = box.style.display === 'none' ? 'block' : 'none';
};

$('rec-send').onclick = async () => {
  const email = ($('rec-email').value || '').trim();
  if (!email) return alert('Укажите e-mail');
  $('rec-send').disabled = true;
  $('rec-hint').textContent = 'Отправляем…';
  try {
    await fetch('/api/web/recover', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ email })
    });
    // ответ всегда одинаковый — не раскрываем, есть ли такой клиент
    $('rec-hint').innerHTML = '<span class="ok">Готово.</span> Если такой e-mail у нас есть — письмо со ссылкой уже отправлено. Проверьте «Спам».';
  } catch(e) {
    $('rec-hint').textContent = 'Не удалось отправить. Попробуйте позже.';
  }
  $('rec-send').disabled = false;
};

// если в ссылке уже есть заказ — сразу показываем его
(function init(){
  const t = new URLSearchParams(location.search).get('t');
  loadTariffs();
  if (t){
    curToken = t;
    $('step-buy').style.display = 'none';
    $('step-wait').style.display = 'block';
    $('wait-text').textContent = 'Проверяем оплату…';
    startPolling();
  }
})();
