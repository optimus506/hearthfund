// The scene beside a theme (D-137): a fish tank, a forest, handwriting, a sunset sky or raining code, by day or
// by night. It is decoration only: hidden from screen readers, never behind text, paused when the page is not seen. A theme names a
// scene; everything it shows is drawn here. Positions are set through the CSSOM (the content policy allows no
// inline styles) and come from fixed numbers, so a scene looks the same on every page.
import { el, svg } from './api.js';

const WIDE = matchMedia('(min-width: 1180px)');       // room for a scene beside the 920px column
const root = document.documentElement;

// ---------- small helpers
function put(node, css) { Object.assign(node.style, css); return node; }
const div = (cls, css, ...kids) => put(el('div', { class: cls }, ...kids), css || {});
// an animation that is already part-way through when the page opens; paused, it is a still picture
const time = (node, seconds, part) => put(node, { animationDuration: seconds + 's', animationDelay: (-seconds * part).toFixed(2) + 's' });
function draw(w, h, box) { return svg('svg', { width: w, height: h, viewBox: box || '0 0 ' + w + ' ' + h, focusable: 'false' }); }
const p = (s, d, fill, more) => svg('path', { d, fill, ...more }, s);
const dot = (s, cx, cy, r, fill, more) => svg('circle', { cx, cy, r, fill, ...more }, s);
const line = { fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };

// the free sides of the page (one box, the strip, on a narrow screen)
function sides(stage, wide) {
  const all = wide ? [div('side'), div('side r')] : [div('side')];
  stage.append(...all);
  return all;
}

function twinkles(stage, n, wide) {
  for (let i = 0; i < n; i++) {
    const s = draw(6, 6);
    dot(s, 3, 3, 1 + (i % 3) * .6, '#f4f1ff');
    stage.append(time(div('at soft', { left: (i * 37.7) % 100 + '%', top: (i * 23.3) % (wide ? 60 : 55) + '%' }, s), 6 + (i % 5) * 2, (i * .29) % 1));
  }
}
function moon(stage, colour, wide) {
  const s = draw(64, 64);
  p(s, 'M40 6a27 27 0 1 0 18 38A23 23 0 0 1 40 6z', colour);
  stage.append(div('at', wide ? { right: '4%', top: '9%' } : { right: '6%', top: '8px' }, s));
}

// ---------- Lagoon: a fish tank
const FISH = [['#ff9f43', '#ffd8a8'], ['#e4577a', '#ffc2d1'], ['#3f7fd0', '#bcd9ff'], ['#f2c230', '#fff0b3'], ['#7a5bc7', '#d9ccff'], ['#19a08a', '#b5f0e4']];
const GLOW = [['#5ff2e2', '#d5fffa'], ['#8fb4ff', '#e2ebff'], ['#ffb3f0', '#ffe6fb']];
function fish([body, stripe], night, left, i) {
  const s = draw(64, 40), g = svg('g', left ? { transform: 'translate(64 0) scale(-1 1)' } : {}, s);     // drawn swimming right
  if (night) { dot(g, 36, 20, 19, body, { opacity: .16 }); dot(g, 36, 20, 14, body, { opacity: .16 }); }
  p(g, 'M16 20 2 9q5 11 0 22z', body, { class: 'tail' });
  if (i % 2) {                                                                                            // a tall one
    p(g, 'M30 8q8-9 16 2z M30 32q8 8 14-2z', body, { opacity: .8 });
    svg('ellipse', { cx: 36, cy: 20, rx: 21, ry: 14, fill: body }, g);
    p(g, 'M30 7q-5 13 0 26h6q-5-13 0-26z', stripe);
  } else {
    p(g, 'M28 11q10-9 14 1z', body, { opacity: .8 });
    svg('ellipse', { cx: 35, cy: 20, rx: 22, ry: 10, fill: body }, g);
    p(g, 'M16 20q20 7 40 1-18 12-40-1z', stripe);
  }
  dot(g, 49, 17, 3, '#fff'); dot(g, 50, 17, 1.6, '#10232b');
  return s;
}
function plant(h, colour) {
  const s = draw(46, h, '0 0 46 100');
  s.setAttribute('preserveAspectRatio', 'none');
  for (const d of ['M22 100C10 74 32 52 20 4', 'M26 100C38 78 22 60 36 26', 'M18 100C6 84 16 66 8 40']) svg('path', { d, stroke: colour, 'stroke-width': 5, ...line }, s);
  return s;
}
function lagoon(stage, night, wide) {
  const green = night ? ['#1f6a5c', '#17514f'] : ['#4fae8b', '#2f8f83'], sand = night ? '#16323a' : '#ecd9ae';
  if (!night) for (let i = 0; i < (wide ? 6 : 4); i++) stage.append(time(div('ray soft', { left: (wide ? [2, 9, 15, 82, 89, 96] : [8, 34, 58, 84])[i] + '%' }), 8 + i, i * .21));
  for (const [k, side] of sides(stage, wide).entries()) {
    const heights = wide ? [190, 120, 230, 90] : [84, 52, 100, 60];
    heights.forEach((h, i) => side.append(div('at', { left: (wide ? [-2, 24, 52, 78] : [2, 14, 78, 90])[(i + k) % 4] + '%', bottom: '6px' },
      time(div('sway', {}, plant(h, green[(i + k) % 2])), 6 + i, i * .3 + k * .2))));
    const floor = draw('100%', 34, '0 0 200 34');
    floor.setAttribute('preserveAspectRatio', 'none');
    p(floor, 'M0 34V16Q30 4 70 13T140 12T200 10V34z', sand);
    side.append(div('at', { left: 0, right: 0, bottom: 0 }, floor));
    for (let i = 0; i < (wide ? 6 : 5); i++) {
      const r = 4 + (i * 3) % 6, b = draw(2 * r + 2, 2 * r + 2);
      dot(b, r + 1, r + 1, r, night ? '#8fd8e8' : '#ffffff', { opacity: night ? .35 : .75, stroke: night ? '#8fd8e8' : '#6bb7c9', 'stroke-width': 1 });
      dot(b, r * .7 + 1, r * .7 + 1, r * .25, '#fff');
      side.append(time(div('rise', { left: 8 + (i * 31 + k * 17) % 84 + '%' }, b), 11 + (i * 5) % 9, (i * .37 + k * .13) % 1));
    }
  }
  const kinds = night ? GLOW : FISH, n = wide ? (night ? 5 : 8) : (night ? 2 : 3);
  for (let i = 0; i < n; i++) {
    const back = i % 2 === 1, top = wide ? 12 + (i * 29) % 70 : 10 + (i * 23) % 50;
    const size = put(fish(kinds[i % kinds.length], night, back, i), { width: (wide ? 46 + (i * 13) % 34 : 44) + 'px', height: 'auto' });
    // on a wide screen most of the way is behind the page, so they start where they can be seen
    const start = wide ? [.16, .19, .89, .93, .2, .87, .14, .95][i] : (.2 + i * .31) % 1;
    stage.append(time(div('lane' + (back ? ' back' : ''), { top: top + '%' }, time(div('bob', {}, size), 3 + i % 3, i * .3)), (wide ? 70 : 34) + (i * 11) % 30, start));
  }
}

// ---------- Forest: trees; leaves and butterflies by day, lightning bugs by night
function pine(h, colour) {
  const s = draw(h * .56, h, '0 0 56 100');
  svg('rect', { x: 25, y: 84, width: 6, height: 16, fill: colour[1] }, s);
  p(s, 'M28 0 44 32H37L50 60H42L56 88H0L14 60H6L19 32H12z', colour[0]);
  return s;
}
function broad(h, colour) {
  const s = draw(h * .7, h, '0 0 70 100');
  p(s, 'M32 100 33 62 24 50 34 56 36 44 38 58 48 50 39 64 41 100z', colour[1]);
  dot(s, 35, 26, 22, colour[0]); dot(s, 19, 38, 17, colour[0]); dot(s, 52, 38, 17, colour[0]); dot(s, 36, 44, 17, colour[0]);
  return s;
}
function forest(stage, night, wide) {
  const near = night ? ['#1c3a27', '#2a2018'] : ['#5d9a68', '#8a6a4a'], far = night ? ['#16291d', '#1d1812'] : ['#a9cfac', '#b9a58c'];
  if (night) { twinkles(stage, wide ? 34 : 14, wide); moon(stage, '#f3ecc8', wide); }
  const boxes = sides(stage, wide);
  for (const [k, side] of boxes.entries()) {
    const back = wide ? [[-8, 250], [34, 300], [70, 240]] : [[4, 84], [20, 104], [47, 78], [66, 100], [86, 88]];
    const front = wide ? [[-24, 330, 1], [14, 210, 0], [48, 260, 1], [82, 180, 0]] : [[-3, 118, 1], [11, 76, 0], [34, 92, 1], [57, 70, 0], [75, 112, 1], [92, 80, 0]];
    for (const [x, h] of back) side.append(div('at', { left: (x + k * 9) + '%', bottom: '14px' }, pine(h, far)));
    front.forEach(([x, h, kind], i) => side.append(div('at', { left: (x - k * 7) + '%', bottom: '4px' },
      time(div(night ? '' : 'sway', {}, (kind ? pine : broad)(h, near)), 9 + i, .5))));
    for (const s of side.querySelectorAll('.sway')) s.classList.add('gentle');
    const ground = draw('100%', 26, '0 0 200 26');
    ground.setAttribute('preserveAspectRatio', 'none');
    p(ground, 'M0 26V12Q40 2 90 10T200 8V26z', night ? '#13241a' : '#8dbb8b');
    side.append(div('at', { left: 0, right: 0, bottom: 0 }, ground));
    if (night) {
      for (let i = 0; i < (wide ? 11 : 12); i++) {
        const b = draw(22, 22);
        dot(b, 11, 11, 10, '#d8ff6a', { opacity: .16 }); dot(b, 11, 11, 5.5, '#e2ff85', { opacity: .35 }); dot(b, 11, 11, 2.4, '#fbffd9');
        side.append(time(div('at wander', { left: 5 + (i * 41 + k * 23) % 86 + '%', bottom: (wide ? 6 + (i * 17) % 52 : 8 + (i * 19) % 62) + '%' },
          time(div('glow', {}, b), 4 + i % 4, (i * .27 + k * .4) % 1)), 11 + i % 5, (i * .19) % 1));
      }
    } else {
      for (let i = 0; i < (wide ? 5 : 4); i++) {
        const l = draw(18, 18);
        p(l, 'M2 16Q1 3 16 2 17 15 2 16z', ['#d99a3a', '#b9b23c', '#7fae52', '#cf7440', '#d9b44a'][i]);
        svg('path', { d: 'M3 15 13 5', stroke: '#00000033', ...line }, l);
        side.append(time(div('fall', { left: 6 + (i * 33 + k * 15) % 80 + '%' }, time(div('turn', {}, l), 4 + i % 3, i * .3)), (wide ? 22 : 12) + i * 3, (i * .23 + k * .5) % 1));
      }
      const b = draw(30, 26), g = svg('g', { class: 'flap' }, b);
      p(g, 'M15 13C8-2-2 4 3 12 0 22 9 26 15 14 21 26 30 22 27 12 32 4 22-2 15 13z', k ? '#6c8fe0' : '#f0a03c');
      svg('path', { d: 'M15 7v13', stroke: '#3b3026', 'stroke-width': 2, ...line }, b);
      side.append(time(div('at wander', { left: 45 - k * 20 + '%', bottom: wide ? 46 + k * 12 + '%' : '50%' }, time(div('bob', {}, b), 2.4, .3)), 15 + k * 4, .4));
    }
  }
}

// ---------- Ledger paper: notes in the margins, one of them being written. Words and school sums only: nothing that
// could be taken for a figure of the budget.
const NOTES = [['Dear diary,', 24], ['two dozen eggs', 18], ['carry the one…', 20], ['tea, sugar, flour', 18], ['mend the gate', 19], ['a penny saved', 22], ['is a penny earned', 18], ['ask about the apples', 16]];
function words(text, size) {
  const s = draw(size * text.length * .62 + 12, size * 1.7);
  svg('text', { x: 4, y: size * 1.15, 'font-size': size, class: 'hand' }, s).textContent = text;
  return s;
}
function ledger(stage, night, wide) {
  const ink = night ? '#b79a6b' : '#8a5a2b';
  for (const [k, side] of sides(stage, wide).entries()) {
    const spots = wide ? [[6, 9], [16, 24], [4, 39], [14, 55]] : night ? [[4, 10], [50, 12]] : [[4, 10], [50, 12], [8, 56]];     // the candle takes the third one's place
    spots.forEach(([x, y], i) => {
      const [text, size] = NOTES[(i + k * 4) % NOTES.length], note = words(text, size);
      const writing = i === (k || (night && !wide) ? 1 : 2);
      side.append(div('at', { left: x + '%', top: y + '%', opacity: .75, transform: 'rotate(' + [-5, 3, -3, 4][(i + k) % 4] + 'deg)' },
        writing ? time(div('write', {}, time(div('', {}, note), 16, .6)), 16, .6) : note));
    });
    // a coffee ring, a flourish and a pen
    const ring = draw(120, 120);
    for (const [r, w, o] of [[50, 5, .22], [46, 2, .3], [53, 1, .3]]) dot(ring, 60, 60, r, 'none', { stroke: ink, 'stroke-width': w, opacity: o, 'stroke-dasharray': r === 50 ? '250 64' : '180 20' });
    if (k || !wide) side.append(div('at', wide ? { left: '18%', top: '68%' } : { right: '4%', top: '30px' }, ring));
    const swirl = draw(150, 44);
    svg('path', { d: 'M4 30C30 2 52 40 74 22S58 2 54 18s34 26 58 8 26-8 34 0', stroke: ink, 'stroke-width': 2, opacity: .5, ...line }, swirl);
    if (!k && wide) side.append(div('at', { left: '8%', top: '70%' }, swirl));
    if (!k) {
      const pen = draw(120, 120);
      p(pen, 'M14 106Q30 52 108 8 104 62 34 92z', night ? '#d9c9a4' : '#c9a873', { opacity: .75 });
      svg('path', { d: 'M8 114Q40 66 104 12', stroke: ink, 'stroke-width': 2, ...line }, pen);
      side.append(div('at', wide ? { left: '20%', bottom: '3%' } : { left: '52%', bottom: '4px' }, time(div('sway', {}, pen), 8, .5)));
    }
    if (night && (k || !wide)) {                                       // a candle to write by
      const c = draw(90, 150, '0 0 90 150');
      dot(c, 45, 42, 40, '#ffd27a', { opacity: .12, class: 'soft' }); dot(c, 45, 42, 24, '#ffd27a', { opacity: .16 });
      p(c, 'M45 22q12 16 0 28-12-12 0-28z', '#ffcf6b');
      svg('rect', { x: 36, y: 54, width: 18, height: 76, rx: 3, fill: '#e9dcc0', opacity: .85 }, c);
      p(c, 'M20 130h50l-8 14H28z', '#8a6b3d');
      side.append(div('at', wide ? { right: '14%', bottom: '2%' } : { left: '34%', bottom: 0 }, wide ? c : put(c, { width: '60px', height: '100px' })));
    }
  }
}

// ---------- Sunset: a low sun and slow clouds; a clear sky at night
function cloud(w, colour) {
  const s = draw(w, w * .4, '0 0 100 40');
  p(s, 'M14 38a12 12 0 0 1 2-24 18 18 0 0 1 33-7 15 15 0 0 1 26 8 12 12 0 0 1 9 23z', colour);
  return s;
}
function sunset(stage, night, wide) {
  if (night) { twinkles(stage, wide ? 60 : 24, wide); moon(stage, '#ffdcc8', wide); }
  const boxes = sides(stage, wide);
  if (!night) {
    const sun = draw(170, 170);
    for (const [r, o] of [[84, .14], [66, .22], [48, .95]]) dot(sun, 85, 85, r, '#ff9b62', { opacity: o });
    boxes[boxes.length - 1].append(div('at', wide ? { left: '12%', bottom: '40px' } : { left: '58%', bottom: '-46px' }, sun));
  }
  for (const [k, side] of boxes.entries()) {
    const hills = draw('100%', wide ? 130 : 56, '0 0 200 100');
    hills.setAttribute('preserveAspectRatio', 'none');
    p(hills, 'M0 100V60Q50 10 100 50T200 40V100z', night ? '#3a2341' : '#eab3a8'); p(hills, 'M0 100V80Q60 40 120 76T200 66V100z', night ? '#2b1a33' : '#d88f93');
    side.append(div('at' + (k ? ' r' : ''), { left: 0, right: 0, bottom: 0 }, hills));
  }
  for (let i = 0; i < (wide ? 6 : 3); i++) {
    const c = cloud((wide ? 110 : 70) + (i * 37) % 70, night ? '#5a3c5f' : ['#ffd0c2', '#f7b9b4', '#ffe0cc'][i % 3]);
    stage.append(time(div('lane', { top: (wide ? 6 + (i * 19) % 58 : 4 + i * 17) + '%', opacity: night ? .5 : .9 }, c), (wide ? 150 : 90) + i * 23, (wide ? [.15, .92, .19, .88, .13, .95] : [.2, .5, .8])[i]));
  }
}

// ---------- Raining code: columns of signs. They are drawn here as strokes in a 10 by 12 box, because not every device
// has a font for them, and none is a digit: nothing that could be taken for a figure of the budget.
const SIGNS = [
  [[0, 1, 10, 1, 6, 5], [5, 4, 5, 7, 1, 12]], [[9, 0, 1, 6], [6, 3, 6, 12]], [[5, 0, 5, 2], [1, 6, 1, 2, 9, 2, 8, 8, 3, 12]],
  [[1, 1, 9, 1], [5, 1, 5, 11], [0, 11, 10, 11]], [[0, 3, 9, 3, 8, 11, 6, 11], [5, 0, 4, 7, 0, 12]], [[1, 3, 9, 2], [0, 7, 10, 6], [4, 0, 6, 12]],
  [[4, 0, 0, 6], [3, 2, 9, 2, 7, 8, 2, 12], [3, 5, 7, 8]], [[0, 4, 10, 4], [3, 1, 3, 7], [7, 0, 7, 7, 3, 12]], [[1, 1, 8, 1, 5, 7, 0, 12], [5, 7, 10, 12]],
  [[1, 1, 2, 4], [5, 0, 6, 3], [9, 1, 8, 7, 2, 12]], [[2, 1, 8, 1], [0, 5, 10, 5], [5, 5, 5, 8, 2, 12]], [[3, 0, 3, 12], [3, 5, 8, 8]],
  [[1, 0, 1, 11, 9, 11], [1, 5, 8, 3]], [[0, 3, 10, 3], [5, 0, 5, 12], [2, 6, 0, 10], [8, 6, 10, 10]], [[4, 0, 1, 10, 9, 9], [7, 6, 10, 12]],
  [[8, 0, 5, 7, 0, 12], [2, 3, 9, 10]], [[1, 1, 9, 1], [0, 5, 10, 5], [4, 1, 4, 11, 9, 11]], [[1, 6, 1, 1, 9, 1, 8, 7, 3, 12]],
];
const SIGN = 17;                                       // from one sign to the next
function drop(n, seed, colours, size) {
  const s = draw(12 * size, n * SIGN * size, '-1 -2 12 ' + n * SIGN);
  const parts = ['', '', '', ''];                      // far tail, tail, body, head: one path each
  for (let i = 0; i < n; i++) {
    const sign = SIGNS[(seed * 7 + i * i * 5 + i * 3) % SIGNS.length], flip = (seed + i) % 3 === 0;
    const at = i === n - 1 ? 3 : Math.floor(i / (n - 1) * 3);
    for (const l of sign) for (let j = 0; j < l.length; j += 2) parts[at] += (j ? 'L' : 'M') + (flip ? 10 - l[j] : l[j]) + ' ' + (l[j + 1] + i * SIGN);
  }
  parts.forEach((d, i) => svg('path', { d, stroke: colours[i === 3 ? 1 : 0], opacity: [.2, .5, .85, 1][i], 'stroke-width': 1.5, ...line }, s));
  return s;
}
function code(stage, night, wide) {
  const colours = night ? ['#19c94b', '#d6ffe0'] : ['#5fae78', '#0a5c2a'];
  // enough columns for the window at its widest, so making it bigger leaves no bare edge; past 48 they stand further apart
  const most = Math.max(innerWidth, screen.width), room = wide ? most / 2 - 460 : Math.min(most, 1180);
  const gap = Math.max(wide ? 21 : 26, room / 48), n = Math.ceil(room / gap);
  for (const [k, side] of sides(stage, wide).entries()) {
    for (let i = 0; i < n; i++) {
      const seed = i * 5 + k * 3 + 1, far = seed % 3 === 0, size = far ? .7 : 1, signs = wide ? 13 + (seed * 7) % 12 : 5 + seed % 4;
      const tail = signs * SIGN * size, c = div('rain', { [k ? 'right' : 'left']: 4 + i * gap + 'px', height: 'calc(100% + ' + tail + 'px)', opacity: far ? .55 : 1 }, drop(signs, seed, colours, size));
      side.append(time(c, (wide ? 13 : 7) + (seed * 11) % 9 + (far ? 5 : 0), (i * .382 + k * .21) % 1));
    }
  }
}

// ---------- showing it
const SCENES = { lagoon, forest, ledger, sunset, code };
let stage = null, shown = '';

export function show() {
  const { scene, motion } = document.body.dataset, wide = WIDE.matches;
  const night = getComputedStyle(root).colorScheme === 'dark', key = [scene, motion, wide, night].join();
  if (key === shown) return;                 // a colour changed, not the scene: let it go on
  shown = key;
  if (stage) { stage.remove(); stage = null; }
  if (!SCENES[scene] || motion === 'off') return;
  stage = div('scene ' + (wide ? 'wide cut' : 'strip-end') + (motion === 'still' ? ' still' : ''));
  stage.setAttribute('aria-hidden', 'true');
  stage.dataset.show = scene + (night ? '-night' : '-day');
  SCENES[scene](stage, night, wide);
  if (wide) document.body.prepend(stage); else document.querySelector('.wrap').append(stage);
}
document.addEventListener('visibilitychange', () => {
  if (stage) stage.classList.toggle('still', document.hidden || document.body.dataset.motion === 'still');
});
window.addEventListener('themechange', show);
WIDE.addEventListener('change', show);
show();
