/* OCSF Neon motion engine (GSAP). Loaded at the end of <body>, after gsap.min.js.
   Every effect here answers "what just happened?":
     enter()      page loaded: scan beam, title decode, panels power on, numbers count up
                  (page changes themselves are View Transitions, see fx.css)
     decrypt()    an entry opened: its file "decrypts" row by row
     xpSync()     you earned XP: +N XP floats into the bar, level-ups get a banner
     banner()     achievement unlocked / level up
     transmit()   an entry was saved: the data beams out to the database
     damage()     a save was blocked: screen shake + short glitch
     shatter()    an entry is being deleted: the dialog breaks apart
   Levels: Full = everything. Calm = no glitch, shake, decode or power-on; counts and
   short fades stay. Off = every function resolves immediately and changes nothing. */
(function () {
  'use strict';
  const root = document.documentElement;
  const on = () => root.classList.contains('fx-on') && !!window.gsap;
  const full = () => on() && root.classList.contains('fx-full');
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const sound = (k) => window.neonSound && window.neonSound(k);
  const GLYPHS = '<>/\\_#=+*01%&';

  // ---- page entry --------------------------------------------------------------
  function decode(el, duration) {
    const nodes = [...el.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim());
    if (!nodes.length) return;
    const originals = nodes.map(n => n.textContent);
    el.setAttribute('aria-label', el.textContent.trim().replace(/\s+/g, ' '));
    const start = performance.now();
    (function frame(now) {
      const p = Math.min(1, (now - start) / duration);
      nodes.forEach((n, i) => {
        const src = originals[i];
        const keep = Math.floor(src.length * p);
        n.textContent = src.slice(0, keep) + [...src.slice(keep)].map(c => (c === ' ' ? ' ' : GLYPHS[(Math.random() * GLYPHS.length) | 0])).join('');
      });
      if (p < 1) requestAnimationFrame(frame);
      else { nodes.forEach((n, i) => { n.textContent = originals[i]; }); el.removeAttribute('aria-label'); }
    })(start);
  }

  function countUp(el) {
    const target = Number(el.dataset.count);
    if (!Number.isFinite(target) || target <= 0) return;
    const obj = { v: 0 };
    el.textContent = '0';
    gsap.to(obj, { v: target, duration: Math.min(1.4, 0.5 + target / 40), ease: 'power2.out', delay: 0.15,
      onUpdate: () => { el.textContent = String(Math.round(obj.v)); },
      onComplete: () => { el.textContent = String(target); gsap.fromTo(el, { textShadow: '0 0 18px #00e5ff' }, { textShadow: '0 0 0px rgba(0,229,255,0)', duration: .6 }); } });
  }

  function enter() {
    const main = document.querySelector('main');
    if (!on() || !main) { root.classList.remove('fx-pending'); return; }
    decrypt(main);
    if (!full()) {   // Calm: numbers still count up, nothing else moves on entry
      root.classList.remove('fx-pending');
      main.querySelectorAll('[data-count]').forEach(countUp);
      return;
    }

    // 1. Scan beam sweeps down: "screen loading".
    const beam = document.querySelector('.scan-beam');
    if (beam) gsap.fromTo(beam, { y: -90, opacity: 1 }, { y: window.innerHeight, duration: 0.7, ease: 'power1.in', onComplete: () => gsap.set(beam, { opacity: 0 }) });

    // 2. The page title decodes once (a transition; it settles in half a second).
    const h1 = main.querySelector('h1');
    if (h1) decode(h1, 480);

    // 3. Panels and tiles power on as they enter the viewport, in reading order.
    const blocks = [...main.querySelectorAll('.panel, .tile')].filter(el => !el.parentElement.closest('.panel, .tile') && !el.closest('[data-no-power]'));
    blocks.forEach(el => el.classList.add('pre-on'));
    root.classList.remove('fx-pending');
    let batch = 0, batchTimer = null;
    const io = new IntersectionObserver((entries) => {
      entries.filter(e => e.isIntersecting).forEach(e => {
        const el = e.target; io.unobserve(el);
        el.style.setProperty('--d', (Math.min(batch++, 10) * 0.06) + 's');
        el.classList.remove('pre-on'); el.classList.add('power-on');
        el.addEventListener('animationend', function done(ev) {
          if (ev.target !== el) return;
          el.classList.remove('power-on'); el.style.removeProperty('--d'); el.removeEventListener('animationend', done);
        });
      });
      clearTimeout(batchTimer); batchTimer = setTimeout(() => { batch = 0; }, 200);
    }, { rootMargin: '0px 0px -30px 0px' });
    blocks.forEach(el => io.observe(el));

    // 4. Numbers read from the database count up.
    main.querySelectorAll('[data-count]').forEach(countUp);

    // 5. Rows print in like a log.
    const rows = [...main.querySelectorAll('.quest, .table tbody tr, .kv > div, .issue-list li')].slice(0, 40);
    rows.forEach((r, i) => { r.style.setProperty('--d', (0.25 + i * 0.035) + 's'); r.classList.add('row-in'); });

    // 6. Fresh quest-log items (last 3 minutes) ping.
    main.querySelectorAll('.quest time[datetime]').forEach(t => {
      const age = Date.now() - new Date(t.getAttribute('datetime')).getTime();
      if (age >= 0 && age < 180000) {
        const q = t.closest('.quest'); q.classList.add('is-new');
        const title = q.querySelector('.quest-title');
        if (title && !title.querySelector('.new-tag')) title.insertAdjacentHTML('beforeend', '<span class="new-tag">new</span>');
      }
    });
  }

  // ---- page exit: handled by cross-document View Transitions (fx.css). Kept for callers. --
  function leave(href) { window.location.href = href; }

  // ---- records feel like objects: the dossier decrypts row by row -------------------
  function decrypt(main) {
    const box = main.querySelector('[data-dossier]');
    if (!box) return;
    const bar = box.querySelector('.bar > i'), state = box.querySelector('.state');
    const rows = [...main.querySelectorAll('.kv > div')];
    const vals = [...main.querySelectorAll('.kv > .v')].slice(0, 14);
    if (window.neonSay) window.neonSay(`Decrypting ${box.dataset.dossier}…`);
    if (!full()) { if (window.neonSay) setTimeout(() => window.neonSay('File open. Integrity check complete.', 'heal'), 400); return; }
    if (state) state.textContent = 'decrypting';
    gsap.fromTo(bar, { width: '0%' }, { width: '100%', duration: 0.7, ease: 'power1.inOut',
      onComplete: () => { if (state) state.textContent = 'decrypted'; if (window.neonSay) window.neonSay('File open. Integrity check complete.', 'heal'); } });
    rows.forEach((r, i) => { r.style.setProperty('--d', (0.1 + i * 0.025) + 's'); r.classList.add('row-in'); });
    // values resolve from cipher glyphs; settles in under half a second (a transition, not resting text)
    vals.forEach((v, i) => setTimeout(() => decode(v, 380), 120 + i * 30));
  }

  // ---- XP --------------------------------------------------------------------------
  function floatText(text, anchor, color) {
    const r = anchor.getBoundingClientRect();
    const el = document.createElement('div');
    el.className = 'xp-gain'; el.textContent = text; el.setAttribute('aria-hidden', 'true');
    if (color) { el.style.color = color; el.style.textShadow = `0 0 12px ${color}`; }
    document.body.appendChild(el);
    el.style.left = (r.left + r.width / 2 - el.offsetWidth / 2) + 'px';
    el.style.top = (r.bottom + 6) + 'px';
    gsap.timeline({ onComplete: () => el.remove() })
      .from(el, { scale: 0.4, opacity: 0, duration: 0.25, ease: 'back.out(3)' })
      .to(el, { y: 26, duration: 1.1, ease: 'power1.out' }, 0.1)
      .to(el, { opacity: 0, duration: 0.4 }, 0.9);
  }

  /** Compare the XP on screen with the last XP this tab saw; animate any gain. */
  function xpSync(hud) {
    if (!hud || hud.xp === undefined) return;
    const prevRaw = sessionStorage.getItem('neon.xp');
    sessionStorage.setItem('neon.xp', JSON.stringify({ xp: hud.xp, level: hud.level, pct: hud.level_pct }));
    if (!prevRaw || !on()) return;
    let prev; try { prev = JSON.parse(prevRaw); } catch (e) { return; }
    const gain = hud.xp - prev.xp;
    if (gain <= 0) return;
    const xp = document.querySelector('.xp'), fill = document.querySelector('.xp-fill'), track = document.querySelector('.xp-track');
    if (!xp || !fill) return;
    xp.classList.add('charging');
    sound('ok');
    floatText(`+${gain} XP`, track || xp);
    const tl = gsap.timeline({ delay: 0.35, onComplete: () => { xp.classList.remove('charging'); gsap.set(fill, { clearProps: 'width' }); } });
    if (hud.level > prev.level) {
      tl.fromTo(fill, { width: prev.pct + '%' }, { width: '100%', duration: 0.5, ease: 'power2.in' })
        .set(fill, { width: '0%' })
        .add(() => banner({ kind: 'lvl', kicker: 'Level up', title: `Level ${hud.level} reached`, text: `${hud.to_next} XP to the next level.`, badge: String(hud.level) }))
        .to(fill, { width: hud.level_pct + '%', duration: 0.6, ease: 'power2.out' });
    } else {
      tl.fromTo(fill, { width: prev.pct + '%' }, { width: hud.level_pct + '%', duration: 0.8, ease: 'power2.out' });
    }
  }

  // ---- banners (achievement / level up), shown one at a time ---------------------------
  const queue = []; let showing = false;
  function banner(b) { queue.push(b); if (!showing) nextBanner(); }
  function nextBanner() {
    const b = queue.shift();
    if (!b) { showing = false; return; }
    showing = true;
    const el = document.createElement('div');
    el.className = 'event-banner' + (b.kind === 'lvl' ? ' lvl' : '');
    el.setAttribute('role', 'status');
    el.innerHTML = `<div class="rays" aria-hidden="true"></div><div class="frame"><div class="in">
      <span class="hex">${b.badge ? '' : '<svg class="i"><use href="#i-' + (b.icon || 'trophy') + '"/></svg>'}</span>
      <div><div class="kicker"></div><div class="title"></div><p class="desc"></p>${b.xp ? '<span class="xp-pill"></span>' : ''}</div></div></div>`;
    if (b.badge) el.querySelector('.hex').textContent = b.badge;
    el.querySelector('.kicker').textContent = b.kicker;
    el.querySelector('.title').textContent = b.title;
    el.querySelector('.desc').textContent = b.text || '';
    if (b.xp) el.querySelector('.xp-pill').textContent = `+${b.xp} XP`;
    document.body.appendChild(el);
    sound('ach');
    let closed = false;
    const close = () => {
      if (closed) return; closed = true;
      gsap.to(el, { y: -30, opacity: 0, scale: 0.92, duration: 0.3, ease: 'power2.in', onComplete: () => { el.remove(); nextBanner(); } });
    };
    el.addEventListener('click', close);
    const hex = el.querySelector('.hex'), title = el.querySelector('.title');
    gsap.timeline()
      .fromTo(el, { xPercent: -50, y: -40, opacity: 0, scaleY: 0.05 }, { y: 0, opacity: 1, scaleY: 1, duration: 0.45, ease: 'expo.out' })
      .from(hex, { rotation: -200, scale: 0, duration: 0.6, ease: 'back.out(2)' }, 0.15)
      .from(el.querySelector('.kicker'), { opacity: 0, x: -12, duration: 0.25 }, 0.3)
      .add(() => { if (full()) decode(title, 420); }, 0.35)
      .from(el.querySelector('.desc'), { opacity: 0, duration: 0.3 }, 0.6);
    setTimeout(close, 3600);
  }

  // ---- saved: data beams out to the database ------------------------------------------
  function transmit(label) {
    if (!on()) return Promise.resolve();
    sound('heal');
    const el = document.createElement('div');
    el.className = 'transmit'; el.setAttribute('role', 'status');
    el.innerHTML = '<div class="shade"></div><div class="beam"></div><div class="core"><div class="bits" aria-hidden="true"></div><div class="msg">Entry saved</div><div class="sub"></div></div>';
    el.querySelector('.sub').textContent = label ? `“${label}” written to the database` : 'Written to the database';
    if (!full()) el.querySelector('.bits').remove();
    document.body.appendChild(el);
    const bits = el.querySelector('.bits');
    const ticker = setInterval(() => { bits.textContent = Array.from({ length: 24 }, () => (Math.random() > .5 ? '1' : '0')).join(''); }, 50);
    return new Promise(resolve => {
      // Never hold up the save: resolve after 1.4s even if animation frames are paused (background tab).
      const done = () => { clearInterval(ticker); resolve(); };
      setTimeout(done, 1400);
      gsap.timeline({ onComplete: done })
        .from(el.querySelector('.shade'), { opacity: 0, duration: 0.12 })
        .fromTo(el.querySelector('.beam'), { scaleX: 0 }, { scaleX: 1, duration: 0.3, ease: 'expo.out' }, 0.1)
        .from(el.querySelector('.msg'), { scaleY: 0.05, opacity: 0, letterSpacing: '0.6em', duration: 0.35, ease: 'expo.out' }, 0.18)
        .from(el.querySelector('.sub'), { opacity: 0, y: 8, duration: 0.25 }, 0.32)
        .to(el.querySelector('.beam'), { y: -window.innerHeight / 2, opacity: 0, duration: 0.45, ease: 'power2.in' }, 0.55)
        .to(el.querySelector('.core'), { y: -40, opacity: 0, duration: 0.3, ease: 'power2.in' }, 0.75);
    });
  }

  // ---- damage: shake + short glitch ------------------------------------------------------
  function damage() {
    if (!full()) return;
    const main = document.querySelector('main');
    if (main) gsap.fromTo(main, { x: 0 }, { keyframes: { x: [-12, 10, -7, 5, -2, 0] }, duration: 0.45, ease: 'none', clearProps: 'transform' });
    let g = document.querySelector('.glitch-burst');
    if (!g) {
      g = document.createElement('div'); g.className = 'glitch-burst'; g.setAttribute('aria-hidden', 'true');
      g.innerHTML = '<i></i><i></i><i></i><i></i><i></i><i></i>';
      document.body.appendChild(g);
    }
    const bars = g.querySelectorAll('i');
    const tl = gsap.timeline({ onComplete: () => gsap.set(g, { opacity: 0 }) });
    tl.set(g, { opacity: 1 });
    for (let k = 0; k < 4; k++) {
      tl.add(() => bars.forEach(b => gsap.set(b, { top: (Math.random() * 100) + '%', x: (Math.random() * 40 - 20) })), k * 0.06);
    }
    tl.set(g, { opacity: 0 }, 0.26);
  }

  /** Re-shake every field that is still damaged (after a blocked save). */
  function shakeErrors(scope) {
    if (!full() || !scope) return;
    gsap.fromTo(scope.querySelectorAll('.field-card.f-err'), { x: 0 }, { keyframes: { x: [-8, 7, -5, 3, 0] }, duration: 0.4, stagger: 0.04, clearProps: 'transform' });
  }

  // ---- mission steps slide in from the direction you moved -----------------------------
  function stepIn(el, dir) {
    if (!on() || !el) return;
    if (!full()) { gsap.fromTo(el, { opacity: 0.4 }, { opacity: 1, duration: 0.2, clearProps: 'opacity' }); return; }
    gsap.fromTo(el, { x: 46 * dir, opacity: 0, skewX: -4 * dir, filter: 'brightness(1.8)' },
      { x: 0, opacity: 1, skewX: 0, filter: 'brightness(1)', duration: 0.38, ease: 'power3.out', clearProps: 'transform,filter,opacity' });
    const cards = [...el.querySelectorAll('.field-card')].slice(0, 8);
    if (cards.length) gsap.from(cards, { opacity: 0, y: 14, duration: 0.3, stagger: 0.05, delay: 0.12, clearProps: 'transform,opacity' });
  }

  // ---- delete: the dialog breaks apart before the form submits ------------------------------
  function shatter(el) {
    if (!on() || !el) return Promise.resolve();
    sound('err');
    const r = el.getBoundingClientRect();
    const shards = [];
    for (let i = 0; i < 18; i++) {
      const s = document.createElement('div'); s.className = 'shard';
      const w = 8 + Math.random() * 40, h = 3 + Math.random() * 10;
      Object.assign(s.style, { left: (r.left + Math.random() * r.width) + 'px', top: (r.top + Math.random() * r.height) + 'px', width: w + 'px', height: h + 'px' });
      document.body.appendChild(s); shards.push(s);
    }
    return new Promise(resolve => {
      const done = () => { shards.forEach(s => s.remove()); resolve(); };
      setTimeout(done, 1200);
      gsap.timeline({ onComplete: done })
        .to(el, { keyframes: { x: [-6, 6, -4, 0] }, duration: 0.2 })
        .to(el, { scaleY: 0.02, filter: 'brightness(3)', duration: 0.18, ease: 'power2.in' })
        .to(el, { scaleX: 0, opacity: 0, duration: 0.12 })
        .to(shards, { x: () => (Math.random() - 0.5) * 500, y: () => (Math.random() - 0.3) * 400, rotation: () => Math.random() * 360, opacity: 0,
          duration: 0.6, ease: 'power2.out', stagger: 0.01 }, 0.25);
    });
  }

  window.neonMotion = { enter, leave, xpSync, banner, transmit, damage, shakeErrors, stepIn, shatter, decode, decrypt };

  enter();
  document.addEventListener('alpine:initialized', () => { if (window.Alpine) xpSync(Alpine.store('hud')); });
})();
