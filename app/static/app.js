/* lasso — app.js */

const TTL_MS = (window.LASSO?.ttlMinutes ?? 30) * 60 * 1000;

// ── State ────────────────────────────────────────────────────────────────────

let currentMode = 'video';
let fetchedJobId = null;
let fetchedFilename = null;
const _pendingHighlight = new Set(); // job IDs that just finished and need the appear animation

// Session dashboard stored in sessionStorage (cleared on tab close / refresh)
// Structure: [{ job_id, url, mode, title, status, filename, created_at }]
function loadDashboard() {
  try { return JSON.parse(sessionStorage.getItem('lasso_jobs') || '[]'); }
  catch { return []; }
}
function saveDashboard(items) {
  sessionStorage.setItem('lasso_jobs', JSON.stringify(items));
}

// ── DOM refs ─────────────────────────────────────────────────────────────────

const tabs            = document.querySelectorAll('.tab');
const downloadForm    = document.getElementById('download-form');
const clipForm        = document.getElementById('clip-form');
const urlInput        = document.getElementById('url-input');
const clipUrlInput    = document.getElementById('clip-url-input');
const dlBtn           = document.getElementById('dl-btn');
const fetchBtn        = document.getElementById('fetch-btn');
const progressArea    = document.getElementById('progress-area');
const progressBar     = document.getElementById('progress-bar');
const progressBarWrap = document.getElementById('progress-bar-wrap');
const progressPct     = document.getElementById('progress-pct');
const progressSpeed   = document.getElementById('progress-speed');
const progressEta     = document.getElementById('progress-eta');
const progressMsg     = document.getElementById('progress-msg');
const progressSpinner = document.getElementById('progress-spinner');
const clipEditor      = document.getElementById('clip-editor');
const clipPreview     = document.getElementById('clip-preview');
const clipStart       = document.getElementById('clip-start');
const clipEnd         = document.getElementById('clip-end');
const clipBtn         = document.getElementById('clip-btn');
const clipMsg         = document.getElementById('clip-msg');
const dashboard       = document.getElementById('dashboard');
const dashboardList   = document.getElementById('dashboard-list');

// ── Tabs ─────────────────────────────────────────────────────────────────────

tabs.forEach(tab => {
  tab.addEventListener('click', () => {
    tabs.forEach(t => { t.classList.remove('active'); t.setAttribute('aria-selected', 'false'); });
    tab.classList.add('active');
    tab.setAttribute('aria-selected', 'true');
    currentMode = tab.dataset.mode;

    if (currentMode === 'clip') {
      downloadForm.classList.add('hidden');
      clipForm.classList.remove('hidden');
    } else {
      downloadForm.classList.remove('hidden');
      clipForm.classList.add('hidden');
      clipEditor.classList.add('hidden');
    }

    resetProgress();
  });
});

// ── Download form ─────────────────────────────────────────────────────────────

downloadForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const url = urlInput.value.trim();
  if (!url) return;

  dlBtn.disabled = true;
  resetProgress();
  showSpinner();

  try {
    const res = await fetch('/download', {
      method: 'POST',
      body: new URLSearchParams({ url, mode: currentMode }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Request failed');

    urlInput.value = '';
    const { job_id, existing } = data;
    upsertDashboardEntry(job_id, url, currentMode, existing ? 'finished' : 'queued');
    listenProgress(job_id, existing);
  } catch (err) {
    showError(err.message);
    dlBtn.disabled = false;
  }
});

// ── Clip fetch form ───────────────────────────────────────────────────────────

clipForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const url = clipUrlInput.value.trim();
  if (!url) return;

  fetchBtn.disabled = true;
  clipEditor.classList.add('hidden');
  resetProgress();
  showSpinner();

  try {
    const res = await fetch('/fetch', {
      method: 'POST',
      body: new URLSearchParams({ url }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Request failed');

    const { job_id, existing, filename } = data;
    fetchedJobId = job_id;
    upsertDashboardEntry(job_id, url, 'clip', existing ? 'finished' : 'queued');
    listenProgress(job_id, existing, /* isClipFetch */ true, false, filename);
  } catch (err) {
    showError(err.message);
    fetchBtn.disabled = false;
  }
});

// ── Clip & download ───────────────────────────────────────────────────────────

clipBtn.addEventListener('click', async () => {
  const start = clipStart.value.trim();
  const end   = clipEnd.value.trim();
  const ts = /^\d{2}:\d{2}:\d{2}$/;

  if (!ts.test(start) || !ts.test(end)) {
    clipMsg.textContent = 'Times must be in HH:MM:SS format.';
    clipMsg.classList.add('is-error');
    return;
  }
  if (!fetchedJobId) return;

  clipBtn.disabled = true;
  clipMsg.textContent = 'Clipping…';
  clipMsg.classList.remove('is-error');

  try {
    const res = await fetch('/clip', {
      method: 'POST',
      body: new URLSearchParams({ job_id: fetchedJobId, start, end }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Clip failed');

    const { job_id } = data;
    upsertDashboardEntry(job_id, clipUrlInput.value.trim(), 'clip', 'queued', `clip ${start}–${end}`);
    listenProgress(job_id, false, false, /* isClip */ true);
  } catch (err) {
    clipMsg.textContent = err.message;
    clipMsg.classList.add('is-error');
    clipBtn.disabled = false;
  }
});

// ── SSE progress ──────────────────────────────────────────────────────────────

function listenProgress(jobId, alreadyFinished, isClipFetch = false, isClip = false, existingFilename = null) {
  if (alreadyFinished) {
    updateDashboardStatus(jobId, 'finished');
    hideProgress();
    if (isClipFetch && existingFilename) {
      fetchedFilename = existingFilename;
      clipPreview.src = `/media/${jobId}/${encodeURIComponent(existingFilename)}`;
      clipEditor.classList.remove('hidden');
      clipMsg.textContent = '';
      fetchBtn.disabled = false;
    } else {
      dlBtn.disabled = false;
    }
    return;
  }

  const es = new EventSource(`/progress/${jobId}`);

  es.onmessage = (e) => {
    const ev = JSON.parse(e.data);

    if (ev.status === 'heartbeat') return;

    if (ev.status === 'queued') {
      setProgressMsg('queued…');
    } else if (ev.status === 'downloading') {
      hideSpinner();
      setProgressBar(ev.percent ?? 0);
      progressPct.textContent   = `${ev.percent ?? 0}%`;
      progressSpeed.textContent = ev.speed ?? '';
      progressEta.textContent   = ev.eta ? `eta ${ev.eta}` : '';
    } else if (ev.status === 'processing') {
      hideSpinner();
      setProgressBar(100);
      setProgressMsg(ev.message ?? 'processing…');
    } else if (ev.status === 'finished') {
      es.close();
      updateDashboardStatus(jobId, 'finished', ev.filename, ev.title);
      hideProgress();

      if (isClipFetch) {
        fetchedFilename = ev.filename;
        clipPreview.src = `/media/${jobId}/${encodeURIComponent(ev.filename)}`;
        clipEditor.classList.remove('hidden');
        clipMsg.textContent = '';
        fetchBtn.disabled = false;
      } else {
        dlBtn.disabled = false;
        if (isClip) {
          clipStart.value = '';
          clipEnd.value = '';
        }
        clipBtn.disabled = false;
      }
    } else if (ev.status === 'error') {
      es.close();
      updateDashboardStatus(jobId, 'error');
      showError(ev.message ?? 'Download failed.');
      dlBtn.disabled = false;
      fetchBtn.disabled = false;
      clipBtn.disabled = false;
    }
  };

  es.onerror = () => {
    es.close();
  };
}

// ── Progress helpers ──────────────────────────────────────────────────────────

function showSpinner() {
  progressArea.classList.remove('hidden');
  progressSpinner.classList.remove('hidden');
  progressBarWrap.classList.add('hidden');
  progressPct.textContent = '';
  progressSpeed.textContent = '';
  progressEta.textContent = '';
  progressMsg.textContent = '';
  progressMsg.classList.remove('is-error');
}

function hideSpinner() {
  progressSpinner.classList.add('hidden');
  progressBarWrap.classList.remove('hidden');
}

function hideProgress() {
  progressArea.classList.add('hidden');
}

function resetProgress() {
  hideProgress();
  progressMsg.classList.remove('is-error');
}

function setProgressBar(pct) {
  progressBar.style.width = `${Math.min(100, pct)}%`;
}

function setProgressMsg(msg) {
  progressMsg.textContent = msg;
  progressMsg.classList.remove('is-error');
}

function showError(msg) {
  progressArea.classList.remove('hidden');
  hideSpinner();
  progressBarWrap.classList.add('hidden');
  progressMsg.textContent = msg;
  progressMsg.classList.add('is-error');
}

// ── Dashboard ─────────────────────────────────────────────────────────────────

// Add or replace an entry. Checks by job_id first, then by url+mode to catch
// retried jobs (new job_id for same URL after an error).
function upsertDashboardEntry(jobId, url, mode, status, customTitle) {
  const items = loadDashboard();

  if (items.find(i => i.job_id === jobId)) {
    renderDashboard();
    return;
  }

  // Same URL+mode already tracked (e.g. retry after error) — replace it
  const existingIdx = items.findIndex(i => i.url === url && i.mode === mode);
  const entry = {
    job_id: jobId,
    url,
    title: customTitle || url,
    mode,
    status,
    filename: null,
    created_at: Date.now(),
  };

  if (existingIdx !== -1) {
    items.splice(existingIdx, 1);
  }
  items.unshift(entry);
  saveDashboard(items);
  renderDashboard();
}

function updateDashboardStatus(jobId, status, filename, title) {
  const items = loadDashboard();
  const item = items.find(i => i.job_id === jobId);
  if (item) {
    item.status = status;
    if (filename) item.filename = filename;
    if (title) item.title = title;
    saveDashboard(items);
  }
  if (status === 'finished') _pendingHighlight.add(jobId);
  renderDashboard();
}

function renderDashboard() {
  const items = loadDashboard();
  if (!items.length) {
    dashboard.classList.add('hidden');
    return;
  }
  dashboard.classList.remove('hidden');
  dashboardList.replaceChildren();

  items.forEach(item => {
    const now = Date.now();
    const age = now - item.created_at;
    const expired = age > TTL_MS;
    const remainingMs = Math.max(0, TTL_MS - age);

    const li = document.createElement('li');
    li.className = 'dl-item';
    li.dataset.jobId = item.job_id;

    const title = document.createElement('span');
    title.className = 'dl-item-title';
    title.title = item.title;
    title.textContent = item.title || item.url;

    const modeTag = document.createElement('span');
    modeTag.className = 'dl-item-mode';
    modeTag.textContent = item.mode;

    const badge = document.createElement('span');
    const s = expired ? 'expired' : item.status;
    badge.className = `badge badge-${s}`;
    badge.textContent = s;

    li.appendChild(title);
    li.appendChild(modeTag);
    li.appendChild(badge);

    if (item.status === 'finished' && !expired && item.filename) {
      const btn = document.createElement('a');
      btn.className = 'dl-item-btn';
      btn.href = `/file/${item.job_id}`;
      btn.textContent = 'download';
      li.appendChild(btn);

      const ttl = document.createElement('span');
      ttl.className = 'dl-item-ttl';
      ttl.textContent = `${fmtRemaining(remainingMs)} left`;
      li.appendChild(ttl);
    }

    if (_pendingHighlight.has(item.job_id)) {
      li.classList.add('is-new');
      li.addEventListener('animationend', () => {
        li.classList.remove('is-new');
        _pendingHighlight.delete(item.job_id);
      }, { once: true });
    }

    dashboardList.appendChild(li);
  });
}

function fmtRemaining(ms) {
  const m = Math.floor(ms / 60000);
  const s = Math.floor((ms % 60000) / 1000);
  return m > 0 ? `${m}m` : `${s}s`;
}

// Refresh TTL countdowns every 30s
setInterval(() => {
  if (!document.hidden) renderDashboard();
}, 30_000);

// ── Init ──────────────────────────────────────────────────────────────────────

renderDashboard();
