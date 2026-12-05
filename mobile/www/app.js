const $ = (id) => document.getElementById(id);
const LS = 'anima.server';
const isCap = !!window.Capacitor;
let server = localStorage.getItem(LS) || (isCap ? '' : location.origin);
let connected = false;
let typingEl = null;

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
    (d.messages || []).forEach((m) => addMsg(m.content, m.role === 'her' ? 'her' : 'me', m.ts));
  } catch (e) { /* ignore */ }
}

async function say(text) {
  showTyping(true);
  try {
    const r = await fetch(api('/api/say'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    });
    const d = await r.json();
    showTyping(false);
    if (!d.ok) { addMsg('（她没接上话）', 'her'); return; }
    (d.messages || []).forEach((t, i) => setTimeout(() => addMsg(t, 'her'), i * 380));
    if (d.state) updateState(d.state);
  } catch (e) {
    showTyping(false);
    connected = false;
    setStatus('离线');
    setDot(false);
    addMsg('（连不上她）', 'her');
  }
}

function addMsg(text, who, ts) {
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
  $('serverInput').value = server || '';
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
$('btnState').onclick = () => { $('sheet').hidden = false; };
$('btnCloseSheet').onclick = () => { $('sheet').hidden = true; };
$('btnServer').onclick = () => { $('sheet').hidden = true; showSetup(); };
$('btnConnect').onclick = async () => {
  const v = normalize($('serverInput').value);
  if (!v) { setErr('地址不能为空'); return; }
  server = v;
  localStorage.setItem(LS, server);
  $('setup').hidden = true;
  $('chat').innerHTML = '';
  setErr('');
  const ok = await ping();
  if (!ok) { showSetup('连不上 ' + server + (lastError ? '：' + lastError : '')); return; }
  await loadHistory();
  const st = await fetch(api('/api/state')).then((r) => r.json()).catch(() => null);
  if (st && st.state) updateState(st.state, st.recent);
};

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
