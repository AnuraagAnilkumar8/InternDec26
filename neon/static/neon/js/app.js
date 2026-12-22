/* Shared page behaviour: stores (hud, prefs, ui, toasts, palette), search (Ctrl+K),
   keyboard shortcuts, theme and effects settings, and progress updates. */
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

  window.neonSound = sound;

  document.addEventListener('alpine:init', () => {
    const hudEl = document.getElementById('hud-data');
    Alpine.store('hud', hudEl ? JSON.parse(hudEl.textContent) : {});

    Alpine.store('prefs', {
      level: fxLevel(),
      sound: localStorage.getItem('neon.sound') === '1',
      theme: localStorage.getItem('neon.theme') || 'system',
      get dark() { return this.shown === 'dark'; },
      shown: root.dataset.theme,
      setTheme(t) {
        this.theme = t;
        if (t === 'system') localStorage.removeItem('neon.theme'); else localStorage.setItem('neon.theme', t);
        this.shown = window.neonApplyTheme();
      },
      setLevel(lv) {
        this.level = lv; localStorage.setItem('neon.fx', lv);
        root.classList.remove('fx-full', 'fx-calm', 'fx-off');
        root.classList.add('fx-' + lv);
      },
      setSound(on) {
        this.sound = on; localStorage.setItem('neon.sound', on ? '1' : '0');
        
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
        const icon = t.icon || { heal: 'ok', err: 'damage', warn: 'warn', ach: 'trophy', ok: 'ok' }[t.tone] || 'ok';
        const life = t.tone === 'err' ? 9000 : 6000;
        this.items.push({ id, tone: t.tone || 'ok', icon, title: t.title, text: t.text || '', url: t.url || '', urlText: t.urlText || 'Open',  leaving: false });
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
      q: '', sel: 0, items: [],
      async init() {
        this.items = [
          { label: 'Home: what OCSF does', url: '/', icon: 'home', hint: 'Page' },
          { label: 'Dashboard', url: '/hud/', icon: 'hud', hint: 'Page' },
          { label: 'Logs (event classes)', url: '/logs/', icon: 'log', hint: 'Page' },
          { label: 'Components (objects)', url: '/components/', icon: 'component', hint: 'Page' },
          { label: 'Relationship map', url: '/map/', icon: 'map', hint: 'Page' },
          { label: 'Recent activity', url: '/quests/', icon: 'quest', hint: 'Page' },
          { label: 'Achievements', url: '/achievements/', icon: 'trophy', hint: 'Page' },
          { label: 'Guided first record', url: '/entry/user/new/?tutorial=1', icon: 'flag', hint: 'Page' },
          { label: 'Use light theme', cmd: 'light', icon: 'sun', hint: 'Setting' },
          { label: 'Use dark theme', cmd: 'dark', icon: 'moon', hint: 'Setting' },
          { label: 'Match the system theme', cmd: 'system', icon: 'settings', hint: 'Setting' },
          { label: 'Keyboard shortcuts', cmd: 'keys', icon: 'settings', hint: 'Help' },
        ];
        this.$watch('q', () => { this.sel = 0; });
        const r = await api('/api/entities/');
        if (r.ok) {
          for (const e of r.data.entities) {
            const section = e.kind === 'event' ? 'logs' : 'components';
            this.items.push({ label: `${e.caption}`, url: `/${section}/${e.name}/`, icon: e.kind === 'event' ? 'log' : 'component', hint: `${e.friendly_kind}: ${e.name}` });
            this.items.push({ label: `New ${e.caption} record`, url: `/entry/${e.name}/new/`, icon: 'plus', hint: `new ${e.name}` });
          }
        }
      },
      get results() {
        const q = this.q.trim().toLowerCase();
        if (!q) return this.items.filter(i => i.hint === 'Page').concat(this.items.filter(i => i.icon === 'log' && i.hint !== 'Page')).slice(0, 14);
        const words = q.split(/\s+/);
        return this.items
          .map(i => { const hay = (i.label + ' ' + i.hint + ' ' + (i.cmd || '')).toLowerCase(); const ok = words.every(w => hay.includes(w));
            return ok ? { i, score: hay.indexOf(words[0]) + (i.label.toLowerCase().startsWith(q) ? -50 : 0) + (i.cmd === q ? -100 : 0) + (i.icon === 'plus' && !q.startsWith('new') ? 30 : 0) } : null; })
          .filter(Boolean).sort((a, b) => a.score - b.score).slice(0, 14).map(x => x.i);
      },
      move(d) { const n = this.results.length; if (n) this.sel = (this.sel + d + n) % n; },
      run(cmd) {
        Alpine.store('palette').close();
        if (cmd === 'keys') Alpine.store('ui').keys = true; else Alpine.store('prefs').setTheme(cmd);
      },
      go(i) {
        const item = this.results[i === undefined ? this.sel : i];
        if (!item) return;
        sound('click');
        if (item.cmd) return this.run(item.cmd);
        window.location.href = item.url;
      },
    }));
  });

  // ---- keyboard: Ctrl/Cmd+K or / opens search, ? lists keys, G+letter goes to a page ----------
  const GO = { h: '/', d: '/hud/', l: '/logs/', c: '/components/', m: '/map/', q: '/quests/', a: '/achievements/' };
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
      if (location.pathname !== GO[k]) { window.location.href = GO[k]; }
      return;
    }
    gPending = k === 'g' ? Date.now() : 0;
  });

  /** Pull fresh XP and show achievements unlocked since the last check.
      Achievements wait while a "Save blocked" toast is on screen, so a reward never
      lands on top of an error the user is still fixing. */
  async function refreshProgress() {
    const r = await api('/hud-api/progress/');
    if (!r.ok) return;
    const before = Alpine.store('hud').level_pct, gained = r.data.hud.xp - Alpine.store('hud').xp;
    Object.assign(Alpine.store('hud'), r.data.hud);
    if (gained > 0) Alpine.nextTick(() => window.neonMotion.fillXp(before));
    const show = () => {
      const won = r.data.new_achievements;
      if (won.length) {
        sound('ach');
        Alpine.store('toasts').push({ tone: 'ach', icon: 'trophy', url: '/achievements/', urlText: 'See achievements',
          title: won.length === 1 ? 'Achievement: ' + won[0].title : `${won.length} achievements earned`,
          text: won.length === 1 ? won[0].description : won.map(a => a.title).join(', ') });
      }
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
        Alpine.store('toasts').push({ tone, title: tone === 'err' ? 'That did not work' : tone === 'warn' ? 'Please note' : 'Done', text: m.text });
      }
    }
    // A toast queued before a redirect (e.g. "Created X") is shown on the next page.
    const queued = sessionStorage.getItem('neon.toast');
    if (queued) {
      sessionStorage.removeItem('neon.toast');
      try { const t = JSON.parse(queued); Alpine.store('toasts').push(t); } catch (e) { /* ignore */ }
    }
    refreshProgress();
  });
})();
