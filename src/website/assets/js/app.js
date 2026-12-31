/* خانه کباب دُرین: رندر صفحه‌ها از فایل‌های data/*.json.
   معماری: محتوا در JSON (بعداً از CMS یا سیستم دُرین ساخته می‌شود)، ظاهر در CSS، منطق ساده در این فایل.
   price_rial: ریال، عدد صحیح. نمایش به تومان است (÷۱۰).
   عناصر مشترک (هدر، فوتر، شعب) با data-render پر می‌شوند تا هر صفحه بتواند چندبار از آن‌ها استفاده کند. */
(function () {
  'use strict';

  /* T-108: هاست فایل‌های data را چند روز در مرورگر نگه می‌دارد؛ پس نشانی آن‌ها نسخه دارد و همیشه از هاست پرسیده می‌شود.
     پنل مدیریت هنگام ساخت بسته‌ی سایت، این مقدار را با اثر انگشت خود داده‌ها عوض می‌کند. */
  var DATA_V = /*data-v*/'t108'/*end*/;
  /* T-108: همه‌ی کلمه‌هایی که این فایل روی صفحه می‌نویسد فقط همین‌جا هستند (JSON خالص) تا مالک بتواند از پنل مدیریت
     عوضشان کند. متن فارسی تازه را هیچ جای دیگر این فایل ننویسید؛ کلید تازه را این‌جا اضافه کنید. */
  var W = /*words*/{
    "daily": "همه‌روزه از ساعت",
    "call": "تماس برای سفارش",
    "gmaps": "گوگل‌مپ",
    "neshan": "نشان",
    "branch_page": "صفحه شعبه",
    "menu_prices": "قیمت‌ها به تومان",
    "menu_photos": "عکس غذاها",
    "toman": "تومان",
    "ask_price": "قیمت: تماس بگیرید",
    "insta_name": "اینستاگرام دُرین",
    "send": "ارسال پیام",
    "sending": "در حال ارسال…",
    "sent": "پیام شما ثبت شد. سپاسگزاریم.",
    "err_name": "نام حداکثر ۸۰ نویسه باشد.",
    "err_phone": "شماره تماس معتبر نیست. نمونه: ۰۹۱۲۱۲۳۴۵۶۷ یا ۰۲۱۶۶۵۱۸۴۰۹",
    "err_empty": "لطفاً پیام خود را بنویسید.",
    "err_short": "پیام کوتاه است؛ حداقل ۱۰ نویسه بنویسید.",
    "err_long": "پیام حداکثر ۲۰۰۰ نویسه باشد.",
    "fail": "ارسال انجام نشد",
    "fail_server": "خطای سرور",
    "fail_net": "اتصال برقرار نشد",
    "fail_again": "دوباره تلاش کنید. پیام شما در کادر باقی مانده است.",
    "fail_code": "کد"
  }/*end*/;

  var FA = new Intl.NumberFormat('fa-IR');
  var ICON_PIN = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s7-5.6 7-11a7 7 0 1 0-14 0c0 5.4 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/></svg>';
  var ICON_CLOCK = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>';
  var ICON_PHONE = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/></svg>';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function all(sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); }
  /* در پیش‌نمایشِ قابل ویرایشِ پنل مدیریت، سرور همین بخش‌ها را پر کرده است */
  function fill(name, html) { if (window.__DORIN_STATIC__) return; all('[data-render="' + name + '"]').forEach(function (el) { el.innerHTML = html; }); }

  function load(name) {
    var inline = window.__DORIN_DATA__ && window.__DORIN_DATA__[name];
    if (inline) return Promise.resolve(inline);
    return fetch('data/' + name + '.json?v=' + DATA_V, { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error('data/' + name + '.json');
      return r.json();
    });
  }

  /* در نسخه preview تک‌فایلی، تصاویر از window.__IMG__ می‌آیند؛ در سایت واقعی همان مسیر فایل است. */
  function imgSrc(p) { return (window.__IMG__ && window.__IMG__[p]) || p; }

  function toman(rial) { return FA.format(Math.round(rial / 10)); }
  function priceHtml(rial) {
    if (typeof rial !== 'number') return '<span class="price tbd">' + esc(W.ask_price) + '</span>';
    return '<span class="price">' + toman(rial) + '<small>' + esc(W.toman) + '</small></span>';
  }

  /* عکس واقعی، یا طرح شبکه‌ی دُرین وقتی عکس ندارد */
  function media(item, cls, shape) {
    if (item.image) {
      return '<div class="' + cls + ' ' + (shape || '') + '"><img class="media" src="' + esc(imgSrc(item.image)) + '" alt="' + esc(item.imageAlt || item.name) + '" loading="lazy" decoding="async"></div>';
    }
    return '<div class="' + cls + ' lat-tile ' + (shape || '') + '" aria-hidden="true"><i></i></div>';
  }

  function variantsHtml(item) {
    return '<ul class="prices">' + item.variants.map(function (v) {
      return '<li><span>' + esc(v.label) + '</span><b>' + toman(v.price_rial) + '<small>' + esc(W.toman) + '</small></b></li>';
    }).join('') + '</ul>';
  }

  function renderFeatured(menu) {
    var items = menu.items.filter(function (i) { return i.featured; }).slice(0, 3);
    fill('featured', items.map(function (i) {
      var last = i.variants[i.variants.length - 1];
      return '<article class="fcard">' + media(i, 'fmedia', 'arch') +
        '<div class="fbody"><h3>' + esc(i.name) + '</h3><p class="desc">' + esc(i.description) + '</p>' +
        '<span class="from">' + esc(last.label) + '</span>' + priceHtml(last.price_rial) + '</div></article>';
    }).join(''));
  }

  function renderPopular(menu) {
    var byId = {};
    menu.items.forEach(function (i) { byId[i.id] = i; });
    var list = menu.popular || [];
    if (!window.__DORIN_STATIC__) all('[data-render="popular"]').forEach(function (el) {
      /* T-022 home page: framed dishes in a 3D carousel (assets/js/home.js adds the motion) */
      el.innerHTML = el.getAttribute('data-layout') === 'carousel' ? list.map(function (p) {
        var it = byId[p.item]; if (!it) return '';
        var src = p.image || it.image;
        var pic = src ? '<img src="' + esc(imgSrc(src)) + '" alt="' + esc(p.imageAlt || p.name) + '" loading="lazy" decoding="async">' : '<i class="lat-tile" aria-hidden="true"></i>';
        return '<a class="hm-dish" href="menu.html"><div class="hm-frame"><div class="rf-rim"></div><div class="rf-in">' + pic + '</div></div><h3>' + esc(p.name) + '</h3><span class="hm-dglow"></span></a>';
      }).join('') : list.map(function (p, n) {
        var it = byId[p.item]; if (!it) return '';
        return '<article class="pcard' + (n < 3 ? ' pbig' : '') + '">' + media({ image: p.image || it.image, imageAlt: p.imageAlt, name: p.name }, 'pmedia', 'arch') + '<h3>' + esc(p.name) + '</h3></article>';
      }).join('');
    });
    try { document.dispatchEvent(new CustomEvent('dorin:popular')); } catch (e) {}
  }

  /* اسلایدشو صفحه اول: هر ۳ ثانیه یک عکس. با تنظیم «کاهش حرکت» دستگاه، ثابت می‌ماند. */
  function prefersLite() {
    var c = navigator.connection || {};
    return !!(c.saveData || /(^|-)2g$/.test(c.effectiveType || '') || window.__DORIN_PREVIEW__);
  }
  function reduced() { return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches; }
  function posterOf(v) {
    var p = v.getAttribute('poster');
    if (p && window.__IMG__ && window.__IMG__[p]) v.setAttribute('poster', window.__IMG__[p]);
  }
  function startVideo(v) {
    if (v.getAttribute('data-src')) { if (!v.getAttribute('src')) v.setAttribute('src', v.getAttribute('data-src')); }
    else {   /* T-079: کاشی‌های ویدیویی صفحه‌ی اول — <source data-src> فقط وقتی دیده شد بارگذاری می‌شود */
      var ss = v.querySelectorAll('source[data-src]');
      if (ss.length) { for (var i = 0; i < ss.length; i++) { ss[i].src = ss[i].getAttribute('data-src'); ss[i].removeAttribute('data-src'); } v.load(); }
    }
    var pr = v.play(); if (pr && pr.catch) pr.catch(function () {});
  }
  function initSlides() {
    all('[data-slides]').forEach(function (box) {
      var items = Array.prototype.slice.call(box.querySelectorAll('.slide'));
      var lite = prefersLite() || reduced();
      items.forEach(function (el) { if (el.tagName === 'VIDEO') posterOf(el); });
      if (lite) items = items.filter(function (el) { return el.tagName !== 'VIDEO'; });
      if (items.length < 2 || reduced()) return;
      var n = 0;
      (function tick() {
        var cur = items[n];
        setTimeout(function () {
          if (document.hidden || !box.offsetParent) return tick();
          cur.classList.remove('on');
          if (cur.tagName === 'VIDEO') cur.pause();
          n = (n + 1) % items.length;
          cur = items[n];
          cur.classList.add('on');
          if (cur.tagName === 'VIDEO') startVideo(cur);
          tick();
        }, cur.tagName === 'VIDEO' ? 7000 : 3000);
      })();
    });
  }
  /* ویدیوی صفحه‌ی درباره‌ما: فقط وقتی دیده شد بارگذاری و پخش می‌شود */
  function initLazyVideo() {
    all('video[data-lazyvideo]').forEach(function (v) {
      posterOf(v);
      if (prefersLite() || reduced() || !('IntersectionObserver' in window)) return;
      new IntersectionObserver(function (es) {
        es.forEach(function (e) {
          if (e.isIntersecting) startVideo(v); else v.pause();
        });
      }, { threshold: 0.35 }).observe(v);
    });
  }
  /* ظاهر شدن نرم بخش‌ها هنگام اسکرول (فقط وقتی JS کار کند؛ بدون JS همه چیز دیده می‌شود) */
  function initReveal() {
    if (reduced() || !('IntersectionObserver' in window)) return;
    var els = all('.h2, .raw-sec, .fcard, .pk, .br-card, .cover, .vid-fig, .mp-sec');
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
    }, { threshold: 0.12 });
    els.forEach(function (el) {
      var r = el.getBoundingClientRect();
      if (r.top < window.innerHeight * 0.9) return;
      el.classList.add('rv'); io.observe(el);
    });
  }

  /* فرم نظرات: POST به submit.php روی هاست (ذخیره در پوشه‌ی خصوصی + ایمیل). در پیش‌نمایش پیام نمایشی دارد. */
  function toLatinDigits(s) {
    return String(s).replace(/[\u06F0-\u06F9]/g, function (d) { return d.charCodeAt(0) - 0x06F0; })
      .replace(/[\u0660-\u0669]/g, function (d) { return d.charCodeAt(0) - 0x0660; });
  }
  function initReviewForm() {
    all('[data-review-form]').forEach(function (form) {
      var status = form.querySelector('.rform-status');
      var btn = form.querySelector('button[type="submit"]');
      var sending = false;
      function say(t, kind) { status.textContent = t; status.hidden = false; status.className = 'rform-status ' + (kind || ''); }
      function fieldErr(id, msg) {
        var input = form.querySelector('#' + id), err = form.querySelector('#' + id + '-e');
        if (!input || !err) return;
        err.textContent = msg || ''; err.hidden = !msg;
        if (msg) { input.setAttribute('aria-invalid', 'true'); input.setAttribute('aria-describedby', id + '-e'); }
        else { input.removeAttribute('aria-invalid'); input.removeAttribute('aria-describedby'); }
      }
      function validate() {
        var ok = true, first = null;
        var name = form.elements.name.value.trim();
        var phone = toLatinDigits(form.elements.phone.value).replace(/[\s\-()]/g, '');
        var msg = form.elements.message.value.trim();
        fieldErr('rf-name', name.length > 80 ? W.err_name : '');
        var pOk = !phone || /^(\+98|0098|0)?9\d{9}$/.test(phone) || /^0\d{10}$/.test(phone);
        fieldErr('rf-phone', pOk ? '' : W.err_phone);
        var mErr = !msg ? W.err_empty : msg.length < 10 ? W.err_short : msg.length > 2000 ? W.err_long : '';
        fieldErr('rf-msg', mErr);
        [['rf-name', name.length > 80], ['rf-phone', !pOk], ['rf-msg', !!mErr]].forEach(function (x) {
          if (x[1]) { ok = false; if (!first) first = form.querySelector('#' + x[0]); }
        });
        if (first) first.focus();
        return ok;
      }
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        if (sending) return;
        status.hidden = true;
        if (!validate()) return;
        if (form.elements['bot-field'] && form.elements['bot-field'].value) { form.reset(); say(W.sent, 'ok'); return; }
        if (window.__DORIN_PREVIEW__) { say('این نسخه پیش‌نمایش است و پیام ارسال نمی‌شود. در سایت نهایی، پیام فقط برای مدیر ارسال می‌شود.', 'info'); return; }
        sending = true; btn.disabled = true; btn.textContent = W.sending;
        var data = new FormData(form);
        data.set('phone', toLatinDigits(form.elements.phone.value).replace(/[\s\-()]/g, ''));
        var ctl = window.AbortController ? new AbortController() : null;
        var timer = setTimeout(function () { if (ctl) ctl.abort(); }, 15000);
        fetch(form.getAttribute('action') || 'submit.php', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams(data).toString(), signal: ctl ? ctl.signal : undefined })
          .then(function (r) {
            return r.text().then(function (t) {
              if (!r.ok) { var e = new Error('send'); e.code = r.status + ' ' + t.trim().slice(0, 90); throw e; }
              form.reset(); say(W.sent, 'ok');
            });
          })
          .catch(function (err) {
            var why = err && err.code ? W.fail_server : W.fail_net;
            say(W.fail + ' (' + why + '). ' + W.fail_again + (err && err.code ? ' [' + W.fail_code + ': ' + err.code + ']' : ''), 'err');
          })
          .then(function () { clearTimeout(timer); sending = false; btn.disabled = false; btn.textContent = W.send; });
      });
    });
  }

  /* منو به سبک منوی چاپی: هر بخش از menu.layout؛ قیمت‌ها از همان items (یک منبع واحد) */
  function renderMenu(menu) {
    var root = document.querySelector('[data-render="menu"]');
    if (!root || window.__DORIN_STATIC__) return;
    var byId = {};
    menu.items.forEach(function (i) { byId[i.id] = i; });
    root.innerHTML = menu.layout.map(function (sec) {
      var rows = sec.rows.map(function (r) {
        var it = byId[r.item]; if (!it) return '';
        var v = it.variants.filter(function (x) { return x.label === r.v; })[0] || it.variants[0];
        var desc = r.desc !== undefined ? r.desc : it.description;
        return '<li><span class="mn">' + esc(r.name || it.name) + (desc ? '<small>' + esc(desc) + '</small>' : '') + '</span><i class="dots" aria-hidden="true"></i><b class="mp">' + toman(v.price_rial) + '</b></li>';
      }).join('');
      return '<section class="mp-sec mp-' + esc(sec.id) + '" aria-labelledby="mp-' + esc(sec.id) + '"><h2 class="mp-title" id="mp-' + esc(sec.id) + '">' + esc(sec.title) + '</h2>' +
        '<p class="mp-sub">' + (sec.subtitle ? esc(sec.subtitle) + '؛ ' : '') + esc(W.menu_prices) + '</p>' +
        '<div class="mp-rule" aria-hidden="true"><i></i><b></b><i></i></div><ul class="mp-list">' + rows + '</ul></section>';
    }).join('');
    /* T-046: نوار پرش به بخش‌های منو (از همان menu.layout) + عکس غذاها */
    fill('menu-jump', menu.layout.map(function (sec) {
      return '<a href="#mp-' + esc(sec.id) + '">' + esc(sec.title) + '</a>';
    }).join('') + '<a href="#gal-h">' + esc(W.menu_photos) + '</a>');
    /* عکس غذاها فقط برای معرفی، بدون قیمت */
    fill('dish-gallery', menu.items.filter(function (i) { return i.image; }).map(function (i) {
      return '<figure class="dg"><div class="dg-media arch"><img class="media" src="' + esc(imgSrc(i.image)) + '" alt="' + esc(i.imageAlt || i.name) + '" loading="lazy" decoding="async"></div><figcaption>' + esc(i.caption || i.name) + '</figcaption></figure>';
    }).join(''));
  }

  /* مسیریابی: دو دکمه‌ی جدا با نشان هر برنامه، گوگل‌مپ (با مختصات) و نشان (لینک شعبه) */
  var LOGO_GMAPS = '<svg class="rlogo" width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path fill="#EA4335" d="M12 1.5a7.5 7.5 0 0 0-7.5 7.5c0 1.9.7 3.6 1.8 4.9L12 6.5z"/><path fill="#FBBC04" d="M4.5 9a7.5 7.5 0 0 0 1.8 4.9L12 6.5z"/><path fill="#4285F4" d="M12 1.5V6.5l5.7 7.4A7.5 7.5 0 0 0 19.5 9 7.5 7.5 0 0 0 12 1.5z"/><path fill="#34A853" d="M6.3 13.9 12 22.5l5.7-8.6L12 6.5z"/><circle cx="12" cy="9" r="2.7" fill="#fff"/></svg>';
  function logoNeshan() { return '<img class="rlogo" src="' + imgSrc('assets/img/logo-neshan.png') + '" width="28" height="28" alt="" aria-hidden="true">'; }
  function routeButtons(b) {
    var g = 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(b.lat + ',' + b.lng);
    return '<a class="btn btn-ghost btn-route" data-b="' + esc(b.id) + '" href="' + g + '" target="_blank" rel="noopener">' + LOGO_GMAPS + '<span>' + esc(W.gmaps) + '</span></a>' +
      (b.neshanUrl ? '<a class="btn btn-ghost btn-route" data-b="' + esc(b.id) + '" href="' + esc(b.neshanUrl) + '" target="_blank" rel="noopener">' + logoNeshan() + '<span>' + esc(W.neshan) + '</span></a>' : '');
  }

  var PHONE_BR = {};
  /* T-022: international tel: format (021… -> +9821…), the form phones and browsers handle best */
  function telNo(p) { p = String(p || '').replace(/[\s-]/g, ''); return /^0\d+$/.test(p) ? '+98' + p.slice(1) : p; }
  function renderBranches(data) {
    data.branches.forEach(function (b) { PHONE_BR[b.phone] = b.id; PHONE_BR[telNo(b.phone)] = b.id; });
    /* T-030 SEO: هر شعبه صفحه‌ی جدا دارد (shahrara.html، fatemi.html، shahin.html) */
    fill('branches', data.branches.map(function (b) {
      var page = esc(b.id) + '.html';
      return '<article class="br"><h3><a href="' + page + '">' + esc(b.name) + '</a></h3>' +
        '<div class="br-row">' + ICON_PIN + '<span>' + esc(b.address) + '</span></div>' +
        '<div class="br-row">' + ICON_CLOCK + '<span>' + esc(W.daily) + ' ' + esc(b.hours) + '</span></div>' +
        '<div class="br-row">' + ICON_PHONE + '<a class="tel" href="tel:' + esc(telNo(b.phone)) + '"><bdi dir="ltr">' + esc(b.phoneDisplay) + '</bdi></a></div>' +
        '<div class="br-actions"><a class="btn btn-primary" href="tel:' + esc(telNo(b.phone)) + '">' + esc(W.call) + '</a>' + routeButtons(b) + '<a class="btn btn-ghost br-page" href="' + page + '">' + esc(W.branch_page) + '</a></div></article>';
    }).join(''));
    fill('foot-branches', data.branches.map(function (b) {
      return '<li><span class="tn"><a href="' + esc(b.id) + '.html">' + esc(b.name) + '</a></span><a class="tel" href="tel:' + esc(telNo(b.phone)) + '"><bdi dir="ltr">' + esc(b.phoneDisplay) + '</bdi></a></li>';
    }).join(''));
  }

  function renderPacks(data) {
    var root = document.querySelector('[data-render="packs"]');
    if (!root || window.__DORIN_STATIC__) return;
    root.innerHTML = data.packs.map(function (p) {
      return '<article class="vp">' + media(p, 'vp-media', '') +
        '<div class="vp-body"><h3>' + esc(p.name) + '</h3>' +
        '<ul class="vp-list">' + p.contents.map(function (t) { return '<li>' + esc(t) + '</li>'; }).join('') + '</ul>' +
        '<div class="vp-price">' + priceHtml(p.price_rial) + '</div></div></article>';
    }).join('');
    fill('pack-common', data.common.map(function (t) { return '<li>' + esc(t) + '</li>'; }).join(''));
  }

  function renderSite(site) {
    fill('foot-social', site.instagram ? '<a class="ig" href="' + esc(site.instagramUrl) + '" target="_blank" rel="noopener" aria-label="' + esc(W.insta_name) + '"><svg width="56" height="56" viewBox="0 0 24 24" aria-hidden="true"><defs><radialGradient id="igg" cx="30%" cy="107%" r="140%"><stop offset="0" stop-color="#FFD76A"/><stop offset=".22" stop-color="#FD9A3C"/><stop offset=".45" stop-color="#F0383E"/><stop offset=".68" stop-color="#C32AA3"/><stop offset="1" stop-color="#5B4FE0"/></radialGradient></defs><rect width="24" height="24" rx="6.2" fill="url(#igg)"/><rect x="5" y="5" width="14" height="14" rx="4.2" fill="none" stroke="#fff" stroke-width="1.6"/><circle cx="12" cy="12" r="3.3" fill="none" stroke="#fff" stroke-width="1.6"/><circle cx="16.1" cy="7.9" r="1" fill="#fff"/></svg><bdi dir="ltr">' + esc(site.instagram) + '</bdi></a>' : '');
  }

  function initNav() {
    all('[data-nav-btn]').forEach(function (btn) {
      var nav = btn.closest('header').querySelector('[data-nav]');
      function set(open) {
        nav.classList.toggle('open', open);
        btn.setAttribute('aria-expanded', String(open));
      }
      btn.addEventListener('click', function () { set(!nav.classList.contains('open')); });
      nav.addEventListener('click', function (e) { if (e.target.closest('a')) set(false); });
      document.addEventListener('keydown', function (e) { if (e.key === 'Escape') set(false); });
    });
  }

  /* دکمه‌ی بازگشت: اگر از همین سایت آمده‌ایم، یک قدم به عقب در تاریخچه (همان نقطه‌ی قبلی صفحه) */
  function initBack() {
    var home = /(^|\/)(index\.html)?$/.test(location.pathname);
    all('a.mbar-back').forEach(function (a) { if (home) a.parentNode.removeChild(a); });
    if (window.__DORIN_PREVIEW__) return;
    all('a.back, a.mbar-back').forEach(function (a) {
      a.addEventListener('click', function (e) {
        var ref = document.referrer || '';
        if (history.length > 1 && ref && ref.indexOf(location.origin) === 0) { e.preventDefault(); history.back(); }
      });
    });
  }
  /* ذخیره‌ی جای اسکرول و برگرداندن آن بعد از رندر شدن محتوا (چون منو و ... با جاوااسکریپت پر می‌شوند) */
  var SY_KEY = 'dorin-sy:' + location.pathname;
  function saveScroll() { try { sessionStorage.setItem(SY_KEY, String(Math.round(window.scrollY))); } catch (e) {} }
  window.addEventListener('pagehide', saveScroll);
  document.addEventListener('visibilitychange', function () { if (document.hidden) saveScroll(); });
  function restoreScroll() {
    if (window.__DORIN_PREVIEW__) return;
    var nav = window.performance && performance.getEntriesByType && performance.getEntriesByType('navigation')[0];
    if (!nav || nav.type !== 'back_forward') return;
    var y = 0; try { y = parseInt(sessionStorage.getItem(SY_KEY), 10) || 0; } catch (e) {}
    if (!y) return;
    var n = 0;
    (function go() {
      window.scrollTo({ top: y, behavior: 'instant' });
      if (Math.abs(window.scrollY - y) > 4 && n++ < 12) setTimeout(go, 100);
    })();
  }
  try { if ('scrollRestoration' in history) history.scrollRestoration = 'manual'; } catch (e) {}

  /* شمارش ساده روی همین هاست (بدون سرویس بیرونی و بدون اطلاعات شخصی): بازدید، کلیک تماس/مسیریابی/اینستاگرام */
  function initTrack() {
    if (window.__DORIN_PREVIEW__ || !/(^|\.)khanekababdorin\.ir$/.test(location.hostname)) return;
    var src = '';
    try {
      var m = location.search.match(/[?&]src=([a-z0-9_-]{1,12})/i);
      if (m) sessionStorage.setItem('dorin-src', m[1].toLowerCase());
      src = sessionStorage.getItem('dorin-src') || '';
    } catch (e) {}
    function send(ev, b) {
      try {
        var d = 'e=' + ev + '&b=' + encodeURIComponent(b || '') + '&s=' + encodeURIComponent(src);
        if (navigator.sendBeacon) navigator.sendBeacon('track.php', new Blob([d], { type: 'application/x-www-form-urlencoded' }));
        else fetch('track.php', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: d, keepalive: true });
      } catch (e) {}
    }
    try { if (!sessionStorage.getItem('dorin-v')) { sessionStorage.setItem('dorin-v', '1'); send('visit', ''); } } catch (e) {}
    document.addEventListener('click', function (e) {
      var a = e.target && e.target.closest ? e.target.closest('a[href]') : null;
      if (!a) return;
      var h = a.getAttribute('href') || '';
      if (h.indexOf('tel:') === 0) send('tel', PHONE_BR[h.slice(4)] || '');
      else if (h.indexOf('google.com/maps') > -1) send('gmaps', a.getAttribute('data-b'));
      else if (h.indexOf('nshn.ir') > -1) send('neshan', a.getAttribute('data-b'));
      else if (h.indexOf('instagram.com') > -1) send('insta', '');
    });
  }

  /* T-046: ارتفاع واقعی هدر چسبان در --hdr-h (برای نوار پرش منو که زیر آن می‌چسبد) */
  function initHdrH() {
    var h = document.querySelector('.hdr');
    if (!h) return;
    function set() { document.documentElement.style.setProperty('--hdr-h', h.offsetHeight + 'px'); }
    set();
    if (window.ResizeObserver) new ResizeObserver(set).observe(h);
    else window.addEventListener('resize', set);
  }

  initHdrH();
  initNav();
  initBack();
  initTrack();
  initSlides();
  initLazyVideo();
  initReveal();
  initReviewForm();
  Promise.all([load('site'), load('menu'), load('branches'), load('packs')])
    .then(function (r) {
      renderSite(r[0]);
      renderFeatured(r[1]);
      renderPopular(r[1]);
      renderMenu(r[1]);
      renderBranches(r[2]);
      renderPacks(r[3]);
      restoreScroll();
    })
    .catch(function (err) {
      var n = document.querySelector('[data-render="menu-note"]');
      if (n) n.textContent = 'خواندن اطلاعات سایت ممکن نشد (' + err.message + '). صفحه را از یک سرور محلی یا نسخه preview باز کنید.';
    });
})();
