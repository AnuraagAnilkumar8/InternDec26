/* Dashboard: category tiles that open in place, and motion for progress made since the last visit. */
document.addEventListener('alpine:init', () => {
  const full = () => window.neonMotion.level() === 'full';

  Alpine.data('categories', () => ({
    open: '', latest: {}, failed: false,

    init() {
      const wanted = location.hash.slice(1);
      if (wanted && document.getElementById('cat-' + wanted)) this.toggle(wanted);     // back from a Log list: same tile open
      // Segments filled since this browser last looked pop, so you see what your visit changed.
      const on = [...this.$refs.tiles.querySelectorAll('.segs .on')], now = on.map(s => s.dataset.log);
      const before = JSON.parse(localStorage.getItem('neon.explored') || 'null');
      localStorage.setItem('neon.explored', JSON.stringify(now));
      if (!full()) return;
      if (before) on.filter(s => !before.includes(s.dataset.log)).forEach(s =>
        s.animate([{ transform: 'scaleY(0)' }, { transform: 'scaleY(2.4)' }, { transform: 'none' }], { duration: 700, delay: 250, fill: 'backwards', easing: 'ease-out' }));
      document.querySelectorAll('[data-grow]').forEach(b =>
        b.animate([{ width: 0 }, { width: b.style.width }], { duration: 600, easing: 'ease-out' }));
    },

    async toggle(name) {
      const tiles = [...this.$refs.tiles.querySelectorAll('.cat-head')], was = tiles.map(t => t.getBoundingClientRect());
      this.open = this.open === name ? '' : name;
      history.replaceState(null, '', this.open ? '#' + name : location.pathname);
      if (this.open) this.load(name);
      await this.$nextTick();
      if (!full()) return;
      const body = this.open && document.getElementById('cat-' + name);
      if (body) body.animate([{ opacity: 0, transform: 'translateY(-10px)' }, { opacity: 1, transform: 'none' }], { duration: 220, easing: 'ease-out' });
      // Tiles in the rows below make room: slide each from where it was.
      tiles.forEach((t, i) => {
        const r = t.getBoundingClientRect(), dx = was[i].left - r.left, dy = was[i].top - r.top;
        if (dx || dy) t.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: 'none' }], { duration: 260, easing: 'cubic-bezier(.3, .1, .2, 1)' });
      });
    },
    async load(name) {
      if (this.latest[name] && this.latest[name].length) return;
      const r = await window.neonApi(`/hud-api/category/${name}/`);
      this.failed = !r.ok;
      this.latest[name] = r.ok ? r.data.records : [];
    },
  }));
});
