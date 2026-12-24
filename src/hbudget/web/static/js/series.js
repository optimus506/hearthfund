// Bill setup tab (Bills > Bill setup; the page key stays "series"): income, bills and spending lines (the recurring items rows are generated from), seasonal amounts.
import { api, $, el, money, longD, toCents, centsInput, can, say, busy, submitter, arm, table, labelList, partsText } from './api.js';
import { loadSummary } from './summary.js';
import { formSheet, fieldError } from './sheet.js';

const msg = $('msg');
let series = [];
const CADENCE = { once: 'One time', weekly: 'Weekly', biweekly: 'Every 2 weeks', semimonthly: 'Twice a month', monthly: 'Monthly', yearly: 'Yearly' };

function describe(s) {
  const c = s.schedule;
  const every = c.interval > 1 && (c.cadence === 'monthly' || c.cadence === 'weekly');
  let when = every ? 'Every ' + c.interval + (c.cadence === 'monthly' ? ' months' : ' weeks') : CADENCE[c.cadence] || c.cadence;
  if (c.cadence === 'monthly' && c.day) when += ' on day ' + c.day;
  if (c.cadence === 'semimonthly' && c.days) when += ' on days ' + c.days.join(' and ');
  if (c.cadence === 'yearly' && c.month) when += ' in month ' + c.month + (c.day ? ', day ' + c.day : '');
  if (c.weekend !== 'none') when += ' (weekend ' + c.weekend + ')';
  return when + ' · from ' + longD(c.start) + (c.end ? ' to ' + longD(c.end) : '');
}

function render() {
  // a button here that has the focus is drawn again: the focus goes to the new one
  const on = document.activeElement, row = on && on.dataset.act && on.closest('#seriesList tr');
  draw();
  if (row) focusItem(row.dataset.id, on.dataset.act);
}

function draw() {
  const box = $('seriesList');
  if (!series.length) { box.replaceChildren(el('div', { class: 'empty', text: 'Nothing yet. Add your paychecks first, then the bills.' })); return; }
  // three lists, so pay is never read as a bill (D-079)
  const GROUPS = [['income', 'Pay', 'Money coming in.'], ['bill', 'Bills', 'Paid from checking: rent, utilities, insurance, loan and card payments.'],
    ['spending', 'Spending budgets', 'Money set aside for everyday spending, such as groceries or fuel.']];
  box.replaceChildren(...GROUPS.flatMap(([kind, title, about]) => {
    const items = series.filter((s) => s.kind === kind);
    return [el('h3', { text: title + ' (' + items.length + ')' }), el('p', { class: 'muted small', text: about }),
      items.length ? list(items) : el('div', { class: 'empty', text: kind === 'income' ? 'No pay yet. Add your paychecks first.' : 'None yet.' })];
  }));
  $('sFunded').replaceChildren(el('option', { value: '', text: '(on its due date)' }),
    ...series.filter((s) => s.kind === 'income').map((s) => el('option', { value: s.id, text: 'after ' + s.name })));
}

function list(items) {
  return table(['Name', { t: 'Amount', r: true }, 'Schedule', 'Status', ''], items.map((s) => el('tr', { 'data-id': s.id },
    el('td', {}, s.name + (s.active ? '' : ' (paused)'), ...(s.labels || []).map((t) => el('span', { class: 'chip label', text: t })),
      s.no_schedule ? el('span', { class: 'chip label card', text: 'nothing to schedule' }) : null, s.notes ? el('div', { class: 'muted small', text: s.notes }) : null,
      s.parts && s.parts.length ? el('div', { class: 'small parts-line', text: partsText(s) }) : null),
    el('td', { class: 'r num', text: money(s.amount) + (s.month_amounts.length ? ' (seasonal)' : '') + (s.cycle_amounts.length ? ' (cycle)' : '') }),
    el('td', { class: 'small', text: describe(s) + (s.funded_by ? ' · paid from ' + (series.find((x) => x.id === s.funded_by) || {}).name : '') }),
    el('td', { text: s.status }),
    el('td', { class: 'actions' }, can('editor') ? el('div', { class: 'row-actions' },
      el('button', { class: 'btn', type: 'button', text: 'Edit', 'data-act': 'edit', 'aria-label': 'Edit ' + s.name, onclick: (ev) => edit(s, ev.currentTarget) }),
      el('button', { class: 'btn', type: 'button', text: 'Seasonal', 'data-act': 'seasonal', 'aria-label': 'Seasonal amounts for ' + s.name, onclick: (ev) => seasonal(s, ev.currentTarget) }),
      s.cycle_amounts.length ? null : el('button', { class: 'btn', type: 'button', text: 'Suggest', 'data-act': 'suggest', 'aria-label': 'Suggest amounts for ' + s.name, onclick: (ev) => openSuggest(s, ev.currentTarget) }),
      el('button', { class: 'btn danger', type: 'button', text: 'Delete', onclick: (ev) => {
        if (!arm(ev.currentTarget, 'Delete future rows too?')) return;
        api('DELETE', '/series/' + encodeURIComponent(s.id)).then(load, (e) => say(msg, e.message, 'err')); } })) : null))));
}

// the item form, its seasonal amounts and its suggestions each open in a window over the list (D-133)
const formWin = formSheet($('seriesDialog')), seaWin = formSheet($('seasonal')), sugWin = formSheet($('suggest'), { guard: false });
// the list is drawn again after a save: the focus goes to the same button of the same item
function focusItem(id, act) {
  const b = document.querySelector('#seriesList tr[data-id="' + CSS.escape(id) + '"] [data-act="' + act + '"]');
  if (b) b.focus();
}
const fields = ['sId', 'sName', 'sKind', 'sAmount', 'sCadence', 'sStart', 'sEnd', 'sInterval', 'sDay', 'sDays', 'sMonth', 'sWeekend', 'sFunded', 'sStatus', 'sCard', 'sDebt', 'sGroup', 'sActive', 'sNotes', 'sLabels', 'sNoSchedule'];
function edit(s, from) {
  reset();
  $('sId').value = s.id; $('sName').value = s.name; $('sKind').value = s.kind; $('sAmount').value = centsInput(s.amount);
  const c = s.schedule;
  $('sCadence').value = c.cadence === 'monthly' && PRESETS.includes(c.interval) ? 'monthly:' + c.interval : c.cadence; $('sStart').value = c.start; $('sEnd').value = c.end || ''; $('sInterval').value = c.interval;
  $('sDay').value = c.day || ''; $('sDays').value = (c.days || []).join(','); $('sMonth').value = c.month || ''; $('sWeekend').value = c.weekend;
  $('sFunded').value = s.funded_by || ''; $('sStatus').value = s.status; fillCards(s.card); $('sCard').value = s.card || ''; $('sGroup').value = s.group || '';
  editing = s; fundShow(s.fund);
  hint(); $('sActive').checked = s.active; $('sNotes').value = s.notes || ''; $('sLabels').value = (s.labels || []).join(', '); $('sNoSchedule').checked = !!s.no_schedule; setParts(s.parts || []); $('sSave').textContent = 'Save changes';
  $('sTitle').textContent = 'Edit: ' + s.name; $('sKind').disabled = true; $('sKindHint').hidden = false;
  // the debt this item pays down (#97); an item with none is pre-filled with the debt of the same name
  const same = !s.debt && s.kind === 'bill' ? debts.find((a) => norm(a.name) === norm(s.name)) : null;
  $('sDebt').value = s.debt || (same ? same.id : '');
  $('sDebtHint').hidden = !same;
  $('sDebtHint').textContent = same ? 'Filled in because the names match; save to link them, or choose None.' : '';
  shape(); $('sMore').open = !!same;
  formWin.open({ from, focus: $('sName') });
}
function add(from) {
  reset(); shape();
  formWin.open({ from, focus: $('sName') });
}
$('newBtn').addEventListener('click', (ev) => add(ev.currentTarget));

// only the fields that apply to the kind and the schedule are shown; one that already holds something stays
const field = (id) => $(id).closest('.field');
function shape() {
  const c = cadence()[0], kind = $('sKind').value, held = editing || {};
  const show = (id, yes) => { field(id).hidden = !yes; };
  show('sInterval', c === 'weekly' || c === 'monthly');
  show('sDay', c === 'monthly' || c === 'yearly'); show('sDays', c === 'semimonthly'); show('sMonth', c === 'yearly');
  show('sEnd', c !== 'once' || (held.schedule && held.schedule.end));
  show('sStatus', kind === 'bill' || (held.status && held.status !== 'none')); show('sNoSchedule', kind === 'bill' || held.no_schedule);
  show('sFunded', kind !== 'income' || held.funded_by); show('sCard', kind !== 'income' || held.card);
  show('sDebt', kind === 'bill' || held.debt);
  moreCount();
}
// how many of the folded options are in use, so folding them hides nothing
function moreCount() {
  const n = ['sEnd', 'sFunded', 'sDebt', 'sLabels', 'sGroup', 'sNotes'].filter((id) => $(id).value.trim()).length +
    ($('sWeekend').value !== 'none') + (readParts().length > 0) + $('sNoSchedule').checked + !$('sActive').checked;
  $('sMoreCount').textContent = n ? '(' + n + ' set)' : '';
}
for (const id of ['sKind', 'sCadence', 'sInterval']) $(id).addEventListener('change', () => shape());
$('sMore').addEventListener('input', () => moreCount());
for (const ev of ['change', 'click']) $('sMore').addEventListener(ev, () => moreCount());
// "Every 3 months" and its like are Monthly with "every N" filled in; the hint says which months that gives
const PRESETS = [2, 3, 6];
const cadence = () => $('sCadence').value.split(':');
function hint() {
  const [c, n] = cadence();
  $('sCadenceHint').hidden = !(c === 'monthly' && (n || Number($('sInterval').value) > 1));
}
$('sCadence').addEventListener('change', () => { $('sInterval').value = cadence()[1] || '1'; hint(); });
$('sInterval').addEventListener('input', () => {
  const [c, n] = cadence(), v = Number($('sInterval').value);
  if (c === 'monthly' && String(v) !== (n || '1')) $('sCadence').value = PRESETS.includes(v) ? 'monthly:' + v : 'monthly';
  hint();
});
const norm = (t) => String(t || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
let debts = [], cards = [];
function fillCards(held) {
  const known = cards.some((a) => a.id === held);
  $('sCard').replaceChildren(el('option', { value: '', text: 'No card (from checking)' }), ...cards.map((a) => el('option', { value: a.id, text: a.name })),
    held && !known ? el('option', { value: held, text: held + ' (not in your accounts)' }) : '');
}
function fillDebts() {
  $('sDebt').replaceChildren(el('option', { value: '', text: 'None' }), ...debts.map((a) => el('option', { value: a.id, text: a.name })));
}
function reset() {
  for (const f of fields) { const n = $(f); if (n.type === 'checkbox') n.checked = true; else if (n.tagName !== 'SELECT') n.value = ''; }
  $('sKind').value = 'bill'; $('sCadence').value = 'monthly'; $('sWeekend').value = 'none'; $('sStatus').value = 'none'; $('sFunded').value = '';
  for (const f of $('seriesForm').querySelectorAll('[aria-invalid]')) fieldError(f, '');
  editing = null; fillCards(null); fundShow(null); say($('sMsg'), '');
  $('sTitle').textContent = 'New item'; $('sKind').disabled = false; $('sKindHint').hidden = true; $('sMore').open = false;
  $('sInterval').value = '1'; $('sNoSchedule').checked = false; setParts([]); hint(); $('sSave').textContent = 'Add'; $('sDebt').value = ''; $('sDebtHint').hidden = true;
}

// sinking fund (D-125): only for a cost that comes round yearly or every few months
let editing = null, savers = [];
function fundable() {
  const [cad, n] = cadence();
  return $('sKind').value !== 'income' && (cad === 'yearly' || (cad === 'monthly' && Number(n || $('sInterval').value) >= 2));
}
function fundShow(f) {
  $('sFundWhere').replaceChildren(el('option', { value: '', text: 'Checking (set aside)' }),
    ...savers.map((a) => el('option', { value: a.id, text: a.name })));
  $('sFund').checked = !!f; $('sFundWhere').value = (f && f.account) || ''; $('sFundOpening').value = '';
  fundToggle(); fundPreview();
}
function fundToggle() {
  const ok = fundable();
  $('sFundBox').hidden = !ok;
  $('sFundWhereBox').hidden = !ok || !$('sFund').checked;
  $('sFundOpeningBox').hidden = !ok || !$('sFund').checked || !!(editing && editing.fund);   // only when it starts
}
for (const id of ['sFund', 'sKind', 'sCadence', 'sInterval']) $(id).addEventListener('change', fundToggle);
// what the fund would do with the dates and amount as typed (nothing is saved): catches a first date that is
// really the start of saving rather than the day the bill is paid
let previewTimer = 0, previewSeq = 0;
function fundPreview() {
  clearTimeout(previewTimer);
  const box = $('sFundPreview');
  if (!fundable() || !$('sFund').checked) { box.hidden = true; return; }
  previewTimer = setTimeout(async () => {
    const body = formBody(), seq = ++previewSeq;
    if (!(body.amount >= 0) || !body.schedule.start) { box.hidden = true; return; }
    const opening = $('sFundOpening').value.trim() ? toCents($('sFundOpening').value) : 0;
    try {
      const p = await api('POST', '/funds/preview', { ...body, series_id: $('sId').value || null, opening: opening >= 0 ? opening : 0, account: $('sFundWhere').value || null });
      if (seq !== previewSeq) return;
      box.classList.remove('warn');
      if (!p.ok) { box.hidden = true; return; }
      if (!p.due) box.textContent = 'No date falls within the forecast yet, so there is nothing to save for.';
      else if (p.saved >= p.target) box.textContent = 'Already saved in full for the ' + money(p.target) + ' due ' + longD(p.due) + '.';
      else if (!p.count) { box.textContent = 'Due ' + longD(p.due) + ': too soon to save monthly, so this one is paid in full (' + money(p.target - p.saved) + ' from checking); saving starts for the one after. If that is not the day the bill is paid, change the first date.'; box.classList.add('warn'); }
      else box.textContent = 'Sets aside about ' + money(p.monthly) + ' on the 1st of each month, ' + longD(p.first_on) + (p.count > 1 ? ' to ' + longD(p.last_on) : '') + ' (' + p.count + (p.count === 1 ? ' time' : ' times') + '), for the ' + money(p.target) + ' due ' + longD(p.due) + '.';
      box.hidden = false;
    } catch { box.hidden = true; }
  }, 300);
}
for (const id of ['sFund', 'sKind', 'sCadence', 'sInterval', 'sStart', 'sEnd', 'sDay', 'sMonth', 'sAmount', 'sFundOpening', 'sFundWhere', 'sWeekend']) {
  $(id).addEventListener('input', fundPreview); $(id).addEventListener('change', fundPreview);
}
async function saveFund(id) {
  const had = editing && editing.id === id ? editing.fund : null;
  const want = fundable() && $('sFund').checked;
  const path = '/series/' + encodeURIComponent(id) + '/fund';
  if (!want) { if (had) await api('DELETE', path); return; }
  const account = $('sFundWhere').value || null;
  if (had && (had.account || null) === account) return;
  const opening = $('sFundOpening').value.trim() ? toCents($('sFundOpening').value) : 0;
  if (!(opening >= 0)) throw new Error('"Already saved" is an amount like 150 or 25.50.');
  await api('PUT', path, { opening, account });
}

// the breakdown (D-118): named parts of the amount; the amount stays the budget, the total shows what is left
function partRow(p) {
  const name = el('input', { type: 'text', maxlength: '40', class: 'part-name', placeholder: 'e.g. Mom', 'aria-label': 'Part name', value: p.name || '' });
  const amt = el('input', { type: 'text', inputmode: 'decimal', class: 'part-amount', placeholder: '0.00', 'aria-label': 'Part amount', value: p.amount ? centsInput(p.amount) : '' });
  const row = el('div', { class: 'part-row' }, name, amt,
    el('button', { class: 'btn', type: 'button', text: 'Remove', 'aria-label': 'Remove part', onclick: () => { row.remove(); partsSum(); } }));
  name.addEventListener('input', partsSum); amt.addEventListener('input', partsSum);
  return row;
}
function readParts() {
  return [...$('sParts').querySelectorAll('.part-row')].map((r) => {
    const a = r.querySelector('.part-amount').value.trim();
    return { name: r.querySelector('.part-name').value.trim(), amount: a === '' ? 0 : toCents(a) };
  }).filter((p) => p.name || p.amount);
}
function partsLeft() {
  return (toCents($('sAmount').value) || 0) - readParts().reduce((t, p) => t + (p.amount > 0 ? p.amount : 0), 0);
}
function partsSum() {
  const ps = readParts(), out = $('sPartsSum');
  if (!ps.length) { out.textContent = ''; out.className = 'small'; return; }
  const left = partsLeft(), total = toCents($('sAmount').value) || 0;
  out.textContent = money(total - left) + ' of ' + money(total) + ' assigned · ' + (left > 0 ? money(left) + ' left to assign' : left < 0 ? 'over by ' + money(-left) : 'all assigned');
  out.className = 'small ' + (left < 0 ? 'bad' : left === 0 ? 'good' : 'muted');
}
function setParts(list) { $('sParts').replaceChildren(...list.map(partRow)); partsSum(); }
// a new part starts with whatever is left to assign, so the last one makes it add up
$('sPartAdd').addEventListener('click', () => {
  const left = partsLeft(), row = partRow({ amount: readParts().length && left > 0 ? left : 0 });
  $('sParts').append(row); partsSum(); row.querySelector('.part-name').focus();
});
$('sAmount').addEventListener('input', partsSum);
function formBody() {
  // a hidden schedule field counts only while the item keeps the schedule it was saved with
  const same = editing && editing.schedule.cadence === cadence()[0], on = (id) => same || !field(id).hidden;
  const amount = toCents($('sAmount').value);
  const num = (id) => ($(id).value.trim() === '' ? null : Number($(id).value));
  return { name: $('sName').value.trim(), kind: $('sKind').value, amount,
    schedule: { cadence: cadence()[0], start: $('sStart').value, end: on('sEnd') ? $('sEnd').value || null : null, interval: (on('sInterval') && num('sInterval')) || 1,
      day: on('sDay') ? num('sDay') : null, days: on('sDays') && $('sDays').value.trim() ? $('sDays').value.split(',').map((x) => Number(x.trim())) : null, month: on('sMonth') ? num('sMonth') : null, weekend: $('sWeekend').value },
    funded_by: $('sFunded').value || null, status: $('sStatus').value, card: $('sCard').value.trim() || null, debt: $('sDebt').value || null, group: $('sGroup').value.trim() || null, active: $('sActive').checked,
    notes: $('sNotes').value.trim(), labels: labelList($('sLabels').value), no_schedule: $('sNoSchedule').checked, parts: readParts() };
}
// every problem is shown under its own field; the first one gets the focus
function problems(body) {
  const out = [], bad = (id, text) => out.push([id, text]), c = body.schedule.cadence;
  const whole = (id, lo, hi) => { const v = $(id).value.trim(); return v === '' || (/^\d+$/.test(v) && Number(v) >= lo && Number(v) <= hi); };
  const shown = (id) => !field(id).hidden;
  if (!body.name) bad('sName', 'Enter a name.');
  if (!(body.amount >= 0)) bad('sAmount', 'Enter an amount like 150 or 25.50.');
  if (shown('sInterval') && !whole('sInterval', 1, 52)) bad('sInterval', 'A whole number from 1 to 52.');
  if (!body.schedule.start) bad('sStart', 'Choose the first date.');
  if (shown('sDay') && !whole('sDay', 1, 31)) bad('sDay', 'A day from 1 to 31.');
  if (c === 'semimonthly') {
    const d = body.schedule.days || [];
    if (d.length !== 2 || d.some((x) => !(Number.isInteger(x) && x >= 1 && x <= 31)) || d[0] === d[1]) bad('sDays', 'Two different days, like 1,15.');
  }
  if (shown('sMonth') && !whole('sMonth', 1, 12)) bad('sMonth', 'A month from 1 to 12.');
  if (body.schedule.end && body.schedule.start && body.schedule.end < body.schedule.start) bad('sEnd', 'This is before the first date.');
  if (shown('sFundOpening') && $('sFundOpening').value.trim() && !(toCents($('sFundOpening').value) >= 0)) bad('sFundOpening', 'An amount like 150 or 25.50.');
  return out;
}
$('seriesForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const body = formBody(), out = $('sMsg');
  say(out, ''); say(msg, '');                    // the last save's "Saved" is not about this one
  const wrong = problems(body);
  for (const [id, text] of wrong) fieldError($(id), text);
  if (wrong.length) {
    const first = $(wrong[0][0]);
    if ($('sMore').contains(first)) $('sMore').open = true;
    say(out, wrong.length === 1 ? wrong[0][1] : wrong.length + ' fields need a look.', 'err'); first.focus(); return;
  }
  const part = body.parts.some((p) => !(p.amount >= 0)) ? 'A part\'s amount is a number like 100 or 25.50.'
    : body.parts.some((p) => !p.name && p.amount) ? 'Give each part with an amount a name.' : '';
  if (part) { $('sMore').open = true; say(out, part, 'err'); return; }
  let id = $('sId').value;
  try {
    await busy(submitter(e), async () => {
      const r = await (id ? api('PUT', '/series/' + encodeURIComponent(id), body) : api('POST', '/series', body));
      if (!id) { id = r.id; $('sId').value = id; }       // if the fund fails, Save again changes this item, not a second one
      await saveFund(id);
    });
  } catch (err) { say(out, err.message, 'err'); return; }
  await formWin.close();
  try { await load(); say(msg, 'Saved. Future rows were updated.', 'ok'); focusItem(id, 'edit'); } catch (err) { say(msg, err.message, 'err'); }
});

function seasonal(s, from) {
  $('seaName').textContent = s.name; $('seasonal').dataset.id = s.id; $('seaFrom').value = ''; say($('seaMsg'), '');
  $('seaRules').value = s.month_amounts.map(([m, c]) => m + '=' + (c / 100)).join(', ');
  $('seaResult').replaceChildren(); fieldError($('seaRules'), '');
  seaWin.open({ from, focus: $('seaRules') });
}
async function runSeasonal(dry, btn) {
  const id = $('seasonal').dataset.id;
  const rules = $('seaRules').value.split(',').map((x) => x.trim()).filter(Boolean).map((x) => {
    const [m, a] = x.split('='); return { months: (m || '').trim(), amount: toCents((a || '').trim()) };
  });
  if (!rules.length || rules.some((r) => !r.months || !(r.amount >= 0))) { fieldError($('seaRules'), 'Write rules like 5-9=120, 10-4=40.'); $('seaRules').focus(); return; }
  say($('seaMsg'), '');
  try {
    const r = await busy(btn, () => api('POST', '/series/' + encodeURIComponent(id) + '/seasonal', { rules, from: $('seaFrom').value || null, dry_run: dry }),
      dry ? 'Checking…' : 'Saving…');
    $('seaResult').replaceChildren(r.changes.length ? table(['Row', { t: 'Was', r: true }, { t: 'Now', r: true }], r.changes.map((c) =>
      el('tr', {}, el('td', { text: c.name + ' ' + longD(c.due) }), el('td', { class: 'r num', text: money(c.was) }), el('td', { class: 'r num', text: money(c.now) }))))
      : el('p', { class: 'muted', text: 'No rows change.' }),
      el('p', { class: 'num', text: 'Lowest balance ' + money(r.low) + ' (was ' + money(r.low_before) + ').' }));
    if (!dry) { seaWin.clean(); say($('seaMsg'), 'Seasonal amounts saved.', 'ok'); await load(); }
  } catch (e) { say($('seaMsg'), e.message, 'err'); }
}
$('seaDry').addEventListener('click', (e) => runSeasonal(true, e.currentTarget));
$('seaSave').addEventListener('click', (e) => runSeasonal(false, e.currentTarget));

// Suggest amounts (D-108): the item's payments and amounts worked out from them, each with its forecast effect
let sug = null;
function openSuggest(s, from) {
  $('suggest').dataset.id = s.id; say($('sugMsg'), '');
  $('sugName').textContent = s.name; $('sugResult').replaceChildren(); $('sugBody').replaceChildren(el('p', { class: 'muted', text: 'Loading…' }));
  sugWin.open({ from });
  loadSuggest();
}
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function monthsText(months) {
  return months.map(([spec, a]) => spec.split('-').map((m) => MONTHS[Number(m) - 1]).join('-') + ' ' + money(a)).join(', ');
}
function effectText(e, before) {
  if (!e) return '';
  const d = (a, b) => (a === b ? '' : ' (' + (a > b ? '+' : '') + money(a - b) + ')');
  return 'Lowest ' + money(e.low) + d(e.low, before.low) + ' on ' + longD(e.low_date) + ' · end ' + money(e.end) + d(e.end, before.end) +
    ' · ' + e.changes + (e.changes === 1 ? ' row changes' : ' rows change');
}
async function loadSuggest() {
  const id = $('suggest').dataset.id;
  const q = '?months=' + $('sugMonths').value + ($('sugFrom').value ? '&from=' + $('sugFrom').value : '');
  try {
    sug = (await api('GET', '/series/' + encodeURIComponent(id) + '/suggest' + q)).suggest;
  } catch (e) { $('sugBody').replaceChildren(el('p', { class: 'err', text: e.message })); return; }
  const parts = [];
  parts.push(el('p', { class: 'small', text: 'Now: ' + (sug.month_amounts.length ? 'seasonal, ' : '') + money(sug.amount) +
    (sug.month_amounts.length ? ' other months' : '') + '. ' + effectText(sug.before, sug.before).replace(/ · 0 rows change$/, '') }));
  if (!sug.payments.length) {
    parts.push(el('div', { class: 'empty', text: 'No payments found since ' + longD(sug.since) + '. Payments are the bank lines this item\'s rows cleared, lines a payee rule sends to it, and card purchases for an item paid with a card.' }));
    $('sugBody').replaceChildren(...parts); $('sugDry').hidden = $('sugSave').hidden = true; return;
  }
  $('sugDry').hidden = $('sugSave').hidden = !can('editor') || !sug.suggestions.length;
  parts.push(el('h3', { text: 'Suggestions' }));
  const opts = sug.suggestions.map((x, i) => el('div', { class: 'field wide' }, el('label', {},
    el('input', { type: 'radio', name: 'sugPick', value: x.id, checked: i === 0 }), ' ', el('strong', { text: x.label + ': ' }),
    x.amount != null ? el('span', { class: 'num', text: money(x.amount) }) : el('span', { class: 'num', text: monthsText(x.months) })),
  el('div', { class: 'muted small num', text: effectText(x.effect, sug.before) })));
  parts.push(el('div', { class: 'form' }, ...opts));
  if (sug.why_not_seasonal) parts.push(el('p', { class: 'muted small', text: sug.why_not_seasonal }));
  if (sug.hand_changed.length) {
    parts.push(el('h3', { text: 'Rows you changed by hand' }), el('p', { class: 'muted small', text: 'These keep their amounts unless you tick them.' }),
      el('div', { class: 'form' }, ...sug.hand_changed.map((r) => el('div', { class: 'field' }, el('label', {},
        el('input', { type: 'checkbox', class: 'sugInc', value: r.row_id }), ' ' + r.name + ' ' + longD(r.due) + ' ' + money(r.amount))))));
  }
  parts.push(el('h3', { text: 'Payments since ' + longD(sug.since) + ' (' + sug.payments.length + ')' }));
  parts.push(table(['Date', { t: 'Amount', r: true }, 'From', 'Row it paid'], sug.payments.map((p) => el('tr', {},
    el('td', { text: longD(p.date) }), el('td', { class: 'r num', text: money(p.amount) }),
    el('td', { class: 'small', text: (p.source === 'card' ? 'card: ' : '') + p.description }),
    el('td', { class: 'small', text: p.row_due ? longD(p.row_due) : '(matched by a payee rule)' })))));
  $('sugBody').replaceChildren(...parts);
}
async function runSuggest(dry, btn) {
  const id = $('suggest').dataset.id;
  const pick = document.querySelector('input[name="sugPick"]:checked');
  if (!pick) { say($('sugMsg'), 'Pick a suggestion first.', 'err'); return; }
  say($('sugMsg'), '');
  const body = { choice: pick.value, months_back: Number($('sugMonths').value), from: $('sugFrom').value || null,
    include: [...document.querySelectorAll('.sugInc:checked')].map((x) => x.value), dry_run: dry };
  try {
    const r = await busy(btn, () => api('POST', '/series/' + encodeURIComponent(id) + '/suggest', body), dry ? 'Checking…' : 'Saving…');
    $('sugResult').replaceChildren(r.changes.length ? table(['Row', { t: 'Was', r: true }, { t: 'Now', r: true }], r.changes.map((c) =>
      el('tr', {}, el('td', { text: c.name + ' ' + longD(c.due) }), el('td', { class: 'r num', text: money(c.was) }), el('td', { class: 'r num', text: money(c.now) }))))
      : el('p', { class: 'muted', text: 'No rows change.' }),
      el('p', { class: 'num', text: 'Lowest balance ' + money(r.low) + ' (was ' + money(r.low_before) + '), end ' + money(r.end) + ' (was ' + money(r.end_before) + ').' }));
    if (!dry) { say($('sugMsg'), 'Saved: ' + r.label.toLowerCase() + '.', 'ok'); await load(); await loadSuggest(); }
  } catch (e) { say($('sugMsg'), e.message, 'err'); }
}
$('sugMonths').addEventListener('change', loadSuggest);
$('sugFrom').addEventListener('change', loadSuggest);
$('sugDry').addEventListener('click', (e) => runSuggest(true, e.currentTarget));
$('sugSave').addEventListener('click', (e) => runSuggest(false, e.currentTarget));
// a save in these two draws the list again while the window is open: closing it finds the item's new button
for (const [id, act] of [['seasonal', 'seasonal'], ['suggest', 'suggest']]) {
  $(id).addEventListener('close', () => { if (document.activeElement === document.body) focusItem($(id).dataset.id, act); });
}

$('genBtn').addEventListener('click', async (ev) => {
  const b = ev.currentTarget;
  try { const r = await busy(b, () => api('POST', '/generate', {}), 'Working…'); say(b, 'Rows generated through ' + longD(r.through) + '.', 'ok'); loadSummary(); }
  catch (e) { say(b, e.message, 'err'); }
});
if (!can('editor')) { $('newBtn').hidden = true; $('genBtn').hidden = true; }

async function load() {
  const [sr, ac] = await Promise.all([api('GET', '/series'), api('GET', '/accounts')]);
  series = sr.series;
  $('sLabelsKnown').replaceChildren(...[...new Set(series.flatMap((s) => s.labels || []))].sort().map((t) => el('option', { value: t })));
  debts = ac.accounts.filter((a) => !['checking', 'savings', 'investment'].includes(a.kind));
  savers = ac.accounts.filter((a) => ['savings', 'investment'].includes(a.kind));
  cards = ac.accounts.filter((a) => a.kind === 'credit_card');
  if (!$('seriesDialog').open) fillDebts();
  render(); loadSummary();
}
reset();
load().then(() => {
  // links from other pages: #suggest/<id> (Check-up), #edit/<id> (Goals: a fund that cost more), #new (an alert)
  const m = /^#(suggest|edit)\/(.+)$/.exec(location.hash), isNew = location.hash === '#new';
  if (!m && !isNew) return;
  history.replaceState(history.state, '', location.pathname + location.search);   // closed means closed: a reload stays on the list
  if (isNew) { if (can('editor')) add($('newBtn')); return; }
  const s = series.find((x) => x.id === decodeURIComponent(m[2]));
  if (!s) return;
  const from = document.querySelector('#seriesList tr[data-id="' + CSS.escape(s.id) + '"] [data-act="' + m[1] + '"]');
  if (m[1] === 'edit') { if (can('editor')) edit(s, from); } else if (!s.cycle_amounts.length) openSuggest(s, from);
}).catch((e) => say(msg, e.message, 'err'));
