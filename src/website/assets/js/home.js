/* خانه کباب دُرین — جلوه‌های صفحهٔ اول (T-022، طرح v4).
   - چرخ‌فلک سه‌بعدی «پرطرفدارها» (فهرست را app.js از data/menu.json می‌سازد؛ این فایل فقط حرکت را اضافه می‌کند)
   - جابه‌جایی آرام عکس‌های بالای صفحه با موس (فقط دسکتاپ)
   - توقف جرقه‌ها و برق شعار وقتی بالای صفحه دیده نمی‌شود
   همه با «کاهش حرکت» دستگاه خاموش می‌شوند. */
(function () {
  'use strict';
  var RM = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var FINE = window.matchMedia && matchMedia('(hover: hover) and (pointer: fine)').matches;
  var t = document.querySelector('[data-track]');
  var hero = document.querySelector('[data-hero]');

  if (t) {
    var q = false;
    var dishes = function () { return Array.prototype.slice.call(t.querySelectorAll('.hm-dish')); };
    var flow = function () {
      q = false;
      if (RM) return;
      var r = t.getBoundingClientRect(), cx = r.left + r.width / 2;
      dishes().forEach(function (d) {
        var b = d.getBoundingClientRect(), o = (b.left + b.width / 2 - cx) / b.width;
        o = Math.max(-2, Math.min(2, o));
        var a = Math.abs(o);
        d.style.setProperty('--ry', (-o * 26) + 'deg');
        d.style.setProperty('--tz', (-a * 80) + 'px');
        d.style.setProperty('--op', 1 - a * 0.25);
        d.style.setProperty('--gl', Math.max(0, 1 - a * 1.5));
      });
    };
    var centre = function () {
      var ds = dishes(), m = ds[Math.min(2, ds.length - 1)];
      if (m) t.scrollLeft = m.offsetLeft - (t.clientWidth - m.offsetWidth) / 2;
      flow();
    };
    /* arrows (also with reduced motion). RTL: "next" moves toward the left */
    document.querySelectorAll('[data-step]').forEach(function (b) {
      b.addEventListener('click', function () {
        var d = t.querySelector('.hm-dish'); if (!d) return;
        t.scrollBy({ left: -(+b.getAttribute('data-step')) * (d.offsetWidth + 20), behavior: RM ? 'auto' : 'smooth' });
      });
    });
    t.addEventListener('scroll', function () { if (!q) { q = true; requestAnimationFrame(flow); } }, { passive: true });
    window.addEventListener('resize', flow);
    document.addEventListener('dorin:popular', function () { requestAnimationFrame(centre); });
    requestAnimationFrame(centre);
  }

  if (!hero || RM) return;
  if (FINE) {
    var p = hero.querySelector('.hm-photo');
    hero.addEventListener('pointermove', function (e) {
      p.style.setProperty('--px', ((e.clientX / innerWidth - 0.5) * -14) + 'px');
      p.style.setProperty('--py', ((e.clientY / innerHeight - 0.5) * -8) + 'px');
    });
  }
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(function (e) { hero.classList.toggle('off', !e[0].isIntersecting); }).observe(hero);
  }
})();
