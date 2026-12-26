// Expected items (D-140): the same editor on Bills and on Plan, with the words of the other rows (D-139).
import { api, el, toCents, centsInput, can, say, busy } from './api.js';

export const paidWord = (moneyIn) => (moneyIn ? 'Already received' : 'Already paid');
export const releaseWord = (moneyIn) => (moneyIn ? 'Won’t come in' : 'Release');
// what the two buttons do, for the title of each and the line under them
export const PAID_HELP = 'Already paid: it has left the bank, take it out of the forecast.';
export const RELEASE_HELP = 'Release: it will not be spent, the money goes back to checking.';
export const INCOME_HELP = 'Already received: the money is in the bank, take it out of the forecast. Won’t come in: it is not coming.';

const path = (x) => '/expected/' + encodeURIComponent(x.id);
// the item as this page showed it: the server refuses an edit made on an old page
const was = ({ label, amount, direction, date, status }) => ({ label, amount, direction, date, status });

// after: { done: reload the page's data, stale: reload, then show why }
async function send(btn, after, work) {
  try { await busy(btn, work); await after.done(); }
  catch (e) { if (e.status === 409 || e.status === 404) await after.stale(e.message); else say(btn, e.message, 'err'); }
}

// "Already paid" / "Undo": the one change a contributor can make too
export function statusButton(x, after) {
  const done = x.status === 'done';
  return el('button', { class: 'btn', type: 'button', text: done ? 'Undo' : paidWord(x.direction === 'in'), disabled: !can('contributor'),
    'aria-label': done ? 'Undo: ' + x.label + ' is open again' : null,
    onclick: (ev) => send(ev.currentTarget, after, () => api('POST', path(x) + '/status', { status: done ? 'open' : 'done' })) });
}

export function expectedEditor(x, cards, after, cancel) {
  const moneyIn = x.direction === 'in';
  const id = (s) => 'ex' + s + '-' + x.id;
  const name = el('input', { type: 'text', id: id('n'), maxlength: '60', value: x.label });
  const amt = el('input', { type: 'text', inputmode: 'decimal', id: id('a'), value: centsInput(x.amount) });
  const date = el('input', { type: 'date', id: id('d'), value: x.date });
  const dir = el('select', { id: id('t') }, el('option', { value: 'out', text: 'Money out', selected: !moneyIn }), el('option', { value: 'in', text: 'Money in', selected: moneyIn }));
  const save = el('button', { class: 'btn primary', type: 'button', text: 'Save', onclick: () => {
    const amount = toCents(amt.value), label = name.value.trim();
    if (!label || !(amount > 0) || !date.value) { say(save, 'Enter what it is, the amount and the date.', 'err'); return; }
    send(save, after, () => api('PUT', path(x), { label, amount, date: date.value, direction: dir.value, was: was(x) }));
  } });
  for (const f of [name, amt, date]) f.addEventListener('keydown', (e) => { if (e.key === 'Enter') save.click(); if (e.key === 'Escape') cancel(); });
  const field = (label, f) => el('div', { class: 'field' }, el('label', { for: f.id, text: label }), f);
  return el('div', { class: 'bill editrow' }, el('i', { class: 'stripe' }),
    el('div', { class: 'form exedit' }, field('What', name), field('Amount', amt), field('Expected date', date), field('Type', dir)),
    el('div', { class: 'acts' }, save, statusButton(x, after),
      el('button', { class: 'btn', type: 'button', text: releaseWord(moneyIn), onclick: (ev) => send(ev.currentTarget, after, () => api('DELETE', path(x))) }),
      el('button', { class: 'btn', type: 'button', text: 'Cancel', onclick: cancel })),
    el('p', { class: 'muted small edithelp', text: (moneyIn ? INCOME_HELP : PAID_HELP + ' ' + RELEASE_HELP) + ' Both can be undone.' }),
    moneyIn ? null : chargeFields(id('c'), cards, null, x.amount, (card, amount, btn) => send(btn, after, () => api('POST', path(x) + '/charge', { card, amount, was: was(x) }))));
}

// "Charged to credit card" (D-119): part or all of the amount goes into a card's bucket, the rest stays
export function chargeFields(id, cards, card, amount, charge) {
  if (!cards || !cards.length) return null;
  const sel = el('select', { id: id + '-card' }, ...cards.map((c) => el('option', { value: c.id, text: c.name, selected: c.id === card })));
  const amt = el('input', { type: 'text', inputmode: 'decimal', id: id + '-amt', value: centsInput(amount) });
  const btn = el('button', { class: 'btn', type: 'button', text: 'Charge it', onclick: () => {
    const cents = toCents(amt.value);
    if (!(cents > 0)) { say(btn, 'Enter the amount charged, e.g. 87.40.', 'err'); return; }
    charge(sel.value, cents, btn);
  } });
  return el('div', { class: 'form charge' },
    el('div', { class: 'field' }, el('label', { for: sel.id, text: 'Charged to credit card' }), sel),
    el('div', { class: 'field' }, el('label', { for: amt.id, text: 'Amount charged' }), amt),
    el('div', { class: 'field' }, btn),
    el('p', { class: 'muted small', text: 'It moves into the card\'s "to move" bucket and stays counted against checking until the card payment clears it. Whatever is left stays on this row.' }));
}
