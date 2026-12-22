/* Front page: a log on the left, the same log as an OCSF picture on the right.
   The server (/hud-api/read-log/) says which piece of text fills which field. This file paints those
   pieces in the colours of the map, draws the picture, and lets you place what was left over. */
document.addEventListener('alpine:init', () => {
  const DATA = JSON.parse(document.getElementById('home-data').textContent);
  const NONE = { entity: '', rows: [], parts: [], left: [], problems: [], sentence: '' };
  const phone = matchMedia('(max-width: 700px)');
  const SVG = 'http://www.w3.org/2000/svg';
  const wait = (ms) => new Promise(ok => setTimeout(ok, ms));
  const ui = {};                                 // the elements, looked up once: $refs is empty after a clicked button is removed
  const full = () => window.neonMotion.level() === 'full';

  /** Same places as the map: who left, where right, what on top, proof at the bottom. In % of the picture. */
  function place(side, i, n) {
    const t = n === 1 ? 0 : i / (n - 1) - 0.5, small = phone.matches;
    const tall = t * (n === 2 ? 40 : 62) * (small ? 0.66 : 1), wide = t * (small ? 28 : 24);
    return { who: { x: small ? 15 : 13, y: 47 + tall }, where: { x: small ? 85 : 87, y: 47 + tall },
      what: { x: 50 + wide, y: small ? 9 : 12 }, proof: { x: 50 + wide, y: small ? 85 : 80 } }[side];
  }

  Alpine.data('reader', () => ({
    version: DATA.version, text: DATA.tries[0].raw, current: DATA.tries[0].key, r: { ...NONE, ...DATA.first }, parts: [], waiting: {},
    chosen: '', placed: [], dropped: [], picked: null, target: '', hot: '', view: 'names', error: '', copied: false, saving: false, savedUrl: '', turn: 0, timer: 0,

    init() {
      for (const k of ['text', 'scroll', 'paint', 'bench', 'wires', 'scene', 'spokes', 'type']) ui[k] = this.$refs[k];
      ui.text.value = this.text;
      this.show(this.r);
      this.$watch('hot', () => this.light());
      new ResizeObserver(() => this.wire()).observe(ui.bench);
      phone.addEventListener('change', () => this.arrange());
      this.fly();
    },

    // ---- reading -------------------------------------------------------------------------------
    use(key) {
      this.current = key;
      this.swap(DATA.tries.find(t => t.key === key).raw);
      window.neonSound('click');
    },
    own() {
      this.current = '';
      this.swap('');
      ui.text.focus();
    },
    swap(raw) {
      this.fresh();
      this.text = ui.text.value = raw;
      ui.scroll.scrollTop = 0;
      this.paint([]);
      return this.ask(true);
    },
    /** A different log: forget what was placed by hand in the last one. */
    fresh() { Object.assign(this, { chosen: '', placed: [], dropped: [], picked: null, target: '', hot: '', savedUrl: '' }); },
    typed() {
      const was = this.text, now = ui.text.value, grown = now.length - was.length;
      this.text = now;
      if (this.placed.length || this.dropped.length || this.picked) Object.assign(this, { placed: [], dropped: [], picked: null, target: '' });
      this.current = '';
      this.savedUrl = '';
      // Keep the colours that are still right while the server reads the new text.
      let same = 0;
      while (same < was.length && was[same] === now[same]) same++;
      this.paint(this.marks().flatMap(m => m.end <= same ? [m] : m.start >= same - Math.min(0, grown) ? [{ ...m, start: m.start + grown, end: m.end + grown }] : []));
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.ask(grown > 20), 180);
    },
    async ask(fly) {
      const turn = ++this.turn;
      clearTimeout(this.timer);
      if (!this.text.trim()) { this.error = ''; this.show(NONE); return; }
      const res = await window.neonApi('/hud-api/read-log/', { method: 'POST', body: { raw: this.text, entity: this.chosen, place: this.placed, drop: this.dropped } });
      if (turn !== this.turn) return;
      this.error = res.ok ? '' : res.data.error || 'The server could not read this log.';
      this.show(res.ok ? { ...NONE, ...res.data } : NONE);
      if (fly) this.fly();
    },
    setType(name) { this.fresh(); this.chosen = name; this.ask(true); },
    show(r) {
      this.r = r;
      this.waiting = {};
      ui.type.value = r.entity;
      this.paint(this.marks());
      this.arrange();
    },

    // ---- the log -------------------------------------------------------------------------------
    zoneOf(part) { const p = this.r.parts.find(x => x.field === part); return p ? p.zone : 'self'; },
    short(t) { return t.length > 46 ? t.slice(0, 44) + '…' : t; },
    marks() {
      const seen = new Set();
      return [...this.r.rows.map(v => ({ start: v.start, end: v.end, part: v.part, zone: this.zoneOf(v.part) })),
        ...this.r.left.map(b => ({ start: b.start, end: b.end, part: '', zone: 'left' }))]
        .filter(m => !seen.has(m.start) && seen.add(m.start)).sort((a, b) => a.start - b.start);
    },
    paint(marks) {
      const out = [];
      let at = 0;
      for (const m of marks) {
        if (m.start < at || m.end > this.text.length) continue;
        out.push(this.text.slice(at, m.start));
        const el = document.createElement('span');
        el.className = `m z-${m.zone}`;
        el.dataset.part = m.part;
        el.textContent = this.text.slice(m.start, m.end);
        out.push(el);
        at = m.end;
      }
      ui.paint.replaceChildren(...out, this.text.slice(at) + '\n');
    },
    /** The text box lies over the painted text, so find the piece under the pointer by its place. */
    over(e) {
      if (e.buttons) return;
      const hit = [...ui.paint.children].find(el => [...el.getClientRects()].some(b => e.clientX >= b.left && e.clientX <= b.right && e.clientY >= b.top && e.clientY <= b.bottom));
      this.hot = hit ? hit.dataset.part : '';
    },
    /** Selecting text in the log picks it up, so anything can be placed, not only what was found. */
    grab() {
      const t = ui.text, start = t.selectionStart, end = t.selectionEnd, text = this.text.slice(start, end);
      if (text.trim() && text.length <= 200 && !text.includes('\n') && end - start < this.text.length) this.pick({ start, end, text }, true);
    },

    // ---- the picture ---------------------------------------------------------------------------
    get result() {
      const at = (p) => (this.r.rows.find(v => v.path === p) || {}).shown;
      return at('status_id') || at('activity_id') || '';
    },
    arrange() {
      const sides = {};
      this.r.parts.forEach(p => { (sides[p.side] = sides[p.side] || []).push(p); });
      this.parts = Object.entries(sides).flatMap(([side, list]) => list.map((p, i) => ({ ...p, ...place(side, i, list.length) })));
      this.spokes();
      this.$nextTick(() => this.light());
    },
    spokes() {
      ui.spokes.replaceChildren(...this.parts.map(p => {
        const el = document.createElementNS(SVG, 'line');
        const on = p.values.length && !this.waiting[p.field];
        for (const [k, v] of Object.entries({ x1: 50, y1: 47, x2: p.x, y2: p.y, class: `z-${p.zone} ${on ? 'must' : 'thin'}${this.hot === p.field ? ' on' : ''}` })) el.setAttribute(k, v);
        return el;
      }));
    },
    light() {
      ui.bench.classList.toggle('lit', !!this.hot);
      for (const el of ui.paint.children) el.classList.toggle('hot', !!this.hot && el.dataset.part === this.hot);
      this.spokes();
      this.wire();
    },
    /** Straight lines from the lit pieces to their part. */
    wire() {
      const svg = ui.wires, box = ui.bench.getBoundingClientRect();
      const node = this.hot && ui.scene.querySelector(`[data-part="${this.hot}"] .disc`);
      if (!node || getComputedStyle(svg).display === 'none') { svg.replaceChildren(); return; }
      const n = node.getBoundingClientRect(), slab = ui.scroll.getBoundingClientRect(), zone = this.zoneOf(this.hot);
      const cx = n.left + n.width / 2, cy = n.top + n.height / 2;
      svg.replaceChildren(...[...ui.paint.querySelectorAll('.hot')].flatMap(el => {
        const m = [...el.getClientRects()].pop();
        if (!m || m.bottom < slab.top || m.bottom > slab.bottom + 2) return [];
        const edge = slab.right, y = m.bottom, far = Math.hypot(cx - edge, cy - y), k = (far - n.width / 2) / far;
        return [['on-slab', `M${m.left - box.left} ${y - box.top}H${edge - box.left}`],
          ['', `M${edge - box.left} ${y - box.top}L${edge + (cx - edge) * k - box.left} ${y + (cy - y) * k - box.top}`]].map(([where, d]) => {
          const path = document.createElementNS(SVG, 'path');
          path.setAttribute('d', d);
          path.setAttribute('class', `z-${zone} ${where}`);
          return path;
        });
      }));
    },
    /** Each found piece flies from the log to its part, and the part fills when it lands. */
    async fly() {
      if (!full()) return;
      const turn = this.turn, filled = this.parts.filter(p => p.values.length);
      this.waiting = Object.fromEntries(filled.map(p => [p.field, true]));
      this.spokes();
      await this.$nextTick();
      await wait(140);
      const bench = ui.bench, slab = ui.scroll.getBoundingClientRect();
      const land = (field) => { if (turn !== this.turn) return; delete this.waiting[field]; this.spokes(); };
      await Promise.all([...ui.paint.querySelectorAll('.m')].filter(el => this.waiting[el.dataset.part]).map(async (el, i) => {
        await wait(i * 70);
        if (turn !== this.turn) return;
        const node = ui.scene.querySelector(`[data-part="${el.dataset.part}"] .disc`);
        const box = bench.getBoundingClientRect(), a = el.getClientRects()[0];
        if (!node || !a || a.top > slab.bottom) { land(el.dataset.part); return; }
        const b = node.getBoundingClientRect();
        const chip = Object.assign(document.createElement('span'), { className: el.className + ' flying', textContent: this.short(el.textContent) });
        chip.setAttribute('aria-hidden', 'true');
        bench.append(chip);
        const w = chip.offsetWidth, h = chip.offsetHeight;
        chip.animate([{ transform: `translate(${a.left - box.left}px, ${a.top - box.top}px)`, opacity: 1 },
          { transform: `translate(${b.left + b.width / 2 - w / 2 - box.left}px, ${b.top + b.height / 2 - h / 2 - box.top}px) scale(.6)`, opacity: 1, offset: 0.92 },
          { transform: `translate(${b.left + b.width / 2 - w / 2 - box.left}px, ${b.top + b.height / 2 - h / 2 - box.top}px) scale(.3)`, opacity: 0 }], { duration: 520, easing: 'cubic-bezier(.5, 0, .2, 1)', fill: 'both' });
        await wait(480);
        land(el.dataset.part);
        await wait(60);
        chip.remove();
      }));
      if (turn === this.turn) { this.waiting = {}; this.spokes(); }
    },

    // ---- placing by hand -----------------------------------------------------------------------
    get aimed() {
      if (this.target === 'self') return { caption: this.r.label, type: this.r.entity, ...this.r.self };
      return this.r.parts.find(p => p.field === this.target) || { caption: '', values: [], free: [] };
    },
    pick(b, keep) {
      if (!keep && this.picked && this.picked.start === b.start) { this.unpick(); return; }
      Object.assign(this, { picked: { start: b.start, end: b.end, text: b.text }, target: '' });
    },
    unpick() { this.picked = null; this.target = ''; },
    aim(part) { this.target = !this.picked && this.target === part ? '' : part; },
    async put(path) {
      const { start, end } = this.picked;
      this.placed.push({ path, start, end });
      this.dropped = this.dropped.filter(p => p !== path);
      this.unpick();
      this.savedUrl = '';
      await this.ask();
      const ok = this.r.rows.some(v => v.path === path && v.start === start);
      window.neonSound(ok ? 'heal' : 'err');
      if (!ok) { // it did not fit: say why once, and put the piece back
        const why = this.r.problems[0] || this.error;
        this.placed = this.placed.filter(p => p.path !== path);
        await this.ask();
        Alpine.store('toasts').push({ tone: 'err', title: 'That does not fit', text: why });
      }
    },
    take(v) {
      this.placed = this.placed.filter(p => p.path !== v.path);
      this.dropped.push(v.path);
      this.savedUrl = '';
      this.hot = '';
      this.ask();
    },

    // ---- keeping it ----------------------------------------------------------------------------
    async copy() {
      try { await navigator.clipboard.writeText(JSON.stringify(this.r.record, null, 2)); } catch (e) { this.error = 'The browser did not allow copying. Select the text instead.'; return; }
      this.copied = true;
      setTimeout(() => { this.copied = false; }, 1600);
    },
    async save() {
      this.saving = true;
      const { entity, record } = this.r, turn = this.turn;
      const res = await window.neonApi(`/api/entities/${entity}/records/`, { method: 'POST', body: { ...record, _client: { imported: true } } });
      this.saving = false;
      const toasts = Alpine.store('toasts');
      if (!res.ok) { toasts.push({ tone: 'err', title: 'Not saved', text: res.data.error || 'The server refused the record.' }); return; }
      const url = `/entry/${entity}/${res.data.id}/`;
      if (turn === this.turn) this.savedUrl = url;
      toasts.push({ tone: 'ok', title: 'Record saved', text: res.data.label, url, urlText: 'Open the record' });
      window.neonRefreshProgress();
    },
  }));
});
