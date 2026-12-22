/* OCSF Neon: shared page behaviour.
   Stores (hud, prefs, ui, toasts, palette), the operator voice (WARDEN), the terminal,
   keyboard shortcuts, the targeting reticle and page-transition direction. */
(function () {
  'use strict';
  const root = document.documentElement;

  function cookie(name) {
    const m = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
    return m ? decodeURIComponent(m[1]) : '';
  }
  function csrfToken() {
    const m = document.querySelector('meta[name="csrf-token"]');
    return (m && m.content) || cookie('csrftoken');
  }

  /** JSON fetch helper that sends the CSRF token and never throws on HTTP errors. */
  async function api(url, opts = {}) {
    const init = { method: opts.method || 'GET', headers: { 'Accept': 'application/json' }, credentials: 'same-origin' };
    if (opts.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.headers['X-CSRFToken'] = csrfToken();
      init.body = JSON.stringify(opts.body);
    } else if (init.method !== 'GET') {
      init.headers['X-CSRFToken'] = csrfToken();
    }
    try {
      const res = await fetch(url, init);
      let data = {};
      try { data = await res.json(); } catch (e) { /* empty body */ }
      return { ok: res.ok, status: res.status, data };
    } catch (e) {
      return { ok: false, status: 0, data: { error: 'Network error: the server did not answer.' } };
    }
  }
  window.neonApi = api;

  /** "1 entry", "3 entries". One rule for every count on screen. */
  window.neonCount = (n, one, many) => `${n} ${Number(n) === 1 ? one : (many || one + 's')}`;

  const fxLevel = () => root.classList.contains('fx-off') ? 'off' : root.classList.contains('fx-calm') ? 'calm' : 'full';
  window.neonLevel = fxLevel;

  // ---- UI sounds (synthesised, off by default) -------------------------------
  let audio;
  function sound(kind) {
    if (!window.Alpine || !Alpine.store('prefs') || !Alpine.store('prefs').sound) return;
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      const notes = { ok: [660, 990], heal: [520, 780, 1040], err: [220, 160], click: [880], ach: [660, 880, 1320], blip: [1320] }[kind] || [700];
      notes.forEach((f, i) => {
        const o = audio.createOscillator(); const g = audio.createGain();
        o.type = kind === 'err' ? 'sawtooth' : 'triangle';
        o.frequency.value = f;
        const t = audio.currentTime + i * 0.07;
        g.gain.setValueAtTime(0.0001, t);
        g.gain.exponentialRampToValueAtTime(0.05, t + 0.01);
        g.gain.exponentialRampToValueAtTime(0.0001, t + 0.12);
        o.connect(g).connect(audio.destination); o.start(t); o.stop(t + 0.14);
      });
    } catch (e) { /* audio unavailable */ }
  }

  // ---- Whole-screen heal / damage pulse --------------------------------------
  // Full: edge flash + (damage) glitch and shake. Calm: a softer edge only. Off: nothing.
  function screenFx(kind) {
    sound(kind === 'damage' ? 'err' : 'heal');
    const lv = fxLevel();
    if (lv === 'off' || !window.gsap) return;
    if (kind === 'damage' && lv === 'full' && window.neonMotion) window.neonMotion.damage();
    const el = document.getElementById('screen-fx');
    if (!el) return;
    el.className = 'screen-fx ' + kind;
    gsap.fromTo(el, { opacity: 0 }, { opacity: lv === 'calm' ? 0.5 : 1, duration: 0.15, yoyo: true, repeat: 1, ease: 'power2.out',
      onComplete: () => gsap.set(el, { opacity: 0 }) });
  }
  window.neonFx = screenFx;
  window.neonSound = sound;

  // ---- WARDEN: the operator voice, one line at a time --------------------------------
  const sayQueue = []; let saying = false;
  function say(text, tone) {
    if (!text) return;
    sayQueue.push({ text, tone: tone || '' });
    if (sayQueue.length > 4) sayQueue.splice(0, sayQueue.length - 4);
    if (!saying) nextSay();
  }
  let sayIdle = 0;
  function nextSay() {
    const box = document.getElementById('comms');
    const item = sayQueue.shift();
    if (!box || !item) {
      saying = false;
      clearTimeout(sayIdle);
      if (box) sayIdle = setTimeout(() => box.classList.add('idle'), 6000);
      return;
    }
    saying = true;
    clearTimeout(sayIdle);
    box.classList.remove('idle');
    box.innerHTML = '<span class="who">WARDEN&gt;</span><span class="msg"></span><span class="caret" aria-hidden="true"></span>';
    const msg = box.querySelector('.msg');
    if (item.tone) msg.classList.add('t-' + item.tone);
    const instant = fxLevel() !== 'full';
    let i = 0;
    const type = () => {
      if (instant) i = item.text.length; else i += 2;
      msg.textContent = item.text.slice(0, i);
      if (i < item.text.length) setTimeout(type, 18);
      else setTimeout(nextSay, sayQueue.length ? 1300 : 0);
    };
    type();
    sound('blip');
  }
  window.neonSay = say;

  document.addEventListener('alpine:init', () => {
    const hudEl = document.getElementById('hud-data');
    Alpine.store('hud', hudEl ? JSON.parse(hudEl.textContent) : {});

    Alpine.store('prefs', {
      level: fxLevel(),
      get fx() { return this.level !== 'off'; },
      sound: localStorage.getItem('neon.sound') === '1',
      setLevel(lv) {
        this.level = lv; localStorage.setItem('neon.fx', lv);
        root.classList.remove('fx-full', 'fx-calm', 'fx-off', 'fx-on', 'fx-pending');
        root.classList.add(lv === 'off' ? 'fx-off' : 'fx-on', 'fx-' + lv);
        const text = { full: 'Full effects: the city, glitches and transitions.', calm: 'Calm: the city stays, transitions are gentle, no glitches or flashes.', off: 'Effects off: nothing moves.' }[lv];
        Alpine.store('toasts').push({ tone: 'ok', icon: 'eye', title: 'Effects: ' + lv, text });
        say(text);
      },
      setFx(on) { this.setLevel(on ? 'full' : 'off'); },   // kept for older callers
      setSound(on) {
        this.sound = on; localStorage.setItem('neon.sound', on ? '1' : '0');
        Alpine.store('toasts').push({ tone: 'ok', icon: 'sound', title: on ? 'UI sounds on' : 'UI sounds off' });
        if (on) sound('ok');
      },
    });

    Alpine.store('ui', { menu: false, settings: false, keys: false });

    let toastId = 0;
    Alpine.store('toasts', {
      items: [],
      get hasError() { return this.items.some(t => t.tone === 'err' && !t.leaving); },
      push(t) {
        const id = ++toastId;
        const icon = t.icon || { heal: 'heal', err: 'damage', warn: 'warn', ach: 'trophy', ok: 'ok' }[t.tone] || 'ok';
        const life = t.tone === 'err' ? 8000 : 5000;
        this.items.push({ id, tone: t.tone || 'ok', icon, title: t.title, text: t.text || '', life, leaving: false });
        if (this.items.length > 4) this.items.shift();
        setTimeout(() => this.dismiss(id), life);
      },
      dismiss(id) {
        const t = this.items.find(x => x.id === id);
        if (!t || t.leaving) return;
        t.leaving = true;
        setTimeout(() => { this.items = this.items.filter(x => x.id !== id); }, 280);
      },
    });

    Alpine.store('palette', {
      open: false,
      show() { this.open = true; sound('click'); setTimeout(() => document.querySelector('.palette-input input')?.focus(), 20); },
      close() { this.open = false; },
    });

    Alpine.data('palette', () => ({
      q: '', sel: 0, items: [], out: '',
      async init() {
        this.items = [
          { label: 'City: Lantern Reach', url: '/city/', icon: 'city', hint: 'place' },
          { label: 'HUD dashboard', url: '/hud/', icon: 'hud', hint: 'place' },
          { label: 'Logs (event classes)', url: '/logs/', icon: 'log', hint: 'place' },
          { label: 'Components (objects)', url: '/components/', icon: 'component', hint: 'place' },
          { label: 'Relationship map', url: '/map/', icon: 'map', hint: 'place' },
          { label: 'Quest log', url: '/quests/', icon: 'quest', hint: 'place' },
          { label: 'Achievements', url: '/achievements/', icon: 'trophy', hint: 'place' },
          { label: 'Mission 0: tutorial', url: '/entry/user/new/?tutorial=1', icon: 'flag', hint: 'tutorial' },
          { label: 'Replay boot sequence', url: '/', icon: 'terminal', hint: 'place' },
          { label: 'Effects: full', cmd: 'fx full', icon: 'eye', hint: 'command' },
          { label: 'Effects: calm', cmd: 'fx calm', icon: 'eye', hint: 'command' },
          { label: 'Effects: off', cmd: 'fx off', icon: 'eye', hint: 'command' },
          { label: 'Keyboard shortcuts', cmd: 'keys', icon: 'terminal', hint: 'command' },
          { label: 'Toggle UI sounds', cmd: 'sound', icon: 'sound', hint: 'command' },
          { label: 'Admin', url: '/admin/', icon: 'admin', hint: 'place' },
        ];
        this.$watch('q', () => { this.sel = 0; this.out = ''; });
        const r = await api('/api/entities/');
        if (r.ok) {
          for (const e of r.data.entities) {
            const section = e.kind === 'event' ? 'logs' : 'components';
            this.items.push({ label: `${e.caption}`, url: `/${section}/${e.name}/`, icon: e.kind === 'event' ? 'log' : 'component', hint: `${e.friendly_kind}: ${e.name}` });
            this.items.push({ label: `New ${e.caption} entry`, url: `/entry/${e.name}/new/`, icon: 'plus', hint: `new ${e.name}` });
          }
        }
      },
      get results() {
        const q = this.q.trim().toLowerCase();
        if (q === 'help') return this.items.filter(i => i.cmd);
        if (!q) return this.items.filter(i => i.hint === 'place' || i.hint === 'tutorial').concat(this.items.filter(i => i.icon === 'log' && i.hint !== 'place')).slice(0, 14);
        const words = q.split(/\s+/);
        return this.items
          .map(i => { const hay = (i.label + ' ' + i.hint + ' ' + (i.cmd || '')).toLowerCase(); const ok = words.every(w => hay.includes(w));
            return ok ? { i, score: hay.indexOf(words[0]) + (i.label.toLowerCase().startsWith(q) ? -50 : 0) + (i.cmd === q ? -100 : 0) + (i.icon === 'plus' && !q.startsWith('new') ? 30 : 0) } : null; })
          .filter(Boolean).sort((a, b) => a.score - b.score).slice(0, 14).map(x => x.i);
      },
      move(d) { const n = this.results.length; if (n) this.sel = (this.sel + d + n) % n; },
      run(cmd) {
        const prefs = Alpine.store('prefs');
        if (cmd.startsWith('fx ')) { const lv = cmd.slice(3); if (['full', 'calm', 'off'].includes(lv)) { prefs.setLevel(lv); this.out = `ok: effects ${lv}`; } return; }
        if (cmd === 'keys') { Alpine.store('palette').close(); Alpine.store('ui').keys = true; return; }
        if (cmd === 'sound') { prefs.setSound(!prefs.sound); this.out = `ok: sounds ${prefs.sound ? 'on' : 'off'}`; return; }
      },
      go(i) {
        const item = this.results[i === undefined ? this.sel : i];
        if (!item) { this.out = `unknown command: "${this.q}". Type "help".`; return; }
        sound('click');
        if (item.cmd) return this.run(item.cmd);
        say(`Routing to ${item.label}…`);
        window.location.href = item.url;
      },
    }));
  });

  // ---- keyboard: Ctrl/Cmd+K or / opens the terminal, ? lists keys, G+letter travels ----------
  const GO = { r: '/city/', h: '/hud/', l: '/logs/', c: '/components/', m: '/map/', q: '/quests/', a: '/achievements/' };
  let gPending = 0;
  const typing = (el) => el && (el.isContentEditable || /^(input|textarea|select)$/i.test(el.tagName));
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      const p = Alpine.store('palette'); p.open ? p.close() : p.show();
      return;
    }
    if (e.key === 'Escape' && window.Alpine) { Alpine.store('ui').menu = false; return; }
    if (e.ctrlKey || e.metaKey || e.altKey || typing(e.target) || !window.Alpine) return;
    if (Alpine.store('palette').open) return;
    if (e.key === '/') { e.preventDefault(); Alpine.store('palette').show(); return; }
    if (e.key === '?') { e.preventDefault(); Alpine.store('ui').keys = true; return; }
    const k = e.key.toLowerCase();
    if (gPending && GO[k] && Date.now() - gPending < 1200) {
      e.preventDefault(); gPending = 0;
      if (location.pathname !== GO[k]) { say('Routing…'); window.location.href = GO[k]; }
      return;
    }
    gPending = k === 'g' ? Date.now() : 0;
  });

  /** Pull fresh XP and show achievements unlocked since the last check.
      Banners wait while a "Save blocked" toast is on screen, so a reward never
      lands on top of an error the user is still fixing. */
  async function refreshProgress() {
    const r = await api('/hud-api/progress/');
    if (!r.ok) return;
    Object.assign(Alpine.store('hud'), r.data.hud);
    const motion = window.neonMotion;
    const show = () => {
      const big = motion && fxLevel() !== 'off';
      for (const a of r.data.new_achievements) {
        say(`Achievement unlocked: ${a.title}.`, 'warn');
        if (big) motion.banner({ kicker: 'Achievement unlocked', title: a.title, text: a.description, icon: a.icon, xp: 50 });
        else { sound('ach'); Alpine.store('toasts').push({ tone: 'ach', icon: 'trophy', title: 'Achievement unlocked: ' + a.title, text: a.description }); }
      }
      if (motion) motion.xpSync(Alpine.store('hud'));
      const keys = r.data.new_achievements.map(a => a.key);
      if (keys.length) api('/hud-api/progress/seen/', { method: 'POST', body: { keys } });
    };
    const waitForCalm = (tries) => {
      if (Alpine.store('toasts').hasError && tries < 20) setTimeout(() => waitForCalm(tries + 1), 500);
      else show();
    };
    waitForCalm(0);
  }
  window.neonRefreshProgress = refreshProgress;

  document.addEventListener('alpine:initialized', () => {
    const flash = document.getElementById('flash-data');
    if (flash) {
      for (const m of JSON.parse(flash.textContent)) {
        const tone = m.level.includes('error') ? 'err' : m.level.includes('warning') ? 'warn' : 'heal';
        Alpine.store('toasts').push({ tone, title: tone === 'err' ? 'Action blocked' : tone === 'warn' ? 'Heads up' : 'Done', text: m.text });
        say(m.text, tone);
        if (tone === 'heal') screenFx('heal'); else if (tone === 'err') screenFx('damage');
      }
    }
    // A toast queued before a redirect (e.g. "Created X") is shown on the next page.
    const queued = sessionStorage.getItem('neon.toast');
    if (queued) {
      sessionStorage.removeItem('neon.toast');
      try { const t = JSON.parse(queued); Alpine.store('toasts').push(t); screenFx('heal'); say('Integrity restored. ' + t.title + '.', 'heal'); } catch (e) { /* ignore */ }
    }
    const main = document.getElementById('main');
    const line = main && main.dataset.say;
    if (line) say(line);
    refreshProgress();
  });

  // ---- targeting reticle: follows a fine pointer, locks onto anything you can act on -----
  (function reticle() {
    const el = document.getElementById('reticle');
    if (!el || !window.matchMedia || !matchMedia('(pointer: fine)').matches) return;
    const tag = el.querySelector('.tag');
    let x = -100, y = -100, tx = -100, ty = -100, w = 28, h = 28, tw = 28, th = 28, lockEl = null, raf = 0, seen = false;
    const TARGET = 'a[href], button:not(:disabled), [role="option"], summary, label.toggle, .choice, [data-lock]';
    function frame() {
      raf = 0;
      if (lockEl && !document.contains(lockEl)) lockEl = null;
      if (lockEl) {
        const r = lockEl.getBoundingClientRect();
        tx = r.left - 5; ty = r.top - 5; tw = r.width + 10; th = r.height + 10;
      }
      const k = fxLevel() === 'full' ? 0.28 : 1;
      x += (tx - x) * k; y += (ty - y) * k; w += (tw - w) * k; h += (th - h) * k;
      el.style.transform = `translate(${x}px, ${y}px)`;
      el.style.width = w + 'px'; el.style.height = h + 'px';
      if (Math.abs(tx - x) + Math.abs(ty - y) + Math.abs(tw - w) + Math.abs(th - h) > 0.5) raf = requestAnimationFrame(frame);
    }
    const kick = () => { if (!raf) raf = requestAnimationFrame(frame); };
    window.addEventListener('pointermove', (e) => {
      if (e.pointerType !== 'mouse' || fxLevel() === 'off') { root.classList.remove('has-reticle'); return; }
      if (!seen) { seen = true; x = e.clientX - 14; y = e.clientY - 14; }
      root.classList.add('has-reticle');
      let t = e.target.closest && e.target.closest(TARGET);
      if (t && t.matches('.loc')) t = t.querySelector('.loc-card') || t;   // city markers: frame the card
      if (t && !t.closest('.overlay .palette-list') && t.getBoundingClientRect().width < 640) {
        if (t !== lockEl) {
          lockEl = t; el.classList.add('locked');
          const href = (t.closest('a[href]') || t).getAttribute('href');
          tag.textContent = href && href.startsWith('/') ? 'lock ' + href.split('?')[0] : 'lock';
        }
      } else {
        lockEl = null; el.classList.remove('locked');
        tx = e.clientX - 14; ty = e.clientY - 14; tw = 28; th = 28;
      }
      kick();
    }, { passive: true });
    window.addEventListener('scroll', kick, { passive: true });
    document.addEventListener('pointerleave', () => root.classList.remove('has-reticle'));
    document.addEventListener('mouseout', (e) => { if (!e.relatedTarget) root.classList.remove('has-reticle'); });
  })();

  // ---- page transitions: tell the CSS which way we're going (back = slide the other way) --
  function isBack(activation) {
    try { return activation.navigationType === 'traverse' && activation.entry.index < activation.from.index; } catch (e) { return false; }
  }
  window.addEventListener('pageswap', (e) => { if (e.viewTransition && isBack(e.activation)) root.classList.add('vt-back'); });
  window.addEventListener('pagereveal', (e) => {
    if (!e.viewTransition) return;
    if (window.navigation && navigation.activation && isBack(navigation.activation)) root.classList.add('vt-back');
    e.viewTransition.finished.finally(() => root.classList.remove('vt-back'));
  });
  window.addEventListener('pageshow', () => root.classList.remove('vt-back'));
})();
