const $ = (id) => document.getElementById(id);
const LS = 'anima.server';
const DEFAULT_SERVER = 'https://youlinggong.serveousercontent.com';
const isCap = !!window.Capacitor;
let server = localStorage.getItem(LS) || (isCap ? '' : location.origin);
let connected = false;
let typingEl = null;
let lastId = 0;
const seen = new Set();

function setStatus(t) { $('status').textContent = t; }
function setDot(on) { $('dot').classList.toggle('on', on); }
function api(path) { return server.replace(/\/+$/, '') + path; }

function normalize(input) {
  let s = (input || '').trim().replace(/\/+$/, '');
  if (!s) return '';
  if (!/^https?:\/\//i.test(s)) s = 'http://' + s;
  return s;
}

function setErr(msg) {
  const el = $('err');
  if (el) el.textContent = msg || '';
}

let lastError = '';

async function ping() {
  try {
    const r = await fetch(api('/api/health'), { cache: 'no-store' });
    connected = r.ok;
    if (r.ok) {
      const d = await r.json();
      if (d.name) $('herName').textContent = d.name;
      lastError = '';
    }
  } catch (e) {
    connected = false;
    lastError = (e && e.message) ? e.message : String(e);
  }
  setStatus(connected ? '在线' : '离线');
  setDot(connected);
  return connected;
}

async function loadHistory() {
  try {
    const r = await fetch(api('/api/messages?after=0'));
    const d = await r.json();
    (d.messages || []).forEach((m) => {
      lastId = Math.max(lastId, m.id || 0);
      addMsg(m.content, m.role === 'her' ? 'her' : 'me', m.ts, m.id);
    });
  } catch (e) { /* ignore */ }
}

async function poll() {
  if (!connected || document.visibilityState !== 'visible') return;
  try {
    const r = await fetch(api('/api/messages?after=' + lastId));
    const d = await r.json();
    for (const m of d.messages || []) {
      lastId = Math.max(lastId, m.id || 0);
      if (seen.has(m.id)) continue;
      if (m.role === 'her') addMsg(m.content, 'her', m.ts, m.id);
    }
  } catch (e) { /* ignore */ }
}

function handleReply(d) {
  showTyping(false);
  if (!d || !d.ok) { addMsg('（她没接上话）', 'her'); return; }
  if (d.fainted) {
    if (d.messages && d.messages.length) {
      d.messages.forEach((t) => addMsg(t, 'her'));
    } else {
      addMsg('（她昏过去了）', 'sys');
    }
    if (d.state) updateState(d.state);
    return;
  }
  (d.messages || []).forEach((t, i) => setTimeout(() => addMsg(t, 'her'), i * 380));
  if (d.state) updateState(d.state);
  if (d.last_id) lastId = Math.max(lastId, d.last_id);
  loadPulse();
}

function newClientId() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  return 'c' + Date.now() + Math.random().toString(16).slice(2);
}

async function postSay(text, clientId) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 90000);
  try {
    const r = await fetch(api('/api/say'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, client_id: clientId }),
      signal: ctrl.signal,
    });
    return await r.json();
  } finally {
    clearTimeout(timer);
  }
}

async function say(text) {
  const cid = newClientId();
  showTyping(true);
  try {
    handleReply(await postSay(text, cid));
  } catch (e) {
    showTyping(false);
    connected = false;
    setStatus('重连中…');
    setDot(false);
    if (await ping()) {
      try {
        handleReply(await postSay(text, cid));
        return;
      } catch (e2) { /* fall through */ }
    }
    addMsg('（连不上她，正在重试）', 'sys');
  }
}

function addMsg(text, who, ts, id) {
  if (id) {
    if (seen.has(id)) return;
    seen.add(id);
  }
  const el = document.createElement('div');
  el.className = 'msg ' + who;
  el.textContent = text;
  const t = document.createElement('time');
  const d = ts ? new Date(ts) : new Date();
  t.textContent = d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
  el.appendChild(t);
  $('chat').appendChild(el);
  $('chat').scrollTop = $('chat').scrollHeight;
}

function showTyping(on) {
  if (on && !typingEl) {
    typingEl = document.createElement('div');
    typingEl.className = 'msg her typing';
    typingEl.innerHTML = '<i></i><i></i><i></i>';
    $('chat').appendChild(typingEl);
    $('chat').scrollTop = $('chat').scrollHeight;
  } else if (!on && typingEl) {
    typingEl.remove();
    typingEl = null;
  }
}

async function send() {
  const v = $('input').value.trim();
  if (!v) return;
  if (!connected) { addMsg('（还没连上她）', 'her'); return; }
  addMsg(v, 'me');
  $('input').value = '';
  $('input').style.height = 'auto';
  await say(v);
}

function updateState(s, recent) {
  if (!s) return;
  $('barValence').style.width = Math.round(((s.valence + 1) / 2) * 100) + '%';
  $('barIntimacy').style.width = Math.round(s.intimacy) + '%';
  $('barCuriosity').style.width = Math.round(s.curiosity) + '%';
  $('barWarmth').style.width = Math.round(s.warmth) + '%';
  $('barEdge').style.width = Math.round(s.edge) + '%';
  $('barStability').style.width = Math.round(s.stability) + '%';
  $('barAutonomy').style.width = Math.round(s.autonomy) + '%';
  $('barResentment').style.width = Math.round(Math.min(100, s.resentment || 0)) + '%';
  if (s.fainted_until && new Date(s.fainted_until) > new Date()) {
    setStatus('昏迷中');
    setDot(false);
  } else if (connected) {
    setStatus('在线');
    setDot(true);
  }
  if (recent && recent.length) {
    $('memories').innerHTML = '';
    recent.slice(0, 5).forEach((m) => {
      const li = document.createElement('li');
      li.textContent = m.text;
      $('memories').appendChild(li);
    });
  }
}

function showSetup(msg) {
  $('serverInput').value = server || DEFAULT_SERVER;
  setErr(msg || (lastError ? '错误：' + lastError : ''));
  $('setup').hidden = false;
}

$('send').onclick = send;
$('input').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
});
$('input').addEventListener('input', (e) => {
  e.target.style.height = 'auto';
  e.target.style.height = Math.min(120, e.target.scrollHeight) + 'px';
});
async function loadDiary() {
  try {
    const r = await fetch(api('/api/diary?limit=3'));
    const d = await r.json();
    const ul = $('diary');
    ul.innerHTML = '';
    if (!(d.diary || []).length) {
      const li = document.createElement('li');
      li.textContent = '她还没有写过日记。';
      ul.appendChild(li);
      return;
    }
    d.diary.forEach((x) => {
      const li = document.createElement('li');
      const day = new Date(x.ts).toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' });
      li.textContent = day + '　' + x.text;
      ul.appendChild(li);
    });
  } catch (e) { /* ignore */ }
}

async function loadMind() {
  try {
    const r = await fetch(api('/api/mind?limit=6'));
    const d = await r.json();
    const ul = $('mind');
    ul.innerHTML = '';
    if (!(d.mind || []).length) {
      const li = document.createElement('li');
      li.textContent = '她还没想过什么。';
      ul.appendChild(li);
      return;
    }
    d.mind.forEach((x) => {
      const li = document.createElement('li');
      const t = new Date(x.ts).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
      li.textContent = '「' + x.text + '」' + '　' + t;
      ul.appendChild(li);
    });
  } catch (e) { /* ignore */ }
}

async function loadReport() {
  try {
    const r = await fetch(api('/api/report?days=7'));
    const d = await r.json();
    const ul = $('report');
    ul.innerHTML = '';
    (d.lines || []).forEach((line) => {
      const li = document.createElement('li');
      li.textContent = line;
      ul.appendChild(li);
    });
  } catch (e) { /* ignore */ }
}

async function loadProviders() {
  try {
    const r = await fetch(api('/api/providers'));
    const d = await r.json();
    const box = $('providers');
    box.innerHTML = '';
    (d.providers || []).forEach((p) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'chip' + (p.active ? ' active' : '') + (p.online ? '' : ' off');
      b.textContent = p.name + (p.online ? '' : '（未配 key）');
      b.onclick = async () => {
        try {
          await fetch(api('/api/providers/switch'), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ key: p.key }),
          });
          await fetch(api('/api/providers/test'), { method: 'POST' }).catch(() => null);
          await loadProviders();
          await ping();
        } catch (e) { /* ignore */ }
      };
      box.appendChild(b);
    });
    const h = await fetch(api('/api/health')).then((r) => r.json()).catch(() => null);
    const err = $('providerErr');
    if (err && h) {
      err.textContent = h.provider_error ? ('通道错误：' + h.provider_error) : '';
    }
  } catch (e) { /* ignore */ }
}

async function loadStory() {
  try {
    const r = await fetch(api('/api/story?limit=8'));
    const d = await r.json();
    const ul = $('story');
    ul.innerHTML = '';
    (d.chapters || []).forEach((c) => {
      const li = document.createElement('li');
      li.textContent = (c.when ? c.when + '　' : '') + c.text;
      ul.appendChild(li);
    });
    if (!(d.chapters || []).length) {
      const li = document.createElement('li');
      li.textContent = '我们的故事还没开始。';
      ul.appendChild(li);
    }
  } catch (e) { /* ignore */ }
}

function renderPulse(d) {
  const s = d.state || {};
  $('barDosage').style.width = Math.min(100, (s.dosage || 0) / 2) + '%';

  const se = s.scar_edge || 0;
  const sw = s.scar_warmth || 0;
  $('scars').textContent = (se || sw)
    ? '永久创伤：尖锐 +' + se.toFixed(1) + ' · 温度 −' + sw.toFixed(1)
    : '永久创伤：无';

  const eff = d.effective || {};
  $('effective').textContent = (eff.edge !== undefined)
    ? '有效性格：尖锐 ' + eff.edge.toFixed(1) + ' · 温度 ' + eff.warmth.toFixed(1)
    : '';

  const acts = d.acts || {};
  const order = ['speak', 'short', 'silence', 'refuse', 'ask_back'];
  const labels = { speak: '说', short: '短句', silence: '沉默', refuse: '拒绝', ask_back: '反问' };
  const total = order.reduce((n, k) => n + (acts[k] || 0), 0) || 1;
  const box = $('acts');
  box.innerHTML = '';
  order.forEach((k) => {
    const v = acts[k] || 0;
    const row = document.createElement('div');
    row.className = 'act-row';
    const label = document.createElement('span');
    label.textContent = labels[k];
    const bar = document.createElement('div');
    bar.className = 'bar';
    const fill = document.createElement('i');
    fill.style.width = Math.round((v / total) * 100) + '%';
    bar.appendChild(fill);
    const num = document.createElement('b');
    num.textContent = v;
    row.append(label, bar, num);
    box.appendChild(row);
  });
}

async function loadPulse() {
  try {
    const d = await fetch(api('/api/state')).then((r) => r.json());
    updateState(d.state, d.recent);
    renderPulse(d);
  } catch (e) { /* ignore */ }
}

function openSheet() {
  $('sheet').hidden = false;
  document.body.style.overflow = 'hidden';
  loadDiary();
  loadMind();
  loadReport();
  loadStory();
  loadProviders();
  loadPulse();
}

function closeSheet() {
  $('sheet').hidden = true;
  document.body.style.overflow = '';
}

$('btnState').onclick = openSheet;
$('btnCloseSheet').onclick = closeSheet;
$('sheet').addEventListener('click', (e) => {
  if (e.target && e.target.id === 'sheet') closeSheet();
});
$('btnServer').onclick = () => { closeSheet(); showSetup(); };
$('btnConnect').onclick = async () => {
  const v = normalize($('serverInput').value);
  if (!v) { setErr('地址不能为空'); return; }
  server = v;
  localStorage.setItem(LS, server);
  $('setup').hidden = true;
  $('chat').innerHTML = '';
  lastId = 0;
  seen.clear();
  setErr('');
  const ok = await ping();
  if (!ok) { showSetup('连不上 ' + server + (lastError ? '：' + lastError : '')); return; }
  await loadHistory();
  const st = await fetch(api('/api/state')).then((r) => r.json()).catch(() => null);
  if (st && st.state) updateState(st.state, st.recent);
};

setInterval(poll, 15000);

// 心跳：断线后自动重连，不再卡在「离线」直到刷新
let lastPingAt = 0;
setInterval(async () => {
  if (document.visibilityState !== 'visible') return;
  if (!connected || Date.now() - lastPingAt > 30000) {
    lastPingAt = Date.now();
    await ping();
  }
}, 10000);

(async function boot() {
  if (!server) { showSetup(); return; }
  const ok = await ping();
  if (ok) {
    await loadHistory();
    const st = await fetch(api('/api/state')).then((r) => r.json()).catch(() => null);
    if (st && st.state) updateState(st.state, st.recent);
  } else {
    showSetup('连不上 ' + server + (lastError ? '：' + lastError : ''));
  }
})();
