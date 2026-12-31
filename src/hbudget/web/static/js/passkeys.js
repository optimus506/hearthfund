// Account > Passkeys: add one, remove one.
import { api, apiCode, $, say, busy, submitter, arm } from './api.js';
import { supported, make, why } from './webauthn.js';

const msg = $('pkMsg'), form = $('pkForm');
if (form && !supported()) { form.hidden = true; say(msg, 'This browser does not support passkeys.', 'err'); }
if (form) form.addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    await busy(submitter(e), async () => {
      const { publicKey } = await apiCode('POST', '/account/passkeys/start', { password: $('pkPass').value }, { absolute: true });
      const credential = await make(publicKey);
      await api('POST', '/account/passkeys/finish', { credential, name: $('pkName').value.trim() }, { absolute: true });
    });
    location.reload();
  } catch (err) { say(msg, why(err), 'err'); }
});
for (const b of document.querySelectorAll('[data-remove]')) b.addEventListener('click', async () => {
  if (!arm(b, 'Remove it?')) return;
  try { await api('DELETE', '/account/passkeys/' + b.dataset.remove, undefined, { absolute: true }); location.reload(); } catch (err) { say(msg, err.message, 'err'); }
});
