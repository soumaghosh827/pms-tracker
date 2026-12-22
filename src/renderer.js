'use strict';

/* ================================================================
   PMS Extractor renderer
   state -> small render functions -> DOM. No framework, no build step.
   ================================================================ */

const ROW_H = 34;
const HEAD_H = 36;
const GUTTER_W = 56;
const OVERSCAN = 10;

const isMac = api.platform === 'darwin';
const MOD = isMac ? '⌘' : 'Ctrl';

const state = {
  docs: [],        // { id, path, name, status, result, error, activeSheet, query, password, startedAt, duration }
  activeId: null,
  env: null,       // { ok, reason?, python?, install? }
  dragDepth: 0,
};
let nextId = 1;
let running = false;
const view = { table: null };

/* ---------- tiny helpers ---------- */

const $ = (sel, el = document) => el.querySelector(sel);

function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2).toLowerCase(), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

// Static, trusted SVG paths only (never user content).
const ICONS = {
  plus: '<path d="M8 3v10M3 8h10"/>',
  x: '<path d="M4 4l8 8M12 4l-8 8"/>',
  check: '<path d="M3.5 8.5l3 3 6-7"/>',
  alert: '<circle cx="8" cy="8" r="6"/><path d="M8 5v3.5M8 10.9h.01"/>',
  download: '<path d="M8 2.5v8M4.5 7.5L8 11l3.5-3.5M3 13.5h10"/>',
  upload: '<path d="M8 11V3M4.5 6.5L8 3l3.5 3.5M3 13h10"/>',
  search: '<circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5L14 14"/>',
  lock: '<rect x="3.5" y="7" width="9" height="6.5" rx="1.5"/><path d="M5.5 7V5a2.5 2.5 0 015 0v2"/>',
  table: '<rect x="2.5" y="3" width="11" height="10" rx="1.5"/><path d="M2.5 6.5h11M6.5 6.5V13"/>',
};
function icon(name, size = 16) {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 16 16');
  s.setAttribute('width', size);
  s.setAttribute('height', size);
  s.setAttribute('class', 'icon');
  s.setAttribute('aria-hidden', 'true');
  s.innerHTML = ICONS[name];
  return s;
}

const baseName = (p) => p.split(/[\\/]/).pop();
const stem = (n) => n.replace(/\.pdf$/i, '');
const plural = (n, word) => `${n.toLocaleString('en-US')} ${word}${n === 1 ? '' : 's'}`;
const totalRows = (d) => d.result.sheets.reduce((a, s) => a + s.rows.length, 0);
const activeDoc = () => state.docs.find((d) => d.id === state.activeId) || null;
const elapsed = (d) => `${Math.floor((Date.now() - d.startedAt) / 1000)}s`;
const kbd = (t) => h('span', { class: 'kbd' }, t);

function debounce(fn, ms) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

/* ---------- toasts ---------- */

function toast(text, { kind = 'info', action } = {}) {
  const close = () => { el.classList.add('out'); setTimeout(() => el.remove(), 200); };
  const el = h('div', { class: `toast ${kind}` },
    icon(kind === 'error' ? 'alert' : 'check', 14),
    h('span', {}, text),
    action ? h('button', { class: 'toast-action', onclick: () => { action.run(); close(); } }, action.label) : null);
  $('#toasts').append(el);
  setTimeout(close, action ? 6500 : 3800);
}

/* ================================================================
   Table: fixed-height rows, windowed rendering, client-side filter
   ================================================================ */

const NF = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 6 });

function format(v, m) {
  if (v === null || v === undefined || v === '') return '';
  if (typeof v === 'number') return m.hasDec ? NF.format(v) : String(v);
  return String(v);
}

function analyze(sheet) {
  if (sheet._meta) return sheet._meta;
  const { columns, rows } = sheet;
  sheet._meta = columns.map((name, c) => {
    let numeric = 0, nonNull = 0, hasDec = false, maxLen = 0;
    for (let i = 0; i < rows.length; i++) {
      const v = rows[i][c];
      if (v === null || v === undefined || v === '') continue;
      nonNull++;
      if (typeof v === 'number') {
        numeric++;
        if (!Number.isInteger(v)) hasDec = true;
      }
      if (i < 400) maxLen = Math.max(maxLen, String(v).length + (typeof v === 'number' ? 2 : 0));
    }
    const isNum = nonNull > 0 && numeric / nonNull > 0.8;
    const width = Math.round(Math.min(340, Math.max(84, name.length * 7.6 + 30, maxLen * 7.4 + 30)));
    return { name, isNum, hasDec: isNum && hasDec, width };
  });
  return sheet._meta;
}

function haystack(sheet, meta) {
  if (!sheet._hay) {
    sheet._hay = sheet.rows.map((r) => {
      const parts = [];
      for (let c = 0; c < meta.length; c++) {
        const v = r[c];
        if (v === null || v === undefined || v === '') continue;
        parts.push(format(v, meta[c]));
        if (typeof v === 'number') parts.push(String(v)); // so "913727.81" also matches
      }
      return parts.join('\u0001').toLowerCase();
    });
  }
  return sheet._hay;
}

function createTable(container, sheet, { query = '', onCount }) {
  const meta = analyze(sheet);
  const totalW = GUTTER_W + meta.reduce((a, m) => a + m.width, 0);
  const sized = (el, w) => { el.style.width = `${w}px`; return el; };

  const head = h('div', { class: 'grid-head' });
  head.style.width = `${totalW}px`;
  head.append(sized(h('div', { class: 'th gutter' }, '#'), GUTTER_W));
  for (const m of meta) {
    head.append(sized(h('div', { class: `th${m.isNum ? ' num' : ''}`, title: m.name }, m.name), m.width));
  }

  const body = h('div', { class: 'grid-body' });
  body.style.width = `${totalW}px`;
  const scroller = h('div', { class: 'grid-scroll', tabindex: '0', role: 'table', 'aria-label': 'Extracted transactions' }, head, body);
  const empty = h('div', { class: 'grid-empty' }, h('span', {}));
  container.append(scroller, empty);

  let idx = null;      // null = all rows, else array of matching row indexes
  let count = sheet.rows.length;
  let selected = -1;
  let lf = -1, ll = -1;

  function rowEl(i) {
    const ri = idx ? idx[i] : i;
    const r = sheet.rows[ri];
    const el = h('div', { class: `tr${ri === selected ? ' sel' : ''}`, 'data-ri': String(ri) });
    el.style.transform = `translateY(${i * ROW_H}px)`;
    el.style.width = `${totalW}px`;
    el.append(sized(h('div', { class: 'td gutter' }, String(ri + 1)), GUTTER_W));
    for (let c = 0; c < meta.length; c++) {
      const m = meta[c];
      const text = format(r[c], m);
      const td = sized(h('div', { class: `td${m.isNum ? ' num' : ''}` }, text), m.width);
      if (text.length * 7.2 > m.width - 28) td.title = text;
      el.append(td);
    }
    return el;
  }

  function paint() {
    const top = scroller.scrollTop;
    const vh = scroller.clientHeight;
    const first = Math.max(0, Math.floor(top / ROW_H) - OVERSCAN);
    const last = Math.min(count, Math.ceil((top + vh) / ROW_H) + OVERSCAN);
    if (first === lf && last === ll) return;
    lf = first; ll = last;
    const frag = document.createDocumentFragment();
    for (let i = first; i < last; i++) frag.append(rowEl(i));
    body.replaceChildren(frag);
  }

  function setQuery(raw) {
    const q = raw.trim().toLowerCase();
    if (!q) {
      idx = null;
    } else {
      const hay = haystack(sheet, meta);
      const terms = q.split(/\s+/);
      idx = [];
      for (let i = 0; i < hay.length; i++) {
        const t = hay[i];
        if (terms.every((x) => t.includes(x))) idx.push(i);
      }
    }
    count = idx ? idx.length : sheet.rows.length;
    body.style.height = `${count * ROW_H}px`;
    scroller.scrollTop = 0;
    lf = ll = -1;
    paint();
    empty.classList.toggle('on', count === 0);
    empty.firstChild.textContent = count === 0
      ? (q ? `No rows match “${raw.trim()}”` : 'This sheet has no rows')
      : '';
    if (onCount) onCount(count, sheet.rows.length);
  }

  let raf = 0;
  scroller.addEventListener('scroll', () => {
    if (raf) return;
    raf = requestAnimationFrame(() => { raf = 0; paint(); });
  }, { passive: true });
  const ro = new ResizeObserver(paint);
  ro.observe(scroller);

  body.addEventListener('click', (e) => {
    const tr = e.target.closest('.tr');
    if (!tr) return;
    const ri = Number(tr.dataset.ri);
    selected = selected === ri ? -1 : ri;
    lf = ll = -1;
    paint();
  });

  setQuery(query);
  return { setQuery, destroy: () => { ro.disconnect(); cancelAnimationFrame(raf); } };
}

/* ================================================================
   Sidebar
   ================================================================ */

function statusIcon(d) {
  switch (d.status) {
    case 'running': return h('span', { class: 'spinner' });
    case 'done': return icon('check');
    case 'error': return icon('alert');
    case 'password': return icon('lock');
    default: return h('span', { class: 'dot' });
  }
}

function subText(d) {
  switch (d.status) {
    case 'queued': return 'Waiting';
    case 'running': return `Extracting, ${elapsed(d)}`;
    case 'done': return plural(totalRows(d), 'row');
    case 'password': return 'Password needed';
    default: return 'Could not extract';
  }
}

function docItem(d) {
  const select = () => selectDoc(d.id);
  return h('div', {
    class: `doc${d.id === state.activeId ? ' active' : ''}`,
    'data-id': d.id, role: 'button', tabindex: '0', title: d.path,
    onclick: select,
    onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(); } },
  },
    h('span', { class: `doc-status ${d.status}` }, statusIcon(d)),
    h('span', { class: 'doc-text' },
      h('span', { class: 'doc-name' }, d.name),
      h('span', { class: 'doc-sub' }, subText(d))),
    h('button', {
      class: 'icon-btn doc-remove', title: 'Remove', 'aria-label': `Remove ${d.name}`,
      onclick: (e) => { e.stopPropagation(); removeDoc(d.id); },
    }, icon('x', 13)));
}

function renderSidebar() {
  const sb = $('#sidebar');
  const env = state.env;
  const py = env && env.python ? env.python.replace(/^Python\s*/i, '') : '';
  sb.replaceChildren(
    h('div', { class: 'sb-drag' }),
    h('div', { class: 'brand' },
      h('span', { class: 'brand-mark' }, icon('table', 12)),
      h('span', { class: 'brand-name' }, 'PMS Extractor')),
    h('button', { class: 'btn full sb-add', onclick: pickFiles },
      icon('plus', 14), 'Add PDFs', kbd(`${MOD}${isMac ? '' : '+'}O`)),
    h('div', { class: 'sb-label' }, h('span', {}, 'Documents'), state.docs.length ? h('span', {}, state.docs.length) : null),
    h('div', { class: 'sb-list' },
      state.docs.length ? state.docs.map(docItem) : h('div', { class: 'sb-none' }, 'Nothing added yet')),
    h('div', { class: 'sb-foot' },
      h('span', { class: `pip ${env ? (env.ok ? 'ok' : 'bad') : ''}` }),
      h('span', {}, !env ? 'Checking Python' : env.ok ? `Python ${py}` : 'Python setup needed')));
}

/* ================================================================
   Main pane
   ================================================================ */

function disposeTable() {
  if (view.table) { view.table.destroy(); view.table = null; }
}

function renderMain() {
  disposeTable();
  const main = $('#main');
  const d = activeDoc();
  const body = h('div', { class: 'body' });
  main.replaceChildren(topbar(d));
  if (state.env && !state.env.ok) main.append(envBanner());
  main.append(body);

  if (!d) body.append(emptyState());
  else if (d.status === 'done') mountResult(body, d);
  else if (d.status === 'queued' || d.status === 'running') body.append(progressState(d));
  else if (d.status === 'password') body.append(passwordState(d));
  else body.append(errorState(d));
}

function topbar(d) {
  const left = h('div', { class: 'tb-left' });
  const right = h('div', { class: 'tb-right' });
  if (!d) {
    left.append(h('div', { class: 'tb-title' }, 'Transactions'));
  } else {
    left.append(h('div', { class: 'tb-title', title: d.path }, d.name));
    if (d.status === 'done') {
      left.append(h('div', { class: 'tb-sub' },
        `${plural(totalRows(d), 'row')} from ${plural(d.result.sheets.length, 'sheet')}`));
      right.append(searchBox(d), h('button', {
        class: 'btn primary', onclick: () => download(d),
        title: d.result.sheets.length > 1 ? `Includes all ${d.result.sheets.length} sheets` : 'Download transactions.xlsx',
      }, icon('download', 14), 'Download Excel', kbd(`${MOD}${isMac ? '' : '+'}S`)));
    }
  }
  return h('header', { class: 'topbar' }, left, right);
}

function searchBox(d) {
  const input = h('input', {
    class: 'search-input', type: 'text', placeholder: 'Filter rows', spellcheck: 'false',
    autocomplete: 'off', 'aria-label': 'Filter rows', value: d.query || '',
  });
  const apply = debounce(() => { d.query = input.value; if (view.table) view.table.setQuery(d.query); }, 90);
  input.addEventListener('input', apply);
  return h('div', { class: 'search' }, icon('search', 14), input, kbd('/'));
}

function mountResult(body, d) {
  const sheets = d.result.sheets;
  const sheet = sheets[Math.min(d.activeSheet, sheets.length - 1)];
  if (sheets.length > 1) body.append(sheetTabs(d));
  const wrap = h('div', { class: 'table-wrap' });
  const status = h('div', { class: 'statusbar' });
  body.append(wrap, status);

  const cols = sheet.columns.length;
  const onCount = (shown, total) => {
    status.replaceChildren(
      shown === total
        ? h('span', { class: 'gap' }, h('span', {}, plural(total, 'row')), h('span', {}, plural(cols, 'column')))
        : h('span', {}, `${shown.toLocaleString('en-US')} of ${plural(total, 'row')} match`),
      h('span', { class: 'faint' }, 'Click a row to highlight it'));
  };
  view.table = createTable(wrap, sheet, { query: d.query || '', onCount });
}

function sheetTabs(d) {
  return h('div', { class: 'tabs', role: 'tablist' },
    d.result.sheets.map((s, i) => h('button', {
      class: `tab${i === d.activeSheet ? ' active' : ''}`, role: 'tab',
      'aria-selected': String(i === d.activeSheet),
      onclick: () => { d.activeSheet = i; renderMain(); },
    }, s.name, h('span', { class: 'tab-count' }, s.rows.length.toLocaleString('en-US')))));
}

/* ---------- states ---------- */

function emptyState() {
  return h('div', { class: 'center' },
    h('div', { class: 'stack' },
      h('div', { class: 'tile' }, icon('upload', 20)),
      h('h1', {}, 'Drop PDFs to extract transactions'),
      h('p', {}, 'Add one or more statements. You can review the table here, then download it as Excel.'),
      h('div', { class: 'actions' },
        h('button', { class: 'btn primary lg', onclick: pickFiles }, 'Choose PDFs'),
        kbd(`${MOD}${isMac ? '' : '+'}O`)),
      h('div', { class: 'reassure' }, icon('lock', 13), 'Files are processed on this computer and never uploaded.')));
}

function progressState(d) {
  const queued = d.status === 'queued';
  return h('div', { class: 'center' },
    h('div', { class: 'stack' },
      h('div', { class: 'tile' }, h('span', { class: 'spinner lg' })),
      h('h2', {}, queued ? 'Waiting for the previous file' : 'Extracting transactions'),
      h('p', { class: 'file' }, d.name),
      queued ? null : h('p', { class: 'js-elapsed' }, `Reading tables across pages, ${elapsed(d)}`),
      h('div', { class: 'actions' },
        h('button', { class: 'btn', onclick: () => removeDoc(d.id) }, 'Cancel'))));
}

function passwordState(d) {
  const wrong = d.error && d.error.code === 'password-incorrect';
  const input = h('input', {
    class: 'field', type: 'password', placeholder: 'PDF password', autocomplete: 'off', 'aria-label': 'PDF password',
  });
  const go = () => {
    if (!input.value) { input.focus(); return; }
    d.password = input.value;
    d.error = null;
    d.status = 'queued';
    renderSidebar(); renderMain(); pump();
  };
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
  setTimeout(() => input.focus(), 0);
  return h('div', { class: 'center' },
    h('div', { class: 'stack' },
      h('div', { class: 'tile amber' }, icon('lock', 20)),
      h('h2', {}, 'This PDF is password protected'),
      h('p', { class: 'file' }, d.name),
      wrong
        ? h('p', { class: 'err' }, 'That password didn’t work. Check it and try again.')
        : h('p', {}, 'Enter the password to unlock it. It’s only used for this extraction.'),
      input,
      h('div', { class: 'actions' },
        h('button', { class: 'btn primary lg', onclick: go }, 'Unlock and extract'),
        h('button', { class: 'btn ghost lg', onclick: () => removeDoc(d.id) }, 'Remove'))));
}

const ERROR_COPY = {
  'no-tables': ['No transaction tables found', 'The PDF may be a scan with no text layer, or use a layout the extractor doesn’t recognise yet.'],
  'python-missing': ['Python isn’t available', 'Install Python 3, then choose Re-check in the banner above.'],
  'not-found': ['That file can’t be found', 'It may have been moved or deleted. Remove it and add it again.'],
  crash: ['The extractor stopped unexpectedly', 'Try again. If it keeps happening, open Details and share them.'],
};

function errorState(d) {
  const e = d.error || {};
  const [title, hint] = ERROR_COPY[e.code] || ['Couldn’t extract this PDF', e.message || 'Something went wrong.'];
  return h('div', { class: 'center' },
    h('div', { class: 'stack' },
      h('div', { class: 'tile red' }, icon('alert', 20)),
      h('h2', {}, title),
      h('p', { class: 'file' }, d.name),
      h('p', {}, hint),
      h('div', { class: 'actions' },
        h('button', {
          class: 'btn primary lg',
          onclick: () => { d.error = null; d.status = 'queued'; renderSidebar(); renderMain(); pump(); },
        }, 'Try again'),
        h('button', { class: 'btn ghost lg', onclick: () => removeDoc(d.id) }, 'Remove')),
      e.log || e.message
        ? h('details', {}, h('summary', {}, 'Details'), h('pre', {}, (e.log || e.message).trim()))
        : null));
}

function envBanner() {
  const e = state.env;
  const msg = e.reason === 'python-missing'
    ? 'Python 3 isn’t installed or isn’t on your PATH. The extractor needs it to read PDFs.'
    : 'The extractor needs a few Python packages. Run this once in the project folder:';
  return h('div', { class: 'banner' },
    icon('alert', 16),
    h('div', { class: 'banner-text' }, h('div', {}, msg), e.install ? h('code', {}, e.install) : null),
    e.install ? h('button', {
      class: 'btn',
      onclick: async () => {
        try { await navigator.clipboard.writeText(e.install); toast('Command copied'); } catch { /* ignore */ }
      },
    }, 'Copy command') : null,
    h('button', { class: 'btn', onclick: recheckEnv }, 'Re-check'));
}

/* ================================================================
   Actions
   ================================================================ */

function selectDoc(id) {
  if (state.activeId === id) return;
  state.activeId = id;
  renderSidebar();
  renderMain();
}

function removeDoc(id) {
  const i = state.docs.findIndex((d) => d.id === id);
  if (i < 0) return;
  state.docs.splice(i, 1);
  api.discard(id);
  if (state.activeId === id) {
    const next = state.docs[i] || state.docs[i - 1];
    state.activeId = next ? next.id : null;
  }
  renderSidebar();
  renderMain();
}

async function pickFiles() {
  const paths = await api.pickFiles();
  if (paths.length) addPaths(paths);
}

function addPaths(paths) {
  const pdfs = paths.filter((p) => /\.pdf$/i.test(p));
  const skipped = paths.length - pdfs.length;
  let firstNew = null;
  let existing = null;
  for (const p of pdfs) {
    const dup = state.docs.find((d) => d.path === p);
    if (dup) { existing = existing || dup; continue; }
    const d = {
      id: `d${nextId++}`, path: p, name: baseName(p), status: 'queued',
      result: null, error: null, activeSheet: 0, query: '', password: '', startedAt: 0, duration: 0,
    };
    state.docs.push(d);
    firstNew = firstNew || d;
  }
  if (skipped) toast(`${plural(skipped, 'file')} skipped. Only PDFs are supported.`, { kind: 'error' });
  const target = firstNew || existing;
  if (target) state.activeId = target.id;
  renderSidebar();
  renderMain();
  pump();
}

async function pump() {
  if (running) return;
  const doc = state.docs.find((d) => d.status === 'queued');
  if (!doc) return;
  running = true;
  doc.status = 'running';
  doc.startedAt = Date.now();
  renderSidebar();
  if (doc.id === state.activeId) renderMain();

  let res;
  try {
    res = await api.extract({ id: doc.id, filePath: doc.path, password: doc.password });
  } catch (err) {
    res = { ok: false, code: 'crash', message: String(err && err.message ? err.message : err) };
  }
  running = false;

  if (state.docs.includes(doc) && res.code !== 'cancelled') {
    doc.duration = Date.now() - doc.startedAt;
    if (res.ok) {
      doc.status = 'done';
      doc.result = res;
      doc.activeSheet = 0;
    } else if (res.code === 'password-required' || res.code === 'password-incorrect') {
      doc.status = 'password';
      doc.error = res;
    } else {
      doc.status = 'error';
      doc.error = res;
    }
    renderSidebar();
    if (doc.id === state.activeId) renderMain();
  }
  pump();
}

async function download(d) {
  const r = await api.save({ id: d.id, suggestedName: `${stem(d.name)}_transactions.xlsx` });
  if (r.saved) {
    toast(`Saved ${baseName(r.path)}`, { action: { label: 'Show in folder', run: () => api.reveal(r.path) } });
  } else if (r.error) {
    toast(r.error, { kind: 'error' });
  }
}

async function recheckEnv() {
  state.env = await api.checkEnv(true);
  renderSidebar();
  renderMain();
  if (state.env.ok) toast('Python is ready');
}

/* ================================================================
   Wiring
   ================================================================ */

// Drag and drop
const hasFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes('Files');
window.addEventListener('dragenter', (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  state.dragDepth++;
  document.body.classList.add('dragging');
});
window.addEventListener('dragover', (e) => {
  e.preventDefault();
  if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
});
window.addEventListener('dragleave', (e) => {
  if (!hasFiles(e)) return;
  state.dragDepth = Math.max(0, state.dragDepth - 1);
  if (!state.dragDepth) document.body.classList.remove('dragging');
});
window.addEventListener('drop', (e) => {
  e.preventDefault();
  state.dragDepth = 0;
  document.body.classList.remove('dragging');
  const paths = [...(e.dataTransfer ? e.dataTransfer.files : [])].map((f) => api.pathForFile(f)).filter(Boolean);
  if (paths.length) addPaths(paths);
});

// Keyboard
window.addEventListener('keydown', (e) => {
  const mod = e.metaKey || e.ctrlKey;
  const key = e.key.toLowerCase();
  const typing = /^(input|textarea)$/i.test(e.target.tagName);

  if (mod && key === 'o') {
    e.preventDefault();
    pickFiles();
  } else if (mod && key === 's') {
    const d = activeDoc();
    if (d && d.status === 'done') { e.preventDefault(); download(d); }
  } else if ((mod && key === 'f') || (e.key === '/' && !typing)) {
    const input = $('.search-input');
    if (input) { e.preventDefault(); input.focus(); input.select(); }
  } else if (e.key === 'Escape' && e.target.classList && e.target.classList.contains('search-input')) {
    e.target.value = '';
    e.target.dispatchEvent(new Event('input'));
    e.target.blur();
  }
});

// Live "elapsed" ticker, text-only so hover and clicks are never interrupted
setInterval(() => {
  const d = state.docs.find((x) => x.status === 'running');
  if (!d) return;
  const sub = $(`.doc[data-id="${d.id}"] .doc-sub`);
  if (sub) sub.textContent = subText(d);
  const big = $('.js-elapsed');
  if (big && d.id === state.activeId) big.textContent = `Reading tables across pages, ${elapsed(d)}`;
}, 1000);

// Boot
document.body.classList.add(`platform-${api.platform}`);
renderSidebar();
renderMain();
api.checkEnv(false).then((env) => {
  state.env = env;
  renderSidebar();
  // Re-render only if nothing is open yet, so a table the user is reading is never reset.
  if (!activeDoc()) renderMain();
  else if (!env.ok) renderMain();
});
