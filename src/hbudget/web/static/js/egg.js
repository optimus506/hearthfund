// Seven quick clicks on "Hearthfund" in the footer open Hearth flight (D-124), which loads only then.
const brand = document.getElementById('brand');
let clicks = [];
if (brand) {
  brand.addEventListener('click', () => {
    const now = Date.now();
    clicks = [...clicks.filter((t) => now - t < 3000), now];
    if (clicks.length >= 7) {
      clicks = [];
      import('./flight.js').then((m) => m.start()).catch(() => { /* a toy: never in the way */ });
    }
  });
}
