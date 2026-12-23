/* پوستهٔ شب یلدا ۱۴۰۵ — خانه کباب دُرین (نسخهٔ نهایی پیشنهادی: تصویر یلدای مالک + آسمان A + ریسهٔ B + تبریک گوشه)
   - پوسته بسته نمی‌شود؛ تبریک (نامهٔ کرم‌رنگ در گوشه) بسته می‌شود و برای همان مرورگر دوباره نمی‌آید.
   - بعد از پایان ۱۴۰۵/۱۰/۰۲ (2026-12-23) ساعت ۲۴:۰۰ تهران، پوسته و تبریک هر دو خودبه‌خود ناپدید می‌شوند
     (اگر صفحه همان لحظه باز باشد، یک‌بار تازه می‌شود).
   - تصویرها: assets/img/yalda-wide.webp|jpg (کامپیوتر و تبلت) و yalda-mobile.webp|jpg (گوشی ≤ 899px).
     هر دستگاه فقط یکی را دانلود می‌کند، و فقط تا پایان یلدا.
   - آزمایش تبریک دوباره: آدرس صفحه + #yalda
   - حذف کامل: این فایل، چهار تصویر yalda-* و خط <script src="assets/js/yalda.js"> در صفحه‌ها.
   - انیمیشن‌ها فقط transform/opacity؛ با «کاهش حرکت» در سیستم، همه خاموش می‌شوند.
   - خاموش (T-082، مالک، 1405/10/02 (2026-12-23)): خط <script> از همهٔ صفحه‌ها برداشته شد و ON = false.
     برای یلدای سال بعد: ON = true، تاریخ END را عوض کنید، و این خط را پیش از home.js / پس از app.js
     به هر ۱۲ صفحه برگردانید (با نسخهٔ تازه، مثلاً ?v=1406):
     <script src="assets/js/yalda.js?v=1406" defer></script> */
(function () {
  'use strict';
  var ON = false;   // T-082: switched off; a browser that still has an old page cached gets nothing from here
  var END = Date.UTC(2026, 11, 23, 20, 30, 0);   // 2026-12-24 00:00 Asia/Tehran (UTC+3:30)
  if (!ON || Date.now() >= END) return;
  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var doc = document.documentElement;

  function uri(svg) { return 'url("data:image/svg+xml,' + encodeURIComponent(svg) + '")'; }
  function img(name) {   // WebP with JPEG fallback (two declarations: old browsers keep the first)
    return ['url("assets/img/' + name + '.jpg")',
      'image-set(url("assets/img/' + name + '.webp") type("image/webp"),url("assets/img/' + name + '.jpg") type("image/jpeg"))'];
  }
  var W = img('yalda-wide'), M = img('yalda-mobile');
  var SEED = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 12"><path d="M5 .6C8.2 2.4 9.4 5.6 9 8.2 8.6 10.4 6.9 11.4 5 11.4S1.4 10.4 1 8.2C.6 5.6 1.8 2.4 5 .6z" fill="#C8243C"/><ellipse cx="3.7" cy="4.6" rx="1.1" ry="1.7" fill="#FF9AA8" opacity=".8"/></svg>';
  var GARLAND = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 34">' +
    '<defs><radialGradient id="p" cx="38%" cy="35%" r="70%"><stop offset="0" stop-color="#D23352"/><stop offset=".6" stop-color="#9A1A36"/><stop offset="1" stop-color="#5A0C22"/></radialGradient></defs>' +
    '<path d="M0 1Q40 15 80 1T160 1" fill="none" stroke="#D8B16F" stroke-width="1.1" stroke-opacity=".85"/>' +
    '<path d="M40 8v5" stroke="#D8B16F" stroke-width=".9"/><path d="M37.3 15h5.4l-.8-2.6h-3.8z" fill="#7A1230" stroke="#D8B16F" stroke-width=".5"/>' +
    '<circle cx="40" cy="23" r="8" fill="url(#p)" stroke="#D8B16F" stroke-width=".7"/><ellipse cx="37.4" cy="20" rx="2.2" ry="1.2" fill="#fff" opacity=".25" transform="rotate(-30 37.4 20)"/>' +
    '<path d="M120 8v4" stroke="#D8B16F" stroke-width=".9"/>' +
    '<path d="M110 13h20a10 10 0 0 1-20 0z" transform="rotate(180 120 18)" fill="#2F5D3A" stroke="#D8B16F" stroke-width=".6"/>' +
    '<path d="M111.6 13h16.8a8.4 8.4 0 0 1-16.8 0z" transform="rotate(180 120 18)" fill="#EFE6CF"/>' +
    '<path d="M113 13h14a7 7 0 0 1-14 0z" transform="rotate(180 120 18)" fill="#C8243C"/>' +
    '<g fill="#2A0A10"><ellipse cx="117" cy="18.5" rx=".8" ry="1.3"/><ellipse cx="120" cy="17" rx=".8" ry="1.3"/><ellipse cx="123" cy="18.5" rx=".8" ry="1.3"/></g>' +
    '<g fill="#F2D899"><circle cx="12" cy="4.2" r="1.1"/><circle cx="68" cy="4.2" r="1.1"/><circle cx="92" cy="4.2" r="1.1"/><circle cx="148" cy="4.2" r="1.1"/></g></svg>';

  function stars(n, box) {
    var s = '', i;
    for (i = 0; i < n; i++) {
      s += '<i style="left:' + (box[0] + Math.random() * (box[1] - box[0])).toFixed(1) + '%;top:' + (box[2] + Math.random() * (box[3] - box[2])).toFixed(1) +
        '%;--s:' + (0.6 + Math.random() * 0.8).toFixed(2) + ';--dl:' + (Math.random() * 4).toFixed(2) + 's"></i>';
    }
    return '<div class="yt-stars">' + s + '</div>';
  }
  function seeds(n) {
    if (reduced) return '';
    var s = '', i;
    for (i = 0; i < n; i++) {
      s += '<i style="--x:' + Math.round(4 + Math.random() * 92) + '%;--d:' + (10 + Math.random() * 6).toFixed(1) + 's;--dl:' + (-Math.random() * 14).toFixed(1) +
        's;--dx:' + Math.round(Math.random() * 60 - 30) + 'px;--r:' + Math.round(Math.random() * 400 - 200) + 'deg"></i>';
    }
    return '<div class="yt-seeds">' + s + '</div>';
  }

  var css =
'.yalda{--yt-night:rgba(26,2,9,1);--yt-g-hi:#F2D899}' +
/* B: garland hanging from the header, folds away once the page scrolls */
'.yt-garland{position:absolute;top:100%;inset-inline:0;height:30px;pointer-events:none;background:' + uri(GARLAND) + ' center top/150px 32px repeat-x;' +
'filter:drop-shadow(0 4px 5px rgba(0,0,0,.45));transform-origin:50% 0;transition:opacity .35s ease,transform .35s ease}' +
'.hdr.is-scrolled .yt-garland{opacity:0;transform:scaleY(.4)}' +
'@media (min-width:900px){.yt-garland{height:34px;background-size:180px 36px}}' +
'.yalda .page-hero .back{top:42px}' +
/* home hero: the owner\'s Yalda picture replaces the tray photos until the end date */
'.yalda .hm-photo,.yalda .hm-shade,.yalda .hm-glow,.yalda .hm-embers{display:none}' +
'.yt-bg{position:absolute;inset:0;background:#1A0209 ' + W[0] + ' center 60%/cover no-repeat;background-image:' + W[1] + '}' +
'.yt-veil{position:absolute;inset:0;background:linear-gradient(to left,rgba(26,2,9,.9) 0%,rgba(26,2,9,.74) 30%,rgba(26,2,9,.2) 54%,rgba(26,2,9,0) 66%),' +
'linear-gradient(180deg,rgba(26,2,9,.45) 0%,rgba(26,2,9,0) 18%,rgba(26,2,9,0) 80%,#3B0617 100%)}' +
'.yt-deco{position:absolute;inset:0;pointer-events:none;overflow:hidden}' +
/* A: a few twinkling stars and slowly falling pomegranate seeds */
'.yt-stars i{position:absolute;width:3px;height:3px;border-radius:50%;background:var(--yt-g-hi);box-shadow:0 0 6px 1px rgba(242,216,153,.55);transform:scale(var(--s));animation:yt-tw 4.2s ease-in-out var(--dl) infinite}' +
'@keyframes yt-tw{0%,100%{opacity:.95}50%{opacity:.25}}' +
'.yt-seeds i{position:absolute;top:-16px;left:var(--x);width:8px;height:10px;opacity:0;background:' + uri(SEED) + ' center/contain no-repeat;animation:yt-fall var(--d) linear var(--dl) infinite}' +
'@keyframes yt-fall{0%{opacity:0;transform:translate3d(0,0,0) rotate(0)}10%{opacity:.85}88%{opacity:.7}100%{opacity:0;transform:translate3d(var(--dx),var(--fall,640px),0) rotate(var(--r))}}' +
'.hm-hero.off .yt-deco *{animation-play-state:paused}' +
'.hm-hero .yt-seeds{--fall:860px}' +
'.yalda .hm-title{filter:drop-shadow(0 2px 1px rgba(26,2,9,.8)) drop-shadow(0 0 24px rgba(26,2,9,.7))}' +
'.yalda .hm-lead,.yalda .hm-title span{text-shadow:0 1px 3px rgba(26,2,9,.9),0 0 18px rgba(26,2,9,.8)}' +
/* phone and small tablet: the tall picture fills the hero; the text sits up in the dark sky, the table shows below it */
'@media (max-width:899px){' +
'.yt-bg{background-image:' + M[0] + ';background-image:' + M[1] + ';background-position:50% 100%;transform:scaleX(-1)}' +
'.yt-veil{background:linear-gradient(180deg,rgba(26,2,9,.82) 0%,rgba(26,2,9,.7) 34%,rgba(26,2,9,.25) 54%,rgba(26,2,9,0) 64%,rgba(26,2,9,0) 88%,#3B0617 100%)}' +
'.yalda .hm-hero{align-items:start}' +
'.yalda .hm-txt{padding-block:52px 0}' +
'.hm-hero .yt-seeds i:nth-child(n+6){display:none}}' +
/* inner pages: the same picture, darkened, behind the title band */
'.yalda .page-hero::before{background:linear-gradient(180deg,rgba(36,3,13,.66) 0%,rgba(59,6,23,.74) 60%,#3B0617 100%),' + W[0] + ' center 62%/cover no-repeat;' +
'background-image:linear-gradient(180deg,rgba(36,3,13,.66) 0%,rgba(59,6,23,.74) 60%,#3B0617 100%),' + W[1] + '}' +
'@media (max-width:899px){.yalda .page-hero::before{background-image:linear-gradient(180deg,rgba(36,3,13,.66) 0%,rgba(59,6,23,.74) 60%,#3B0617 100%),' + M[0] + ';' +
'background-image:linear-gradient(180deg,rgba(36,3,13,.66) 0%,rgba(59,6,23,.74) 60%,#3B0617 100%),' + M[1] + ';background-position:center,50% 82%}}' +
'.page-hero .yt-seeds{--fall:360px}' +
'@media (max-width:600px){.page-hero .yt-seeds i:nth-child(n+4){display:none}}' +
/* dividers: the gold diamond becomes a pomegranate seed */
'.yalda .skewer b,.yalda .mp-rule b{width:10px;height:12px;transform:none;border-radius:0;background:' + uri(SEED) + ' center/contain no-repeat;box-shadow:none;filter:drop-shadow(0 0 4px rgba(200,36,60,.45))}' +
'.yalda .hm-rule{position:relative;overflow:visible;width:72px}' +
'.yalda .hm-rule::after{content:"";position:absolute;left:-14px;top:50%;width:10px;height:12px;margin-top:-6px;background:' + uri(SEED) + ' center/contain no-repeat}' +
'@media (prefers-reduced-motion:reduce){.yt-stars i{animation:none}.yt-seeds{display:none}.yt-garland{transition:none}}';

  function decorate() {
    if (document.getElementById('yt-css')) return;
    var st = document.createElement('style');
    st.id = 'yt-css';
    st.textContent = css;
    document.head.appendChild(st);
    doc.classList.add('yalda');
    var hdr = document.querySelector('.hdr');
    if (hdr) {
      var g = document.createElement('div');
      g.className = 'yt-garland';
      g.setAttribute('aria-hidden', 'true');
      hdr.appendChild(g);
    }
    var hero = document.querySelector('.hm-hero');
    if (hero) {
      var d = document.createElement('div');
      d.className = 'yt-deco';
      d.setAttribute('aria-hidden', 'true');
      d.innerHTML = '<div class="yt-bg"></div><div class="yt-veil"></div>' + stars(10, [4, 60, 3, 26]) + seeds(9);
      hero.insertBefore(d, hero.querySelector('.hm-txt') || null);
    }
    var ph = document.querySelector('.page-hero');
    if (ph) {
      var p = document.createElement('div');
      p.className = 'yt-deco';
      p.setAttribute('aria-hidden', 'true');
      p.innerHTML = stars(10, [3, 97, 6, 50]) + seeds(5);
      ph.insertBefore(p, ph.querySelector('.wrap') || null);
    }
    setTimeout(function () { location.reload(); }, Math.min(END - Date.now() + 1000, 2147483000));
  }
  if (document.body) decorate(); else document.addEventListener('DOMContentLoaded', decorate);

  /* ================= greeting (closable) — exact text, cream letter in the corner ================= */
  var KEY = 'dorin-yalda-1405';
  var force = /yalda/.test(location.hash);
  try { if (!force && localStorage.getItem(KEY)) return; } catch (e) {}

  var gcss =
'.ylb{--yl-night:#24030D;--yl-ruby:#4E0A1F;--yl-crimson:#6A0E2A;--yl-g:#D8B16F;--yl-g-hi:#F2D899;--yl-g-deep:#9A6A2E;--yl-paper:#F6EFE0;--yl-ink:#3B0617;--yl-ink-2:#6B4A3A;--yl-seed:#C8243C;--yl-seed-hi:#FF7A8C;' +
'position:fixed;z-index:70;left:24px;bottom:24px;width:min(380px,calc(100vw - 32px));max-height:calc(100dvh - 120px);overflow:auto;overscroll-behavior:contain;' +
'border-radius:18px;background:var(--yl-paper);color:var(--yl-ink);border:1px solid var(--yl-g);box-shadow:0 0 0 4px rgba(246,239,224,.25),0 30px 60px -18px rgba(0,0,0,.75);' +
'opacity:0;transform:translateY(28px);transition:opacity .5s ease,transform .6s cubic-bezier(.2,.8,.2,1)}' +
'.ylb.is-on{opacity:1;transform:none}' +
'.ylb-band{position:relative;height:118px;overflow:hidden;border-radius:17px 17px 0 0;background:radial-gradient(90% 120% at 20% 30%,var(--yl-ruby),var(--yl-night) 75%)}' +
'.ylb-band svg{position:absolute;inset:0;width:100%;height:100%}' +
'.ylb-h{position:absolute;right:22px;bottom:14px;margin:0;font-size:clamp(22px,6vw,26px);font-weight:800;line-height:1.4;color:var(--yl-g-hi);text-shadow:0 2px 14px rgba(0,0,0,.6)}' +
'.ylb-x{position:absolute;top:8px;right:8px;z-index:2;width:44px;height:44px;border:0;border-radius:50%;display:grid;place-items:center;cursor:pointer;color:var(--yl-g-hi);background:rgba(36,3,13,.5)}' +
'.ylb-x:hover{background:rgba(216,177,111,.2)}' +
'.ylb-x:focus-visible,.ylb-link:focus-visible{outline:2px solid var(--yl-g-deep);outline-offset:3px}.ylb-x:focus-visible{outline-color:var(--yl-g-hi)}' +
'.ylb-body{padding:16px 22px 18px;border-top:3px double var(--yl-g)}' +
'.ylb-a{margin:0;font-size:15.5px;line-height:2;font-weight:600;color:var(--yl-ink)}' +
'.ylb-b{margin:12px 0 0;padding-top:12px;border-top:1px dashed rgba(154,106,46,.5);font-size:13.5px;line-height:2.05;font-weight:400;color:var(--yl-ink-2)}' +
'.ylb-foot{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:10px}' +
'.ylb-sign{font-size:15px;font-weight:800;color:var(--yl-crimson)}' +
'.ylb-link{display:inline-flex;align-items:center;min-height:44px;padding:0 18px;border-radius:999px;font-size:14px;font-weight:700;text-decoration:none;white-space:nowrap;' +
'color:var(--yl-paper);background:var(--yl-crimson);transition:transform .25s,background .25s}' +
'.ylb-link:hover{background:#86163A;transform:translateY(-2px)}' +
'.ylb-seeds{position:fixed;inset:0;z-index:69;pointer-events:none;overflow:hidden}' +
'.ylb-seeds i{position:absolute;top:-16px;left:var(--x);width:9px;height:11px;border-radius:50% 50% 50% 50%/60% 60% 40% 40%;opacity:0;' +
'background:radial-gradient(circle at 35% 30%,var(--yl-seed-hi),var(--yl-seed) 60%);box-shadow:0 0 6px rgba(255,90,110,.35);animation:ylb-fall var(--d) cubic-bezier(.4,.1,.6,1) var(--dl) 1 forwards}' +
'@keyframes ylb-fall{0%{opacity:0;transform:translate(0,0) rotate(0)}10%{opacity:.9}85%{opacity:.8}100%{opacity:0;transform:translate(var(--dx),105vh) rotate(var(--r))}}' +
'.ylb-moon{transform-box:fill-box;transform-origin:center;animation:ylb-glow 5s ease-in-out infinite}' +
'@keyframes ylb-glow{0%,100%{opacity:.75}50%{opacity:1}}' +
'@media (max-width:859px){.ylb{left:12px;right:12px;width:auto;bottom:calc(78px + env(safe-area-inset-bottom,0px));max-height:calc(100dvh - 170px)}}' +
'@media (max-width:420px){.ylb-band{height:104px}.ylb-body{padding:14px 18px 16px}.ylb-a{font-size:15px}}' +
'@media (prefers-reduced-motion:reduce){.ylb{transition:none;transform:none}.ylb-seeds{display:none}.ylb-moon{animation:none}}';

  var art =
'<svg viewBox="0 0 380 118" preserveAspectRatio="xMinYMid slice" aria-hidden="true" focusable="false">' +
'<defs><radialGradient id="ylbHalo" cx="50%" cy="50%" r="50%"><stop offset=".55" stop-color="#F2D899" stop-opacity=".35"/><stop offset="1" stop-color="#F2D899" stop-opacity="0"/></radialGradient></defs>' +
'<g fill="#F2D899"><circle cx="150" cy="18" r="1.2"/><circle cx="196" cy="34" r=".9"/><circle cx="238" cy="14" r="1.3"/><circle cx="286" cy="28" r="1"/><circle cx="330" cy="12" r="1.2"/><circle cx="356" cy="40" r=".9"/><circle cx="128" cy="48" r=".9"/><circle cx="170" cy="70" r="1.1"/><circle cx="122" cy="96" r="1"/></g>' +
'<circle class="ylb-moon" cx="62" cy="54" r="58" fill="url(#ylbHalo)"/>' +
'<circle cx="62" cy="54" r="36" fill="#2F5D3A"/><circle cx="62" cy="54" r="32.5" fill="#EFE6CF"/><circle cx="62" cy="54" r="29.5" fill="#C8243C"/>' +
'<circle cx="62" cy="54" r="29.5" fill="none" stroke="#E04A5E" stroke-width="1.5" opacity=".6"/>' +
'<g fill="#2A0A10"><ellipse cx="62" cy="38" rx="1.8" ry="3"/><ellipse cx="76" cy="44" rx="1.8" ry="3" transform="rotate(50 76 44)"/><ellipse cx="78" cy="60" rx="1.8" ry="3" transform="rotate(110 78 60)"/><ellipse cx="66" cy="72" rx="1.8" ry="3" transform="rotate(160 66 72)"/><ellipse cx="50" cy="68" rx="1.8" ry="3" transform="rotate(-130 50 68)"/><ellipse cx="46" cy="50" rx="1.8" ry="3" transform="rotate(-70 46 50)"/><ellipse cx="62" cy="55" rx="1.6" ry="2.6"/></g>' +
'</svg>';

  function rain() {
    if (reduced) return null;
    var w = document.createElement('div'), s = '', i;
    w.className = 'ylb-seeds';
    w.setAttribute('aria-hidden', 'true');
    for (i = 0; i < 18; i++) {
      s += '<i style="--x:' + Math.round(Math.random() * 96) + '%;--d:' + (3.6 + Math.random() * 2.4).toFixed(2) + 's;--dl:' +
        (Math.random() * 1.8).toFixed(2) + 's;--dx:' + Math.round(Math.random() * 80 - 40) + 'px;--r:' + Math.round(Math.random() * 540 - 270) + 'deg"></i>';
    }
    w.innerHTML = s;
    return w;
  }

  function open() {
    var st = document.createElement('style');
    st.textContent = gcss;
    document.head.appendChild(st);
    var box = document.createElement('section');
    box.className = 'ylb';
    box.setAttribute('aria-labelledby', 'ylb-h');
    box.innerHTML =
'<div class="ylb-band">' + art +
'<h2 class="ylb-h" id="ylb-h">یلداتون مبارک 🍉❤️</h2>' +
'<button class="ylb-x" type="button" aria-label="بستن تبریک یلدا"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>' +
'</div>' +
'<div class="ylb-body">' +
'<p class="ylb-a">بلندترین شب سال، بهانه‌ای است برای دور هم بودن و حفظ گرمای خانواده. افتخار می‌کنیم که در این شب باستانی مهمان سفرهٔ شما هستیم.</p>' +
'<p class="ylb-b">برای اینکه سفارشتان به‌موقع و با حوصله آماده شود، لطفاً کمی زودتر ثبت کنید. در این شب پرمهمان، اگر تحویل کمی طول کشید، به بزرگی خودتان ببخشید.</p>' +
'<div class="ylb-foot"><span class="ylb-sign">شب‌تان بلند و دل‌تان گرم</span><a class="ylb-link" href="branches.html">سفارش تلفنی</a></div>' +
'</div>';
    var r = rain();
    if (r) document.body.appendChild(r);
    document.body.appendChild(box);
    function close() {
      try { localStorage.setItem(KEY, '1'); } catch (e) {}
      document.removeEventListener('keydown', onKey);
      box.classList.remove('is-on');
      setTimeout(function () { box.remove(); st.remove(); if (r) r.remove(); }, reduced ? 0 : 600);
    }
    function onKey(e) { if (e.key === 'Escape') close(); }
    box.querySelector('.ylb-x').addEventListener('click', close);
    box.querySelector('.ylb-link').addEventListener('click', function () { try { localStorage.setItem(KEY, '1'); } catch (e) {} });
    document.addEventListener('keydown', onKey);
    if (r) setTimeout(function () { r.remove(); }, 8000);
    requestAnimationFrame(function () { requestAnimationFrame(function () { box.classList.add('is-on'); }); });
  }

  function later() { setTimeout(open, force ? 0 : 1200); }
  if (document.readyState === 'complete') later(); else window.addEventListener('load', later);
})();
