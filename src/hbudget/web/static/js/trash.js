// More > Trash (D-109): deleted items kept 30 days, with Restore and Delete for good.
import { api, $, el, money, longD, can, say, busy, arm, table } from './api.js';

const msg = $('msg');
const KIND = { series: 'Pay, bill or spending line', expected: 'Expected item', rule: 'Payee rule', debt: 'Debt or account' };

async function load() {
  const { trash } = await api('GET', '/trash');
  $('trEmpty').hidden = !trash.length || !can('editor');
  if (!trash.length) { $('trList').replaceChildren(el('div', { class: 'empty', text: 'The Trash is empty.' })); return; }
  $('trList').replaceChildren(table(['What', 'Kind', { t: 'Amount', r: true }, 'Deleted', 'Gone for good', ''], trash.map((t) => el('tr', {},
    el('td', {}, t.name, t.rows ? el('div', { class: 'muted small', text: t.rows + (t.rows === 1 ? ' row comes back with it' : ' rows come back with it') }) : null),
    el('td', { class: 'small', text: KIND[t.kind] || t.kind }),
    el('td', { class: 'r num', text: t.amount == null ? '' : money(t.amount) }),
    el('td', { class: 'small', text: longD(t.deleted_on) + (t.by ? ' by ' + t.by : '') }),
    el('td', { class: 'small', text: longD(t.purge_on) }),
    el('td', { class: 'actions' }, can('editor') ? el('div', { class: 'row-actions' },
      el('button', { class: 'btn primary', type: 'button', text: 'Restore', onclick: async (ev) => {
        try { await busy(ev.currentTarget, () => api('POST', '/trash/' + encodeURIComponent(t.id) + '/restore'), 'Restoring…'); say(msg, t.name + ' is back.', 'ok'); await load(); }
        catch (e) { say(msg, e.message, 'err'); }
      } }),
      el('button', { class: 'btn danger', type: 'button', text: 'Delete for good', onclick: async (ev) => {
        if (!arm(ev.currentTarget, 'Gone for good?')) return;
        try { await api('DELETE', '/trash/' + encodeURIComponent(t.id)); await load(); } catch (e) { say(msg, e.message, 'err'); }
      } })) : null)))));
}
$('trEmpty').addEventListener('click', async (ev) => {
  if (!arm(ev.currentTarget, 'Delete everything here for good?')) return;
  try { const r = await api('POST', '/trash/empty'); say(msg, r.deleted + ' deleted for good.', 'ok'); await load(); }
  catch (e) { say(msg, e.message, 'err'); }
});
load().catch((e) => say(msg, e.message, 'err'));
