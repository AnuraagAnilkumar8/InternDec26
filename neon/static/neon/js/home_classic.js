/* Front page, "the translation": moves each value of a raw sample log into its OCSF field.
   The motion shows the mapping; the verdict and the class / type numbers come from the real
   validator (POST /api/entities/<class>/validate/). */
document.addEventListener('alpine:init', () => {
  const DATA = JSON.parse(document.getElementById('home-data').textContent);
  let threads = [], rawTop = 0, frame = 0, last = 0;   // kept outside Alpine: they change every frame
  const STEP = 190, FLIGHT = 520;   // ms between values leaving, and in the air

  Alpine.data('translator', () => ({
    version: DATA.version, key: DATA.samples[0].key, landed: {}, flying: {}, hot: '',
    done: false, derived: {}, errors: 0, error: '', saving: false, saved: {}, run: 0,

    get sample() { return DATA.samples.find(s => s.key === this.key); },
    get json() { return JSON.stringify(this.done ? { ...this.sample.record, ...this.derived } : this.sample.record, null, 2); },
    get rows() { return this.sample.groups.flatMap(g => g.rows); },

    init() {
      const redraw = () => this.draw();
      window.addEventListener('scroll', () => this.follow(), { passive: true });
      new ResizeObserver(redraw).observe(this.$refs.stage);
      if (document.fonts) document.fonts.ready.then(redraw);
      // Play once, when the stage is actually on screen.
      const io = new IntersectionObserver((e) => { if (e.some(x => x.isIntersecting)) { io.disconnect(); this.play(); } }, { threshold: 0.15 });
      io.observe(this.$refs.stage);
    },
    pick(key) { if (key === this.key) return; this.key = key; this.play(); },

    /** Each mapped value gets an underline fixed to the log, and a thread from the log's edge to its row. */
    draw() {
      const stage = this.$refs.stage, box = stage.getBoundingClientRect();
      const raw = this.$refs.raw.getBoundingClientRect(), rec = stage.querySelector('.rec').getBoundingClientRect();
      const path = (name) => {
        const el = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        el.dataset.wire = name;
        el.setAttribute('pathLength', 1);
        return el;
      };
      const tails = [];
      threads = [];
      for (const mark of stage.querySelectorAll('.mark')) {
        const a = [...mark.getClientRects()].pop(), y = a.bottom + 1 - raw.top;
        for (const name of mark.dataset.paths.split(' ')) {
          const row = stage.querySelector(`[data-row="${name}"]`);
          if (!row) continue;
          const tail = path(name);
          tail.setAttribute('d', `M${a.left - raw.left} ${y}H${raw.width}`);
          tails.push(tail);
          const i = threads.length;
          threads.push({ el: path(name), y, x1: raw.right - box.left, x2: rec.left - box.left, y2: row.getBoundingClientRect().top + 15 - box.top,
            swing: 0, speed: 0, pull: 95 + (i * 37) % 60 });      // slightly different springs, so they don't move as one
        }
      }
      this.$refs.tails.replaceChildren(...tails);
      this.$refs.wires.replaceChildren(...threads.map(t => t.el));
      rawTop = raw.top - box.top;
      threads.forEach(t => this.hang(t));
      this.paint();
    },
    /** Both ends stay attached; the middle of the thread trails behind by `swing`. */
    hang(t) {
      const y1 = rawTop + t.y, bend = (t.x2 - t.x1) * 0.55;
      t.el.setAttribute('d', `M${t.x1} ${y1}C${t.x1 + bend} ${y1 + t.swing} ${t.x2 - bend} ${t.y2 + t.swing * 0.6} ${t.x2} ${t.y2}`);
    },
    /** The log panel moved (it follows the scroll): keep the threads attached and let them swing. */
    follow() {
      if (!frame) { last = performance.now(); frame = requestAnimationFrame(t => this.sway(t)); }
    },
    sway(now) {
      frame = 0;
      const dt = Math.min(0.032, Math.max(0.001, (now - last) / 1000));
      last = now;
      const top = this.$refs.raw.getBoundingClientRect().top - this.$refs.stage.getBoundingClientRect().top;
      const moved = top - rawTop, springy = window.neonMotion.level() === 'full';
      rawTop = top;
      let busy = moved !== 0;
      for (const t of threads) {
        if (springy) {
          t.swing = Math.max(-90, Math.min(90, t.swing - moved * 0.9));
          t.speed += (-t.pull * t.swing - 7 * t.speed) * dt;
          t.swing += t.speed * dt;
          if (Math.abs(t.swing) < 0.2 && Math.abs(t.speed) < 2) t.swing = t.speed = 0; else busy = true;
        } else t.swing = t.speed = 0;
        this.hang(t);
      }
      if (busy) frame = requestAnimationFrame(t => this.sway(t));
    },
    /** Show the wires whose value is on its way or has landed; emphasise the one being pointed at. */
    paint() {
      const on = { ...this.landed, ...this.flying }, hot = this.hot;
      for (const w of [...this.$refs.tails.children, ...this.$refs.wires.children]) {
        w.classList.toggle('on', !!on[w.dataset.wire]);
        w.classList.toggle('hot', hot === w.dataset.wire);
      }
    },

    async play() {
      const run = ++this.run, level = window.neonMotion.level();
      this.$refs.stage.querySelectorAll('.fly').forEach(e => e.remove());
      Object.assign(this, { landed: {}, flying: {}, done: false, error: '', derived: {}, hot: '' });
      const checked = window.neonApi(`/api/entities/${this.sample.entity}/validate/`, { method: 'POST', body: this.sample.record });
      await this.$nextTick();
      this.draw();
      await this.$nextTick();
      if (level === 'full') await Promise.all(this.rows.map((r, i) => this.fly(r, i * STEP, run)));
      if (run !== this.run) return;                       // another sample was picked meanwhile
      this.landed = Object.fromEntries(this.rows.map(r => [r.path, true]));
      const r = await checked;
      if (run !== this.run) return;
      if (!r.data.derived) { this.error = r.data.error || 'The validator did not answer. Try Replay.'; return; }
      const { category_uid, class_uid, type_uid, type_name, class_name, category_name, activity_name } = r.data.derived;
      this.derived = { category_uid, category_name, class_uid, class_name, activity_name, type_uid, type_name };
      const errs = r.data.issues.filter(i => i.level === 'error');
      this.errors = errs.length;
      this.error = errs.length ? errs[0].message : '';
      this.done = true;
    },

    async fly(row, delay, run) {
      await new Promise(ok => setTimeout(ok, delay));
      const stage = this.$refs.stage;
      if (run !== this.run) return;
      this.flying[row.path] = true;
      const from = [...stage.querySelectorAll('.mark')].find(m => m.dataset.paths.split(' ').includes(row.path));
      const to = stage.querySelector(`[data-row="${row.path}"] .val`);
      const [tail, thread] = stage.querySelectorAll(`[data-wire="${row.path}"]`);
      let chip = null;
      if (from && to && thread && thread.getClientRects().length) {
        const box = stage.getBoundingClientRect(), a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
        chip = Object.assign(document.createElement('span'), { className: 'fly', textContent: from.textContent });
        chip.setAttribute('aria-hidden', 'true');
        stage.append(chip);
        const at = (r) => `translate(${r.left - box.left}px, ${r.top - box.top}px)`;
        const opts = { duration: FLIGHT, easing: 'cubic-bezier(.45, .05, .25, 1)', fill: 'both' };
        const reveal = (el, start, end) => el.animate([
          { strokeDasharray: '1 1', strokeDashoffset: 1, offset: 0 }, { strokeDasharray: '1 1', strokeDashoffset: 1, offset: start },
          { strokeDasharray: '1 1', strokeDashoffset: 0, offset: end }, { strokeDasharray: '1 1', strokeDashoffset: 0, offset: 1 }], { duration: FLIGHT });
        reveal(tail, 0, 0.45); reveal(thread, 0.45, 1);
        chip.animate([{ transform: at(a) }, { transform: at(b) }], opts);
      }
      await new Promise(ok => setTimeout(ok, FLIGHT));
      if (chip) chip.remove();
      if (run === this.run) this.landed[row.path] = true;
    },

    async save() {
      const { key, sample } = this;
      this.saving = true;
      const r = await window.neonApi(`/api/entities/${sample.entity}/records/`, { method: 'POST', body: { ...sample.record, _client: { imported: true } } });
      this.saving = false;
      const toasts = Alpine.store('toasts');
      if (!r.ok) { toasts.push({ tone: 'err', title: 'Not saved', text: r.data.error || 'The server refused the record.' }); return; }
      this.saved[key] = `/entry/${sample.entity}/${r.data.id}/`;
      toasts.push({ tone: 'ok', title: 'Record saved', text: `${r.data.label}. It is marked as a sample.`, url: this.saved[key], urlText: 'Open the record' });
      window.neonRefreshProgress();
    },
  }));
});
