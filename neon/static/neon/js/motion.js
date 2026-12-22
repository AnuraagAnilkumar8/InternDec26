/* Motion that shows what just happened, using the browser's own animation engine.
     countUp()      a number read from the database fills up
     stepIn()       the form moved to another step, from the side you went
     shakeErrors()  a save was blocked: points at the exact fields to fix
     fillXp()       the level bar grows after you earn points
   Effects setting: Full = all of it. Reduced = short fades only. Off = nothing moves. */
(function () {
  'use strict';
  const root = document.documentElement;
  const level = () => root.classList.contains('fx-off') ? 'off' : root.classList.contains('fx-calm') ? 'calm' : 'full';

  function countUp(el) {
    const target = Number(el.dataset.count);
    if (level() !== 'full' || !(target > 0)) return;
    const start = performance.now(), ms = 500;
    (function frame(now) {
      const p = Math.min(1, Math.max(0, (now - start) / ms));
      el.textContent = String(Math.round(target * (1 - Math.pow(1 - p, 3))));
      if (p < 1) requestAnimationFrame(frame);
    })(start);
  }
  function stepIn(el, dir) {
    if (!el || level() === 'off') return;
    const from = level() === 'full' ? { opacity: 0, transform: `translateX(${24 * dir}px)` } : { opacity: 0 };
    el.animate([from, { opacity: 1, transform: 'none' }], { duration: 220, easing: 'ease-out' });
  }
  function shakeErrors(scope) {
    if (!scope || level() !== 'full') return;
    scope.querySelectorAll('.field-card.f-err').forEach(el =>
      el.animate([0, -5, 4, -2, 0].map(x => ({ transform: `translateX(${x}px)` })), { duration: 300 }));
  }
  function fillXp(from) {
    const fill = document.querySelector('.xp-fill');
    if (fill && level() !== 'off') fill.animate([{ width: from + '%' }, { width: fill.style.width }], { duration: 700, easing: 'ease-out' });
  }
  window.neonMotion = { level, stepIn, shakeErrors, fillXp };
  document.querySelectorAll('main [data-count]').forEach(countUp);
})();
