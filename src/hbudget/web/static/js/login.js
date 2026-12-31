// Sign-in page: the passkey button (D-143), shown only when this browser can use one.
import { supported, use, why } from './webauthn.js';

const box = document.getElementById('pkBox'), btn = document.getElementById('pkSignIn'), msg = document.getElementById('pkMsg');
const csrf = document.querySelector('input[name="csrf_token"]').value;
async function post(path, body) {
  const res = await fetch(path, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.message || 'Request failed (' + res.status + ')');
  return data;
}
if (supported()) box.hidden = false;
btn.addEventListener('click', async () => {
  btn.disabled = true; msg.hidden = true;
  try {
    const { publicKey } = await post('/login/passkey/start', {});
    const { to } = await post('/login/passkey/finish', { credential: await use(publicKey) });
    location.href = to;
  } catch (e) { msg.textContent = why(e); msg.hidden = false; btn.disabled = false; }
});
