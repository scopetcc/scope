// Scope – comportamento no navegador (o que sobrou do SCOPE.js original).
// A navegação entre telas, a validação e as listas agora são feitas pelo Django.
const $ = s => document.querySelector(s);
const all = s => [...document.querySelectorAll(s)];

// ---- Mensagem rápida (toast) -------------------------------------------
let tm;
function say(m) {
  const t = $('#toast');
  t.textContent = m;
  t.classList.add('show');
  clearTimeout(tm);
  tm = setTimeout(() => t.classList.remove('show'), 2400);
}

// Mensagens vindas do servidor (django.contrib.messages): uma após a outra
const flash = all('#flash li').map(li => li.textContent);
flash.forEach((m, i) => setTimeout(() => say(m), i * 2600));

// ---- Campos com erro tremem (classe .sh) e o primeiro campo ganha foco -----
all('.in[aria-invalid=true]').forEach(f => f.classList.add('sh'));
const primeiro = $('.in[aria-invalid=true]') || $('.fs .in');
if (primeiro) setTimeout(() => primeiro.focus({ preventScroll: true }), 320);

// ---- Abertura: depois de 2,2 s vai para o login ----------------------------
const splash = $('[data-next]');
if (splash) setTimeout(() => { location.href = splash.dataset.next; }, +splash.dataset.delay || 2200);

// ---- Diálogos e mensagens por atributo data-* --------------------------------
document.addEventListener('click', e => {
  const t = e.target.closest('[data-say],[data-open],[data-close]');
  if (!t) return;
  const d = t.dataset;
  if (d.say) say(d.say);
  if (d.open) $('#' + d.open).classList.add('show');
  if ('close' in d) t.closest('.dlg').classList.remove('show');
});

// Enter no quadro do QR Code abre o registro de presença
document.addEventListener('keydown', e => {
  if (e.key === 'Enter' && e.target.matches('.qr')) e.target.click();
});

// ---- Confirmar localização (GPS do navegador) -------------------------------
const btnLoc = $('#btn-loc');
if (btnLoc) {
  btnLoc.addEventListener('click', () => {
    if (!navigator.geolocation) return say('Seu navegador não permite obter a localização');
    btnLoc.disabled = true;
    say('Obtendo localização…');
    navigator.geolocation.getCurrentPosition(
      pos => {
        const f = $('#form-loc');
        f.lat.value = pos.coords.latitude;
        f.lon.value = pos.coords.longitude;
        f.submit();
      },
      () => { btnLoc.disabled = false; say('Permita o acesso à localização para continuar'); },
      { enableHighAccuracy: true, timeout: 15000 }
    );
  });
}

// ---- Usar o GPS como localização da sala -------------------------------------
const btnSalaLoc = $('#btn-sala-localizacao');
if (btnSalaLoc) {
  btnSalaLoc.addEventListener('click', () => {
    if (!navigator.geolocation) return say('Seu navegador não permite obter a localização');
    btnSalaLoc.disabled = true;
    say('Obtendo localização da sala…');
    navigator.geolocation.getCurrentPosition(
      pos => {
        $('#id_latitude').value = pos.coords.latitude;
        $('#id_longitude').value = pos.coords.longitude;
        btnSalaLoc.disabled = false;
        say('Localização da sala preenchida.');
      },
      () => {
        btnSalaLoc.disabled = false;
        say('Permita o acesso à localização para continuar');
      },
      { enableHighAccuracy: true, timeout: 15000 }
    );
  });
}

// ---- Chat (envia a pergunta ao Django e mostra a resposta) -------------------
const cf = $('#cf');
function add(t, u) {
  const m = document.createElement('div');
  m.className = 'm' + (u ? ' u' : '');
  m.textContent = t;
  $('#msgs').append(m);
  $('#msgs').scrollTop = 1e5;
}
if (cf) {
  cf.onsubmit = async e => {
    e.preventDefault();
    const v = cf.q.value.trim();
    if (!v) return;
    const csrf = cf.querySelector('[name="csrfmiddlewaretoken"]');
    if (!csrf) return add('Não foi possível validar o envio. Atualize a página e tente novamente.');
    add(v, 1);
    cf.q.value = '';
    try {
      const r = await fetch(cf.dataset.url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json',
          'X-CSRFToken': csrf.value
        },
        body: JSON.stringify({ q: v })
      });
      const j = await r.json();
      if (!r.ok) return add(j.erro || 'Não consegui responder agora.');
      add(j.resposta || 'Não consegui responder agora.');
    } catch (_) {
      add('Sem conexão com o servidor. Tente novamente.');
    }
  };
}
