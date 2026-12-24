// More > Reminders (D-131): where and when this member is reminded about bills. Turning on this device asks the
// browser for a push subscription and hands it to the server; everything else is plain forms.
import { $, api, arm, busy, el, longD, isoD, say, submitter } from './api.js';

const KIND = { push: 'Phone or browser', email: 'E-mail', discord: 'Discord' };
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
let state = null;

const post = (path, body) => api('POST', '/reminders' + path, body);

function row(d) {
  const actions = el('div', { class: 'row-actions' });
  const item = el('div', { class: 'item' },
    el('div', { class: 'what' }, el('b', { text: d.label }),
      el('span', { class: 'muted small', text: KIND[d.kind] + (d.last_ok_at && d.confirmed ? ' · last message ' + longD(isoD(new Date(d.last_ok_at))) : '') }),
      d.problem ? el('span', { class: 'small late', text: d.problem }) : null),
    actions);
  if (d.confirmed) {
    const test = el('button', { class: 'btn', type: 'button', text: 'Send a test' });
    test.addEventListener('click', async () => {
      try { await busy(test, () => post('/' + d.id + '/test'), 'Sending…'); say($('msg'), 'Test sent to ' + d.label + '.', 'ok'); } catch (e) { say($('msg'), e.message, 'err'); }
      load();
    });
    actions.append(test);
  } else {
    const code = el('input', { type: 'text', inputmode: 'numeric', maxlength: 6, autocomplete: 'one-time-code', 'aria-label': 'Code sent to ' + d.label, placeholder: 'Code', required: true });
    const form = el('form', { class: 'row-actions' }, code, el('button', { class: 'btn primary', type: 'submit', text: 'Confirm' }));
    form.addEventListener('submit', (e) => { e.preventDefault(); run(e, () => post('/' + d.id + '/confirm', { code: code.value }), 'E-mail reminders are on.'); });
    actions.append(form);
  }
  const off = el('button', { class: 'btn', type: 'button', text: 'Remove' });
  off.addEventListener('click', async () => {
    if (!arm(off, 'Remove?')) return;
    try { show(await api('DELETE', '/reminders/' + d.id)); say($('msg'), 'Removed. Nothing more is sent there.', 'ok'); } catch (e) { say($('msg'), e.message, 'err'); }
  });
  actions.append(off);
  return item;
}

function show(d) {
  state = d;
  $('remList').replaceChildren(...(d.destinations.length ? d.destinations.map(row)
    : [el('div', { class: 'empty', text: 'Nowhere yet, so no reminders are sent. Add at least one below.' })]));
  $('mailForm').hidden = !d.email;
  $('mailNote').hidden = d.email;
}

function fill(w) {
  $('remBefore').value = String(w.days_before); $('remHour').value = String(w.hour);
  $('remDue').checked = w.due_day; $('remLate').checked = w.late; $('remHandled').checked = w.handled;
  $('remZone').textContent = 'Times are in ' + (w.tz || zone).replace(/_/g, ' ') + '.' + (w.tz && w.tz !== zone ? ' Saving switches to this device\'s zone, ' + zone.replace(/_/g, ' ') + '.' : '');
}

const when = () => ({ days_before: Number($('remBefore').value), hour: Number($('remHour').value), due_day: $('remDue').checked, late: $('remLate').checked, handled: $('remHandled').checked, tz: zone });

// the first place added also stores the times as shown, so they count in this person's time zone
async function keepWhen() { if (!state.when.tz) fill((await api('PUT', '/reminders/when', when())).when); }

async function run(e, work, done) {
  try { await busy(submitter(e), async () => { await keepWhen(); show(await work()); }, 'Sending…'); say($('msg'), done, 'ok'); return true; } catch (err) { say($('msg'), err.message, 'err'); return false; }
}

async function load() { try { const d = await api('GET', '/reminders'); show(d); return d; } catch (e) { say($('msg'), e.message, 'err'); return null; } }

// ---------- this device
function deviceName() {
  const u = navigator.userAgent;
  const b = /Edg\//.test(u) ? 'Edge' : /Firefox\//.test(u) ? 'Firefox' : /Chrome\//.test(u) ? 'Chrome' : /Safari\//.test(u) ? 'Safari' : 'Browser';
  const o = /Android/.test(u) ? 'Android' : /iPhone|iPad/.test(u) ? 'iPhone' : /Windows/.test(u) ? 'Windows' : /Mac OS/.test(u) ? 'Mac' : /Linux/.test(u) ? 'Linux' : '';
  return b + (o ? ' on ' + o : '');
}
const bytes = (s) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
const same = (a, b) => a && a.byteLength === b.length && new Uint8Array(a).every((x, i) => x === b[i]);

async function subscribe() {
  if (await Notification.requestPermission() !== 'granted') throw new Error('Notifications are blocked for this site. Allow them in the browser\'s site settings and try again.');
  const reg = await navigator.serviceWorker.ready;
  const key = bytes(state.push_key);
  let sub = await reg.pushManager.getSubscription();
  if (sub && !same(sub.options.applicationServerKey, key)) { await sub.unsubscribe(); sub = null; }   // the server has a new key
  try { sub = sub || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }); } catch { throw new Error('This browser could not sign up for notifications. Check that it is online and allows them.'); }
  const j = sub.toJSON();
  return post('/push', { endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth, label: deviceName() });
}

if (!('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window)) {
  $('pushOn').disabled = true;
  $('pushNote').hidden = false;
  $('pushNote').textContent = window.isSecureContext ? 'This browser has no notifications. On an iPhone, add Hearthfund to the home screen first and open it from there.'
    : 'Notifications need HTTPS. Open Hearthfund at its https address.';
}
$('pushOn').addEventListener('click', async () => {
  try {
    await busy($('pushOn'), async () => { await keepWhen(); show(await subscribe()); }, 'Turning on…');
    say($('msg'), 'This device gets reminders. A first message is on its way.', 'ok');
  } catch (e) { say($('msg'), e.message, 'err'); }
});

// ---------- e-mail, Discord, times
$('mailForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  if (await run(e, () => post('/email', { address: $('mailTo').value }), 'Code sent. Enter it next to the address above.')) e.target.reset();
});
$('discordForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  if (await run(e, () => post('/discord', { url: $('discordUrl').value }), 'Added. A first message is in the channel.')) e.target.reset();
});
$('whenForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  try { const d = await busy(submitter(e), () => api('PUT', '/reminders/when', when())); show(d); fill(d.when); say(e.target, 'Saved.', 'ok'); } catch (err) { say(e.target, err.message, 'err'); }
});

for (let h = 0; h < 24; h++) $('remHour').append(el('option', { value: h, text: (h % 12 || 12) + (h < 12 ? ' AM' : ' PM') }));
load().then((d) => { if (d) fill(d.when); });
