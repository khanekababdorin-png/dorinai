/* خانه کباب دُرین — جلوه‌های تعاملی لایه‌ی بازطراحی (ظریف، سبک، بدون کتابخانه‌ی بیرونی).
   - نوار پیشرفت اسکرول و جمع‌شدن سربرگ
   - ظاهر شدن پلکانی کارت‌ها هنگام اسکرول
   - حرکت آرام (پارالاکس) قاب عکس صفحه‌ی اول
   همه با «کاهش حرکت» دستگاه و در حالت صرفه‌جویی داده خاموش می‌شوند. */
(function () {
  'use strict';
  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var conn = navigator.connection || {};
  var lite = !!(conn.saveData || /(^|-)2g$/.test(conn.effectiveType || ''));

  // ---- سربرگ و نوار پیشرفت
  var hdr = document.querySelector('.hdr');
  var bar = null;
  if (!reduced) {
    bar = document.createElement('div');
    bar.className = 'scroll-progress';
    bar.setAttribute('aria-hidden', 'true');
    document.body.appendChild(bar);
  }
  var ticking = false;
  function onScroll() {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(function () {
      var y = window.scrollY || 0;
      if (hdr) hdr.classList.toggle('is-scrolled', y > 24);
      if (bar) {
        var h = document.documentElement.scrollHeight - window.innerHeight;
        bar.style.transform = 'scaleX(' + (h > 0 ? Math.min(1, y / h) : 0) + ')';
      }
      parallax(y);
      ticking = false;
    });
  }

  // ---- پارالاکس آرام قاب عکس صفحه‌ی اول (فقط دسکتاپ)
  var art = document.querySelector('.hero-art');   // parent of .art, so the existing hover tilt still works
  var desktop = window.matchMedia && window.matchMedia('(min-width: 900px) and (hover: hover)').matches;
  function parallax(y) {
    if (!art || reduced || lite || !desktop) return;
    if (y > window.innerHeight) return;
    art.style.transform = 'translate3d(0,' + (y * 0.06).toFixed(1) + 'px,0)';
  }
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  // ---- ظاهر شدن پلکانی (کارت‌هایی که app.js بعداً می‌سازد هم پوشش داده می‌شوند)
  if (reduced || !('IntersectionObserver' in window)) return;
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (!e.isIntersecting) return;
      e.target.classList.add('is-in');
      io.unobserve(e.target);
    });
  }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
  var SEL = '.pcard, .dg, .vp, .br, .mp-list li, .steps li, .value, .strip li';
  function watch(root) {
    var groups = {};
    (root || document).querySelectorAll(SEL).forEach(function (el) {
      if (el.dataset.rv) return;
      el.dataset.rv = '1';
      var r = el.getBoundingClientRect();
      if (r.top < window.innerHeight * 0.92) return;          // already on screen: no hidden flash
      var key = el.parentNode ? (el.parentNode.className || 'p') : 'p';
      var i = groups[key] = (groups[key] || 0) + 1;
      el.style.transitionDelay = Math.min(i - 1, 6) * 70 + 'ms';
      el.classList.add('js-reveal');
      io.observe(el);
    });
  }
  watch();
  // app.js fills menus, packs and branches after loading data: watch new cards too.
  if ('MutationObserver' in window) {
    new MutationObserver(function (muts) {
      for (var k = 0; k < muts.length; k++) if (muts[k].addedNodes.length) { watch(); break; }
    }).observe(document.querySelector('main') || document.body, { childList: true, subtree: true });
  }
})();
