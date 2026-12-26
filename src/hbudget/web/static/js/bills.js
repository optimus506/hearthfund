// Bills tab: rows grouped by the payday that funds them, status marks, Change / Already paid / Release / Undo, chart, table.
import { api, $, el, money, fmtD, shortD, toCents, centsInput, can, say, busy, table, arm, labelChips, labelList, partsText } from './api.js';
import { expectedEditor, statusButton, chargeFields, paidWord, releaseWord, PAID_HELP, RELEASE_HELP, INCOME_HELP } from './expected.js';
import { loadSummary } from './summary.js';
import { lineChart } from './chart.js';

// editVal: what is typed in the open change editor, so a re-render (a phone keyboard opening resizes the window,
// a status mark reloads the list) does not lose it; cleared whenever the editor closes
// open: rows showing their status choice and Change (compact rows, #100); spend: grouped spending lines opened
// showRemoved: list every released row; justRemoved: rows released on this visit, kept in view for Undo
const state = { data: null, expected: [], shownExpected: new Set(), weeks: 8, editing: null, editVal: null, focusEdit: false, q: '', picked: new Set(),
  open: new Set(), spend: new Set(), showRemoved: false, justRemoved: new Set() };
const STATUS_TEXT = { none: 'Not yet', manual: 'Scheduled', autopay: 'Autopay' };
// an item marked "nothing to schedule" (D-104): its rows do not ask to be scheduled
const statusText = (r) => (r.no_schedule && r.status === 'none' ? 'Nothing to do' : STATUS_TEXT[r.status] || r.status);
const msg = $('msg');
const DAY = 86400000;

function segment(r) {
  const seg = el('div', { class: 'seg', role: 'group', 'aria-label': 'Status for ' + r.name });
  for (const [v, label] of [['none', 'Not yet'], ['manual', 'Scheduled'], ['autopay', 'Autopay']]) {
    seg.append(el('button', { type: 'button', 'data-v': v, 'aria-pressed': String(r.status === v), text: label,
      disabled: !can('contributor'), onclick: () => mark(r, v) }));
  }
  return seg;
}

async function mark(r, status) {
  try { await api('POST', '/rows/' + encodeURIComponent(r.id) + '/status', { status }); state.open.delete(r.id); await load(); }
  catch (e) { say(msg, e.message, 'err'); }
}

async function rowAction(r, action, body, btn) {
  try {
    await busy(btn, () => api('POST', '/rows/' + encodeURIComponent(r.id) + '/' + action, body || { expected_amount: r.amount }));
    if (action === 'remove') state.justRemoved.add(r.id);
    closeEditor(); state.open.delete(r.id); await load();
  } catch (e) {
    if (e.status === 409) { await load(); say(msg, e.message, 'err'); }      // the list is drawn again: say it at the top
    else say(btn && btn.closest('.editrow') ? btn : msg, e.message, 'err');
  }
}

// Undo on a released, paid or changed row. While part of it is on a card the server refuses: that charge goes first (D-119)
function undoButton(r) {
  const onCard = state.data.rows.some((x) => x.charge && x.charge.from === r.id && x.state === 'open');
  const btn = el('button', { class: 'btn', type: 'button', text: 'Undo', disabled: !can('editor') || onCard, onclick: (ev) => rowAction(r, 'undo', null, ev.currentTarget) });
  if (!onCard) return btn;
  const why = el('span', { class: 'small muted', id: 'whyundo-' + r.id, text: 'Part of it is on a card: undo that charge in the card\'s bucket first.' });
  btn.setAttribute('aria-describedby', why.id);
  return [why, btn];
}

// holds (D-127): money out with no date (a trip fund, a vet bill that will come, what is left of an allowance). The
// forecast counts them first, right after the bank balance, until they are spent, released or paid
function holdsBox(holds) {
  const live = holds.filter((r) => r.state === 'open');
  const box = el('section', { class: 'group holds', 'aria-label': 'Holds' },
    el('div', { class: 'ghead' }, el('span', { class: 'who', text: 'Holds' }),
      live.length ? el('span', { class: 'num' }, el('b', { text: money(live.reduce((a, r) => a + r.amount, 0)) })) : null));
  if (live.length) box.append(el('p', { class: 'small muted', text: 'Counted as already spent, before any payday, until the money goes out or you release it.' }));
  for (const r of holds) {
    if (r.state !== 'open') {
      // released (or marked already paid) on this visit, or removed rows are shown: Undo puts it back
      box.append(el('div', { class: 'bill compact released', 'data-status': 'none' }, el('i', { class: 'stripe' }),
        el('div', { class: 'what' }, el('span', { class: 'name', text: r.name }),
          el('span', { class: 'meta', text: r.state === 'removed' ? 'Released, ' + money(r.amount) + ' back in checking' : 'Already paid' })),
        el('div', { class: 'right' }, el('span', { class: 'amt num', text: money(r.amount) }),
          can('editor') ? undoButton(r) : null)));
      continue;
    }
    const open = state.editing === r.id;
    const flip = () => openEditor(r.id);
    box.append(el('div', { class: 'bill compact' + (open ? ' open' : ''), 'data-status': 'none' }, el('i', { class: 'stripe' }),
      el('div', { class: 'what', onclick: can('editor') ? flip : null }, el('span', { class: 'name' }, r.name, ...labelChips(r, state.data.cards)),
        el('span', { class: 'meta' }, 'Held since ' + fmtD(r.due), r.hold_by ? ' · use by ' + fmtD(r.hold_by) : null,
          r.paid ? ' · ' + money(r.paid) + ' spent so far' : null,
          r.late ? el('span', { class: 'late', text: ' · past its date: release it or make it a bill' }) : null,
          r.note ? el('span', { class: 'note', text: ' · ' + r.note }) : null)),
      el('div', { class: 'right' }, el('span', { class: 'amt num', text: money(r.amount) }),
        can('editor') ? el('button', { class: 'pill plain', type: 'button', 'aria-expanded': String(open), 'aria-label': 'Change the hold ' + r.name, text: 'Change…', onclick: flip }) : null)));
    if (open) box.append(editor(r));
  }
  if (can('editor')) box.append(holdForm());
  return box;
}

function holdForm() {
  const name = el('input', { type: 'text', id: 'holdName', maxlength: '60', placeholder: 'e.g. Vacation', 'aria-label': 'What the hold is for' });
  const amt = el('input', { type: 'text', inputmode: 'decimal', id: 'holdAmount', 'aria-label': 'Amount to hold' });
  const kind = el('select', { id: 'holdKind' }, el('option', { value: 'spending', text: 'Spending' }), el('option', { value: 'bill', text: 'Bill' }));
  const by = el('input', { type: 'date', id: 'holdBy', min: state.data.today });
  const btn = el('button', { class: 'btn primary', type: 'button', text: 'Put a hold', onclick: async () => {
    const c = toCents(amt.value);
    if (!name.value.trim() || !(c > 0)) { say(btn, 'Enter what it is for and an amount, for example 800.00.', 'err'); return; }
    try {
      await busy(btn, () => api('POST', '/rows', { name: name.value.trim(), kind: kind.value, amount: c, hold: true, hold_by: by.value || null }));
      await load();
    } catch (e) { say(btn, e.message, 'err'); }
  } });
  return el('details', { class: 'holdadd' }, el('summary', { text: 'Put a hold' }),
    el('p', { class: 'small muted', text: 'Money that will go out but not on a known day. It counts as spent from today, matching payments take what they cost off it, and it never shows as late unless you give it a date to use it by. For a check or a transfer on a known day, add an expected item on Plan.' }),
    el('div', { class: 'form' },
      el('div', { class: 'field' }, el('label', { for: name.id, text: 'For' }), name),
      el('div', { class: 'field' }, el('label', { for: amt.id, text: 'Amount' }), amt),
      el('div', { class: 'field' }, el('label', { for: kind.id, text: 'Kind' }), kind),
      el('div', { class: 'field' }, el('label', { for: by.id, text: 'Use by (optional)' }), by),
      el('div', { class: 'field' }, btn)));
}

// "Transfer sent": the amount starts with what is still to send, and can be the round figure that was really sent
function sentForm(b, post) {
  const id = 'sent-' + b.card, amt = el('input', { id, type: 'text', inputmode: 'decimal', value: centsInput(b.to_move) });
  const form = el('form', { class: 'form sentform' }, el('div', { class: 'field' }, el('label', { for: id, text: 'Sent from checking' }), amt),
    el('div', { class: 'field' }, el('button', { class: 'btn', type: 'submit', text: 'Transfer sent' })));
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const cents = toCents(amt.value);
    if (!(cents > 0)) { say(form, 'Enter the amount you sent, like 150 or 25.50.', 'err'); amt.focus(); return; }
    post(form.querySelector('button'), 'sent', { amount: cents, expected_sent: b.sent });
  });
  return form;
}

// a long bucket folds into one line with the count and the total (D-141), so the first bill is not pages down; what
// was opened or folded by hand is remembered in this browser, per card
const BUCKET_SHOWN = 3, bucketKey = 'hb.buckets.' + location.pathname;
let bucketOpen = {};
try { bucketOpen = JSON.parse(localStorage.getItem(bucketKey) || '{}') || {}; } catch (e) { /* storage off or bad JSON */ }
const bucketItems = (b) => b.automatic.length + b.by_hand.length;
const longBucket = (b) => bucketItems(b) > BUCKET_SHOWN;

function bucketFold(b, open) {
  const flip = () => {
    bucketOpen[b.card] = !open;
    try { localStorage.setItem(bucketKey, JSON.stringify(bucketOpen)); } catch (e) { /* storage off */ }
    renderList();
    const again = [...document.querySelectorAll('.bucketfold button')].find((x) => x.dataset.card === b.card);
    if (again) again.focus();
  };
  return el('div', { class: 'bill fold bucketfold', 'data-status': 'expected' }, el('i', { class: 'stripe' }),
    el('div', { class: 'what' }, el('span', { class: 'name', text: bucketItems(b) + ' items on ' + b.card_name })),
    el('div', { class: 'right' }, el('span', { class: 'amt num', text: money(b.total) }),
      el('button', { class: 'btn small', type: 'button', 'data-card': b.card, 'aria-expanded': String(open), text: open ? 'Hide' : 'Show',
        'aria-label': (open ? 'Hide' : 'Show') + ' the items on ' + b.card_name, onclick: flip })));
}

// one card's bucket (D-119): money already on the card that still has to move from checking to it
function bucketBox(b, opts) {
  const o = opts || {};
  const line = (x, auto) => el('div', { class: 'bill line', 'data-status': 'expected' }, el('i', { class: 'stripe' }),
    el('div', { class: 'what' }, el('span', { class: 'name', text: x.name }),
      el('span', { class: 'meta', text: x.source === 'card' ? 'Bought on the card ' + fmtD(x.on) + ' (the bank showed it)'
        : auto ? 'Autopay on the card · due ' + fmtD(x.due) : 'Charged ' + fmtD(x.on) + (x.by ? ' by ' + x.by : '') + (x.bill_due ? ' · bill due ' + fmtD(x.bill_due) : '') + ' · waiting for the transfer' })),
    el('div', { class: 'right' }, el('span', { class: 'amt num', text: money(x.amount) }),
      (!auto || x.source === 'card') && !o.readOnly && can('contributor') ? el('button', { class: 'btn', type: 'button', text: 'Undo', 'aria-label': 'Take back the charge for ' + x.name,
        onclick: (ev) => rowAction({ id: x.id }, 'uncharge', {}, ev.currentTarget) }) : null));
  const split = [b.auto_total ? 'Automatic ' + money(b.auto_total) : '', b.hand_total ? 'Charged by hand ' + money(b.hand_total) : ''].filter(Boolean).join(' · ');
  // money moved to the card before anything was charged (D-120): the next charges use it up
  const credit = b.credit ? el('div', { class: 'bill line', 'data-status': 'expected' }, el('i', { class: 'stripe' }),
    el('div', { class: 'what' }, el('span', { class: 'name', text: 'Already moved to ' + b.card_name }),
      el('span', { class: 'meta', text: 'Credit from a card payment: the next charges to this card use it up instead of counting against checking' })),
    el('div', { class: 'right' }, el('span', { class: 'amt num', text: money(b.credit) }),
      !o.readOnly && can('editor') ? el('button', { class: 'btn', type: 'button', text: 'Count as debt payment', title: 'It was paying the card down: stop using it for charges',
        onclick: async (ev) => { if (!arm(ev.currentTarget, 'Sure? Count as debt payment')) return;
          try { await busy(ev.currentTarget, () => api('POST', '/card-credit/' + encodeURIComponent(b.card) + '/clear', {})); await load(); } catch (e) { say(msg, e.message, 'err'); } } }) : null)) : null;
  // sent at the bank, not posted yet (D-134): a mark only, the items stay counted until the payment clears them
  const post = (btn, path, body) => busy(btn, () => api('POST', '/card-transfer/' + encodeURIComponent(b.card) + '/' + path, body)).then(load,
    async (e) => { say(msg, e.message, 'err'); if (e.status === 409) await load(); });
  const sent = b.sent ? el('div', { class: 'bill line', 'data-status': 'manual' }, el('i', { class: 'stripe' }),
    el('div', { class: 'what' }, el('span', { class: 'name', text: 'Transfer sent, waiting to post' }),
      el('span', { class: 'meta', text: (b.sent_on ? 'Sent ' + fmtD(b.sent_on) + '. ' : '') + 'It clears these when the bank file shows it' })),
    el('div', { class: 'right' }, el('span', { class: 'amt num', text: money(b.sent) }),
      !o.readOnly && can('contributor') ? el('button', { class: 'btn', type: 'button', text: 'Not sent', 'aria-label': 'Take back the transfer to ' + b.card_name,
        onclick: (ev) => post(ev.currentTarget, 'unsent', {}) }) : null)) : null;
  const long = longBucket(b), open = !long || !!bucketOpen[b.card];
  const rows = open || state.q.trim() ? [...b.automatic.map((x) => line(x, true)), ...b.by_hand.map((x) => line(x, false))] : [];   // a search looks inside too
  return el('section', { class: 'group bucket', 'aria-label': 'To move to ' + b.card_name },
    el('div', { class: 'ghead' }, el('span', { class: 'who' }, b.to_move ? 'To move to ' + b.card_name + ' now' : b.sent ? 'On its way to ' + b.card_name : b.card_name),
      el('span', { class: 'num' }, el('b', { text: b.to_move ? money(b.to_move) : '' }))),
    b.total ? el('p', { class: 'small muted' }, split + '. Already on the card: counted against checking until a card payment clears it.') : null,
    b.to_move && !o.readOnly && can('contributor') ? sentForm(b, post) : null, sent, credit,
    long ? bucketFold(b, open) : null, ...rows);
}

// "Charged to credit card" (D-119): part or all of this row goes into a card's bucket, the rest stays on the row
function chargeForm(r) {
  if (r.kind === 'income' || r.amount <= 0 || r.charge) return null;
  return chargeFields('ch-' + r.id, state.data.credit_cards, r.card, r.amount,
    (card, amount, btn) => rowAction(r, 'charge', { card, amount, expected_amount: r.amount }, btn));
}

function openEditor(id) {
  state.editing = state.editing === id ? null : id;
  state.editVal = null; state.focusEdit = state.editing != null;
  renderList();
}
function closeEditor() { state.editing = null; state.editVal = null; state.focusEdit = false; }

function editor(r) {
  const income = r.kind === 'income';
  const inp = el('input', { type: 'text', inputmode: 'decimal', id: 'chg-' + r.id, value: state.editVal ?? centsInput(r.amount) });
  inp.addEventListener('input', () => { state.editVal = inp.value; });
  const saveBtn = el('button', { class: 'btn primary', type: 'button', text: 'Save', onclick: () => save() });
  const save = () => {
    const c = toCents(inp.value);
    if (!(c >= 0)) { say(saveBtn, 'Enter the new amount, for example 120.00, or use ' + releaseWord(income) + '.', 'err'); return; }
    rowAction(r, 'change', { amount: c, expected_amount: r.amount }, saveBtn);
  };
  const cancel = () => { closeEditor(); renderList(); };
  inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') save(); if (e.key === 'Escape') cancel(); });
  if (state.focusEdit) { state.focusEdit = false; setTimeout(() => inp.focus(), 0); }
  // one editor for bills, budget lines and holds: the same words in the same order (D-139). Only a hold has a date to
  // use it by, and can become a bill
  let holdDate = null, toBill = null;
  if (r.hold) {
    const by = el('input', { type: 'date', id: 'hb-' + r.id, value: r.hold_by || '', min: r.due });
    const byBtn = el('button', { class: 'btn', type: 'button', text: 'Save date', onclick: () => rowAction(r, 'hold-by', { hold_by: by.value || null }, byBtn) });
    holdDate = [el('div', { class: 'field' }, el('label', { for: by.id, text: 'Use by' }), by), el('div', { class: 'field' }, byBtn)];
    toBill = el('button', { class: 'btn', type: 'button', text: 'Make it a bill due today', onclick: (ev) => rowAction(r, 'pay-now', {}, ev.currentTarget) });
  }
  return el('div', { class: 'bill editrow' }, el('i', { class: 'stripe' }),
    el('div', { class: 'form' }, el('div', { class: 'field' }, el('label', { for: inp.id, text: 'Amount' }), inp), holdDate),
    el('div', { class: 'acts' }, saveBtn,
      el('button', { class: 'btn', type: 'button', text: paidWord(income), onclick: (ev) => rowAction(r, 'done', null, ev.currentTarget) }),
      el('button', { class: 'btn', type: 'button', text: releaseWord(income), onclick: (ev) => rowAction(r, 'remove', null, ev.currentTarget) }),
      toBill,
      el('button', { class: 'btn', type: 'button', text: 'Cancel', onclick: cancel })),
    el('p', { class: 'muted small edithelp', text: (income ? INCOME_HELP : PAID_HELP + ' ' + RELEASE_HELP)
      + (r.hold ? ' Make it a bill due today: it joins the bills below, to schedule and pay. Each can be undone.' : ' Both can be undone.') }),
    can('contributor') ? chargeForm(r) : null,
    el('div', { class: 'editmore' }, noteForm(r), labelsForm(r)));
}

// a note on this one row ("paid by phone"); saved on its own, an empty note clears it
function noteForm(r) {
  const inp = el('input', { type: 'text', id: 'note-' + r.id, maxlength: '300', value: r.note || '', 'aria-label': 'Note on this bill' });
  const btn = el('button', { class: 'btn', type: 'button', text: 'Save note', onclick: () => rowAction(r, 'note', { note: inp.value }, btn) });
  inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') btn.click(); });
  return el('div', { class: 'form' }, el('div', { class: 'field' }, el('label', { for: inp.id, text: 'Note' }), inp), el('div', { class: 'field' }, btn));
}

// this row's own labels ("paid early", "on the blue card this time"); its recurring item's are set on Bill setup
function labelsForm(r) {
  if (!can('contributor')) return null;
  const inherited = (r.labels || []).filter((t) => !(r.own_labels || []).includes(t));
  const inp = el('input', { type: 'text', id: 'lab-' + r.id, maxlength: '140', value: (r.own_labels || []).join(', '), list: 'labelsKnown', placeholder: 'e.g. paid early', 'aria-label': 'Labels on this bill' });
  const btn = el('button', { class: 'btn', type: 'button', text: 'Save labels', onclick: () => rowAction(r, 'labels', { labels: labelList(inp.value) }, btn) });
  inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') btn.click(); });
  return el('div', { class: 'form' }, el('div', { class: 'field' }, el('label', { for: inp.id, text: 'Labels (commas between)' }), inp,
    inherited.length ? el('small', { class: 'muted', text: 'From the recurring item: ' + inherited.join(', ') }) : null), el('div', { class: 'field' }, btn),
    el('datalist', { id: 'labelsKnown' }, ...(state.data.labels || []).map((t) => el('option', { value: t }))));
}

function groups(rows) {
  const out = [{ pay: null, rows: [] }];
  for (const r of rows) {
    if (r.kind === 'income' && r.state === 'open') { out.push({ pay: r, rows: [] }); continue; }
    out[out.length - 1].rows.push(r);
  }
  return out.filter((g) => g.pay || g.rows.length);
}

function render() { renderList(); renderChart(); renderAutopay(); renderFind(); }

// bill finder: every open row whose name matches, across the whole forecast; ticked rows change together, all or
// nothing (POST /rows/bulk refuses if any changed since this page loaded them)
const MAX_FOUND = 300;
function found() {
  const q = state.q.trim().toLowerCase();
  if (!q) return [];
  return state.data.rows.filter((r) => r.state === 'open' && r.name.toLowerCase().includes(q)).slice(0, MAX_FOUND);
}
function renderFind() {
  const rows = found(), box = $('findResults');
  const ids = new Set(rows.map((r) => r.id));
  for (const id of [...state.picked]) if (!ids.has(id)) state.picked.delete(id);
  $('findCard').hidden = !state.q.trim();
  if (!state.q.trim()) box.replaceChildren();
  else if (!rows.length) box.replaceChildren(el('div', { class: 'empty', text: 'No open rows match.' }));
  else {
    const all = el('input', { type: 'checkbox', 'aria-label': 'Select all ' + rows.length + ' rows', checked: rows.every((r) => state.picked.has(r.id)),
      onchange: () => { for (const r of rows) { if (all.checked) state.picked.add(r.id); else state.picked.delete(r.id); } renderFind(); } });
    const t = table([all, 'Due', 'Item', { t: 'Amount', r: true }, 'Status'], rows.map((r) => el('tr', {},
      el('td', {}, el('input', { type: 'checkbox', 'aria-label': 'Select ' + r.name + ' ' + r.due, checked: state.picked.has(r.id),
        onchange: (e) => { if (e.target.checked) state.picked.add(r.id); else state.picked.delete(r.id); renderBulk(); } })),
      el('td', { class: 'num', text: shortD(r.due) + '/' + r.due.slice(2, 4) }), el('td', {}, r.name + (r.amount_was != null ? ' (changed)' : ''), ...labelChips(r, state.data.cards)),
      el('td', { class: 'r num', text: money(-r.amount, true) }), el('td', { text: r.spending ? 'budget line' : statusText(r) }))));
    t.classList.add('tall');
    box.replaceChildren(t, rows.length === MAX_FOUND ? el('p', { class: 'muted small', text: 'Showing the first ' + MAX_FOUND + '; narrow the search.' }) : '');
  }
  renderBulk();
}
function renderBulk() {
  const n = state.picked.size;
  $('bulkBar').hidden = n === 0 || !can('contributor');
  $('bulkCount').textContent = n + (n === 1 ? ' row selected' : ' rows selected');
  for (const id of ['bulkChange', 'bulkDone', 'bulkRemove']) $(id).disabled = !can('editor');
}
async function bulk(action, extra, btn) {
  const rows = state.data.rows.filter((r) => state.picked.has(r.id)).map((r) => ({ id: r.id, expected_amount: r.amount }));
  try {
    const out = await busy(btn, () => api('POST', '/rows/bulk', { rows, action, ...extra }));
    if (action === 'remove') for (const r of rows) state.justRemoved.add(r.id);
    state.picked.clear(); closeEditor(); await load();
    say(msg, out.rows + (out.rows === 1 ? ' row' : ' rows') + ' updated.', 'ok');
  } catch (e) { say(msg, e.message, 'err'); if (e.status === 409 || e.status === 404) await load(); }
}
// the page search in the tab row (search.js) also searches every open row, not only the weeks shown
$('pageSearch').addEventListener('pagesearch', (e) => {
  const was = !!state.q.trim();
  state.q = e.detail; renderFind();
  if (was !== !!state.q.trim() && state.data && (state.data.buckets || []).some(longBucket)) renderList();   // folded buckets open for a search
});
$('bulkChange').addEventListener('click', (ev) => {
  const c = toCents($('bulkAmount').value);
  if (!(c >= 0)) { say(msg, 'Enter the new amount, for example 120.00.', 'err'); $('bulkAmount').focus(); return; }
  bulk('change', { amount: c }, ev.currentTarget);
});
$('bulkMark').addEventListener('click', (ev) => bulk('status', { status: $('bulkStatus').value }, ev.currentTarget));
$('bulkDone').addEventListener('click', (ev) => { if (arm(ev.currentTarget, 'Mark ' + state.picked.size + ' already paid?')) bulk('done', {}, ev.currentTarget); });
$('bulkRemove').addEventListener('click', (ev) => { if (arm(ev.currentTarget, 'Release ' + state.picked.size + '?')) bulk('remove', {}, ev.currentTarget); });

// an expected item (D-140): opens like a hold; a contributor can only mark it already paid
function expectedLine(x) {
  const key = 'expected:' + x.id, open = state.editing === key, flip = () => openEditor(key);
  const after = { done: async () => { closeEditor(); await load(); }, stale: async (why) => { closeEditor(); await load(); say(msg, why, 'err'); } };
  const late = x.date < state.data.today;
  const row = el('div', { class: 'bill line compact' + (open ? ' open' : ''), 'data-status': 'expected' }, el('i', { class: 'stripe' }),
    el('div', { class: 'what', onclick: can('editor') ? flip : null }, el('span', { class: 'name', text: x.label }),
      el('span', { class: 'meta', text: (late ? 'Was expected ' : 'Expected ') + fmtD(x.date) + ' · not in the bank yet' })),
    el('div', { class: 'right' }, el('span', { class: 'amt num', text: x.direction === 'in' ? money(x.amount, true) : money(x.amount) }),
      can('editor') ? el('button', { class: 'pill plain', type: 'button', 'aria-expanded': String(open), 'aria-label': 'Change the expected item ' + x.label, text: 'Change…', onclick: flip })
        : can('contributor') ? statusButton(x, after) : null));
  return open ? [row, expectedEditor(x, state.data.credit_cards, after, () => { closeEditor(); renderList(); })] : [row];
}

// a line for money a payday group counts that is not one of its bills (D-129)
function extraLine(x, d) {
  const move = x.kind === 'item' && (d.fund_moves || []).find((m) => m.date === x.date && m.amount === x.amount && x.label.endsWith(': ' + m.name));
  // the forecast's items carry no id: each open expected item stands for one line
  const item = x.kind === 'item' && state.expected.find((e) => e.status === 'open' && !state.shownExpected.has(e.id) && e.label === x.label
    && e.date === x.date && (e.direction === 'in' ? -e.amount : e.amount) === x.amount);
  if (item) { state.shownExpected.add(item.id); return expectedLine(item); }
  const meta = x.kind === 'holds' ? 'Holds above: ' + x.names.join(', ')
    : x.kind === 'bucket' ? 'In its bucket above, still to come out of checking: ' + x.names.join(', ')
    : fmtD(x.date) + ' · sinking fund' + (move && move.account ? ', saved in ' + move.account_name
      : x.label.startsWith('Set aside: ') ? ', stays in checking but not to be spent' : x.amount < 0 ? ', pays toward its bill' : '');
  return [el('div', { class: 'bill line', 'data-status': 'expected' }, el('i', { class: 'stripe' }),
    el('div', { class: 'what' }, el('span', { class: 'name', text: x.label }), el('span', { class: 'meta', text: meta })),
    el('div', { class: 'right' }, el('span', { class: 'amt num', text: x.amount < 0 ? money(-x.amount, true) : money(x.amount) })))];
}

function renderList() {
  const d = state.data;
  const box = $('groups'); box.replaceChildren(); state.shownExpected.clear();
  if (!d.rows.length) { box.append(el('div', { class: 'empty', text: 'No bills yet. Add pay and bills on Bills > Bill setup, or import a bill file.' })); }
  const today = new Date(d.today + 'T00:00');   // the server's "today": never before the budget's as-of date
  const horizon = new Date(today.getTime() + state.weeks * 7 * DAY);
  // removed rows stay out of the list unless asked for, or released on this visit (so Undo is at hand)
  // what is already on a card waits in that card's bucket, shown above the list (D-119), not as a bill
  // holds (D-127) have no date: their own group at the top, not under a payday
  const holds = d.rows.filter((r) => r.hold && (r.state === 'open' || state.showRemoved || state.justRemoved.has(r.id)));
  const gs = groups(d.rows.filter((r) => !r.hold && !r.in_bucket && !r.charge && (r.state !== 'removed' || state.showRemoved || state.justRemoved.has(r.id))));
  if (holds.length || can('editor')) box.append(holdsBox(holds));
  for (const b of d.buckets || []) box.append(bucketBox(b));
  // money counted before the first pay with no bill listed there (a hold, a card's bucket) still gets its group
  if (!(gs[0] && !gs[0].pay) && ((d.stretches || {})[''] || { extras: [] }).extras.length) gs.unshift({ pay: null, rows: [] });
  let hidden = 0;
  for (const g of gs) {
    const start = g.pay ? new Date(g.pay.order) : today;
    if (g.pay && start > horizon) { hidden++; continue; }
    // the balance once the pay is in, and just before the next pay comes in, with everything between
    const sx = (d.stretches || {})[g.pay ? g.pay.id : ''] || { start: d.start, end: d.start, low: d.start, extras: [] };
    const tone = (c) => (c < 0 ? 'bad' : c < d.cushion ? 'warn' : '');
    const card = el('section', { class: 'group', 'aria-label': g.pay ? g.pay.name + ' ' + g.pay.due : 'From the checkbook now' });
    card.append(el('div', { class: 'ghead' },
      el('span', { class: 'who' }, g.pay ? g.pay.name + ' · ' + fmtD(g.pay.due) + ' · ' : 'From the checkbook now',
        g.pay ? el('span', { class: 'num', text: money(-g.pay.amount, true) }) : null),
      el('span', { class: 'bal num small' },
        el('span', { class: 'start', title: g.pay ? 'The balance with this pay in' : 'The balance now', text: 'Balance ' + money(sx.start) }),
        // only a dip the two balances do not show, or one under the cushion (D-130)
        sx.low < sx.end && (sx.low < sx.start || sx.low < d.cushion) ? el('span', { class: tone(sx.low) || 'muted', text: ' · low ' + money(sx.low) }) : null)));
    // counted here but not one of the rows: listed too, so start, plus and minus the lines, is the ending balance (D-129)
    for (const x of sx.extras) card.append(...extraLine(x, d));
    if (!g.rows.length && !sx.extras.length) card.append(el('div', { class: 'bill' }, el('i', { class: 'stripe' }), el('span', { class: 'meta muted', text: 'No bills in this stretch.' })));
    // repeating spending lines of one payday fold into one line, "Grocery ×2 · $320.00", opened on tap (#100)
    const folds = new Map();
    for (const r of g.rows) {
      if (!r.spending || r.state !== 'open' || r.amount_was != null) continue;
      folds.set(r.name, [...(folds.get(r.name) || []), r]);
    }
    const shown = new Set();
    for (const r of g.rows) {
      const fold = folds.get(r.name);
      if (fold && fold.length > 1 && fold.includes(r)) {
        const key = (g.pay ? g.pay.order : 'now') + '|' + r.name;
        if (shown.has(key)) { if (state.spend.has(key)) card.append(...billRow(r, d)); continue; }
        shown.add(key);
        const open = state.spend.has(key);
        card.append(el('div', { class: 'bill fold', 'data-status': 'none' }, el('i', { class: 'stripe' }),
          el('div', { class: 'what' }, el('span', { class: 'name', text: r.name + ' ×' + fold.length }),
            el('span', { class: 'meta', text: 'budget lines · ' + fold.map((x) => fmtD(x.due)).join(', ') })),
          el('div', { class: 'right' }, el('span', { class: 'amt num', text: money(fold.reduce((a, x) => a + x.amount, 0)) }),
            el('button', { class: 'btn small', type: 'button', 'aria-expanded': String(open), text: open ? 'Hide' : 'Show',
              'aria-label': (open ? 'Hide ' : 'Show ') + r.name + ' lines', onclick: () => { toggle(state.spend, key); renderList(); } }))));
        if (open) card.append(...billRow(r, d));
        continue;
      }
      card.append(...billRow(r, d));
    }
    card.append(el('div', { class: 'gfoot' }, el('span', { text: 'Ending balance' }),
      el('b', { class: 'num ' + tone(sx.end), title: 'What is left just before the next pay comes in', text: money(sx.end) })));
    // card-funded rows in this stretch, per card: what to move from checking to the card (#31). Not part of the math,
    // so one note after the ending balance, with its amounts in the text and not in the amounts column (D-130)
    const toCard = new Map();
    for (const r of g.rows) if (r.card && r.state === 'open' && r.amount > 0) toCard.set(r.card, [...(toCard.get(r.card) || []), r]);
    if (toCard.size) {
      card.append(el('div', { class: 'cardmoves small muted' }, el('span', { text: 'To move to cards (already counted in the bills above)' }),
        el('ul', {}, ...[...toCard].map(([c, rs]) => el('li', {}, el('b', { class: 'num', text: money(rs.reduce((a, r) => a + r.amount, 0)) }),
          ' to ' + ((d.cards || {})[c] || c) + ', for ' + [...new Set(rs.map((r) => r.name))].join(', '))))));
    }
    box.append(card);
  }
  $('more').hidden = hidden === 0;
  const n = d.removed_total || 0;
  $('removedToggle').hidden = n === 0 && !state.showRemoved;
  $('removedToggle').textContent = state.showRemoved ? 'Hide removed rows' : 'Show removed rows (' + n + ')';
  $('removedToggle').setAttribute('aria-pressed', String(state.showRemoved));
}

function toggle(set, key) { if (set.has(key)) set.delete(key); else set.add(key); }

// one bill: a status dot and the amount; tapping the row (or its status) opens the status choice and Change (#100)
function billRow(r, d) {
  const done = r.state === 'cleared';   // marked already paid by hand since the last reconciliation
  const removed = r.state === 'removed' || done;
  const changed = r.amount_was != null && !removed;
  const late = r.state === 'open' && r.due < d.today;
  const open = state.open.has(r.id) || state.editing === r.id;
  // what has been charged to a card from this row (D-119); all of it: the row is "on card"
  const charged = d.rows.filter((x) => x.charge && x.charge.from === r.id);
  const onCard = done && charged.length > 0;
  const cardsOf = [...new Set(charged.map((x) => (d.cards || {})[x.card] || x.card))].join(', ');
  const meta = el('span', { class: 'meta' }, 'Due ' + fmtD(r.due),
    onCard ? ' · on card (' + cardsOf + '), in its bucket' : charged.length ? ' · ' + money(charged.reduce((a, x) => a + x.amount, 0)) + ' charged to ' + cardsOf : null,
    onCard ? null : done ? (r.kind === 'income' ? ' · already received' : ' · already paid') : removed ? (r.kind === 'income' ? ' · won’t come in' : ' · Released, ' + money(r.amount) + ' back in checking') : null,
    changed ? ' · changed from ' + money(r.amount_was) : null,
    r.paid ? ' · ' + money(r.paid) + ' already paid' : null,
    late ? el('span', { class: 'late', text: ' · past due date, not posted yet' }) : null,
    r.spending ? ' · budget line' : null,
    r.parts && r.parts.length ? ' · ' + r.parts.length + (r.parts.length === 1 ? ' part' : ' parts') : null,
    r.fund ? ' · sinking fund: ' + (r.fund.saved != null ? money(r.fund.saved) + ' of ' + money(r.fund.target) + ' saved so far, ' : '')
      + 'pays ' + money(r.fund.pays) + ' on the due date' + (r.fund.pays < r.amount ? ', the rest from checking' : '') : null,
    r.note ? el('span', { class: 'note', text: ' · ' + r.note }) : null);
  const itemNotes = r.series_id && (d.series.find((s) => s.id === r.series_id) || {}).notes;
  // a budget line has no status to choose, so its "Change…" opens the editor itself, not a strip holding a second Change
  const direct = r.spending && !removed && !changed && can('editor');
  const flip = direct ? () => openEditor(r.id)
    : () => { toggle(state.open, r.id); if (!state.open.has(r.id) && state.editing === r.id) closeEditor(); renderList(); };
  const right = el('div', { class: 'right' }, el('span', { class: 'amt num' }, changed ? el('span', { class: 'was', text: money(r.amount_was) }) : null, money(r.amount)));
  const label = r.spending || removed ? (removed ? 'Undo…' : 'Change…') : statusText(r);
  right.append(el('button', { class: 'pill' + (r.spending || removed ? ' plain' : ' s-' + r.status), type: 'button', 'aria-expanded': String(open),
    'aria-label': (r.spending || removed ? '' : 'Status: ' + label + '. ') + 'Change ' + r.name, text: label, onclick: flip }));
  const row = el('div', { class: 'bill compact' + (removed ? ' removed' : '') + (onCard ? ' oncard' : '') + (open ? ' open' : ''), 'data-status': removed || r.spending ? 'none' : r.status },
    el('i', { class: 'stripe' }), el('div', { class: 'what', onclick: flip }, el('span', { class: 'name', title: itemNotes || null }, r.name, ...(removed ? [] : labelChips(r, d.cards))), meta), right);
  const out = [row];
  if ((open || state.editing === r.id) && r.parts && r.parts.length && !removed) {
    out.push(el('div', { class: 'bill more parts' }, el('i', { class: 'stripe' }),
      el('p', { class: 'small' }, el('b', { text: 'Breakdown of the ' + money(r.parts_of) + ' budget: ' }), partsText(r),
        can('editor') ? el('a', { href: 'series', class: 'small', text: ' · change on Bill setup' }) : null)));
  }
  if (open && !direct) {
    const acts = el('div', { class: 'acts' });
    if (!r.spending && !removed) acts.append(segment(r));
    if (onCard) acts.append(el('span', { class: 'small muted', text: 'Undo the charge in the card\'s bucket above.' }));
    else if (removed || changed) acts.append(...[undoButton(r)].flat());
    // a changed row can be changed again, and charged to a card (D-139)
    if (!removed) acts.append(el('button', { class: 'btn', type: 'button', text: 'Change', 'aria-expanded': String(state.editing === r.id), disabled: !can('editor'),
      onclick: () => openEditor(r.id) }));
    out.push(el('div', { class: 'bill more' }, el('i', { class: 'stripe' }), acts));
    if (!removed && !can('editor') && can('contributor')) { const f = chargeForm(r); if (f) out.push(el('div', { class: 'bill more' }, el('i', { class: 'stripe' }), f)); }
  }
  if (state.editing === r.id) out.push(editor(r));
  return out;
}

function renderChart() {
  const d = state.data;
  lineChart($('chart'), [{ points: d.chart, name: 'Forecast', colour: '--accent' }], { cushion: d.cushion, label: 'Forecast balance; low ' + money(d.low) });
  const t = table(['Due', 'Item', { t: 'Amount', r: true }, { t: 'Balance after', r: true }],
    d.rows.filter((r) => r.state === 'open').map((r) => el('tr', {}, el('td', { text: shortD(r.due) + '/' + r.due.slice(2, 4) }), el('td', { text: r.name }),
      el('td', { class: 'r num', text: money(-r.amount, true) }), el('td', { class: 'r num', text: money(r.balance) }))));
  t.classList.add('tall');     // a year of rows: scroll inside the box, the header stays put
  $('tbl').replaceChildren(t);
}

function renderAutopay() {
  const box = $('autopay'); if (!box) return;
  box.replaceChildren();
  const bills = state.data.series.filter((s) => s.kind === 'bill');
  if (!bills.length) { box.append(el('div', { class: 'empty', text: 'No recurring bills yet.' })); return; }
  for (const s of bills) {
    const on = s.status === 'autopay';
    box.append(el('div', { class: 'item' }, el('span', { text: s.name }),
      el('button', { class: 'btn', type: 'button', role: 'switch', 'aria-checked': String(on), 'aria-label': 'Autopay for ' + s.name,
        text: on ? 'Autopay on' : 'Autopay off', disabled: !can('contributor'),
        onclick: async () => {
          try { await api('POST', '/series/' + encodeURIComponent(s.id) + '/status', { status: on ? 'none' : 'autopay' }); await load(); }
          catch (e) { say(msg, e.message, 'err'); }
        } })));
  }
}

async function load() {
  const [d, ex] = await Promise.all([api('GET', '/ledger' + (state.showRemoved ? '?removed=1' : '')), api('GET', '/expected')]);
  state.data = d; state.expected = ex.items;
  render();
  loadSummary();
}

$('more').addEventListener('click', () => { state.weeks += 4; renderList(); });
$('removedToggle').addEventListener('click', () => { state.showRemoved = !state.showRemoved; load().catch((e) => say(msg, e.message, 'err')); });
window.addEventListener('themechange', () => state.data && renderChart());
// only the chart depends on the width; redrawing the list would close the phone keyboard mid-typing
let rt; window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(() => state.data && renderChart(), 150); });
load().catch((e) => say(msg, e.message, 'err'));
