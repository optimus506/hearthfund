// "What's new" (D-122): after an upgrade, the release notes the signed-in user has not seen open once, in a
// window; Got it marks them seen. The version number in the footer opens the latest notes at any time.
import { api, $, el } from './api.js';

// the changelog's own small Markdown: ### headings, "- " items (continued by indented lines), paragraphs, and
// **bold**, *italic* and `code` inside them. Built with text nodes only: nothing in it is HTML.
function inline(text) {
  const out = [];
  const re = /\*\*([^*]+)\*\*|`([^`]+)`|\*([^*]+)\*/g;
  let at = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > at) out.push(text.slice(at, m.index));
    out.push(m[1] !== undefined ? el('strong', { text: m[1] }) : m[2] !== undefined ? el('code', { text: m[2] }) : el('em', { text: m[3] }));
    at = re.lastIndex;
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}

export function render(md) {
  const blocks = [];
  let list = null, item = null, para = null;
  const flush = () => {
    if (item) { item.text = item.text.trim(); list.push(item.text); item = null; }
    if (para) { blocks.push(el('p', {}, ...inline(para.trim()))); para = null; }
  };
  const closeList = () => { flush(); if (list) { blocks.push(el('ul', {}, ...list.map((t) => el('li', {}, ...inline(t))))); list = null; } };
  for (const raw of md.split('\n')) {
    const line = raw.replace(/\s+$/, '');
    if (!line) { flush(); continue; }
    const h = /^#{3,4} (.*)$/.exec(line);
    if (h) { closeList(); blocks.push(el('h4', { text: h[1] })); continue; }
    const li = /^- (.*)$/.exec(line);
    if (li) { if (para) flush(); if (!list) list = []; else flush(); item = { text: li[1] }; continue; }
    if (item && /^\s+/.test(line)) { item.text += ' ' + line.trim(); continue; }
    closeList();
    para = (para ? para + ' ' : '') + line.trim();
  }
  closeList();
  return blocks;
}

function show(data, { first }) {
  let d = $('whatsNew');
  if (!d) {
    d = el('dialog', { id: 'whatsNew', class: 'sheet notes', 'aria-labelledby': 'whatsNewTitle' });
    document.body.append(d);
    d.addEventListener('close', () => {
      document.documentElement.classList.remove('sheet-open');
      if (d.dataset.first) api('POST', '/api/whats-new/seen', {}, { absolute: true }).catch(() => {});
    });
  }
  d.dataset.first = first ? '1' : '';
  const title = first ? 'New in Hearthfund ' + data.version : 'What\'s new in Hearthfund';
  const done = el('button', { class: 'btn primary', type: 'button', text: first ? 'Got it' : 'Close', onclick: () => d.close() });
  d.replaceChildren(
    el('div', { class: 'sheet-head' }, el('h2', { id: 'whatsNewTitle', tabindex: '-1', text: title }), done),
    el('div', { class: 'sheet-body' },
      ...(data.notes.length ? data.notes.flatMap((n) => [
        el('h3', { text: n.version + (n.date ? ' · ' + n.date : '') }), ...render(n.text)])
        : [el('p', { class: 'muted', text: 'No release notes were found.' })]),
      el('p', { class: 'small muted', text: 'The full list is in CHANGELOG.md.' })));
  if (!d.open) d.showModal();
  document.documentElement.classList.add('sheet-open');
  $('whatsNewTitle').focus();
}

async function open(first) {
  try {
    const data = await api('GET', '/api/whats-new' + (first ? '' : '?all=true'), undefined, { absolute: true });
    if (first && !data.notes.length) { await api('POST', '/api/whats-new/seen', {}, { absolute: true }); return; }
    show(data, { first });
  } catch (e) { /* the notes are a courtesy: a failure must not get in the way of the page */ }
}

const link = $('whatsNewLink');
if (link) link.addEventListener('click', () => open(false));
if (document.body.dataset.whatsNew) open(true);
