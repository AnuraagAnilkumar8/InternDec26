/* Lantern Reach: the city drawn behind the app, on ONE canvas.
 *
 *   <canvas id="world" data-mode="city|ambient">
 *
 * city    : the hub. Full-height skyline, hero towers that carry the locations,
 *           signs, traffic, searchlights, rain, haze, data packets between towers.
 * ambient : every other page. A lower, dimmer skyline behind the panels.
 *
 * Static parts (sky, building layers, signs in both lit/dim states, grain) are
 * pre-rendered to offscreen canvases on resize; each frame only composites them
 * and draws the few moving things. The loop stops while the tab is hidden, and
 * with effects Off it draws a single still frame.
 *
 * window.neonWorld = { anchors, onFrame(fn), packet(from, to, color), focus(i), travel(i), pulse(i, color) }
 */
(function () {
  'use strict';
  const canvas = document.getElementById('world');
  if (!canvas || !canvas.getContext) { document.documentElement.classList.add('no-canvas'); return; }
  const ctx = canvas.getContext('2d', { alpha: false });
  const root = document.documentElement;
  const MODE = canvas.dataset.mode === 'city' ? 'city' : 'ambient';
  const CITY = MODE === 'city';
  const level = () => root.classList.contains('fx-off') ? 'off' : root.classList.contains('fx-calm') ? 'calm' : 'full';

  // ---- seeded randomness: the same city every visit ----------------------------
  function rng(seed) { return () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; }; }

  const C = {
    skyTop: '#03040a', skyMid: '#0b0a1a', horizon: '#2a0f2e', glowM: 'rgba(255,46,136,', glowC: 'rgba(62,240,255,',
    bld: ['#0d1224', '#0a0e1c', '#070a14', '#04060c'],
    win: ['rgba(255,196,120,', 'rgba(140,220,255,', 'rgba(255,120,190,', 'rgba(200,210,255,'],
  };
  // Hero towers = the locations, left to right. x/top are fractions of the viewport.
  const HEROES = [
    { x: 0.37, top: 0.60, w: 0.075, beacon: '#3ef0ff' },   // Components / parts market
    { x: 0.47, top: 0.41, w: 0.065, beacon: '#ff2e88' },   // Logs / archive
    { x: 0.585, top: 0.27, w: 0.07, beacon: '#3ef0ff' },   // HUD / ops spire (tallest)
    { x: 0.695, top: 0.50, w: 0.07, beacon: '#d6f6ff' },   // Map / relay mast
    { x: 0.80, top: 0.36, w: 0.065, beacon: '#ff2e88' },   // Quest log / job board
    { x: 0.91, top: 0.58, w: 0.07, beacon: '#ffd23a' },    // Achievements / hall of records
  ];
  const SIGNS = ['ORIEL-KADE', 'HOTEL NOVA', 'RAMEN 24H', 'KADE BANK', 'SYNTH CLINIC', 'DATA BAZAAR', 'LANTERN REACH', 'NO SIGNAL', 'OPEN', 'DRONE PORT 9', 'PACHI 77', 'NIGHT MARKET'];
  const SIGN_COLORS = ['#ff2e88', '#3ef0ff', '#ff6a3d', '#b46bff', '#ff2e88', '#7dffcf'];

  let W = 0, H = 0, DPR = 1, MARGIN = 0;
  let sky, layers = [], grain, signs = [], flicker = [], heroRects = [];
  let cars = [], drops = [], packets = [], rings = [];
  const anchors = HEROES.map(() => ({ x: 0, y: 0, base: 0 }));
  const frameHooks = [];
  let mouse = { x: 0, y: 0, tx: 0, ty: 0 };
  let focusIdx = -1, focusAmt = HEROES.map(() => 0);
  let zoom = null;
  let t0 = performance.now(), last = 0, running = false, rafId = 0;

  // Layer depth: parallax strength, vertical placement, density.
  const LAYERS = CITY
    ? [{ d: 0.12, base: 0.72, hMin: 0.18, hMax: 0.46, wMin: 18, wMax: 46, n: 70, win: 0.18 },
       { d: 0.3, base: 0.82, hMin: 0.2, hMax: 0.5, wMin: 30, wMax: 70, n: 40, win: 0.28 },
       { d: 0.6, base: 1.0, hMin: 0.25, hMax: 0.55, wMin: 50, wMax: 110, n: 22, win: 0.34, hero: true },
       { d: 1.0, base: 1.0, hMin: 0.08, hMax: 0.22, wMin: 90, wMax: 200, n: 10, win: 0.08 }]
    : [{ d: 0.12, base: 1.0, hMin: 0.12, hMax: 0.32, wMin: 18, wMax: 44, n: 80, win: 0.16 },
       { d: 0.3, base: 1.0, hMin: 0.08, hMax: 0.24, wMin: 30, wMax: 70, n: 46, win: 0.22 }];

  // ---- build static layers ---------------------------------------------------------
  function off(w, h) { const c = document.createElement('canvas'); c.width = Math.max(1, w); c.height = Math.max(1, h); return c; }

  function buildSky() {
    sky = off(W, H);
    const g = sky.getContext('2d');
    const grd = g.createLinearGradient(0, 0, 0, H);
    grd.addColorStop(0, C.skyTop); grd.addColorStop(0.45, C.skyMid);
    grd.addColorStop(CITY ? 0.78 : 0.86, C.horizon); grd.addColorStop(1, '#12061a');
    g.fillStyle = grd; g.fillRect(0, 0, W, H);
    // light pollution: magenta core, teal edge
    const hy = H * (CITY ? 0.78 : 0.9);
    let r = g.createRadialGradient(W * 0.55, hy, 0, W * 0.55, hy, W * 0.7);
    r.addColorStop(0, C.glowM + '0.22)'); r.addColorStop(1, C.glowM + '0)');
    g.fillStyle = r; g.fillRect(0, 0, W, H);
    r = g.createRadialGradient(W * 0.1, hy, 0, W * 0.1, hy, W * 0.45);
    r.addColorStop(0, C.glowC + '0.10)'); r.addColorStop(1, C.glowC + '0)');
    g.fillStyle = r; g.fillRect(0, 0, W, H);
    // a few cold stars through the smog
    const rand = rng(7);
    g.fillStyle = 'rgba(200,220,255,.5)';
    for (let i = 0; i < 70; i++) g.fillRect(rand() * W, rand() * H * 0.45, 1, 1);
  }

  function drawBuilding(g, x, y, w, h, color, rand, winDensity, layerIdx, trackFlicker) {
    g.fillStyle = color;
    g.fillRect(x, y, w, h);
    // stepped / angled crowns so the skyline is not a row of boxes
    const crown = rand();
    if (crown < 0.3) { g.fillRect(x + w * 0.2, y - h * 0.06, w * 0.6, h * 0.06); g.fillRect(x + w * 0.42, y - h * 0.12, w * 0.16, h * 0.06); }
    else if (crown < 0.5) { g.beginPath(); g.moveTo(x, y); g.lineTo(x + w, y - w * 0.35); g.lineTo(x + w, y); g.fill(); }
    else if (crown < 0.62) { g.fillRect(x + w * 0.48, y - h * 0.18, 2, h * 0.18); }
    // faint edge light on one side (rim from the neon below)
    g.fillStyle = layerIdx >= 2 ? 'rgba(255,46,136,.10)' : 'rgba(120,160,255,.05)';
    g.fillRect(x + w - 2, y, 2, h);
    // windows
    const cell = layerIdx === 0 ? 4 : layerIdx === 1 ? 6 : 8;
    const ww = Math.max(1, cell * 0.45), wh = Math.max(1, cell * 0.35);
    const hue = C.win[(rand() * C.win.length) | 0];
    for (let wy = y + cell; wy < y + h - cell; wy += cell) {
      if (rand() < 0.08) continue; // dark floor
      for (let wx = x + cell * 0.6; wx < x + w - cell * 0.6; wx += cell) {
        const r = rand();
        if (r < winDensity) {
          const a = 0.25 + rand() * 0.55;
          g.fillStyle = hue + a.toFixed(2) + ')';
          g.fillRect(wx, wy, ww, wh);
          if (trackFlicker && r < winDensity * 0.04) flicker.push({ layer: layerIdx, x: wx, y: wy, w: ww, h: wh, color: hue, a, phase: rand() * 10, speed: 0.2 + rand() * 1.5 });
        }
      }
    }
  }

  function buildLayers() {
    layers = []; flicker = []; heroRects = []; signs = [];
    MARGIN = Math.round(W * 0.05) + 40;
    LAYERS.forEach((L, li) => {
      const c = off(W + MARGIN * 2, H);
      const g = c.getContext('2d');
      const rand = rng(1000 + li * 97 + (CITY ? 0 : 50));
      const baseY = H * L.base;
      const step = (W + MARGIN * 2) / L.n;
      for (let i = 0; i < L.n; i++) {
        const w = L.wMin + rand() * (L.wMax - L.wMin);
        const h = H * (L.hMin + rand() * (L.hMax - L.hMin));
        const x = i * step + rand() * step * 0.6 - w * 0.3;
        drawBuilding(g, x, baseY - h, w, h, C.bld[li], rand, L.win, li, li <= 2);
        if (li === 1 && rand() < 0.35) addSign(li, x + w * 0.15, baseY - h + h * (0.15 + rand() * 0.3), w * 0.7, rand, true);
      }
      if (L.hero) {
        HEROES.forEach((hdef, i) => {
          const hw = Math.max(70, W * hdef.w), x = MARGIN + W * hdef.x - hw / 2, top = H * hdef.top;
          // a darker body with a lit spine and an antenna crown
          drawBuilding(g, x, top, hw, H - top, '#060912', rand, 0.42, 2, true);
          g.fillStyle = 'rgba(255,255,255,.05)'; g.fillRect(x + hw * 0.5 - 1, top + 10, 2, H - top);
          g.fillStyle = '#060912'; g.fillRect(x + hw * 0.5 - 1.5, top - 46, 3, 46);
          g.fillRect(x + hw * 0.3, top - 12, hw * 0.4, 12);
          heroRects.push({ x, y: top, w: hw, h: H - top, beacon: hdef.beacon });
          addSign(2, x + hw * 0.12, top + 34 + rand() * 50, hw * 0.76, rand, false, i);
        });
      }
      if (li === 3) { // near: neon edge strips on the closest silhouettes
        g.globalCompositeOperation = 'lighter';
        for (let i = 0; i < 6; i++) {
          const x = rand() * (W + MARGIN * 2), y = H * (0.82 + rand() * 0.1);
          g.fillStyle = i % 2 ? 'rgba(255,46,136,.35)' : 'rgba(62,240,255,.25)';
          g.fillRect(x, y, 60 + rand() * 120, 2);
        }
        g.globalCompositeOperation = 'source-over';
      }
      layers.push({ canvas: c, d: L.d });
    });
  }

  function addSign(layer, x, y, maxW, rand, small, heroIdx) {
    const text = SIGNS[(rand() * SIGNS.length) | 0];
    const color = SIGN_COLORS[(rand() * SIGN_COLORS.length) | 0];
    const vertical = !small && rand() < 0.4;
    const size = small ? Math.max(7, Math.min(11, maxW / text.length * 1.4)) : Math.max(10, Math.min(16, maxW / text.length * 1.5));
    const make = (lit) => {
      const pad = 14;
      const font = `700 ${size}px Orbitron, Rajdhani, sans-serif`;
      const meas = off(10, 10).getContext('2d'); meas.font = font;
      const tw = vertical ? size * 1.2 : meas.measureText(text).width;
      const th = vertical ? size * 1.15 * text.length : size * 1.3;
      const c = off(Math.ceil(tw + pad * 2), Math.ceil(th + pad * 2));
      const g = c.getContext('2d');
      g.font = font; g.textBaseline = 'top';
      g.strokeStyle = lit ? color : 'rgba(80,80,100,.5)'; g.lineWidth = 1;
      g.strokeRect(pad - 4, pad - 4, tw + 8, th + 6);
      if (lit) { g.shadowColor = color; g.shadowBlur = 10; }
      g.fillStyle = lit ? color : 'rgba(70,70,90,.55)';
      if (vertical) [...text].forEach((ch, k) => g.fillText(ch, pad + 1, pad + k * size * 1.15));
      else g.fillText(text, pad, pad);
      if (lit) { g.shadowBlur = 0; g.globalAlpha = 0.85; g.fillStyle = '#fff'; if (!vertical) g.fillText(text, pad, pad); }
      return c;
    };
    signs.push({ layer, x: x - 14, y: y - 14, on: make(true), dim: make(false), seed: rand() * 100, broken: rand() < 0.25, hero: heroIdx });
  }

  function buildGrain() {
    grain = off(160, 160);
    const g = grain.getContext('2d');
    const img = g.createImageData(160, 160);
    for (let i = 0; i < img.data.length; i += 4) { const v = Math.random() * 255; img.data[i] = img.data[i + 1] = img.data[i + 2] = v; img.data[i + 3] = 22; }
    g.putImageData(img, 0, 0);
  }

  function seedMovers() {
    const lv = level();
    const rand = rng(99);
    const nCars = !CITY ? (lv === 'full' ? 6 : 3) : lv === 'full' ? 16 : 8;
    cars = Array.from({ length: nCars }, () => newCar(rand, true));
    const nDrops = !CITY ? (lv === 'full' ? 110 : 40) : lv === 'full' ? 260 : 90;
    drops = Array.from({ length: nDrops }, () => ({ x: Math.random() * W, y: Math.random() * H, l: 8 + Math.random() * 16, v: 9 + Math.random() * 8, a: 0.08 + Math.random() * 0.18 }));
  }
  function newCar(rand, anywhere) {
    const depth = 0.25 + rand() * 0.75;
    const dir = rand() < 0.5 ? 1 : -1;
    const y = H * (CITY ? 0.18 + rand() * 0.45 : 0.55 + rand() * 0.3);
    return { x: anywhere ? rand() * W : (dir > 0 ? -40 : W + 40), y, v: dir * (0.4 + depth * 1.6), depth,
      color: rand() < 0.5 ? '255,70,90' : (rand() < 0.5 ? '255,230,200' : '62,240,255'), bob: rand() * 6 };
  }

  function resize() {
    DPR = Math.min(window.devicePixelRatio || 1, CITY ? 1.5 : 1);
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = Math.round(W * DPR); canvas.height = Math.round(H * DPR);
    canvas.style.width = W + 'px'; canvas.style.height = H + 'px';
    buildSky(); buildLayers(); if (!grain) buildGrain(); seedMovers();
    draw(performance.now(), true);
  }

  // ---- per-frame ------------------------------------------------------------------
  function draw(now, still) {
    const lv = level();
    const t = (now - t0) / 1000;
    const dt = Math.min(0.05, last ? (now - last) / 1000 : 0.016); last = now;
    // ease the camera toward the pointer; a slow sway when idle
    mouse.x += (mouse.tx - mouse.x) * (still ? 1 : 0.06);
    mouse.y += (mouse.ty - mouse.y) * (still ? 1 : 0.06);
    const sway = lv === 'off' ? 0 : Math.sin(t * 0.07) * 0.18;
    const px = (mouse.x + sway), py = mouse.y;

    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    if (zoom) {
      const p = Math.min(1, (now - zoom.start) / zoom.dur);
      const e = p * p * (3 - 2 * p);
      const s = 1 + e * 1.4;
      ctx.translate(zoom.x, zoom.y); ctx.scale(s, s); ctx.translate(-zoom.x, -zoom.y + e * 40);
    }
    ctx.drawImage(sky, 0, 0, W, H);

    // searchlights behind the skyline
    if (lv !== 'off' && CITY) {
      ctx.globalCompositeOperation = 'lighter';
      for (let k = 0; k < 2; k++) {
        const ang = -Math.PI / 2 + Math.sin(t * (0.11 + k * 0.05) + k * 2) * 0.55;
        const ox = W * (0.3 + k * 0.42), oy = H * 0.9;
        const len = H * 1.1;
        const g = ctx.createLinearGradient(ox, oy, ox + Math.cos(ang) * len, oy + Math.sin(ang) * len);
        g.addColorStop(0, 'rgba(180,220,255,.10)'); g.addColorStop(1, 'rgba(180,220,255,0)');
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.moveTo(ox, oy);
        ctx.lineTo(ox + Math.cos(ang - 0.05) * len, oy + Math.sin(ang - 0.05) * len);
        ctx.lineTo(ox + Math.cos(ang + 0.05) * len, oy + Math.sin(ang + 0.05) * len);
        ctx.fill();
      }
      ctx.globalCompositeOperation = 'source-over';
    }

    layers.forEach((L, li) => {
      const ox = -MARGIN - px * L.d * 34, oy = -py * L.d * 10;
      ctx.drawImage(L.canvas, ox, oy, W + MARGIN * 2, H);
      // flickering windows on this layer
      if (lv !== 'off') {
        for (const f of flicker) {
          if (f.layer !== li) continue;
          const v = Math.sin(t * f.speed + f.phase);
          if (v > 0.6) continue;
          ctx.fillStyle = v < -0.7 ? f.color + Math.min(1, f.a + 0.4).toFixed(2) + ')' : '#05070d';
          ctx.fillRect(f.x + ox, f.y + oy, f.w, f.h);
        }
      }
      // signs on this layer
      for (const s of signs) {
        if (s.layer !== li) continue;
        let lit = true;
        if (lv !== 'off') {
          const n = Math.sin(t * 3.1 + s.seed) + Math.sin(t * 7.3 + s.seed * 2);
          lit = s.broken ? n > -0.2 : n > -1.75;
        }
        ctx.drawImage(lit ? s.on : s.dim, s.x + ox, s.y + oy);
      }
      // hero layer: anchors, beacons, focus glow
      if (li === 2 && heroRects.length) {
        heroRects.forEach((r, i) => {
          const x = r.x + ox, y = r.y + oy;
          anchors[i].x = x + r.w / 2; anchors[i].y = y - 50; anchors[i].base = y;
          // rooftop beacon: slow blink
          const blink = lv === 'off' ? 1 : (Math.sin(t * 2 + i) > 0.2 ? 1 : 0.25);
          ctx.fillStyle = r.beacon; ctx.globalAlpha = blink;
          ctx.fillRect(x + r.w / 2 - 2, y - 50, 4, 4);
          ctx.globalAlpha = blink * 0.25; ctx.beginPath(); ctx.arc(x + r.w / 2, y - 48, 9, 0, 7); ctx.fill();
          ctx.globalAlpha = 1;
          // focus: a scan column climbs the tower and the outline lights
          focusAmt[i] += ((focusIdx === i ? 1 : 0) - focusAmt[i]) * (still ? 1 : 0.12);
          const fa = focusAmt[i];
          if (fa > 0.02) {
            ctx.globalCompositeOperation = 'lighter';
            const g = ctx.createLinearGradient(0, y - 120, 0, y + r.h * 0.6);
            g.addColorStop(0, `rgba(62,240,255,0)`); g.addColorStop(0.3, `rgba(62,240,255,${0.16 * fa})`); g.addColorStop(1, 'rgba(62,240,255,0)');
            ctx.fillStyle = g; ctx.fillRect(x - 8, y - 120, r.w + 16, r.h * 0.6 + 120);
            ctx.strokeStyle = `rgba(62,240,255,${0.7 * fa})`; ctx.lineWidth = 1;
            ctx.strokeRect(x + 0.5, y + 0.5, r.w - 1, r.h);
            if (lv !== 'off') {
              const sy = y + ((t * 120) % (r.h * 0.7));
              ctx.fillStyle = `rgba(62,240,255,${0.35 * fa})`; ctx.fillRect(x, sy, r.w, 2);
            }
            ctx.globalCompositeOperation = 'source-over';
          }
        });
      }
      // haze between layers
      if (li < layers.length - 1) {
        const hy = H * (CITY ? 0.55 + li * 0.1 : 0.7 + li * 0.1);
        const drift = lv === 'off' ? 0 : Math.sin(t * 0.05 + li) * 40;
        const g = ctx.createLinearGradient(0, hy - 80, 0, hy + 120);
        g.addColorStop(0, 'rgba(60,30,80,0)'); g.addColorStop(0.5, `rgba(${li % 2 ? '40,70,100' : '80,30,90'},${CITY ? 0.16 : 0.12})`); g.addColorStop(1, 'rgba(10,10,30,0)');
        ctx.fillStyle = g; ctx.fillRect(drift - 60, hy - 80, W + 120, 200);
      }
      // traffic flies between the layers it belongs to
      if (lv !== 'off' && li === Math.min(1, layers.length - 1)) drawCars(dt, px, py, 0, 0.6);
      if (lv !== 'off' && li === layers.length - 1) drawCars(dt, px, py, 0.6, 1.01);
    });

    if (lv !== 'off') { drawPackets(now); drawRain(dt, lv); }

    // grain over the scene (behind the UI panels)
    ctx.globalAlpha = CITY ? 0.55 : 0.4;
    const gx = lv === 'full' ? (Math.random() * 160) | 0 : 0, gy = lv === 'full' ? (Math.random() * 160) | 0 : 0;
    ctx.fillStyle = ctx.createPattern(grain, 'repeat');
    ctx.save(); ctx.translate(-gx, -gy); ctx.fillRect(gx, gy, W, H); ctx.restore();
    ctx.globalAlpha = 1;
    // vignette + ambient dimming so panels stay readable
    const v = ctx.createRadialGradient(W / 2, H * 0.45, H * 0.3, W / 2, H * 0.5, Math.max(W, H) * 0.8);
    v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, CITY ? 'rgba(0,0,0,.55)' : 'rgba(0,0,0,.65)');
    ctx.fillStyle = v; ctx.fillRect(0, 0, W, H);
    if (!CITY) { ctx.fillStyle = 'rgba(5,7,13,.38)'; ctx.fillRect(0, 0, W, H); }

    for (const fn of frameHooks) fn(anchors, t, mouse);
  }

  function drawCars(dt, px, py, dMin, dMax) {
    for (let i = 0; i < cars.length; i++) {
      const c = cars[i];
      if (c.depth < dMin || c.depth >= dMax) continue;
      c.x += c.v * dt * 60;
      if (c.x < -60 || c.x > W + 60) { cars[i] = newCar(Math.random, false); continue; }
      const x = c.x - px * c.depth * 30, y = c.y + Math.sin(c.x * 0.01 + c.bob) * 2 - py * c.depth * 9;
      const s = 0.6 + c.depth * 1.4;
      const trail = ctx.createLinearGradient(x, y, x - c.v * 26 * s, y);
      trail.addColorStop(0, `rgba(${c.color},${0.5 * c.depth})`); trail.addColorStop(1, `rgba(${c.color},0)`);
      ctx.strokeStyle = trail; ctx.lineWidth = s; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x - c.v * 26 * s, y); ctx.stroke();
      ctx.fillStyle = `rgba(${c.color},${0.6 + c.depth * 0.4})`; ctx.fillRect(x - s, y - s / 2, s * 2.2, s);
    }
  }

  function drawRain(dt, lv) {
    ctx.strokeStyle = 'rgba(170,190,230,1)'; ctx.lineWidth = 1;
    const wind = -1.8;
    const sp = lv === 'calm' ? 0.6 : 1;
    ctx.beginPath();
    for (const d of drops) {
      d.y += d.v * sp * dt * 60; d.x += wind * sp * dt * 60;
      if (d.y > H) { d.y = -20; d.x = Math.random() * (W + 100); }
      if (d.x < -20) d.x = W + 10;
      ctx.moveTo(d.x, d.y); ctx.lineTo(d.x + wind * 1.4, d.y + d.l);
    }
    ctx.globalAlpha = CITY ? 0.16 : 0.1; ctx.stroke(); ctx.globalAlpha = 1;
  }

  function drawPackets(now) {
    for (let i = packets.length - 1; i >= 0; i--) {
      const p = packets[i];
      const a = anchors[p.from], b = anchors[p.to];
      if (!a || !b) { packets.splice(i, 1); continue; }
      const k = Math.min(1, (now - p.start) / p.dur);
      const mx = (a.x + b.x) / 2, my = Math.min(a.y, b.y) - 90 - Math.abs(a.x - b.x) * 0.12;
      const at = (u) => ({ x: (1 - u) * (1 - u) * a.x + 2 * (1 - u) * u * mx + u * u * b.x, y: (1 - u) * (1 - u) * a.y + 2 * (1 - u) * u * my + u * u * b.y });
      ctx.globalCompositeOperation = 'lighter';
      // faint route + bright head with a tail
      ctx.strokeStyle = `rgba(${p.rgb},.12)`; ctx.lineWidth = 1; ctx.setLineDash([3, 6]);
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.quadraticCurveTo(mx, my, b.x, b.y); ctx.stroke(); ctx.setLineDash([]);
      for (let s = 0; s < 8; s++) {
        const u = Math.max(0, k - s * 0.018), q = at(u);
        ctx.fillStyle = `rgba(${p.rgb},${(1 - s / 8) * 0.9})`;
        const r = s === 0 ? 3 : 2;
        ctx.fillRect(q.x - r / 2, q.y - r / 2, r, r);
      }
      ctx.globalCompositeOperation = 'source-over';
      if (k >= 1) { packets.splice(i, 1); rings.push({ i: p.to, start: now, rgb: p.rgb }); }
    }
    for (let i = rings.length - 1; i >= 0; i--) {
      const r = rings[i], k = (now - r.start) / 700, a = anchors[r.i];
      if (k >= 1 || !a) { rings.splice(i, 1); continue; }
      ctx.strokeStyle = `rgba(${r.rgb},${1 - k})`; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.arc(a.x, a.y, 6 + k * 26, 0, 7); ctx.stroke();
    }
  }

  function loop(now) {
    if (!running) return;
    // ambient pages tick at ~30 fps; the city at display rate
    if (!CITY && now - (loop.prev || 0) < 30) { rafId = requestAnimationFrame(loop); return; }
    loop.prev = now;
    draw(now, false);
    rafId = requestAnimationFrame(loop);
  }
  function start() {
    if (running || level() === 'off' || document.hidden) { if (level() === 'off') draw(performance.now(), true); return; }
    running = true; last = 0; rafId = requestAnimationFrame(loop);
  }
  function stop() { running = false; cancelAnimationFrame(rafId); }

  // ---- input -------------------------------------------------------------------------
  window.addEventListener('pointermove', (e) => {
    if (e.pointerType !== 'mouse') return;
    mouse.tx = (e.clientX / W) * 2 - 1; mouse.ty = (e.clientY / H) * 2 - 1;
  }, { passive: true });
  document.addEventListener('visibilitychange', () => { document.hidden ? stop() : start(); });
  let rt; window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(resize, 120); });
  // effect level changed in settings: reseed movers and restart/stop
  new MutationObserver(() => { stop(); seedMovers(); start(); if (level() === 'off') draw(performance.now(), true); })
    .observe(root, { attributes: true, attributeFilter: ['class'] });

  const RGB = { cyan: '62,240,255', magenta: '255,46,136', yellow: '255,210,58', red: '255,51,85', white: '220,235,255' };
  window.neonWorld = {
    mode: MODE, anchors,
    onFrame(fn) { frameHooks.push(fn); },
    packet(from, to, color) {
      if (level() === 'off' || from === to) return;
      packets.push({ from, to, rgb: RGB[color] || color || RGB.cyan, start: performance.now(), dur: 1100 + Math.random() * 500 });
    },
    pulse(i, color) { if (level() !== 'off') rings.push({ i, start: performance.now(), rgb: RGB[color] || RGB.cyan }); },
    focus(i) { focusIdx = i; if (!running) draw(performance.now(), true); },
    /** Fly toward a tower (Full only). Resolves when the camera arrives. */
    travel(i) {
      if (level() !== 'full' || !anchors[i]) return Promise.resolve();
      zoom = { x: anchors[i].x, y: anchors[i].base + 40, start: performance.now(), dur: 420 };
      return new Promise(r => setTimeout(r, 400));
    },
  };
  window.addEventListener('pageshow', (e) => { if (e.persisted) { zoom = null; draw(performance.now(), true); start(); } });

  resize();
  start();
  // fonts used by signs may arrive after the first build
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { buildLayers(); draw(performance.now(), true); });
})();
