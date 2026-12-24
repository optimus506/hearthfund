// A form in its own window (D-133): a modal <dialog class="sheet"> already in the page, with a .sheet-foot for its
// buttons. Escape, Cancel, Back and a click outside all go through leave(), which asks first when something typed
// would be lost. The look is the reconcile review's (review.js).
import { el } from './api.js';

// what the form holds now, hidden and generated inputs included
const state = (d) => JSON.stringify([...d.querySelectorAll('input, select, textarea')].map((n) =>
  (n.type === 'checkbox' || n.type === 'radio' ? n.checked : n.value)));

/** guard: ask before dropping typed changes. Returns { open, close, leave, clean }. */
export function formSheet(d, { guard = true } = {}) {
  let before = '', opener = null, entry = false;
  const keep = el('button', { class: 'btn primary', type: 'button', text: 'Keep editing', onclick: () => { ask.hidden = true; if (last) last.focus(); } });
  const ask = el('div', { class: 'sheet-ask', role: 'alertdialog', 'aria-label': 'Discard your changes?', hidden: true },
    el('span', { text: 'Discard your changes?' }), keep,
    el('button', { class: 'btn danger', type: 'button', text: 'Discard', onclick: () => close() }));
  let last = null;                                   // where the focus was when we asked
  d.querySelector('.sheet-foot').prepend(ask);
  const dirty = () => guard && state(d) !== before;

  // Closing goes back over the history entry open() added. The promise is done when that is: until then the browser
  // may cancel a click on a link.
  function back() {
    if (!entry) return Promise.resolve();
    entry = false;
    return new Promise((done) => { window.addEventListener('popstate', done, { once: true }); setTimeout(done, 1000); history.back(); });
  }
  function close() { if (d.open) d.close(); return back(); }
  function leave() {
    if (!ask.hidden) { keep.click(); return; }       // a second Escape means "keep editing", never "discard"
    if (!dirty()) { close(); return; }
    last = d.contains(document.activeElement) ? document.activeElement : null;
    ask.hidden = false; keep.focus();
  }
  function open({ from, focus } = {}) {
    opener = from || document.activeElement;
    ask.hidden = true; before = state(d);
    if (!d.open) {
      d.showModal(); d.scrollTop = 0;
      history.pushState({ sheet: d.id }, ''); entry = true;       // Back closes the window, not the page
    }
    document.documentElement.classList.add('sheet-open');
    if (focus) focus.focus();
  }
  d.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); leave(); } });
  d.addEventListener('cancel', (e) => { if (e.target === d) { e.preventDefault(); leave(); } });
  // a click that starts and ends on the backdrop (selecting text and letting go outside is not one)
  let down = false;
  d.addEventListener('pointerdown', (e) => { down = e.target === d; });
  d.addEventListener('click', (e) => { if (down && e.target === d) leave(); });
  for (const b of d.querySelectorAll('[data-leave]')) b.addEventListener('click', leave);
  d.addEventListener('close', () => {
    document.documentElement.classList.remove('sheet-open');
    back();                                          // closed by the browser itself; else done already
    // this event can come after the page has already moved the focus (to the saved item): leave it there then
    if (opener && opener.isConnected && document.activeElement === document.body) opener.focus();
  });
  window.addEventListener('popstate', () => {
    if (!d.open || !entry) return;
    entry = false;
    if (dirty()) { history.pushState({ sheet: d.id }, ''); entry = true; if (ask.hidden) leave(); } else close();
  });
  window.addEventListener('beforeunload', (e) => { if (d.open && dirty()) e.preventDefault(); });
  return { open, close, leave, clean: () => { before = state(d); ask.hidden = true; } };
}

/** A problem shown under its field, until the field changes. */
export function fieldError(input, text) {
  const id = input.id + 'Err';
  let out = document.getElementById(id);
  if (!text) {
    if (out) { out.remove(); input.removeAttribute('aria-invalid'); input.removeAttribute('aria-describedby'); }
    return;
  }
  if (!out) {
    out = el('small', { class: 'field-err', id });
    input.after(out);
    input.setAttribute('aria-invalid', 'true'); input.setAttribute('aria-describedby', id);
    const clear = () => { fieldError(input, ''); input.removeEventListener('input', clear); input.removeEventListener('change', clear); };
    input.addEventListener('input', clear); input.addEventListener('change', clear);
  }
  out.textContent = text;
}
