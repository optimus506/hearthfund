// Check-up tab: what the bank actually paid per bill compared with the budget, and cap-rule totals.
import { api, $, el, money, shortD, fmtD, say, table, can, arm, busy, submitter, toCents } from './api.js';
import { loadSummary } from './summary.js';

const msg = $('msg');
const LABEL = { ok: ['Close to budget', 'good'], over: ['Higher than budget', 'warn'], under: ['Lower than budget', 'warn'], none: ['No budget row', ''] };
// pay rows: more pay than budgeted is good news, less needs a look
const PAY_LABEL = { ...LABEL, over: ['More than budget', 'good'], under: ['Less than budget', 'warn'] };
// monthly bills are totalled per calendar month (dated the 1st): show the month, not a day
const when = (b, d) => (b.per === 'month' ? fmtD(d, { month: 'short', year: 'numeric' }) : shortD(d));

async function render() {
  const { checkup: c } = await api('GET', '/checkup');
  // a quiet note per item whose last payments all differ from its amount (D-108)
  $('cuDrift').replaceChildren(...(c.drift || []).map((d) => el('p', { class: 'muted small' },
    d.name + ' has been about ' + money(d.typical) + ' the last ' + d.count + ' times; the row is ' + money(d.row_amount) + ': ',
    el('a', { href: 'series#suggest/' + encodeURIComponent(d.series_id), text: 'Suggest amounts' }))));
  if (!c.bills.length) { $('cuTable').replaceChildren(el('div', { class: 'empty', text: 'Upload bank exports and add payee rules to see the check-up.' })); }
  else {
    $('cuRange').textContent = c.transactions + ' bank transactions' + (c.since ? ', ' + shortD(c.since) + ' to ' + shortD(c.through) : '');
    $('cuTable').replaceChildren(table(['Bill', { t: 'Budget', r: true }, 'Recent', { t: 'Average', r: true }, { t: 'Diff', r: true }, 'Status'],
      c.bills.map((b) => {
        const labels = b.kind === 'pay' ? PAY_LABEL : LABEL;
        const [text, cls] = b.count < 3 && b.verdict !== 'ok' && b.budget != null ? ['Too few to tell', ''] : (labels[b.verdict] || [b.verdict, '']);
        return el('tr', {}, el('td', { text: b.name }), el('td', { class: 'r num', text: b.budget == null ? '—' : money(b.budget) }),
          el('td', { class: 'num', text: b.actuals.map(([d, v]) => when(b, d) + ' ' + money(v)).join(', ') }),
          el('td', { class: 'r num', text: money(b.average) + (b.per === 'month' ? '/mo' : '') }),
          el('td', { class: 'r num', text: b.diff_pct == null ? '' : (b.diff_pct > 0 ? '+' : '') + b.diff_pct.toFixed(0) + '%' }),
          el('td', {}, el('span', { class: 'chip ' + cls, text })));
      })));
  }
  // tracked payees: one row of bars per rule; each bar is labelled, so the numbers are there without the picture
  const tr = $('cuTracked'); tr.replaceChildren();
  if (!c.tracked.length) tr.append(el('div', { class: 'empty', text: 'Nothing tracked in the last 8 weeks.' }));
  for (const t of c.tracked) {
    const top = Math.max(1, ...t.weeks.map(([, v]) => v)), total = t.weeks.reduce((a, [, v]) => a + v, 0);
    tr.append(el('div', { class: 'tracked' }, el('div', { class: 'thead' }, el('b', { text: t.name }), el('span', { class: 'muted small num', text: money(total) + ' in 8 weeks' })),
      el('ol', { class: 'wbars', 'aria-label': t.name + ' per week' }, ...t.weeks.map(([w, v]) => {
        const bar = el('i', {}); bar.style.height = Math.round(100 * v / top) + '%';    // CSSOM: allowed by the CSP
        return el('li', { title: 'Week of ' + shortD(w) + ': ' + money(v) }, bar, el('span', { class: 'sr-only', text: 'Week of ' + shortD(w) + ': ' + money(v) }));
      }))));
  }
  const caps = $('cuCaps'); caps.replaceChildren();
  if (!c.cap_weeks.length) caps.append(el('div', { class: 'empty', text: 'No spending caps set.' + (can('editor') ? ' Add one above.' : '') }));
  for (const cap of c.cap_weeks) {
    caps.append(el('h3', { text: cap.name + ' (cap ' + money(cap.amount) + ' per ' + cap.period + ')' }),
      el('div', { class: 'list' }, ...cap.periods.slice().reverse().map(([p, v]) => el('div', { class: 'item' },
        el('span', { class: 'num', text: 'From ' + shortD(p) }), el('b', { class: 'num' + (v > cap.amount ? ' chip warn' : ''), text: money(v) })))));
  }
}
render().catch((e) => say(msg, e.message, 'err'));
loadSummary();

// budget vs actual (D-123): one row per recurring item, a column per month; each cell is what was paid with
// the budget under it, flagged when it is off by more than the variance setting
const KIND = { income: 'Pay', bill: 'Bills', spending: 'Spending' };
const FLAG = { open: 'not finished', changed: 'amount changed by hand', removed: "marked won't be paid",
  no_record: 'marked paid, no bank record', shared: 'one bank posting paid several rows; split by amount' };
function bvaCell(c, kind) {
  if (!c.rows) return el('td', { class: 'r muted', text: '—' });
  const bad = kind === 'income' ? c.verdict === 'under' : c.verdict === 'over' || c.verdict === 'under';
  const good = kind === 'income' && c.verdict === 'over';
  const text = c.actual == null ? 'no record' : money(c.actual);
  const note = c.flags.map((f) => FLAG[f] || f).join('; ');
  return el('td', { class: 'r num', title: note || null },
    el('span', { class: bad ? 'chip warn' : good ? 'chip good' : (c.verdict === 'open' ? 'muted' : null), text: text + (c.flags.includes('open') ? ' so far' : '') }),
    el('small', { class: 'sub', text: 'of ' + money(c.planned) + (c.flags.includes('changed') ? ' *' : '') }));
}
async function renderBva() {
  const n = $('bvaMonths').value;
  const { budget_vs_actual: r } = await api('GET', '/budget-vs-actual?months=' + encodeURIComponent(n));
  if (!r.lines.length) { $('bvaTable').replaceChildren(el('div', { class: 'empty', text: 'No recurring items in these months yet.' })); return; }
  const head = ['Item', ...r.months.map((m) => ({ t: fmtD(m, { month: 'short', year: '2-digit' }), r: true })), { t: 'Total', r: true }];
  const rows = [];
  for (const kind of ['income', 'bill', 'spending']) {
    const lines = r.lines.filter((x) => x.kind === kind);
    if (!lines.length) continue;
    for (const x of lines) {
      rows.push(el('tr', {}, el('td', { text: x.name }), ...x.months.map((c) => bvaCell(c, kind)),
        el('td', { class: 'r num' }, el('b', { text: money(x.actual) }), el('small', { class: 'sub', text: 'of ' + money(x.planned_with_actual) }))));
    }
    const t = (r.totals.find((y) => y.kind === kind) || { months: [] }).months;
    rows.push(el('tr', { class: 'total' }, el('td', {}, el('b', { text: KIND[kind] + ' total' })),
      ...t.map((m) => el('td', { class: 'r num' }, el('b', { text: money(m.actual) }), el('small', { class: 'sub', text: 'of ' + money(m.planned) }))),
      el('td', {})));
  }
  $('bvaTable').replaceChildren(table(head, rows),
    el('p', { class: 'muted small', text: 'Flagged when more than ' + r.variance_pct + '% off. * the amount was changed by hand; hover a month for details.' }));
}
$('bvaMonths').addEventListener('change', () => renderBva().catch((e) => say(msg, e.message, 'err')));
renderBva().catch((e) => say(msg, e.message, 'err'));

// category trends (D-126): card categories against their weekly budget, then spending caps, a column per month
const SOURCE = { card: 'Card categories', cap: 'Spending caps' };
function ctCell(c, current) {
  if (c.spent == null) return el('td', { class: 'r muted', text: '—', title: 'No history this month' });
  const now = c.month === current;
  return el('td', { class: 'r num' },
    el('span', { class: c.over ? 'chip warn' : (now ? 'muted' : null), text: money(c.spent) + (now ? ' so far' : '') }),
    c.cap == null ? null : el('small', { class: 'sub', text: 'of ' + money(c.cap) }));
}
function ctBasis(x) {
  if (x.basis === 'week' || x.basis === 'month') return 'cap ' + money(x.cap_amount) + ' a ' + x.basis;
  return x.basis === 'budget' ? 'weekly spending lines' : 'no budget';
}
async function renderCt() {
  const n = $('ctMonths').value;
  const { category_trends: r } = await api('GET', '/category-trends?months=' + encodeURIComponent(n));
  if (!r.lines.length) {
    $('ctTable').replaceChildren(el('div', { class: 'empty', text: 'No card spending or spending caps in these months yet.' }));
    return;
  }
  const head = ['Category', ...r.months.map((m) => ({ t: fmtD(m, { month: 'short', year: '2-digit' }), r: true })), { t: 'Average', r: true }];
  const rows = [];
  for (const source of ['card', 'cap']) {
    const lines = r.lines.filter((x) => x.source === source);
    if (!lines.length) continue;
    rows.push(el('tr', { class: 'total' }, el('td', { colspan: String(head.length) }, el('b', { text: SOURCE[source] }))));
    for (const x of lines) {
      rows.push(el('tr', {}, el('td', {}, x.name, el('small', { class: 'sub', text: ctBasis(x) })),
        ...x.months.map((c) => ctCell(c, r.current)),
        el('td', { class: 'r num' }, el('b', { text: x.average == null ? '—' : money(x.average) + '/mo' }),
          x.months_over ? el('small', { class: 'sub', text: 'over in ' + x.months_over + (x.months_over === 1 ? ' month' : ' months') }) : null)));
    }
  }
  $('ctTable').replaceChildren(table(head, rows),
    el('p', { class: 'muted small', text: 'Flagged when over the budget or cap. The average leaves out this month while it runs.' }));
}
$('ctMonths').addEventListener('change', () => renderCt().catch((e) => say(msg, e.message, 'err')));
renderCt().catch((e) => say(msg, e.message, 'err'));

// spending caps: saved as soon as one is added or removed
let setup = null;
async function renderCaps() {
  setup = await api('GET', '/rules');
  const names = Object.fromEntries(setup.rules.map((r) => [r.id, r.name]));
  $('capList').replaceChildren(...setup.caps.map((c) => el('div', { class: 'item' },
    el('span', { text: c.name + ': ' + money(c.amount) + ' per ' + c.period + ' (' + c.rule_ids.map((r) => names[r] || r).join(', ') + ')' }),
    can('editor') ? el('button', { class: 'btn danger', type: 'button', text: 'Remove', onclick: (ev) => {
      if (arm(ev.currentTarget, 'Remove cap?')) saveCaps(setup.caps.filter((x) => x !== c), ev.currentTarget);
    } }) : null)));
  $('capRules').replaceChildren(...setup.rules.map((r) => el('option', { value: r.id, text: r.name })));
}
async function saveCaps(caps, where) {
  try { await api('PUT', '/caps', { caps }); await Promise.all([renderCaps(), render(), renderCt()]); return true; }
  catch (e) { say(where && where.isConnected ? where : msg, e.message, 'err'); return false; }
}
$('capForm').hidden = !can('editor');
$('capForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const amount = toCents($('capAmount').value), ids = [...$('capRules').selectedOptions].map((o) => o.value);
  if (!$('capName').value.trim() || !(amount > 0) || !ids.length) { say(e.target, 'A cap needs a name, an amount and at least one rule.', 'err'); return; }
  const cap = { id: 'cap-' + Date.now(), name: $('capName').value.trim(), rule_ids: ids, period: $('capPeriod').value, amount };
  if (await busy(submitter(e), () => saveCaps([...setup.caps, cap], e.target))) { $('capName').value = ''; $('capAmount').value = ''; say(e.target, 'Cap added.', 'ok'); }
});
renderCaps().catch((e) => say(msg, e.message, 'err'));
