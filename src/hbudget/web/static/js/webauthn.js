// Passkeys in the browser (D-143): the server's JSON to what navigator.credentials wants, and back. Written out because
// the built-in JSON helpers are missing in browsers that are only a few years old.
export const supported = () => !!(window.PublicKeyCredential && navigator.credentials);

const bytes = (text) => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
const text = (buf) => btoa(Array.from(new Uint8Array(buf), (b) => String.fromCharCode(b)).join('')).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const ids = (list) => (list || []).map((c) => ({ ...c, id: bytes(c.id) }));

function answer(cred, fields) {
  const response = {};
  for (const f of fields) if (cred.response[f]) response[f] = text(cred.response[f]);
  return { id: cred.id, rawId: text(cred.rawId), type: cred.type, response, clientExtensionResults: {} };
}
export async function make(o) {
  const cred = await navigator.credentials.create({ publicKey: { ...o, challenge: bytes(o.challenge), user: { ...o.user, id: bytes(o.user.id) }, excludeCredentials: ids(o.excludeCredentials) } });
  return answer(cred, ['clientDataJSON', 'attestationObject']);
}
export async function use(o) {
  const cred = await navigator.credentials.get({ publicKey: { ...o, challenge: bytes(o.challenge), allowCredentials: ids(o.allowCredentials) } });
  return answer(cred, ['clientDataJSON', 'authenticatorData', 'signature', 'userHandle']);
}
// closing the device's own window is no error worth a red message
export const why = (e) => (e.name === 'NotAllowedError' || e.name === 'AbortError' ? 'Cancelled, or it took too long. Try again.'
  : e.name === 'InvalidStateError' ? 'This device already has a passkey for your account.' : e.message);
