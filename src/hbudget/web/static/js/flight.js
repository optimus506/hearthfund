// Easter egg (D-124): seven quick clicks on "Hearthfund" in the footer. A little hearth flickers, folds into a ship
// (its fire becomes the engine), and flies: shoot the asteroids, dodge the falling embers. Everything is drawn in
// code; the best score stays in this browser (localStorage) and nothing is sent anywhere. Loaded only when opened.

const W = 640, H = 360, TOP = 40;   // TOP: the score line; nothing flies above it
const KEY = 'hearthfund.egg.best';
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

function best() { try { return Number(localStorage.getItem(KEY)) || 0; } catch { return 0; } }
function keepBest(n) { try { localStorage.setItem(KEY, String(n)); } catch { /* private mode: no best */ } }
const rnd = (a, b) => a + Math.random() * (b - a);
const css = (name, fallback) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

let open = null;     // the running flight, so a second trigger does not start another

export function start() {
  if (open) return;
  const d = document.createElement('dialog');
  d.className = 'sheet egg';
  d.setAttribute('aria-labelledby', 'eggTitle');
  const head = document.createElement('div'); head.className = 'sheet-head';
  const h = document.createElement('h2'); h.id = 'eggTitle'; h.tabIndex = -1; h.textContent = 'Hearth flight';
  const close = document.createElement('button'); close.className = 'btn'; close.type = 'button'; close.textContent = 'Close';
  head.append(h, close);
  const body = document.createElement('div'); body.className = 'sheet-body';
  const canvas = document.createElement('canvas'); canvas.width = W; canvas.height = H;
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', 'A small space shooter: a ship shoots asteroids and dodges falling embers.');
  const help = document.createElement('p'); help.className = 'small muted';
  help.textContent = 'Up/Down or W/S to fly, Space to fire. On a phone, hold and drag to fly; it fires while you hold. Esc closes.';
  body.append(canvas, help);
  d.append(head, body);
  document.body.append(d);
  d.showModal();
  document.documentElement.classList.add('sheet-open');
  h.focus();
  open = flight(canvas);
  close.addEventListener('click', () => d.close());
  d.addEventListener('close', () => {
    open.stop(); open = null;
    document.documentElement.classList.remove('sheet-open');
    d.remove();
  });
}

function flight(canvas) {
  const g = canvas.getContext('2d');
  const accent = css('--accent', '#8db3e2'), fire = css('--warn', '#f0b45c'), bad = css('--bad', '#f2867d');
  const dust = Array.from({ length: 70 }, () => ({ x: rnd(0, W), y: rnd(0, H), z: rnd(0.2, 1) }));
  const keys = new Set();
  let pointer = null;           // the y the ship follows while a finger or mouse is down
  let state = 'intro', t0 = performance.now(), last = t0, raf = 0, paused = false;
  let ship, rocks, embers, shots, sparks, score, lives, hurt, cool, clock, spawnR, spawnE, top = best();

  function reset() {
    ship = { x: 70, y: H / 2 }; rocks = []; embers = []; shots = []; sparks = [];
    score = 0; lives = 3; hurt = 0; cool = 0; clock = 0; spawnR = 0.6; spawnE = 2.5;
  }
  reset();

  const down = (e) => {
    if (['ArrowUp', 'ArrowDown', 'w', 'W', 's', 'S', ' '].includes(e.key)) {
      e.preventDefault();
      keys.add(e.key.length === 1 ? e.key.toLowerCase() : e.key);
      if (e.key === ' ' && state === 'over') { reset(); state = 'play'; }
    }
  };
  const up = (e) => keys.delete(e.key.length === 1 ? e.key.toLowerCase() : e.key);
  const yOf = (e) => { const r = canvas.getBoundingClientRect(); return (e.clientY - r.top) * H / r.height; };
  const pdown = (e) => {
    e.preventDefault(); canvas.setPointerCapture(e.pointerId); pointer = yOf(e);
    if (state === 'over') { reset(); state = 'play'; }
  };
  const pmove = (e) => { if (pointer !== null) pointer = yOf(e); };
  const pup = () => { pointer = null; };
  const vis = () => { paused = document.hidden; last = performance.now(); };
  addEventListener('keydown', down); addEventListener('keyup', up);
  canvas.addEventListener('pointerdown', pdown); canvas.addEventListener('pointermove', pmove);
  canvas.addEventListener('pointerup', pup); canvas.addEventListener('pointercancel', pup);
  document.addEventListener('visibilitychange', vis);

  function burst(x, y, colour, n) {
    for (let i = 0; i < (calm ? Math.ceil(n / 3) : n); i++) {
      sparks.push({ x, y, vx: rnd(-120, 120), vy: rnd(-120, 120), life: rnd(0.3, 0.7), colour });
    }
  }

  function step(dt) {
    const speed = 1 + clock / 45;                       // slowly harder
    for (const s of dust) { s.x -= s.z * (calm ? 20 : 60) * speed * dt; if (s.x < 0) { s.x = W; s.y = rnd(0, H); } }
    for (const p of sparks) { p.x += p.vx * dt; p.y += p.vy * dt; p.life -= dt; }
    sparks = sparks.filter((p) => p.life > 0);
    if (state !== 'play') return;
    clock += dt; score += dt * 2;
    // fly
    let vy = 0;
    if (keys.has('ArrowUp') || keys.has('w')) vy -= 1;
    if (keys.has('ArrowDown') || keys.has('s')) vy += 1;
    if (pointer !== null) vy = Math.max(-1, Math.min(1, (pointer - ship.y) / 20));
    ship.y = Math.max(TOP + 12, Math.min(H - 16, ship.y + vy * 240 * dt));
    // fire
    cool -= dt;
    if ((keys.has(' ') || pointer !== null) && cool <= 0) { shots.push({ x: ship.x + 18, y: ship.y }); cool = 0.22; }
    for (const s of shots) s.x += 420 * dt;
    // asteroids from the right; embers falling from above
    spawnR -= dt; spawnE -= dt;
    if (spawnR <= 0) {
      const r = rnd(10, 24);
      rocks.push({ x: W + r, y: rnd(TOP + r, H - r), r, hp: r > 18 ? 2 : 1, v: rnd(70, 130) * speed, spin: rnd(0, 6),
        edges: Array.from({ length: 9 }, () => rnd(0.75, 1.1)) });
      spawnR = rnd(0.5, 1.2) / Math.sqrt(speed);
    }
    if (spawnE <= 0 && clock > 4) {
      embers.push({ x: rnd(W * 0.3, W + 40), y: -10, vx: rnd(-90, -40) * speed, vy: rnd(60, 110) * speed });
      spawnE = rnd(1.2, 2.6) / Math.sqrt(speed);
    }
    for (const a of rocks) { a.x -= a.v * dt; a.spin += dt; }
    for (const e of embers) { e.x += e.vx * dt; e.y += e.vy * dt; }
    // hits
    for (const s of shots) {
      for (const a of rocks) {
        if (a.hp > 0 && !s.gone && Math.hypot(s.x - a.x, s.y - a.y) < a.r) {
          s.gone = true; a.hp -= 1;
          if (a.hp <= 0) { score += a.r > 18 ? 25 : 10; burst(a.x, a.y, accent, 10); }
        }
      }
    }
    hurt -= dt;
    if (hurt <= 0) {
      const hit = rocks.find((a) => a.hp > 0 && Math.hypot(ship.x - a.x, ship.y - a.y) < a.r + 9)
        || embers.find((e) => !e.gone && Math.hypot(ship.x - e.x, ship.y - e.y) < 12);
      if (hit) {
        if ('hp' in hit) hit.hp = 0; else hit.gone = true;
        lives -= 1; hurt = 1.5; burst(ship.x, ship.y, fire, 16);
        if (lives <= 0) {
          state = 'over';
          if (Math.floor(score) > top) { top = Math.floor(score); keepBest(top); }
        }
      }
    }
    shots = shots.filter((s) => !s.gone && s.x < W + 10);
    rocks = rocks.filter((a) => a.hp > 0 && a.x > -40);
    embers = embers.filter((e) => !e.gone && e.y < H + 20 && e.x > -20);
  }

  function flame(x, y, size, now) {
    const f = 0.8 + 0.2 * Math.sin(now / 70) + (calm ? 0 : rnd(-0.08, 0.08));
    g.fillStyle = fire;
    g.beginPath(); g.moveTo(x - size * 0.5, y); g.quadraticCurveTo(x, y - size * 1.6 * f, x + size * 0.5, y); g.fill();
    g.fillStyle = bad;
    g.beginPath(); g.moveTo(x - size * 0.25, y); g.quadraticCurveTo(x, y - size * 0.9 * f, x + size * 0.25, y); g.fill();
  }

  function hearth(cx, cy, k, now) {
    // a brick fireplace with a fire in it; k shrinks it into the ship
    g.save(); g.translate(cx, cy); g.scale(k, k);
    g.fillStyle = '#6b3a2e'; g.fillRect(-40, -50, 80, 60);
    g.fillStyle = '#4a2820'; g.fillRect(-48, -58, 96, 10);
    g.save(); g.beginPath(); g.rect(-40, -50, 80, 60); g.clip();
    g.strokeStyle = '#3a1f19'; g.lineWidth = 1;
    for (let row = 0; row < 6; row++) {
      for (let col = 0; col < 5; col++) g.strokeRect(-40 + col * 20 + (row % 2) * 10 - 10, -50 + row * 10, 20, 10);
    }
    g.restore();
    g.fillStyle = '#0b0d12'; g.beginPath(); g.moveTo(-22, 10); g.lineTo(-22, -18); g.arc(0, -18, 22, Math.PI, 0); g.lineTo(22, 10); g.fill();
    flame(0, 8, 18, now);
    g.restore();
  }

  function drawShip(x, y, now, alpha) {
    g.save(); g.globalAlpha = alpha;
    if (hurt > 0 && Math.floor(now / 100) % 2) g.globalAlpha = alpha * 0.35;
    g.save(); g.translate(x - 14, y); g.rotate(-Math.PI / 2); flame(0, 0, 9, now); g.restore();   // the hearth's fire
    g.fillStyle = accent;
    g.beginPath(); g.moveTo(x + 18, y); g.lineTo(x - 12, y - 11); g.lineTo(x - 6, y); g.lineTo(x - 12, y + 11); g.closePath(); g.fill();
    g.fillStyle = '#6b3a2e'; g.fillRect(x - 6, y - 4, 12, 8);                                    // a bit of brick
    g.restore();
  }

  function text(s, x, y, size, align = 'center', colour = '#e7ebf3') {
    g.fillStyle = colour; g.font = '600 ' + size + 'px system-ui, sans-serif'; g.textAlign = align; g.fillText(s, x, y);
  }

  function draw(now) {
    g.fillStyle = '#070912'; g.fillRect(0, 0, W, H);
    for (const s of dust) { g.fillStyle = 'rgba(231,235,243,' + (0.3 + s.z * 0.6) + ')'; g.fillRect(s.x, s.y, s.z * 2, s.z * 2); }
    if (state === 'intro') {
      const t = (now - t0) / 1000;
      const k = t < 1.4 ? 1 : Math.max(0, 1 - (t - 1.4) / 0.8);
      const cx = W / 2 + (ship.x - W / 2) * (1 - k), cy = H / 2 + 20 + (ship.y - H / 2 - 20) * (1 - k);
      if (k > 0) hearth(cx, cy, 0.4 + 0.6 * k, now);
      if (k < 1) drawShip(cx, cy, now, 1 - k);
      if (t < 1.4) text('A warm hearth…', W / 2, H - 40, 16);
      else text('…takes off!', W / 2, H - 40, 16);
      if (t > 2.4) state = 'play';
    } else {
      for (const a of rocks) {
        g.save(); g.translate(a.x, a.y); g.rotate(a.spin); g.fillStyle = a.hp > 1 ? '#7d8597' : '#9aa2b3';
        g.beginPath();
        a.edges.forEach((e, i) => { const ang = i / a.edges.length * Math.PI * 2; g.lineTo(Math.cos(ang) * a.r * e, Math.sin(ang) * a.r * e); });
        g.closePath(); g.fill(); g.restore();
      }
      for (const e of embers) {
        g.fillStyle = fire; g.beginPath(); g.arc(e.x, e.y, 6, 0, Math.PI * 2); g.fill();
        g.fillStyle = bad; g.beginPath(); g.arc(e.x - e.vx * 0.04, e.y - e.vy * 0.04, 4, 0, Math.PI * 2); g.fill();
      }
      g.fillStyle = fire; for (const s of shots) g.fillRect(s.x, s.y - 1.5, 10, 3);
      if (state === 'play' || hurt > 0) drawShip(ship.x, ship.y, now, 1);
      g.fillStyle = 'rgba(7,9,18,.85)'; g.fillRect(0, 0, W, TOP - 6);
      text('Score ' + Math.floor(score), 12, 24, 15, 'left');
      text('♥'.repeat(Math.max(0, lives)), W - 12, 24, 15, 'right', bad);
      if (top) text('Best ' + top, W / 2, 24, 13, 'center', '#8f98aa');
      if (state === 'over') {
        text('The fire went out', W / 2, H / 2 - 10, 26);
        text('Score ' + Math.floor(score) + (Math.floor(score) >= top && top ? ' · new best!' : ''), W / 2, H / 2 + 20, 16);
        text('Space or tap to fly again', W / 2, H / 2 + 48, 14, 'center', '#8f98aa');
      }
    }
    for (const p of sparks) { g.globalAlpha = Math.max(0, p.life / 0.7); g.fillStyle = p.colour; g.fillRect(p.x, p.y, 3, 3); }
    g.globalAlpha = 1;
    if (paused) text('Paused', W / 2, H / 2, 20);
  }

  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    if (!paused) step(dt);
    draw(now);
    raf = requestAnimationFrame(frame);
  }
  raf = requestAnimationFrame(frame);

  return {
    stop() {
      cancelAnimationFrame(raf);
      removeEventListener('keydown', down); removeEventListener('keyup', up);
      document.removeEventListener('visibilitychange', vis);
    },
    state: () => state,
  };
}
