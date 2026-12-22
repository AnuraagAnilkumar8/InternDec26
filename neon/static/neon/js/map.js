/* Relationship map, two views of one type.
   Picture: the type in the middle, its few main parts around it, always in the same places
   (who left, where right, what top, proof bottom). Clicking a part zooms into it.
   List: every link, what links to it on the left, what it links to on the right. Plain text and buttons, plus three SVG paths for all the threads together, so it stays
   light however many links a type has. Data comes one type at a time from /hud-api/links/<name>/. */
document.addEventListener('alpine:init', () => {
  const INDEX = JSON.parse(document.getElementById('map-index').textContent);
  const START = JSON.parse(document.getElementById('map-focus').textContent);
  const HEAD = { required: 'Required', recommended: 'Recommended', optional: 'Optional' };
  const cache = new Map(), ui = {};
  let frame = 0, last = 0, cardTop = 0, swing = 0, speed = 0, hotKey = '';   // change every frame: kept outside Alpine

  async function load(name) {
    if (!cache.has(name)) {
      const r = await window.neonApi(`/hud-api/links/${name}/`);
      if (!r.ok) return null;
      cache.set(name, r.data);
    }
    return cache.get(name);
  }
  const ZONES = { who: 'Who', where: 'Where', what: 'What', proof: 'Proof' };
  const SPREAD = [0, 0, 38, 62, 72];             // how far a side's 2, 3 or 4 parts reach, in % of the picture
  const phone = matchMedia('(max-width: 700px)');

  /** Where part i of n goes, in % of the picture. */
  function place(zone, i, n) {
    const t = n === 1 ? 0 : i / (n - 1) - 0.5, reach = t * SPREAD[Math.min(n, 4)], small = phone.matches;
    const tall = reach * (small ? (n > 3 ? 0.72 : 0.62) : 0.96), wide = reach * (small ? (n === 2 ? 0.74 : 1) : 0.68);
    return { who: { x: small ? 14 : 13, y: 48 + tall }, where: { x: small ? 86 : 87, y: 48 + tall }, what: { x: 50 + wide, y: 12 }, proof: { x: 50 + wide, y: small ? 84 : 80 } }[zone];
  }
  const title = (name) => (INDEX.find(e => e.name === name) || {}).label || name;

  Alpine.data('linkMap', () => ({
    d: null, rows: [], trail: [], q: '', sel: 0, error: '', view: 'picture', tip: '', parts: [], zones: [], ring: false,

    init() {
      // Kept once: $refs is looked up from the clicked button, which is gone after moving to another type.
      for (const k of ['stage', 'left', 'focus', 'right', 'plain', 'need', 'hot', 'scene', 'spokes']) ui[k] = this.$refs[k];
      history.replaceState({ trail: [START] }, '');
      this.show(START, [START]);
      window.addEventListener('popstate', (e) => { const t = (e.state && e.state.trail) || [START]; this.show(t[t.length - 1], t, true, 'out'); });
      phone.addEventListener('change', () => this.d && this.arrange());
      this.$watch('tip', () => this.spokes());
      window.addEventListener('scroll', () => this.follow(), { passive: true });
      new ResizeObserver(() => this.draw()).observe(ui.stage);
    },
    get found() {
      const q = this.q.trim().toLowerCase();
      if (!q) return [];
      const at = (e) => { const i = e.label.toLowerCase().indexOf(q); return i >= 0 ? i : e.name.includes(q) ? 50 : -1; };
      return INDEX.map(e => ({ ...e, at: at(e) })).filter(e => e.at >= 0)
        .sort((a, b) => a.at - b.at || a.label.length - b.label.length).slice(0, 9);
    },

    go(name, el) {
      this.q = '';
      if (this.d && name === this.d.name) return;
      const trail = [...this.trail.map(t => t.name), name].slice(-6);
      history.pushState({ trail }, '', `?focus=${name}`);
      this.show(name, trail, true, 'in', el);
    },
    back(i) {
      const trail = this.trail.slice(0, i + 1).map(t => t.name), name = trail[i];
      history.pushState({ trail }, '', `?focus=${name}`);
      this.show(name, trail, true, 'out');
    },
    async show(name, trail, moved, way, el) {
      this.want = name;
      const zoom = moved && this.view === 'picture' && window.neonMotion.level() === 'full';
      const [d] = await Promise.all([load(name), zoom && this.leave(way, el)]);
      if (this.want !== name) return;                      // another type was picked meanwhile
      if (!d) { if (ui.left_) ui.left_.cancel(); this.error = 'Could not load this type. Check that the server is running, then try again.'; return; }
      const side = !moved || !this.d ? 0 : this.d.out.some(o => o.name === name) ? 1 : -1;
      this.error = '';
      // Long lists start folded, so the whole picture fits on a screen.
      d.in.forEach(g => { g.open = d.in_total <= 12; });
      this.d = d;
      this.tip = '';
      this.arrange();
      this.trail = trail.map(n => ({ name: n, label: title(n) }));
      this.rows = this.children(d, 0, '');
      hotKey = '';
      await this.$nextTick();
      if (this.view === 'picture') {
        if (moved) ui.scene.querySelector('h2').focus({ preventScroll: true });
        if (zoom) this.arrive(way);
        return;
      }
      if (moved) {
        ui.focus.querySelector('h2').focus({ preventScroll: true });
        const top = ui.stage.getBoundingClientRect().top;
        if (top < 0) window.scrollBy(0, top - 80);
        for (const el of [ui.left, ui.focus, ui.right]) window.neonMotion.stepIn(el, side);
      }
      this.settle();
    },

    // ---- picture -------------------------------------------------------------------------------
    look(view) { this.view = view; if (view === 'list') this.settle(); },
    arrange() {
      const drawn = this.d.out.filter(o => o.drawn), sides = {};
      drawn.forEach(o => { (sides[o.zone] = sides[o.zone] || []).push(o); });
      this.parts = Object.entries(sides).flatMap(([zone, list]) => list.map((o, i) => ({ ...o, ...place(zone, i, list.length) })));
      // All of one kind: spread them evenly around instead of piling them on one side.
      this.ring = Object.keys(sides).length === 1 && drawn.length > 1;
      if (this.ring) this.parts.forEach((p, i, all) => {
        const a = Math.PI * (2 * i / all.length + (all.length % 2 ? -0.5 : 1 / all.length));
        p.x = 50 + Math.cos(a) * (phone.matches ? 36 : 30); p.y = Math.min(79, 47 + Math.sin(a) * 35);   // leaves room for a two-line name below
      });
      this.zones = this.ring ? [] : Object.entries(sides).map(([key, list]) => {
        const p = place(key, 0, list.length);
        return { key, label: ZONES[key], ...(key === 'who' || key === 'where' ? { x: p.x, y: p.y - 13 } : { x: p.x - 9, y: p.y - 2 }) };
      });
      this.spokes();
    },
    spokes() {
      ui.spokes.replaceChildren(...this.parts.map(p => {
        const el = document.createElementNS('http://www.w3.org/2000/svg', 'line');
        for (const [k, v] of Object.entries({ x1: 50, y1: 48, x2: p.x, y2: p.y, class: `z-${p.zone}${p.requirement === 'required' ? ' must' : ''}${this.tip === p.field ? ' on' : ''}` })) el.setAttribute(k, v);
        return el;
      }));
    },
    get sentence() {
      if (!this.d) return '';
      const p = this.parts.find(x => x.field === this.tip), me = this.d.label;
      if (!p) {
        if (!this.d.out.length) return `${me} has no parts inside. It holds plain values: ${this.d.values.join(', ')}.`;
        return this.d.description;
      }
      const type = p.label.toLowerCase() === p.caption.toLowerCase() ? '' : ` (${p.many ? 'a list of type' : 'type'} ${p.label})`;
      return { required: `${me} always has: ${p.caption}${type}.`, recommended: `${me} should have: ${p.caption}${type}.` }[p.requirement] || `${me} can have: ${p.caption}${type}.`;
    },
    /** Zoom in: fly into the clicked part. Zoom out: shrink back. */
    async leave(way, el) {
      const s = ui.scene.getBoundingClientRect(), r = el && el.querySelector('.disc').getBoundingClientRect();
      ui.scene.style.transformOrigin = way === 'in' && r ? `${r.left + r.width / 2 - s.left}px ${r.top + r.height / 2 - s.top}px` : '50% 48%';
      const a = ui.scene.animate([{ transform: 'none', opacity: 1 }, { transform: `scale(${way === 'in' ? 2.4 : 0.5})`, opacity: 0 }], { duration: 260, easing: 'ease-in', fill: 'forwards' });
      await a.finished.catch(() => {});
      ui.left_ = a;
    },
    arrive(way) {
      if (ui.left_) ui.left_.cancel();
      ui.scene.style.transformOrigin = '50% 48%';
      ui.scene.animate([{ transform: `scale(${way === 'in' ? 0.55 : 1.8})`, opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 300, easing: 'cubic-bezier(.2, .7, .3, 1)' });
    },

    // ---- list ----------------------------------------------------------------------------------
    children(d, depth, parent) {
      // A type with many links starts with its optional ones folded into one row.
      const optional = d.out.filter(o => !['required', 'recommended'].includes(o.requirement));
      if (!depth && !parent && d.out.length > 10 && optional.length > 2 && optional.length < d.out.length) {
        const rest = { ...d, out: d.out.filter(o => !optional.includes(o)) };
        return [...this.children(rest, 0, ''), { key: '/~optional', fold: true, label: 'Optional', links: optional.length, depth: 0, open: false, head: '', out: optional }];
      }
      let head = parent === '/~optional' ? 'optional' : '';
      return d.out.map(o => {
        const kind = HEAD[o.requirement] ? o.requirement : 'optional';
        const row = { ...o, depth, key: parent + '/' + o.field, open: false, head: !depth && kind !== head ? HEAD[kind] : '' };
        head = kind;
        return row;
      });
    },
    async toggle(row) {
      if (!row.open) {
        const d = row.fold ? row : await load(row.name);
        if (!d) { this.error = 'Could not load these links. Try again.'; return; }
        const at = this.rows.findIndex(r => r.key === row.key);
        if (at < 0 || row.open) return;                     // moved on, or clicked twice
        row.open = true;
        this.rows.splice(at + 1, 0, ...this.children(d, row.fold ? 0 : row.depth + 1, row.key));
      } else {
        row.open = false;
        this.rows = this.rows.filter(r => !r.key.startsWith(row.key + '/'));
      }
      this.settle();
    },

    /** The row under the pointer (or keyboard focus) gets its thread picked out. */
    point(e) {
      const el = e && e.target.closest('[data-in], [data-out]');
      const key = el ? (el.dataset.in !== undefined ? 'in:' + el.dataset.in : 'out:' + el.dataset.out) : '';
      if (key !== hotKey) { hotKey = key; this.draw(); }
    },
    async settle() { await this.$nextTick(); this.draw(); },

    draw() {
      const stage = ui.stage, box = stage.getBoundingClientRect(), card = ui.focus.getBoundingClientRect();
      const paths = { plain: '', need: '', hot: '' };
      cardTop = card.top - box.top;
      // Stacked on a phone: the headings say it all, so no threads.
      if (this.d && getComputedStyle(stage).gridTemplateColumns.split(' ').length > 1) {
        const y1 = cardTop + Math.min(card.height / 2, 90);
        for (const el of stage.querySelectorAll('[data-in], [data-out]')) {
          const r = el.getBoundingClientRect(), into = el.dataset.in !== undefined;
          const x1 = (into ? card.left : card.right) - box.left, x2 = (into ? r.right : r.left) - box.left, y2 = r.top + r.height / 2 - box.top;
          const bend = (x2 - x1) * 0.55, line = `M${x1} ${y1}C${x1 + bend} ${y1 + swing} ${x2 - bend} ${y2 + swing * 0.6} ${x2} ${y2}`;
          const key = into ? 'in:' + el.dataset.in : 'out:' + el.dataset.out;
          paths[key === hotKey ? 'hot' : el.dataset.need ? 'need' : 'plain'] += line;
        }
      }
      for (const k in paths) ui[k].setAttribute('d', paths[k]);
    },
    /** The middle card follows the scroll; the threads stay tied to it and swing a little. */
    follow() { if (!frame && this.d && this.view === 'list') { last = performance.now(); frame = requestAnimationFrame(t => this.sway(t)); } },
    sway(now) {
      frame = 0;
      const dt = Math.min(0.032, Math.max(0.001, (now - last) / 1000));
      last = now;
      const top = ui.focus.getBoundingClientRect().top - ui.stage.getBoundingClientRect().top, moved = top - cardTop;
      if (window.neonMotion.level() === 'full') {
        swing = Math.max(-70, Math.min(70, swing - moved * 0.8));
        speed += (-120 * swing - 8 * speed) * dt;
        swing += speed * dt;
        if (Math.abs(swing) < 0.2 && Math.abs(speed) < 2) swing = speed = 0;
      } else swing = speed = 0;
      this.draw();
      if (moved || swing) frame = requestAnimationFrame(t => this.sway(t));
    },
  }));
});
