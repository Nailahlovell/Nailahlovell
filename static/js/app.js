/* News Trader Dashboard — client-side JS */

// ── Section navigation ──────────────────────────────────────────────────────

const navItems  = document.querySelectorAll('.nav-item');
const sections  = document.querySelectorAll('.section');

function showSection(id) {
  sections.forEach(s => s.classList.toggle('active', s.id === id));
  navItems.forEach(n => n.classList.toggle('active', n.dataset.section === id));
  document.querySelector('.page-title').textContent =
    id.charAt(0).toUpperCase() + id.slice(1);
}

navItems.forEach(item => {
  item.addEventListener('click', e => {
    e.preventDefault();
    showSection(item.dataset.section);
    if (item.dataset.section === 'levels') loadLevels();
  });
});

// ── Clock ───────────────────────────────────────────────────────────────────

function updateClock() {
  const el = document.getElementById('clock');
  if (el) el.textContent = new Date().toUTCString().replace(' GMT', ' UTC');
}
updateClock();
setInterval(updateClock, 1000);

// ── Mobile sidebar toggle ────────────────────────────────────────────────────

const menuToggle = document.getElementById('menuToggle');
const sidebar    = document.querySelector('.sidebar');
if (menuToggle) {
  menuToggle.addEventListener('click', () => sidebar.classList.toggle('open'));
  document.addEventListener('click', e => {
    if (sidebar.classList.contains('open') &&
        !sidebar.contains(e.target) && e.target !== menuToggle) {
      sidebar.classList.remove('open');
    }
  });
}

// ── Toast ────────────────────────────────────────────────────────────────────

function showToast(msg, type = '') {
  let container = document.querySelector('.toast-container');
  if (!container) {
    container = document.createElement('div');
    container.className = 'toast-container';
    document.body.appendChild(container);
  }
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.textContent = msg;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 4000);
}

// ── Stats refresh ────────────────────────────────────────────────────────────

async function refreshStats() {
  try {
    const res = await fetch('/api/stats');
    if (!res.ok) return;
    const s = await res.json();
    document.getElementById('statTotal').textContent   = s.total;
    document.getElementById('statWins').textContent    = s.wins;
    document.getElementById('statLosses').textContent  = s.losses;
    document.getElementById('statOpen').textContent    = s.open;
    document.getElementById('statWinRate').textContent = s.win_rate + '%';
    document.getElementById('statAvgRR').textContent   = s.avg_rr + 'R';
    document.getElementById('statToday').textContent   = s.today_count;
  } catch (e) { console.warn('Stats refresh error', e); }
}

// ── News events refresh ───────────────────────────────────────────────────────

function buildNewsRow(ev) {
  const impactBadge = ev.impact === 'High'
    ? '<span class="impact-badge high">🔴 High</span>'
    : '<span class="impact-badge medium">🟠 Medium</span>';

  let instruments = '';
  if (ev.currency === 'AUD') {
    instruments = '<span class="mini-badge">AUD/USD</span><span class="mini-badge">M6A</span>';
  } else if (ev.currency === 'USD') {
    instruments = '<span class="mini-badge">AUD/USD</span><span class="mini-badge">M6A</span><span class="mini-badge">MYM</span>';
  }

  return `<tr>
    <td class="mono">${ev.event_time}</td>
    <td><span class="currency-badge">${ev.currency}</span></td>
    <td>${ev.event_name}</td>
    <td>${impactBadge}</td>
    <td class="instruments-cell">${instruments}</td>
  </tr>`;
}

async function refreshNews() {
  try {
    const res = await fetch('/api/events');
    if (!res.ok) return;
    const events = await res.json();
    const tbody = document.querySelector('#newsTable tbody');
    if (!tbody) return;
    if (events.length === 0) {
      tbody.innerHTML = '<tr><td colspan="5" class="empty-row">No events fetched yet.</td></tr>';
      return;
    }
    tbody.innerHTML = events.map(buildNewsRow).join('');
  } catch (e) { console.warn('News refresh error', e); }
}

// ── Refresh news button ───────────────────────────────────────────────────────

const refreshNewsBtn = document.getElementById('refreshNewsBtn');
if (refreshNewsBtn) {
  refreshNewsBtn.addEventListener('click', async () => {
    refreshNewsBtn.disabled = true;
    refreshNewsBtn.textContent = '↻ Fetching…';
    try {
      const res = await fetch('/api/refresh-news', { method: 'POST' });
      const data = await res.json();
      showToast(`✓ Fetched ${data.fetched} events`, 'success');
      await refreshNews();
    } catch (e) {
      showToast('Failed to fetch news', 'error');
    } finally {
      refreshNewsBtn.disabled = false;
      refreshNewsBtn.textContent = '↻ Fetch News';
    }
  });
}

// ── Signals table refresh ─────────────────────────────────────────────────────

function buildSignalRow(s) {
  const date = s.fired_at ? s.fired_at.slice(0, 16) : '—';

  const dirBadge = s.direction === 'long'
    ? '<span class="dir-badge long">▲ Long</span>'
    : '<span class="dir-badge short">▼ Short</span>';

  const strat = s.candle_type === 1
    ? '<span class="strat-badge">1 IB</span>'
    : '<span class="strat-badge">3 OB</span>';

  const closeArrow = s.candle_close_dir === 'bullish'
    ? '<span class="close-dir bullish">↑</span>'
    : '<span class="close-dir bearish">↓</span>';

  let outcomeBadge = '<span class="outcome-badge open">⏳ Open</span>';
  if (s.outcome === 'win')  outcomeBadge = '<span class="outcome-badge win">✓ Win</span>';
  if (s.outcome === 'loss') outcomeBadge = '<span class="outcome-badge loss">✗ Loss</span>';

  let pnl = '—';
  if (s.outcome_pnl_r != null) {
    const cls = s.outcome_pnl_r >= 0 ? 'positive' : 'negative';
    const sign = s.outcome_pnl_r >= 0 ? '+' : '';
    pnl = `<span class="${cls}">${sign}${s.outcome_pnl_r.toFixed(2)}R</span>`;
  }

  const fmt = n => Number(n).toFixed(5);

  return `<tr class="signal-row"
    data-outcome="${s.outcome || 'open'}"
    data-instrument="${s.instrument}">
    <td class="mono">#${s.id}</td>
    <td class="mono small">${date}</td>
    <td>
      <div>${s.event_name}</div>
      <div class="sub-text">${s.currency || ''} · ${s.impact}</div>
    </td>
    <td><span class="mini-badge">${s.instrument}</span></td>
    <td>${dirBadge}</td>
    <td class="mono">${fmt(s.entry)}</td>
    <td class="mono">${fmt(s.stop)}</td>
    <td class="mono">${fmt(s.target)}</td>
    <td class="mono rr">${s.rr}R</td>
    <td>${strat} ${closeArrow}</td>
    <td>${outcomeBadge}</td>
    <td class="mono">${pnl}</td>
  </tr>`;
}

async function refreshSignals() {
  try {
    const res = await fetch('/api/signals?limit=200');
    if (!res.ok) return;
    const signals = await res.json();
    const tbody = document.getElementById('signalsTbody');
    if (!tbody) return;
    if (signals.length === 0) {
      tbody.innerHTML = '<tr><td colspan="12" class="empty-row">No signals fired yet.</td></tr>';
      return;
    }
    tbody.innerHTML = signals.map(buildSignalRow).join('');
    applyFilters();
  } catch (e) { console.warn('Signals refresh error', e); }
}

// ── Signal filters ─────────────────────────────────────────────────────────

function applyFilters() {
  const outcome = document.getElementById('outcomeFilter')?.value || '';
  const inst    = document.getElementById('instFilter')?.value    || '';
  const rows    = document.querySelectorAll('#signalsTbody .signal-row');

  rows.forEach(row => {
    const matchOutcome = !outcome || row.dataset.outcome === outcome;
    const matchInst    = !inst    || row.dataset.instrument === inst;
    row.style.display  = (matchOutcome && matchInst) ? '' : 'none';
  });
}

document.getElementById('outcomeFilter')?.addEventListener('change', applyFilters);
document.getElementById('instFilter')?.addEventListener('change', applyFilters);

// ── News Levels ────────────────────────────────────────────────────────────

async function loadLevels() {
  try {
    const [levRes, evRes] = await Promise.all([
      fetch('/api/levels'),
      fetch('/api/events'),
    ]);
    if (!levRes.ok) return;
    const levels = await levRes.json();
    const events = await evRes.json();

    // Build event id → name map
    const evMap = {};
    events.forEach(e => { evMap[e.id] = e.event_name; });

    const tbody = document.getElementById('levelsTbody');
    if (!tbody) return;

    if (levels.length === 0) {
      tbody.innerHTML = '<tr><td colspan="8" class="empty-row">No levels captured yet today.</td></tr>';
      return;
    }

    const fmt = (n, d = 5) => n != null ? Number(n).toFixed(d) : '—';

    tbody.innerHTML = levels.map(l => `
      <tr>
        <td>${evMap[l.event_id] || 'Event #' + l.event_id}</td>
        <td><span class="mini-badge">${l.instrument}</span></td>
        <td class="mono small">${l.ticker}</td>
        <td class="mono small">${l.candle_time ? l.candle_time.slice(0, 16) : '—'}</td>
        <td class="mono">${fmt(l.candle_open)}</td>
        <td class="mono positive">${fmt(l.news_high)}</td>
        <td class="mono negative">${fmt(l.news_low)}</td>
        <td class="mono">${fmt(l.candle_close)}</td>
      </tr>
    `).join('');
  } catch (e) { console.warn('Levels load error', e); }
}

// ── Global refresh button ─────────────────────────────────────────────────

const refreshBtn = document.getElementById('refreshBtn');
if (refreshBtn) {
  refreshBtn.addEventListener('click', async () => {
    refreshBtn.style.opacity = '0.4';
    await Promise.all([refreshStats(), refreshNews(), refreshSignals()]);
    if (document.getElementById('levels').classList.contains('active')) loadLevels();
    refreshBtn.style.opacity = '1';
    showToast('Dashboard refreshed', 'success');
  });
}

// ── Session Log ───────────────────────────────────────────────────────────

async function loadSessions() {
  try {
    const res = await fetch('/api/sessions');
    if (!res.ok) return;
    const sessions = await res.json();

    const tbody = document.getElementById('sessionsTbody');
    if (!tbody) return;

    if (sessions.length === 0) {
      tbody.innerHTML = '<tr><td colspan="12" class="empty-row">No monitor sessions recorded yet.</td></tr>';
      return;
    }

    const fmt = (n, d = 5) => n != null ? Number(n).toFixed(d) : '—';

    function statusBadge(s) {
      if (s.status === 'active')        return '<span class="outcome-badge open">🟡 Active</span>';
      if (s.status === 'signal_fired')  return '<span class="outcome-badge win">⚡ Signal</span>';
      if (s.status === 'expired')       return '<span class="outcome-badge loss">🔕 Expired</span>';
      return `<span class="strat-badge">${s.status}</span>`;
    }

    tbody.innerHTML = sessions.map(s => `
      <tr>
        <td class="mono">#${s.id}</td>
        <td class="mono small">${s.event_date || '—'}</td>
        <td>${s.event_name}</td>
        <td><span class="currency-badge">${s.currency}</span></td>
        <td>
          ${s.impact === 'High'
            ? '<span class="impact-badge high">🔴 High</span>'
            : '<span class="impact-badge medium">🟠 Medium</span>'}
        </td>
        <td><span class="mini-badge">${s.instrument}</span></td>
        <td class="mono positive">${fmt(s.news_high)}</td>
        <td class="mono negative">${fmt(s.news_low)}</td>
        <td class="mono small">${s.monitor_start ? s.monitor_start.slice(0,16) : '—'}</td>
        <td class="mono small">2h window</td>
        <td>${statusBadge(s)}</td>
        <td class="small" style="color:var(--text2)">${s.expiry_note || ''}</td>
      </tr>
    `).join('');
  } catch (e) { console.warn('Sessions load error', e); }
}

// Update nav to trigger sessions load
navItems.forEach(item => {
  if (item.dataset.section === 'sessions') {
    item.addEventListener('click', () => loadSessions());
  }
});

// ── Auto refresh every 60 seconds ─────────────────────────────────────────

setInterval(() => {
  refreshStats();
  refreshSignals();
  if (document.getElementById('news').classList.contains('active'))     refreshNews();
  if (document.getElementById('levels').classList.contains('active'))   loadLevels();
  if (document.getElementById('sessions').classList.contains('active')) loadSessions();
}, 60_000);

// ── Initial load ───────────────────────────────────────────────────────────

refreshStats();
