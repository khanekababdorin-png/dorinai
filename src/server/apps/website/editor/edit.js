/* T-108 — «ویرایش روی خود سایت» (owner only). Served ONLY by the owner's edit routes; never part of the exported site.
   On the edit view of the draft: tap a text or a photo -> a simple box -> saved in the draft -> the page shows it at once.
   On the list pages of the app: every [data-field] button opens the same box. The server checks every value again. */
(function () {
  'use strict';
  var meta = document.querySelector('meta[name="dorin-edit"]');
  if (!meta) return;
  var BASE = meta.getAttribute('data-base'), CSRF = meta.getAttribute('data-csrf'), PAGE = meta.getAttribute('data-page') || '';
  var ON_SITE = !!PAGE, FA = new Intl.NumberFormat('fa-IR'), MAX = 1600;

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function btn(text, cls, fn) { var b = el('button', 'ed-btn ' + (cls || ''), text); b.type = 'button'; b.addEventListener('click', fn); return b; }
  function digits(s) {
    return String(s).replace(/[۰-۹]/g, function (d) { return d.charCodeAt(0) - 0x06F0; }).replace(/[٠-٩]/g, function (d) { return d.charCodeAt(0) - 0x0660; });
  }
  function remember(k, v) { try { sessionStorage.setItem('dorin-ed-' + k, v); } catch (e) {} }
  function recall(k) { try { var v = sessionStorage.getItem('dorin-ed-' + k); sessionStorage.removeItem('dorin-ed-' + k); return v; } catch (e) { return null; } }

  function send(url, data) {
    return fetch(BASE + url, { method: data ? 'POST' : 'GET', body: data, headers: data ? { 'X-CSRFToken': CSRF } : {}, credentials: 'same-origin' })
      .then(function (r) {
        if (!/json/.test(r.headers.get('Content-Type') || '')) throw new Error(r.status === 200 || r.status === 403 ? 'دوباره وارد برنامه شوید و صفحه را تازه کنید.' : 'سرور پاسخ نداد. دوباره تلاش کنید.');
        return r.json();
      }, function () { throw new Error('اینترنت وصل نیست. دوباره تلاش کنید.'); })
      .then(function (d) { if (!d.ok) throw new Error(d.error); return d; });
  }
  function form(o) { var f = new FormData(); Object.keys(o).forEach(function (k) { f.append(k, o[k]); }); return f; }

  /* ---------- the box */
  var back = null;
  function close() { if (back) { back.remove(); back = null; } }
  function box() {
    close();
    back = el('div', 'ed-back'); back.setAttribute('role', 'dialog'); back.setAttribute('aria-modal', 'true');
    back.addEventListener('click', function (e) { if (e.target === back) close(); });
    var b = el('div', 'ed-box'); back.appendChild(b); document.body.appendChild(back);
    return b;
  }
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') close(); });

  function saved(d) {
    remember('toast', d.warning ? 'w' + d.warning : 'gذخیره شد. هنوز روی سایت نیست؛ برای رفتن روی سایت «انتشار» را بزنید.');
    remember('y', String(Math.round(window.scrollY)));
    location.reload();
  }

  function open(key, place) {
    send('field/?key=' + encodeURIComponent(key)).then(function (d) { show(d.field, place); }, function (e) { toast(e.message, true); });
  }

  function show(f, place) {
    var b = box(), err = el('p', 'ed-err'); err.hidden = true; err.setAttribute('role', 'alert');
    function fail(e) { err.textContent = e.message; err.hidden = false; err.scrollIntoView({ block: 'nearest' }); }
    b.appendChild(el('h2', '', f.label));
    b.appendChild(el('p', 'ed-where', f.where));
    if (f.everywhere) b.appendChild(el('p', 'ed-help', 'این نوشته هرجای سایت که باشد با هم عوض می‌شود.'));
    var go = btn(f.kind === 'photo' ? 'همین عکس را بگذار' : 'ذخیره', 'ed-btn--go', function () {});
    if (f.kind === 'photo') photo(f, place, b, go, fail); else text(f, b, go, fail);
    b.appendChild(err);
    var row = el('div', 'ed-row');
    row.appendChild(go);
    row.appendChild(btn('بستن', '', close));
    b.appendChild(row);
    if (f.changed) {
      if (f.kind !== 'photo') b.appendChild(el('div', 'ed-orig', (f.kind === 'text' ? 'متن اصلی: ' : 'اصلی: ') + (f.original || 'خالی')));
      var r = el('div', 'ed-row');
      r.appendChild(btn(f.kind === 'photo' ? 'برگرداندن عکس اصلی' : f.kind === 'text' ? 'برگرداندن متن اصلی' : 'برگرداندن مقدار اصلی', '', function () {
        this.disabled = true; send('save/', form({ key: f.key, revert: '1' })).then(saved, fail);
      }));
      b.appendChild(r);
    }
    if (f.related.length) {
      var rel = el('div', 'ed-rel'); rel.appendChild(el('b', '', 'چیزهای دیگر همین‌جا'));
      f.related.forEach(function (x) {
        var c = el('button', '', x.label + ': ' + x.shown); c.type = 'button';
        c.addEventListener('click', function () { open(x.key, place); }); rel.appendChild(c);
      });
      b.appendChild(rel);
    }
  }

  function text(f, b, go, fail) {
    var input;
    if (f.kind === 'choice') {
      input = el('select');
      f.options.forEach(function (o) { var x = el('option', '', o[1]); x.value = o[0]; x.selected = o[0] === f.value; input.appendChild(x); });
    } else if (f.kind === 'price' || f.kind === 'phone' || f.kind === 'url' || f.kind === 'geo') {
      input = el('input'); input.type = 'text'; input.dir = 'ltr'; input.value = f.value;
      input.inputMode = f.kind === 'price' ? 'numeric' : f.kind === 'phone' ? 'tel' : 'text';
    } else {
      input = el('textarea'); input.value = f.value;
      input.rows = Math.max(f.rows, Math.min(9, Math.ceil(f.value.length / 34) + (f.value.match(/\n/g) || []).length));
    }
    input.setAttribute('aria-label', f.label);
    if (f.help) b.appendChild(el('p', 'ed-help', f.help));
    b.appendChild(input);
    var note = el('p', 'ed-note'); note.hidden = true; b.appendChild(note);
    function look() {
      var t = '';
      if (f.kind === 'price') { var n = digits(input.value).replace(/\D/g, ''); t = n ? 'روی سایت: ' + FA.format(Math.round(+n / 10)) + ' تومان' : ''; }
      else if (f.kind === 'text' && f.base && input.value.length > f.base * 1.6 && input.value.length > f.base + 12) t = 'این متن خیلی بلندتر از متن اصلی است. پس از ذخیره ببینید خوب جا شده باشد.';
      note.textContent = t; note.hidden = !t;
    }
    input.addEventListener('input', look); look();
    go.addEventListener('click', function () {
      go.disabled = true;
      send('save/', form({ key: f.key, value: input.value })).then(saved, function (e) { go.disabled = false; fail(e); });
    });
    setTimeout(function () { input.focus({ preventScroll: true }); }, 50);
  }

  /* ---------- photos: choose -> made small in the browser -> seen in the shape of its place -> uploaded and set */
  function toBlob(canvas, type) { return new Promise(function (ok) { canvas.toBlob(ok, type, 0.85); }); }
  function shrink(file, jpeg) {
    var url = URL.createObjectURL(file);
    return new Promise(function (ok, no) {        /* <img> turns a phone photo the right way up (EXIF) in every browser */
      var im = new Image(); im.onload = function () { ok(im); }; im.onerror = function () { no(new Error('این فایل عکس نیست یا باز نمی‌شود. عکس jpg، png یا webp انتخاب کنید.')); }; im.src = url;
    }).then(function (im) {
      var k = Math.min(1, MAX / Math.max(im.naturalWidth, im.naturalHeight)), c = el('canvas');
      c.width = Math.max(1, Math.round(im.naturalWidth * k)); c.height = Math.max(1, Math.round(im.naturalHeight * k));
      var g = c.getContext('2d');
      if (jpeg) { g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); }
      g.drawImage(im, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      if (jpeg) return toBlob(c, 'image/jpeg').then(function (j) { return { blob: j, name: 'photo.jpg' }; });
      return toBlob(c, 'image/webp').then(function (w) {
        if (w && w.type === 'image/webp') return { blob: w, name: 'photo.webp' };
        if (file.type === 'image/png') return toBlob(c, 'image/png').then(function (p) { return { blob: p, name: 'photo.png' }; });   /* keeps a clear background */
        return toBlob(c, 'image/jpeg').then(function (j) { return { blob: j, name: 'photo.jpg' }; });
      });
    });
  }
  function photo(f, place, b, go, fail) {
    var crop = el('div', 'ed-crop' + (f.fit === 'contain' ? ' ed-crop--dark' : '')), im = el('img'), css = null, picked = null, chosen = null;
    im.alt = '';
    crop.style.aspectRatio = f.ratio;
    im.style.objectFit = f.fit;
    if (place && place.offsetWidth && place.offsetHeight && f.fit !== 'contain') {
      crop.style.aspectRatio = place.offsetWidth + '/' + place.offsetHeight;
      css = getComputedStyle(place); im.style.objectPosition = css.objectPosition;
    }
    if (f.url) { im.src = f.url; crop.appendChild(im); } else crop.appendChild(el('p', 'ed-help', 'هنوز عکسی ندارد'));
    b.appendChild(crop);
    b.appendChild(el('p', 'ed-help', f.fit === 'contain' ? 'عکس کامل دیده می‌شود.' : 'در سایت همین اندازه از عکس دیده می‌شود.'));
    if (f.help) b.appendChild(el('p', 'ed-help', f.help));
    var input = el('input', 'ed-file'); input.type = 'file'; input.accept = 'image/jpeg,image/png,image/webp,image/*'; input.id = 'ed-file';
    var row = el('div', 'ed-row'), label = el('label', 'ed-btn', 'انتخاب عکس از گوشی یا کامپیوتر'); label.htmlFor = 'ed-file';
    row.appendChild(input); row.appendChild(label); b.appendChild(row);
    go.disabled = true;
    function look(src) { im.src = src; if (!im.parentNode) { crop.textContent = ''; crop.appendChild(im); } go.disabled = false; }
    input.addEventListener('change', function () {
      if (!input.files[0]) return;
      label.textContent = 'در حال آماده کردن…';
      shrink(input.files[0], f.jpeg).then(function (x) { picked = x; chosen = null; look(URL.createObjectURL(x.blob)); label.textContent = 'عکس دیگر'; },
        function (e) { label.textContent = 'انتخاب عکس'; fail(e); });
    });
    if (f.library.length) {
      var d = el('details'); d.appendChild(el('summary', '', 'از عکس‌های قبلی'));
      var lib = el('div', 'ed-lib');
      f.library.forEach(function (x) {
        var c = el('button'), i = el('img'); c.type = 'button'; c.setAttribute('aria-label', x.title); i.src = x.url; i.alt = ''; i.loading = 'lazy'; c.appendChild(i);
        c.addEventListener('click', function () { chosen = x.path; picked = null; look(x.url); crop.scrollIntoView({ block: 'nearest' }); }); lib.appendChild(c);
      });
      d.appendChild(lib); b.appendChild(d);
    }
    go.addEventListener('click', function () {
      go.disabled = true; var data = form({ key: f.key });
      if (picked) data.append('file', picked.blob, picked.name); else data.append('value', chosen || '');
      send(picked ? 'upload/' : 'save/', data).then(saved, function (e) { go.disabled = false; fail(e); });
    });
  }

  function toast(t, warn) {
    var old = document.querySelector('.ed-toast'); if (old) old.remove();
    var n = el('div', 'ed-toast' + (warn ? ' ed-toast--warn' : ''), t); n.setAttribute('role', 'status'); document.body.appendChild(n);
    setTimeout(function () { n.remove(); }, 7000);
  }

  /* ---------- on the site: what lies under the finger */
  var ATTRS = '[data-edit],[data-edit-placeholder],[data-photo]';
  function keysOf(e) {
    return [e.getAttribute('data-edit'), e.getAttribute('data-edit-placeholder'), e.getAttribute('data-photo')].filter(Boolean);
  }
  function under(x, y) {
    var out = [], seen = {};
    function add(e) { keysOf(e).forEach(function (k) { if (!seen[k]) { seen[k] = 1; out.push({ key: k, place: e, photo: e.getAttribute('data-photo') === k }); } }); }
    document.elementsFromPoint(x, y).forEach(function (e) {
      if (e.tagName === 'SELECT') Array.prototype.forEach.call(e.options, add);
      for (var n = e; n && n !== document.body; n = n.parentElement) if (n.matches(ATTRS)) add(n);
    });
    if (!out.length) {        /* the empty part of a menu row or a card: what stands in it */
      var near = document.elementsFromPoint(x, y).filter(function (e) { var n = e.querySelectorAll(ATTRS).length; return n > 0 && n < 9; })[0];
      if (near) near.querySelectorAll(ATTRS).forEach(add);
    }
    return out.sort(function (a, b) { return a.photo - b.photo; });
  }
  function choose(list) {
    var b = box(); b.appendChild(el('h2', '', 'کدام را عوض می‌کنید؟'));
    var rel = el('div', 'ed-rel'); b.appendChild(rel);
    list.forEach(function (x) {
      var t = x.photo ? (x.place.tagName === 'SECTION' ? 'عکس پشت عنوان' : 'عکس') : 'نوشته: ' + (x.place.getAttribute('placeholder') || x.place.textContent).trim().slice(0, 60);
      var c = el('button', '', t); c.type = 'button'; c.addEventListener('click', function () { open(x.key, x.place); }); rel.appendChild(c);
    });
    var row = el('div', 'ed-row'); row.appendChild(btn('بستن', '', close)); b.appendChild(row);
  }
  function site() {
    document.body.classList.add('ed-on');
    var bar = el('div', 'ed-bar'), home = el('a', '', 'بازگشت'); home.href = BASE; bar.appendChild(home);
    var pages = el('select'); pages.setAttribute('aria-label', 'صفحه‌ی سایت');
    JSON.parse(meta.getAttribute('data-pages')).forEach(function (p) { var o = el('option', '', p[1]); o.value = p[0]; o.selected = p[0] === PAGE; pages.appendChild(o); });
    pages.addEventListener('change', function () { location.href = BASE + 'edit/' + pages.value + '.html'; });
    bar.appendChild(pages);
    var g = el('button', '', 'متن گوگل'); g.type = 'button'; g.addEventListener('click', function () { open('head.' + PAGE + '.title'); }); bar.appendChild(g);
    var pub = el('a', 'ed-bar__pub', 'انتشار'); pub.href = BASE + 'publish/'; bar.appendChild(pub);
    document.body.appendChild(bar);
    ['mousedown', 'touchstart'].forEach(function (n) {
      document.addEventListener(n, function (e) { if (e.target.tagName === 'SELECT' && !e.target.closest('.ed-bar,.ed-back')) e.preventDefault(); }, { capture: true, passive: false });
    });
    document.addEventListener('submit', function (e) { e.preventDefault(); e.stopPropagation(); }, true);
    document.addEventListener('click', function (e) {
      if (e.target.closest('.ed-bar,.ed-back,.ed-toast,[data-nav-btn],[data-step]')) return;
      e.preventDefault(); e.stopPropagation();
      var list = under(e.clientX, e.clientY);
      if (list.length === 1) open(list[0].key, list[0].place);
      else if (list.length) choose(list);
      else { var a = e.target.closest('a[href]'); if (a && /^[\w-]+\.html/.test(a.getAttribute('href'))) location.href = a.href; }
    }, true);
    if (location.hash.indexOf('#field=') === 0) {
      var k = decodeURIComponent(location.hash.slice(7)); history.replaceState(null, '', location.pathname);
      open(k, document.querySelector('[data-photo="' + CSS.escape(k) + '"]'));
    }
  }

  /* ---------- on the list pages of the app */
  function lists() {
    document.addEventListener('click', function (e) { var b = e.target.closest('[data-field]'); if (b) { e.preventDefault(); open(b.getAttribute('data-field')); } });
    var q = document.querySelector('[data-field-search]');
    if (!q) return;
    var norm = function (s) { return s.replace(/ي/g, 'ی').replace(/ك/g, 'ک').replace(/[\u200c\s]+/g, ' ').toLowerCase(); };
    var rows = Array.prototype.map.call(document.querySelectorAll('[data-field-row]'), function (r) { return [r, norm(r.textContent)]; });
    function filter() {
      var t = norm(q.value).trim(), n = 0; remember('q', q.value);
      rows.forEach(function (r) { r[0].hidden = !!t && r[1].indexOf(t) < 0; if (!r[0].hidden) n++; });
      document.querySelectorAll('[data-field-group]').forEach(function (g) {
        var any = !!g.querySelector('[data-field-row]:not([hidden])'); g.hidden = !any; if (g.tagName === 'DETAILS' && t) g.open = any;
      });
      var none = document.querySelector('[data-field-none]'); if (none) none.hidden = n > 0;
    }
    q.addEventListener('input', filter);
    var was = recall('q'); if (was) { q.value = was; filter(); }
  }

  function start() {
    if (ON_SITE) site(); else lists();
    var t = recall('toast'), y = recall('y');
    if (t) toast(t.slice(1), t[0] === 'w');
    if (y) { var n = 0; (function go() { window.scrollTo({ top: +y, behavior: 'instant' }); if (Math.abs(window.scrollY - y) > 4 && n++ < 15) setTimeout(go, 100); })(); }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
