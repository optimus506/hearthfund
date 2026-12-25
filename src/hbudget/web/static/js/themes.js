// Account > Themes (D-135): pick a theme, make one with a live preview, share it as a file. The server works out the
// shades and checks the file; the preview uses the stylesheet it answers with, so it is exactly what saving gives.
import { $, api, arm, busy, el, say, submitter, svg } from './api.js';

const call = (method, path, body) => api(method, '/api/themes' + path, body, { absolute: true });
const form = $('makeForm');
const colours = [...form.querySelectorAll('[data-colour]')], options = [...form.querySelectorAll('[data-option]')];
const motions = [...document.querySelectorAll('[data-motion-set]')];
const sheet = new CSSStyleSheet();     // the preview (the content policy allows no inline styles)
document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
let state = null, draft = null, editing = null, mode = 'light', turn = 0, timer = null, shown, scene;

const isDark = () => (document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) === 'dark';
const all = () => [...state.builtin, ...state.mine];
const copy = (doc) => JSON.parse(JSON.stringify(doc));

// a small picture of a theme: its light version on the left, its dark version on the right
function picture(doc) {
  const s = svg('svg', { viewBox: '0 0 120 60', 'aria-hidden': 'true', focusable: 'false' });
  const r = { square: 0, slight: 2, round: 7 }[doc.corners] ?? 4;
  ['light', 'dark'].forEach((m, i) => {
    const c = doc[m], x = i * 60;
    svg('rect', { x, y: 0, width: 60, height: 60, fill: c.background }, s);
    svg('rect', { x: x + 7, y: 8, width: 46, height: 44, rx: r, fill: c.panel, stroke: c.border }, s);
    svg('rect', { x: x + 13, y: 15, width: 28, height: 4, fill: c.text }, s);
    svg('rect', { x: x + 13, y: 23, width: 20, height: 3, fill: c.muted }, s);
    svg('rect', { x: x + 13, y: 34, width: 24, height: 11, rx: Math.min(r, 5), stroke: c.accent, fill: doc.buttons === 'outline' ? 'none' : c.accent }, s);
  });
  return s;
}

function card(t) {
  const mine = t.id.startsWith('my:');
  const pick = el('button', { class: 'themecard', type: 'button', 'aria-pressed': String(state.current === t.id), 'data-id': t.id }, picture(t.doc), el('span', { text: t.doc.name }));
  pick.addEventListener('click', () => choose(t.id, t.doc.name));
  const links = el('div', { class: 'row-actions small' });
  if (mine) {
    links.append(el('button', { class: 'linkbtn', type: 'button', text: 'Edit', 'aria-label': 'Edit ' + t.doc.name, onclick: () => open(t.doc, t.id) }));
    const del = el('button', { class: 'linkbtn', type: 'button', text: 'Delete' });
    del.addEventListener('click', async () => {
      if (!arm(del, 'Delete?')) return;
      try { const was = state.current === t.id; await call('DELETE', '/' + t.id.slice(3)); if (was) location.reload(); else await load(); } catch (e) { say($('msg'), e.message, 'err'); }
    });
    links.append(del);
  }
  links.append(el('a', { href: '/account/themes/' + (t.id || 'default') + '/theme.json', download: true, text: 'Download', 'aria-label': 'Download ' + t.doc.name }));
  return el('div', { class: 'theme' }, pick, links);
}

function show(d) {
  state = d;
  for (const b of motions) b.setAttribute('aria-pressed', String(b.dataset.motionSet === d.motion));
  $('themeList').replaceChildren(...all().map(card));
  $('tBase').replaceChildren(el('option', { value: '-', text: 'Keep these colours' }), ...all().map((t) => el('option', { value: t.id, text: t.doc.name })));
}
async function load() { try { show(await call('GET', '')); } catch (e) { say($('msg'), e.message, 'err'); } }

// the page is loaded again after a choice, so that everything (charts, the phone's title bar) takes the new look
async function choose(id, name) {
  try {
    await call('PUT', '/current', { theme: id });
    try { sessionStorage.setItem('hb.themeOn', all().find((t) => t.id === id).doc.name); } catch { /* storage off */ }
    location.reload();
  } catch (e) { say($('msg'), name + ': ' + e.message, 'err'); }
}
$('themeReset').addEventListener('click', () => choose('', 'Reset'));

// ---------- the maker
function fill() {
  $('tName').value = draft.name;
  for (const o of options) o.value = draft[o.dataset.option];
  for (const c of colours) c.value = draft[mode][c.dataset.colour];
  for (const b of form.querySelectorAll('[data-mode]')) b.setAttribute('aria-pressed', String(b.dataset.mode === mode));
}
function warn(list) {
  $('tWarn').hidden = !list.length;
  $('tWarn').replaceChildren(...list.map((text) => el('li', { text })));
}
function look(css, name) { sheet.replaceSync(css); document.body.dataset.scene = name; window.dispatchEvent(new Event('themechange')); }

async function preview() {
  const mineTurn = ++turn;
  try {
    const d = await call('POST', '/preview', { doc: { ...draft, name: draft.name.trim() || 'Theme' } });
    if (mineTurn !== turn || !draft) return;       // a newer change is on its way, or the maker was closed
    look(d.css, d.doc.scene); warn(d.warnings);
  } catch (e) { if (mineTurn === turn && draft) warn([e.message]); }
}
function later() { clearTimeout(timer); timer = setTimeout(preview, 120); }

function open(doc, id) {
  if (!draft) { shown = document.documentElement.dataset.theme; scene = document.body.dataset.scene; }     // Cancel goes back to it
  draft = copy(doc); editing = id || null; mode = isDark() ? 'dark' : 'light';
  $('h-make').textContent = id ? 'Edit ' + doc.name : 'Make your own';
  $('tBase').value = '-';
  fill(); $('maker').hidden = false; preview();
  $('h-make').focus(); $('maker').scrollIntoView({ block: 'start' });
}
function close() {
  clearTimeout(timer); turn++; draft = null; $('maker').hidden = true; warn([]);
  if (shown) document.documentElement.dataset.theme = shown; else delete document.documentElement.dataset.theme;
  look('', scene);
}

$('themeNew').addEventListener('click', () => {
  const now = all().find((t) => t.id === state.current) || state.builtin[0];
  open({ ...now.doc, name: 'My theme' });
});
$('tName').addEventListener('input', () => { draft.name = $('tName').value; });
$('tBase').addEventListener('change', () => {
  const t = all().find((x) => x.id === $('tBase').value);
  if (!t) return;
  draft = { ...copy(t.doc), name: draft.name };
  fill(); preview();
});
for (const o of options) o.addEventListener('change', () => { draft[o.dataset.option] = o.value; preview(); });
for (const c of colours) c.addEventListener('input', () => { draft[mode][c.dataset.colour] = c.value; later(); });
// the page itself switches with the version being changed, so the preview always shows it; the choice is not stored
for (const b of form.querySelectorAll('[data-mode]')) b.addEventListener('click', () => {
  mode = b.dataset.mode; document.documentElement.dataset.theme = mode; fill();
});
$('tCancel').addEventListener('click', () => { close(); $('themeNew').focus(); });
form.addEventListener('submit', async (e) => {
  e.preventDefault();
  clearTimeout(timer);
  try {
    const name = draft.name;
    await busy(submitter(e), () => (editing ? call('PUT', '/' + editing.slice(3), { doc: draft }) : call('POST', '', { doc: draft })));
    try { sessionStorage.setItem('hb.themeOn', name); } catch { /* storage off */ }
    location.reload();
  } catch (err) { say(form, err.message, 'err'); }
});

// ---------- a theme file or a pasted theme opens in the maker: nothing is kept until it is saved
$('importForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const file = $('themeFile').files[0];
  try {
    if (file && file.size > 8192) throw new Error('A theme file is at most 8 KB.');
    const text = file ? await file.text() : $('themeText').value;
    if (!text.trim()) throw new Error('Choose a file or paste a theme first.');
    const inner = /\{[\s\S]*\}/.exec(text);        // an assistant's answer often has words or ``` around it
    let doc;
    try { doc = JSON.parse(inner ? inner[0] : text); } catch { throw new Error('This is not a theme file: it is not valid JSON.'); }
    const d = await busy(submitter(e), () => call('POST', '/preview', { doc }), 'Checking…');
    e.target.reset(); say(e.target, '');
    open(d.doc);
  } catch (err) { say(e.target, err.message, 'err'); }
});

for (const b of motions) b.addEventListener('click', async () => {
  try {
    show(await call('PUT', '/motion', { motion: b.dataset.motionSet }));
    document.body.dataset.motion = b.dataset.motionSet; window.dispatchEvent(new Event('themechange'));
  } catch (e) { say($('msg'), e.message, 'err'); }
});

// after a choice (the page was loaded again): say that it worked, and where to go next
try {
  const name = sessionStorage.getItem('hb.themeOn'), home = $('homeLink');
  sessionStorage.removeItem('hb.themeOn');
  if (name) {
    say($('msg'), name + ' is on. ', 'ok');
    if (home) $('msg').append(el('a', { href: home.getAttribute('href'), text: 'Go to Home' }));
  }
} catch { /* storage off */ }

load();
